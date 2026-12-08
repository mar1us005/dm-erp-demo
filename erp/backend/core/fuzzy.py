"""Cautarea cu greseli iertate, aceleasi reguli ca in interfata (lib/search.js): fara diacritice, cuvintele in orice
ordine, o litera gresita sau doua inversate, modelul lipit sau despartit, codul pe scurt (2538 = PRO.002538),
tastatura ramasa pe rusa si sinonimele. Randurile vin ordonate dupa potrivire."""
import re
import unicodedata

RU = "йцукенгшщзхъфывапролджэячсмитьбю"
EN = "qwertyuiop[]asdfghjkl;'zxcvbnm,."
RU_TO_EN = dict(zip(RU, EN, strict=True))
EN_TO_RU = dict(zip(EN, RU, strict=True))
SYNONYMS = [
    ["carcasa", "case", "корпус", "korpus"],
    ["imprimanta", "printer", "mfd", "принтер", "мфу", "multifunctional"],
    ["monitor", "монитор", "display", "ecran"],
    ["laptop", "notebook", "ноутбук"],
    ["mouse", "мышь", "mous"],
    ["tastatura", "keyboard", "клавиатура"],
    ["casti", "headphones", "headset", "наушники"],
    ["cablu", "cable", "кабель"],
    ["incarcator", "charger", "зарядное", "adaptor", "adapter"],
    ["sursa", "psu", "power supply", "блок"],
    ["placa video", "videocard", "gpu", "видеокарта"],
    ["memorie", "ram", "dimm", "sodimm", "память"],
    ["procesor", "cpu", "процессор"],
    ["disc", "hdd", "ssd", "диск"],
    ["boxe", "speakers", "колонки"],
    ["camera", "webcam", "камера"],
    ["router", "маршрутизатор", "ruter"],
    ["acumulator", "baterie", "battery", "аккумулятор"],
]
SPLIT = re.compile(r"[^a-z0-9Ѐ-ӿ]+")
CYRILLIC = re.compile(r"[Ѐ-ӿ]")


def fold(text):
    text = unicodedata.normalize("NFD", str(text or ""))
    return "".join(ch for ch in text if not unicodedata.combining(ch)).lower()


def _compact(text):
    return SPLIT.sub("", text)


def distance(a, b, limit=2):
    """Litere schimbate, lipsa, in plus sau doua vecine inversate (Damerau); peste limita intoarce limita + 1."""
    if abs(len(a) - len(b)) > limit:
        return limit + 1
    rows = [list(range(len(b) + 1))]
    for i in range(1, len(a) + 1):
        rows.append([i] + [0] * len(b))
        best = i
        for j in range(1, len(b) + 1):
            cost = 0 if a[i - 1] == b[j - 1] else 1
            value = min(rows[i - 1][j] + 1, rows[i][j - 1] + 1, rows[i - 1][j - 1] + cost)
            if i > 1 and j > 1 and a[i - 1] == b[j - 2] and a[i - 2] == b[j - 1]:
                value = min(value, rows[i - 2][j - 2] + 1)
            rows[i][j] = value
            best = min(best, value)
        if best > limit:
            return limit + 1
    return rows[len(a)][len(b)]


def _index(row, fields):
    text = fold(" ".join(str(row.get(field) or "") for field in fields))
    codes = [_compact(fold(row[field])) for field in ("code", "barcode") if field in fields and row.get(field)]
    return {"text": text, "tokens": [t for t in SPLIT.split(text) if t], "compact": _compact(text), "codes": codes}


def _switch(word):
    table = RU_TO_EN if CYRILLIC.search(word) else EN_TO_RU
    return "".join(table.get(ch, ch) for ch in word)


def _score(index, word, depth=0):
    short = _compact(word)
    if not short:
        return 0
    if short in index["codes"]:
        return 100
    code = re.fullmatch(r"([a-z]*)0*(\d+)", short)
    if code and any(re.fullmatch(f"{code[1]}0*{code[2]}", value) for value in index["codes"]):
        return 60
    if any(token.startswith(word) for token in index["tokens"]):
        return 25 if index["tokens"] and index["tokens"][0].startswith(word) else 20
    if word in index["text"]:
        return 10
    if len(short) >= 3 and short in index["compact"]:
        return 8
    if depth == 0:
        for group in SYNONYMS:
            if word in group and any(other != word and other in index["text"] for other in group):
                return 8
        switched = _switch(word)
        if switched != word:
            via = _score(index, switched, 1)
            if via:
                return max(1, via - 2)
    if len(word) >= 4 and not word.isdigit():
        limit = 2 if len(word) >= 8 else 1
        if any(distance(word, token, limit) <= limit for token in index["tokens"]):
            return 3
    return 0


def rank(rows, text, fields):
    """Randurile (dictionare) care au toate cuvintele cautate, cele mai potrivite primele."""
    words = [w for w in fold(text).split() if w]
    if not words:
        return list(rows)
    found = []
    for order, row in enumerate(rows):
        index = _index(row, fields)
        score = 0
        for word in words:
            one = _score(index, word)
            if not one:
                break
            score += one
        else:
            found.append((-score, order, row))
    return [row for _score_, _order, row in sorted(found, key=lambda item: (item[0], item[1]))]
