"""Pagina de start, adaptata rolului: ce e de rezolvat azi, cifrele cheie, ultimele 30 de zile, topurile lunii.

Operatorul (si vanzatorul de odinioara) vede doar vanzarile si ciornele lui, fara costuri; depozitul nu vede vanzari si bani.
"""
from datetime import date as Date
from datetime import timedelta
from decimal import Decimal

from django.db.models import Sum

from api.access import can_view, role_code
from cash.models import MoneyAccount
from cash.services import account_balance
from documents.models import Document
from reservations.models import Reservation
from stock.models import SerialNumber

from . import aging, bonus, profit

ZERO = Decimal("0.00")
ACTIVE = (Document.POSTED, Document.PROTECTED)
RMA_DAYS = 14
# Rolurile care isi vad doar munca lor („Munca mea”) si rolurile de depozit. Cele vechi raman pentru conturile care le au.
OWN_WORK = ("operator", "seller")
WAREHOUSE = ("warehouse", "storekeeper")


def _sales(lines):
    revenue = cost = ZERO
    for line in lines:
        sign = profit.SALES[line.document.doc_type]
        revenue += line.gross * sign
        cost += -line.moved
    return revenue, revenue - cost


def _lines(date_from, date_to, seller):
    lines = profit._lines(date_from, date_to)
    return lines.filter(document__seller=seller) if seller is not None else lines


def _previous_period(today):
    """Aceleasi zile din luna trecuta: 1-9 octombrie fata de 1-9 noiembrie."""
    first = today.replace(day=1)
    last_month_end = first - timedelta(days=1)
    start = last_month_end.replace(day=1)
    end = start.replace(day=min(today.day, last_month_end.day))
    return start, end


def bank_signals(today):
    """Ce e de rezolvat la banca: randuri de ales, contrapartide necunoscute, zile netrimise in 1C, solduri diferite."""
    from bank.models import BankDay, BankLine
    from sync1c.bank import pending_days

    since = today - timedelta(days=62)
    from bank.cutover import exclude_closed

    lines = exclude_closed(BankLine.objects.filter(date__gte=since, bank_import__account__kind="bank"), "bank_import__account__company")
    new = lines.filter(state=BankLine.NEW)
    unknown = new.filter(partner__isnull=True, transfer=False).exclude(fiscal_code="").values("fiscal_code").distinct().count()
    days = exclude_closed(BankDay.objects.filter(date__gte=since), "account__company").select_related("account")
    def different(day):
        both = day.closing is not None and day.onec_closing is not None
        return both and day.account.currency_list[0] == "MDL" and day.closing != day.onec_closing

    differ = sum(1 for day in days if different(day))
    from bank.models import OneCBankRow
    from sync1c.models import OneCPartnerBalance

    partners_differ = 0
    if OneCPartnerBalance.objects.exists():
        from bank.hub import partner_balances

        partners_differ = sum(1 for row in partner_balances()["rows"] if row["difference"] not in (None, "0.00"))
    return [
        ("bank_new", new.count(), ("tranzacție bancară de ales", "tranzacții bancare de ales"), "warn"),
        ("bank_only_1c", exclude_closed(OneCBankRow.objects.filter(line__isnull=True), "account__company").count(),
         ("rând introdus direct în 1C, fără pereche în DM", "rânduri introduse direct în 1C, fără pereche în DM"), "info"),
        ("partners_1c", partners_differ, ("partener cu sold diferit față de 1C", "parteneri cu sold diferit față de 1C"), "warn"),
        ("bank_unknown", unknown, ("contrapartidă necunoscută în extras", "contrapartide necunoscute în extras"), "info"),
        ("bank_1c", len(pending_days()), ("zi din bancă netrimisă în 1C", "zile din bancă netrimise în 1C"), "info"),
        ("bank_differ", differ, ("zi cu sold diferit între maib și 1C", "zile cu sold diferit între maib și 1C"), "danger"),
    ]


def _todo(user, today, own, sees_stock):
    items = []

    def add(key, count, words, action, amount=None, tone="warn"):
        if count:
            one, many = words
            text = f"{count} {one if count == 1 else many}"
            items.append({"key": key, "count": count, "text": text, "action": action, "amount": amount, "tone": tone})

    if role_code(user) not in WAREHOUSE:
        overdue = Document.objects.filter(doc_type="invoice", status__in=ACTIVE, paid=False, due_date__lt=today)
        if own is not None:
            overdue = overdue.filter(seller=own)
        total = overdue.aggregate(s=Sum("total"))["s"] or ZERO
        add("overdue", overdue.count(), ("factură neplătită la termen", "facturi neplătite la termen"), "journal", total, "danger")
        reservations = Reservation.objects.filter(document__status__in=ACTIVE, due_date=today).annotate(used=Sum("uses__qty"))
        if own is not None:
            reservations = reservations.filter(document__seller=own)
        expiring = {item.document_id for item in reservations if item.qty - (item.used or 0) > 0}
        add("reservations_today", len(expiring), ("rezervare expiră azi", "rezervări expiră azi"), "journal")
    if sees_stock:
        rma = SerialNumber.objects.filter(rma_at__lte=today - timedelta(days=RMA_DAYS), sold_line__isnull=True).count()
        add("rma", rma, ("serie stă în garanție (RMA) de peste 14 zile", "serii stau în garanție (RMA) de peste 14 zile"), "serials")
        old = aging.report(today=today)["totals"]["over_30"]
        words = ("bucată stă în depozit peste 30 de zile", "bucăți stau în depozit peste 30 de zile")
        add("old_stock", int(old["qty"]), words, "aging", old["value"], "info")
    if can_view(user, "treasury"):
        for key, count, words, tone in bank_signals(today):
            add(key, count, words, "bankJournal", tone=tone)
    if can_view(user, "treasury"):
        late = _overdue_payables(today)
        add("payables_overdue", len(late), ("intrare neplătită furnizorului la termen", "intrări neplătite furnizorilor la termen"),
            "payables", sum((doc.total for doc in late), ZERO), "danger")
    if can_view(user, "partners"):
        from partners.models import Contract

        soon = Contract.objects.filter(closed=False, ends__isnull=False, ends__lte=today + timedelta(days=30)).count()
        add("contracts", soon, ("contract expiră în 30 de zile", "contracte expiră în 30 de zile"), "contracts", tone="info")
    if sees_stock:
        from catalog.tools import reorder_rows

        add("reorder", len(reorder_rows(False)), ("produs sub stocul minim", "produse sub stocul minim"), "reorder", tone="info")
    if can_view(user, "admin"):
        from core import tasks

        # Copia de siguranta are randul ei pe pagina de start; aici raman celelalte sarcini.
        broken = [row for row in tasks.listing()
                  if row["code"] != "backup" and row.get("enabled", True) and (row.get("ok") is False or row.get("late"))]
        add("tasks", len(broken), ("sarcină automată eșuată sau întârziată", "sarcini automate eșuate sau întârziate"),
            "serviceStatus", tone="danger")
    drafts = Document.objects.filter(status=Document.DRAFT, is_auto=False)
    if own is not None:
        drafts = drafts.filter(seller=own)
    add("drafts", drafts.count(), ("document în ciornă", "documente în ciornă"), "journal", tone="info")
    return items


def _overdue_payables(today):
    """Intrarile neplatite cu scadenta trecuta, doar la furnizorii carora chiar le datoram ceva."""
    from .extra import payables

    owed = {row["partner"] for row in payables()["rows"]}
    late = Document.objects.filter(doc_type="receipt", status__in=ACTIVE, paid=False, due_date__lt=today, partner_id__in=owed)
    return list(late)


def summary(user, today=None):
    today = today or Date.today()
    role = role_code(user)
    sees_money = can_view(user, "treasury")
    sees_stock = can_view(user, "products")
    sells = role not in WAREHOUSE
    own = user if role in OWN_WORK else None
    month_start = today.replace(day=1)

    kpis = dict.fromkeys(
        ("sales_today", "sales_month", "sales_previous", "margin_month", "money", "receivables", "payables", "overdue", "stock_value",
         "stock_old"),
    )
    if sells:
        today_revenue, _ = _sales(_lines(today, today, own))
        month_revenue, month_margin = _sales(_lines(month_start, today, own))
        previous, _ = _sales(_lines(*_previous_period(today), own))
        kpis.update(sales_today=today_revenue, sales_month=month_revenue, sales_previous=previous)
        if sees_money:
            kpis["margin_month"] = month_margin
    if sees_money:
        kpis["money"] = sum((account_balance(account) for account in MoneyAccount.objects.all()), ZERO)
        # Aceeasi cifra ca in raportul „De incasat”: facturile neplatite, minus ce a platit clientul in avans.
        from partners.services import receivables

        kpis["receivables"] = Decimal(receivables(today)["total"])
        from .extra import payables

        kpis["payables"] = payables()["total"]
    if sees_stock:
        totals = aging.report(today=today)["totals"]
        kpis.update(stock_value=totals["all"]["value"], stock_old=totals["over_30"]["value"])

    chart = []
    if sells:
        days = [today - timedelta(days=offset) for offset in range(29, -1, -1)]
        per_day = {day: [ZERO, ZERO] for day in days}
        for line in _lines(days[0], today, own):
            revenue, margin = _sales([line])
            per_day[line.document.date][0] += revenue
            per_day[line.document.date][1] += margin
        chart = [
            {"date": day, "revenue": values[0], "margin": values[1] if sees_money else None}
            for day, values in per_day.items()
        ]

    tops = {}
    if sells:
        def rows(group):
            data = profit.report(month_start, today, group)["rows"] if own is None else _own_rows(month_start, today, group, own)
            return [{"label": row["label"], "revenue": row["revenue"]} for row in sorted(data, key=lambda r: -r["revenue"])[:5]]

        tops["products"] = rows("product")
        tops["clients"] = rows("partner")
        if sees_money:
            tops["sellers"] = rows("seller")

    mine = {}
    if role in OWN_WORK:
        offers = Document.objects.filter(doc_type="offer", status__in=ACTIVE, seller=user).exclude(derived__status__in=ACTIVE)
        mine["offers"] = offers.distinct().count()
        mine["reservations"] = Document.objects.filter(doc_type="reservation", status__in=ACTIVE, seller=user).count()
        rows_bonus = bonus.report(month_start, today, today=today, only=user)["rows"]
        mine["bonus"] = rows_bonus[0]["bonus"] if rows_bonus else ZERO
    elif role in WAREHOUSE:
        mine["assemblies_month"] = Document.objects.filter(doc_type="assembly", status__in=ACTIVE, date__gte=month_start).count()
        mine["receipts_month"] = Document.objects.filter(doc_type="receipt", status__in=ACTIVE, date__gte=month_start).count()
        mine["rma"] = SerialNumber.objects.filter(rma_at__isnull=False, sold_line__isnull=True).count()

    return {"role": role, "todo": _todo(user, today, own, sees_stock), "kpis": kpis, "chart": chart, "tops": tops, "mine": mine,
            "charts": _charts(today, own, sells, sees_money, sees_stock, kpis)}


def _charts(today, own, sells, sees_money, sees_stock, kpis):
    """Graficele paginii de start, doar cele pe care rolul are voie sa le vada (fara costuri si bani pentru operator)."""
    from . import home_charts as charts

    out = {}
    if sells:
        out["pace"] = charts.pace(today, own)
        out["heatmap"] = charts.heatmap(today, own)
    if sees_money:
        out["cashflow"] = charts.cashflow(today, kpis["money"] or ZERO)
        out["receivables"] = charts.receivables_aging(today)
        out["groups"] = charts.group_margins(today.replace(day=1), today)
        out["rates"] = charts.rates(today)
    if sees_stock:
        out["stock"] = charts.stock_aging(today)
        out["market"] = charts.above_market()
    return out


def _own_rows(date_from, date_to, group, seller):
    """Topurile vanzatorului, doar din vanzarile lui (fara costuri)."""
    rows = {}
    for line in _lines(date_from, date_to, seller):
        key, label = profit._key(line, group)
        row = rows.setdefault(key, {"label": label, "revenue": ZERO})
        row["revenue"] += line.gross * profit.SALES[line.document.doc_type]
    return list(rows.values())
