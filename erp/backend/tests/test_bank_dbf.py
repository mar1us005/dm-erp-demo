"""Exportul DBF din maib, citit ca in procesarea de incarcare din 1C (ЗагрузкаИзExim, programul МАИБ)."""
from decimal import Decimal

from bank import statements as bank
from cash.models import MoneyAccount
from partners.models import Partner

FIELDS = [("DC", 1), ("DATA", 10), ("DENC", 40), ("DENCT", 20), ("CFC", 13), ("CFCCOR", 13), ("CCOR", 24), ("DE1", 60), ("DE2", 60),
          ("DE3", 10), ("DE4", 10), ("NDOC", 10), ("SUML", 15)]


def make_dbf(rows, fields=FIELDS, encoding="cp1251"):
    header = 32 + 32 * len(fields) + 1
    size = 1 + sum(length for _, length in fields)
    out = bytearray([0x03, 126, 11, 10]) + len(rows).to_bytes(4, "little") + header.to_bytes(2, "little") + size.to_bytes(2, "little")
    out += bytes(17) + bytes([0xC9]) + bytes(2)
    for name, length in fields:
        out += name.encode().ljust(11, b"\0") + b"C" + bytes(4) + bytes([length, 0]) + bytes(14)
    out += b"\r"
    for row in rows:
        out += b" " + b"".join(str(row.get(name, "")).encode(encoding).ljust(length)[:length] for name, length in fields)
    return bytes(out + b"\x1a")


ROWS = [
    {"DC": "1", "DATA": "02.11.26", "DENC": "Client", "DENCT": " SRL", "CFC": "1003600000001", "CCOR": "MD11AG000000022516800099",
     "DE1": "Plata pentru FAC-000002", "NDOC": "15", "SUML": "1000.00"},
    {"DC": "0", "DATA": "02.11.2026", "DENC": "Furnizor SRL", "CFCCOR": "1003600000002", "DE1": "Achitare marfa", "DE2": "cont 12",
     "NDOC": "16", "SUML": "250.50"},
    {"DC": "0", "DATA": "03.11.2026", "DENC": "maib", "DE1": "Comision deservire", "NDOC": "17", "SUML": "5"},
]


def test_maib_dbf_like_1c():
    rows = bank.parse(make_dbf(ROWS))
    assert [(str(r["date"]), r["amount"], r["fiscal_code"], r["number"]) for r in rows] == [
        ("2026-11-02", Decimal("1000.00"), "1003600000001", "15"),
        ("2026-11-02", Decimal("-250.50"), "1003600000002", "16"),
        ("2026-11-03", Decimal("-5.00"), "", "17"),
    ]
    assert rows[0]["counterparty"] == "Client SRL" and rows[1]["purpose"] == "Achitare marfa cont 12"


def test_dbf_import_matches_and_proposes_1c_accounts(company):
    account = MoneyAccount.objects.create(company=company, name="maib curent", kind="bank", iban="MD72AG000000009000000001", allow_negative=True)
    buyer = Partner.objects.create(name="Client SRL", fiscal_code="1003600000001")
    vendor = Partner.objects.create(name="Furnizor SRL", fiscal_code="1003600000002")
    item = bank.import_file(account, make_dbf(ROWS), "extras.dbf")
    lines = list(item.lines.order_by("id"))
    assert [(line.partner_id, line.corr_account, line.number) for line in lines] == [
        (buyer.id, "221.1", "15"), (vendor.id, "521.1", "16"), (None, "713.9", "17"),
    ]
    assert bank.import_file(account, make_dbf(ROWS), "extras.dbf").lines.count() == 0
