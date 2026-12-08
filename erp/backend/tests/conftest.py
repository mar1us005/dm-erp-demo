from datetime import date
from decimal import Decimal

import pytest

from cash.models import MoneyAccount
from catalog.models import Product, Warehouse
from core.models import Company
from documents.models import Document, DocumentLine
from documents.services import post_document
from partners.models import Partner


@pytest.fixture(autouse=True)
def fast_passwords(settings):
    """In teste parolele se cripteaza repede: algoritmul real e lent intentionat (~0,4 s pe parola)."""
    settings.PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]


@pytest.fixture(autouse=True)
def quiet_traffic(monkeypatch):
    """Traficul se scrie doar cand testul cere; altfel ar adauga interogari in masuratori."""
    from django.core.cache import cache

    from accounts import middleware

    cache.clear()
    middleware._pending.clear()
    monkeypatch.setattr(middleware, "FLUSH_EVERY", 10**9)


@pytest.fixture
def company(db):
    firm = Company.objects.create(name="Firma Test", fiscal_code="1000000000001")
    MoneyAccount.objects.create(company=firm, name="Casa", is_default=True)
    return firm


@pytest.fixture
def warehouse(company):
    return Warehouse.objects.create(company=company, name="Depozit central")


@pytest.fixture
def product(db):
    return Product.objects.create(code="P1", name="Monitor")


@pytest.fixture
def vendor(db):
    return Partner.objects.create(name="Furnizor SRL")


@pytest.fixture
def client(db):
    return Partner.objects.create(name="Client SRL")


@pytest.fixture
def make_doc(company, warehouse):
    def _make(doc_type, partner, day, lines=(), total=None):
        doc = Document.objects.create(
            company=company,
            doc_type=doc_type,
            date=day,
            partner=partner,
            warehouse=warehouse,
            total=Decimal(total or 0),
        )
        for product, qty, price, *vat in lines:
            DocumentLine.objects.create(
                document=doc,
                product=product,
                qty=Decimal(qty),
                price=Decimal(price),
                vat_rate=Decimal(vat[0] if vat else 0),
            )
        return doc

    return _make


@pytest.fixture
def receipt(make_doc, vendor, product):
    def _receipt(day, qty, price, item=None):
        doc = make_doc("receipt", vendor, day, [(item or product, qty, price)])
        post_document(doc)
        return doc

    return _receipt


@pytest.fixture
def invoice(make_doc, client, product):
    def _invoice(day, qty, price="100", item=None, post=True):
        doc = make_doc("invoice", client, day, [(item or product, qty, price)])
        if post:
            post_document(doc)
        return doc

    return _invoice


D1 = date(2026, 1, 10)
D2 = date(2026, 1, 20)
D3 = date(2026, 1, 30)
