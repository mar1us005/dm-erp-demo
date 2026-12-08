"""Cursurile de cumparare si vanzare ale bancilor comerciale, citite din tabelul public de pe curs.md.

curs.md nu are un API; pagina cu toate cotatiile e publica si nu e interzisa in robots.txt. Se citeste o singura
pagina, o data pe ora, de agentul de pe server. Se pastreaza doar ce foloseste firma: EUR si USD, la banci si la
casa de schimb Deghest. Daca pagina isi schimba forma, citirea se opreste cu un mesaj clar si ramane ce era salvat.
"""
import logging
import urllib.request
from datetime import date as Date
from decimal import Decimal, InvalidOperation
from html.parser import HTMLParser

from .models import BankRate

URL = "https://www.curs.md/ro/curs_valutar_banci"
TABLE = "tabelBankValute"
CODES = ("EUR", "USD")
# Casele de schimb care se pastreaza, dupa nume; bancile se pastreaza toate.
OFFICES = ("deghest",)
log = logging.getLogger(__name__)


class PageChanged(Exception):
    """Pagina nu mai are tabelul asteptat: forma ei s-a schimbat si citirea trebuie refacuta."""


def _number(text):
    text = text.strip().replace("\xa0", "").replace(" ", "").replace(",", ".")
    try:
        return Decimal(text) if text else None
    except InvalidOperation:
        return None


class _Table(HTMLParser):
    """Randurile tabelului de cotatii: eticheta (Bancă, CSV, BNM), numele si celulele pe valute."""

    def __init__(self):
        super().__init__()
        self.rows = []
        self.inside = False
        self.row = None
        self.target = None

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        classes = (attrs.get("class") or "").split()
        if tag == "table":
            self.inside = attrs.get("id") == TABLE
        if not self.inside:
            return
        if tag == "tr":
            self.row = {"badge": "", "name": "", "cells": {}}
        elif self.row is None:
            return
        elif tag == "span" and "badge" in classes:
            self.target = "badge"
        elif tag == "a" and not self.row["name"]:
            self.target = "name"
        elif tag == "td":
            code = next((c.removeprefix("column-") for c in classes if c.startswith("column-") and not c.startswith("column-ind")), None)
            if code:
                self.row["cells"].setdefault(code, []).append("")
                self.target = ("cell", code)

    def handle_data(self, data):
        if self.row is None or self.target is None:
            return
        if self.target in ("badge", "name"):
            self.row[self.target] += data
        else:
            self.row["cells"][self.target[1]][-1] += data

    def handle_endtag(self, tag):
        if tag in ("span", "a", "td"):
            self.target = None
        elif tag == "tr" and self.row is not None:
            if self.row["name"].strip():
                self.rows.append(self.row)
            self.row = None
        elif tag == "table":
            self.inside = False


def _kind(badge):
    badge = badge.strip().lower()
    if badge.startswith("banc") or badge.startswith("банк"):
        return "bank"
    return "csv" if badge == "csv" else ""


def parse(html):
    """[{name, kind, rates: {cod: (cumparare, vanzare)}}] pentru banci si pentru casele de schimb pastrate."""
    table = _Table()
    table.feed(html)
    if not table.rows:
        raise PageChanged("Pagina curs.md nu mai are tabelul de cotații; citirea trebuie adaptată.")
    result = []
    for row in table.rows:
        name = " ".join(row["name"].split())
        kind = _kind(row["badge"])
        if kind == "csv" and not any(office in name.lower() for office in OFFICES):
            continue
        if kind not in ("bank", "csv"):
            continue
        rates = {}
        for code in CODES:
            cells = [_number(cell) for cell in row["cells"].get(code, [])][:2]
            if len(cells) == 2 and any(value is not None for value in cells):
                rates[code] = (cells[0], cells[1])
        if rates:
            result.append({"name": name[:100], "kind": kind, "rates": rates})
    if not result:
        raise PageChanged("Tabelul curs.md nu mai are rândurile de bănci în forma cunoscută.")
    return result


def download():
    request = urllib.request.Request(URL, headers={"User-Agent": "DM-ERP"})
    with urllib.request.urlopen(request, timeout=20) as response:  # adresa fixa curs.md
        return response.read().decode("utf-8", errors="replace")


def refresh(today=None, fetch=download):
    """Citeste cotatiile de azi si le pastreaza; la a doua citire din zi valorile se innoiesc. Intoarce cate randuri a scris."""
    today = today or Date.today()
    try:
        rows = parse(fetch())
    except PageChanged as error:
        log.warning("Cursurile băncilor nu s-au citit: %s", error)
        return 0
    except Exception as error:  # Fara internet ecranul arata ultimele cursuri citite.
        log.warning("Cursurile băncilor nu s-au descărcat: %s", error)
        return 0
    written = 0
    for row in rows:
        for code, (buy, sell) in row["rates"].items():
            BankRate.objects.update_or_create(
                date=today, name=row["name"], code=code, defaults={"kind": row["kind"], "buy": buy, "sell": sell},
            )
            written += 1
    return written


def day_table(day=None):
    """Cotatiile unei zile pentru ecranul „Cursuri”: bancile intai, apoi casele de schimb, cu cele mai bune valori."""
    from .models import CurrencyRate

    if day is None:
        last = BankRate.objects.order_by("-date").first()
        day = last.date if last else Date.today()
    rows = {}
    stamp = None
    for rate in BankRate.objects.filter(date=day).order_by("kind", "id"):
        row = rows.setdefault(rate.name, {"name": rate.name, "kind": rate.kind, "rates": {}})
        row["rates"][rate.code] = {"buy": _text(rate.buy), "sell": _text(rate.sell)}
        stamp = max(stamp, rate.fetched_at) if stamp else rate.fetched_at
    listed = list(rows.values())
    best = {}
    for code in CODES:
        buys = [Decimal(r["rates"][code]["buy"]) for r in listed if r["rates"].get(code, {}).get("buy")]
        sells = [Decimal(r["rates"][code]["sell"]) for r in listed if r["rates"].get(code, {}).get("sell")]
        best[code] = {"buy": _text(max(buys)) if buys else None, "sell": _text(min(sells)) if sells else None}
    bnm = {rate.code: f"{rate.rate:.4f}" for rate in CurrencyRate.objects.filter(date=day, code__in=CODES)}
    return {"date": day, "codes": list(CODES), "bnm": bnm, "rows": listed, "best": best, "fetched_at": stamp, "source": "curs.md"}


def _text(value):
    return None if value is None else f"{value:.2f}"
