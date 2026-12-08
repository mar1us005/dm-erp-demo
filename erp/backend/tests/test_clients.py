"""Clientii: contractul implicit, scadenta facturii, lista De incasat, rezumatul din fisa, unirea dublurilor, starea fata de 1C."""
from datetime import date, timedelta
from decimal import Decimal

import pytest

from documents.models import Document
from documents.services import post_document
from partners.models import BankAccount, Contract, Partner, PartnerContact

from .conftest import D1
from .helpers import api_for, user_with_role

pytestmark = pytest.mark.django_db


@pytest.fixture
def api():
    return api_for(user_with_role("contabil", "accountant"))


def sell(make_doc, client, product, day, total, receipt):
    receipt(day, "5", "10")
    doc = make_doc("invoice", client, day, [(product, "1", total)], total=total)
    return doc


def test_new_agent_gets_a_bank_and_a_cash_contract(api):
    saved = api.post("/api/partners/", {"name": "Agent Nou SRL"}, format="json").data
    contracts = {c.kind: c for c in Contract.objects.filter(partner_id=saved["id"])}
    assert (contracts["bank"].name, contracts["bank"].is_main, contracts["bank"].currency) == ("Bancă", True, "MDL")
    assert (contracts["cash"].name, contracts["cash"].is_main, contracts["cash"].currency) == ("Cash", False, "MDL")
    api.patch(f"/api/partners/{saved['id']}/", {"name": "Agent Nou"}, format="json")
    assert Contract.objects.filter(partner_id=saved["id"]).count() == 2
    assert "is_client" not in saved and "is_vendor" not in saved


def test_missing_default_contracts_are_added_to_existing_agents(client):
    from partners.services import default_contracts_everywhere

    other = Partner.objects.create(name="Are doar cash")
    Contract.objects.create(partner=other, kind="cash", name="Numerar vechi", is_main=True)
    assert default_contracts_everywhere(apply=False) == {"bank": 2, "cash": 1}
    assert Contract.objects.count() == 1
    assert default_contracts_everywhere(apply=True) == {"bank": 2, "cash": 1}
    assert client.contracts.filter(kind="bank", is_main=True).count() == 1 and client.contracts.filter(kind="cash").count() == 1
    assert other.contracts.get(kind="cash").is_main is True and other.contracts.get(kind="bank").is_main is False
    assert default_contracts_everywhere(apply=True) == {"bank": 0, "cash": 0}


def test_cash_documents_go_on_the_cash_contract(company, client, make_doc):
    from cash.models import MoneyAccount
    from documents.services import _check_contract

    bank = Contract.objects.create(partner=client, kind="bank", name="Bancă", is_main=True)
    cash = Contract.objects.create(partner=client, kind="cash", name="Cash")
    euro = Contract.objects.create(partner=client, kind="cash", name="Cash EUR", currency="EUR")
    till = MoneyAccount.objects.get(company=company, name="Casa")
    account = MoneyAccount.objects.create(company=company, name="maib", kind="bank")

    paid_cash = make_doc("cash_in", client, D1, total="100")
    paid_cash.money_account = till
    _check_contract(paid_cash)
    assert paid_cash.contract == cash

    paid_euro = make_doc("cash_in", client, D1, total="100")
    paid_euro.money_account, paid_euro.currency = till, "EUR"
    _check_contract(paid_euro)
    assert paid_euro.contract == euro

    by_bank = make_doc("cash_in", client, D1, total="100")
    by_bank.money_account = account
    _check_contract(by_bank)
    assert by_bank.contract == bank

    invoice = make_doc("invoice", client, D1, total="100")
    _check_contract(invoice)
    assert invoice.contract == bank


def test_fiscal_code_is_unique_among_agents(api, client):
    client.fiscal_code = "1003600000002"
    client.save()
    refused = api.post("/api/partners/", {"name": "Dublura", "fiscal_code": " 1003600000002 "}, format="json")
    assert refused.status_code == 400 and client.name in str(refused.data)
    other = api.post("/api/partners/", {"name": "Altul", "fiscal_code": "1003600000019"}, format="json").data
    assert api.patch(f"/api/partners/{other['id']}/", {"fiscal_code": "1003600000002"}, format="json").status_code == 400
    # Dublurile vechi se pot salva in continuare, cat timp nu li se schimba codul.
    twin = Partner.objects.create(name="Dublura veche", fiscal_code="1003600000002")
    assert api.patch(f"/api/partners/{twin.id}/", {"name": "Dublura veche SRL"}, format="json").status_code == 200
    assert api.post("/api/partners/", {"name": "Fara cod"}, format="json").status_code == 201


def test_moldovan_iban_is_checked_when_added(api, client):
    bad = api.patch(f"/api/partners/{client.id}/", {"accounts": [{"name": "Cont", "account": "MD24AG00000022510000"}]}, format="json")
    assert bad.status_code == 400 and "24" in str(bad.data)
    good = api.patch(f"/api/partners/{client.id}/", {"accounts": [{"name": "Cont", "account": "md24 ag00 0000 0225 1000 0001"}]}, format="json")
    assert good.status_code == 200 and good.data["accounts"][0]["account"] == "MD24AG000000022510000001"
    old = api.patch(f"/api/partners/{client.id}/", {"accounts": [{"name": "Vechi", "account": "22510000001"}]}, format="json")
    assert old.status_code == 200  # conturile vechi, fara IBAN, raman permise


def test_saving_an_agent_can_send_it_to_1c_right_away(api, company, settings, django_capture_on_commit_callbacks):
    from accounts.models import SecuritySetting
    from sync1c.models import SyncJob

    settings.ONEC_BASE_PATH = "E:/1C Data/copie"
    with django_capture_on_commit_callbacks(execute=True):
        api.post("/api/partners/", {"name": "Fara trimitere"}, format="json")
    assert not SyncJob.objects.exists()  # implicit oprit
    SecuritySetting.put("onec_auto_send", True)
    with django_capture_on_commit_callbacks(execute=True):
        api.post("/api/partners/", {"name": "Cu trimitere"}, format="json")
    assert SyncJob.objects.get().action == "send"
    with django_capture_on_commit_callbacks(execute=True):
        api.post("/api/partners/", {"name": "Al doilea"}, format="json")
    assert SyncJob.objects.count() == 1  # o cerere in asteptare ajunge pentru amandoi


def test_invoice_due_date_comes_from_the_contract_term(make_doc, client, product, receipt):
    contract = Contract.objects.create(partner=client, kind="bank", name="Contract", payment_days=15, is_main=True)
    doc = sell(make_doc, client, product, D1, "100", receipt)
    doc.contract = contract
    doc.save()
    post_document(doc)
    doc.refresh_from_db()
    assert doc.due_date == D1 + timedelta(days=15)

    own = sell(make_doc, client, product, D1, "100", receipt)
    own.contract, own.due_date = contract, date(2026, 3, 1)
    own.save()
    post_document(own)
    own.refresh_from_db()
    assert own.due_date == date(2026, 3, 1)  # scadenta scrisa de mana ramane


def test_receivables_list_unpaid_invoices_by_age(api, make_doc, client, product, receipt):
    today = date.today()
    late = sell(make_doc, client, product, today - timedelta(days=50), "300", receipt)
    late.due_date = today - timedelta(days=40)
    late.save()
    post_document(late)
    fresh = sell(make_doc, client, product, today - timedelta(days=2), "100", receipt)
    fresh.due_date = today + timedelta(days=10)
    fresh.save()
    post_document(fresh)
    paid = sell(make_doc, client, product, today - timedelta(days=5), "70", receipt)
    post_document(paid)
    Document.objects.filter(pk=paid.pk).update(paid=True)

    data = api.get("/api/reports/receivables/").data
    assert data["buckets"] == ["În termen", "1–30 zile", "31–60 zile", "61–90 zile", "peste 90 zile"]
    (row,) = data["rows"]
    assert row["partner"] == client.id and row["name"] == client.name
    assert [Decimal(v) for v in row["amounts"]] == [Decimal("100"), 0, Decimal("300"), 0, 0]
    assert Decimal(row["total"]) == Decimal("400") and Decimal(row["overdue"]) == Decimal("300")
    assert row["oldest_days"] == 40
    assert Decimal(data["total"]) == Decimal("400") and Decimal(data["overdue"]) == Decimal("300")


def test_client_card_has_a_summary(api, make_doc, client, product, receipt):
    today = date.today()
    late = sell(make_doc, client, product, today - timedelta(days=20), "300", receipt)
    late.due_date = today - timedelta(days=5)
    late.save()
    post_document(late)
    old = sell(make_doc, client, product, today - timedelta(days=500), "900", receipt)
    post_document(old)
    Document.objects.filter(pk=old.pk).update(paid=True)
    client.credit_limit = Decimal("1000")
    client.save()

    card = api.get(f"/api/partners/{client.id}/card/").data
    assert Decimal(card["overdue"]) == Decimal("300") and card["overdue_days"] == 5
    assert Decimal(card["sales_12m"]) == Decimal("300")
    assert card["last_sale"] == today - timedelta(days=20)
    assert card["limit_used"] == 120  # 1200 din 1000


def test_duplicates_are_merged_into_one_partner(api, make_doc, client, product, receipt):
    twin = Partner.objects.create(name="Client dublura", fiscal_code="1003600000002")
    Contract.objects.create(partner=client, kind="bank", name="Principal", is_main=True)
    Contract.objects.create(partner=twin, kind="bank", name="Al dublurii", is_main=True)
    BankAccount.objects.create(partner=twin, name="Cont", account="MD00XX000000000000000001", main=True)
    PartnerContact.objects.create(partner=twin, name="Ion")
    doc = sell(make_doc, twin, product, D1, "250", receipt)
    post_document(doc)

    result = api.post(f"/api/partners/{client.id}/merge/", {"duplicate": twin.id}, format="json")
    assert result.status_code == 200, result.data
    doc.refresh_from_db()
    twin.refresh_from_db()
    assert doc.partner_id == client.id
    assert twin.disabled is True
    assert client.contracts.count() == 2 and client.contracts.filter(is_main=True).count() == 1
    assert client.accounts.count() == 1 and client.contacts.count() == 1
    rows = {row["id"]: row for row in api.get("/api/partners/").data}
    assert Decimal(rows[client.id]["balance"]) == Decimal("250") and Decimal(rows[twin.id]["balance"]) == 0
    assert api.post(f"/api/partners/{client.id}/merge/", {"duplicate": client.id}, format="json").status_code == 400


def test_only_who_manages_partners_can_merge(make_doc, client):
    twin = Partner.objects.create(name="Dublura")
    seller = api_for(user_with_role("ana", "seller"))
    assert seller.post(f"/api/partners/{client.id}/merge/", {"duplicate": twin.id}, format="json").status_code == 403


def test_partner_list_shows_the_1c_state(api, company, client):
    from sync1c.models import ExchangeItem

    other = Partner.objects.create(name="Furnizor")
    ExchangeItem.objects.create(company=company, kind="partner", object_id=client.pk, state="confirmed", code_1c="C1")
    rows = {row["id"]: row for row in api.get("/api/partners/").data}
    assert rows[client.id]["sync"] == "ok"
    assert rows[other.id]["sync"] == "pending"


def test_payments_cover_the_oldest_invoices_first(api, make_doc, client, product, receipt):
    from settlements.models import PartnerMove

    today = date.today()
    old = sell(make_doc, client, product, today - timedelta(days=50), "300", receipt)
    post_document(old)
    new = sell(make_doc, client, product, today - timedelta(days=10), "100", receipt)
    post_document(new)
    # O incasare de 350 nelegata de vreo factura: stinge factura veche si jumatate din cea noua.
    PartnerMove.objects.create(partner=client, document=new, date=today, amount=Decimal("-350"))

    (row,) = api.get("/api/reports/receivables/").data["rows"]
    assert Decimal(row["total"]) == Decimal("50") and row["oldest_days"] == 10
    card = api.get(f"/api/partners/{client.id}/card/").data
    assert Decimal(card["overdue"]) == Decimal("50") and card["overdue_days"] == 10

    PartnerMove.objects.create(partner=client, document=new, date=today, amount=Decimal("-100"))
    assert api.get("/api/reports/receivables/").data["rows"] == []
    card = api.get(f"/api/partners/{client.id}/card/").data
    assert Decimal(card["overdue"]) == 0 and card["overdue_days"] == 0


def test_merge_refuses_documents_from_a_closed_period_or_protected(api, make_doc, client, product, receipt, company):
    from core.models import AuditEntry

    twin = Partner.objects.create(name="Dublura")
    doc = sell(make_doc, twin, product, D1, "250", receipt)
    post_document(doc)
    Document.objects.filter(pk=doc.pk).update(status=Document.PROTECTED)
    refused = api.post(f"/api/partners/{client.id}/merge/", {"duplicate": twin.id}, format="json")
    assert refused.status_code == 400 and "protejat" in str(refused.data)
    doc.refresh_from_db()
    assert doc.partner_id == twin.id and Partner.objects.get(pk=twin.pk).disabled is False

    Document.objects.filter(pk=doc.pk).update(status=Document.POSTED)
    company.locked_until = D1
    company.save()
    refused = api.post(f"/api/partners/{client.id}/merge/", {"duplicate": twin.id}, format="json")
    assert refused.status_code == 400 and "închisă" in str(refused.data)

    company.locked_until = None
    company.save()
    assert api.post(f"/api/partners/{client.id}/merge/", {"duplicate": twin.id}, format="json").status_code == 200
    assert AuditEntry.objects.filter(action="merge").count() == 1


def test_summary_is_only_for_who_may_see_partner_balances(client):
    assert api_for(user_with_role("contabil", "accountant")).get(f"/api/partners/{client.id}/summary/").status_code == 200
    assert api_for(user_with_role("ana", "seller")).get(f"/api/partners/{client.id}/summary/").status_code == 200
    assert api_for(user_with_role("depozit", "warehouse")).get(f"/api/partners/{client.id}/summary/").status_code == 403


@pytest.mark.django_db(transaction=True)
def test_dropping_the_client_vendor_flags_keeps_synced_agents_synced():
    """Migrarea care scoate bifele recalculeaza amprenta agentilor sincronizati, ca sa nu plece toti din nou in 1C."""
    import hashlib
    import json

    from django.db import connection
    from django.db.migrations.executor import MigrationExecutor

    executor = MigrationExecutor(connection)
    # Toate aplicatiile la zi, doar partenerii cu un pas inapoi: inainte de scoaterea bifelor.
    before_drop = [node for node in executor.loader.graph.leaf_nodes() if node[0] != "partners"] + [("partners", "0010_contract")]
    executor.migrate(before_drop)
    old = executor.loader.project_state(before_drop).apps
    company = old.get_model("core", "Company").objects.create(name="Firma")
    partner = old.get_model("partners", "Partner").objects.create(name="Sincronizat SRL", fiscal_code="1003600000002", is_client=True, phone="022")
    touched = old.get_model("partners", "Partner").objects.create(name="Modificat SRL", is_vendor=True)

    def digest(data):
        return hashlib.sha256(json.dumps(data, sort_keys=True, default=str).encode("utf-8")).hexdigest()

    before = {"name": "Sincronizat SRL", "fiscal_code": "1003600000002", "vat_code": "", "address": "", "iban": "",
              "is_client": True, "is_vendor": False, "phone": "022"}
    Item = old.get_model("sync1c", "ExchangeItem")
    Item.objects.create(company=company, kind="partner", object_id=partner.pk, state="confirmed", code_1c="7", payload_hash=digest(before))
    Item.objects.create(company=company, kind="partner", object_id=touched.pk, state="confirmed", code_1c="8", payload_hash="alta-amprenta")

    executor = MigrationExecutor(connection)
    executor.migrate(executor.loader.graph.leaf_nodes())

    from partners.models import Partner as Now
    from sync1c import services
    from sync1c.models import ExchangeItem

    assert ExchangeItem.objects.get(object_id=partner.pk).payload_hash == services._hash(services._partner(Now.objects.get(pk=partner.pk)))
    assert ExchangeItem.objects.get(object_id=touched.pk).payload_hash == "alta-amprenta"
