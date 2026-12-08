"""Specificatiile dintr-o denumire si denumirea produsului nou, scrisa dupa tiparul felului lui.

Tiparele sunt cele din nomenclatorul nostru (cele mai noi produse):

- Notebook:    „Notebook Lenovo V15 G5 IRL, 15.6'' IPS, FHD, i7-13620H, 16Gb, 512Gb”
- All-in-One:  „All-in-One PC, 27" Lenovo 27IRH9, QHD IPS, Ultra 7 240H, 16GB, 512GB”
- Monitor:     „Monitor 27" BenQ GW2790P, IPS, Black”
- TV:          „TV 55" Samsung QE55Q60CAUXUA, Black, SMART, 3840x2160”

Furnizorii pun aceleasi lucruri in alta ordine si cu multe in plus; de aici se scot doar bucatile pe care le scriem noi.
Tot de aici vine si controlul de configuratie: doua produse cu aceeasi denumire, dar cu alta diagonala, alt procesor
sau alta memorie, nu sunt acelasi produs.
"""
import re

DIAG = re.compile(r"(?<![\w.,/])(\d{2}(?:[.,]\d{1,2})?)\s?(?:\"|''|”|″|-?inch\b)", re.IGNORECASE)
PANEL = re.compile(r"\b(IPS|OLED|AMOLED|QLED|VA|TN|PLS)\b")
RES = re.compile(r"\b(WQXGA\+?|WUXGA|QHD\+?|UHD|FHD\+?|2\.8K|4K|3K|2K|HD\+?)(?![\w+])")
PIXELS = re.compile(r"\b(\d{3,4}x\d{3,4})\b")
CPUS = (
    (re.compile(r"\b(i[3579])[- ](\d{4,5}[A-Z0-9]{0,3})\b", re.IGNORECASE), "{0}-{1}"),
    (re.compile(r"\b(?:Core\s+)?Ultra\s+([3579])\s+(\d{3}[A-Z]{0,2})\b", re.IGNORECASE), "Ultra {0} {1}"),
    (re.compile(r"\bRyzen\s+([3579])\s+(?:PRO\s+)?(\d{3,4}[A-Z]{0,2})\b", re.IGNORECASE), "Ryzen {0} {1}"),
    (re.compile(r"\b(Celeron|Pentium|Athlon)\s+(\w*\d\w*)\b", re.IGNORECASE), "{0} {1}"),
    (re.compile(r"\b(N\d{3,4})\b"), "{0}"),
)
CAP = re.compile(r"(?<![\w.,])(\d+(?:[.,]\d)?)\s?(GB|TB)\b", re.IGNORECASE)
GPU = re.compile(r"\b((?:RTX|GTX)\s?(?:Pro\s)?A?\d{3,4}(?:\s?Ti)?)(?:\s+(\d+)\s?GB)?", re.IGNORECASE)
OS = re.compile(r"\bWin(?:dows)?\s?(1[01])(?:\s?(Pro|Home))?", re.IGNORECASE)
COLORS = {"black": "Black", "negru": "Black", "white": "White", "alb": "White", "gray": "Gray", "grey": "Gray", "gri": "Gray",
          "silver": "Silver", "argintiu": "Silver", "blue": "Blue", "red": "Red", "gold": "Gold", "pink": "Pink", "green": "Green",
          # Site-urile si furnizorii scriu culoarea si in romana sau in rusa.
          "neagra": "Black", "neagră": "Black", "alba": "White", "albă": "White", "rosu": "Red", "roșu": "Red", "roşu": "Red",
          "albastru": "Blue", "verde": "Green", "roz": "Pink", "auriu": "Gold", "galben": "Yellow", "yellow": "Yellow",
          "violet": "Purple", "purple": "Purple", "mov": "Purple", "orange": "Orange", "portocaliu": "Orange",
          "черный": "Black", "чёрный": "Black", "белый": "White", "серый": "Gray", "красный": "Red", "синий": "Blue"}
COLOR = re.compile(r"\b(" + "|".join(COLORS) + r")\b", re.IGNORECASE)
RAM_SIZES = (4, 6, 8, 12, 16, 20, 24, 32, 36, 40, 48, 64, 96, 128)
DECIMAL = re.compile(r"(?<=\d),(?=\d)")
# Cuvintele cu care furnizorii spun felul produsului; la noi el sta in fata, o singura data.
KIND_WORDS = re.compile(r"\b(NB|Notebook|Laptop|AIO|All-in-One|PC|Monitor|TV|LED)\b", re.IGNORECASE)
MAX_STYLED = 110


def _number(text):
    value = round(float(text.replace(",", ".")), 1)
    return str(int(value)) if value == int(value) else str(value)


def read(name):
    """Specificatiile gasite intr-o denumire. Ce lipseste ramane gol."""
    text = " ".join(str(name).split())
    found = {"diag": "", "panel": "", "res": "", "pixels": "", "cpu": "", "ram": "", "storage": "", "gpu": "", "os": "", "color": "",
             "caps": set()}
    diag = DIAG.search(text)
    if diag:
        found["diag"] = _number(diag.group(1))
    for key, pattern in (("panel", PANEL), ("res", RES), ("pixels", PIXELS)):
        hit = pattern.search(text)
        if hit:
            found[key] = hit.group(1)
    for pattern, shape in CPUS:
        hit = pattern.search(text)
        if hit:
            found["cpu"] = shape.format(*hit.groups())
            break
    gpu = GPU.search(text)
    gpu_span = gpu.span() if gpu else (-1, -1)
    if gpu:
        found["gpu"] = re.sub(r"\s+", " ", gpu.group(1)).strip() + (f" {gpu.group(2)}GB" if gpu.group(2) else "")
    caps = []
    for hit in CAP.finditer(text):
        # Memoria placii video („RTX 4050 6GB”) nu e nici memoria, nici discul calculatorului.
        if gpu_span[0] <= hit.start() < gpu_span[1]:
            continue
        caps.append((_number(hit.group(1)), hit.group(2).upper()))
    found["caps"] = {f"{value}{unit.lower()}" for value, unit in caps}
    ram_at = next((index for index, (value, unit) in enumerate(caps) if unit == "GB" and value.isdigit() and int(value) in RAM_SIZES), None)
    if ram_at is not None:
        found["ram"] = caps[ram_at][0]
        for value, unit in caps[ram_at + 1:]:
            if unit == "TB" or (value.replace(".", "").isdigit() and float(value) >= 120):
                found["storage"] = f"{value}{unit}"
                break
    system = OS.search(text)
    if system:
        found["os"] = f"Win {system.group(1)}" + (f" {system.group(2).capitalize()}" if system.group(2) else "")
    color = COLOR.search(text)
    if color:
        found["color"] = COLORS[color.group(1).lower()]
    return found


def conflict(asked, own):
    """Articolul si produsul au configuratii diferite: alta diagonala, alt procesor, sau produsul nostru are o
    memorie ori un disc pe care articolul nu le are."""
    if asked["diag"] and own["diag"] and asked["diag"] != own["diag"]:
        return True
    if asked["cpu"] and own["cpu"] and asked["cpu"].lower().replace(" ", "") != own["cpu"].lower().replace(" ", ""):
        return True
    return bool(asked["caps"] and own["caps"] and not own["caps"] <= asked["caps"])


def main_part(name):
    """Marca si modelul articolului, fara fel, diagonala, culoare si specificatii."""
    return _main(name)


def _main(name):
    """Marca si modelul: inceputul denumirii, pana la prima specificatie, fara felul produsului, diagonala si culoare."""
    text = " ".join(str(name).split()).lstrip(".,;:-| ")
    text = re.sub(r"^\d{4,}\s+(?=[A-Za-zА-Яа-я])", "", text)
    # Virgula zecimala din diagonala („18,5"”) nu desparte bucati ale denumirii.
    text = DECIMAL.sub(".", text)
    text = re.sub(r"\s*[()]\s*", ", ", text)
    head = text.split(",")[0]
    cuts = [hit.start() for pattern in (PANEL, RES, CAP, GPU, OS, *[cpu for cpu, _ in CPUS]) for hit in [pattern.search(head)] if hit]
    if cuts and min(cuts) > 0:
        head = head[: min(cuts)]
    head = DIAG.sub(" ", head)
    head = KIND_WORDS.sub(" ", head)
    head = COLOR.sub(" ", head)
    words = []
    for word in head.split():
        if not words or words[-1].lower() != word.lower():
            words.append(word)
    return " ".join(words).strip(" -|,")


def _storage(text, unit_style):
    """„512GB” sau „1TB” scris ca la felul produsului: Gb/Tb la notebook, GB/TB la All-in-One."""
    value, unit = text[:-2], text[-2:]
    return f"{value}{unit.capitalize() if unit_style == 'Gb' else unit.upper()}"


def kind_of(name, hint=""):
    """Felul produsului, cand denumirea furnizorului il spune clar; altfel cel dat de produsele apropiate."""
    low = f" {str(name).lower()} "
    if re.search(r"\b(aio|all-in-one)\b", low):
        return "All-in-One"
    if re.search(r"^\s*(nb|notebook|laptop)\b", low):
        return "Notebook"
    return hint


def styled(kind, name):
    """Denumirea produsului nou dupa tiparul felului lui, sau gol daca felul nu are un tipar ori lipsesc datele."""
    found, main = read(name), _main(name)
    if not main:
        return ""
    if kind == "Notebook" and (found["cpu"] or found["ram"]):
        parts = [f"Notebook {main}", f"{found['diag']}'' {found['panel']}".strip() if found["diag"] else "", found["res"], found["cpu"],
                 f"{found['ram']}Gb" if found["ram"] else "", _storage(found["storage"], "Gb") if found["storage"] else "",
                 found["gpu"].replace("GB", "Gb"), found["os"]]
    elif kind == "All-in-One" and found["diag"]:
        system = found["os"].replace("Win ", "Windows ")
        parts = ["All-in-One PC", f'{found["diag"]}" {main}', f"{found['res']} {found['panel']}".strip(), found["cpu"],
                 f"{found['ram']}GB" if found["ram"] else "", _storage(found["storage"], "GB") if found["storage"] else "",
                 found["gpu"], system]
    elif kind == "Monitor" and found["diag"]:
        parts = [f'Monitor {found["diag"]}" {main}', found["panel"], found["color"]]
    elif kind == "TV" and found["diag"]:
        smart = "SMART" if re.search(r"\bsmart\b", str(name), re.IGNORECASE) else ""
        parts = [f'TV {found["diag"]}" {main}', found["color"], smart, found["pixels"]]
    else:
        return ""
    result = ""
    for part in [part for part in parts if part]:
        if result and len(result) + len(part) + 2 > MAX_STYLED:
            break
        result = f"{result}, {part}" if result else part
    return result
