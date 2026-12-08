"""Meniul Service: ce asteapta, sarcinile automate, reincercarea unui singur obiect si verificarea unui singur partener."""
import pytest

from accounts.models import ChangeEntry
from core import tasks
from efactura.models import IncomingInvoice
from sync1c.models import ExchangeItem

from .helpers import api_for, user_with_role


@pytest.fixture
def admin(db):
    return user_with_role("sef", "admin")


def test_waiting_counts_follow_the_role(admin, company):
    IncomingInvoice.objects.create(company=company, seria="AA", number="1", supplier_idno="100", total=10, vat_total=2, xml="<x/>")
    ExchangeItem.objects.create(company=company, kind="product", object_id=1, state=ExchangeItem.ERROR)
    ExchangeItem.objects.create(company=company, kind="product", object_id=2)
    data = api_for(admin).get("/api/service/waiting/").data
    assert data == {"incoming": 1, "efactura": 0, "bank": 0, "onec_pending": 1, "onec_refused": 1}
    # Depozitarul nu lucreaza cu niciuna: nu primeste nicio cifra.
    assert api_for(user_with_role("dan", "storekeeper")).get("/api/service/waiting/").data == {}


def test_tasks_keep_a_history_and_can_be_switched_off(admin, monkeypatch):
    monkeypatch.setitem(tasks.TASKS, "bnm", ("Cursul oficial BNM", "din oră în oră", lambda: "2 zile noi"))
    api = api_for(admin)
    done = api.post("/api/service/status/", {"code": "bnm"}, format="json").data
    assert done["history"][0]["code"] == "bnm" and done["history"][0]["ok"] is True and done["history"][0]["message"] == "2 zile noi"
    off = api.post("/api/service/status/", {"code": "bnm", "enabled": False}, format="json").data
    row = next(item for item in off["tasks"] if item["code"] == "bnm")
    assert row["enabled"] is False and row["schedule"] == "oprită" and tasks.enabled("bnm") is False
    assert ChangeEntry.objects.filter(model="Sarcină automată").count() == 2
    assert api.post("/api/service/status/", {"code": "backup", "enabled": False}, format="json").status_code == 400
    # Operatorul vede starea, dar nu porneste si nu opreste nimic.
    operator = api_for(user_with_role("ana", "operator"))
    assert operator.get("/api/service/status/").status_code == 200
    assert operator.post("/api/service/status/", {"code": "bnm"}, format="json").status_code == 403


def test_one_refused_object_is_sent_again(admin, company):
    first = ExchangeItem.objects.create(company=company, kind="product", object_id=1, state=ExchangeItem.ERROR, label="Laptop")
    second = ExchangeItem.objects.create(company=company, kind="product", object_id=2, state=ExchangeItem.ERROR, label="Mouse")
    api = api_for(admin)
    errors = api.get(f"/api/sync1c/summary/?company={company.id}").data["errors"]
    assert {row["id"] for row in errors} == {first.pk, second.pk}
    assert api.post("/api/sync1c/retry/", {"company": company.id, "id": first.pk}, format="json").data == {"retried": 1}
    first.refresh_from_db()
    second.refresh_from_db()
    assert (first.state, second.state) == (ExchangeItem.PENDING, ExchangeItem.ERROR)
