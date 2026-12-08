from decimal import Decimal

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile

from bank import statements as bank
from bank.models import BankLine
from cash.models import Category, MoneyAccount
from documents.models import Document
from insights import pnl

from .conftest import D1, D2, D3
from .helpers import api_for, user_with_role

pytestmark = pytest.mark.django_db
OUR = "MD24AG000000022512345678"

CLIENT_BANK = f"""1CClientBankExchange
ВерсияФормата=1.02
Кодировка=Windows
РасчСчет={OUR}
СекцияДокумент=Платежное поручение
Номер=15
Дата=10.01.2026
Сумма=1200.00
ПлательщикСчет=MD11AG000000000000000001
Плательщик=Client SRL
ПлательщикИНН=1003600000002
ПолучательСчет={OUR}
Получатель=Firma Test
ПолучательИНН=1000000000001
НазначениеПлатежа=Plata pentru factura FAC-000001
КонецДокумента
СекцияДокумент=Платежное поручение
Номер=16
Дата=11.01.2026
Сумма=35.50
ПлательщикСчет={OUR}
Плательщик=Firma Test
ПолучательСчет=MD00AG000000000000000099
Получатель=MAIB
НазначениеПлатежа=Comision deservire cont ianuarie
КонецДокумента
КонецФайла
"""

CSV = """Data;Debit;Credit;Contrapartida;IDNO;Destinatia platii
20.01.2026;;500,00;Client SRL;1003600000002;Achitare marfa
21.01.2026;8000,00;;Chirie Imobil SRL;1009600000001;Chirie oficiu ianuarie
"""


@pytest.fixture
def bank_account(company):
    return MoneyAccount.objects.create(company=company, name="MAIB", kind="bank", iban=OUR, allow_negative=True)


@pytest.fixture
def client(db):
    from partners.models import Partner

    return Partner.objects.create(name="Client SRL", fiscal_code="1003600000002")


def test_parse_client_bank_exchange_sets_direction():
    rows = bank.parse(CLIENT_BANK.encode("cp1251"), OUR)
    assert [row["amount"] for row in rows] == [Decimal("1200.00"), Decimal("-35.50")]
    assert rows[0]["fiscal_code"] == "1003600000002"
    assert rows[1]["purpose"].startswith("Comision")


def test_parse_csv_with_debit_credit_columns():
    rows = bank.parse(CSV.encode("utf-8"), OUR)
    assert [row["amount"] for row in rows] == [Decimal("500.00"), Decimal("-8000.00")]
    assert rows[1]["counterparty"] == "Chirie Imobil SRL"


def test_import_matches_partner_and_opex_rule(bank_account, client):
    result = bank.import_file(bank_account, CLIENT_BANK.encode("cp1251"), "extras.txt")
    lines = list(result.lines.order_by("date"))
    assert lines[0].partner == client
    assert lines[1].category.name == "Comisioane și dobânzi bancare"
    assert all(line.state == BankLine.READY for line in lines)


def test_same_statement_twice_adds_nothing(bank_account, client):
    bank.import_file(bank_account, CLIENT_BANK.encode("cp1251"), "a.txt")
    second = bank.import_file(bank_account, CLIENT_BANK.encode("cp1251"), "a.txt")
    assert second.lines.count() == 0
    assert BankLine.objects.count() == 2


def test_posting_creates_payments_and_expenses(bank_account, client):
    result = bank.import_file(bank_account, CLIENT_BANK.encode("cp1251"), "extras.txt")
    posted = bank.post_ready(result)
    assert posted == 2
    income = Document.objects.get(doc_type="cash_in")
    expense = Document.objects.get(doc_type="cash_out")
    assert income.partner == client and income.total == Decimal("1200.00") and income.status == "posted"
    assert expense.category.name == "Comisioane și dobânzi bancare" and expense.money_account == bank_account
    assert BankLine.objects.filter(state=BankLine.POSTED).count() == 2


def test_unmatched_line_waits_for_a_choice(bank_account):
    result = bank.import_file(bank_account, CSV.encode("utf-8"), "extras.csv")
    lines = {line.counterparty: line for line in result.lines.all()}
    assert lines["Client SRL"].state == BankLine.NEW
    assert lines["Chirie Imobil SRL"].category.name == "Chirie"


def test_api_upload_and_post(bank_account, client):
    api = api_for(user_with_role("contabil", "accountant"))
    upload = SimpleUploadedFile("extras.txt", CLIENT_BANK.encode("cp1251"))
    data = api.post("/api/bank/imports/", {"account": bank_account.id, "file": upload}, format="multipart").data
    assert len(data["lines"]) == 2
    assert api.post(f"/api/bank/imports/{data['id']}/post/").data == {"posted": 2}


def test_seller_cannot_import_statements(bank_account):
    seller = api_for(user_with_role("vanzator", "seller"))
    assert seller.get("/api/bank/imports/").status_code == 403


def test_monthly_pnl_net_profit(receipt, invoice, company, bank_account):
    from documents.services import post_document

    receipt(D1, "10", "60")
    invoice(D2, "4", "100")
    rent = Category.objects.get(name="Chirie")
    doc = Document.objects.create(company=company, doc_type="cash_out", date=D3, money_account=bank_account, category=rent, total=Decimal("50"))
    post_document(doc)
    month = pnl.report(2026)["months"][0]
    assert month["month"] == "2026-01"
    assert month["revenue"] == Decimal("400.00")
    assert month["gross"] == Decimal("160.00")
    assert month["opex"] == Decimal("50.00")
    assert month["net"] == Decimal("110.00")
    assert month["expenses"]["Chirie"] == Decimal("50.00")
