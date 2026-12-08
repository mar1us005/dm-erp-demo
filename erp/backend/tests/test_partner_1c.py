"""Fisa partenerului ca in 1C: tipul, adresele, telefoanele, nerezidentul, bancile si conturile bancare."""
import pytest

from partners.models import Bank, BankAccount, Partner
from sync1c.models import ExchangeItem

from .helpers import api_for, user_with_role
from .test_sync1c_direct import onec_settings, run  # noqa: F401
from .test_sync_lists import Lists

pytestmark = pytest.mark.django_db

IBAN = "MD24AG000900000000000006"


class Partners1C(Lists):
    def __init__(self):
        super().__init__()
        self.bank_rows = [{"code": "B1", "name": "Moldova Agroindbank", "bic": "AGRNMD2X", "swift": "AGRNMD2X", "address": "Chișinău"}]
        first = self.partners_rows[0]
        first.update({
            "kind": "organization", "postal_address": "Chișinău, cp 12", "phones": "022 000 000", "non_resident": False,
            "city": "Chișinău",
            "accounts": [{"code": "1", "name": "Client Unu 1", "account": IBAN, "account2": "", "bank": "B1", "main": True}],
        })

    def banks(self):
        return list(self.bank_rows)

    def save_partner(self, code, data):
        self.saved_partners.append((code, data))
        return code or f"NEWC.{len(self.saved_partners)}"


@pytest.fixture
def onec():
    return Partners1C()


@pytest.fixture
def api():
    return api_for(user_with_role("contabil", "accountant"))


@pytest.fixture
def bank(db):
    return Bank.objects.create(name="Moldova Agroindbank", bic="AGRNMD2X", code_1c="B1")


def test_partner_with_accounts_like_1c(api, bank):
    body = {
        "name": "ALFA GRUP SRL", "fiscal_code": "1009900000055", "vat_code": "0000002",
        "address": "mun. Chisinau, str. Tighina 20, of. 18", "postal_address": "", "phone": "022 111 222",
        "non_resident": False,
        "accounts": [
            {"name": "ALFA GRUP SRL 1", "account": IBAN, "bank": bank.id, "main": True},
            {"name": "ALFA GRUP SRL 2", "account": "MD11VI000000000000000002", "bank": None, "main": False},
        ],
    }
    response = api.post("/api/partners/", body, format="json")
    assert response.status_code == 201, response.data
    partner = Partner.objects.get(pk=response.data["id"])
    assert partner.kind == Partner.ORGANIZATION
    assert partner.iban == IBAN
    assert partner.accounts.count() == 2
    assert response.data["accounts"][0]["bank_name"] == "Moldova Agroindbank"


def test_kind_follows_fiscal_code(api):
    person = api.post("/api/partners/", {"name": "Ion Popescu", "fiscal_code": "2001234567890"}, format="json").data
    assert person["kind"] == Partner.PERSON
    firm = api.post("/api/partners/", {"name": "Firma", "fiscal_code": "1003600000001", "kind": "person"}, format="json").data
    assert firm["kind"] == Partner.PERSON  # ales explicit, ramane


def test_only_one_main_account(api, bank):
    partner = Partner.objects.create(name="P")
    accounts = [
        {"name": "1", "account": IBAN, "bank": bank.id, "main": True},
        {"name": "2", "account": "MD11VI000000000000000002", "main": True},
    ]
    response = api.patch(f"/api/partners/{partner.id}/", {"accounts": accounts}, format="json")
    assert response.status_code == 400


def test_edit_keeps_account_ids(api, bank):
    partner = Partner.objects.create(name="P")
    account = BankAccount.objects.create(partner=partner, name="P 1", account=IBAN, bank=bank, main=True, code_1c="7")
    response = api.patch(
        f"/api/partners/{partner.id}/",
        {"accounts": [{"id": account.id, "name": "P 1", "account": IBAN, "bank": bank.id, "main": True}]},
        format="json",
    )
    assert response.status_code == 200, response.data
    assert BankAccount.objects.get(pk=account.pk).code_1c == "7"


def test_banks_and_suggestion(api, bank):
    other = Partner.objects.create(name="Altul")
    BankAccount.objects.create(partner=other, name="Altul 1", account=IBAN, bank=bank, main=True)
    data = api.get("/api/banks/").data
    assert data[0]["bic"] == "AGRNMD2X"
    suggested = api.get("/api/banks/suggest/?account=MD99AG000000000000000099").data
    assert suggested["id"] == bank.id


def test_sync_imports_banks_and_fills_empty_fields(company, onec):
    run(company, onec, "sync")
    partner = Partner.objects.get(fiscal_code="1003600000002")
    assert Bank.objects.get(code_1c="B1").bic == "AGRNMD2X"
    assert partner.postal_address == "Chișinău, cp 12"
    assert partner.phone == "022 000 000"
    account = partner.accounts.get()
    assert account.account == IBAN and account.main and account.bank.code_1c == "B1"
    assert partner.iban == IBAN
    # Datele venite din 1C nu pleaca inapoi in 1C.
    assert ExchangeItem.objects.get(kind="partner", object_id=partner.pk).state == ExchangeItem.CONFIRMED
    run(company, onec, "sync")
    assert not [code for code, _ in onec.saved_partners if code == "C1"]


def test_sync_does_not_overwrite_dm_values(company, onec):
    run(company, onec, "sync")
    partner = Partner.objects.get(fiscal_code="1003600000002")
    Partner.objects.filter(pk=partner.pk).update(phone="079 999 999")
    onec.partners_rows[0]["phones"] = "022 555 555"
    run(company, onec, "sync")
    assert Partner.objects.get(pk=partner.pk).phone == "079 999 999"


def test_sync_sends_full_card(company, onec, api, bank):
    run(company, onec, "sync")
    partner = Partner.objects.get(fiscal_code="1003600000002")
    response = api.patch(f"/api/partners/{partner.id}/", {"non_resident": True, "postal_address": "Bălți"}, format="json")
    assert response.status_code == 200, response.data
    run(company, onec, "sync")
    code, data = next((c, d) for c, d in onec.saved_partners if c == "C1")
    assert data["non_resident"] is True
    assert data["postal_address"] == "Balti"  # 1C 7.7 scrie in cp1251, fara diacritice romanesti
    assert data["kind"] == "organization"
    assert data["accounts"][0]["account"] == IBAN
    assert data["accounts"][0]["bank_code"] == "B1"
    assert data["accounts"][0]["main"] is True


def test_bank_correspondent_account_comes_from_1c(api, company, onec):
    onec.bank_rows[0].update(corr_account="35215601", branch="AGRNMD2X611", acc="33114001")
    run(company, onec, "sync")
    bank = Bank.objects.get(code_1c="B1")
    assert (bank.corr_account, bank.branch, bank.acc) == ("35215601", "AGRNMD2X611", "33114001")
    row = api.get("/api/banks/").data[0]
    assert (row["corr_account"], row["branch"], row["acc"]) == ("35215601", "AGRNMD2X611", "33114001")
