from decimal import Decimal

import pytest
from defusedxml import ElementTree
from rest_framework.test import APIClient

from cash.models import MoneyAccount
from core.exceptions import BusinessError
from documents.models import Document
from documents.services import derive_document, post_document, unpost_document
from efactura.models import EInvoice
from sync1c import services
from sync1c.models import ExchangeItem

from .conftest import D1, D2, D3
from .helpers import session_key, user_with_role


def item_of(kind, obj):
    return ExchangeItem.objects.get(kind=kind, object_id=obj.id)


def signed(doc, status=8, seria="EAA", number="000000123"):
    return EInvoice.objects.create(
        document=doc, state="sent", api_id="x", invoice_status=status, seria=seria, number=number
    )


def confirmation(package, *rows):
    items = "".join(f'<Item uid="{uid}" status="{status}" code="{code}" message="{msg}"/>' for uid, status, code, msg in rows)
    return f'<Confirmation package="{package.number}">{items}</Confirmation>'


def doc_nodes(package):
    return ElementTree.fromstring(package.xml).findall("Documents/Document")


@pytest.fixture
def stocked(receipt):
    return receipt(D1, "5", "10")


# Coada


def test_collect_queues_references(company, product, client, warehouse):
    services.collect(company)
    assert item_of("product", product).state == "pending"
    assert item_of("partner", client).state == "pending"
    assert item_of("warehouse", warehouse).state == "pending"


def test_unchanged_data_is_not_sent_again(company, product):
    services.collect(company)
    services.build_package(company)
    services.collect(company)
    assert item_of("product", product).state == "sent"


def test_changed_product_is_sent_again_with_same_uid(company, product):
    services.collect(company)
    services.build_package(company)
    first = item_of("product", product)
    product.name = "Monitor nou"
    product.save()
    services.collect(company)
    package = services.build_package(company)
    second = item_of("product", product)
    assert second.uid == first.uid
    assert second.version == 2
    assert 'version="2"' in package.xml


def test_draft_is_not_queued(company, invoice, stocked):
    doc = invoice(D2, "1", post=False)
    services.collect(company)
    assert not ExchangeItem.objects.filter(kind="document", object_id=doc.id).exists()


def test_posted_receipt_is_queued(company, stocked):
    services.collect(company)
    assert item_of("document", stocked).state == "pending"


def test_unsigned_invoice_waits_for_efactura(company, invoice, stocked):
    doc = invoice(D2, "1")
    result = services.collect(company)
    assert not ExchangeItem.objects.filter(kind="document", object_id=doc.id).exists()
    assert result["waiting"] == [doc.number]


def test_signed_invoice_is_queued(company, invoice, stocked):
    doc = invoice(D2, "1")
    signed(doc)
    services.collect(company)
    assert item_of("document", doc).state == "pending"


def test_refused_invoice_is_not_queued(company, invoice, stocked):
    doc = invoice(D2, "1")
    signed(doc, status=2)
    services.collect(company)
    assert not ExchangeItem.objects.filter(kind="document", object_id=doc.id).exists()


def test_company_can_skip_efactura_rule(company, invoice, stocked):
    company.sync_requires_efactura = False
    company.save()
    doc = invoice(D2, "1")
    services.collect(company)
    assert item_of("document", doc).state == "pending"


def test_other_company_data_is_not_queued(company, stocked):
    from core.models import Company

    other = Company.objects.create(name="Alta")
    services.collect(other)
    assert not ExchangeItem.objects.filter(kind="document").exists()


# Pachet


def test_empty_package_is_refused(company):
    with pytest.raises(BusinessError):
        services.build_package(company)


def test_package_has_references_and_document_with_cost(company, invoice, stocked, product, client):
    doc = invoice(D2, "2", "100")
    signed(doc)
    services.collect(company)
    package = services.build_package(company)
    root = ElementTree.fromstring(package.xml)
    assert root.get("company") == company.fiscal_code
    kinds = {node.get("kind") for node in root.findall("References/Item")}
    assert {"product", "partner", "warehouse"} <= kinds
    node = next(n for n in doc_nodes(package) if n.get("type") == "invoice")
    assert node.get("partner") == str(item_of("partner", client).uid)
    assert (node.get("fiscalSeries"), node.get("fiscalNumber")) == ("EAA", "000000123")
    line = node.find("Line")
    assert line.get("product") == str(item_of("product", product).uid)
    assert (line.get("qty"), line.get("amount"), line.get("cost")) == ("2", "200.00", "20.00")


def test_only_receipts_and_invoices_go_to_1c(company, client):
    """In 1C pleaca doar intrarile si iesirile; incasarile, platile, transferurile raman in DM."""
    account = MoneyAccount.objects.get(company=company, is_default=True)
    doc = Document.objects.create(
        company=company, doc_type="cash_in", date=D1, partner=client, money_account=account, total=Decimal("75")
    )
    post_document(doc)
    stale = ExchangeItem.objects.create(company=company, kind="document", object_id=doc.pk, label=doc.number)
    services.collect(company)
    assert not ExchangeItem.objects.filter(pk=stale.pk).exists()
    assert doc_nodes(services.build_package(company)) == []


def test_special_characters_are_escaped(company, product):
    product.name = 'Cablu <A> & "B"'
    product.save()
    services.collect(company)
    package = services.build_package(company)
    names = [f.text for f in ElementTree.fromstring(package.xml).iter("Field") if f.get("name") == "name"]
    assert 'Cablu <A> & "B"' in names


def test_second_package_has_next_number(company, product):
    services.collect(company)
    first = services.build_package(company)
    product.name = "Alt nume"
    product.save()
    services.collect(company)
    assert services.build_package(company).number == first.number + 1


# Confirmare


def test_confirmation_saves_1c_code(company, product):
    services.collect(company)
    package = services.build_package(company)
    item = item_of("product", product)
    result = services.confirm(company, confirmation(package, (item.uid, "ok", "00123", "")))
    item.refresh_from_db()
    assert (item.state, item.code_1c) == ("confirmed", "00123")
    assert result["confirmed"] == 1


def test_error_is_saved_and_retry_keeps_uid(company, product):
    services.collect(company)
    package = services.build_package(company)
    item = item_of("product", product)
    services.confirm(company, confirmation(package, (item.uid, "error", "", "Cont lipsă")))
    item.refresh_from_db()
    assert (item.state, item.message) == ("error", "Cont lipsă")
    assert services.retry_errors(company) == 1
    again = services.build_package(company)
    assert str(item.uid) in again.xml


def test_old_confirmation_does_not_change_newer_version(company, product):
    services.collect(company)
    old = services.build_package(company)
    item = item_of("product", product)
    product.name = "Nou"
    product.save()
    services.collect(company)
    services.build_package(company)
    services.confirm(company, confirmation(old, (item.uid, "ok", "1", "")))
    item.refresh_from_db()
    assert item.state == "sent"


def test_unknown_package_is_refused(company):
    with pytest.raises(BusinessError):
        services.confirm(company, '<Confirmation package="99"></Confirmation>')


def test_bad_confirmation_file_is_refused(company):
    with pytest.raises(BusinessError):
        services.confirm(company, '<!DOCTYPE d [<!ENTITY x "y">]><Confirmation package="1">&x;</Confirmation>')


def test_text_package_number_is_refused(company):
    with pytest.raises(BusinessError):
        services.confirm(company, '<Confirmation package="abc"></Confirmation>')


def test_confirmation_touches_only_own_company(company, product):
    from core.models import Company

    other = Company.objects.create(name="Alta")
    services.collect(company)
    package = services.build_package(company)
    item = item_of("product", product)
    with pytest.raises(BusinessError):
        services.confirm(other, confirmation(package, (item.uid, "ok", "1", "")))
    item.refresh_from_db()
    assert item.state == "sent"


def test_malformed_uid_in_confirmation_is_ignored(company, product):
    services.collect(company)
    package = services.build_package(company)
    assert services.confirm(company, confirmation(package, ("abc", "ok", "1", "")))["ignored"] == 1


# Protectie


def test_transferred_document_cannot_be_unposted(company, stocked):
    services.collect(company)
    services.build_package(company)
    with pytest.raises(BusinessError, match="1C"):
        unpost_document(stocked)
    stocked.refresh_from_db()
    assert stocked.status == "posted"


def test_queued_document_can_be_unposted_and_leaves_queue(company, stocked):
    services.collect(company)
    unpost_document(stocked)
    assert not ExchangeItem.objects.filter(kind="document", object_id=stocked.id).exists()


def test_document_refused_by_1c_can_be_corrected(company, stocked):
    services.collect(company)
    package = services.build_package(company)
    item = item_of("document", stocked)
    services.confirm(company, confirmation(package, (item.uid, "error", "", "Refuzat")))
    assert unpost_document(stocked).status == "draft"


def test_return_stays_in_dm(company, stocked):
    services.collect(company)
    services.build_package(company)
    back = post_document(derive_document(stocked, "vendor_return"))
    services.collect(company)
    assert not ExchangeItem.objects.filter(kind="document", object_id=back.pk).exists()


# Reconciliere


def balances(rows):
    return f'<Balances date="{D3.isoformat()}">{rows}</Balances>'


def test_matching_balances_have_no_differences(company, stocked, product, warehouse, vendor):
    services.collect(company)
    services.build_package(company)
    rows = (
        f'<Stock product="{item_of("product", product).uid}" warehouse="{item_of("warehouse", warehouse).uid}" qty="5"/>'
        f'<Partner uid="{item_of("partner", vendor).uid}" balance="-50.00"/>'
    )
    assert services.reconcile(company, balances(rows)) == []


def test_reconcile_finds_stock_and_balance_differences(company, stocked, product, warehouse, vendor):
    services.collect(company)
    services.build_package(company)
    rows = (
        f'<Stock product="{item_of("product", product).uid}" warehouse="{item_of("warehouse", warehouse).uid}" qty="4"/>'
        f'<Partner uid="{item_of("partner", vendor).uid}" balance="-40.00"/>'
    )
    found = {row["kind"]: row for row in services.reconcile(company, balances(rows))}
    assert found["stock"]["difference"] == "1.000"
    assert found["partner"]["difference"] == "-10.00"


def test_reconcile_reports_stock_missing_from_1c(company, stocked, product):
    services.collect(company)
    services.build_package(company)
    found = services.reconcile(company, balances(""))
    assert any(row["name"].startswith(product.name) for row in found)


def test_reconcile_reports_unknown_uid(company):
    rows = '<Partner uid="00000000-0000-0000-0000-000000000000" balance="1"/>'
    assert services.reconcile(company, balances(rows))[0]["kind"] == "unknown"


def test_reconcile_reports_malformed_uid(company):
    assert services.reconcile(company, balances('<Partner uid="abc" balance="1"/>'))[0]["kind"] == "unknown"


# API


@pytest.fixture
def api(db):
    user = user_with_role("operator", "accountant")
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Token {session_key(user)}")
    return client


def test_api_needs_login(db):
    assert APIClient().get("/api/sync1c/summary/").status_code == 401


def test_api_flow_from_queue_to_confirmation(api, company, product):
    body = {"company": company.id}
    assert api.post("/api/sync1c/collect/", body, format="json").data["pending"] >= 1
    package = api.post("/api/sync1c/package/", body, format="json").data
    download = api.get(f"/api/sync1c/packages/{package['id']}/download/")
    assert download["Content-Type"].startswith("application/xml")
    assert "attachment" in download["Content-Disposition"]
    uid = item_of("product", product).uid
    xml = f'<Confirmation package="{package["number"]}"><Item uid="{uid}" status="error" code="" message="Lipsă"/></Confirmation>'
    assert api.post("/api/sync1c/confirm/", {**body, "xml": xml}, format="json").data["errors"] == 1
    summary = api.get(f"/api/sync1c/summary/?company={company.id}").data
    assert summary["counts"]["error"] == 1
    assert summary["errors"][0]["message"] == "Lipsă"
    assert api.post("/api/sync1c/retry/", body, format="json").data["retried"] == 1


# Fisier pentru ZagruzkaEFactura.ert


def sale(invoice, day, qty, price="100"):
    doc = invoice(day, qty, price, post=False)
    doc.lines.update(vat_rate=Decimal("20"))
    return post_document(doc)


def efactura_file(company):
    services.collect(company)
    return services.build_efactura_file(company)


def setup_seller(company):
    company.name = "Firma Ș.R.L."
    company.fiscal_code = "1003600000001"
    company.save()


def test_file_has_every_node_read_by_1c_processing(company, invoice, stocked, client, product):
    setup_seller(company)
    client.fiscal_code = "1003600000002"
    client.save()
    doc = sale(invoice, D2, "2", "120")  # cu TVA inclus: 100 fara TVA + 20 TVA
    signed(doc)
    package = efactura_file(company)["package"]
    assert package.xml.startswith('<?xml version="1.0" encoding="UTF-8"?>')
    root = ElementTree.fromstring(package.xml)
    assert root.tag == "Documents"
    info = root.find("Document/SupplierInfo")
    assert info.findtext("Seria") == "EAA"
    assert info.findtext("Number") == "000000123"
    assert info.findtext("DeliveryDate") == D2.isoformat()
    assert (info.find("Supplier").get("IDNO"), info.find("Supplier").get("Title")) == ("1003600000001", "Firma S.R.L.")
    assert (info.find("Buyer").get("IDNO"), info.find("Buyer").get("Title")) == ("1003600000002", client.name)
    assert (info.findtext("Total"), info.findtext("TotalTVA")) == (f"{doc.total:.2f}", f"{doc.vat_total:.2f}")
    row = info.find("Merchandises/Row")
    line = doc.lines.get()
    assert row.get("Name") == product.name
    assert row.get("UnitOfMeasure") == product.unit
    assert row.get("Quantity") == "2"
    assert row.get("UnitPriceWithoutTVA") == "100.00"
    assert row.get("TotalPriceWithoutTVA") == "200.00"
    assert row.get("TVA") == "20"
    assert row.get("TotalTVA") == f"{line.vat_amount:.2f}"


def test_file_takes_only_signed_invoices(company, invoice, stocked, client):
    setup_seller(company)
    client.fiscal_code = "1003600000002"
    client.save()
    signed(sale(invoice, D2, "1"))
    waiting = sale(invoice, D3, "1")
    result = efactura_file(company)
    assert waiting.number not in result["package"].xml
    assert len(doc_nodes_efactura(result["package"])) == 1


def doc_nodes_efactura(package):
    return ElementTree.fromstring(package.xml).findall("Document")


def test_exported_invoice_is_not_exported_twice(company, invoice, stocked, client):
    setup_seller(company)
    client.fiscal_code = "1003600000002"
    client.save()
    signed(sale(invoice, D2, "1"))
    efactura_file(company)
    with pytest.raises(BusinessError):
        efactura_file(company)


def test_exported_invoice_cannot_be_unposted(company, invoice, stocked, client):
    setup_seller(company)
    client.fiscal_code = "1003600000002"
    client.save()
    doc = sale(invoice, D2, "1")
    signed(doc)
    efactura_file(company)
    with pytest.raises(BusinessError, match="1C"):
        unpost_document(doc)


def test_rate_other_than_20_stays_out_because_processing_ignores_it(company, invoice, stocked, client):
    setup_seller(company)
    client.fiscal_code = "1003600000002"
    client.save()
    good = sale(invoice, D2, "1")
    signed(good, number="1")
    other = invoice(D2, "1", post=False)
    other.lines.update(vat_rate=Decimal("8"))
    post_document(other)
    signed(other, number="2")
    result = efactura_file(company)
    assert len(doc_nodes_efactura(result["package"])) == 1
    assert result["skipped"][0]["number"] == other.number
    assert "TVA" in result["skipped"][0]["reason"]
    assert item_of("document", other).state == "pending"


def test_buyer_without_fiscal_code_stays_out(company, invoice, stocked, client):
    setup_seller(company)
    client.fiscal_code = ""
    client.save()
    doc = sale(invoice, D2, "1")
    signed(doc)
    with pytest.raises(BusinessError) as error:
        efactura_file(company)
    assert doc.number in str(error.value)


def test_company_without_fiscal_code_is_refused(company, invoice, stocked, client):
    company.fiscal_code = ""
    company.save()
    signed(sale(invoice, D2, "1"))
    with pytest.raises(BusinessError, match="firmei"):
        efactura_file(company)


def test_invoice_without_fiscal_number_stays_out(company, invoice, stocked, client):
    setup_seller(company)
    company.sync_requires_efactura = False
    company.save()
    client.fiscal_code = "1003600000002"
    client.save()
    doc = sale(invoice, D2, "1")
    with pytest.raises(BusinessError) as error:
        efactura_file(company)
    assert doc.number in str(error.value)


def test_neutral_package_does_not_repeat_exported_invoice(company, invoice, stocked, client):
    setup_seller(company)
    client.fiscal_code = "1003600000002"
    client.save()
    doc = sale(invoice, D2, "1")
    signed(doc)
    efactura_file(company)
    assert doc.number not in services.build_package(company).xml


def test_loaded_package_is_confirmed(company, invoice, stocked, client):
    setup_seller(company)
    client.fiscal_code = "1003600000002"
    client.save()
    doc = sale(invoice, D2, "1")
    signed(doc)
    package = efactura_file(company)["package"]
    assert services.mark_loaded(package) == 1
    assert item_of("document", doc).state == "confirmed"


def test_api_efactura_file_flow(api, company, invoice, stocked, client):
    setup_seller(company)
    client.fiscal_code = "1003600000002"
    client.save()
    signed(sale(invoice, D2, "1"))
    data = api.post("/api/sync1c/efactura-file/", {"company": company.id}, format="json").data
    assert data["count"] == 1
    summary = api.get(f"/api/sync1c/summary/?company={company.id}").data
    assert summary["packages"][0]["format"] == "efactura"
    assert "facturi-1c-" in api.get(f"/api/sync1c/packages/{data['id']}/download/")["Content-Disposition"]
    assert api.post(f"/api/sync1c/packages/{data['id']}/loaded/").data["confirmed"] == 1


def test_romanian_letters_are_replaced_because_1c_loses_them(company, invoice, stocked, client, product):
    setup_seller(company)
    client.name = "Țară și Câmpie"
    client.fiscal_code = "1003600000002"
    client.save()
    product.name = "Încărcător Ștefan Монитор"
    product.save()
    signed(sale(invoice, D2, "1"))
    info = ElementTree.fromstring(efactura_file(company)["package"].xml).find("Document/SupplierInfo")
    assert info.find("Buyer").get("Title") == "Tara si Campie"
    assert info.find("Merchandises/Row").get("Name") == "Incarcator Stefan Монитор"
