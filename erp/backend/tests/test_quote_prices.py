"""Pretul propus pe oferta si pe contul de plata: din cel mai mic pret al concurentilor, dar nu sub cost + adaosul minim."""
from decimal import Decimal

import pytest

from catalog.models import Product
from insights import quote_prices
from insights.models import CompetitorOffer

from .conftest import D1
from .helpers import api_for, user_with_role

pytestmark = pytest.mark.django_db


def market(product, price, in_stock=True, site="ultra", state="auto"):
    number = CompetitorOffer.objects.count() + 1
    return CompetitorOffer.objects.create(product=product, site=site, url=f"https://shop.test/p{number}", state=state,
                                          price=Decimal(price), currency="MDL", in_stock=in_stock, name=product.name)


def test_price_is_the_cheapest_competitor_minus_the_rule_rounded_to_nine(product):
    market(product, "2899")
    market(product, "3050", site="xstore")
    found = quote_prices.suggest([product.id])[product.id]
    assert found["price"] == "2889.00" and found["source"] == "market"
    assert found["market"] == "2899.00" and found["site"] == "ultra"


def test_competitors_with_stock_come_first(product):
    market(product, "2500", in_stock=False)
    market(product, "2899")
    assert quote_prices.suggest([product.id])[product.id]["market"] == "2899.00"


def test_unconfirmed_or_refused_pages_do_not_count(product):
    market(product, "1000", state="doubt")
    market(product, "1100", state="refused")
    assert product.id not in quote_prices.suggest([product.id])


def test_price_never_goes_under_cost_plus_the_minimum_markup(product, receipt):
    receipt(D1, "2", "2800")
    market(product, "2899")
    found = quote_prices.suggest([product.id])[product.id]
    assert found["source"] == "floor"
    assert found["price"] == "2949.00"  # 2800 + 5% = 2940, rotunjit la 9


def test_rule_can_be_changed(product):
    quote_prices.save_rule({"below": "50", "min_markup": "10", "nine": False})
    market(product, "2899")
    assert quote_prices.suggest([product.id])[product.id]["price"] == "2849.00"
    assert quote_prices.rule() == {"below": "50", "min_markup": "10", "nine": False}


def test_product_without_market_price_is_left_out(product):
    other = Product.objects.create(code="P2", name="Mouse")
    market(other, "199")
    assert set(quote_prices.suggest([product.id, other.id])) == {other.id}


def test_seller_gets_prices_without_cost_and_storekeeper_gets_nothing(product, receipt):
    receipt(D1, "1", "2000")
    market(product, "2899")
    seller = api_for(user_with_role("vanzator-oferta", "seller"))
    answer = seller.get(f"/api/competitors/quote/?products={product.id}")
    assert answer.status_code == 200
    row = answer.json()["prices"][str(product.id)]
    assert row["price"] == "2889.00" and "cost" not in row and "source" not in row
    assert "min_markup" not in answer.json()["rule"]
    keeper = api_for(user_with_role("depozitar-oferta", "storekeeper"))
    assert keeper.get(f"/api/competitors/quote/?products={product.id}").status_code == 403


def test_only_who_sets_prices_changes_the_rule():
    seller = api_for(user_with_role("vanzator-regula", "seller"))
    assert seller.put("/api/competitors/quote/", {"below": "1"}, format="json").status_code == 403
    admin = api_for(user_with_role("admin-regula", "admin"))
    answer = admin.put("/api/competitors/quote/", {"below": "20", "min_markup": "3", "nine": True}, format="json")
    assert answer.status_code == 200 and answer.json()["rule"]["below"] == "20"
    assert admin.put("/api/competitors/quote/", {"below": "-5"}, format="json").status_code == 400


def test_seller_cannot_register_an_offer_under_cost(make_doc, client, product, receipt):
    from django.contrib.auth.models import User

    from api.access import assign_role

    receipt(D1, "1", "2000")
    offer = make_doc("offer", client, D1, [(product, "1", "1500")])
    seller = user_with_role("vanzator-sub-cost", "seller")
    answer = api_for(seller).post(f"/api/documents/{offer.id}/post/")
    assert answer.status_code == 400 and "sub cost" in answer.json()["detail"] and "Monitor" not in answer.json()["detail"]
    from accounts.models import ChangeEntry

    assert ChangeEntry.objects.filter(model="Document sub cost", object_id=str(offer.id)).exists()
    boss = User.objects.create_user("sef-sub-cost", password="x")
    assign_role(boss, "admin")
    assert api_for(boss).post(f"/api/documents/{offer.id}/post/").status_code == 200


def test_last_prices_for_the_client(make_doc, client, product, receipt):
    from documents.services import post_document

    receipt(D1, "1", "1000")
    old = make_doc("offer", client, D1, [(product, "1", "2600")])
    post_document(old)
    sale = make_doc("invoice", client, D1, [(product, "1", "2550")])
    sale.lines.update(discount=Decimal("10"))
    post_document(sale)
    last = quote_prices.last_prices(client.id, [product.id])[product.id]
    assert last["offered"]["price"] == "2600.00" and last["offered"]["number"] == old.number
    assert last["sold"]["price"] == "2295.00"


def test_last_prices_only_from_documents_the_role_sees(make_doc, client, product, receipt):
    from documents.services import post_document

    receipt(D1, "1", "1000")
    sale = make_doc("invoice", client, D1, [(product, "1", "2550")])
    post_document(sale)
    assert quote_prices.last_prices(client.id, [product.id], ["offer"]) == {}
    keeper = api_for(user_with_role("depozit-ultimul", "warehouse"))
    assert keeper.get(f"/api/competitors/quote/?products={product.id}&partner={client.id}").status_code == 403
