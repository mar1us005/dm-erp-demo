"""Jurnalul de banca: un rand pe zi si pe cont, ca documentul „Выписки банка” din 1C.

Contul corespondent vine din regulile contabile (`rules.py`), ca in procesarea de incarcare din 1C (ЗагрузкаИзExim);
taxele /P102/ primesc subconto-ul dupa textul platii.
"""
import logging
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal

from django.db import transaction

from cash.models import MoneyAccount
from partners.models import Contract

from .models import BankDay, BankLine, Cutover

log = logging.getLogger(__name__)
ZERO = Decimal("0.00")
# Textul platii /P102/ (buget) -> contul din 1C, in ordinea din procesarea 1C.
TAXES = [
    ("impozit pe venitul retinut la sursa de plata", "534.7", "8/2/13"),
    ("taxa pe valoarea adaugata", "534.2", "3"),
    ("prime de asigurare obligatorie de asistenta medicala", "533.3", "9/3"),
    ("contributii de asigurari sociale de stat obligatorii virate de angajatori", "533.1", "9/11"),
    ("contributii individuale de asigurari sociale de stat obligatorii", "533.4", "9/12"),
    ("impozit pe venitul retinut din salariu", "534.7", "8/1"),
]
# Conturile care au partenerul ca subconto in 1C.
PARTNER_ACCOUNTS = ("221", "521", "222", "522", "224", "523")


def needs_partner(account):
    return account.split(".")[0] in PARTNER_ACCOUNTS


def guess_subconto(line):
    """Subconto-ul din 1C pentru conturile fara partener, ca in procesarea ЗагрузкаИзExim."""
    text = f"{line.purpose} {line.counterparty}".lower()
    for words, account, tax in TAXES:
        if line.corr_account == account and words in text:
            return ("Налоги", tax, "", "")
    return ("", "", "", "")


def guess_contract(line):
    """Contractul de banca al partenerului, daca e unul singur deschis (sau cel principal)."""
    if not line.partner_id:
        return None
    contracts = list(Contract.objects.filter(partner_id=line.partner_id, kind=Contract.BANK, closed=False))
    if len(contracts) == 1:
        return contracts[0]
    return next((c for c in contracts if c.is_main), None)


def fill(line, all_rules=None):
    """Completeaza ce lipseste, in ordine: transferul propriu, regulile contabile, contractul, factura achitata.
    Ce a ales omul ramane."""
    from . import rules

    account = line.bank_import.account
    rules.detect_transfer(line, account)
    rules.apply_rules(line, account, all_rules)
    if line.contract_id and line.contract.partner_id != line.partner_id:
        line.contract = None
    if line.contract_id is None:
        line.contract = guess_contract(line)
    if line.corr_account and not needs_partner(line.corr_account) and not line.sub_kind:
        line.sub_kind, line.sub_code, line.sub2_kind, line.sub2_code = guess_subconto(line)
    if line.invoice_id and line.invoice.partner_id != line.partner_id:
        line.invoice = None
    if line.invoice_id is None and line.state != BankLine.POSTED:
        line.invoice = rules.guess_invoice(line)
    if line.transfer and line.pair_id is None:
        line.pair = rules.find_pair(line, account)


def is_ready(line):
    return bool(line.partner_id or line.category_id or line.transfer)


def _accounts(company=None, account=None):
    accounts = MoneyAccount.objects.filter(kind="bank")
    if company is not None:
        accounts = accounts.filter(company=company)
    if account:
        accounts = accounts.filter(pk=account)
    return list(accounts.order_by("name"))


def journal(company=None, account=None, date_from=None, date_to=None):
    accounts = {a.id: a for a in _accounts(company, account)}
    lines = BankLine.objects.filter(bank_import__account_id__in=accounts)
    days = BankDay.objects.filter(account_id__in=accounts)
    if date_from:
        lines, days = lines.filter(date__gte=date_from), days.filter(date__gte=date_from)
    if date_to:
        lines, days = lines.filter(date__lte=date_to), days.filter(date__lte=date_to)
    empty = {"in": ZERO, "out": ZERO, "lines": 0, "new": 0, "ready": 0, "posted": 0, "ignored": 0, "in1c": 0, "day": None}
    rows = defaultdict(lambda: dict(empty))
    for line in lines.values("bank_import__account_id", "date", "amount", "state", "onec_state"):
        row = rows[(line["bank_import__account_id"], line["date"])]
        if line["state"] != BankLine.IGNORED:
            row["in" if line["amount"] > 0 else "out"] += abs(line["amount"])
        row["lines"] += 1
        row[line["state"]] += 1
        row["in1c"] += line["onec_state"] == "in1c"
    for item in days:
        rows[(item.account_id, item.date)]["day"] = item
    starts = {item.company_id: item.day for item in Cutover.objects.all()}
    result = []
    for (account_id, day), row in sorted(rows.items(), key=lambda pair: (pair[0][1], accounts[pair[0][0]].name), reverse=True):
        bank = row["day"]
        opening = bank.opening if bank else None
        closing = bank.closing if bank else None
        expected = None if opening is None else opening + row["in"] - row["out"]
        account_obj = accounts[account_id]
        result.append({
            "account": account_id, "account_name": account_obj.name, "iban": account_obj.iban,
            "currency": account_obj.currency_list[0], "date": day,
            "opening": opening, "in": row["in"], "out": row["out"], "closing": closing,
            # Soldul final din banca trebuie sa iasa din soldul initial si randurile aduse.
            "mismatch": closing is not None and expected is not None and expected != closing and maib_consistent(account_obj, day) is False,
            "lines": row["lines"], "new": row["new"], "ready": row["ready"], "posted": row["posted"], "ignored": row["ignored"],
            "in1c": row["in1c"],
            "onec_doc": bank.onec_doc if bank else "",
            "onec_in": bank.onec_in if bank else None,
            "onec_out": bank.onec_out if bank else None,
            "onec_closing": bank.onec_closing if bank else None,
            "onec_read": bool(bank and bank.onec_read_at),
            "locked": bool(bank and bank.locked),
            # Ziua dinaintea trecerii pe DM a ramas in 1C: nu se mai inregistreaza si nu se mai trimite.
            "closed": account_obj.company_id in starts and day < starts[account_obj.company_id],
            # Soldul din 1C (lei) se compara cu maib doar la conturile in lei.
            "onec_match": _onec_match(bank, closing, account_obj),
        })
    return result


WINDOW = 7


def maib_consistent(account, day):
    """Extrasul din maib se leaga in jurul zilei: de la soldul initial al unei zile pana la soldul final al alteia,
    toate tranzactiile dintre ele dau diferenta. maib pune unele plati la data documentului, iar soldul la data
    inregistrarii, asa ca o zi singura poate sa nu se lege, dar fereastra de zile vecine se leaga.
    None: banca n-a dat soldurile zilei."""
    near = BankDay.objects.filter(account=account, date__range=(day - timedelta(days=2 * WINDOW), day + timedelta(days=2 * WINDOW)))
    days = {d.date: d for d in near.exclude(opening=None).exclude(closing=None)}
    if day not in days:
        return None
    ordered = sorted(days)
    index = ordered.index(day)
    lines = BankLine.objects.filter(bank_import__account=account, date__range=(ordered[0], ordered[-1])).exclude(state=BankLine.IGNORED)
    sums = defaultdict(lambda: ZERO)
    for line in lines.values("date", "amount"):
        sums[line["date"]] += line["amount"]
    for start in range(index, max(-1, index - WINDOW), -1):
        for end in range(index, min(len(ordered), index + WINDOW)):
            first, last = ordered[start], ordered[end]
            total = sum((amount for when, amount in sums.items() if first <= when <= last), ZERO)
            if days[first].opening + total == days[last].closing:
                return True
    return False


def _onec_match(bank, closing, account):
    if not (bank and bank.onec_closing is not None and closing is not None and account.currency_list[0] == "MDL"):
        return None
    return bank.onec_closing == closing


def day_lines(account, day):
    return (
        BankLine.objects.filter(bank_import__account=account, date=day)
        .select_related("partner", "category", "document", "contract")
        .order_by("-amount", "id")
    )


def save_day(account, day, opening, closing):
    BankDay.objects.update_or_create(account=account, date=day, defaults={"opening": opening, "closing": closing})


MAX_DAYS = 92


def start_day(account, today, days=3):
    """De unde se cere extrasul: de la ziua de dupa ultimul extras din 1C, dar cel putin ultimele zile."""
    from sync1c.bank import last_onec_day

    start = today - timedelta(days=days)
    last = last_onec_day(account)
    if last is not None:
        start = min(start, last + timedelta(days=1))
    start = max(start, today - timedelta(days=MAX_DAYS))
    # Dupa trecerea pe DM nu se mai cer zile dinaintea ei.
    cutover = Cutover.objects.filter(company=account.company_id).first()
    return max(start, cutover.day) if cutover else start


def pull_all(days=3, today=None, transport=None, user=None, since=None):
    """Extrasele din maib pentru toate conturile legate: ultimele zile, ca sa prinda si weekendul.

    Aceeasi tranzactie nu se aduce de doua ori; o eroare la un cont nu le opreste pe celelalte."""
    from . import maib

    if not maib.is_configured():
        return []
    today = today or date.today()
    summary = []
    company = maib.maib_company()
    if company is not None:
        try:
            maib.link_accounts(company, transport)
        except Exception as error:  # fara lista de conturi se aduc extrasele conturilor deja legate
            log.warning("Conturile maib nu s-au putut citi: %s", error)
    try:
        maib.refresh_balances(transport)
    except Exception as error:  # soldul curent nu opreste extrasele
        log.warning("Soldurile maib nu s-au putut citi: %s", error)
    for account in MoneyAccount.objects.filter(kind="bank").exclude(bank_ref="").order_by("id"):
        try:
            with transaction.atomic():
                start = start_day(account, today, days)
                if since is not None:
                    # Din ecran: cel putin de la inceputul perioadei alese.
                    start = max(min(start, since), today - timedelta(days=MAX_DAYS))
                item = maib.import_statement(account, start, today, user=user, transport=transport, keep_empty=False)
            summary.append({"account": account.id, "name": account.name, "new": item.lines.count() if item else 0, "error": ""})
        except Exception as error:  # fiecare cont separat; mesajul ajunge in jurnal si in raspuns
            log.warning("Extrasul maib pentru %s nu s-a adus: %s", account.name, error)
            summary.append({"account": account.id, "name": account.name, "new": 0, "error": str(error)})
    return summary


def post_day(account, day, user=None):
    from .statements import post_line

    posted = 0
    for line in day_lines(account, day).filter(state=BankLine.READY).order_by("-amount", "id"):
        with transaction.atomic():
            post_line(line, user)
        posted += 1
    return posted

