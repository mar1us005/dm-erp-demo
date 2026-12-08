# ruff: noqa: E501 - extrasul de tiparit are randuri HTML lungi
"""Jurnalul de banca: cardurile conturilor, planul de inregistrare, istoricul din 1C, randurile introduse direct in 1C
si soldurile partenerilor DM (contracte de banca) fata de 1C."""
import hashlib
from collections import defaultdict
from decimal import Decimal

from django.db import transaction
from django.db.models import Count, Q, Sum

from cash.models import MoneyAccount
from cash.services import balances

from .cutover import exclude_closed
from .journal import is_ready, maib_consistent
from .models import BankDay, BankImport, BankLine, OneCBankRow

ZERO = Decimal("0.00")


def _status(last, pending, only_1c, currency):
    """Bulina cardului: rosu = sold diferit sau extras maib nelegat; galben = de lucru; verde = totul la zi."""
    if last is not None:
        differ = currency == "MDL" and last.closing is not None and last.onec_closing is not None and last.closing != last.onec_closing
        if differ or maib_consistent(last.account, last.date) is False:
            return "danger"
    return "warn" if pending or only_1c else "ok"


def account_cards(company=None):
    from sync1c.bank import main_accounts

    main_ids = {account.id for account in main_accounts(company)}
    accounts = MoneyAccount.objects.filter(kind="bank").order_by("-is_default", "name")
    if company is not None:
        accounts = accounts.filter(company=company)
    cards = []
    for account in accounts:
        # Doar contul principal merge in 1C; la celelalte nu se numara nimic „pentru 1C” sau „doar in 1C”.
        in_1c = account.id in main_ids
        lines = exclude_closed(BankLine.objects.filter(bank_import__account=account), "bank_import__account__company").exclude(state=BankLine.IGNORED)
        counts = lines.aggregate(
            new=Count("id", filter=Q(state=BankLine.NEW)),
            ready=Count("id", filter=Q(state=BankLine.READY)),
            to1c=Count("id", filter=Q(state__in=(BankLine.READY, BankLine.POSTED)) & ~Q(onec_state="in1c")),
        )
        last = BankDay.objects.filter(account=account).exclude(closing=None).order_by("-date").first()
        last_onec = BankDay.objects.filter(account=account).exclude(onec_closing=None).order_by("-date").first()
        only_1c = exclude_closed(OneCBankRow.objects.filter(account=account, line__isnull=True), "account__company").count() if in_1c else 0
        if not in_1c:
            counts["to1c"], last_onec = 0, None
        currency = account.currency_list[0]
        cards.append({
            "id": account.id, "name": account.name, "iban": account.iban, "currency": currency, "card": account.is_card,
            "main": account.is_default, "linked_1c": bool(account.onec_code), "in_1c": in_1c,
            # Soldul de acum: din maib (si la cardurile fara tranzactii) si din 1C; altfel ultima zi cunoscuta.
            "bank": ({"date": account.bank_balance_at, "balance": f"{account.bank_balance:.2f}"} if account.bank_balance is not None
                     else last and {"date": last.date, "balance": f"{last.closing:.2f}"}),
            "onec": None if not in_1c else ({"date": account.onec_balance_at, "balance": f"{account.onec_balance:.2f}"} if account.onec_balance is not None
                     else last_onec and {"date": last_onec.date, "balance": f"{last_onec.onec_closing:.2f}"}),
            # Soldul din DM, in valuta contului: dupa trecere trebuie sa fie acelasi cu banca si cu 1C.
            "dm": f"{balances(account).get(currency, ZERO):.2f}",
            "pending": counts["new"] + counts["ready"], "new": counts["new"], "to1c": counts["to1c"], "only_1c": only_1c,
            "status": _status(last, counts["new"] + counts["ready"] + counts["to1c"], only_1c, currency),
        })
    return cards


def plan(company=None, accounts=None):
    """Zilele de inregistrat: ce lipseste in DM (rand neinregistrat) sau in 1C (rand netrimis), cu verificarile pentru 1C."""
    from sync1c.bank import _open_lines, day_problems, main_accounts

    lines = BankLine.objects.exclude(state=BankLine.IGNORED).filter(bank_import__account__kind="bank")
    if company is not None:
        lines = lines.filter(bank_import__account__company=company)
    if accounts:
        lines = lines.filter(bank_import__account_id__in=accounts)
    # Pentru 1C conteaza doar contul principal; celelalte conturi se inregistreaza doar in DM.
    main_ids = {account.id for account in main_accounts(company)}
    missing_1c = ~Q(onec_state="in1c") & Q(bank_import__account_id__in=main_ids)
    lines = exclude_closed(lines.filter(~Q(state=BankLine.POSTED) | missing_1c), "bank_import__account__company")
    days = defaultdict(list)
    lines = lines.select_related("bank_import__account")
    for line in lines:
        days[(line.bank_import.account_id, line.date)].append(line)
    result = []
    for (account_id, day), items in sorted(days.items(), key=lambda pair: (pair[0][1], pair[0][0])):
        account = items[0].bank_import.account
        everything = BankLine.objects.filter(bank_import__account=account, date=day).exclude(state=BankLine.IGNORED)
        total_in = sum((line.amount for line in everything if line.amount > 0), ZERO)
        total_out = sum((-line.amount for line in everything if line.amount < 0), ZERO)
        open_1c = _open_lines(account, day) if account_id in main_ids else []
        result.append({
            "key": f"{account_id}|{day}", "account": account_id, "account_name": account.name, "date": str(day),
            "in": f"{total_in:.2f}", "out": f"{total_out:.2f}", "lines": everything.count(),
            "to_dm": sum(1 for line in items if line.state == BankLine.READY),
            "new": sum(1 for line in items if line.state == BankLine.NEW),
            "to_1c": len(open_1c),
            "problems_1c": day_problems(company or account.company, account, day, open_1c) if open_1c else [],
        })
    return result


def history(account, date_from=None, date_to=None):
    """Ce e deja in 1C pe cont, extras cu extras: randurile din DM, cele aduse de procesarea veche si cele scrise de mana."""
    days = BankDay.objects.filter(account=account).exclude(onec_doc="")
    if date_from:
        days = days.filter(date__gte=date_from)
    if date_to:
        days = days.filter(date__lte=date_to)
    rows = []
    for day in days.order_by("-date"):
        from_dm = BankLine.objects.filter(bank_import__account=account, date=day.date, onec_state="in1c").count()
        others = OneCBankRow.objects.filter(account=account, date=day.date)
        rows.append({
            "date": day.date, "document": day.onec_doc,
            "in": None if day.onec_in is None else f"{day.onec_in:.2f}", "out": None if day.onec_out is None else f"{day.onec_out:.2f}",
            "balance": None if day.onec_closing is None else f"{day.onec_closing:.2f}",
            "bank_balance": None if day.closing is None else f"{day.closing:.2f}",
            "from_dm": from_dm, "old_loader": others.filter(manual=False).count(), "manual": others.filter(manual=True).count(),
        })
    return rows


def onec_rows(company=None, account=None):
    rows = exclude_closed(OneCBankRow.objects.filter(line__isnull=True), "account__company").select_related("account")
    if company is not None:
        rows = rows.filter(account__company=company)
    if account:
        rows = rows.filter(account_id=account)
    return [
        {"id": r.id, "account": r.account_id, "account_name": r.account.name, "date": r.date, "document": r.onec_doc, "number": r.number,
         "corr_account": r.corr_account, "partner_code": r.partner_code, "partner_name": r.partner_name, "amount": f"{r.amount:.2f}",
         "comment": r.comment, "manual": r.manual}
        for r in rows.order_by("-date", "id")
    ]


@transaction.atomic
def take_onec_row(row, user=None):
    """Randul introdus in 1C devine rand in DM, deja „in 1C”; daca are partener, se inregistreaza si plata in DM."""
    from sync1c.models import ExchangeItem

    from .statements import post_line

    if row.line_id:
        return row.line
    account = row.account
    item, _ = BankImport.objects.get_or_create(account=account, filename="Preluate din 1C")
    links = ExchangeItem.objects.filter(company=account.company, kind="partner", code_1c=row.partner_code)
    link = links.first() if row.partner_code else None
    key = f"1c|{account.id}|{row.date}|{row.onec_doc}|{row.number}|{row.amount}|{row.comment}|{row.id}"
    line = BankLine(
        bank_import=item, fingerprint=hashlib.sha256(key.encode("utf-8")).hexdigest(), date=row.date, amount=row.amount,
        counterparty=row.partner_name[:200], fiscal_code=row.fiscal_code, purpose=row.comment[:500], number=row.number[:30],
        partner_id=link.object_id if link else None, corr_account=row.corr_account, onec_state="in1c", onec_doc=row.onec_doc,
    )
    from .journal import fill

    fill(line)
    line.corr_account = row.corr_account or line.corr_account
    line.state = BankLine.READY if is_ready(line) else BankLine.NEW
    line.save()
    row.line = line
    row.save(update_fields=["line"])
    if line.state == BankLine.READY:
        post_line(line, user)
    return line


def partner_balances(company=None):
    """Soldul fiecarui partener: DM pe contractele de banca (si fara contract) fata de 1C (221 - 521). Numerarul ramane doar in DM."""
    from partners.models import Partner
    from settlements.models import PartnerMove
    from sync1c.models import ExchangeItem, OneCPartnerBalance

    moves = PartnerMove.objects.all()
    if company is not None:
        moves = moves.filter(document__company=company)
    on_bank = moves.filter(Q(document__contract__isnull=True) | Q(document__contract__kind="bank"))
    bank = dict(on_bank.values_list("partner").annotate(s=Sum("amount")))
    cash = dict(moves.filter(document__contract__kind="cash").values_list("partner").annotate(s=Sum("amount")))
    codes = dict(ExchangeItem.objects.filter(kind="partner").exclude(code_1c="").values_list("object_id", "code_1c"))
    onec = {b.code: b for b in OneCPartnerBalance.objects.all()}
    read_at = max((b.read_at for b in onec.values()), default=None)
    partners = Partner.objects.filter(pk__in=set(bank) | set(cash) | {pid for pid, code in codes.items() if code in onec})
    rows = []
    for partner in partners.order_by("name"):
        code = codes.get(partner.pk, "")
        balance = onec.get(code)
        onec_value = (balance.receivable - balance.payable) if balance else None
        dm_bank = bank.get(partner.pk) or ZERO
        if onec_value is None and not dm_bank and not cash.get(partner.pk):
            continue
        rows.append({
            "partner": partner.pk, "name": partner.name, "fiscal_code": partner.fiscal_code, "code_1c": code,
            "dm_bank": f"{dm_bank:.2f}", "dm_cash": f"{(cash.get(partner.pk) or ZERO):.2f}",
            "onec": None if onec_value is None else f"{onec_value:.2f}",
            "difference": None if onec_value is None else f"{(dm_bank - onec_value):.2f}",
        })
    return {"read_at": read_at, "rows": rows}


def statement_html(account, date_from, date_to):
    """Extrasul pe perioada aleasa, in forma extrasului bancar, ca sa se compare cu PDF-ul din maib business."""
    from django.utils import timezone
    from django.utils.html import escape

    def money(value):
        if value is None:
            return "—"
        text = f"{abs(value):,.2f}".replace(",", " ").replace(".", ",")
        return f"-{text}" if value < 0 else text

    lines = list(BankLine.objects.filter(bank_import__account=account, date__range=(date_from, date_to)).order_by("date", "id"))
    days = {d.date: d for d in BankDay.objects.filter(account=account, date__range=(date_from, date_to))}
    first = min(days.values(), key=lambda d: d.date, default=None)
    last = max(days.values(), key=lambda d: d.date, default=None)
    total_in = sum((line.amount for line in lines if line.amount > 0), ZERO)
    total_out = sum((-line.amount for line in lines if line.amount < 0), ZERO)
    rows = []
    for day in sorted({line.date for line in lines}):
        for line in (item for item in lines if item.date == day):
            rows.append(
                f"<tr><td>{day:%d.%m.%Y}</td><td>{escape(line.number)}</td><td>{escape(line.counterparty)}<br><small>{escape(line.fiscal_code)}"
                f" {escape(line.iban)}</small></td><td>{escape(line.purpose)}</td>"
                f"<td class=num>{money(-line.amount) if line.amount < 0 else ''}</td><td class=num>{money(line.amount) if line.amount > 0 else ''}</td></tr>"
            )
        balance = days.get(day)
        rows.append(f"<tr class=day><td colspan=4>Sold la sfârșitul zilei {day:%d.%m.%Y}</td><td colspan=2 class=num>"
                    f"{money(balance.closing) if balance else '—'}</td></tr>")
    company = account.company
    return f"""<!doctype html><html lang="ro"><head><meta charset="utf-8"><title>Extras {escape(account.iban)} {date_from:%d.%m.%Y}–{date_to:%d.%m.%Y}</title>
<style>
@page {{ size: A4; margin: 14mm 12mm; }}
body {{ font: 10pt/1.35 Arial, sans-serif; color: #111; }}
h1 {{ font-size: 15pt; margin: 0 0 4px; }}
.head {{ display: flex; justify-content: space-between; gap: 24px; margin-bottom: 12px; }}
.head div {{ line-height: 1.5; }}
table {{ width: 100%; border-collapse: collapse; }}
th, td {{ border-bottom: 1px solid #ccc; padding: 4px 5px; vertical-align: top; text-align: left; }}
th {{ background: #f1f1f1; font-size: 9pt; }}
td small {{ color: #555; }}
.num {{ text-align: right; white-space: nowrap; font-variant-numeric: tabular-nums; }}
tr.day td {{ background: #fafafa; font-size: 9pt; color: #333; }}
.totals {{ margin-top: 12px; width: 60%; margin-left: auto; }}
.totals td {{ border: none; padding: 3px 5px; }}
.totals tr:last-child td {{ font-weight: bold; border-top: 1px solid #111; }}
footer {{ margin-top: 18px; font-size: 8pt; color: #666; }}
</style></head><body>
<div class="head"><div><h1>Extras de cont</h1>{escape(company.name)}<br>IDNO {escape(company.fiscal_code)}</div>
<div>Banca: {escape(account.bank_name or "maib")}<br>Cont: <b>{escape(account.iban)}</b><br>Valuta: {escape(account.currency_list[0])}<br>
Perioada: {date_from:%d.%m.%Y} – {date_to:%d.%m.%Y}</div></div>
<table><thead><tr><th>Data</th><th>Nr. doc.</th><th>Contrapartida</th><th>Destinația plății</th><th class=num>Debit</th><th class=num>Credit</th></tr></thead>
<tbody>{''.join(rows) or '<tr><td colspan=6>Nicio tranzacție în perioadă.</td></tr>'}</tbody></table>
<table class="totals">
<tr><td>Sold inițial</td><td class=num>{money(first.opening) if first else '—'}</td></tr>
<tr><td>Total debit (ieșiri)</td><td class=num>{money(total_out)}</td></tr>
<tr><td>Total credit (intrări)</td><td class=num>{money(total_in)}</td></tr>
<tr><td>Sold final</td><td class=num>{money(last.closing) if last else '—'}</td></tr>
</table>
<footer>{len(lines)} tranzacții · întocmit din datele maib business în DM la {timezone.localtime():%d.%m.%Y %H:%M}</footer>
</body></html>"""
