"""Rapoartele de decizie: serii, vechime, rentabilitate, cursuri BNM, P&L, bonusuri, pagina de start, fluxul pentru site."""
from datetime import date as Date

from django.contrib.auth.models import User
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from rest_framework.decorators import api_view, authentication_classes, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from core.exceptions import BusinessError
from insights import aging, bnm, bonus, extra, feed, home, pnl, profit, serials
from insights.models import CurrencyRate
from insights.search import search
from stock.models import SerialNumber

from ..access import can_view, needs


def day_param(value, default):
    if not value:
        return default
    try:
        return Date.fromisoformat(value)
    except ValueError:
        raise BusinessError("Data nu este corectă.") from None


@api_view(["GET"])
@permission_classes([needs("products", read="any")])
def serial_register(request):
    params = request.query_params
    with_cost = can_view(request.user, "products")
    return Response({
        "rows": serials.rows(params.get("q", ""), params.get("status", ""), params.get("product"), with_cost=with_cost),
        "counts": serials.counts(),
        "statuses": serials.STATUSES,
        "with_cost": with_cost,
    })


@api_view(["POST"])
@permission_classes([needs("products")])
def serial_costs(request):
    """Costul de acum al seriilor date (cu TVA), pentru reevaluare: {serie: {produs, cost}}. Seriile necunoscute lipsesc."""
    from core.serials import clean

    numbers = [number for number in (clean(n) for n in (request.data.get("numbers") or [])) if number][:2000]
    found = SerialNumber.objects.filter(number__in=numbers).select_related("lot")
    return Response({item.number: {"product": item.product_id, "cost": f"{serials.unit_cost(item.lot):.2f}"} for item in found})


@api_view(["GET"])
@permission_classes([needs("products", read="view")])
def serial_cost_history(request, pk):
    """Cum s-a format costul unei serii: intrarea si reevaluarile."""
    return Response(serials.cost_history(get_object_or_404(SerialNumber.objects.select_related("lot"), pk=pk)))


@api_view(["POST"])
@permission_classes([needs("products")])
def serial_rma(request, pk):
    serial = get_object_or_404(SerialNumber, pk=pk)
    if request.data.get("action") == "send":
        serials.send_to_rma(serial, request.data.get("note", ""))
    elif request.data.get("action") == "back":
        serials.back_from_rma(serial)
    else:
        raise BusinessError("Acțiune necunoscută.")
    return Response({"ok": True})


@api_view(["GET"])
@permission_classes([needs("partners", read="view")])
def receivables_report(request):
    """De incasat: facturile neplatite, pe client si pe vechimea intarzierii."""
    from partners.services import receivables

    return Response(receivables())


@api_view(["GET"])
@permission_classes([needs("products", read="view")])
def aging_report(request):
    params = request.query_params
    return Response(aging.report(warehouse=params.get("warehouse") or None, group=_group(params)))


@api_view(["GET"])
@permission_classes([needs("treasury", read="view")])
def profit_report(request):
    params = request.query_params
    today = Date.today()
    date_from = day_param(params.get("date_from"), today.replace(day=1))
    date_to = day_param(params.get("date_to"), today)
    return Response(profit.report(date_from, date_to, params.get("group", "document")))


@api_view(["GET", "POST"])
@permission_classes([needs("treasury", read="any")])
def rates(request):
    if request.method == "POST":
        fetched = bnm.refresh(days=int(request.data.get("days", 10)))
        return Response({"fetched": fetched})
    from insights.models import BankRate
    from insights.rates import DEFAULT_BANK, display_rate

    # Cursul implicit la afisare: maib (vinde, cumpara) cu BNM alaturi; fara cursul maib ramane cel BNM.
    # Cu ?date= raspunde pentru ziua unui document (pretul scris in valuta se calculeaza in lei la cursul ei).
    try:
        today = Date.fromisoformat(request.query_params["date"]) if request.query_params.get("date") else Date.today()
    except ValueError:
        raise BusinessError("Data nu este corectă.") from None
    result, source = {}, "bnm"
    for code in ("USD", "EUR"):
        sell, origin = display_rate(code, today)
        buy, _ = display_rate(code, today, side="buy")
        official = bnm.rate_on(code, today)
        if sell is not None:
            result[code] = sell
        if origin == DEFAULT_BANK:
            source = DEFAULT_BANK
            if buy is not None:
                result[f"{code}_BUY"] = buy
        if official is not None:
            result[f"{code}_BNM"] = official
    if source == DEFAULT_BANK:
        known = BankRate.objects.filter(name__iexact=DEFAULT_BANK, date__lte=today).order_by("-date")
        day = known.values_list("date", flat=True).first()
    else:
        latest = CurrencyRate.objects.filter(date__lte=today).order_by("-date").first()
        day = latest.date if latest else None
    # Ultimul curs al fiecarui diler, pentru coloanele proprii (curs_alfa_usd).
    from reconcile import dealer

    dealer_rates, described = dealer.for_formulas(today)
    result.update(dealer_rates)
    return Response({"date": day, "source": source, "dealers": described,
                     "rates": {code: f"{value.normalize():f}" for code, value in result.items()}})


@api_view(["GET"])
@permission_classes([needs("treasury", read="any")])
def rates_month(request):
    """Ecranul „Cursuri valutare”: luna pe zile. Corectiile de curs le vede doar cine vede banii."""
    from reconcile import dealer

    raw = request.query_params.get("month") or f"{Date.today():%Y-%m}"
    try:
        year, month = (int(part) for part in raw.split("-"))
        Date(year, month, 1)
    except ValueError:
        raise BusinessError("Luna nu este corectă.") from None
    return Response(dealer.month(year, month, with_corrections=can_view(request.user, "treasury")))


@api_view(["GET", "PUT"])
@permission_classes([needs("treasury", read="any")])
def rate_types_view(request):
    """Nomenclatorul „Tipuri de curs” si cursul implicit pe documente. Le schimba administratorul."""
    from insights import rate_types

    from ..access import role_code

    if request.method == "PUT":
        if role_code(request.user) != "admin":
            raise BusinessError("Tipurile de curs și cursul implicit le schimbă administratorul.")
        if "types" in request.data:
            rate_types.save_types(request.data["types"])
        if "rules" in request.data:
            rate_types.save_rules(request.data["rules"])
    return Response(rate_types.settings_table())


@api_view(["GET"])
def rate_types_day(request):
    """Tipurile de curs vizibile, cu cursul fiecaruia in ziua ceruta: pentru alegerea cursului pe un document."""
    from insights import rate_types

    raw = request.query_params.get("date")
    try:
        day = Date.fromisoformat(raw) if raw else Date.today()
    except ValueError:
        raise BusinessError("Data nu este corectă.") from None
    return Response(rate_types.day_table(day))


@api_view(["GET", "PUT"])
@permission_classes([needs("treasury", read="any")])
def rate_dealers(request):
    """Dilerii cu curs propriu (de exemplu doi distribuitori): agentul si numele scurt din capul coloanei."""
    from reconcile import dealer

    if request.method == "PUT":
        return Response(dealer.save_dealers(request.data))
    return Response(dealer.dealers())


@api_view(["GET", "POST"])
@permission_classes([needs("treasury", read="any")])
def bank_rates(request):
    """Cursurile bancilor pe o zi (implicit ultima citita). POST le citeste acum de pe curs.md."""
    from insights import cursmd

    if request.method == "POST":
        written = cursmd.refresh()
        if not written:
            raise BusinessError("Cursurile băncilor nu s-au putut citi acum. Rămân cele de la ultima citire.")
    raw = request.query_params.get("date")
    try:
        day = Date.fromisoformat(raw) if raw else None
    except ValueError:
        raise BusinessError("Data nu este corectă.") from None
    return Response(cursmd.day_table(day))


def _period(params):
    today = Date.today()
    return day_param(params.get("date_from"), today.replace(day=1)), day_param(params.get("date_to"), today)


def _group(params):
    from catalog.models import ProductGroup

    from .catalog import with_descendants

    return with_descendants(ProductGroup, params["group"]) if params.get("group") else None


@api_view(["GET"])
@permission_classes([needs("products", read="view")])
def stock_movement_report(request):
    """Miscarea stocului pe perioada: sold initial, intrari, iesiri, sold final, pe produs."""
    params = request.query_params
    date_from, date_to = _period(params)
    return Response(extra.stock_movement(date_from, date_to, params.get("warehouse") or None, _group(params)))


@api_view(["GET"])
@permission_classes([needs("products", read="view")])
def dead_stock_report(request):
    """Marfa fara miscare: ce are stoc si nu s-a vandut in ultimele N zile."""
    params = request.query_params
    try:
        days = max(1, min(int(params.get("days") or 90), 3650))
    except ValueError:
        raise BusinessError("Numărul de zile nu este corect.") from None
    return Response(extra.dead_stock(days, warehouse=params.get("warehouse") or None, group=_group(params)))


@api_view(["GET"])
@permission_classes([needs("treasury", read="view")])
def fx_differences_report(request):
    """Diferentele de curs pe parteneri, la o zi: doar de citit."""
    from insights import fx

    return Response(fx.report(day_param(request.query_params.get("date"), Date.today())))


@api_view(["GET"])
@permission_classes([needs("treasury", read="view")])
def payables_report(request):
    """De platit: furnizorii carora le datoram."""
    return Response(extra.payables())


@api_view(["GET"])
@permission_classes([needs("treasury", read="view")])
def cash_register_report(request):
    """Registrul de casa pe zile, pentru casa sau contul ales (implicit prima casa)."""
    from cash.models import MoneyAccount

    params = request.query_params
    date_from, date_to = _period(params)
    accounts = MoneyAccount.objects.order_by("kind", "name")
    if params.get("account"):
        account = accounts.filter(pk=params["account"]).first()
    else:
        account = accounts.filter(kind="cash").first() or accounts.first()
    if account is None:
        return Response({"account": None, "name": "", "opening": "0.00", "closing": "0.00", "rows": []})
    return Response(extra.cash_register(account, date_from, date_to))


@api_view(["GET"])
@permission_classes([needs("treasury", read="view")])
def pnl_report(request):
    try:
        year = int(request.query_params.get("year") or Date.today().year)
    except ValueError:
        raise BusinessError("Anul nu este corect.") from None
    return Response(pnl.report(year))


@api_view(["GET"])
@permission_classes([needs("partners", read="any")])
def bonus_report(request):
    """Administratorul si contabilul vad toata echipa; vanzatorul doar volumul si bonusul lui."""
    params = request.query_params
    today = Date.today()
    date_from = day_param(params.get("date_from"), today.replace(day=1))
    date_to = day_param(params.get("date_to"), today)
    sees_all = can_view(request.user, "treasury")
    data = bonus.report(date_from, date_to, only=None if sees_all else request.user)
    if not sees_all:
        for row in data["rows"]:
            row["margin"] = None
            for tier in row["tiers"].values():
                tier["margin"] = None
        data["dead_stock"] = None
    data["sees_all"] = sees_all
    return Response(data)


@api_view(["GET", "PUT"])
@permission_classes([needs("admin", read="view")])
def bonus_settings(request):
    if request.method == "PUT":
        return Response(bonus.save_grid(request.data))
    return Response(bonus.grid())


@api_view(["GET"])
@permission_classes([needs("partners", read="any")])
def sellers(request):
    users = User.objects.filter(is_active=True).order_by("first_name", "username")
    return Response([{"id": user.id, "username": user.username, "name": user.get_full_name() or user.username} for user in users])


@api_view(["GET"])
@authentication_classes([])
@permission_classes([AllowAny])
def feed_products(request):
    """Pentru site: cheia secreta in adresa. Fara cheie corecta nu se vede nimic."""
    import csv
    import io

    from insights import feed

    # Cheia in antet e varianta recomandata; in adresa ramane pentru site-urile care nu pot trimite antete.
    candidate = request.headers.get("X-Feed-Key") or request.query_params.get("key")
    if not feed.valid(candidate):
        return Response({"detail": "Cheie lipsă sau greșită."}, status=403)
    rows = feed.rows()
    if request.query_params.get("as") == "csv":
        buffer = io.StringIO()
        writer = csv.writer(buffer, delimiter=";")
        writer.writerow(["cod", "denumire", "stoc", "pret"])
        writer.writerows([row["code"], row["name"], row["stock"], row["price"]] for row in rows)
        response = HttpResponse("\ufeff" + buffer.getvalue(), content_type="text/csv; charset=utf-8")
        response["Content-Disposition"] = 'inline; filename="produse.csv"'
    else:
        response = Response(rows)
    response["Cache-Control"] = "no-store"
    response["Referrer-Policy"] = "no-referrer"
    return response


@api_view(["GET", "POST", "PATCH"])
@permission_classes([needs("admin", read="write")])
def feed_settings(request):
    """Fluxul pentru site. POST: cheie noua. PATCH {enabled}: porneste sau opreste fluxul."""
    from accounts.audit import record

    if request.method == "PATCH" and "enabled" in request.data:
        before = feed.enabled()
        if feed.switch(request.data["enabled"]) != before:
            record("update", "Flux pentru site", "", "Stare", {"flux": ["pornit" if before else "oprit", "oprit" if before else "pornit"]})
    if request.method == "POST":
        record("update", "Flux pentru site", "", "Cheie", {"cheie": ["", "reînnoită"]})
    value = feed.renew() if request.method == "POST" else feed.key()
    base = request.build_absolute_uri("/api/feed/products/")
    return Response({
        "key": value, "header": "X-Feed-Key", "url": f"{base}?key={value}", "csv": f"{base}?key={value}&as=csv",
        "enabled": feed.enabled(), "products": len(feed.rows()) if feed.enabled() else 0,
    })


@api_view(["GET"])
@permission_classes([needs("partners", read="any")])
def home_summary(request):
    return Response(home.summary(request.user))


@api_view(["GET"])
@permission_classes([needs("partners", read="any")])
def quick_search(request):
    return Response(search(request.user, request.query_params.get("q", "")))
