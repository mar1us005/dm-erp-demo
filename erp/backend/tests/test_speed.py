"""Listele mari raspund cu un numar fix de interogari, oricate randuri ar avea."""
import gzip
from datetime import date

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext

from documents.models import Document
from partners.models import Partner
from settlements.models import PartnerMove

from .helpers import api_for, user_with_role


def queries_for(api, url):
    with CaptureQueriesContext(connection) as captured:
        response = api.get(url)
    assert response.status_code == 200, response.content
    return response, len(captured)


@pytest.fixture
def admin_api(db):
    from accounts import policy

    # Regulile de securitate se citesc din baza o data la 30 de secunde; masuratorile pornesc cu ele deja citite.
    policy.current()
    return api_for(user_with_role("sef", "admin"))


def test_partner_list_does_not_query_per_partner(admin_api, company):
    partners = Partner.objects.bulk_create([Partner(name=f"P{i}") for i in range(30)])
    doc = Document.objects.create(company=company, doc_type="invoice", date=date(2026, 11, 1))
    PartnerMove.objects.bulk_create([PartnerMove(partner=p, document=doc, date=doc.date, amount=10) for p in partners])
    response, count = queries_for(admin_api, "/api/partners/")
    assert count <= 6
    assert {row["balance"] for row in response.data} == {"10.00"}


def test_document_list_is_light(admin_api, make_doc, client, product):
    for _ in range(20):
        make_doc("invoice", client, date(2026, 11, 1), [(product, "1", "10")])
    response, count = queries_for(admin_api, "/api/documents/")
    assert count <= 6
    assert "lines" not in response.data[0]
    assert len(response.data) == 20


def test_document_detail_keeps_lines(admin_api, make_doc, client, product):
    doc = make_doc("invoice", client, date(2026, 11, 1), [(product, "1", "10")])
    assert len(admin_api.get(f"/api/documents/{doc.id}/").data["lines"]) == 1


def test_document_list_limit_and_status(admin_api, make_doc, client):
    for day in range(1, 6):
        make_doc("invoice", client, date(2026, 11, day))
    Document.objects.filter(date=date(2026, 11, 5)).update(status=Document.POSTED)
    newest = admin_api.get("/api/documents/?limit=2").data
    assert [row["date"] for row in newest] == ["2026-11-05", "2026-11-04"]
    assert len(admin_api.get("/api/documents/?status=draft").data) == 4


def test_api_answers_are_compressed(admin_api, company):
    Partner.objects.bulk_create([Partner(name=f"Partener {i} SRL") for i in range(80)])
    response = admin_api.get("/api/partners/", HTTP_ACCEPT_ENCODING="gzip")
    assert response["Content-Encoding"] == "gzip"
    assert gzip.decompress(response.content)


def test_login_answer_is_never_compressed(db):
    from rest_framework.test import APIClient

    response = APIClient().post("/api/login/", {"username": "x", "password": "y" * 300}, HTTP_ACCEPT_ENCODING="gzip")
    assert not response.has_header("Content-Encoding")


def test_django_admin_site_is_closed(db, settings):
    from rest_framework.test import APIClient

    assert APIClient().get("/admin/login/").status_code in (200, 404)
    assert b"csrfmiddlewaretoken" not in APIClient().get("/admin/login/").content
