"""Extrasele bancare intre DM si 1C: ce e deja in 1C, verificarile si trimiterea.

In 1C extrasul e documentul „Выписки банка”, unul pe zi si pe contul firmei, ca la procesarea ЗагрузкаИзExim.
Un rand se recunoaste dupa numarul platii si suma; cel deja in 1C nu se trimite a doua oara.
"""
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal

from django.db.models import Max
from django.utils import timezone

from bank.journal import needs_partner
from bank.models import BankDay, BankLine
from cash.models import MoneyAccount
from insights.rates import rate_for

from .models import ExchangeItem
from .onec import ACCOUNT_CODE

CENT = Decimal("0.01")
READY_STATES = (BankLine.READY, BankLine.POSTED)


def main_account(company):
    """Contul bancar principal: singurul care merge in 1C. E contul bancar bifat implicit; daca implicita e casa
    (sau nimic), primul cont bancar care nu e card."""
    banks = MoneyAccount.objects.filter(company=company, kind="bank")
    chosen = banks.filter(is_default=True).first()
    if chosen is None:
        chosen = next((account for account in banks.order_by("id") if not account.is_card), None)
    return chosen


def main_accounts(company=None):
    """Conturile principale (unul pe firma), pentru filtre."""
    from core.models import Company

    companies = [company] if company is not None else Company.objects.all()
    return [account for account in (main_account(c) for c in companies) if account is not None]


def _money(value):
    return Decimal(str(value or 0)).quantize(CENT)


def _digits(value):
    return "".join(ch for ch in str(value or "") if ch.isdigit())


def _same_account(onec_number, account):
    """In 1C contul poate fi scris ca IBAN sau ca numarul vechi (fara MD..AG); se compara cifrele de la coada."""
    onec = onec_number.replace(" ", "").upper()
    iban = account.iban.replace(" ", "").upper()
    if onec and onec == iban:
        return True
    digits = _digits(onec)
    if len(digits) < 8:
        return False
    return _digits(iban).endswith(digits) or (account.bank_ref and _digits(account.bank_ref) == digits)


def link_accounts(connector):
    """Contul DM se leaga de contul firmei din 1C dupa IBAN sau dupa numarul de cont scris in 1C."""
    rows = [row for row in connector.company_accounts() if row["iban"]]
    linked = 0
    for account in MoneyAccount.objects.filter(kind="bank").exclude(iban=""):
        row = next((r for r in rows if _same_account(r["iban"], account)), None)
        if row and account.onec_code != row["code"]:
            account.onec_code = row["code"]
            account.save(update_fields=["onec_code"])
        linked += bool(row)
    return linked


def last_onec_day(account):
    return BankDay.objects.filter(account=account).exclude(onec_doc="").aggregate(day=Max("date"))["day"]


def _match_lines(account, day, rows, document_number):
    """Randurile DM ale zilei fata de randurile din 1C: dupa numarul platii, apoi dupa suma."""
    lines = list(BankLine.objects.filter(bank_import__account=account, date=day))
    free = list(rows)
    for line in lines:
        amount = abs(line.amount)
        side = "in" if line.amount > 0 else "out"
        same = [r for r in free if line.number and r["number"] == line.number]
        exact = [r for r in same if _money(r[side]) == amount]
        state = ""
        if exact:
            free.remove(exact[0])
            state = "in1c"
        elif same:
            free.remove(same[0])
            state = "diff"
        if (line.onec_state, line.onec_doc) != (state, document_number if state else ""):
            line.onec_state, line.onec_doc = state, document_number if state else ""
            line.save(update_fields=["onec_state", "onec_doc"])
    _keep_onec_only(account, day, free, document_number)
    return len(free)


def _keep_onec_only(account, day, rows, document_number):
    """Randurile din 1C fara pereche in DM: introduse direct in 1C sau aduse de procesarea veche.
    Cele deja preluate in DM raman legate de randul lor."""
    from bank.models import OneCBankRow

    kept = {(r.number, r.amount): r for r in OneCBankRow.objects.filter(account=account, date=day, line__isnull=False)}
    OneCBankRow.objects.filter(account=account, date=day, line__isnull=True).delete()
    for row in rows:
        amount = _money(row["in"]) - _money(row["out"])
        if not amount or (row["number"], amount) in kept:
            continue
        subconto = row.get("subconto") or {}
        OneCBankRow.objects.create(
            account=account, date=day, onec_doc=document_number[:30], number=(row["number"] or "")[:40],
            corr_account=(row["corr"] or "")[:20],
            partner_code=(subconto.get("code") or "")[:50], partner_name=(subconto.get("name") or "")[:200],
            fiscal_code=(subconto.get("fiscal_code") or "")[:20], amount=amount, comment=(row["comment"] or "")[:300],
            manual=not row["number"],
        )


def read(company, connector, date_from=None, date_to=None):
    """Citeste din 1C extrasele si soldurile conturilor legate; DM nu scrie nimic in 1C aici."""
    date_to = date_to or date.today()
    date_from = date_from or date_to - timedelta(days=45)
    linked = link_accounts(connector)
    main = main_account(company)
    accounts = {main.onec_code: main} if main is not None and main.onec_code else {}
    seen = set()
    extra = 0
    statements = connector.bank_statements(date_from, date_to)
    by_day = defaultdict(list)
    for doc in statements:
        account = accounts.get(doc["account_code"])
        if account is None:
            continue
        if not account.onec_account and doc["bank_account"]:
            account.onec_account = doc["bank_account"]
            account.save(update_fields=["onec_account"])
        by_day[(account.pk, date.fromisoformat(doc["date"]))].append(doc)
    now = timezone.now()
    for (account_id, day), docs in by_day.items():
        rows = [row for doc in docs for row in doc["rows"]]
        number = ", ".join(doc["number"] for doc in docs)
        BankDay.objects.update_or_create(account_id=account_id, date=day, defaults={
            "onec_doc": number[:30], "onec_in": sum(_money(r["in"]) for r in rows), "onec_out": sum(_money(r["out"]) for r in rows),
            "onec_read_at": now,
        })
        extra += _match_lines(MoneyAccount.objects.get(pk=account_id), day, rows, number[:30])
        seen.add((account_id, day))
    # Zilele din perioada fara extras in 1C.
    for item in BankDay.objects.filter(account__in=accounts.values(), date__range=(date_from, date_to)):
        if (item.account_id, item.date) not in seen and item.onec_doc:
            item.onec_doc, item.onec_in, item.onec_out, item.onec_read_at = "", None, None, now
            item.save(update_fields=["onec_doc", "onec_in", "onec_out", "onec_read_at"])
            _match_lines(item.account, item.date, [], "")
    # Soldul din 1C: cel de acum (totalurile 1C 7.7 il dau la zi curenta), apoi inapoi, zi cu zi, scazand miscarile
    # extraselor de dupa acea zi. Contul bancar se misca doar prin extrase, deci soldul fiecarei zile iese exact.
    balances = 0
    for account in accounts.values():
        if not account.onec_account:
            continue
        # Contul in valuta se compara cu banca in valuta lui; soldul in lei ar arata alt numar.
        foreign = {"currency": account.currency_list[0]} if account.currency_list[0] != "MDL" else {}
        try:
            value = connector.bank_balance(account.onec_account, account.onec_code, date.today(), **foreign)
        except Exception:  # un sold necitit nu opreste restul
            value = None
        current = None if value is None else _money(value)
        account.onec_balance, account.onec_balance_at = current, now
        account.save(update_fields=["onec_balance", "onec_balance_at"])
        if current is None:
            # Fara sold citit nu se arata unul vechi sau gresit, nici pe cont, nici pe zile.
            BankDay.objects.filter(account=account, date__gte=date_from).update(onec_closing=None)
            continue
        later = Decimal("0")
        for item in BankDay.objects.filter(account=account, date__gte=date_from).order_by("-date"):
            item.onec_closing = current - later
            item.onec_read_at = now
            item.save(update_fields=["onec_closing", "onec_read_at"])
            later += (item.onec_in or Decimal("0")) - (item.onec_out or Decimal("0"))
            balances += 1
    partners = {}
    try:
        from .catalog_sync import _read_partner_balances

        _read_partner_balances(connector, partners)
    except Exception:  # soldurile partenerilor nu opresc citirea extraselor
        partners = {}
    return {
        "linked_accounts": linked, "statements": len(statements), "days": len(seen), "balances": balances,
        "rows_only_in_1c": extra, "partner_balances": partners.get("partner_balances", 0),
        "last_day": {a.name: str(last_onec_day(a) or "") for a in accounts.values()},
    }


def _partner_code(company, partner_id):
    item = ExchangeItem.objects.filter(company=company, kind="partner", object_id=partner_id).exclude(code_1c="").first()
    return item.code_1c if item else ""


def day_problems(company, account, day, lines):
    """Tot ce trebuie sa fie in regula inainte ca ziua sa plece in 1C."""
    problems = []
    if not account.onec_code:
        problems.append(f"Contul {account.name} nu e găsit în 1C după IBAN.")
    if not account.onec_account:
        problems.append(f"Alege contul contabil din 1C pentru {account.name}.")
    elif not ACCOUNT_CODE.match(account.onec_account):
        problems.append(f"Contul contabil 1C „{account.onec_account}” pentru {account.name} nu e valid.")
    for line in lines:
        label = f"{line.number or line.counterparty or line.amount}"
        if line.state not in READY_STATES:
            problems.append(f"Rândul {label}: alege partenerul sau articolul.")
        if not line.corr_account:
            problems.append(f"Rândul {label}: lipsește contul 1C.")
        elif not ACCOUNT_CODE.match(line.corr_account):
            problems.append(f"Rândul {label}: contul 1C „{line.corr_account}” nu e valid.")
        elif needs_partner(line.corr_account):
            if not line.partner_id:
                problems.append(f"Rândul {label}: contul {line.corr_account} cere partener.")
            elif not _partner_code(company, line.partner_id):
                problems.append(f"Rândul {label}: partenerul {line.partner.name} nu e încă în 1C.")
        if line.onec_state == "diff":
            problems.append(f"Rândul {label}: în 1C e cu altă sumă. Verifică în 1C.")
    from bank.journal import maib_consistent

    if maib_consistent(account, day) is False:
        problems.append(f"Extrasul din maib pentru {day:%d.%m.%Y} nu e complet: soldurile nu se leagă nici cu zilele vecine.")
    return problems


def _row(company, account, line):
    currency = account.currency_list[0]
    amount = abs(line.amount)
    rate = Decimal("1") if currency == "MDL" else rate_for(currency, line.date)
    if rate is None:
        raise ValueError(f"Nu găsesc cursul {currency} pentru {line.date:%d.%m.%Y}.")
    lei = (amount * rate).quantize(CENT)
    partner = needs_partner(line.corr_account)
    return {
        "corr": line.corr_account,
        "sub_kind": "Контрагенты" if partner else line.sub_kind,
        "sub_code": _partner_code(company, line.partner_id) if partner else line.sub_code,
        "sub2_kind": line.sub2_kind, "sub2_code": line.sub2_code,
        "in": amount if line.amount > 0 else Decimal("0"), "out": amount if line.amount < 0 else Decimal("0"),
        "in_lei": lei if line.amount > 0 else Decimal("0"), "out_lei": lei if line.amount < 0 else Decimal("0"),
        "comment": line.purpose, "number": line.number or (line.transaction_id[-15:] if line.transaction_id else ""),
        "cashflow_code": line.cashflow_code,
    }


def _open_lines(account, day):
    lines = BankLine.objects.filter(bank_import__account=account, date=day).exclude(state=BankLine.IGNORED)
    return list(lines.exclude(onec_state="in1c").select_related("partner"))


def pending_days(company=None):
    """Zilele cu randuri gata care nu sunt inca in 1C."""
    from bank.cutover import exclude_closed

    lines = exclude_closed(BankLine.objects.filter(state__in=READY_STATES).exclude(onec_state="in1c"), "bank_import__account__company")
    lines = lines.select_related("bank_import__account").filter(bank_import__account__in=main_accounts(company))
    return sorted({(line.bank_import.account_id, line.date) for line in lines}, key=lambda pair: (pair[1], pair[0]))


def check(company):
    """Verificarea dinainte de trimitere, pentru ecran: ziua si ce o opreste."""
    result = []
    for account_id, day in pending_days(company):
        account = MoneyAccount.objects.get(pk=account_id)
        lines = _open_lines(account, day)
        problems = day_problems(company, account, day, lines)
        result.append({"account": account.name, "account_id": account.id, "date": str(day), "lines": len(lines), "problems": problems})
    return result


def push(company, connector, params=None):
    """Trimite in 1C zilele fara probleme, apoi le citeste inapoi si compara soldurile."""
    report = {"sent": [], "skipped": [], "errors": [], "checks": []}
    days = pending_days(company)
    params = params or {}
    if params.get("accounts"):
        chosen = {int(a) for a in params["accounts"]}
        days = [(a, d) for a, d in days if a in chosen]
    if params.get("days"):
        wanted = set(params["days"])
        days = [(a, d) for a, d in days if f"{a}|{d}" in wanted or str(d) in wanted]
    if not days:
        return report
    link_accounts(connector)
    for account_id, day in days:
        account = MoneyAccount.objects.get(pk=account_id)
        lines = _open_lines(account, day)
        problems = day_problems(company, account, day, lines)
        if problems:
            report["skipped"].append({"account": account.name, "date": str(day), "problems": problems})
            continue
        try:
            data = {
                "date": day, "company_account_code": account.onec_code, "bank_account": account.onec_account,
                "currency_code": "" if account.currency_list[0] == "MDL" else account.currency_list[0],
                "rows": [_row(company, account, line) for line in lines],
            }
            number = connector.save_statement(data)
        except Exception as error:  # o zi refuzata nu le opreste pe celelalte
            report["errors"].append({"account": account.name, "date": str(day), "message": str(error)[:300]})
            continue
        for line in lines:
            line.onec_state, line.onec_doc = "in1c", str(number)[:30]
            line.save(update_fields=["onec_state", "onec_doc"])
        report["sent"].append({"account": account.name, "date": str(day), "rows": len(lines), "document": str(number)})
    if report["sent"]:
        first, last = days[0][1], days[-1][1]
        read(company, connector, first, last)
        report["checks"] = verify(first, last)
        # Ziua trimisa si potrivita se inchide: de acum se schimba doar prin „Redeschide ziua”.
        names = {a.name: a.id for a in MoneyAccount.objects.filter(kind="bank")}
        now = timezone.now()
        for check in report["checks"]:
            if check["ok"]:
                BankDay.objects.filter(account_id=names.get(check["account"]), date=check["date"]).update(locked=True, locked_at=now)
    return report


def import_rules(company, connector):
    from bank.rules import import_onec

    rows = connector.bank_rules()
    return {"read": len(rows), "rules": import_onec(rows, company)}


def verify(date_from, date_to):
    """Dupa trimitere: in 1C trebuie sa fie aceleasi sume ca in DM, iar soldul din 1C ca in maib."""
    rows = []
    for item in BankDay.objects.filter(date__range=(date_from, date_to)).select_related("account").order_by("date", "account_id"):
        lines = BankLine.objects.filter(bank_import__account=item.account, date=item.date).exclude(state=BankLine.IGNORED)
        dm_in = sum((line.amount for line in lines if line.amount > 0), Decimal("0"))
        dm_out = sum((-line.amount for line in lines if line.amount < 0), Decimal("0"))
        problems = []
        if item.onec_doc and (item.onec_in, item.onec_out) != (dm_in, dm_out):
            problems.append(f"În 1C: intrări {item.onec_in}, ieșiri {item.onec_out}; în DM: {dm_in}, {dm_out}.")
        if not item.onec_doc and lines.exists():
            problems.append("Ziua nu e în 1C.")
        mdl = item.account.currency_list[0] == "MDL"
        if mdl and item.closing is not None and item.onec_closing is not None and item.closing != item.onec_closing:
            problems.append(f"Soldul din 1C {item.onec_closing} nu e egal cu soldul din maib {item.closing}.")
        rows.append({"account": item.account.name, "date": str(item.date), "ok": not problems, "problems": problems})
    return rows
