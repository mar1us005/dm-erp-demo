"""Stoc pe loturi, cu consum FIFO dupa vechimea lotului.

Mutarile nu se calculeaza o singura data. Orice document care schimba trecutul
sterge mutarile afectate ale produsului, in toate depozitele, si le reface
cronologic, ca in TN (REENTRY_ORDPROD_NEW). Doar intrarile de la furnizor raman
fixe; loturile create prin transfer sau retur se refac.
"""
from datetime import date as Date
from decimal import Decimal

from django.db.models import F, Q, Sum

from catalog.models import Product
from core.exceptions import BusinessError
from core.serials import clean
from documents.models import Document, DocumentLine
from documents.registry import ASSEMBLY, IN, INVENTORY, OUT, RETURN_IN, RETURN_OUT, REVALUE, TRANSFER, stock_roles
from documents.services import money

from .models import Lot, SerialNumber, StockMove, gross_cost

SIX = Decimal("0.000001")


def vat_factor(rate):
    return (1 + Decimal(rate or 0) / 100).quantize(SIX)

ACTIVE = [Document.POSTED, Document.PROTECTED]


def stock_on_hand(product, warehouse, at=None):
    moves = StockMove.objects.filter(lot__product=product, lot__warehouse=warehouse)
    if at:
        moves = moves.filter(date__lte=at)
    return moves.aggregate(s=Sum("qty"))["s"] or Decimal("0")


def _product_ids(doc):
    return sorted(set(doc.lines.values_list("product_id", flat=True)))


def _clear(product_id, from_date):
    """Sterge tot ce se poate reface. Produsele cu serii se refac de la inceput."""
    product = Product.objects.select_for_update().get(pk=product_id)
    if product.tracks_serials:
        from_date = Date.min
        SerialNumber.objects.filter(product_id=product_id).update(lot=F("origin_lot"), sold_line=None)
    # Loturile facute de inventariere si de asamblare se refac de fiecare data.
    counted = [code for code, role in stock_roles().items() if role in (INVENTORY, ASSEMBLY)]
    Lot.objects.filter(
        Q(origin_lot__isnull=False) | Q(document__doc_type__in=counted),
        product_id=product_id,
        date__gte=from_date,
    ).delete()
    StockMove.objects.filter(lot__product_id=product_id, qty__lt=0, date__gte=from_date).delete()
    return from_date


def _take(lot, line, wanted):
    """Scoate din lot cel mult cantitatea ceruta. Intoarce cantitatea si costul."""
    totals = lot.moves.aggregate(q=Sum("qty"), c=Sum("cost"))
    lot_qty, lot_cost = totals["q"] or Decimal("0"), totals["c"] or Decimal("0")
    if lot_qty <= 0:
        return Decimal("0"), Decimal("0")
    take = min(wanted, lot_qty)
    # Ultima cantitate din lot ia restul valorii, fara diferente de rotunjire.
    cost = lot_cost if take == lot_qty else money(lot.cost * take / lot.qty)
    doc = line.document
    StockMove.objects.create(lot=lot, document=doc, line=line, date=doc.date, qty=-take, cost=-cost)
    return take, cost


def _available_lots(line):
    doc = line.document
    return Lot.objects.filter(
        product_id=line.product_id, warehouse_id=doc.warehouse_id, date__lte=doc.date
    ).order_by("age_date", "id")


def _consume_serials(line, lots):
    doc = line.document
    pieces = []
    for number in line.serial_numbers:
        serial = (
            SerialNumber.objects.select_related("lot")
            .filter(product_id=line.product_id, number=number, lot__warehouse_id=doc.warehouse_id)
            .first()
        )
        if serial is None:
            raise BusinessError(f"Seria {number} nu există în acest depozit.")
        if serial.sold_line_id:
            raise BusinessError(f"Seria {number} a fost deja vândută.")
        if serial.rma_at and doc.date >= serial.rma_at:
            raise BusinessError(f"Seria {number} este trimisă în garanție (RMA) și nu se poate vinde.")
        if serial.lot.date > doc.date:
            raise BusinessError(f"Seria {number} a intrat după data documentului.")
        if not lots.filter(pk=serial.lot_id).exists():
            raise BusinessError(f"Seria {number} nu aparține documentului de bază.")
        qty, cost = _take(serial.lot, line, Decimal("1"))
        if qty <= 0:
            raise BusinessError(f"Seria {number} nu mai este în stoc.")
        pieces.append((serial.lot, qty, cost, serial))
    return pieces


def _consume(line, lots, qty=None):
    """Consuma din loturile date. Seria alege lotul; altfel FIFO."""
    if line.product.tracks_serials and qty is None:
        return _consume_serials(line, lots)
    remaining = line.qty if qty is None else qty
    pieces = []
    for lot in lots:
        qty, cost = _take(lot, line, remaining)
        if qty > 0:
            pieces.append((lot, qty, cost, None))
            remaining -= qty
        if remaining <= 0:
            return pieces
    doc = line.document
    raise BusinessError(
        f"Stoc insuficient pentru {line.product.name} la {doc.date:%d.%m.%Y}: lipsesc {remaining.normalize():f}."
    )


def _derived_lot(line, warehouse_id, origin, qty, cost):
    doc = line.document
    lot = Lot.objects.create(
        product_id=line.product_id,
        warehouse_id=warehouse_id,
        document=doc,
        line=line,
        date=doc.date,
        age_date=origin.age_date,
        receipt=origin.receipt,
        origin_lot=origin,
        qty=qty,
        cost=cost,
        vat_factor=origin.vat_factor,
    )
    StockMove.objects.create(lot=lot, document=doc, line=line, date=doc.date, qty=qty, cost=cost)
    return lot


def _mark_sold(pieces, line):
    for _lot, _qty, _cost, serial in pieces:
        if serial:
            serial.sold_line = line
            serial.save(update_fields=["sold_line"])


def _replay_out(line):
    _mark_sold(_consume(line, _available_lots(line)), line)


def _replay_return_out(line):
    lots = _available_lots(line).filter(receipt=line.document.source)
    try:
        _mark_sold(_consume(line, lots), line)
    except BusinessError as error:
        if line.product.tracks_serials:
            raise
        raise BusinessError(f"Marfa {line.product.name} nu mai este disponibilă din această intrare.") from error


def _replay_transfer(line):
    doc = line.document
    for lot, qty, cost, serial in _consume(line, _available_lots(line)):
        moved = _derived_lot(line, doc.to_warehouse_id, lot, qty, cost)
        if serial:
            serial.lot = moved
            serial.save(update_fields=["lot"])


def _replay_revalue(line):
    """Reevaluarea costului, ca „Переоценка себестоимости товара” din TN: marfa iese din lotul ei si intra intr-un lot
    nou, in acelasi depozit, cu costul nou. Lotul nou pastreaza vechimea si intrarea de la furnizor. Costul se scrie
    cu TVA, ca peste tot in DM; TVA-ul ramane cel al intrarii."""
    doc = line.document
    costs = {item.number: item.cost for item in line.line_serials.all()}
    for lot, qty, _cost, serial in _consume(line, _available_lots(line)):
        unit = costs.get(serial.number) if serial else None
        unit = line.price if unit is None else unit
        moved = _derived_lot(line, doc.warehouse_id, lot, qty, money(unit * qty / lot.vat_factor))
        if serial:
            serial.lot = moved
            serial.save(update_fields=["lot"])


def _return_serials(line):
    doc = line.document
    for number in line.serial_numbers:
        serial = (
            SerialNumber.objects.select_related("lot", "sold_line")
            .filter(product_id=line.product_id, number=number)
            .first()
        )
        if serial is None or serial.sold_line is None or serial.sold_line.document_id != doc.source_id:
            raise BusinessError(f"Seria {number} nu a fost vândută prin această factură.")
        sold = StockMove.objects.filter(document=doc.source, lot=serial.lot).aggregate(q=Sum("qty"), c=Sum("cost"))
        cost = money(sold["c"] / sold["q"])
        serial.lot = _derived_lot(line, doc.warehouse_id, serial.lot, Decimal("1"), cost)
        serial.sold_line = None
        serial.save(update_fields=["lot", "sold_line"])


def _replay_return_in(line):
    """Marfa revine la costul loturilor din care a fost vanduta."""
    if line.product.tracks_serials:
        _return_serials(line)
        return
    doc = line.document
    sold = (
        StockMove.objects.filter(document=doc.source, lot__product_id=line.product_id, qty__lt=0)
        .values("lot")
        .annotate(q=Sum("qty"), c=Sum("cost"))
        .order_by("lot")
    )
    remaining = line.qty
    for row in sold:
        lot = Lot.objects.get(pk=row["lot"])
        back = Lot.objects.filter(
            origin_lot=lot, document__doc_type=doc.doc_type, document__source=doc.source
        ).aggregate(q=Sum("qty"), c=Sum("cost"))
        sold_qty, sold_cost = -row["q"], -row["c"]
        free = sold_qty - (back["q"] or Decimal("0"))
        take = min(remaining, free)
        if take <= 0:
            continue
        cost = sold_cost - (back["c"] or Decimal("0")) if take == free else money(sold_cost * take / sold_qty)
        _derived_lot(line, doc.warehouse_id, lot, take, cost)
        remaining -= take
        if remaining <= 0:
            return
    raise BusinessError(f"Se returnează mai mult decât s-a vândut din {line.product.name}.")


def _surplus_cost(line):
    """Costul unitar al plusului, fara TVA, si coeficientul de TVA: cel din document (scris cu TVA) sau ultimul
    cost de intrare, ca in TN."""
    if line.price > 0:
        factor = vat_factor(line.product.vat_rate)
        return line.price / factor, factor
    doc = line.document
    last = (
        Lot.objects.filter(product_id=line.product_id, origin_lot__isnull=True, date__lte=doc.date, qty__gt=0)
        .exclude(document=doc)
        .order_by("-date", "-id")
        .first()
    )
    if last is None:
        raise BusinessError(f"Completează costul pentru {line.product.name}.")
    return last.cost / last.qty, last.vat_factor


def _surplus_lot(line, qty):
    doc = line.document
    unit, factor = _surplus_cost(line)
    cost = money(unit * qty)
    lot = Lot.objects.create(
        product_id=line.product_id,
        warehouse_id=doc.warehouse_id,
        document=doc,
        line=line,
        date=doc.date,
        age_date=doc.date,
        receipt=doc,
        qty=qty,
        cost=cost,
        vat_factor=factor,
    )
    StockMove.objects.create(lot=lot, document=doc, line=line, date=doc.date, qty=qty, cost=cost)
    return lot


def _count_serials(line):
    doc = line.document
    counted = set(line.serial_numbers)
    book = SerialNumber.objects.select_related("lot").filter(
        product_id=line.product_id, lot__warehouse_id=doc.warehouse_id, lot__date__lte=doc.date, sold_line__isnull=True
    )
    known = set()
    for serial in book:
        known.add(serial.number)
        if serial.number not in counted:
            _take(serial.lot, line, Decimal("1"))
            serial.sold_line = line
            serial.save(update_fields=["sold_line"])
    for number in sorted(counted - known):
        if SerialNumber.objects.filter(product_id=line.product_id, number=number).exists():
            raise BusinessError(f"Seria {number} este vândută sau se află în alt depozit.")
        lot = _surplus_lot(line, Decimal("1"))
        SerialNumber.objects.create(product_id=line.product_id, number=number, lot=lot, origin_lot=lot)


def _replay_inventory(line):
    """Diferenta se calculeaza la refacere, deci urmeaza orice schimbare din trecut."""
    doc = line.document
    book = stock_on_hand(line.product, doc.warehouse, doc.date)
    DocumentLine.objects.filter(pk=line.pk).update(book_qty=book)
    if line.product.tracks_serials:
        _count_serials(line)
    elif line.qty < book:
        _consume(line, _available_lots(line), qty=book - line.qty)
    elif line.qty > book:
        _surplus_lot(line, line.qty - book)


def _assembly_types():
    return [code for code, role in stock_roles().items() if role == ASSEMBLY]


def _consumed_cost(doc, gross=False):
    """Costul a tot ce consuma documentul: lotul componentelor plus serviciile (manopera) la pretul lor."""
    total = Decimal("0")
    for line in doc.lines.filter(role="consume").select_related("product"):
        if line.product.kind == Product.SERVICE:
            total += money(line.qty * line.price)
        else:
            total -= StockMove.objects.filter(line=line).aggregate(s=gross_cost() if gross else Sum("cost"))["s"] or Decimal("0")
    return total


def _consumed_factor(doc):
    """Coeficientul de TVA al produsului asamblat: costul cu TVA al componentelor raportat la cel fara TVA."""
    net = _consumed_cost(doc)
    return (_consumed_cost(doc, gross=True) / net).quantize(SIX) if net else Decimal("1")


def _produced_shares(doc):
    """Costul se imparte pe randurile produse dupa pondere (cantitate x pret); fara ponderi, dupa cantitate."""
    lines = list(doc.lines.filter(role="produce").order_by("id"))
    weights = [line.qty * line.price for line in lines]
    if not any(weights):
        weights = [line.qty for line in lines]
    total, left, shares = _consumed_cost(doc), _consumed_cost(doc), {}
    weight_sum = sum(weights)
    for index, (line, weight) in enumerate(zip(lines, weights)):
        share = left if index == len(lines) - 1 else money(total * weight / weight_sum)
        shares[line.pk] = share
        left -= share
    return shares


def reusable_serial(serial, doc):
    """O serie consumata intr-o asamblare revine doar la dezasamblarea produsului facut atunci."""
    if doc.doc_type != "disassembly" or not serial.sold_line_id:
        return False
    assembly = serial.sold_line.document
    if assembly.doc_type != "assembly" or assembly.pk == doc.pk:
        return False
    made = set(
        SerialNumber.objects.filter(origin_lot__document=assembly).values_list("product_id", "number")
    )
    taken = {
        (line.product_id, number)
        for line in doc.lines.filter(role="consume").prefetch_related("line_serials")
        for number in line.serial_numbers
    }
    return bool(made & taken)


def _produce_serials(line, lot):
    doc = line.document
    for number in line.serial_numbers:
        serial = SerialNumber.objects.select_related("sold_line__document").filter(product_id=line.product_id, number=number).first()
        if serial is None:
            SerialNumber.objects.create(product_id=line.product_id, number=number, lot=lot, origin_lot=lot)
        elif reusable_serial(serial, doc):
            # Componenta scoasa din calculator isi recapata seria (si vechimea de la intrare).
            serial.lot, serial.sold_line = lot, None
            serial.save(update_fields=["lot", "sold_line"])
        else:
            raise BusinessError(f"Seria {number} există deja.")


def _replay_assembly(line):
    if line.role == "consume":
        if line.product.kind != Product.SERVICE:
            _mark_sold(_consume(line, _available_lots(line)), line)
        return
    doc = line.document
    cost = _produced_shares(doc)[line.pk]
    lot = Lot.objects.create(
        product_id=line.product_id, warehouse_id=doc.warehouse_id, document=doc, line=line,
        date=doc.date, age_date=doc.date, receipt=doc, qty=line.qty, cost=cost, vat_factor=_consumed_factor(doc),
    )
    StockMove.objects.create(lot=lot, document=doc, line=line, date=doc.date, qty=line.qty, cost=cost)
    _produce_serials(line, lot)
    Document.objects.filter(pk=doc.pk).update(
        total=money(Lot.objects.filter(document=doc, line__role="produce").aggregate(s=gross_cost(""))["s"] or Decimal("0")),
        vat_total=Decimal("0"),
    )


REPLAY = {
    ASSEMBLY: _replay_assembly,
    OUT: _replay_out,
    TRANSFER: _replay_transfer,
    RETURN_IN: _replay_return_in,
    RETURN_OUT: _replay_return_out,
    INVENTORY: _replay_inventory,
    REVALUE: _replay_revalue,
}


def _update_inventory_totals(document_ids):
    for document_id in document_ids:
        total = StockMove.objects.filter(document_id=document_id).aggregate(s=gross_cost())["s"]
        Document.objects.filter(pk=document_id).update(total=money(total or Decimal("0")), vat_total=Decimal("0"))


def _replay(product_id, from_date):
    roles = {code: role for code, role in stock_roles().items() if role != IN}
    lines = (
        DocumentLine.objects.filter(
            product_id=product_id,
            document__status__in=ACTIVE,
            document__doc_type__in=roles,
            document__date__gte=from_date,
        )
        .select_related("document", "document__source", "product")
        .order_by("document__date", "document__posted_at", "document_id", "id")
    )
    counted = set()
    for line in lines:
        role = roles[line.document.doc_type]
        REPLAY[role](line)
        if role == INVENTORY:
            counted.add(line.document_id)
    _update_inventory_totals(counted)


def _produced_from(product_id, from_date):
    """Produsele facute din acest produs (asamblari de la data data inainte): trebuie refacute dupa el."""
    consumed = DocumentLine.objects.filter(
        product_id=product_id, role="consume", document__doc_type__in=_assembly_types(),
        document__status__in=ACTIVE, document__date__gte=from_date,
    ).values_list("document_id", "document__date")
    result = {}
    for document_id, day in consumed:
        for produced in DocumentLine.objects.filter(document_id=document_id, role="produce").values_list("product_id", flat=True):
            result[produced] = min(result.get(produced, day), day)
    return result


def _run(pending):
    """Reface produsele in ordine: intai componentele, apoi ce s-a asamblat din ele."""
    for _ in range(1000):
        if not pending:
            return
        waiting = set()
        for product_id, day in pending.items():
            waiting.update(other for other in _produced_from(product_id, day) if other != product_id)
        ready = [product_id for product_id in pending if product_id not in waiting] or list(pending)
        product_id = min(ready)
        start = pending.pop(product_id)
        _replay(product_id, _clear(product_id, start))
        for produced, day in _produced_from(product_id, start).items():
            if produced != product_id:
                pending[produced] = min(pending.get(produced, day), day)
    raise BusinessError("Asamblările se folosesc una pe alta în cerc. Verifică produsele.")


def rebuild(doc):
    """Reface produsele documentului, de la data lui inainte, si tot ce s-a asamblat din ele."""
    _run({product_id: doc.date for product_id in _product_ids(doc)})


def validate_serials(doc):
    for line in doc.lines.select_related("product"):
        numbers = line.serial_numbers
        if not line.product.tracks_serials:
            if numbers:
                raise BusinessError(f"{line.product.name} nu are evidență pe serii.")
            continue
        if len(numbers) != line.qty:
            raise BusinessError(f"Numărul de serii pentru {line.product.name} nu corespunde cantității.")
        if len({clean(number) for number in numbers}) != len(numbers):
            raise BusinessError(f"Există serii repetate pentru {line.product.name}.")


def validate_new_serials(doc):
    validate_serials(doc)
    for line in doc.lines.all():
        taken = SerialNumber.objects.filter(product_id=line.product_id, number__in=line.serial_numbers).first()
        if taken:
            raise BusinessError(f"Seria {taken.number} există deja.")


def receipt_parts(line):
    """Cum se imparte un rand de intrare in loturi: [(cantitate, cost fara TVA, serii)]. Fara cost pe serii, un singur
    lot. Cu cost pe serii, cate un lot pentru fiecare cost (in TN: cate un rand pe bucata); suma randului se imparte
    dupa costuri, iar ultimul lot ia restul, ca loturile sa dea exact suma randului."""
    serials = list(line.line_serials.all())
    if not any(item.cost is not None for item in serials):
        return [(line.qty, line.amount, [item.number for item in serials])]
    groups = {}
    for item in serials:
        groups.setdefault(line.price if item.cost is None else item.cost, []).append(item.number)
    weights = [price * len(numbers) for price, numbers in groups.items()]
    if not any(weights):
        weights = [Decimal(len(numbers)) for numbers in groups.values()]
    total, left, parts = sum(weights), line.amount, []
    for index, ((_price, numbers), weight) in enumerate(zip(groups.items(), weights)):
        cost = left if index == len(groups) - 1 else money(line.amount * weight / total)
        left -= cost
        parts.append((Decimal(len(numbers)), cost, numbers))
    return parts


def _split(total, weights):
    """Imparte suma dupa ponderi; ultima parte ia restul, ca suma partilor sa fie exact suma."""
    weights = list(weights)
    whole = sum(weights)
    if not weights:
        return []
    if not whole:
        weights, whole = [Decimal("1")] * len(weights), Decimal(len(weights))
    parts, left = [], total
    for index, weight in enumerate(weights):
        part = left if index == len(weights) - 1 else money(total * weight / whole)
        parts.append(part)
        left -= part
    return parts


def receipt_costs(doc):
    """Cheltuielile intrarii (transport, vama, fara TVA) pe fiecare rand, ca in 1C „Дополнительные расходы”: dupa suma
    randului cu TVA, ultimul rand ia restul. {id rand: suma}."""
    total = sum((Decimal(str(row.get("amount") or 0)) for row in (doc.details or {}).get("costs") or []), Decimal("0"))
    lines = list(doc.lines.order_by("id"))
    if not total or not lines:
        return {}
    return dict(zip((line.pk for line in lines), _split(money(total), (line.amount + line.vat_amount for line in lines))))


def receive(doc):
    extras = receipt_costs(doc)
    for line in doc.lines.all():
        parts = receipt_parts(line)
        extra_parts = _split(extras.get(line.pk, Decimal("0")), (cost for _qty, cost, _numbers in parts))
        factor = vat_factor(line.vat_rate)
        for (qty, cost, numbers), extra in zip(parts, extra_parts):
            # Cheltuiala nu are TVA: intra la fel in costul fara TVA si in cel cu TVA, deci coeficientul lotului se schimba.
            lot_factor = ((cost * factor + extra) / (cost + extra)).quantize(SIX) if extra and cost + extra else factor
            cost += extra
            lot = Lot.objects.create(
                product_id=line.product_id,
                warehouse_id=doc.warehouse_id,
                document=doc,
                line=line,
                date=doc.date,
                age_date=doc.date,
                receipt=doc,
                qty=qty,
                cost=cost,
                vat_factor=lot_factor,
            )
            StockMove.objects.create(lot=lot, document=doc, line=line, date=doc.date, qty=qty, cost=cost)
            SerialNumber.objects.bulk_create(
                SerialNumber(product_id=line.product_id, number=number, lot=lot, origin_lot=lot) for number in numbers
            )
    rebuild(doc)


def cancel_receipt(doc):
    starts = {product_id: _clear(product_id, doc.date) for product_id in _product_ids(doc)}
    Lot.objects.filter(document=doc).delete()
    pending = {}
    for product_id, from_date in starts.items():
        _replay(product_id, from_date)
        for produced, day in _produced_from(product_id, from_date).items():
            pending[produced] = min(pending.get(produced, day), day)
    _run(pending)
