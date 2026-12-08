"""maib business: conturi, solduri si extrase prin API, cu o banca falsa care raspunde ca in documentatie."""
import json
from datetime import date
from decimal import Decimal

import pytest

from bank import maib
from bank.models import BankLine
from cash.models import MoneyAccount
from config.envfile import load_env
from insights.models import CurrencyRate
from partners.models import Partner

from .helpers import api_for, user_with_role

OUR = "MD11AG000000022516800000"
ACCOUNTS = f"""<root><Operational><Account value="22516850000"><Name>Cont curent</Name><IbanCode>{OUR}</IbanCode>
<Currency>MDL</Currency><Status>ACTIVE</Status></Account>
<Account value="22516850001"><Name>Cont USD</Name><IbanCode>MD22AG000000022516800001</IbanCode><Currency>USD</Currency>
<Status>ACTIVE</Status></Account></Operational><Loan /><Deposit /><Card /></root>"""
BALANCE = """<root xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"><Operational><Account value="22516850000">
<Currency>MDL</Currency><Name>FIRMA</Name><AvailableBalance>1500.50</AvailableBalance><LegderBalance>1600.50</LegderBalance>
<BlockedBalance>100</BlockedBalance><Status /></Account></Operational></root>"""
STATEMENT = """<root><Operational><Account value="22516850000"><Currency>MDL</Currency>
<Balance><Initial><Date>20261101</Date><Value>100.00</Value></Initial><Final><Date>20261102</Date><Value>1050.00</Value></Final></Balance>
<Date value="20261102"><InitialBalance>100</InitialBalance><FinalBalance>1050</FinalBalance>
<Transaction><DocumentNumber>15</DocumentNumber><ContraParty value="Client SRL"><FiscalCode>1003600000001</FiscalCode></ContraParty>
<PaymentDestination>Plata pentru FAC-000002</PaymentDestination><CreditOrDebit>C</CreditOrDebit><TransactionId>T-1</TransactionId>
<TransactionAmount>1000.00</TransactionAmount></Transaction>
<Transaction><DocumentNumber>16</DocumentNumber><ContraParty value="Necunoscut"><FiscalCode /></ContraParty>
<PaymentDestination>Comision</PaymentDestination><CreditOrDebit>D</CreditOrDebit><TransactionId>T-2</TransactionId>
<TransactionAmount>50.00</TransactionAmount></Transaction></Date><Message /></Account></Operational></root>"""


class FakeBank:
    def __init__(self, refuse=False):
        self.calls, self.refuse = [], refuse

    def __call__(self, url, data, headers):
        self.calls.append((url, data.decode(), headers))
        if url.endswith("/connect/token"):
            if self.refuse:
                raise maib.MaibError("maib a refuzat accesul. Verifică Client ID, Client Secret și mediul (test sau real).")
            return json.dumps({"access_token": "tok", "token_type": "Bearer", "expires_in": 7199})
        if url.endswith("customer-accounts-queries"):
            return ACCOUNTS
        if url.endswith("account-balance-queries"):
            return BALANCE
        return STATEMENT if "22516850000" in data.decode() else "<root><Operational /></root>"


@pytest.fixture(autouse=True)
def access(settings):
    maib._tokens.clear()
    settings.MAIB_CLIENT_ID, settings.MAIB_CLIENT_SECRET, settings.MAIB_TEST = "id-test", "secret-test", False


@pytest.fixture
def bank_account(company):
    return MoneyAccount.objects.create(company=company, name="maib lei", kind="bank", iban=OUR, allow_negative=True)


def test_token_is_asked_once_and_secret_goes_only_to_sso():
    bank = FakeBank()
    api = maib.client(bank)
    api.accounts()
    api.accounts()
    token_calls = [call for call in bank.calls if call[0].endswith("/connect/token")]
    assert len(token_calls) == 1 and token_calls[0][0] == "https://business-sso.maib.md/connect/token"
    assert "client_secret=secret-test" in token_calls[0][1]
    others = [call for call in bank.calls if not call[0].endswith("/connect/token")]
    assert all("secret-test" not in call[1] and call[2]["Authorization"] == "Bearer tok" for call in others)
    assert others[0][0] == "https://business-api.maib.md/api/customer-accounts-queries"


def test_accounts_are_linked_by_iban_and_missing_ones_added(company, bank_account):
    rows = maib.link_accounts(company, FakeBank())
    assert [(r["number"], r["currency"], r["linked"] and r["linked"]["name"], r.get("added", False)) for r in rows] == [
        ("22516850000", "MDL", "maib lei", False), ("22516850001", "USD", "maib curent USD ··0001", True),
    ]
    bank_account.refresh_from_db()
    assert bank_account.bank_ref == "22516850000"
    usd = MoneyAccount.objects.get(iban="MD22AG000000022516800001")
    assert (usd.currencies, usd.bank_ref, usd.company_id) == (["USD"], "22516850001", company.id)
    maib.link_accounts(company, FakeBank())
    assert MoneyAccount.objects.filter(kind="bank").count() == 2  # a doua oara nu se mai adauga nimic


def test_closed_accounts_are_not_added(company):
    closed = ACCOUNTS.replace("<Status>ACTIVE</Status></Account></Operational>", "<Status>CLOSED</Status></Account></Operational>")

    def bank(url, data, headers):
        return closed if url.endswith("customer-accounts-queries") else FakeBank()(url, data, headers)

    maib.link_accounts(company, bank)
    assert list(MoneyAccount.objects.filter(kind="bank").values_list("currencies", flat=True)) == [["MDL"]]


def test_unlinked_account_can_be_added(company):
    account = maib.add_account(company, {"iban": "MD22AG000000022516800001", "number": "22516850001", "currency": "USD"})
    assert (account.kind, account.currencies, account.bank_ref, account.bank_name) == ("bank", ["USD"], "22516850001", "maib")
    with pytest.raises(Exception, match="există deja"):
        maib.add_account(company, {"iban": "MD22AG000000022516800001", "currency": "USD"})


def test_balances_compare_bank_and_dm(company, bank_account):
    bank_account.bank_ref = "22516850000"
    bank_account.save()
    [row] = maib.compare_balances(company, FakeBank())
    assert row["bank"] == {"available": "1500.50", "ledger": "1600.50", "blocked": "100.00"}
    assert (row["dm"], row["difference"]) == ("0.00", "1600.50")


def test_statement_becomes_lines_to_confirm(company, bank_account):
    bank_account.bank_ref = "22516850000"
    bank_account.save()
    buyer = Partner.objects.create(name="Client SRL", fiscal_code="1003600000001")
    result = maib.import_statement(bank_account, date(2026, 11, 1), date(2026, 11, 2), transport=FakeBank())
    lines = list(result.lines.order_by("id"))
    assert [(line.amount, line.partner_id, line.state) for line in lines] == [
        (Decimal("1000.00"), buyer.id, BankLine.READY), (Decimal("-50.00"), None, BankLine.READY),
    ]
    assert lines[1].category is not None  # comisionul primeste articolul dupa regulile OPEX
    assert (lines[0].number, lines[0].transaction_id, lines[0].corr_account, lines[1].corr_account) == ("15", "T-1", "221.1", "713.9")
    assert (result.bank_opening, result.bank_closing) == (Decimal("100.00"), Decimal("1050.00"))
    again = maib.import_statement(bank_account, date(2026, 11, 1), date(2026, 11, 2), transport=FakeBank())
    assert again.lines.count() == 0


def test_statement_needs_a_linked_account(bank_account):
    with pytest.raises(Exception, match="nu e legat"):
        maib.import_statement(bank_account, date(2026, 11, 1), date(2026, 11, 2), transport=FakeBank())


def test_refused_access_is_a_clear_message(company, bank_account):
    with pytest.raises(Exception, match="refuzat accesul"):
        maib.link_accounts(company, FakeBank(refuse=True))


def test_posting_a_usd_line_keeps_the_currency(company):
    from bank.models import BankImport
    from bank.statements import post_line

    usd = MoneyAccount.objects.create(company=company, name="maib USD", kind="bank", currencies=["USD"], allow_negative=True)
    CurrencyRate.objects.create(code="USD", date=date(2026, 11, 2), rate=Decimal("17.5"))
    buyer = Partner.objects.create(name="Client SRL")
    item = BankImport.objects.create(account=usd)
    line = BankLine.objects.create(bank_import=item, fingerprint="x", date=date(2026, 11, 2), amount=Decimal("100"), partner=buyer, state=BankLine.READY)
    doc = post_line(line)
    assert (doc.currency, doc.amount_currency, doc.total) == ("USD", Decimal("100.00"), Decimal("1750.00"))


def test_only_admin_sees_and_saves_access(db, tmp_path, monkeypatch, settings):
    path = tmp_path / ".env"
    path.write_text("SECRET_KEY=pastrat\n", encoding="utf-8")
    monkeypatch.setenv("ERP_ENV_FILE", str(path))
    seller = api_for(user_with_role("ana", "seller"))
    assert seller.get("/api/bank/maib/settings/").status_code == 403
    admin = api_for(user_with_role("sef", "admin"))
    saved = admin.post("/api/bank/maib/settings/", {"client_id": "nou", "secret": "s3cr3t", "test": True}, format="json").data
    assert saved == {"client_id": "nou", "has_secret": True, "test": True}
    assert "s3cr3t" not in json.dumps(admin.get("/api/bank/maib/settings/").data)
    for name in ("MAIB_CLIENT_ID", "MAIB_CLIENT_SECRET", "MAIB_TEST"):
        monkeypatch.delenv(name, raising=False)
    load_env(path)
    import os

    assert (os.environ["MAIB_CLIENT_SECRET"], os.environ["MAIB_TEST"]) == ("s3cr3t", "1")
    assert "SECRET_KEY=pastrat" in path.read_text(encoding="utf-8")
    kept = admin.post("/api/bank/maib/settings/", {"client_id": "nou", "secret": ""}, format="json").data
    assert kept["has_secret"] and settings.MAIB_CLIENT_SECRET == "s3cr3t"


def test_statement_api(company, bank_account, monkeypatch):
    bank_account.bank_ref = "22516850000"
    bank_account.save()
    real = maib.client
    monkeypatch.setattr(maib, "client", lambda transport=None: real(FakeBank()))
    api = api_for(user_with_role("contabil", "accountant"))
    answer = api.post("/api/bank/maib/statement/", {"account": bank_account.id, "date_from": "2026-11-01", "date_to": "2026-11-02"}, format="json")
    assert answer.status_code == 201, answer.data
    assert len(answer.data["lines"]) == 2 and answer.data["bank_closing"] == "1050.00"
    bad = api.post("/api/bank/maib/statement/", {"account": bank_account.id, "date_from": ""}, format="json")
    assert bad.status_code == 400


CARDS = """<root><Operational>
<Account value="9000000001"><Name>DEMOTRADE</Name><IbanCode>MD72AG000000009000000001</IbanCode><Currency>MDL</Currency><Status>ACTIVE</Status></Account>
<Account value="90000000002"><Name>DEMOTRADE</Name><IbanCode>MD53AG000000090000000002</IbanCode><Currency>MDL</Currency><Status>ACTIVE</Status></Account>
<Account value="90000000003"><Name>DEMOTRADE</Name><IbanCode>MD46AG000000090000000003</IbanCode><Currency>MDL</Currency><Status>ACTIVE</Status></Account>
<Account value="90000000004"><Name>DEMOTRADE</Name><IbanCode>MD39AG000000090000000004</IbanCode><Currency>USD</Currency><Status>ACTIVE</Status></Account>
</Operational><Loan /><Deposit /><Card>
<Account value="90000000003"><Name>Card</Name><Currency>MDL</Currency><Status>ACTIVE</Status><Pan>1111</Pan></Account>
<Account value="90000000004"><Name>Card</Name><Currency>USD</Currency><Status>ACTIVE</Status><Pan>9758</Pan></Account>
<Account value="90000000004"><Name>Card 2</Name><Currency>USD</Currency><Status>ACTIVE</Status><Pan>0610</Pan></Account>
</Card></root>"""
CARD_ONLY = """<root><Operational /><Card><Account value="22586568001"><Name>Card USD</Name><Currency>USD</Currency>
<Status>ACTIVE</Status><Pan>5249</Pan></Account></Card></root>"""


def test_card_accounts_listed_twice_by_maib_stay_one_account(company):
    maib.link_accounts(company, lambda url, data, headers: CARDS if "customer-accounts" in url else FakeBank()(url, data, headers))
    rows = list(MoneyAccount.objects.filter(kind="bank").order_by("id").values_list("name", "bank_group", "bank_ref", "card_pan", "currencies"))
    assert rows == [
        ("maib curent MDL ··0001", "Operational", "9000000001", "", ["MDL"]),
        ("maib curent MDL ··0002", "Operational", "90000000002", "", ["MDL"]),
        ("maib card MDL ··0003", "Operational", "90000000003", "1111", ["MDL"]),
        ("maib card USD ··0004", "Operational", "90000000004", "9758,0610", ["USD"]),
    ]
    again = maib.link_accounts(company, lambda url, data, headers: CARDS if "customer-accounts" in url else FakeBank()(url, data, headers))
    assert MoneyAccount.objects.filter(kind="bank").count() == 4 and len(again) == 4
    assert MoneyAccount.objects.get(bank_ref="90000000004").is_card


def test_card_without_current_account_is_added_and_asked_as_card(company):
    asked = []

    def bank(url, data, headers):
        asked.append(data.decode())
        if url.endswith("customer-accounts-queries"):
            return CARD_ONLY
        return FakeBank()(url, data, headers)

    maib.link_accounts(company, bank)
    card = MoneyAccount.objects.get(bank_ref="22586568001")
    assert (card.name, card.bank_group, card.card_pan) == ("maib card USD ··8001", "Card", "5249")
    maib.import_statement(card, date(2026, 11, 1), date(2026, 11, 2), transport=bank)
    assert "<Card><Account>22586568001</Account></Card>" in asked[-1]


def test_current_bank_balance_is_kept_on_each_account(company, bank_account):
    bank_account.bank_ref = "22516850000"
    bank_account.save()
    assert maib.refresh_balances(FakeBank()) == 1
    bank_account.refresh_from_db()
    assert bank_account.bank_balance == Decimal("1600.50") and bank_account.bank_balance_at is not None
