"""Importul extraselor bancare: formatul de schimb "Client-Bank" (1CClientBankExchange) si CSV.

Fiecare rand se leaga de partener dupa codul fiscal sau IBAN; restul primeste un articol OPEX
dupa cuvintele din destinatia platii. Dupa verificare, randurile devin incasari si plati.
"""
import csv
import hashlib
import io
import re
import unicodedata
from datetime import datetime
from decimal import Decimal, InvalidOperation

from django.db import transaction

from core.exceptions import BusinessError
from documents.models import Document
from documents.services import post_document
from partners.models import Partner

from .models import BankImport, BankLine

CENT = Decimal("0.01")


def _text(raw):
    for encoding in ("utf-8-sig", "cp1251"):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise BusinessError("Fișierul nu este text.")


def _money(value):
    clean = (value or "").replace("\xa0", "").replace(" ", "").strip()
    if "," in clean and "." in clean:
        if clean.rfind(",") > clean.rfind("."):
            clean = clean.replace(".", "").replace(",", ".")
        else:
            clean = clean.replace(",", "")
    else:
        clean = clean.replace(",", ".")
    try:
        return Decimal(clean) if clean else Decimal("0")
    except InvalidOperation:
        return Decimal("0")


def _date(value):
    value = (value or "").strip()[:10]
    for pattern in ("%d.%m.%Y", "%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y"):
        try:
            return datetime.strptime(value, pattern).date()
        except ValueError:
            continue
    raise BusinessError(f"Data „{value}” din extras nu se recunoaște.")


def _client_bank(text, own_iban):
    rows, current, header = [], None, {}
    for raw in text.splitlines():
        line = raw.strip()
        if line.startswith("СекцияДокумент"):
            current = {}
        elif line == "КонецДокумента" and current is not None:
            rows.append(current)
            current = None
        elif "=" in line:
            key, value = line.split("=", 1)
            (current if current is not None else header)[key.strip()] = value.strip()
    own = (own_iban or header.get("РасчСчет", "")).replace(" ", "").upper()
    result = []
    for doc in rows:
        amount = _money(doc.get("Сумма"))
        incoming = doc.get("ПолучательСчет", "").replace(" ", "").upper() == own
        side = "Плательщик" if incoming else "Получатель"
        result.append({
            "date": _date(doc.get("ДатаСписано") or doc.get("ДатаПоступило") or doc.get("Дата")),
            "amount": amount if incoming else -amount,
            "counterparty": doc.get(side) or doc.get(f"{side}1", ""),
            "fiscal_code": doc.get(f"{side}ИНН", ""),
            "iban": doc.get(f"{side}Счет", "").replace(" ", "").upper(),
            "purpose": doc.get("НазначениеПлатежа", ""),
        })
    return result


def _plain(value):
    return unicodedata.normalize("NFKD", value or "").encode("ascii", "ignore").decode().lower().strip()


def _header(value):
    """Antetul coloanei fara diacritice; textul chirilic ramane, in litere mici."""
    return _plain(value) or (value or "").lower().strip()


COLUMNS = {
    "date": ("data", "date", "дата", "data operatiei", "data tranzactiei"),
    "debit": ("debit", "iesire", "plati", "дебет", "расход"),
    "credit": ("credit", "intrare", "incasari", "кредит", "приход"),
    "amount": ("suma", "amount", "сумма"),
    "counterparty": ("contrapartida", "beneficiar", "platitor", "denumire", "partener", "корреспондент", "контрагент"),
    "fiscal_code": ("idno", "cod fiscal", "cod", "инн", "фискальный код"),
    "iban": ("iban", "cont", "счет", "contul"),
    "purpose": ("destinatia platii", "destinatia", "detalii", "descriere", "назначение", "назначение платежа"),
}


def _csv(text):
    delimiter = ";" if text.count(";") >= text.count(",") else ","
    rows = [row for row in csv.reader(io.StringIO(text), delimiter=delimiter) if any(cell.strip() for cell in row)]
    if not rows:
        return []
    header = [_header(cell) for cell in rows[0]]
    index = {}
    for field, names in COLUMNS.items():
        for position, name in enumerate(header):
            if name in names and field not in index:
                index[field] = position
    sides = {"debit", "credit"} & set(index)
    if "date" not in index or not (sides or "amount" in index):
        raise BusinessError("Nu recunosc coloanele extrasului. Trebuie cel puțin Data și Debit/Credit sau Suma.")

    def cell(row, field):
        position = index.get(field)
        return row[position].strip() if position is not None and position < len(row) else ""

    result = []
    for row in rows[1:]:
        amount = _money(cell(row, "credit")) - _money(cell(row, "debit")) if sides else _money(cell(row, "amount"))
        if not amount:
            continue
        result.append({
            "date": _date(cell(row, "date")),
            "amount": amount,
            "counterparty": cell(row, "counterparty"),
            "fiscal_code": re.sub(r"\D", "", cell(row, "fiscal_code")),
            "iban": cell(row, "iban").replace(" ", "").upper(),
            "purpose": cell(row, "purpose"),
        })
    return result


def _dbf_records(raw):
    """Citeste un fisier DBF (dBase III), ca XBase din 1C: campurile ca text, fara spatii la capete."""
    if len(raw) < 33 or raw[0] not in (0x03, 0x83, 0x30, 0xF5, 0x8B):
        raise BusinessError("Fișierul DBF nu se poate citi.")
    count = int.from_bytes(raw[4:8], "little")
    header = int.from_bytes(raw[8:10], "little")
    size = int.from_bytes(raw[10:12], "little")
    fields, offset = [], 32
    while offset + 32 <= header and raw[offset] != 0x0D:
        name = raw[offset:offset + 11].split(b"\0", 1)[0].decode("ascii", "ignore").strip().upper()
        fields.append((name, chr(raw[offset + 11]), raw[offset + 16]))
        offset += 32
    encoding = "cp866" if raw[29] in (0x26, 0x65) else "cp1251"
    records = []
    for index in range(count):
        start = header + index * size
        record = raw[start:start + size]
        if len(record) < size or record[:1] == b"*":
            continue
        position, row = 1, {}
        for name, kind, length in fields:
            value = record[position:position + length].decode(encoding, "replace").strip()
            if kind == "D" and len(value) == 8 and value.isdigit():
                value = f"{value[6:8]}.{value[4:6]}.{value[0:4]}"
            row[name] = value
            position += length
        records.append(row)
    return records


def _maib_dbf(raw):
    """Exportul DBF din maib, cu aceleasi coloane ca procesarea „ЗагрузкаИзExim” din 1C (programul МАИБ):
    DC 0 = plata (iese), 1 = incasare (intra); DATA; DENC+DENCT contrapartida; CFCCOR (la plati) sau CFC (la incasari)
    codul fiscal; CCOR contul contrapartidei; DE1-DE4 destinatia; NDOC numarul; SUML suma."""
    rows = []
    for record in _dbf_records(raw):
        if not record.get("DATA") or not record.get("SUML"):
            continue
        incoming = record.get("DC", "0").strip() == "1"
        amount = _money(record.get("SUML")).copy_abs()
        if not amount:
            continue
        value = record["DATA"]
        if len(value) == 8 and value[2] == "." and value[5] == ".":
            value = f"{value[:6]}20{value[6:]}"
        rows.append({
            "date": _date(value),
            "amount": amount if incoming else -amount,
            "counterparty": " ".join(part for part in (record.get("DENC", ""), record.get("DENCT", "")) if part),
            "fiscal_code": re.sub(r"\D", "", record.get("CFC" if incoming else "CFCCOR", "")),
            "iban": record.get("CCOR", "").replace(" ", "").upper(),
            "purpose": " ".join(record.get(name, "") for name in ("DE1", "DE2", "DE3", "DE4")).strip(),
            "number": record.get("NDOC", ""),
        })
    return rows


def parse(raw, own_iban=""):
    if raw[:1] in (b"\x03", b"\x83", b"\x30", b"\xf5", b"\x8b") and len(raw) > 32 and raw[32:33] not in (b"", b"\r"):
        rows = _maib_dbf(raw)
        return [{**row, "amount": row["amount"].quantize(CENT)} for row in rows]
    text = _text(raw)
    rows = _client_bank(text, own_iban) if text.lstrip().startswith("1CClientBankExchange") else _csv(text)
    return [{**row, "amount": row["amount"].quantize(CENT)} for row in rows]


def _fingerprint(account, row):
    key = f"{account.pk}|{row['date']}|{row['amount']}|{row['fiscal_code']}|{row['iban']}|{row['purpose']}"
    return hashlib.sha256(key.encode("utf-8")).hexdigest()


def match(line):
    """Partener dupa cod fiscal sau IBAN; altfel articol OPEX dupa cuvinte (doar la plati)."""
    partner = None
    if line.fiscal_code:
        partner = Partner.objects.filter(fiscal_code=line.fiscal_code).first()
    if partner is None and line.iban:
        partner = Partner.objects.filter(iban__iexact=line.iban).first()
    line.partner = partner
    from .journal import fill, is_ready

    fill(line)
    line.state = BankLine.READY if is_ready(line) else BankLine.NEW


@transaction.atomic
def import_file(account, raw, filename="", user=None):
    if account.kind != "bank":
        raise BusinessError("Alege un cont bancar.")
    rows = parse(raw, account.iban)
    result = BankImport.objects.create(account=account, filename=filename[:200], created_by=user)
    for row in rows:
        fingerprint = _fingerprint(account, row)
        if BankLine.objects.filter(fingerprint=fingerprint).exists():
            continue
        line = BankLine(
            bank_import=result, fingerprint=fingerprint, date=row["date"], amount=row["amount"],
            counterparty=row["counterparty"][:200], fiscal_code=row["fiscal_code"][:20],
            iban=row["iban"][:34], purpose=row["purpose"][:500], number=row.get("number", "")[:30],
        )
        match(line)
        line.save()
    return result


def _transfer_category(incoming):
    from cash.models import Category

    kind = "income" if incoming else "expense"
    return Category.objects.get_or_create(name="Transfer între conturi proprii", kind=kind)[0]


def post_transfer(line, user=None):
    """Transferul propriu: o singura mutare de bani cand perechea e in aceeasi valuta; altfel fiecare parte separat."""
    account = line.bank_import.account
    pair = line.pair
    if pair is not None and pair.document_id:
        line.document, line.state = pair.document, BankLine.POSTED
        line.save(update_fields=["document", "state"])
        return pair.document
    other = pair.bank_import.account if pair is not None else None
    if other is not None and other.currency_list[0] == account.currency_list[0]:
        source, target = (account, other) if line.amount < 0 else (other, account)
        doc = Document.objects.create(
            company=account.company, doc_type="money_move", date=min(line.date, pair.date), money_account=source,
            to_money_account=target, total=abs(line.amount), currency=account.currency_list[0], amount_currency=abs(line.amount),
            note=line.purpose[:500],
        )
        post_document(doc, user)
        for item in (line, pair):
            item.document, item.state = doc, BankLine.POSTED
            item.save(update_fields=["document", "state"])
        return doc
    doc = Document.objects.create(
        company=account.company, doc_type="cash_in" if line.amount > 0 else "cash_out", date=line.date,
        category=_transfer_category(line.amount > 0), money_account=account, total=abs(line.amount),
        currency=account.currency_list[0], amount_currency=abs(line.amount), note=line.purpose[:500],
    )
    post_document(doc, user)
    line.document, line.state = doc, BankLine.POSTED
    line.save(update_fields=["document", "state"])
    return doc


def post_line(line, user=None):
    from .cutover import check_open

    if line.state == BankLine.POSTED:
        return None
    check_open(line.bank_import.account.company, line.date)
    if line.transfer:
        return post_transfer(line, user)
    if not (line.partner_id or line.category_id):
        raise BusinessError("Alege partenerul sau articolul de cheltuieli.")
    account = line.bank_import.account
    invoice = line.invoice if line.invoice_id and line.invoice.partner_id == line.partner_id else None
    doc = Document.objects.create(
        company=account.company,
        doc_type="cash_in" if line.amount > 0 else "cash_out",
        date=line.date,
        partner=line.partner,
        contract=line.contract,
        category=line.category,
        money_account=account,
        total=abs(line.amount),
        currency=account.currency_list[0],
        amount_currency=abs(line.amount),
        note=line.purpose[:500],
        source=invoice,
    )
    post_document(doc, user)
    line.document, line.state = doc, BankLine.POSTED
    line.save(update_fields=["document", "state"])
    if invoice is not None:
        from .rules import remaining

        if remaining(invoice) <= 0 and not invoice.paid:
            invoice.paid = True
            invoice.save(update_fields=["paid"])
    return doc


def post_ready(bank_import, user=None):
    """Inregistreaza randurile potrivite; incasarile inaintea platilor din aceeasi zi."""
    posted = 0
    for line in bank_import.lines.filter(state=BankLine.READY).order_by("date", "-amount", "id"):
        with transaction.atomic():
            post_line(line, user)
        posted += 1
    return posted
