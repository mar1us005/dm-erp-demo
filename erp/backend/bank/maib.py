"""Legatura cu maib business: conturile, soldurile si extrasele firmei, doar citire.

Autentificarea e OAuth client_credentials. Client Secret sta doar in .env pe server si nu ajunge niciodata
in raspunsuri, mesaje de eroare sau jurnale. Ordinele de plata nu se trimit de aici.
"""
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from functools import partial
from pathlib import Path
from xml.sax.saxutils import escape

from defusedxml import ElementTree as SafeTree
from defusedxml.common import DefusedXmlException
from django.conf import settings
from django.db import transaction

from cash.models import MoneyAccount
from cash.services import balances as dm_balances
from config.envfile import set_values
from core.exceptions import BusinessError

from .models import BankImport, BankLine

HOSTS = {
    False: ("https://business-sso.maib.md", "https://business-api.maib.md"),
    True: ("https://test-business-sso.maib.md", "https://test-bb-transfers-gateway.maib.md"),
}
GROUPS = ("Operational", "Deposit", "Card", "Loan")
USER_AGENT = "DM-ERP/1.0"
IBAN = re.compile(r"^[A-Z]{2}\d{2}[A-Z0-9]{10,30}$")
_tokens = {}


class MaibError(Exception):
    """maib nu a raspuns sau a refuzat cererea."""


def is_configured():
    return bool(settings.MAIB_CLIENT_ID and settings.MAIB_CLIENT_SECRET)


def access_info():
    return {"client_id": settings.MAIB_CLIENT_ID, "has_secret": bool(settings.MAIB_CLIENT_SECRET), "test": settings.MAIB_TEST}


def save_access(client_id, secret, test=False):
    """Secretul gol pastreaza secretul salvat."""
    client_id, secret = (client_id or "").strip(), (secret or "").strip()
    secret = secret or settings.MAIB_CLIENT_SECRET
    if not client_id or not secret:
        raise BusinessError("Completează Client ID și Client Secret.")
    if any(mark in client_id + secret for mark in "\r\n="):
        raise BusinessError("Client ID și Client Secret se copiază exact, pe un singur rând.")
    path = Path(os.environ.get("ERP_ENV_FILE", ""))
    if not path.is_file():
        raise BusinessError("Fișierul de setări nu există pe acest calculator.")
    test = bool(test)
    set_values(path, {"MAIB_CLIENT_ID": client_id, "MAIB_CLIENT_SECRET": secret, "MAIB_TEST": "1" if test else "0"})
    settings.MAIB_CLIENT_ID, settings.MAIB_CLIENT_SECRET, settings.MAIB_TEST = client_id, secret, test
    _tokens.clear()
    return access_info()


def _http(url, data, headers):
    request = urllib.request.Request(url, data=data, headers={**headers, "User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            return response.read().decode("utf-8")
    except urllib.error.HTTPError as error:
        if error.code in (400, 401, 403):
            raise MaibError("maib a refuzat accesul. Verifică Client ID, Client Secret și mediul (test sau real).") from None
        raise MaibError(f"maib a răspuns cu eroare HTTP {error.code}.") from None
    except OSError:
        raise MaibError("maib nu răspunde. Verifică dacă serverul are acces la internet.") from None


class MaibClient:
    def __init__(self, client_id, secret, test=False, transport=None, scope="payments_gateway"):
        self.client_id, self.secret, self.scope = client_id, secret, scope
        self.sso, self.api = HOSTS[bool(test)]
        self.transport = transport or _http

    def token(self):
        key = (self.sso, self.client_id)
        cached = _tokens.get(key)
        if cached and cached[1] > time.monotonic():
            return cached[0]
        body = urllib.parse.urlencode({
            "grant_type": "client_credentials", "client_id": self.client_id, "client_secret": self.secret, "scope": self.scope,
        }).encode()
        answer = self.transport(f"{self.sso}/connect/token", body, {"Content-Type": "application/x-www-form-urlencoded"})
        try:
            data = json.loads(answer)
            token, lifetime = data["access_token"], int(data.get("expires_in") or 300)
        except (ValueError, KeyError, TypeError):
            raise MaibError("Răspuns necunoscut de la maib la autentificare.") from None
        _tokens[key] = (token, time.monotonic() + max(lifetime - 60, 30))
        return token

    def call(self, path, xml):
        headers = {"Content-Type": "application/xml", "Accept": "application/xml", "Authorization": f"Bearer {self.token()}"}
        answer = self.transport(f"{self.api}/api/{path}", f'<?xml version="1.0" encoding="utf-8"?>{xml}'.encode(), headers)
        try:
            return SafeTree.fromstring(answer or "", forbid_dtd=True)
        except (DefusedXmlException, SyntaxError, ValueError):
            raise MaibError("Răspuns necunoscut de la maib.") from None

    def accounts(self):
        root = self.call("customer-accounts-queries", "<root></root>")
        return [
            {
                "group": group.tag, "number": item.get("value", ""), "name": _text(item, "Name"),
                "iban": _text(item, "IbanCode").replace(" ", "").upper(), "currency": _text(item, "Currency"),
                "status": _text(item, "Status"), "pan": _text(item, "Pan"),
            }
            for group in root for item in group if item.tag == "Account"
        ]

    def balances(self, numbers, group="Operational"):
        accounts = "".join(f"<Account>{escape(number)}</Account>" for number in numbers)
        root = self.call("account-balance-queries", f"<root><{group}>{accounts}</{group}></root>")
        found = {}
        for item in root.iter("Account"):
            found[item.get("value", "")] = {
                "currency": _text(item, "Currency"),
                "available": _amount(_text(item, "AvailableBalance") or _text(item, "AccountBalance") or _text(item, "LedgerAmount")),
                "ledger": _amount(_first(item, "LedgerBalance", "LegderBalance", "LedgerAmount", "AccountBalance")),
                "blocked": _amount(_text(item, "BlockedBalance")),
            }
        return found

    def statement(self, number, date_from, date_to, group="Operational"):
        root = self.call(
            "account-statement-queries",
            f"<root><{group}><Account>{escape(number)}</Account></{group}>"
            f"<Date><From>{date_from:%Y%m%d}</From><To>{date_to:%Y%m%d}</To></Date><ChargeAgreed>Y</ChargeAgreed></root>",
        )
        account = next(root.iter("Account"), None)
        if account is None:
            return {"currency": "", "opening": None, "closing": None, "message": "", "rows": []}
        rows, days = [], {}
        for day in account.iter("Date"):
            when = _day(day.get("value"))
            if when is None:
                continue
            opening, closing = _text(day, "InitialBalance"), _text(day, "FinalBalance")
            if opening or closing:
                days[when] = (_amount(opening) if opening else None, _amount(closing) if closing else None)
            for item in day.iter("Transaction"):
                amount = _amount(_text(item, "TransactionAmount")).copy_abs()
                party = item.find("ContraParty")
                label = (party.get("value", "") if party is not None else "").strip()
                rows.append({
                    "date": when,
                    "amount": -amount if _text(item, "CreditOrDebit").upper() == "D" else amount,
                    "counterparty": "" if IBAN.match(label.replace(" ", "").upper()) else label,
                    "iban": label.replace(" ", "").upper() if IBAN.match(label.replace(" ", "").upper()) else "",
                    "fiscal_code": re.sub(r"\D", "", _text(party, "FiscalCode") if party is not None else ""),
                    "purpose": _text(item, "PaymentDestination"),
                    "number": _text(item, "DocumentNumber"),
                    "transaction_id": _text(item, "TransactionId"),
                })
        balance = account.find("Balance")
        edges = {name: balance.find(name) if balance is not None else None for name in ("Initial", "Final")}
        return {
            "currency": _text(account, "Currency"),
            "opening": _amount(_text(edges["Initial"], "Value")) if edges["Initial"] is not None else None,
            "closing": _amount(_text(edges["Final"], "Value")) if edges["Final"] is not None else None,
            "message": _text(account, "Message"),
            "rows": rows,
            "days": days,
        }


def _text(node, name):
    item = node.find(name) if node is not None else None
    return (item.text or "").strip() if item is not None else ""


def _first(node, *names):
    return next((_text(node, name) for name in names if _text(node, name)), "")


def _amount(value):
    try:
        return Decimal((value or "0").replace(",", ".").replace(" ", "")).quantize(Decimal("0.01"))
    except InvalidOperation:
        return Decimal("0.00")


def _day(value):
    try:
        return datetime.strptime((value or "").strip(), "%Y%m%d").date()
    except ValueError:
        return None


def client(transport=None):
    if not is_configured():
        raise BusinessError("Completează accesul la maib în Service → maib business.")
    return MaibClient(settings.MAIB_CLIENT_ID, settings.MAIB_CLIENT_SECRET, settings.MAIB_TEST, transport)


def _answers(work):
    try:
        return work()
    except MaibError as error:
        raise BusinessError(str(error)) from None


def _usable(item):
    return bool(item["number"]) and item["status"].upper() not in ("CLOSED", "BLOCKED")


def link_accounts(company, transport=None, add_missing=True):
    """Conturile din maib, legate de conturile DM dupa IBAN sau dupa numarul contului.

    maib arata contul de card si intre conturile curente (cu IBAN) si intre carduri (cu PAN): e acelasi cont,
    deci in DM ramane unul singur, marcat card. Conturile lipsa se adauga singure, cu valuta lor;
    cele inchise sau blocate, depozitele si creditele nu se adauga."""
    found = _answers(lambda: client(transport).accounts())
    banks = list(MoneyAccount.objects.filter(company=company, kind="bank").order_by("id"))
    by_iban = {a.iban.replace(" ", "").upper(): a for a in banks if a.iban}
    by_number = {}
    for account in sorted(banks, key=lambda a: (not a.iban, a.id)):  # la dubluri, contul cu IBAN si cel mai vechi
        if account.bank_ref:
            by_number.setdefault(account.bank_ref, account)
    pans = {}
    for item in found:
        if item["group"] == "Card" and item["pan"]:
            pans.setdefault(item["number"], [])
            if item["pan"] not in pans[item["number"]]:
                pans[item["number"]].append(item["pan"])
    rows, done = [], {}
    # Intai conturile curente, apoi cardurile: un card al carui cont exista deja doar il marcheaza.
    for item in sorted(found, key=lambda row: row["group"] != "Operational"):
        if item["group"] not in ("Operational", "Card"):
            rows.append({**item, "linked": None})
            continue
        account = done.get(item["number"]) or by_number.get(item["number"]) or (by_iban.get(item["iban"]) if item["iban"] else None)
        added = False
        if account is None and add_missing and _usable(item):
            account = add_account(company, {**item, "pan": ",".join(pans.get(item["number"], []))})
            added = True
            by_number[item["number"]] = account
        if account is not None:
            changes = {"bank_ref": item["number"], "card_pan": ",".join(pans.get(item["number"], [])) or account.card_pan}
            if item["group"] == "Operational" or not account.bank_group:
                changes["bank_group"] = item["group"]
            changed = [name for name, value in changes.items() if getattr(account, name) != value]
            for name in changed:
                setattr(account, name, changes[name])
            if changed:
                account.save(update_fields=changed)
            done[item["number"]] = account
        if item["group"] == "Card" and item["number"] in [row["number"] for row in rows if row["group"] == "Operational"]:
            continue  # acelasi cont e deja in lista, ca cont curent
        rows.append({**item, "added": added, "linked": {"id": account.id, "name": account.name} if account else None})
    return rows


def account_label(currency, iban, number, card):
    tail = (iban or number)[-4:]
    return f"maib {'card' if card else 'curent'} {currency} ··{tail}"


def add_account(company, item):
    """Contul maib devine cont bancar in DM, cu valuta lui. Contul curent are IBAN; cardul poate veni doar cu numar."""
    iban = (item.get("iban") or "").replace(" ", "").upper()
    number = (item.get("number") or "")[:34]
    group = item.get("group") or "Operational"
    if not iban and not number:
        raise BusinessError("Contul nu are nici IBAN, nici număr.")
    if iban and MoneyAccount.objects.filter(company=company, iban__iexact=iban).exists():
        raise BusinessError("Contul cu acest IBAN există deja în DM.")
    if number and MoneyAccount.objects.filter(company=company, bank_ref=number).exists():
        raise BusinessError("Contul există deja în DM.")
    currency = (item.get("currency") or "MDL").upper()[:3]
    pan = (item.get("pan") or "")[:40]
    return MoneyAccount.objects.create(
        company=company, kind="bank", name=account_label(currency, iban, number, bool(pan) or group == "Card"),
        iban=iban, bank_name="maib", bank_ref=number, bank_group=group, card_pan=pan, currencies=[currency], allow_negative=True,
    )


def refresh_balances(transport=None):
    """Soldul curent din maib pe fiecare cont legat; se pastreaza pe cont, si pentru cardurile fara tranzactii."""
    from django.utils import timezone

    accounts = list(MoneyAccount.objects.filter(kind="bank").exclude(bank_ref=""))
    if not accounts:
        return 0
    api = client(transport)
    now = timezone.now()
    saved = 0
    for group in sorted({a.bank_group or "Operational" for a in accounts}):
        mine = [a for a in accounts if (a.bank_group or "Operational") == group]
        found = _answers(partial(api.balances, [a.bank_ref for a in mine], group))
        for account in mine:
            value = found.get(account.bank_ref)
            if value is None:
                continue
            account.bank_balance, account.bank_balance_at = value["ledger"], now
            account.save(update_fields=["bank_balance", "bank_balance_at"])
            saved += 1
    return saved


def maib_company():
    """Firma conturilor maib: cea care are deja un cont legat, altfel prima firma."""
    from core.models import Company

    linked = MoneyAccount.objects.filter(kind="bank").exclude(bank_ref="").select_related("company").first()
    return linked.company if linked else Company.objects.order_by("id").first()


def compare_balances(company, transport=None):
    """Soldul din banca langa soldul din DM, pentru conturile legate."""
    accounts = [a for a in MoneyAccount.objects.filter(company=company, kind="bank").exclude(bank_ref="")]
    if not accounts:
        return []
    api = client(transport)
    found = {}
    for group in sorted({a.bank_group or "Operational" for a in accounts}):
        numbers = [a.bank_ref for a in accounts if (a.bank_group or "Operational") == group]
        found.update({(group, number): value for number, value in _answers(partial(api.balances, numbers, group)).items()})
    rows = []
    for account in accounts:
        bank = found.get((account.bank_group or "Operational", account.bank_ref))
        currency = (bank or {}).get("currency") or account.currency_list[0]
        ours = dm_balances(account).get(currency, Decimal("0.00"))
        rows.append({
            "account": account.id, "name": account.name, "iban": account.iban, "currency": currency,
            "bank": bank and {key: f"{bank[key]:.2f}" for key in ("available", "ledger", "blocked")},
            "dm": f"{ours:.2f}",
            "difference": f"{(bank['ledger'] - ours):.2f}" if bank else None,
        })
    return rows


@transaction.atomic
def import_statement(account, date_from, date_to, user=None, transport=None, keep_empty=True):
    """Extrasul din maib intra ca un import obisnuit: randurile se potrivesc, apoi le confirmi tu.

    Soldul fiecarei zile se pastreaza pentru jurnalul de banca. Fara randuri noi si cu keep_empty=False
    (aducerea automata) nu ramane niciun import gol."""
    from .journal import save_day
    from .statements import _fingerprint, match

    if account.kind != "bank" or not account.bank_ref:
        raise BusinessError("Contul nu e legat de maib. Deschide Service → maib business și verifică conturile.")
    if date_from > date_to:
        raise BusinessError("Data de început e după data de sfârșit.")
    if date_to > date.today():
        date_to = date.today()
    data = _answers(lambda: client(transport).statement(account.bank_ref, date_from, date_to, account.bank_group or "Operational"))
    result = BankImport.objects.create(
        account=account, filename=f"maib {date_from:%d.%m.%Y}–{date_to:%d.%m.%Y}", created_by=user,
    )
    for row in data["rows"]:
        if not row["amount"]:
            continue
        # Tranzactia maib are un identificator propriu: acelasi extras cerut de doua ori nu dubleaza nimic.
        key = {**row, "purpose": f"maib:{row['transaction_id']}"} if row["transaction_id"] else row
        fingerprint = _fingerprint(account, key)
        if BankLine.objects.filter(fingerprint=fingerprint).exists():
            continue
        line = BankLine(
            bank_import=result, fingerprint=fingerprint, date=row["date"], amount=row["amount"],
            counterparty=row["counterparty"][:200], fiscal_code=row["fiscal_code"][:20], iban=row["iban"][:34],
            purpose=row["purpose"][:500], number=row["number"][:30], transaction_id=row["transaction_id"][:64],
        )
        match(line)
        line.save()
    for day, (opening, closing) in data.get("days", {}).items():
        save_day(account, day, opening, closing)
    if not keep_empty and not result.lines.exists():
        result.delete()
        return None
    result.bank_opening, result.bank_closing = data["opening"], data["closing"]
    return result
