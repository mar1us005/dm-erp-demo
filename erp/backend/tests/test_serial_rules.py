"""Aceleasi reguli pentru serii peste tot: fara spatii, cu litere mari, fara dubluri."""
import importlib

import pytest
from django.apps import apps
from django.utils import timezone

from core.exceptions import BusinessError
from core.serials import clean
from documents import flow
from documents.models import LineSerial
from documents.services import post_document
from inventory import counting
from inventory.models import CountSerial
from stock.models import SerialNumber

from .conftest import D1
from .helpers import api_for, user_with_role


@pytest.fixture
def tracked(product):
    product.tracks_serials = True
    product.save()
    return product


def test_clean_drops_spaces_and_uses_capitals():
    assert clean("  sn 12-ab\t") == "SN12-AB"
    assert clean("5CD 123x\n") == "5CD123X"
    assert clean(None) == "" and clean(1234) == "1234"


def test_counting_stores_the_clean_serial_and_refuses_its_twin(company, warehouse, tracked):
    session = counting.start(company, warehouse, "Inventar")
    counting.scan(session, tracked, " sn 1 ")
    assert CountSerial.objects.get().number == "SN1"
    with pytest.raises(BusinessError, match="deja scanată"):
        counting.scan(session, tracked, "SN1")
    counting.remove_serial(session, tracked, "s n1")
    assert not CountSerial.objects.exists()


def test_warehouse_scan_stores_clean_serials_and_refuses_twins(make_doc, vendor, tracked):
    doc = make_doc("receipt", vendor, D1, [(tracked, "2", "10")])
    flow.send(doc)
    line = doc.lines.get()
    with pytest.raises(BusinessError, match="repetate"):
        flow.scan(doc, [{"id": line.id, "serials": ["a 1", "A1"]}])
    flow.scan(doc, [{"id": line.id, "serials": ["a 1", " b2"]}])
    assert list(LineSerial.objects.filter(line=line).values_list("number", flat=True)) == ["A1", "B2"]


def test_serials_typed_in_a_document_are_cleaned_on_save(company, warehouse, vendor, tracked):
    api = api_for(user_with_role("ana", "admin"))
    body = {
        "company": company.id, "doc_type": "receipt", "date": str(timezone.localdate()), "partner": vendor.id, "warehouse": warehouse.id,
        "lines": [{"product": tracked.id, "qty": "2", "price": "120", "vat_rate": "20", "serials": [" sn 1", "sn-2 ", "  "]}],
    }
    created = api.post("/api/documents/", body, format="json")
    assert created.status_code == 201, created.data
    assert created.data["lines"][0]["serials"] == ["SN1", "SN-2"]


def test_twin_serials_in_one_document_are_refused_at_posting(make_doc, vendor, tracked):
    doc = make_doc("receipt", vendor, D1, [(tracked, "2", "10")])
    line = doc.lines.get()
    LineSerial.objects.bulk_create([LineSerial(line=line, number="SN1"), LineSerial(line=line, number="sn 1")])
    with pytest.raises(BusinessError, match="repetate"):
        post_document(doc)


def test_serial_check_compares_clean_numbers(company, warehouse, make_doc, vendor, tracked):
    doc = make_doc("receipt", vendor, D1, [(tracked, "1", "10")])
    LineSerial.objects.create(line=doc.lines.get(), number="SN1001")
    post_document(doc)
    api = api_for(user_with_role("ana", "admin"))
    result = api.post("/api/serials/check/", {"product": tracked.id, "numbers": ["sn 1001"]}, format="json").data
    assert [item["number"] for item in result["existing"]] == ["SN1001"]


def test_old_serials_are_brought_to_the_same_rules(company, warehouse, make_doc, vendor, tracked):
    doc = make_doc("receipt", vendor, D1, [(tracked, "2", "10")])
    line = doc.lines.get()
    LineSerial.objects.bulk_create([LineSerial(line=line, number="K1"), LineSerial(line=line, number="K2")])
    post_document(doc)
    # Cum aratau seriile scrise inainte de reguli: cu spatii si litere mici; doua dintre ele sunt de fapt aceeasi serie.
    LineSerial.objects.filter(number="K1").update(number="k 1")
    SerialNumber.objects.filter(number="K1").update(number="k 1")
    SerialNumber.objects.filter(number="K2").update(number="k1 ")
    session = counting.start(company, warehouse, "Vechi")
    CountSerial.objects.create(session=session, item=counting._item(session, tracked), number="zz 7", key="zz 7")
    migration = importlib.import_module("stock.migrations.0006_clean_serials")
    report = migration.clean_stored(apps)
    assert sorted(LineSerial.objects.values_list("number", flat=True)) == ["K1", "K2"]
    assert list(CountSerial.objects.values_list("number", "key")) == [("ZZ7", "zz7")]
    # Seria care ar fi devenit dublura ramane cum era si e numarata, ca sa fie rezolvata de mana.
    assert sorted(SerialNumber.objects.values_list("number", flat=True)) == ["K1", "k1 "]
    assert report == {"changed": 3, "skipped": 1}


# Aceeasi forma ca prima serie scanata la produs.


def test_same_style_means_same_length_and_separators_in_the_same_places():
    from core.serials import same_style

    assert same_style("SN12-AB", "XY34-CD")
    assert same_style("5CD123X7", "5CD12AB3")
    assert not same_style("SN12-AB", "SN12-ABC")
    assert not same_style("SN12-AB", "SN1-2AB")
    assert not same_style("SN12AB7", "SN12-AB")


def test_counting_asks_before_taking_a_serial_unlike_the_first_one(company, warehouse, tracked):
    session = counting.start(company, warehouse, "Inventar")
    counting.scan(session, tracked, "PF2A7K91")
    counting.scan(session, tracked, "PF2B8M02")
    with pytest.raises(BusinessError, match="altă formă decât PF2A7K91"):
        counting.scan(session, tracked, "4840000000011")
    counting.scan(session, tracked, "4840000000011", force=True)
    assert CountSerial.objects.count() == 3


def test_api_reports_the_odd_serial_and_takes_it_only_when_told(company, warehouse, tracked):
    api = api_for(user_with_role("ana", "admin"))
    pk = api.post("/api/counts/", {"warehouse": warehouse.id}, format="json").data["id"]
    url = f"/api/counts/{pk}/products/{tracked.id}/"
    api.post(url, {"action": "scan", "number": "PF2A7K91"}, format="json")
    odd = api.post(url, {"action": "scan", "number": "123"}, format="json")
    assert odd.status_code == 200 and odd.data["odd"] == {"number": "123", "like": "PF2A7K91"} and odd.data["qty"] == "1"
    taken = api.post(url, {"action": "scan", "number": "123", "force": True}, format="json")
    assert taken.data["qty"] == "2" and "odd" not in taken.data
