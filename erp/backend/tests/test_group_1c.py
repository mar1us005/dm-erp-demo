"""Categoriile de produse: asistentul de grupare, eticheta 1C / doar DM si dosarele din 1C."""
import pytest

from catalog import autogroup
from catalog.models import Product, ProductGroup
from catalog.services import next_code

from .helpers import api_for, user_with_role
from .test_sync1c_direct import onec_settings, run  # noqa: F401
from .test_sync_lists import Lists

pytestmark = pytest.mark.django_db


class Folders(Lists):
    """1C de proba care tine minte dosarele create si produsele mutate."""

    def __init__(self):
        super().__init__()
        self.saved_groups = []
        self.moved = []

    def save_group(self, code, data):
        self.saved_groups.append((code, data))
        return code or f"PRO.9{len(self.saved_groups):05d}"

    def move_product(self, code, parent_code):
        self.moved.append((code, parent_code))


@pytest.fixture
def onec():
    return Folders()


@pytest.fixture
def api():
    return api_for(user_with_role("contabil", "accountant"))


def make(name, group=None):
    return Product.objects.create(code=f"T{Product.objects.count() + 1:04d}", name=name, group=group)


def paths():
    return {tuple(item["path"]): item["count"] for item in autogroup.proposal()["items"]}


def test_subcategories_use_the_words_from_the_product_names():
    make("Notebook ASUS ROG Strix G16")
    make("Monitor 24\" Dell P2422H")
    make("Power supply 650W Chieftec")
    make("Power bank Xiaomi 10000mAh")
    make("Wireless mouse Logitech M185")
    make("Ceva fara categorie")
    found = paths()
    assert found[("Notebook-uri", "Notebook")] == 1
    assert found[("Periferice", "Monitor")] == 1
    assert found[("Componente", "Power Supply")] == 1
    assert found[("Alimentare", "Power bank")] == 1
    assert found[("Periferice", "Mouse")] == 1
    assert sum(found.values()) == 5


def test_special_cases_are_not_mixed_up():
    for name in ("CPU Cooler DEEPCOOL AK400", "Baterie UPS 12V 7Ah", "Network cam Hikvision 4MP", "NAS Synology DS224+",
                 "Monitor mount Brateck", "Dell Inspiron 15 3520", "Projector screen 100\"", "Cable FTP cat.6"):
        make(name)
    found = paths()
    assert ("Componente", "Cooler CPU") in found and ("Componente", "CPU") not in found
    assert ("Alimentare", "Baterie UPS") in found
    assert ("Supraveghere video", "Network cam") in found
    assert ("Stocare", "NAS") in found
    assert ("Periferice", "Suporturi") in found
    assert ("Notebook-uri", "Notebook") in found
    assert ("Prezentare", "Projector screen") in found
    assert ("Rețea", "Cable UTP/FTP") in found


# Denumiri reale din nomenclator care erau puse gresit sau ramaneau fara grupa.
REAL_NAMES = [
    ("CPU Cooler DEEPCOOL Theta 15 PWM", ("Componente", "Cooler CPU")),
    ("CoolerMaster DK9-7F52B-0L-GP, Socket AM2+, 3 pins", ("Componente", "Cooler CPU")),
    ("CoolerMaster NotePal E1 (R9-NBC-23E1-GP)", ("Notebook-uri", "Cooling pad")),
    ("PC Case Fan, ball bearing, 120mm * 120mm * 25", ("Componente", "Additional Cooler")),
    ("GlacialTech Case FAN SilentBlade GT1225EBDL, 120 x 25 mm", ("Componente", "Additional Cooler")),
    ("Thermal Fax Panasonic KX-FT932UA-B", ("Telefonie", "Fax")),
    ("Network Cablu Canal 20x10x2000mm", ("Cabluri și adaptoare", "Organizare cabluri")),
    ("Digital Camera Bag, Nylon, Size: M", ("Foto și video", "Accesorii foto")),
    ("Intel® Core™ i3 2120, S1155, 3.3GHz, 3MB L3", ("Componente", "CPU")),
    ("Gigabyte GA-M68M-S2P, GeForce 7025/nForce 630", ("Componente", "MB")),
    ("MSI K8N NEO3-F S754, nForce4, DDR400 Dual Channel", ("Componente", "MB")),
    ("MSI N9600GT-T2D512", ("Componente", "Videocard")),
    ("Sapphire Radeon HD7850 2048MB DDR5 256Bit 860/4800 Mhz", ("Componente", "Videocard")),
    ("Hynix 4Gb DDR3-1333 PC10600 CL9", ("Componente", "Memorie")),
    ("Kingston 1GB, 200pin SODIMM DDR2 667 PC5300", ("Componente", "Memorie")),
    ("D-Link DES-1008D Fast Ethernet Desktop Switch 8-port", ("Rețea", "Switch")),
    ("TP-LINK \"TL-R402M\", VPN Router, 1 WAN port + 4 LAN ports", ("Rețea", "Router")),
    ("TP-LINK \"TL-WR941ND\", Wireless Router, 2.4Ghz, 3T3R", ("Rețea", "Wireless")),
    ("Transcend 8GB SDHC Class10", ("Stocare", "Card memorie")),
    ("USB Flash LG 1GB 2.0", ("Stocare", "Flash drive")),
    ("PowerCom Warrior-500A Line Interactive", ("Alimentare", "UPS")),
    ("Samsung Over-Night Battery charger AA/AAA/9V", ("Alimentare", "Charger")),
    ("Acumulatoare Varta Longlife Accu, AAA, HR03, 800mAh 2 buc", ("Alimentare", "Baterii")),
    ("HP Value Nylon Case for Notebook, 15,4''", ("Notebook-uri", "Bag")),
    ("TM4072NLMi Notebook ACER Pentium M740/512Mb/60Gb/DVDRW/15\"", ("Notebook-uri", "Notebook")),
    ("Logitech Wireless Desktop MK710 USB, keyboard + mouse", ("Periferice", "Keyboard & Mouse")),
    ("A4Tech OP-3D-5, Optical Wired Mouse, 800dpi, Scroll", ("Periferice", "Mouse")),
    ("Microphone JBL PBM100BLK", ("Periferice", "Microphone")),
    ("TV/FM Tuner AverMedia AVerTV Studio 809 M766", ("Componente", "TV tuner")),
    ("HP Proliant DL380 gen 10, 2x 6154, 128Gb, Raid", ("Calculatoare", "Server")),
    ("Control Card BOSS , Customer Kit for DELL PowerEdge T440", ("Componente", "Controller")),
    ("Q5911A HP LaserJet 1020 Printer (14ppm, 5k pages per month)", ("Imprimare", "Printer")),
    ("Pedestal for iR2520/20i/25/25i/30/30i/35/35i/45/45i", ("Imprimare", "Accesorii imprimantă")),
    ("E84055 USB cable A/B 5m", ("Cabluri și adaptoare", "Cable USB")),
    ("Dash Cam Xiaomi 70mai Lite D08, Black", ("Diverse", "Auto")),
    ("D-Link Wireless 108G Acces Point DWL-2100AP", ("Rețea", "Wireless")),
    ("Charger Adapter Fast Nillkin", ("Alimentare", "Charger")),
    ("Accesorii NB Charger for Lenovo 20V", ("Notebook-uri", "Charger notebook")),
    ("HSU-09RE03/R2, Haier air cons 25m2, r410", ("Casă și electrocasnice", "Aparate electrocasnice")),
]


def test_real_names_land_in_the_right_place():
    from catalog.autogroup import classify
    wrong = [(name, classify(name), want) for name, want in REAL_NAMES if classify(name) != want]
    assert wrong == []


def test_big_subcategories_get_a_third_level():
    for socket, count in (("S1700", 8), ("S1851", 5), ("AM5", 3)):
        for i in range(count):
            make(f"MB {socket} Gigabyte model {i}")
    make("MB S775 vechi")
    for kind in ("DDR4", "DDR4", "DDR5", "DDR5"):
        make(f"Memorie 16Gb {kind} Kingston")
    found = paths()
    assert found[("Componente", "MB", "LGA 1700")] == 8
    assert found[("Componente", "MB", "LGA 1851")] == 5
    assert found[("Componente", "MB", "AM5")] == 3
    assert found[("Componente", "MB", "Alte MB")] == 1
    assert found[("Componente", "Memorie")] == 4  # prea putine pentru al treilea nivel


def test_memory_and_cpu_third_level():
    for i in range(8):
        make(f"Memorie 8Gb DDR4 Hynix {i}")
    for i in range(5):
        make(f"Memorie 16Gb DDR5-6000 Kit {i}")
    for i in range(2):
        make(f"Memorie 8Gb DDR4 Hynix, SODIMM {i}")
    found = paths()
    assert found[("Componente", "Memorie", "DDR4")] == 8
    assert found[("Componente", "Memorie", "DDR5")] == 5
    assert found[("Componente", "Memorie", "DDR4 SO-DIMM")] == 2


def test_dm_groups_are_reorganised_but_1c_folders_are_not():
    old = ProductGroup.objects.create(name="CPU")
    make("CPU Intel Core i5-12400", group=old)
    folder = ProductGroup.objects.create(name="Ubiquiti", code_1c="PRO.1", in_1c=True)
    ProductGroup.objects.filter(pk=folder.pk).update(onec_dirty=False)
    make("Wireless access point Ubiquiti U6", group=folder)
    data = autogroup.proposal()
    assert [item["path"] for item in data["items"]] == [["Componente", "CPU"]]
    assert data["items"][0]["moved"] == 1
    assert data["folders"] == [{"id": folder.id, "name": "Ubiquiti", "parent": "Rețea"}]


def test_apply_moves_cleans_up_and_places_folders(api):
    old = ProductGroup.objects.create(name="Plăci de bază")
    board = make("MB S1700 ASUS PRIME", group=old)
    folder = ProductGroup.objects.create(name="Ubiquiti", code_1c="PRO.1", in_1c=True)
    ProductGroup.objects.filter(pk=folder.pk).update(onec_dirty=False)
    data = api.get("/api/product-groups/auto/").data
    response = api.post("/api/product-groups/auto/", {"items": data["items"], "folders": data["folders"]}, format="json")
    assert response.status_code == 200, response.data
    board.refresh_from_db()
    assert board.group.name == "MB" and board.group.parent.name == "Componente"
    assert not ProductGroup.objects.filter(name="Plăci de bază").exists()  # ramasa goala, stearsa
    folder.refresh_from_db()
    assert folder.parent.name == "Rețea"
    assert not folder.onec_dirty  # in 1C ramane unde este
    again = api.post("/api/product-groups/auto/", {"items": data["items"]}, format="json")
    assert again.status_code == 200 and ProductGroup.objects.filter(name="MB").count() == 1


def test_group_created_for_1c_waits_to_be_sent(api):
    response = api.post("/api/product-groups/", {"name": "Periferice", "in_1c": True}, format="json")
    assert response.status_code == 201, response.data
    group = ProductGroup.objects.get(pk=response.data["id"])
    assert group.in_1c and group.onec_dirty
    local = api.post("/api/product-groups/", {"name": "Doar la noi"}, format="json").data
    assert local["in_1c"] is False and local["code_1c"] == ""


def test_sync_creates_folders_and_moves_products(company, onec):
    run(company, onec, "sync")  # aduce produsul PRO.1 in dosarul Gaming din 1C
    top = ProductGroup.objects.create(name="Periferice", in_1c=True)
    local = ProductGroup.objects.create(name="Monitoare", parent=top)
    Product.objects.filter(code="PRO.2").update(group=local)
    run(company, onec, "sync")
    assert onec.saved_groups[-1][1] == {"name": "Periferice", "parent": "", "code": "PRO.3"}  # urmatorul cod liber
    top.refresh_from_db()
    assert top.code_1c and not top.onec_dirty
    # Monitorul sta in DM intr-o grupa doar DM: in 1C ajunge in cel mai apropiat dosar sincronizat.
    assert ("PRO.2", top.code_1c) in onec.moved
    count = len(onec.saved_groups)
    run(company, onec, "sync")
    assert len(onec.saved_groups) == count


def test_product_without_synced_group_stays_where_it_is_in_1c(company, onec):
    run(company, onec, "sync")
    local = ProductGroup.objects.create(name="Doar DM")
    Product.objects.filter(code="PRO.1").update(group=local)
    run(company, onec, "sync")
    assert not [code for code, _ in onec.moved if code == "PRO.1"]


def test_rename_and_move_of_synced_group_is_sent(company, onec):
    run(company, onec, "sync")
    gaming = ProductGroup.objects.get(name="Gaming")
    assert gaming.in_1c and not gaming.onec_dirty
    api_for(user_with_role("contabil", "accountant")).patch(f"/api/product-groups/{gaming.id}/", {"name": "Gaming PC"}, format="json")
    gaming.refresh_from_db()
    assert gaming.onec_dirty
    run(company, onec, "sync")
    assert onec.saved_groups[-1] == (gaming.code_1c, {"name": "Gaming PC", "parent": "G1"})


def test_group_in_1c_cannot_be_deleted(api, company, onec):
    run(company, onec, "sync")
    empty = ProductGroup.objects.create(name="Gol", code_1c="PRO.000777", in_1c=True)
    assert api.delete(f"/api/product-groups/{empty.id}/").status_code == 400


def test_next_code_skips_folder_codes():
    Product.objects.create(code="PRO.000010", name="A")
    ProductGroup.objects.create(name="Dosar", code_1c="PRO.000011", in_1c=True)
    assert next_code() == "PRO.000012"


def test_1c_folder_with_same_name_is_not_reused(api):
    folder = ProductGroup.objects.create(name="Periferice", code_1c="PRO.7", in_1c=True)
    ProductGroup.objects.filter(pk=folder.pk).update(onec_dirty=False)
    monitor = make("Monitor 27\" Dell")
    data = api.get("/api/product-groups/auto/").data
    api.post("/api/product-groups/auto/", {"items": data["items"]}, format="json")
    monitor.refresh_from_db()
    assert monitor.group.parent.name == "Periferice" and monitor.group.parent.pk != folder.pk
    assert not monitor.group.parent.in_1c
