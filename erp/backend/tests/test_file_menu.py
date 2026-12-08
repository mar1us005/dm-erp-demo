"""Meniul Fisier: despre program, blocarea ecranului, numerotarea documentelor, exportul, importul si notificarile."""
from decimal import Decimal
from io import BytesIO

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from openpyxl import Workbook, load_workbook
from rest_framework.test import APIClient

from accounts import policy
from accounts.models import ChangeEntry, DeviceSession
from catalog.models import Product, ProductGroup
from core import about, exchange, notices
from core.exceptions import BusinessError
from documents import flow, numbering
from documents.models import Document, Sequence
from documents.services import post_document
from partners.models import Partner
from sync1c.models import SyncJob

from .conftest import D1
from .helpers import PASSWORD, api_for, user_with_role


@pytest.fixture
def admin(db):
    return user_with_role("sef", "admin")


def sheet(*rows, name="date.xlsx"):
    book = Workbook()
    for row in rows:
        book.active.append(list(row))
    out = BytesIO()
    book.save(out)
    return SimpleUploadedFile(name, out.getvalue())


def send(api, kind, upload, apply=False):
    body = {"kind": kind, "file": upload}
    if apply:
        body["apply"] = "1"
    return api.post("/api/import/", body, format="multipart")


# Despre DM


def test_about_is_readable_by_every_role(db, settings):
    settings.ERP_VERSION = "erp-20261117-103002"
    data = api_for(user_with_role("dan", "storekeeper")).get("/api/about/").data
    assert data["version"] == "erp-20261117-103002" and data["published"].day == 17
    assert data["news"][0]["items"] and data["onec_base"] == ""


def test_version_without_a_date_is_still_shown(settings):
    settings.ERP_VERSION = ""
    assert about.info()["version"] == "dezvoltare" and about.info()["published"] is None


# Blocarea ecranului


def logged(username):
    key = APIClient().post("/api/login/", {"username": username, "password": PASSWORD}).data["token"]
    api = APIClient()
    api.credentials(HTTP_AUTHORIZATION=f"Token {key}")
    return api


def test_locked_screen_refuses_everything_until_the_password(admin):
    api = logged("sef")
    assert api.post("/api/me/lock/").data == {"locked": True}
    assert api.get("/api/me/").data["locked"] is True
    assert api.get("/api/products/").status_code == 403
    assert api.post("/api/me/unlock/", {"password": "gresita"}, format="json").status_code == 400
    assert api.get("/api/products/").status_code == 403
    assert api.post("/api/me/unlock/", {"password": PASSWORD}, format="json").data == {"locked": False}
    assert api.get("/api/products/").status_code == 200


def test_lock_holds_only_that_device(admin):
    first, second = logged("sef"), logged("sef")
    first.post("/api/me/lock/")
    assert second.get("/api/products/").status_code == 200


def test_too_many_wrong_passwords_close_the_locked_session(admin):
    api = logged("sef")
    api.post("/api/me/lock/")
    answers = [api.post("/api/me/unlock/", {"password": "x"}, format="json").status_code for _ in range(5)]
    assert answers == [400, 400, 400, 400, 401]
    assert not DeviceSession.objects.filter(user=admin).exists()


def test_auto_lock_minutes_reach_every_user(admin):
    assert api_for(admin).get("/api/me/").data["lock_idle_minutes"] == 0
    policy.save({"lock_idle_minutes": 10})
    assert api_for(user_with_role("ana", "operator")).get("/api/me/").data["lock_idle_minutes"] == 10


# Numerotarea documentelor


def test_numbering_lists_every_document_type(admin, company):
    data = api_for(admin).get(f"/api/system/documents/?company={company.pk}").data
    invoice = next(row for row in data["numbering"] if row["doc_type"] == "invoice")
    assert (invoice["prefix"], invoice["next"], invoice["example"]) == ("FAC", 1, "FAC-000001")
    assert data["print_lang"] == "ro"


def test_admin_sets_the_next_number_and_prefix(admin, company, make_doc, client, product, receipt):
    receipt(D1, 5, 10)
    api = api_for(admin)
    url = f"/api/system/documents/?company={company.pk}"
    answer = api.patch(url, {"doc_type": "invoice", "prefix": "fv", "next": 500}, format="json")
    invoice = next(row for row in answer.data["numbering"] if row["doc_type"] == "invoice")
    assert invoice["example"] == "FV-000500"
    doc = post_document(make_doc("invoice", client, D1, [(product, 1, 100)]))
    assert doc.number == "FV-000500"
    entry = ChangeEntry.objects.get(model="Numerotarea documentelor")
    assert entry.changes == {"următorul număr": ["FAC-000001", "FV-000500"]}


def test_next_number_cannot_repeat_an_existing_one(admin, company, make_doc, client, product, receipt):
    receipt(D1, 5, 10)
    post_document(make_doc("invoice", client, D1, [(product, 1, 100)]))
    with pytest.raises(BusinessError, match="FAC-000001"):
        numbering.change(company, "invoice", next_number=1)
    assert Sequence.objects.get(company=company, doc_type="invoice").last == 1
    numbering.change(company, "invoice", next_number=2)


def test_prefix_must_be_short_letters_or_digits(admin, company):
    for bad in ("", "FAC TURA", "PREALUNG7", "F-1"):
        with pytest.raises(BusinessError):
            numbering.change(company, "invoice", prefix=bad)


def test_print_language_is_proposed_to_everyone(admin, company):
    api = api_for(admin)
    url = f"/api/system/documents/?company={company.pk}"
    assert api.patch(url, {"print_lang": "ru"}, format="json").data["print_lang"] == "ru"
    assert api.patch(url, {"print_lang": "de"}, format="json").status_code == 400
    assert api_for(user_with_role("ana", "operator")).get("/api/me/").data["print_lang"] == "ru"
    assert api_for(user_with_role("ion", "operator")).get(url).status_code == 403


# Export


def cells(content):
    return [list(row) for row in load_workbook(BytesIO(content)).active.iter_rows(values_only=True)]


def test_export_products_opens_in_excel(admin):
    Product.objects.create(code="L1", name="Laptop", barcode="594", sale_price=100, tracks_serials=True)
    answer = api_for(admin).get("/api/export/?kind=products")
    assert answer.status_code == 200 and "products-" in answer["Content-Disposition"]
    rows = cells(answer.content)
    assert rows[0][:3] == ["Cod", "Denumire", "Cod de bare"] and rows[1][:3] == ["L1", "Laptop", "594"]
    assert ChangeEntry.objects.filter(model="Export în fișier", title="Produse").exists()


def test_export_never_writes_a_formula(admin):
    Partner.objects.create(name="=cmd|' /C calc'!A0")
    rows = cells(api_for(admin).get("/api/export/?kind=partners").content)
    assert rows[1][0] == "'=cmd|' /C calc'!A0"


def test_export_documents_follows_period_and_role(admin, company, make_doc, client, vendor, product):
    make_doc("receipt", vendor, D1, [(product, 1, 10)])
    make_doc("invoice", client, D1, [(product, 1, 10)])
    url = f"/api/export/?kind=documents&company={company.pk}&date_from={D1.isoformat()}&date_to={D1.isoformat()}"
    assert len(cells(api_for(admin).get(url).content)) == 3
    seller = api_for(user_with_role("vio", "seller"))
    assert [row[0] for row in cells(seller.get(url).content)[1:]] == ["Factură"]
    assert len(cells(api_for(admin).get(f"/api/export/?kind=documents&company={company.pk}&date_from=2099-01-01").content)) == 1


def test_export_respects_the_role(db):
    keeper = api_for(user_with_role("dan", "storekeeper"))
    assert keeper.get("/api/export/?kind=products").status_code == 403
    assert keeper.get("/api/export/?kind=altceva").status_code == 400


# Import


def test_import_preview_writes_nothing(admin):
    Product.objects.create(code="L1", name="Laptop", sale_price=100)
    upload = sheet(["Cod", "Denumire", "Preț"], ["L1", "Laptop 15", "120"], ["N1", "Monitor", "50"], ["", "", "5"])
    data = send(api_for(admin), "products", upload).data
    assert data["summary"] == {"new": 1, "changed": 1, "same": 0, "error": 1}
    changed = next(row for row in data["rows"] if row["status"] == "changed")
    assert ["Laptop", "Laptop 15"] in changed["changes"].values() and ["100", "120"] in changed["changes"].values()
    assert Product.objects.count() == 1 and Product.objects.get(code="L1").name == "Laptop"


def test_import_with_errors_writes_nothing(admin):
    upload = sheet(["Cod", "Denumire", "Preț", "Grupă"], ["N1", "Monitor", "abc", ""], ["N2", "Cablu", "5", "Nu există"])
    answer = send(api_for(admin), "products", upload, apply=True)
    assert answer.status_code == 400 and "2 rânduri" in answer.data["detail"]
    assert Product.objects.count() == 0


def test_import_applies_new_and_changed_rows(admin):
    group = ProductGroup.objects.create(name="Monitoare")
    Product.objects.create(code="L1", name="Laptop", sale_price=100)
    upload = sheet(
        ["Cod", "Denumire", "Cod de bare", "Grupă", "TVA %", "Preț de vânzare", "Evidență pe serii"],
        ["L1", "Laptop", "", "", "", "130,50", ""],
        [1001.0, "Monitor 24", "594000", "monitoare", "20", "2 400", "da"],
    )
    assert send(api_for(admin), "products", upload, apply=True).data["applied"] == {"new": 1, "changed": 1, "same": 0, "error": 0}
    monitor = Product.objects.get(code="1001")
    assert (monitor.name, monitor.barcode, monitor.group, monitor.sale_price, monitor.tracks_serials) == ("Monitor 24", "594000", group, 2400, True)
    assert str(Product.objects.get(code="L1").sale_price) == "130.5000"
    entry = ChangeEntry.objects.get(model="Import din fișier")
    assert entry.changes == {"rânduri noi": ["", "1"], "rânduri schimbate": ["", "1"]}


def test_import_matches_partners_by_fiscal_code(admin):
    Partner.objects.create(name="Vechi SRL", fiscal_code="1002600012345")
    upload = sheet(["Denumire", "Cod fiscal", "Telefon"], ["Nou SRL", "1002600012345", "022 111"], ["Alt SRL", "", ""])
    assert send(api_for(admin), "partners", upload, apply=True).data["applied"]["changed"] == 1
    assert Partner.objects.get(fiscal_code="1002600012345").phone == "022 111"
    assert Partner.objects.filter(name="Alt SRL").exists() and Partner.objects.count() == 2


def test_exported_products_import_back_unchanged(admin):
    Product.objects.create(code="L1", name="Laptop", barcode="594", sale_price=100, tracks_serials=True)
    content = api_for(admin).get("/api/export/?kind=products").content
    data = send(api_for(admin), "products", SimpleUploadedFile("produse.xlsx", content)).data
    assert data["summary"] == {"new": 0, "changed": 0, "same": 1, "error": 0}


def test_import_refuses_other_files_and_other_roles(admin):
    api = api_for(admin)
    assert send(api, "products", SimpleUploadedFile("date.pdf", b"%PDF")).status_code == 400
    assert send(api, "products", SimpleUploadedFile("date.xlsx", b"nu e excel")).status_code == 400
    assert send(api, "documents", sheet(["Cod", "Denumire"], ["A", "B"])).status_code == 400
    operator = api_for(user_with_role("ana", "operator"))
    assert send(operator, "products", sheet(["Cod", "Denumire"], ["A", "B"])).status_code == 403


def test_headers_are_read_without_diacritics_and_case():
    rows = exchange.read_sheet(sheet(["  DENUMIRE ", "Preț de vânzare", ""], ["Laptop", 100.0, "ignorat"]))
    assert rows == [{"denumire": "Laptop", "pret de vanzare": "100"}]


# Notificari


def test_operator_is_told_about_documents_back_from_the_warehouse(db, make_doc, vendor, product):
    doc = make_doc("receipt", vendor, D1, [(product, 1, 10)])
    Document.objects.filter(pk=doc.pk).update(flow=flow.SCANNED)
    operator = user_with_role("ana", "operator")
    items = notices.for_user(operator)
    assert [(item["kind"], item["doc"], item["action"]) for item in items if item["kind"] == "scanned"] == [("scanned", doc.pk, "document")]
    assert items[0]["text"] == "Scanat la depozit, de înregistrat: Intrare marfă fără număr, Furnizor SRL"
    keeper = user_with_role("dan", "storekeeper")
    assert not [item for item in notices.for_user(keeper) if item["kind"] == "scanned"]


def test_storekeeper_is_told_what_waits_to_be_scanned(db, make_doc, vendor, product):
    doc = make_doc("receipt", vendor, D1, [(product, 1, 10)])
    Document.objects.filter(pk=doc.pk).update(flow=flow.WAREHOUSE)
    api = api_for(user_with_role("dan", "storekeeper"))
    assert api.get("/api/notifications/").data == [{"kind": "warehouse", "text": "1 document așteaptă scanarea la depozit", "action": "scanQueue"}]


def test_failed_sync_reaches_only_who_works_with_1c(admin, company):
    SyncJob.objects.create(company=company, action="send", state=SyncJob.ERROR, message="Cod ocupat.")
    assert [item["action"] for item in notices.for_user(admin)] == ["sync1c"]
    assert notices.for_user(user_with_role("ana", "operator")) == []


# Preturi pe grile si serii


@pytest.fixture
def grids(db):
    from catalog.models import PriceList

    PriceList.objects.all().delete()  # baza porneste cu grilele implicite; testul are nevoie de doua, cunoscute
    return PriceList.objects.create(name="Retail", is_default=True), PriceList.objects.create(name="Dealer", order=1)


def test_prices_export_and_import_back(admin, grids):
    from catalog.models import ProductPrice

    retail, dealer = grids
    laptop = Product.objects.create(code="L1", name="Laptop", sale_price=100)
    Product.objects.create(code="C1", name="Cablu", sale_price=5)
    ProductPrice.objects.create(price_list=dealer, product=laptop, price=80)
    api = api_for(admin)
    rows = cells(api.get("/api/export/?kind=prices").content)
    assert rows[0] == ["Cod", "Denumire", "Retail", "Dealer"]
    assert rows[1] == ["C1", "Cablu", 5, None] and rows[2] == ["L1", "Laptop", 100, 80]
    upload = sheet(["Cod", "Retail", "Dealer"], ["L1", "110", "80"], ["C1", "", "4,50"], ["X9", "1", ""])
    preview = send(api, "prices", upload).data
    assert preview["summary"] == {"new": 0, "changed": 2, "same": 0, "error": 1}
    assert send(api, "prices", sheet(["Cod", "Retail", "Dealer"], ["L1", "110", "80"], ["C1", "", "4,50"]), apply=True).data["applied"]["changed"] == 2
    laptop.refresh_from_db()
    assert laptop.sale_price == 110
    assert ProductPrice.objects.get(price_list=dealer, product__code="C1").price == Decimal("4.50")
    assert ProductPrice.objects.get(price_list=dealer, product=laptop).price == 80
    # Pretul pe grila schimbat din fisier ramane in jurnal, cu valoarea veche si cea noua.
    from accounts.models import ChangeEntry

    entry = ChangeEntry.objects.get(model="Preț pe grilă")
    assert entry.title == "Cablu" and entry.changes == {"Dealer": ["calculat", "4.50"]} and entry.user == admin


def test_negative_price_is_refused(admin, grids):
    Product.objects.create(code="L1", name="Laptop", sale_price=100)
    answer = send(api_for(admin), "prices", sheet(["Cod", "Dealer"], ["L1", "-5"]), apply=True)
    assert answer.status_code == 400


def test_serials_export_says_where_each_one_is(admin, company, warehouse, make_doc, vendor):
    from stock.models import SerialNumber

    laptop = Product.objects.create(code="L1", name="Laptop", tracks_serials=True)
    doc = make_doc("receipt", vendor, D1, [(laptop, 2, 10)])
    line = doc.lines.first()
    from documents.models import LineSerial

    LineSerial.objects.bulk_create([LineSerial(line=line, number="SN1"), LineSerial(line=line, number="SN2")])
    post_document(doc)
    assert SerialNumber.objects.count() == 2
    rows = cells(api_for(admin).get("/api/export/?kind=serials").content)
    assert rows[0] == ["Cod", "Denumire", "Serie", "Depozit", "Stare"]
    assert rows[1] == ["L1", "Laptop", "SN1", warehouse.name, "în stoc"]


# Contul meu si alegerile tinute pe cont


def test_user_changes_his_own_name(db):
    ana = user_with_role("ana", "operator")
    api = api_for(ana)
    assert api.patch("/api/me/", {"name": "  Ana Popa "}, format="json").data["name"] == "Ana Popa"
    assert ChangeEntry.objects.get(model="Utilizator").changes == {"nume": ["", "Ana Popa"]}
    assert api.patch("/api/me/", {"name": "Ana Popa", "role": "admin"}, format="json").data["role"] == "operator"
    assert ChangeEntry.objects.filter(model="Utilizator").count() == 1


def test_user_sees_only_his_own_logins(admin):
    user_with_role("ana", "operator")
    APIClient().post("/api/login/", {"username": "ana", "password": "gresita"})
    logged("ana")
    logged("sef")
    rows = api_for(DeviceSession.objects.filter(user__username="ana").first().user).get("/api/me/logins/").data
    assert [row["ok"] for row in rows] == [True, False]
    assert all("ana" not in str(row.get("reason")) for row in rows) and len(rows) == 2


def test_desk_choices_follow_the_account(db):
    from accounts import desk

    ana = user_with_role("ana", "operator")
    api = api_for(ana)
    assert api.get("/api/me/desk/").data == {"commands": [], "windows": [], "recent": [], "seen_version": "", "lists": {}}
    body = {
        "commands": ["Stare depozit", "Stare depozit", "x" * 200, 5],
        "windows": [{"key": "stock", "title": "Stare depozit", "view": {"kind": "stock"}}, {"key": "new-1", "view": {"kind": "document"}},
                    {"key": "mare", "view": {"kind": "x", "date": "y" * 2000}}, "stricat"],
        "recent": [{"docId": "7", "docType": "invoice", "title": "FAC-000007"}, {"docId": "abc", "docType": "invoice"}],
        "altceva": "ignorat",
    }
    saved = api.put("/api/me/desk/", body, format="json").data
    assert saved["commands"] == ["Stare depozit", "x" * 80, "5"]
    assert saved["windows"] == [{"key": "stock", "title": "Stare depozit", "view": {"kind": "stock"}}]
    assert saved["recent"] == [{"docId": 7, "docType": "invoice", "title": "FAC-000007"}]
    # O schimbare partiala nu sterge restul, iar alt cont nu vede nimic.
    assert api.put("/api/me/desk/", {"seen_version": "erp-20261117-122440"}, format="json").data["commands"] == saved["commands"]
    assert desk.load(user_with_role("ion", "operator"))["commands"] == []


def test_list_choices_follow_the_account(db):
    api = api_for(user_with_role("ana", "operator"))
    api.put("/api/me/desk/", {"commands": ["Stare depozit"]}, format="json")
    body = {"lists": {"contracts": {"filter": "all", "sort": {"key": "ends", "direction": "desc"}}, "mare": {"x": "y" * 2000}, "stricat": "text"}}
    saved = api.put("/api/me/desk/", body, format="json").data
    assert saved["lists"] == {"contracts": {"filter": "all", "sort": {"key": "ends", "direction": "desc"}}}
    # Bara rapida ramane cum era, iar listele raman la schimbarea barei.
    assert saved["commands"] == ["Stare depozit"]
    assert api.put("/api/me/desk/", {"commands": []}, format="json").data["lists"] == saved["lists"]


def test_new_display_options_are_kept_and_unknown_ones_dropped(db):
    api = api_for(user_with_role("ana", "operator"))
    body = {"theme": "night", "stickyhead": "on", "numfmt": "space", "bellevery": "5", "printlang": "ru", "tabsplace": "sus", "altceva": "x"}
    saved = api.put("/api/me/display/", body, format="json").data
    assert (saved["theme"], saved["stickyhead"], saved["numfmt"], saved["bellevery"], saved["printlang"]) == ("night", "on", "space", "5", "ru")
    assert saved["tabsplace"] == "bottom" and "altceva" not in saved
    assert saved["keys"]["company"] == "" and saved["keys"]["lock"] == "ctrl+shift+l"


def test_admin_sets_the_starting_look_for_new_accounts(admin):
    api_for(admin).put("/api/me/display/?as_default=1", {"density": "compact", "zebra": "on"}, format="json")
    fresh = api_for(user_with_role("nou", "operator")).get("/api/me/display/").data
    assert (fresh["density"], fresh["zebra"]) == ("compact", "on")
    # Un operator nu poate schimba punctul de pornire al altora.
    api_for(user_with_role("ana", "operator")).put("/api/me/display/?as_default=1", {"density": "comfortable"}, format="json")
    assert api_for(user_with_role("alt", "operator")).get("/api/me/display/").data["density"] == "compact"


def test_site_feed_can_be_switched_off(admin):
    Product.objects.create(code="L1", name="Laptop", sale_price=100)
    api = api_for(admin)
    feed = api.get("/api/feed/settings/").data
    assert feed["enabled"] is True and feed["products"] == 1
    public = APIClient()
    assert public.get(f"/api/feed/products/?key={feed['key']}").status_code == 200
    assert api.patch("/api/feed/settings/", {"enabled": False}, format="json").data["enabled"] is False
    assert public.get(f"/api/feed/products/?key={feed['key']}").status_code == 403
    assert ChangeEntry.objects.get(model="Flux pentru site").changes == {"flux": ["pornit", "oprit"]}
    assert api.patch("/api/feed/settings/", {"enabled": True}, format="json").data["enabled"] is True
    assert public.get(f"/api/feed/products/?key={feed['key']}").status_code == 200


def test_user_closes_his_other_devices(admin):
    here, there = logged("sef"), logged("sef")
    assert here.post("/api/me/sessions/close-others/").data == {"closed": 1}
    assert here.get("/api/me/").status_code == 200 and there.get("/api/me/").status_code == 401
    assert here.post("/api/me/sessions/close-others/").data == {"closed": 0}


def test_logins_follow_the_account_not_the_name(admin):
    """Dupa redenumire, contul nou cu acelasi nume nu vede intrarile celui vechi."""
    from accounts.models import LoginEvent

    old = user_with_role("ana", "operator")
    LoginEvent.objects.create(username="ana", user=old, ok=True)
    old.username = "ana.veche"
    old.save()
    fresh = user_with_role("ana", "operator")
    LoginEvent.objects.create(username="ana", user=None, ok=False, reason="parolă greșită")
    rows = api_for(fresh).get("/api/me/logins/").data
    assert [row["ok"] for row in rows] == [False]
    assert [row["ok"] for row in api_for(old).get("/api/me/logins/").data] == [True]


def test_unlock_failures_are_counted_in_the_database(admin):
    """Numaratoarea parolelor gresite nu se bazeaza pe ce stia cererea la inceput: doua cereri deodata nu castiga o incercare."""
    client = logged("sef")
    client.post("/api/me/lock/")
    session = DeviceSession.objects.get(user=admin)
    # Alta cerere a numarat deja doua greseli intre timp.
    DeviceSession.objects.filter(pk=session.pk).update(lock_failures=2)
    client.post("/api/me/unlock/", {"password": "x"}, format="json")
    assert DeviceSession.objects.get(pk=session.pk).lock_failures == 3
