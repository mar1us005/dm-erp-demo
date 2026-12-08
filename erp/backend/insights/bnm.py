"""Cursurile oficiale BNM. Se descarca zilnic de agentul de pe server; rapoartele doar le citesc."""
import logging
import urllib.request
from datetime import date as Date
from datetime import timedelta
from decimal import Decimal, InvalidOperation

from defusedxml import ElementTree

from .models import CurrencyRate

URL = "https://www.bnm.md/ro/official_exchange_rates?get_xml=1&date={day:%d.%m.%Y}"
log = logging.getLogger(__name__)


def parse(xml):
    """{cod: lei pentru o unitate}; Nominal 100 inseamna cursul pentru 100 de unitati."""
    rates = {}
    for node in ElementTree.fromstring(xml).iter("Valute"):
        try:
            code = node.findtext("CharCode").strip()
            value = Decimal(node.findtext("Value").strip())
            nominal = Decimal(node.findtext("Nominal").strip() or "1")
        except (AttributeError, InvalidOperation):
            continue
        if nominal > 0:
            rates[code] = (value / nominal).quantize(Decimal("0.000001"))
    return rates


def store(day, rates):
    for code, rate in rates.items():
        CurrencyRate.objects.update_or_create(code=code, date=day, defaults={"rate": rate})


def fetch(day):
    request = urllib.request.Request(URL.format(day=day), headers={"User-Agent": "DM-ERP"})
    with urllib.request.urlopen(request, timeout=20) as response:  # adresa fixa BNM
        return parse(response.read())


def refresh(days=10, today=None):
    """Completeaza zilele lipsa din ultimele `days`. Intoarce cate zile s-au adus."""
    today = today or Date.today()
    known = set(CurrencyRate.objects.filter(code="USD", date__gte=today - timedelta(days=days)).values_list("date", flat=True))
    fetched = 0
    for offset in range(days, -1, -1):
        day = today - timedelta(days=offset)
        if day in known:
            continue
        try:
            rates = fetch(day)
        except Exception as error:  # Fara internet raportul merge cu ultimul curs cunoscut.
            log.warning("Cursul BNM pentru %s nu s-a descarcat: %s", day, error)
            continue
        if rates:
            store(day, rates)
            fetched += 1
    return fetched


def rate_on(code, day):
    """Cursul valabil in ziua data: cel publicat atunci sau ultimul dinainte."""
    row = CurrencyRate.objects.filter(code=code, date__lte=day).order_by("-date").first()
    return row.rate if row else None


def ensure(days):
    """Aduce cursurile pentru zilele date care lipsesc (de exemplu lunile vechi dintr-un raport de la agent).
    Fara internet nu se opreste nimic: se foloseste ultimul curs cunoscut."""
    known = set(CurrencyRate.objects.filter(code="USD", date__in=list(days)).values_list("date", flat=True))
    fetched = 0
    for day in sorted(set(days) - known):
        try:
            rates = fetch(day)
        except Exception as error:
            log.warning("Cursul BNM pentru %s nu s-a descarcat: %s", day, error)
            break
        if rates:
            store(day, rates)
            fetched += 1
    return fetched
