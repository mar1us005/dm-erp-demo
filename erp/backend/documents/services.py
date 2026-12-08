from collections import defaultdict
from datetime import timedelta
from decimal import ROUND_HALF_UP, Decimal

from django.db import transaction
from django.utils import timezone

from cash.services import default_account
from core.exceptions import BusinessError
from core.models import AuditEntry

from .models import Document, DocumentLine, LineSerial, Sequence
from .registry import get_handler, unpost_guards

CENT = Decimal("0.01")


def money(value):
    return Decimal(value).quantize(CENT, rounding=ROUND_HALF_UP)


# Documentele de marfa care pot fi in valuta: cumpararile si vanzarile. Transferul, inventarierea si asamblarea nu.
CURRENCY_TYPES = ("receipt", "vendor_return", "offer", "proforma", "reservation", "invoice", "client_return")


def line_sums(qty, price, vat_rate, discount=Decimal("0"), rate=Decimal("1")):
    """Pretul este cu TVA inclus, ca in TN: TVA se scoate din suma. Intoarce (fara TVA, TVA, reducere), in lei.
    La documentul in valuta pretul e in valuta, iar rate = cati lei face o unitate."""
    full = money(qty * price)
    gross = money(full * (100 - discount) / 100) if discount else full
    discounted = full - gross
    if rate != 1:
        gross, discounted = money(gross * rate), money(discounted * rate)
    vat = money(gross * vat_rate / (100 + vat_rate)) if vat_rate else Decimal("0")
    return gross - vat, vat, discounted


def apply_rate(doc, strict=True):
    """Cursul documentului de marfa: cel al tipului de curs ales, in ziua documentului, sau cel scris de mana.
    In lei cursul este 1."""
    from insights import rate_types

    currency = doc.currency or "MDL"
    if currency == "MDL":
        doc.currency, doc.rate, doc.rate_manual, doc.rate_type = "MDL", Decimal("1"), False, ""
        return doc
    if doc.doc_type not in CURRENCY_TYPES:
        raise BusinessError("Acest fel de document se ține doar în lei.")
    return rate_types.apply(doc, strict)


def _locked(doc):
    return Document.objects.select_for_update().select_related("company").get(pk=doc.pk)


def _check_period(doc):
    locked = doc.company.locked_until
    if locked and doc.date <= locked:
        raise BusinessError(f"Perioada este închisă până la {locked:%d.%m.%Y}.")


def apply_serial_costs(line):
    """Randul cu cost pe serii: seriile fara cost iau pretul randului, iar pretul randului devine media lor, ca suma
    randului (cea din 1C si e-Factura) sa fie suma costurilor. Fara niciun cost pe serii randul ramane cum e."""
    serials = list(line.line_serials.all())
    if not any(item.cost is not None for item in serials):
        return
    for item in serials:
        if item.cost is None:
            item.cost = line.price
            item.save(update_fields=["cost"])
        elif item.cost < 0:
            raise BusinessError(f"Costul seriei {item.number} nu poate fi negativ.")
    if line.qty and len(serials) == line.qty:
        line.price = (sum(item.cost for item in serials) / line.qty).quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)
        line.save(update_fields=["price"])


def _calculate_totals(doc, allows_zero=False):
    lines = list(doc.lines.all())
    if not lines:
        raise BusinessError("Documentul nu are linii.")
    apply_rate(doc)
    amount = vat = foreign = Decimal("0")
    for line in lines:
        apply_serial_costs(line)
        if line.qty < 0 or (line.qty == 0 and not allows_zero):
            raise BusinessError("Cantitatea trebuie să fie pozitivă.")
        if not 0 <= line.discount <= 100:
            raise BusinessError("Reducerea este între 0 și 100%.")
        line.amount, line.vat_amount, _discount = line_sums(line.qty, line.price, line.vat_rate, line.discount, doc.rate)
        line.save(update_fields=["amount", "vat_amount"])
        amount += line.amount
        vat += line.vat_amount
        foreign += line_sums(line.qty, line.price, Decimal("0"), line.discount)[0]
    doc.vat_total = vat
    doc.total = amount + vat
    # Totalul in valuta documentului; in lei e chiar totalul.
    doc.amount_currency = foreign if doc.currency != "MDL" else None


def _next_number(doc, prefix):
    seq, _ = Sequence.objects.get_or_create(company=doc.company, doc_type=doc.doc_type)
    seq = Sequence.objects.select_for_update().get(pk=seq.pk)
    seq.last += 1
    seq.save(update_fields=["last"])
    return f"{seq.prefix or prefix}-{seq.last:06d}"


def _audit(doc, action, user):
    AuditEntry.objects.create(document=doc, action=action, label=str(doc), user=user)


def _check_warehouses(doc):
    """Depozitul virtual 1C e doar oglinda contabilitatii: nu intra in documente."""
    for warehouse in (doc.warehouse, doc.to_warehouse):
        if warehouse is not None and warehouse.kind == "onec":
            raise BusinessError(f"{warehouse.name} e depozitul virtual 1C; alege un depozit real.")


def _check_contract(doc):
    """Daca partenerul are contracte, documentul merge pe unul dintre ele. Fara alegere se ia cel principal
    (documentele automate: din e-Factura, din extras, incasarile automate)."""
    from partners.models import Contract

    if doc.contract_id:
        contract = doc.contract
        if doc.partner_id != contract.partner_id:
            raise BusinessError("Contractul ales nu este al acestui partener.")
        if contract.closed:
            raise BusinessError(f"Contractul {contract.name} este închis. Alege alt contract.")
        return
    if not doc.partner_id:
        return
    open_contracts = Contract.objects.filter(partner_id=doc.partner_id, closed=False)
    if not open_contracts.exists():
        return
    from partners.services import default_contract

    # Numerarul merge pe contractul Cash, restul pe cel de banca; altfel pe cel principal sau pe singurul deschis.
    chosen = default_contract(doc, list(open_contracts))
    chosen = chosen or (open_contracts.first() if open_contracts.count() == 1 else None)
    if chosen is None:
        raise BusinessError(f"Alege contractul pentru {doc.partner.name}.")
    doc.contract = chosen


def post_document(doc, user=None):
    """Inregistrarea reuseste complet sau deloc."""
    with transaction.atomic():
        current = _locked(doc)
        if current.status != Document.DRAFT:
            raise BusinessError("Documentul este deja înregistrat.")
        _check_period(current)
        _check_contract(current)
        _check_warehouses(current)
        handler = get_handler(current.doc_type)
        handler.prepare(current)
        if handler.uses_lines:
            _calculate_totals(current, handler.allows_zero_qty)
        handler.validate(current)
        if not current.number:
            current.number = _next_number(current, handler.prefix)
        current.status = Document.POSTED
        current.posted_at = timezone.now()
        current.save()
        handler.post(current)
        _book_expense(current, user)
        if current.doc_type == "receipt":
            _book_receipt_costs(current, user)
        _audit(current, "post", user)
    doc.refresh_from_db()
    return doc


def unpost_document(doc, user=None, internal=False):
    with transaction.atomic():
        current = _locked(doc)
        if current.status == Document.PROTECTED:
            raise BusinessError("Documentul este protejat.")
        if current.status != Document.POSTED:
            raise BusinessError("Documentul nu este înregistrat.")
        if current.is_auto and not internal:
            raise BusinessError("Documentul este generat automat și nu poate fi modificat.")
        if current.paid:
            raise BusinessError("Factura este plătită și nu poate fi modificată.")
        _drop_expense(current, user)
        if current.derived.filter(status__in=[Document.POSTED, Document.PROTECTED]).exists():
            raise BusinessError("Există documente create din el. Anulează-le întâi.")
        _check_period(current)
        for guard in unpost_guards():
            guard(current)
        current.status = Document.DRAFT
        current.posted_at = None
        # Documentul revine la operator: dupa modificari trece din nou pe la depozit.
        current.flow = ""
        current.save(update_fields=["status", "posted_at", "flow"])
        get_handler(current.doc_type).unpost(current)
        _audit(current, "unpost", user)
    doc.refresh_from_db()
    return doc


def protect_document(doc, user=None):
    with transaction.atomic():
        current = _locked(doc)
        if current.status != Document.POSTED:
            raise BusinessError("Se pot proteja doar documentele înregistrate.")
        current.status = Document.PROTECTED
        current.save(update_fields=["status"])
        _audit(current, "protect", user)
    doc.refresh_from_db()
    return doc


EXPENSE = "sale_expense"


def expense_of(doc):
    """Cheltuiala aditionala scrisa pe factura (ca „Расходы по накладной” din TN): cui, pe ce contract, cat si
    la ce curs. Intoarce None daca nu e completata."""
    from insights import rate_types

    details = doc.details or {}
    amount = Decimal(str(details.get("exp_amount") or 0))
    if doc.doc_type != "invoice" or amount <= 0:
        return None
    if not details.get("exp_partner"):
        raise BusinessError("Alege agentul pentru cheltuiala adițională.")
    currency = details.get("exp_currency") or "MDL"
    # Tipul de curs al cheltuielii: cel ales, altfel cel implicit. „exp_rate_manual” e bifa de dinaintea tipurilor de curs.
    kind = details.get("exp_rate_type") or ("manual" if details.get("exp_rate_manual") else "")
    if currency == "MDL":
        rate, kind = Decimal("1"), ""
    elif (kind or rate_types.default_for(EXPENSE, details["exp_partner"])) == "manual":
        rate, kind = Decimal(str(details.get("exp_rate") or 0)), "manual"
        if rate <= 0:
            raise BusinessError("Scrie cursul cheltuielii adiționale.")
    else:
        kind = kind or rate_types.default_for(EXPENSE, details["exp_partner"])
        rate = rate_types.value(kind, currency, doc.date)
        if rate is None:
            raise BusinessError(
                f"Nu găsesc cursul {currency} „{rate_types.name_of(kind)}” pentru cheltuiala adițională. "
                "Alege alt tip de curs sau scrie-l de mână."
            )
    return {
        "rate_type": kind,
        "partner_id": details["exp_partner"], "contract_id": details.get("exp_contract") or None, "currency": currency,
        "amount": amount, "rate": rate, "total": money(amount * rate), "note": details.get("exp_note", ""),
    }


def _book_expense(doc, user):
    """La inregistrarea facturii cheltuiala aditionala devine datorie catre agentul ales."""
    data = expense_of(doc)
    if data is None:
        return
    child = Document.objects.create(
        company=doc.company, doc_type=EXPENSE, date=doc.date, partner_id=data["partner_id"], contract_id=data["contract_id"],
        total=data["total"], currency=data["currency"], amount_currency=data["amount"], rate=data["rate"], is_auto=True,
        rate_type=data["rate_type"], rate_manual=data["rate_type"] == "manual",
        source=doc, seller=doc.seller, note=(f"Cheltuială pe factura {doc.number}. " + data["note"]).strip()[:500],
    )
    post_document(child, user)


RECEIPT_COST = "receipt_cost"


def _book_receipt_costs(doc, user):
    """Cheltuielile intrarii (transport, vama) devin datorii catre agentii lor: cate un document automat pe rand."""
    from partners.models import Partner

    from .details import COST_KINDS

    for row in (doc.details or {}).get("costs") or []:
        partner = Partner.objects.filter(pk=row.get("partner")).first()
        amount = Decimal(str(row.get("amount") or 0))
        if partner is None or amount <= 0:
            raise BusinessError("Fiecare cheltuială pe intrare are nevoie de agent și de sumă.")
        label = row.get("note") or COST_KINDS[row["kind"]]
        child = Document.objects.create(
            company=doc.company, doc_type=RECEIPT_COST, date=doc.date, partner=partner, total=money(amount),
            is_auto=True, source=doc, seller=doc.seller, note=f"{label} pe intrarea {doc.number}."[:500],
        )
        post_document(child, user)


def _drop_expense(doc, user):
    for child in doc.derived.filter(is_auto=True, doc_type__in=(EXPENSE, RECEIPT_COST)):
        if child.status != Document.DRAFT:
            unpost_document(child, user, internal=True)
        child.delete()


def remaining_lines(doc, child_type):
    """Liniile documentului, fara cantitatile deja preluate de documente inregistrate."""
    taken = defaultdict(Decimal)
    children = DocumentLine.objects.filter(
        document__source=doc,
        document__doc_type=child_type,
        document__status__in=[Document.POSTED, Document.PROTECTED],
    )
    for product_id, qty in children.values_list("product_id", "qty"):
        taken[product_id] += qty
    result = []
    for line in doc.lines.all():
        used = min(line.qty, taken[line.product_id])
        taken[line.product_id] -= used
        result.append((line, line.qty - used))
    return result


def check_source(doc, doc_type, message):
    """Verifica documentul de baza al unui retur."""
    source = doc.source
    if source is None or source.doc_type != doc_type or source.status == Document.DRAFT:
        raise BusinessError(message)
    if source.partner_id != doc.partner_id:
        raise BusinessError("Partenerul trebuie să fie același ca în documentul de bază.")
    if doc.date < source.date:
        raise BusinessError("Data nu poate fi înaintea documentului de bază.")


def copy_document(doc, user=None):
    """O ciorna noua cu acelasi partener si aceleasi randuri, cu data de azi. Seriile si plata nu se copiaza."""
    handler = get_handler(doc.doc_type)
    if doc.is_auto:
        raise BusinessError("Documentele create automat nu se copiază.")
    if handler.needs_source:
        raise BusinessError("Acest document se creează doar pe baza altui document.")
    with transaction.atomic():
        copy = Document.objects.create(
            company=doc.company, doc_type=doc.doc_type, date=timezone.localdate(), partner=doc.partner, contract=doc.contract,
            warehouse=doc.warehouse, to_warehouse=doc.to_warehouse, money_account=doc.money_account,
            to_money_account=doc.to_money_account, category=doc.category, total=doc.total, vat_total=doc.vat_total,
            currency=doc.currency, amount_currency=doc.amount_currency, note=doc.note, seller=user or doc.seller,
            rate=doc.rate if doc.rate_manual else None, rate_manual=doc.rate_manual, rate_type=doc.rate_type,
            details={key: value for key, value in (doc.details or {}).items() if not key.startswith("original_")},
        )
        DocumentLine.objects.bulk_create(
            DocumentLine(document=copy, product=line.product, qty=line.qty, price=line.price, vat_rate=line.vat_rate,
                         amount=line.amount, vat_amount=line.vat_amount, role=line.role, discount=line.discount,
                         note=line.note, places=line.places, warranty_months=line.warranty_months, account=line.account)
            for line in doc.lines.all()
        )
        _audit(copy, "copy", user)
    return copy


def derive_document(doc, doc_type, user=None):
    """Creeaza o ciorna pe baza unui document inregistrat."""
    with transaction.atomic():
        current = _locked(doc)
        handler = get_handler(current.doc_type)
        if doc_type not in handler.derives:
            raise BusinessError("Acest document nu poate fi creat din documentul ales.")
        if current.status == Document.DRAFT:
            raise BusinessError("Documentul nu este înregistrat.")
        uses_lines = get_handler(doc_type).uses_lines
        lines = [(line, qty) for line, qty in handler.derive_lines(current, doc_type) if qty > 0] if uses_lines else []
        total = Decimal("0") if uses_lines else handler.derive_total(current, doc_type)
        if not lines and total <= 0:
            raise BusinessError("Nu a rămas nimic de preluat.")
        derived = Document.objects.create(
            company=current.company,
            doc_type=doc_type,
            date=timezone.localdate(),
            partner=current.partner,
            warehouse=current.warehouse,
            money_account=current.money_account,
            contract=current.contract,
            total=total,
            source=current,
            # Vanzatorul ramane acelasi pe tot drumul oferta -> cont -> factura.
            seller=current.seller,
            # Contul de plata e valabil 3 zile, ca pe forma tiparita; se poate schimba in document.
            due_date=timezone.localdate() + timedelta(days=3) if doc_type == "proforma" else None,
            # Returul la furnizor al unei intrari in valuta ramane in valuta si la cursul ei.
            **({"currency": current.currency, "rate": current.rate, "rate_manual": True, "rate_type": "manual"}
               if current.currency != "MDL" and doc_type in CURRENCY_TYPES else {}),
        )
        for line, qty in lines:
            new_line = DocumentLine.objects.create(
                document=derived, product=line.product, qty=qty, price=line.price, vat_rate=line.vat_rate,
                discount=line.discount, list_price=line.list_price, note=line.note, warranty_months=line.warranty_months,
            )
            # Seriile rezervate merg mai departe in factura, ca sa nu fie alese din nou.
            numbers = line.serial_numbers[: int(qty)] if line.product.tracks_serials and doc_type == "invoice" else []
            LineSerial.objects.bulk_create(LineSerial(line=new_line, number=number) for number in numbers)
        _audit(derived, "derive", user)
    return derived


def mark_paid(doc, user=None, parts=None):
    """Marcheaza factura ca platita si creeaza automat incasarile.

    parts = lista de (cont, suma) pentru plata mixta. Fara ea, totul merge in contul implicit.
    """
    with transaction.atomic():
        current = _locked(doc)
        if not get_handler(current.doc_type).payable:
            raise BusinessError("Acest document nu se poate marca plătit.")
        if current.status == Document.DRAFT:
            raise BusinessError("Documentul nu este înregistrat.")
        if current.paid:
            raise BusinessError("Documentul este deja plătit.")
        parts = parts or [(default_account(current.company), current.total)]
        if sum(amount for _account, amount in parts) != current.total:
            raise BusinessError("Suma plăților trebuie să fie egală cu totalul facturii.")
        payments = []
        for account, amount in parts:
            payment = Document.objects.create(
                company=current.company,
                doc_type="cash_in",
                date=current.date,
                partner=current.partner,
                money_account=account,
                contract=current.contract,
                total=amount,
                is_auto=True,
                source=current,
                note=f"Încasare automată pentru {current.number}",
            )
            payments.append(post_document(payment, user))
        current.paid = True
        current.save(update_fields=["paid"])
        _audit(current, "paid", user)
    doc.refresh_from_db()
    return payments[0]


def unmark_paid(doc, user=None):
    """Anuleaza plata si incasarile generate automat."""
    with transaction.atomic():
        current = _locked(doc)
        if not current.paid:
            raise BusinessError("Documentul nu este plătit.")
        current.paid = False
        current.save(update_fields=["paid"])
        for payment in current.derived.filter(is_auto=True, doc_type="cash_in"):
            unpost_document(payment, user, internal=True)
            payment.delete()
        _audit(current, "unpaid", user)
    doc.refresh_from_db()
    return doc
