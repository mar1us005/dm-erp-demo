"""Organizarea automata a produselor in categorii, subcategorii si, unde sunt multe produse, un al treilea nivel.

Subcategoriile poarta cuvintele cu care incep produsele („MB”, „Cooler CPU”, „Videocard”), ca sa fie gasite
din prima. Al treilea nivel imparte grupele mari dupa ce conteaza la alegere: socket-ul la MB, tipul DDR la
memorie, seria la CPU si placi video, interfata la SSD, puterea la surse, diagonala la monitoare, marca la
notebook-uri.

Se reorganizeaza doar produsele fara grupa sau din grupele „doar DM”. Dosarele din 1C si produsele din ele nu
se ating; dosarele se aseaza doar in DM sub categoria potrivita, iar in 1C raman unde sunt.
"""
import re
import unicodedata
from collections import Counter

from django.db import transaction

from .models import Product, ProductGroup

# (categorie, subcategorie, expresie pe inceputul denumirii). Prima regula potrivita castiga, deci
# cazurile speciale („CPU Cooler”, „Baterie UPS”, „Network cam”) stau inaintea celor generale.
RULES = [
    # Componente
    ("Componente", "Cooler CPU", r"cpu cooler|cooler cpu|cooler (deepcool|be quiet|noctua|arctic)|coolermaster dk9"),
    ("Notebook-uri", "Cooling pad", r"coolermaster notepal"),
    ("Componente", "Additional Cooler",
     r"additional cooler|coolermaster [a-z0-9-]+ fan|fan\b|ventilator|cooler argb|cooler titan|active cooler|chip cooler"
     r"|pc case fan|case fan"),
    ("Componente", "Controller", r"controler|controller"),
    ("Componente", "Thermal paste", r"thermal (paste|pad|grease)|pasta termo"),
    ("Componente", "Accesorii carcasă", r"graphics card holder|gpu holder|riser"),
    ("Componente", "CPU", r"cpu\b|processor|procesor"),
    ("Componente", "MB", r"mb\b|motherboard|placa de baza|biostar"),
    ("Componente", "Memorie", r"memorie|memory\b|ddr\d?\b|ram\b|so-?dimm|dimm|\d+ ?(mb|gb) ddr|\d+pin (so-?)?dimm"),
    ("Componente", "SSD", r"ssd\b"),
    ("Componente", "HDD", r"hdd\b(?! case)"),
    ("Componente", "Videocard", r"videocard|video card|graphics card|vga card"),
    ("Componente", "Case", r"case\b(?! for)|carcasa|chassis|pc case|server: case"),
    ("Notebook-uri", "Charger notebook",
     r"power supply.*(notebook|laptop)|adapter for notebook|accesorii nb (charger|adaptor|adapter)"),
    ("Notebook-uri", "Charger notebook", r"hp \d+w\b|\d+w (notebook )?adapter"),
    ("Componente", "Power Supply", r"power supply|psu\b|sursa de|atx power"),
    ("Componente", "DVD-RW", r"dvd[-+/ ]*(rw|rom)|blu-?ray drive|cd-?rw drive"),
    # Prezentare (inaintea suporturilor generale si a genților)
    ("Prezentare", "Projector mount", r"projector mount"),
    ("Prezentare", "Projector screen", r"projector screen|tripod screen|ecran de proiectie|screen\b"),
    ("Prezentare", "Accesorii proiector", r"projector bag|projector (lamp|remote)"),
    ("Prezentare", "Projector", r"(dlp |lcd )?projector|proiector"),
    ("Prezentare", "Interactive display", r"interactive|set interactiv|smart board"),
    ("Prezentare", "Presenter", r"presenter|laser pointer"),
    ("Prezentare", "TV", r"tv\b(?!/fm)|televizor"),
    # Periferice
    ("Periferice", "Suporturi", r"(monitor|wall|tv) mount|mount\b|bracket|monitor arm"),
    ("Periferice", "Monitor", r"monitor|\d{2}(\.\d)? ?(\"|inch)? ?(tft|lcd|led)\b"),
    ("Periferice", "Keyboard & Mouse", r"keyboard ?& ?mouse|desktop (set|kit)|combo\b"),
    ("Periferice", "Keyboard", r"keyboard|tastatura"),
    ("Periferice", "Pad", r"pad for|mouse ?pad|pad mouse|pad spacer|mousepad"),
    ("Periferice", "Mouse", r"(wireless |gaming |optical )?mouse"),
    ("Periferice", "Headset", r"headset|headphones|casti|earbuds|earphones"),
    ("Periferice", "Speakers", r"speakers?\b|boxe|soundbar|hi-fi speaker"),
    ("Periferice", "Webcam", r"webcam|web camera"),
    ("Periferice", "Conference camera", r"conference camera|conference cam|speakerphone"),
    ("Periferice", "Gamepad", r"gamepad|joystick|steering"),
    # Notebook-uri
    ("Notebook-uri", "Cooling pad", r"cooling pad|notepal|notebook cooler|notebook stand"),
    ("Notebook-uri", "Notebook", r"notebook|laptop|ultrabook|macbook|(dell|lenovo|hp|asus|acer) "
     r"(inspiron|latitude|vostro|ideapad|thinkpad|thinkbook|probook|elitebook|vivobook|zenbook|aspire|extensa)"),
    ("Notebook-uri", "Notebook", r"toshiba satellite|asus [a-z]-?\d"),
    ("Foto și video", "Accesorii foto", r"case soft|camera bag|camcorder bag|digital camera bag"),
    ("Notebook-uri", "Bag", r"bag\b|backpack|geanta|rucsac|sleeve|carrying bag|case for (notebook|laptop|tablet)"),
    ("Notebook-uri", "Docking station", r"docking|dock\b"),
    ("Notebook-uri", "Accesorii NB", r"accesorii nb|nb\b"),
    ("Notebook-uri", "Tablet", r"tablet|ipad|apple ipad|apple pencil"),
    # Calculatoare
    ("Calculatoare", "Workstation", r"workstation|statie de lucru"),
    ("Calculatoare", "All-in-One", r"all-in-one|aio\b"),
    ("Calculatoare", "Server", r"server\b(?!:)"),
    ("Calculatoare", "PC", r"pc\b|computer|nettop|mini pc"),
    # Imprimare
    ("Imprimare", "MFD", r"mfd\b|mfp\b|multifunctional"),
    ("Rețea", "Print server", r"print server"),
    ("Imprimare", "Printer", r"printer|imprimanta|laserbase|laserjet"),
    ("Imprimare", "Scanner", r"scanner|scaner"),
    ("Imprimare", "Copier", r"copier|copiator"),
    ("Imprimare", "Ink", r"cartridge ink|ink\b|cerneala"),
    ("Imprimare", "Accesorii cartuș", r"accesorii cart|accesorii imp|opc drum|wiper blade"),
    ("Imprimare", "Cartridge", r"cartridge|cartus|laser cartridge"),
    ("Imprimare", "Toner", r"toner|drum unit|drum\b"),
    ("Telefonie", "Fax", r"thermal fax|fax\b"),
    ("Imprimare", "Hârtie", r"hartie|paper\b"),
    # Supraveghere video si securitate
    ("Supraveghere video", "Suporturi camere", r"network cam bracket|camera bracket|cam bracket"),
    ("Supraveghere video", "Network cam", r"network cam|ip cam"),
    ("Supraveghere video", "NVR", r"network nvr|nvr\b|dvr\b"),
    ("Supraveghere video", "Doorbell", r"network doorbell|doorbell|interfon"),
    # Retea
    ("Rețea", "Switch", r"switch\b"),
    ("Rețea", "Router", r"router|d-link adsl|adsl"),
    ("Rețea", "Wireless", r"wireless|access point|wi-?fi|ubiquiti|mikrotik"),
    ("Rețea", "Network card", r"network card|lan card|nic\b"),
    ("Rețea", "Patch panel", r"patch panel"),
    ("Rețea", "Patch cord", r"patch ?cord"),
    ("Rețea", "Cable UTP/FTP", r"cable (utp|ftp|sftp)|network cabl(?!u canal)|cable rj ?45|cablu utp"),
    ("Rețea", "Unelte de rețea", r"rj[- ]?45 crimp|crimp|tester|tool\b"),
    ("Rețea", "RJ 45", r"rj[- ]?(45|12|11)|keystone|connector|jack rj"),
    ("Rețea", "Wall socket", r"wall (socket|plate|box)|priza"),
    ("Rețea", "Cabinet", r"cabinet|rack\b"),
    ("Rețea", "Media converter", r"media converter|sfp\b|fiber module"),
    ("Rețea", "PoE", r"poe\b"),
    # Stocare
    ("Stocare", "NAS", r"nas\b|network nas"),
    ("Stocare", "Flash drive", r"flash|usb drive|usb stick"),
    ("Stocare", "External DVD-RW", r"external dvd"),
    ("Stocare", "External case", r"external case|hdd case|enclosure"),
    ("Stocare", "External HDD/SSD", r"external"),
    ("Stocare", "Card reader", r"card reader"),
    ("Stocare", "Card memorie", r"card memorie|(micro ?)?sd card|memory card|card\b"),
    # Alimentare
    ("Alimentare", "Baterie UPS", r"baterie ups|battery ups|ups battery|acumulator ups"),
    ("Alimentare", "UPS", r"ups\b"),
    ("Alimentare", "Power bank", r"power ?bank|baterie externa"),
    ("Alimentare", "Baterii", r"baterii|baterie|battery|batteries|acumulator"),
    ("Alimentare", "Surge protector", r"surge|filtru|prelungitor|power strip|extension cord"),
    ("Alimentare", "Charger", r"charger|incarcator"),
    # Cabluri si adaptoare
    ("Cabluri și adaptoare", "Cable HDMI", r"cable hdmi|cablu hdmi"),
    ("Cabluri și adaptoare", "Cable USB", r"cable (usb|type-?c|lightning)"),
    ("Cabluri și adaptoare", "Cable DP", r"cable (dp|minidp|displayport|mini dp)"),
    ("Cabluri și adaptoare", "Cable VGA/DVI", r"cable (vga|dvi)"),
    ("Cabluri și adaptoare", "Cable power", r"cable power|power cord|cablu alimentare"),
    ("Cabluri și adaptoare", "Organizare cabluri", r"canal cablu|network cablu canal|cable organi[sz]er|cable manag|box termoplast"),
    ("Cabluri și adaptoare", "Cable", r"cable|cablu"),
    ("Cabluri și adaptoare", "USB hub", r"usb hub|hub\b"),
    ("Cabluri și adaptoare", "Splitter", r"splitter|switch hdmi|kvm"),
    ("Cabluri și adaptoare", "Adapter", r"adapter|adaptor|converter|bluetooth dongle|dongle"),
    # Software
    ("Software", "Windows", r"windows|win\b"),
    ("Software", "Office", r"office|microsoft 365|ms 365"),
    ("Software", "Antivirus", r"eset|kaspersky|bitdefender|antivirus|avast"),
    # Telefonie
    ("Telefonie", "DECT phone", r"dect"),
    ("Telefonie", "VoIP", r"voip|ip phone"),
    ("Telefonie", "Mobile phone", r"mobile phone|smartphone"),
    ("Telefonie", "Telephone", r"telephone|phone corded|telefon|phone\b"),
    ("Telefonie", "Accesorii GSM", r"accesorii gsm"),
    # Foto
    ("Foto și video", "Digital camera", r"digital (camera|photo)|camera gopro|action cam|camera\b|canon powershot|campocket|camcorder"),
    ("Foto și video", "Voice recorder", r"digital voice|voice recorder|reportofon|dictafon"),
    # Consumabile
    ("Consumabile", "CD/DVD", r"(cd|dvd)[-+ ]?(r|rw)\b|cd-r|dvd-r|dvd\+r"),
    ("Consumabile", "Etichete", r"etichete|labels?\b"),
    ("Consumabile", "Birotică", r"mapa|dosar\b|folder\b|biblioraft|binder|bloc de|capsator|perforator"),
    ("Consumabile", "Sacoșe", r"\d+ sacose|sacose|saci\b"),
    ("Consumabile", "Curățare", r"cleaning|servetele|spray"),
    # Mobilier
    ("Mobilier", "Chair", r"chair|scaun"),
    ("Mobilier", "Masă", r"masa\b|masa plast|desk\b|table\b|birou"),
    # Casa: numele nu se suprapune cu dosarul „Electrocasnice” din 1C, care se aseaza tot aici.
    ("Casă și electrocasnice", "Piese și accesorii", r"\d\.\d{3}-\d{3}\.\d"),
    ("Diverse", "Auto", r"\d{3}/\d{2} r|benzina|balansare|anvelop"),
    ("Casă și electrocasnice", "Aparate electrocasnice",
     r"frigider|cuptor|masina de|aspirator|fierbator|microunde|conditioner|aer conditionat|aragaz|hota\b|plita|dezumidificator"),
]
COMPILED = [(category, sub, re.compile(rf"^(?:{pattern})")) for category, sub, pattern in RULES]

# A doua trecere, pentru denumirile care incep cu marca sau codul („Hynix 4Gb DDR3”, „D-Link DES-1008D … Switch”):
# se cauta cuvantul care spune ce e produsul oriunde in denumire. Ordinea conteaza si aici.
CONTAINS = [
    ("Notebook-uri", "Bag", r"carrying case|nylon case|case for notebook|nb bag"),
    ("Notebook-uri", "Notebook", r"\bnotebook\b"),
    ("Componente", "MB", r"\bga-[a-z0-9]|nforce|\bk8n\b"),
    ("Componente", "Videocard", r"radeon|geforce|\bn\d{3,4}gt"),
    ("Componente", "CPU", r"intel core|\bcore i\d|\bpentium\b|\bceleron\b|\bathlon\b|\bryzen\b"),
    ("Componente", "Memorie", r"\bddr\d?\b|ddr\d-\d|dimm"),
    ("Componente", "Additional Cooler", r"case fan"),
    ("Componente", "TV tuner", r"tv/fm tuner|tv tuner"),
    ("Componente", "Sound card", r"sound blaster|sound card"),
    ("Componente", "Controller", r"control card|serial port card|usb 2\.0 card|\bpci\b.*\bcard\b"),
    ("Componente", "FDD", r"\bfdd\b|floppy"),
    ("Calculatoare", "Server", r"proliant|poweredge"),
    ("Periferice", "Keyboard & Mouse", r"keyboard ?\+ ?mouse|wireless desktop"),
    ("Periferice", "Keyboard", r"\bkeyboard\b"),
    ("Periferice", "Mouse", r"\bmouse\b"),
    ("Periferice", "Microphone", r"microphone"),
    ("Periferice", "Graphic tablet", r"graphic tablet|wacom"),
    ("Periferice", "Console și jocuri", r"consola|console|xbox|playstation|^game\b"),
    ("Periferice", "Suporturi", r"wall mount"),
    ("Periferice", "Monitor", r"^\d{2} (samsung|lg|philips|dell|benq|aoc|viewsonic)\b.*\d{3,4}x\d{3,4}"),
    ("Prezentare", "Projector screen", r"tripod .*screen"),
    ("Prezentare", "Media player", r"media player|tv box"),
    ("Rețea", "Wireless", r"wireless (router|adapter|access|acces|pci)|acc?ess? point"),
    ("Rețea", "Switch", r"\bswitch\b"),
    ("Rețea", "Router", r"\brouter\b"),
    ("Rețea", "Unelte de rețea", r"intinzator"),
    ("Stocare", "Card memorie", r"\bsdhc\b|secure digital|compact flash|\bsd card\b|micro ?sd"),
    ("Stocare", "Flash drive", r"usb flash"),
    ("Alimentare", "Charger", r"charger"),
    ("Alimentare", "UPS", r"line interactive|\bups\b|warrior"),
    ("Alimentare", "Stabilizator", r"voltage regulator|stabilizator|line-r\b"),
    ("Alimentare", "PDU", r"\bpdu\b"),
    ("Alimentare", "Baterii", r"acumulatoare|\bbattery\b"),
    ("Alimentare", "Surge protector", r"^extension\b"),
    ("Imprimare", "Accesorii imprimantă", r"document feeder|pedestal|finisher"),
    ("Imprimare", "Printer", r"\bprinter\b"),
    ("Imprimare", "Scanner", r"scanner"),
    ("Imprimare", "Ink", r"officejet"),
    ("Imprimare", "Cartridge", r"cartridge"),
    ("Cabluri și adaptoare", "Cable USB", r"usb cable"),
    ("Consumabile", "CD/DVD", r"accesorii cd|dvd-r|cd-r"),
    ("Consumabile", "Etichete", r"^sigilii"),
    ("Consumabile", "Birotică", r"shreder|shredder|act servicii|talon de garantie"),
    ("Foto și video", "Video camera", r"legria|camcorder|handycam"),
    ("Foto și video", "Accesorii foto", r"^lens\b|^stativ|tripod\b"),
    ("Mobilier", "Chair", r"^fotoliu"),
    ("Diverse", "Auto", r"dash cam|garmin|automobil|valeo|gaz lichefiat|premium[- ]?95|sist\. de gaz"),
    ("Diverse", "Feronerie", r"^surub"),
    ("Casă și electrocasnice", "Aparate electrocasnice", r"air cons|kettle|\blamp\b"),
    ("Casă și electrocasnice", "Articole de casă", r"^knife"),
]
COMPILED_CONTAINS = [(category, sub, re.compile(pattern)) for category, sub, pattern in CONTAINS]

# Unde merg dosarele din 1C in arborele din DM (in 1C raman neschimbate).
FOLDERS = {
    "interactive displays": "Prezentare",
    "ubiquiti": "Rețea",
    "security": "Supraveghere video",
    "access control": "Supraveghere video",
    "sonorizare": "Periferice",
    "consumabile de birou": "Consumabile",
    "electrocasnice": "Casă și electrocasnice",
    "gadget": "Diverse",
    "accesorii auto": "Diverse",
    "import": "Diverse",
}

BIG = 15          # de la atatea produse o subcategorie primeste al treilea nivel
MIN_BUCKET = 2    # sub atat, produsul merge la „Altele”
BRANDS = {"hp": "HP", "dell": "Dell", "lenovo": "Lenovo", "asus": "ASUS", "acer": "Acer", "apple": "Apple", "msi": "MSI",
          "canon": "Canon", "epson": "Epson", "samsung": "Samsung", "brother": "Brother", "xerox": "Xerox", "toshiba": "Toshiba",
          "hikvision": "Hikvision", "dahua": "Dahua", "tp-link": "TP-Link", "d-link": "D-Link", "mikrotik": "MikroTik", "apc": "APC",
          "powercom": "Powercom", "energenie": "Energenie", "printrite": "PrintRite", "kyocera": "Kyocera", "ricoh": "Ricoh",
          "ezviz": "EZVIZ", "unv": "Uniview", "uniview": "Uniview", "imou": "Imou", "reolink": "Reolink", "tiandy": "Tiandy"}


def plain(text):
    text = unicodedata.normalize("NFD", text or "").encode("ascii", "ignore").decode()
    return re.sub(r"\s+", " ", re.sub(r"[\"'«»”“]", " ", text.lower())).strip()


def _brand(name, known=BRANDS):
    for word in plain(name).replace(",", " ").split():
        if word in known:
            return known[word]
    return None


def _cpu(name):
    text = plain(name)
    found = re.search(r"core (ultra \d)", text) or re.search(r"core (i\d)", text)
    if found:
        return f"Intel Core {found.group(1).replace('ultra', 'Ultra')}"
    for family in ("pentium", "celeron", "xeon"):
        if family in text:
            return f"Intel {family.capitalize()}"
    found = re.search(r"ryzen (\d)", text)
    if found:
        return f"AMD Ryzen {found.group(1)}"
    if "athlon" in text:
        return "AMD Athlon"
    return None


def _mb(name):
    text = plain(name)
    found = re.search(r"\b(?:s|lga ?)(\d{3,4})\b", text)
    if found:
        return f"LGA {found.group(1)}"
    found = re.search(r"\bam(\d)\b|\bfm(\d)\b", text)
    if found:
        return f"AM{found.group(1)}" if found.group(1) else f"FM{found.group(2)}"
    return None


def _memory(name):
    text = plain(name)
    found = re.search(r"ddr(\d)", text)
    kind = f"DDR{found.group(1)}" if found else ("DDR" if re.search(r"\bddr\b", text) else None)
    if kind and re.search(r"so-?dimm|notebook|laptop", text):
        return f"{kind} SO-DIMM"
    return kind


def _ssd(name):
    text = plain(name)
    if re.search(r"nvme|pcie", text):
        return "M.2 NVMe"
    if "m.2" in text:
        return "M.2 SATA"
    if re.search(r"sata|2\.5", text):
        return "SATA 2.5\""
    return None


def _hdd(name):
    text = plain(name)
    if re.search(r"purple|skyhawk|surveillance", text):
        return "Supraveghere"
    if re.search(r"\bred\b|ironwolf|synology|\bnas\b", text):
        return "NAS"
    if re.search(r"gold|exos|enterprise|ultrastar|constellation|\bmg\d", text):
        return "Enterprise"
    if re.search(r"2[,.]5|momentus|lm0", text):
        return "2.5\" notebook"
    return "3.5\" desktop"


def _videocard(name):
    text = plain(name).replace(" ", "")
    found = re.search(r"rtx([2-5])0", text) or re.search(r"gv-n([2-5])0[5-9][0t]", text)
    if found:
        return f"GeForce RTX {found.group(1)}0"
    if re.search(r"gtx|gv-n1[06]|gv-n(75|95|96|97|98)0", text):
        return "GeForce GTX"
    if re.search(r"gt\d|gv-n(7|10)3", text):
        return "GeForce GT"
    if re.search(r"radeon|rx\d", text):
        return "Radeon"
    return None


def _power(name):
    found = re.search(r"(\d{3,4}) ?w\b", plain(name))
    if not found:
        return None
    watts = int(found.group(1))
    return "până la 550W" if watts <= 550 else "600–750W" if watts <= 750 else "800W și peste"


def _case(name):
    text = plain(name)
    if re.search(r"mini-?itx|\bitx\b", text):
        return "Mini-ITX"
    if re.search(r"micro-?atx|matx|m-atx", text):
        return "Micro-ATX"
    if "atx" in text:
        return "ATX"
    return None


def _cooler(name):
    liquid = re.search(r"\blq\d|loop|liquid|coreliquid|\baio\b|water|\b(240|280|360)\b", plain(name))
    return "Răcire cu lichid" if liquid else "Răcire cu aer"


def _monitor(name):
    found = re.search(r"monitor (\d{2}(?:[.,]\d)?)", plain(name))
    if not found:
        return None
    size = float(found.group(1).replace(",", "."))
    return "sub 20\"" if size < 20 else "21–24\"" if size < 25 else "27\"" if size < 30 else "32\" și peste"


def _workstation(name):
    text = plain(name)
    return "Workstation Pro" if text.startswith("workstation pro") else "Workstation PC" if text.startswith("workstation pc") else None


REFINE = {
    "CPU": _cpu, "MB": _mb, "Memorie": _memory, "SSD": _ssd, "HDD": _hdd, "Videocard": _videocard,
    "Power Supply": _power, "Case": _case, "Cooler CPU": _cooler, "Monitor": _monitor, "Workstation": _workstation,
    "Notebook": _brand, "Cartridge": _brand, "MFD": _brand, "Printer": _brand, "Network cam": _brand, "Switch": _brand, "UPS": _brand,
}


def classify(name):
    """Categoria si subcategoria dupa inceputul denumirii, sau None daca nu e recunoscut."""
    text = plain(name)
    for rules in (COMPILED, COMPILED_CONTAINS):
        for category, sub, pattern in rules:
            if pattern.search(text):
                return category, sub
    return None


def _paths(products):
    """Calea completa (2 sau 3 niveluri) pentru fiecare produs recunoscut."""
    base = {product.id: classify(product.name) for product in products}
    sizes = Counter(path for path in base.values() if path)
    third = {}
    for product in products:
        path = base[product.id]
        if path and sizes[path] >= BIG and path[1] in REFINE:
            third[product.id] = REFINE[path[1]](product.name)
    buckets = Counter((base[pk], value) for pk, value in third.items() if value)
    result = {}
    for product in products:
        path = base[product.id]
        if not path:
            continue
        value = third.get(product.id)
        if path[1] in REFINE and sizes[path] >= BIG:
            value = value if value and buckets[(path, value)] >= MIN_BUCKET else f"Alte {path[1]}"
            result[product.id] = [*path, value]
        else:
            result[product.id] = list(path)
    return result


def _group_paths():
    groups = {group.pk: group for group in ProductGroup.objects.all()}

    def path(group_id):
        parts, seen = [], set()
        while group_id and group_id in groups and group_id not in seen:
            seen.add(group_id)
            parts.insert(0, groups[group_id].name)
            group_id = groups[group_id].parent_id
        return parts

    return groups, path


def _in_1c(groups, group_id):
    """Produsul sta intr-un dosar din 1C (sau sub el): nu se reorganizeaza."""
    seen = set()
    while group_id and group_id in groups and group_id not in seen:
        seen.add(group_id)
        if groups[group_id].in_1c:
            return True
        group_id = groups[group_id].parent_id
    return False


def proposal():
    """Ce s-ar muta: produsele fara grupa sau din grupe „doar DM” care nu stau deja in calea potrivita."""
    groups, path = _group_paths()
    products = [
        product for product in Product.objects.filter(disabled=False).only("id", "code", "name", "group_id").order_by("name")
        if not _in_1c(groups, product.group_id)
    ]
    targets = _paths(products)
    found = {}
    for product in products:
        target = targets.get(product.id)
        if not target:
            continue
        current = path(product.group_id)
        if [part.casefold() for part in current] == [part.casefold() for part in target]:
            continue
        item = found.setdefault(tuple(target), {"path": target, "count": 0, "moved": 0, "products": [], "sample": []})
        item["count"] += 1
        item["moved"] += 1 if current else 0
        item["products"].append(product.id)
        if len(item["sample"]) < 5:
            item["sample"].append(f"{product.code} {product.name}")
    folders = [
        {"id": group.pk, "name": group.name, "parent": FOLDERS[group.name.strip().casefold()]}
        for group in groups.values()
        if group.in_1c and group.parent_id is None and group.name.strip().casefold() in FOLDERS
    ]
    return {"items": sorted(found.values(), key=lambda item: item["path"]), "folders": folders}


def _group(name, parent):
    name = name.strip()[:100]
    # Doar grupe „doar DM”: un dosar din 1C cu acelasi nume nu se refoloseste (produsele s-ar muta si in 1C).
    group = ProductGroup.objects.filter(name__iexact=name, parent=parent, in_1c=False).first()
    return group or ProductGroup.objects.create(name=name, parent=parent)


def _cleanup():
    """Sterge grupele „doar DM” ramase goale (fara produse si fara subgrupe), de jos in sus."""
    removed = 0
    while True:
        empty = ProductGroup.objects.filter(in_1c=False, code_1c="", children__isnull=True, product__isnull=True)
        ids = list(empty.values_list("id", flat=True))
        if not ids:
            return removed
        removed += ProductGroup.objects.filter(pk__in=ids).delete()[0]


@transaction.atomic
def apply(items, folders=()):
    """Muta produsele alese in calea lor, aseaza dosarele 1C sub categorii si sterge grupele DM ramase goale."""
    groups, _ = _group_paths()
    created_before = ProductGroup.objects.count()
    moved = 0
    for item in items:
        path = [str(part) for part in (item.get("path") or []) if str(part).strip()]
        ids = [int(pk) for pk in item.get("products") or []]
        if not path or not ids:
            continue
        parent = None
        for name in path:
            parent = _group(name, parent)
        allowed = [pk for pk, group_id in Product.objects.filter(pk__in=ids).values_list("id", "group_id") if not _in_1c(groups, group_id)]
        moved += Product.objects.filter(pk__in=allowed).update(group=parent)
    placed = 0
    for folder in folders:
        group = ProductGroup.objects.filter(pk=folder.get("id"), in_1c=True).first()
        if group and folder.get("parent"):
            # Doar in DM: update, nu save, ca dosarul sa nu fie retrimis in 1C (acolo ramane unde este).
            ProductGroup.objects.filter(pk=group.pk).update(parent=_group(folder["parent"], None))
            placed += 1
    removed = _cleanup()
    return {"moved": moved, "groups": ProductGroup.objects.count() - created_before + removed, "removed": removed, "placed": placed}
