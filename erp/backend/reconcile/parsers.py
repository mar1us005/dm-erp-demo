"""Citirea rapoartelor de la agenti. Coloanele se gasesc dupa titlu, nu dupa pozitie, ca sa mearga si cand
agentul muta sau adauga coloane.

Doua formate, cele primite de la agenti:
- „act”: actul de verificare din 1C (Акт сверки), doar in valuta: sold la inceput, cresterea si scaderea
  datoriei, sold la sfarsit; liniile de produse de sub fiecare document se sar.
- „report”: raportul pe client, cu lei si valuta pe fiecare document si cu un bloc pentru fiecare contract
  („Остаток на начало по Основной USD” ... „Остаток на конец по ...”). La plati scrie si cursul folosit.
"""
import datetime as dt
import re
from decimal import Decimal, InvalidOperation

from core.exceptions import BusinessError

DATE = re.compile(r"(\d{2})\.(\d{2})\.(\d{4})")
DOC = re.compile(r"^(?P<title>.+?)\s+№?\s*(?P<number>[\w/-]+)\s+(?:от|din)\s+(?P<date>\d{2}\.\d{2}\.\d{4})", re.I)
RATE = re.compile(r"курс[^:\d]*:?\s*(\d+[.,]\d+)", re.I)


def read_rows(name, content):
    """Randurile fisierului ca liste de valori (text, numar sau data)."""
    lower = (name or "").lower()
    try:
        if lower.endswith(".xlsx"):
            return _xlsx(content)
        return _xls(content)
    except BusinessError:
        raise
    except Exception as error:  # orice fisier stricat se spune la fel
        raise BusinessError(f"Fișierul nu se poate citi ca Excel: {error}") from error


def _xls(content):
    import xlrd

    book = xlrd.open_workbook(file_contents=content, logfile=_Quiet())
    rows = []
    for sheet in book.sheets():
        for r in range(sheet.nrows):
            row = []
            for cell in sheet.row(r):
                if cell.ctype == xlrd.XL_CELL_DATE:
                    row.append(xlrd.xldate.xldate_as_datetime(cell.value, book.datemode).date())
                else:
                    row.append(cell.value)
            rows.append(row)
    return rows


def _xlsx(content):
    from io import BytesIO

    from openpyxl import load_workbook

    book = load_workbook(BytesIO(content), read_only=True, data_only=True)
    rows = []
    for sheet in book.worksheets:
        for values in sheet.iter_rows(values_only=True):
            rows.append([v.date() if isinstance(v, dt.datetime) else ("" if v is None else v) for v in values])
    return rows


class _Quiet:
    def write(self, *_):
        pass


def text(value):
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return re.sub(r"\s+", " ", str(value or "")).strip()


def number(value):
    if value in ("", None):
        return None
    if isinstance(value, (int, float)):
        return Decimal(str(round(value, 2)))
    cleaned = str(value).replace("\xa0", "").replace(" ", "").replace(",", ".")
    try:
        return Decimal(cleaned).quantize(Decimal("0.01"))
    except InvalidOperation:
        return None


def date_of(value):
    if isinstance(value, dt.date):
        return value
    found = DATE.search(text(value))
    return dt.date(int(found.group(3)), int(found.group(2)), int(found.group(1))) if found else None


def kind_of(title):
    low = title.lower()
    if "возврат" in low or "retur" in low:
        return "return"
    if any(word in low for word in ("платеж", "оплат", "банк", "касса", "plata", "plată", "приход")):
        return "payment"
    if any(word in low for word in ("накладн", "расход", "реализац", "factur", "счет")):
        return "invoice"
    return "other"


def _find(rows, *words):
    """Primul rand care contine toate cuvintele (in orice celula) si pozitia fiecaruia."""
    for index, row in enumerate(rows):
        cells = [text(c).lower() for c in row]
        where = {}
        for word in words:
            col = next((i for i, cell in enumerate(cells) if word in cell), None)
            if col is None:
                break
            where[word] = col
        else:
            return index, where
    return None, {}


def _period(rows):
    """Perioada din antet: „Дата нач: 01.01.2026 / Дата кон: 31.10.2026” sau „за период от X до Y”."""
    start = end = None
    for row in rows[:12]:
        line = " ".join(text(c) for c in row)
        low = line.lower()
        dates = [date_of(m.group(0)) for m in DATE.finditer(line)]
        if "период" in low and len(dates) >= 2:
            return dates[0], dates[1]
        if "нач" in low and dates:
            start = dates[0]
        if "кон" in low and dates:
            end = dates[0]
    return start, end


def parse(name, content):
    rows = read_rows(name, content)
    header, cols = _find(rows, "приход", "расход", "сумма в у.е.")
    if header is not None:
        return _report(rows, header)
    header, cols = _find(rows, "сальдо на начало", "увеличение", "уменьшение", "сальдо на конец")
    if header is not None:
        return _act(rows, header, cols)
    raise BusinessError("Nu recunosc raportul: aștept actul de verificare din 1C sau raportul pe client cu lei și valută.")


def _act(rows, header, cols):
    start_col, up_col, down_col, end_col = (cols[k] for k in ("сальдо на начало", "увеличение", "уменьшение", "сальдо на конец"))

    def balance(row, col):
        ours = number(row[col]) or Decimal("0")
        theirs = number(row[col + 1]) if col + 1 < len(row) else None
        return ours - (theirs or Decimal("0"))

    section = {"name": "", "opening": None, "closing": None, "lines": []}
    for index in range(header + 1, len(rows)):
        row = rows[index] + [""] * 3
        first = text(row[0])
        found = DOC.match(first)
        if found:
            up, down = number(row[up_col]) or Decimal("0"), number(row[down_col]) or Decimal("0")
            title = found.group("title")
            note = " ".join(text(c) for c in row[1:start_col] if text(c))
            section["lines"].append({
                "row": index + 1, "date": date_of(found.group("date")), "kind": kind_of(title), "title": title,
                "number": found.group("number"), "note": note[:300], "lei": None, "amount": up - down, "written_rate": None,
            })
        elif section["opening"] is None and first and number(row[start_col]) is not None and not section["lines"]:
            # Primul rand de total de dupa antet: soldurile clientului pe toata perioada.
            section["name"] = first
            section["opening"] = balance(row, start_col)
            section["closing"] = balance(row, end_col)
    if section["opening"] is None:
        section["opening"] = Decimal("0")
        section["closing"] = sum((line["amount"] for line in section["lines"]), Decimal("0"))
    section["name"] = section["name"] or "Contract"
    start, end = _period(rows)
    return _result("act", [section], start, end)


def _report(rows, header):
    cells = [text(c).lower() for c in rows[header]]

    def col(*words):
        return next((i for i, cell in enumerate(cells) if all(w in cell for w in words)), None)

    c_date, c_doc = col("дата"), col("документ")
    c_in, c_out, c_sum, c_rest = col("приход"), col("расход"), col("сумма в у.е."), col("остаток")
    c_mdl = next((i for i, cell in enumerate(cells) if "сумма" in cell and "mdl" in cell), None)
    sections, current = [], None
    for index in range(header + 1, len(rows)):
        row = list(rows[index]) + [""] * (len(cells) + 2 - len(rows[index]))
        line = " ".join(text(c) for c in row if text(c))
        low = line.lower()
        if "остаток на начало по " in low:
            name = re.split(r"остаток на начало по ", line, flags=re.I)[1]
            name = re.sub(r"\s*-?\d[\d.,]*$", "", name).strip()
            current = {"name": name, "opening": number(row[c_rest]) or Decimal("0"), "closing": None, "lines": []}
            sections.append(current)
            continue
        if "остаток на конец по " in low and current is not None:
            current["closing"] = number(row[c_rest]) or Decimal("0")
            current = None
            continue
        when = date_of(row[c_date]) if c_date is not None else None
        if current is None or when is None or not isinstance(row[c_date], (str, dt.date)):
            continue
        title = text(row[c_doc])
        amount = number(row[c_sum])
        if not title or amount is None:
            continue
        paid_in, paid_out = number(row[c_in]), number(row[c_out])
        lei = paid_out if paid_out is not None else (-paid_in if paid_in is not None else None)
        if lei is None and c_mdl is not None:
            lei = number(row[c_mdl])
        note = " ".join(text(c) for c in row[c_doc + 1:c_in] if text(c))
        written = RATE.search(note)
        found = DOC.match(title)
        current["lines"].append({
            "row": index + 1, "date": when, "kind": kind_of(found.group("title") if found else title),
            "title": found.group("title") if found else title, "number": found.group("number") if found else "",
            "note": note[:300], "lei": lei, "amount": amount,
            "written_rate": Decimal(written.group(1).replace(",", ".")) if written else None,
        })
    for section in sections:
        if section["closing"] is None:
            section["closing"] = section["opening"] + sum((line["amount"] for line in section["lines"]), Decimal("0"))
    start, end = _period(rows)
    return _result("report", sections, start, end)


def _result(fmt, sections, start, end):
    sections = [s for s in sections if s["lines"] or s["opening"] or s["closing"]]
    if not sections:
        raise BusinessError("Raportul nu are nicio linie de document.")
    dates = [line["date"] for s in sections for line in s["lines"] if line["date"]]
    start = start or (min(dates) if dates else None)
    end = end or (max(dates) if dates else None)
    if not start or not end:
        raise BusinessError("Nu găsesc perioada raportului.")
    for s in sections:
        total = s["opening"] + sum((line["amount"] for line in s["lines"]), Decimal("0"))
        s["consistent"] = abs(total - s["closing"]) <= Decimal("0.05")
    return {"format": fmt, "date_from": start, "date_to": end, "sections": sections}
