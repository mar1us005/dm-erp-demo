from decimal import Decimal

import pytest
from django.test import override_settings
from rest_framework.test import APIClient

from catalog.models import Product, Warehouse
from core.exceptions import BusinessError
from documents.services import post_document, unpost_document
from efactura.models import EInvoice, IncomingInvoice
from partners.models import Partner
from sync1c import direct, services
from sync1c.models import ExchangeItem, SyncJob

from .conftest import D1, D2
from .helpers import api_for, session_key, user_with_role

BASE = r"E:\1C Data\Proba"


class FakeOneC:
    def __init__(self, base=BASE + "\\"):
        self.base = base
        self.products_rows = [
            {"code": "PRO.1", "name": "CPU Intel", "barcode": "123", "unit": "buc"},
            {"code": "PRO.2", "name": "Monitor", "barcode": "", "unit": "buc"},
        ]
        self.partners_rows = [
            {"code": "C1", "name": "Client Unu", "fiscal_code": "1003600000002", "vat_code": "77", "address": "Chișinău"},
            {"code": "C2", "name": "Fără cod", "fiscal_code": "", "vat_code": "", "address": ""},
        ]
        self.warehouses_rows = [{"code": "S1", "name": "Основной склад"}]
        self.saved_products = []
        self.saved_partners = []
        self.documents = []
        self.closed = False
        self.fail_on = None

    def base_path(self):
        return self.base

    def products(self):
        return list(self.products_rows)

    def partners(self):
        return list(self.partners_rows)

    def warehouses(self):
        return list(self.warehouses_rows)

    def references(self):
        return {"units": [], "vat_rates": [], "currencies": []}

    def save_product(self, code, data):
        if self.fail_on == data["name"]:
            raise RuntimeError("Refuzat de 1C")
        self.saved_products.append((code, data))
        return code or f"NEW.{len(self.saved_products)}"

    def save_partner(self, code, data):
        self.saved_partners.append((code, data))
        return code or f"NEWC.{len(self.saved_partners)}"

    def post_document(self, data):
        if self.fail_on == data["number"]:
            raise RuntimeError("Perioadă închisă")
        self.documents.append(data)
        return f"DOC{len(self.documents)}"

    def close(self):
        self.closed = True


@pytest.fixture
def onec():
    return FakeOneC()


@pytest.fixture(autouse=True)
def onec_settings(settings):
    settings.ONEC_BASE_PATH = BASE
    settings.ONEC_REVENUE_ACCOUNT = "611.2"
    settings.ONEC_COST_ACCOUNT = "711.2"
    settings.ONEC_GOODS_ACCOUNT = "217.1"


def run(company, onec, action):
    job = direct.request_job(company, action)
    direct.run_job(job, lambda: onec)
    job.refresh_from_db()
    return job


def item_of(kind, obj):
    return ExchangeItem.objects.get(kind=kind, object_id=obj.pk)


def linked(company, kind, obj, code):
    data = direct.payload(kind, obj)
    return ExchangeItem.objects.create(
        company=company,
        kind=kind,
        object_id=obj.pk,
        label=str(obj),
        code_1c=code,
        state="confirmed",
        version=1,
        payload_hash=services._hash(data),
    )


def sale(invoice, day, qty, price="100", rate="20", number="000000123"):
    doc = invoice(day, qty, price, post=False)
    doc.lines.update(vat_rate=Decimal(rate))
    post_document(doc)
    EInvoice.objects.create(document=doc, state="sent", api_id="x", invoice_status=8, seria="EAA", number=number)
    return doc


@pytest.fixture
def stocked(receipt):
    return receipt(D1, "50", "10")


@pytest.fixture
def ready(company, client, product, warehouse, stocked):
    client.fiscal_code = "1003600000002"
    client.save()
    linked(company, "partner", client, "C9")
    linked(company, "product", product, "PRO.9")
    linked(company, "warehouse", warehouse, "S9")
    return company


# Preluare


def test_import_creates_products_with_1c_codes(company, onec):
    job = run(company, onec, "import")
    product = Product.objects.get(code="PRO.1")
    assert product.name == "CPU Intel"
    assert product.barcode == "123"
    assert item_of("product", product).code_1c == "PRO.1"
    assert job.result["products"] == 2
    assert job.state == "done"


def test_import_creates_partners_and_warehouses(company, onec):
    run(company, onec, "import")
    partner = Partner.objects.get(fiscal_code="1003600000002")
    assert item_of("partner", partner).code_1c == "C1"
    assert item_of("warehouse", Warehouse.objects.get(name="Основной склад")).code_1c == "S1"


def test_import_matches_existing_partner_by_fiscal_code(company, onec, client):
    client.fiscal_code = "1003600000002"
    client.save()
    run(company, onec, "import")
    assert Partner.objects.filter(fiscal_code="1003600000002").count() == 1
    assert item_of("partner", client).code_1c == "C1"


def test_second_import_does_not_duplicate(company, onec):
    run(company, onec, "import")
    run(company, onec, "import")
    assert Product.objects.filter(code__startswith="PRO.").count() == 2
    assert Partner.objects.filter(name="Fără cod").count() == 1


def test_imported_data_is_not_pushed_back(company, onec):
    run(company, onec, "import")
    run(company, onec, "push")
    assert onec.saved_products == []
    assert onec.saved_partners == []


def test_import_does_not_duplicate_products_created_by_the_app(company, onec, product):
    run(company, onec, "push")
    onec.products_rows.append({"code": "NEW.1", "name": product.name, "barcode": "", "unit": "buc"})
    run(company, onec, "import")
    assert not Product.objects.filter(code="NEW.1").exists()
    assert item_of("product", product).code_1c == "NEW.1"


def test_import_does_not_duplicate_partners_created_by_the_app(company, onec, client):
    client.fiscal_code = "1003600000009"
    client.save()
    run(company, onec, "push")
    onec.partners_rows.append({"code": "NEWC.1", "name": "Alt nume", "fiscal_code": "1003600000009", "vat_code": "", "address": ""})
    job = run(company, onec, "import")
    assert Partner.objects.filter(fiscal_code="1003600000009").count() == 1
    assert job.result["duplicates"] == []


def test_import_keeps_pending_change_made_in_app(company, onec):
    run(company, onec, "import")
    product = Product.objects.get(code="PRO.1")
    product.name = "Nume nou"
    product.save()
    services.collect(company)
    run(company, onec, "import")
    assert item_of("product", product).state == "pending"
    product.refresh_from_db()
    assert product.name == "Nume nou"


def test_partners_with_same_fiscal_code_stay_separate(company, onec):
    onec.partners_rows.append({"code": "C3", "name": "Client Dublu", "fiscal_code": "1003600000002", "vat_code": "", "address": ""})
    job = run(company, onec, "import")
    partners = Partner.objects.filter(fiscal_code="1003600000002").order_by("id")
    assert [item_of("partner", p).code_1c for p in partners] == ["C1", "C3"]
    assert [p.name for p in partners] == ["Client Unu", "Client Dublu"]
    assert job.result["duplicates"] == [{"name": "Client Dublu", "code": "C3", "kept_code": "C1", "kept_name": "Client Unu"}]


def test_partners_with_same_name_and_no_fiscal_code_stay_separate(company, onec):
    onec.partners_rows.append({"code": "C4", "name": "Fără cod", "fiscal_code": "", "vat_code": "", "address": ""})
    job = run(company, onec, "import")
    assert Partner.objects.filter(name="Fără cod").count() == 2
    assert job.result["duplicates"][0]["code"] == "C4"


def test_second_import_keeps_separate_partners(company, onec):
    onec.partners_rows.append({"code": "C3", "name": "Client Dublu", "fiscal_code": "1003600000002", "vat_code": "", "address": ""})
    run(company, onec, "import")
    job = run(company, onec, "import")
    assert Partner.objects.filter(fiscal_code="1003600000002").count() == 2
    assert job.result["duplicates"] == []


def test_each_separate_partner_updates_its_own_1c_code(company, onec):
    onec.partners_rows.append({"code": "C3", "name": "Client Dublu", "fiscal_code": "1003600000002", "vat_code": "", "address": ""})
    run(company, onec, "import")
    partner = Partner.objects.get(name="Client Dublu")
    partner.name = "Client Dublu Nou"
    partner.save()
    run(company, onec, "push")
    assert onec.saved_partners[0][0] == "C3"


# Nomenclator


def test_new_product_goes_to_1c_and_keeps_code(company, onec, product):
    job = run(company, onec, "push")
    assert onec.saved_products[0][0] == ""
    item = item_of("product", product)
    assert (item.state, item.code_1c) == ("confirmed", "NEW.1")
    assert job.result["products"] == 1


def test_changed_product_updates_same_1c_code(company, onec, product):
    run(company, onec, "push")
    product.name = "Monitor nou"
    product.save()
    run(company, onec, "push")
    assert onec.saved_products[1][0] == "NEW.1"
    assert onec.saved_products[1][1]["name"] == "Monitor nou"


def test_unchanged_product_is_not_sent_again(company, onec, product):
    run(company, onec, "push")
    run(company, onec, "push")
    assert len(onec.saved_products) == 1


def test_romanian_letters_are_replaced_for_1c(company, onec, product, client):
    product.name = "Încărcător"
    product.save()
    client.name = "Țară SRL"
    client.fiscal_code = "1003600000002"
    client.save()
    run(company, onec, "push")
    assert onec.saved_products[0][1]["name"] == "Incarcator"
    assert onec.saved_partners[0][1]["name"] == "Tara SRL"


def test_refused_product_does_not_stop_others(company, onec, product, client):
    onec.fail_on = product.name
    job = run(company, onec, "push")
    item = item_of("product", product)
    assert (item.state, item.message) == ("error", "Refuzat de 1C")
    assert job.state == "done"
    assert job.result["errors"][0]["message"] == "Refuzat de 1C"
    assert len(onec.saved_partners) == 1


def test_refused_product_is_retried_on_next_click(company, onec, product):
    onec.fail_on = product.name
    run(company, onec, "push")
    onec.fail_on = None
    run(company, onec, "push")
    assert item_of("product", product).state == "confirmed"


# Documente


def test_signed_invoice_goes_to_1c(ready, onec, invoice, client):
    doc = sale(invoice, D2, "2", "120")  # cu TVA inclus: 100 fara TVA + 20 TVA
    job = run(ready, onec, "push")
    sent = onec.documents[0]
    assert sent["kind"] == "sale"
    assert (sent["seria"], sent["number"], sent["date"]) == ("EAA", "000000123", D2)
    assert sent["partner_code"] == "C9"
    assert sent["warehouse_code"] == "S9"
    assert sent["lines"] == [{"product_code": "PRO.9", "qty": Decimal("2"), "amount": Decimal("240.00"), "vat": Decimal("40.00"), "account": "", "vat_code": "1"}]
    assert (sent["revenue_account"], sent["cost_account"], sent["goods_account"]) == ("611.2", "711.2", "217.1")
    item = item_of("document", doc)
    assert (item.state, item.code_1c) == ("confirmed", "DOC1")
    assert job.result["documents"] == 1


def test_invoice_is_not_sent_twice(ready, onec, invoice):
    sale(invoice, D2, "1")
    run(ready, onec, "push")
    run(ready, onec, "push")
    assert len(onec.documents) == 1


def test_sent_invoice_cannot_be_unposted(ready, onec, invoice):
    doc = sale(invoice, D2, "1")
    run(ready, onec, "push")
    with pytest.raises(BusinessError, match="1C"):
        unpost_document(doc)


def test_unsigned_invoice_waits(ready, onec, invoice):
    doc = invoice(D2, "1")
    job = run(ready, onec, "push")
    assert onec.documents == []
    assert doc.number in job.result["waiting"]


def test_rate_other_than_20_is_kept_out(ready, onec, invoice):
    doc = sale(invoice, D2, "1", rate="8")
    job = run(ready, onec, "push")
    assert onec.documents == []
    assert doc.number in [row["number"] for row in job.result["skipped"]]


def test_new_partner_is_created_before_its_invoice(company, onec, invoice, client, product, warehouse, stocked):
    client.fiscal_code = "1003600000002"
    client.save()
    linked(company, "product", product, "PRO.9")
    linked(company, "warehouse", warehouse, "S9")
    sale(invoice, D2, "1")
    run(company, onec, "push")
    assert onec.documents[0]["partner_code"] == "NEWC.1"


def test_refused_invoice_is_sent_again_on_next_click(ready, onec, invoice):
    doc = sale(invoice, D2, "1")
    onec.fail_on = "000000123"
    job = run(ready, onec, "push")
    assert item_of("document", doc).state == "error"
    assert job.result["errors"][0]["message"] == "Perioadă închisă"
    onec.fail_on = None
    run(ready, onec, "push")
    assert item_of("document", doc).state == "confirmed"


def test_invoice_with_refused_product_is_not_sent(company, onec, invoice, client, product, warehouse, stocked):
    client.fiscal_code = "1003600000002"
    client.save()
    linked(company, "partner", client, "C9")
    linked(company, "warehouse", warehouse, "S9")
    doc = sale(invoice, D2, "1")
    onec.fail_on = product.name
    run(company, onec, "push")
    assert onec.documents == []
    assert "1C" in item_of("document", doc).message


def test_receipt_from_efactura_goes_to_1c_as_purchase(ready, onec, vendor, make_doc, product, warehouse):
    vendor.fiscal_code = "1003600000003"
    vendor.save()
    linked(ready, "partner", vendor, "V9")
    doc = make_doc("receipt", vendor, D2, [(product, "3", "12")])
    doc.lines.update(vat_rate=Decimal("20"))
    post_document(doc)
    IncomingInvoice.objects.create(
        company=ready, seria="EBB", number="7", supplier_idno="1003600000003",
        total=Decimal("36"), vat_total=Decimal("6"), xml="<x/>", receipt=doc,
    )
    run(ready, onec, "push")
    sent = onec.documents[-1]
    assert (sent["kind"], sent["seria"], sent["number"], sent["partner_code"]) == ("purchase", "EBB", "7", "V9")
    assert sent["lines"][0]["amount"] == Decimal("36.00")
    # Fara setari contabile pe document merg conturile schemei de marfa.
    assert (sent["supplier_account"], sent["default_account"], sent["vat_account"]) == ("521.1", "217.1", "534.2")
    assert sent["lines"][0]["account"] == "217.1"


def test_receipt_accounting_settings_reach_1c(ready, onec, vendor, make_doc, product, warehouse):
    vendor.fiscal_code = "1003600000003"
    vendor.save()
    linked(ready, "partner", vendor, "V9")
    doc = make_doc("receipt", vendor, D2, [(product, "1", "12", "20")])
    doc.details = {"acc_supplier": "521.2", "acc_debit": "211.1", "acc_vat": "534.1"}
    doc.save()
    doc.lines.update(account="217.3")
    post_document(doc)
    IncomingInvoice.objects.create(
        company=ready, seria="EBB", number="8", supplier_idno="1003600000003",
        total=Decimal("12"), vat_total=Decimal("0"), xml="<x/>", receipt=doc,
    )
    run(ready, onec, "push")
    sent = onec.documents[-1]
    assert (sent["supplier_account"], sent["default_account"], sent["vat_account"]) == ("521.2", "211.1", "534.1")
    assert sent["lines"][0]["account"] == "217.3"


def test_expense_account_line_is_not_sent_wrong_to_1c(ready, onec, vendor, make_doc, product, warehouse):
    vendor.fiscal_code = "1003600000003"
    vendor.save()
    linked(ready, "partner", vendor, "V9")
    doc = make_doc("receipt", vendor, D2, [(product, "1", "12", "20")])
    doc.details = {"acc_debit": "713.9"}
    doc.save()
    post_document(doc)
    IncomingInvoice.objects.create(
        company=ready, seria="EBB", number="9", supplier_idno="1003600000003",
        total=Decimal("12"), vat_total=Decimal("0"), xml="<x/>", receipt=doc,
    )
    run(ready, onec, "push")
    assert onec.documents == []
    assert "713.9" in item_of("document", doc).message


def test_receipt_without_efactura_is_reported(ready, onec, stocked):
    job = run(ready, onec, "push")
    assert stocked.number in [row["number"] for row in job.result["skipped"]]


# Siguranta


def test_other_base_is_refused(company, onec, product):
    onec.base = "D:\\1C Data\\Activa\\"
    job = run(company, onec, "push")
    assert job.state == "error"
    assert "bază" in job.message
    assert onec.saved_products == []


def test_connector_is_closed_after_error(company, onec):
    onec.base = "D:\\Alta\\"
    run(company, onec, "push")
    assert onec.closed


def test_failed_connection_is_reported(company):
    job = direct.request_job(company, "push")

    def broken():
        raise RuntimeError("1C nu pornește")

    direct.run_job(job, broken)
    job.refresh_from_db()
    assert (job.state, job.message) == ("error", "1C nu pornește")


def test_second_job_is_refused_while_first_waits(company):
    direct.request_job(company, "push")
    with pytest.raises(BusinessError, match="deja"):
        direct.request_job(company, "import")


def test_unknown_action_is_refused(company):
    with pytest.raises(BusinessError):
        direct.request_job(company, "delete")


def test_not_configured_is_refused(company, settings):
    settings.ONEC_BASE_PATH = ""
    with pytest.raises(BusinessError, match="configurat"):
        direct.request_job(company, "push")


def test_missing_accounts_refuse_documents(ready, onec, invoice, settings):
    settings.ONEC_REVENUE_ACCOUNT = ""
    doc = sale(invoice, D2, "1")
    job = run(ready, onec, "push")
    assert onec.documents == []
    assert item_of("document", doc).state == "pending"
    assert "conturile" in job.result["warnings"][0]


def test_worker_picks_oldest_job(company, onec):
    job = direct.request_job(company, "import")
    assert direct.run_next(lambda: onec).pk == job.pk
    assert direct.run_next(lambda: onec) is None


def test_stale_running_job_is_closed_at_start(company):
    job = direct.request_job(company, "push")
    SyncJob.objects.filter(pk=job.pk).update(state="running")
    direct.close_stale_jobs()
    job.refresh_from_db()
    assert job.state == "error"


# API


@pytest.fixture
def api(db):
    user = user_with_role("operator", "accountant")
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Token {session_key(user)}")
    return client


def test_api_job_flow(api, company, onec):
    data = api.post("/api/sync1c/jobs/", {"company": company.id, "action": "import"}, format="json")
    assert data.status_code == 201
    direct.run_next(lambda: onec)
    summary = api.get(f"/api/sync1c/summary/?company={company.id}").data
    assert summary["onec_configured"] is True
    assert summary["job"]["state"] == "done"
    assert summary["job"]["result"]["products"] == 2


def test_api_needs_login(db):
    assert APIClient().post("/api/sync1c/jobs/").status_code == 401


def test_summary_without_configuration(api, company):
    with override_settings(ONEC_BASE_PATH=""):
        summary = api.get(f"/api/sync1c/summary/?company={company.id}").data
    assert summary["onec_configured"] is False
    assert summary["job"] is None


def test_invoice_carries_the_delivery_details_of_a_real_1c_invoice(ready, onec, invoice, settings):
    """Factura reala din 1C are descrierea, adresele, transportatorul si cine a predat marfa; DM le trimite la fel."""
    settings.ONEC_CARRIER_CODE, settings.ONEC_HANDED_BY_CODE = "109", "1"
    ready.address = "mun. Chisinau, str. Kogalniceanu 16, of. 7"
    ready.save()
    doc = sale(invoice, D2, "2", "120")
    doc.partner.address = "mun. Chisinau, str. Uzinelor 17"
    doc.partner.save()
    run(ready, onec, "push")
    sent = onec.documents[0]["delivery"]
    assert {key: sent[key] for key in ("description", "loading", "unloading", "carrier_code", "handed_by_code")} == {
        "description": "Marfa", "loading": "mun. Chisinau, str. Kogalniceanu 16, of. 7", "unloading": "mun. Chisinau, str. Uzinelor 17",
        "carrier_code": "109", "handed_by_code": "1",
    }


# Drumul facturii: valori implicite, verificare inainte de 1C, controlul antetului dupa trimitere


def issued(invoice, day, qty, price):
    """Factura inregistrata, cu TVA 20%, inca netrimisa la e-Factura."""
    doc = invoice(day, qty, price, post=False)
    doc.lines.update(vat_rate=Decimal("20"))
    post_document(doc)
    doc.refresh_from_db()
    return doc


def test_invoice_defaults_are_saved_once_and_used_for_every_invoice(ready, onec, invoice):
    from sync1c import invoice_flow

    assert invoice_flow.defaults()["description"] == "Marfa"
    invoice_flow.save_defaults({
        "description": "Marfa", "loading": "mun. Chisinau, str. Kogalniceanu 16, of. 7", "carrier_code": "109",
        "carrier_name": "DemoTrade SRL", "handed_by_code": "1", "handed_by_name": "Popescu Ion", "altceva": "x",
    })
    sale(invoice, D2, "2", "120")
    run(ready, onec, "push")
    sent = onec.documents[0]["delivery"]
    assert (sent["loading"], sent["carrier_code"], sent["handed_by_code"]) == ("mun. Chisinau, str. Kogalniceanu 16, of. 7", "109", "1")
    assert "altceva" not in invoice_flow.defaults()


def test_checks_say_what_stops_the_invoice_and_what_is_only_a_warning(ready, onec, invoice, client):
    from sync1c import invoice_flow

    doc = issued(invoice, D2, "2", "120")
    texts = lambda level: [row["text"] for row in invoice_flow.checks(doc) if row["level"] == level]  # noqa: E731
    # Cat timp factura nu are numar, treapta „e-Factura” spune ce urmeaza; lista nu o repeta.
    assert texts("stop") == []
    EInvoice.objects.create(document=doc, state="sent", api_id="x", invoice_status=8, seria="EAA", number="000000777")
    doc.refresh_from_db()
    assert texts("stop") == []
    # Fara adresa de incarcare, transportator si adresa clientului factura pleaca, dar se spune.
    warnings = " ".join(texts("warn"))
    assert "încărcare" in warnings and "Transportatorul" in warnings and "adresă" in warnings
    ExchangeItem.objects.filter(kind="partner", object_id=client.pk).delete()
    assert any("nu este în 1C" in text for text in texts("stop"))


def test_invoice_with_other_total_than_the_signed_efactura_does_not_leave(ready, onec, invoice):
    doc = sale(invoice, D2, "2", "120")
    item = doc.einvoice
    item.xml = (
        '<Documents><Document><SupplierInfo><Supplier IDNO="1003600000001" Title="Firma"/><Merchandises>'
        '<Row Code="1" Name="Produs" Quantity="2" UnitPriceWithoutTVA="104.17" TVA="20" TotalTVA="41.67" TotalPrice="250.00"/>'
        "</Merchandises></SupplierInfo></Document></Documents>"
    )
    item.save()
    job = run(ready, onec, "push")
    assert onec.documents == []
    reason = next(row["reason"] for row in job.result["skipped"] if row["number"] == doc.number)
    assert "e-Factura" in reason and "250.00" in reason


def test_header_read_back_reports_what_arrived_empty_in_1c(ready, onec, invoice):
    doc = sale(invoice, D2, "2", "120")
    from sync1c import invoice_flow

    invoice_flow.save_defaults({"description": "Marfa", "carrier_code": "109", "handed_by_code": "1"})
    header = {"delivery_date": D2.isoformat(), "description": "Marfa", "loading": "", "unloading": "str. X", "carrier": "", "handed_by": "1",
              "lines": 1, "no_unit": 1, "no_price": 0}
    onec.document_header = lambda data: header
    onec.document_entries = lambda data: []
    job = run(ready, onec, "push")
    problems = " ".join(item_of("document", doc).readback["problems"])
    assert "încărcare" in problems and "transportatorul" in problems and "unitate" in problems
    assert "descărcare" not in problems
    assert any("diferă" in text or "fila „1C”" in text for text in job.result["warnings"])


def test_flow_shows_the_four_steps_of_an_invoice(ready, onec, invoice):
    from sync1c import invoice_flow

    doc = issued(invoice, D2, "2", "120")
    states = lambda: [step["state"] for step in invoice_flow.steps(doc)]  # noqa: E731
    assert states() == ["done", "now", "wait", "wait"]
    EInvoice.objects.create(document=doc, state="sent", api_id="x", invoice_status=8, seria="EAA", number="000000778")
    doc.refresh_from_db()
    assert states() == ["done", "done", "done", "now"]
    run(ready, onec, "push")
    assert states() == ["done", "done", "done", "done"]


def test_flow_and_defaults_are_reachable_through_the_api(ready, onec, invoice):
    doc = issued(invoice, D2, "2", "120")
    admin, seller = api_for(user_with_role("admin_flow", "admin")), api_for(user_with_role("seller_flow", "seller"))
    data = admin.get(f"/api/documents/{doc.pk}/flow/").json()
    assert [step["key"] for step in data["steps"]] == ["posted", "efactura", "number", "onec"]
    assert data["summary"]["description"] == "Marfa" and data["auto"] is True
    saved = admin.put("/api/sync1c/invoice-defaults/", {"description": "Marfa", "loading": "str. Kogalniceanu 16"}, format="json")
    assert saved.status_code == 200 and saved.json()["loading"] == "str. Kogalniceanu 16"
    assert admin.get(f"/api/documents/{doc.pk}/flow/").json()["summary"]["loading"] == "str. Kogalniceanu 16"
    assert seller.put("/api/sync1c/invoice-defaults/", {"description": "X"}, format="json").status_code in (400, 403)
    assert admin.put("/api/sync1c/invoice-defaults/", {"description": ""}, format="json").status_code == 400


def test_server_without_accounts_is_said_only_when_the_invoice_is_ready_for_1c(ready, onec, invoice, settings):
    from sync1c import invoice_flow

    settings.ONEC_REVENUE_ACCOUNT = ""
    doc = issued(invoice, D2, "2", "120")
    stops = lambda: " ".join(row["text"] for row in invoice_flow.checks(doc) if row["level"] == "stop")  # noqa: E731
    assert "pornită" not in stops()
    EInvoice.objects.create(document=doc, state="sent", api_id="x", invoice_status=8, seria="EAA", number="000000779")
    doc.refresh_from_db()
    assert "pornită" in stops()


def vendor_receipt(company, vendor, make_doc, product, details=None):
    vendor.fiscal_code = "1003600000003"
    vendor.save()
    doc = make_doc("receipt", vendor, D2, [(product, "3", "12", "20")])
    doc.details = details or {}
    doc.save()
    post_document(doc)
    doc.refresh_from_db()
    return doc


def test_receipt_has_its_own_three_steps(ready, onec, vendor, make_doc, product, warehouse):
    from sync1c import invoice_flow

    doc = vendor_receipt(ready, vendor, make_doc, product)
    linked(ready, "partner", vendor, "V9")
    steps = lambda: [(step["key"], step["state"]) for step in invoice_flow.steps(doc)]  # noqa: E731
    assert steps() == [("posted", "done"), ("efactura", "now"), ("onec", "wait")]
    IncomingInvoice.objects.create(
        company=ready, seria="EBB", number="7", supplier_idno="1003600000003",
        total=doc.total, vat_total=doc.vat_total, xml="<x/>", receipt=doc,
    )
    assert steps() == [("posted", "done"), ("efactura", "done"), ("onec", "now")]
    assert "EBB 7" in invoice_flow.steps(doc)[1]["note"]
    run(ready, onec, "push")
    assert steps()[2] == ("onec", "done")


def test_receipt_checks_say_what_stops_it_and_what_to_look_at(ready, onec, vendor, make_doc, product, warehouse):
    from sync1c import invoice_flow

    doc = vendor_receipt(ready, vendor, make_doc, product, {"original_total": "99.00"})
    IncomingInvoice.objects.create(
        company=ready, seria="EBB", number="7", supplier_idno="1003600000003",
        total=doc.total + Decimal("5"), vat_total=doc.vat_total, xml="<x/>", receipt=doc,
    )
    texts = lambda level: " ".join(row["text"] for row in invoice_flow.checks(doc) if row["level"] == level)  # noqa: E731
    assert "nu este în 1C" in texts("stop")
    linked(ready, "partner", vendor, "V9")
    assert texts("stop") == ""
    warnings = texts("warn")
    assert "original" in warnings and "e-Factura primită" in warnings and "99.00" in warnings
    doc.details = {"in_hand": True}
    doc.save()
    assert "original" not in texts("warn")


def test_flow_of_a_receipt_through_the_api(ready, onec, vendor, make_doc, product, warehouse):
    doc = vendor_receipt(ready, vendor, make_doc, product)
    data = api_for(user_with_role("admin_rflow", "admin")).get(f"/api/documents/{doc.pk}/flow/").json()
    assert [step["key"] for step in data["steps"]] == ["posted", "efactura", "onec"]
    assert data["summary"] is None and data["auto"] is True
