"""Sincronizarea nomenclatorului cu 1C dintr-un singur buton, din lista de produse.

Ordinea conteaza:
1. Citim din 1C si gasim diferentele (produs nou in 1C, aceeasi denumire, denumire schimbata).
2. Trimitem ce s-a schimbat in aplicatie, fara produsele cu diferente nerezolvate si fara exceptii.
3. Citim soldurile contabile (contul 217) pentru coloana 1C.
Documentele nu pleaca de aici; ele au butonul lor in fereastra 1C.
"""
from decimal import Decimal

from django.db import transaction
from django.utils import timezone

from accounts.models import SecuritySetting
from catalog.models import Product
from catalog.services import excluded_product_ids, next_code

from . import services
from .models import ExchangeItem, OneCBalance, OneCPartnerBalance, SyncConflict
from .onec import CodeTaken

AUTO_NEW = "onec_auto_new"


def auto_new():
    return bool(SecuritySetting.get(AUTO_NEW, True))


def _same(dm_name, onec_name):
    return services._ansi(dm_name or "").strip() == (onec_name or "").strip()


def _links(company):
    """cod 1C -> legatura, pentru produsele deja legate."""
    rows = ExchangeItem.objects.filter(company=company, kind="product").exclude(code_1c="")
    return {item.code_1c: item for item in rows}


def _ignored(company):
    return set(SyncConflict.objects.filter(company=company, kind=SyncConflict.NEW_IN_1C, choice="ignore").values_list("code_1c", flat=True))


def _conflict(company, kind, row=None, product=None, code=""):
    return SyncConflict.objects.create(
        company=company, kind=kind, product=product,
        code_1c=(row or {}).get("code", code)[:50], name_1c=(row or {}).get("name", "")[:250],
        data={key: str(value) for key, value in (row or {}).items()},
    )


def link(company, product, code, payload_hash=None):
    """Leaga produsul de codul din 1C, fara sa-l mai trimita."""
    item, _ = ExchangeItem.objects.get_or_create(company=company, kind="product", object_id=product.pk)
    item.code_1c = code[:50]
    item.label = str(product)[:250]
    item.state = ExchangeItem.CONFIRMED
    item.message = ""
    item.version += 1
    item.payload_hash = payload_hash or services._hash(services._product(product))
    item.save()


def create_from_1c(company, row):
    from .direct import _product_defaults

    product, _ = Product.objects.get_or_create(code=row["code"][:30], defaults=_product_defaults(row))
    link(company, product, row["code"])
    return product


def is_separator(name):
    """Randurile de tip „-------” din 1C despart listele, nu sunt parteneri."""
    return not any(char.isalnum() for char in name or "")


def _import_groups(model, rows):
    """Dosarele din 1C devin grupe; o grupa deja adusa nu se mai schimba (poate fi redenumita in aplicatie)."""
    known = {group.code_1c: group for group in model.objects.exclude(code_1c="")}
    synced = {"in_1c": True} if hasattr(model, "onec_dirty") else {}
    for row in rows:
        if row["code"] and row["code"] not in known:
            group = model.objects.create(name=(row["name"] or row["code"])[:100], code_1c=row["code"][:50], **synced)
            if synced:
                # Vine din 1C, deci e deja la zi acolo.
                model.objects.filter(pk=group.pk).update(onec_dirty=False)
                group.onec_dirty = False
            known[row["code"]] = group
    for row in rows:
        group, parent = known.get(row["code"]), known.get(row.get("parent") or "")
        if group and parent and group.parent_id is None and parent.pk != group.pk:
            group.parent = parent
            group.save(update_fields=["parent"])
    return known


def _place(company, kind, model, rows, groups):
    """Pune in grupa din 1C doar elementele care inca nu au grupa: o mutare facuta in aplicatie ramane."""
    codes = {row["code"]: groups[row["group"]] for row in rows if row.get("group") in groups}
    if not codes:
        return
    links = ExchangeItem.objects.filter(company=company, kind=kind, code_1c__in=list(codes))
    for item in links:
        model.objects.filter(pk=item.object_id, group__isnull=True).update(group=codes[item.code_1c])


def _synced_parent(group, groups):
    """Cel mai apropiat dosar sincronizat de deasupra (inclusiv grupa insasi)."""
    seen = set()
    while group is not None and group.pk not in seen:
        seen.add(group.pk)
        if group.in_1c and group.code_1c:
            return group
        group = groups.get(group.parent_id)
    return None


def _push_groups(connector, result):
    """Dosarele noi, redenumite sau mutate in DM pleaca in 1C; parintii inaintea copiilor."""
    from catalog.models import ProductGroup

    if getattr(connector, "save_group", None) is None:
        return
    groups = {group.pk: group for group in ProductGroup.objects.all()}
    pending = [group for group in groups.values() if group.in_1c and (group.onec_dirty or not group.code_1c)]

    def depth(group):
        level, node, seen = 0, group, set()
        while node.parent_id and node.parent_id in groups and node.pk not in seen:
            seen.add(node.pk)
            level, node = level + 1, groups[node.parent_id]
        return level

    for group in sorted(pending, key=depth):
        parent = _synced_parent(groups.get(group.parent_id), groups)
        data = {"name": services._ansi(group.name), "parent": parent.code_1c if parent else ""}
        if not group.code_1c:
            # Dosarul nou ia urmatorul cod liber din serie, ca sa nu-l ocupe pe al unui produs nou din DM.
            data["code"] = next_code()
        try:
            code = connector.save_group(group.code_1c, data)
        except Exception as error:  # Un dosar refuzat nu le opreste pe celelalte.
            result["errors"].append({"label": f"Grupa {group.name}", "message": str(error)})
            continue
        ProductGroup.objects.filter(pk=group.pk).update(code_1c=str(code)[:50], onec_dirty=False)
        group.code_1c, group.onec_dirty = str(code)[:50], False
        result["groups_sent"] = result.get("groups_sent", 0) + 1


def _move_products(company, connector, product_rows, result):
    """Produsul sta in 1C in cel mai apropiat dosar sincronizat al grupei lui din DM.

    Fara niciun dosar sincronizat deasupra, produsul ramane unde este in 1C.
    """
    from catalog.models import ProductGroup

    if getattr(connector, "move_product", None) is None:
        return
    groups = {group.pk: group for group in ProductGroup.objects.all()}
    where = {row["code"]: row.get("group") or "" for row in product_rows}
    codes = dict(ExchangeItem.objects.filter(company=company, kind="product").exclude(code_1c="").values_list("object_id", "code_1c"))
    skip = excluded_product_ids()
    for product in Product.objects.filter(group__isnull=False, pk__in=list(codes)).exclude(pk__in=skip).only("id", "group_id"):
        target = _synced_parent(groups.get(product.group_id), groups)
        code = codes[product.pk]
        if target is None or where.get(code, "") == target.code_1c:
            continue
        try:
            connector.move_product(code, target.code_1c)
        except Exception as error:
            result["errors"].append({"label": f"Produsul {code}", "message": f"Nu s-a mutat în dosarul 1C: {error}"})
            continue
        result["products_moved"] = result.get("products_moved", 0) + 1


def _hide_separators():
    from django.db.models import Exists, OuterRef

    from documents.models import Document
    from partners.models import Partner

    used = Document.objects.filter(partner=OuterRef("pk"))
    for partner in Partner.objects.filter(disabled=False).annotate(used=Exists(used)).filter(used=False):
        if is_separator(partner.name):
            partner.disabled = True
            partner.save(update_fields=["disabled"])


def _folders(connector, name, result):
    """Grupele sunt doar ordine in lista: daca 1C nu le da, sincronizarea merge mai departe fara ele."""
    reader = getattr(connector, name, None)
    if reader is None:
        return []
    try:
        return reader()
    except Exception as error:
        result["errors"].append({"label": "Grupele din 1C", "message": f"Nu s-au putut citi: {error}"})
        return []


def _import_banks(connector, result):
    """Bancile din 1C, ca partenerul sa aleaga banca dintr-o lista, ca in 1C."""
    from partners.models import Bank

    for row in _folders(connector, "banks", result):
        if row.get("code"):
            Bank.objects.update_or_create(code_1c=row["code"][:10], defaults={
                "name": (row.get("name") or row["code"])[:100], "bic": (row.get("bic") or "")[:12],
                "swift": (row.get("swift") or "")[:15], "address": (row.get("address") or "")[:100],
                "corr_account": (row.get("corr_account") or "")[:15],
                "branch": (row.get("branch") or "")[:12], "acc": (row.get("acc") or "")[:15],
            })


FILLED = (("address", "address"), ("postal_address", "postal_address"), ("phone", "phones"), ("city", "city"))


def fill_partner(company, partner, row):
    """Completeaza din 1C doar campurile goale din DM; ce a scris operatorul ramane.

    Daca partenerul nu fusese schimbat in DM, amprenta se actualizeaza: datele venite din 1C nu pleaca inapoi.
    """
    from partners.models import Bank, BankAccount

    item = ExchangeItem.objects.filter(company=company, kind="partner", object_id=partner.pk).first()
    before = services._hash(services._partner(partner))
    untouched = item is not None and item.state == ExchangeItem.CONFIRMED and item.payload_hash == before
    changed = []
    for field, key in FILLED:
        value = (row.get(key) or "").strip()
        if value and not getattr(partner, field):
            setattr(partner, field, value[:partner._meta.get_field(field).max_length])
            changed.append(field)
    if row.get("non_resident") and not partner.non_resident:
        partner.non_resident = True
        changed.append("non_resident")
    if row.get("kind") == "person" and partner.kind != "person" and untouched:
        partner.kind = "person"
        changed.append("kind")
    accounts = [a for a in row.get("accounts") or [] if (a.get("account") or "").strip()]
    if accounts and not partner.accounts.exists():
        banks = {bank.code_1c: bank for bank in Bank.objects.exclude(code_1c="")}
        if not any(a.get("main") for a in accounts):
            accounts[0] = {**accounts[0], "main": True}
        for data in accounts:
            BankAccount.objects.create(
                partner=partner, name=(data.get("name") or partner.name)[:50], account=data["account"].replace(" ", "")[:34],
                account2=(data.get("account2") or "")[:34], bank=banks.get(data.get("bank") or ""), main=bool(data.get("main")),
                code_1c=(data.get("code") or "")[:5],
            )
        main = partner.accounts.filter(main=True).first()
        partner.iban = main.account if main else partner.iban
        changed.append("iban")
    if changed:
        partner.save(update_fields=list(dict.fromkeys(changed)))
        if untouched:
            item.payload_hash = services._hash(services._partner(partner))
            item.save(update_fields=["payload_hash"])
    return changed


def _read_partner_balances(connector, result):
    reader = getattr(connector, "partner_balances", None)
    if reader is None:
        return
    now = timezone.now()
    rows = [
        OneCPartnerBalance(
            code=row["code"][:50], receivable=Decimal(str(row["receivable"] or 0)), payable=Decimal(str(row["payable"] or 0)), read_at=now,
        )
        for row in reader()
    ]
    with transaction.atomic():
        OneCPartnerBalance.objects.all().delete()
        OneCPartnerBalance.objects.bulk_create(rows)
    result["partner_balances"] = len(rows)


def _read_products(company, connector, result):
    links = _links(company)
    linked_ids = {item.object_id for item in links.values()}
    kept = set(SyncConflict.objects.filter(company=company, choice="keep_dm").values_list("product_id", "name_1c"))
    ignored = _ignored(company)
    take_new = auto_new()
    names = {}
    for product in Product.objects.exclude(pk__in=linked_ids).only("id", "name"):
        names.setdefault(services._ansi(product.name).strip().casefold(), product)
    rows = connector.products()
    for row in rows:
        result["products_read"] += 1
        item = links.get(row["code"])
        if item:
            product = Product.objects.filter(pk=item.object_id).first()
            # Doar daca produsul n-a fost atins in aplicatie de la ultima sincronizare:
            # altfel aplicatia castiga si numele pleaca in 1C.
            untouched = product and item.state == ExchangeItem.CONFIRMED and item.payload_hash == services._hash(services._product(product))
            if untouched and row["name"] and not _same(product.name, row["name"]) and (product.pk, row["name"][:250]) not in kept:
                _conflict(company, SyncConflict.NAME_CHANGED, row, product)
            continue
        if row["code"] in ignored:
            continue
        twin = names.get((row["name"] or "").strip().casefold())
        if twin:
            _conflict(company, SyncConflict.SAME_NAME, row, twin)
        elif take_new:
            create_from_1c(company, row)
            result["new_products"] += 1
        else:
            _conflict(company, SyncConflict.NEW_IN_1C, row)
    return rows


def check_catalog(company, connector):
    """Doar citeste 1C si numara ce e nou acolo fata de DM. Nu scrie nimic, nici in DM, nici in 1C."""
    from .direct import _linked_object

    links = _links(company)
    ignored = _ignored(company)
    kept = set(SyncConflict.objects.filter(company=company, choice="keep_dm").values_list("product_id", "name_1c"))
    products = {product.pk: product for product in Product.objects.filter(pk__in=[item.object_id for item in links.values()])}
    result = {"new_products": 0, "names_changed": 0, "new_partners": 0}
    for row in connector.products():
        item = links.get(row["code"])
        if item is None:
            result["new_products"] += row["code"] not in ignored
            continue
        product = products.get(item.object_id)
        untouched = product and item.state == ExchangeItem.CONFIRMED and item.payload_hash == services._hash(services._product(product))
        if untouched and row["name"] and not _same(product.name, row["name"]) and (product.pk, row["name"][:250]) not in kept:
            result["names_changed"] += 1
    for row in connector.partners():
        if not is_separator(row["name"]) and not _linked_object(company, "partner", row["code"]):
            result["new_partners"] += 1
    return result


def _send(company, connector, result):
    services.queue_references(company)
    blocked = set(SyncConflict.objects.filter(company=company, resolved=False).exclude(product=None).values_list("product_id", flat=True))
    skip = blocked | excluded_product_ids()
    from partners.models import Partner

    from .direct import _done, _fail, _partner_data, _product_data

    for kind, model, build, save in (
        ("partner", Partner, _partner_data, connector.save_partner),
        ("product", Product, _product_data, connector.save_product),
    ):
        items = ExchangeItem.objects.filter(company=company, kind=kind, state__in=(ExchangeItem.PENDING, ExchangeItem.ERROR))
        for item in items.order_by("id"):
            if kind == "product" and item.object_id in skip:
                continue
            obj = model.objects.filter(pk=item.object_id).first()
            if obj is None:
                continue
            try:
                code = save(item.code_1c, build(obj))
            except CodeTaken as error:
                _fail(item, error, result)
                _conflict(company, SyncConflict.CODE_TAKEN, product=obj, code=error.code)
                continue
            except Exception as error:  # Un element refuzat nu le opreste pe celelalte.
                _fail(item, error, result)
                continue
            payload = services._product(obj) if kind == "product" else services._partner(obj)
            _done(item, code, services._hash(payload))
            result[f"{kind}s_sent"] += 1


def _read_balances(connector, result):
    reader = getattr(connector, "balances", None)
    if reader is None:
        return
    now = timezone.now()
    rows = [
        OneCBalance(code=row["code"][:50], qty=Decimal(str(row["qty"] or 0)), amount=Decimal(str(row["amount"] or 0)), read_at=now)
        for row in reader()
    ]
    with transaction.atomic():
        OneCBalance.objects.all().delete()
        OneCBalance.objects.bulk_create(rows)
    result["balances"] = len(rows)


def send_catalog(company, connector):
    """Trimite in 1C doar ce s-a schimbat in DM: grupe, parteneri si produse. Nu citeste nomenclatorul din 1C.

    Diferentele deschise raman cum sunt, iar produsele lor nu pleaca. Mutarea produselor intre dosarele din 1C
    ramane la sincronizarea completa, care stie unde sta fiecare produs acolo.
    """
    result = {"products_sent": 0, "partners_sent": 0, "errors": []}
    _push_groups(connector, result)
    _send(company, connector, result)
    result["conflicts"] = SyncConflict.objects.filter(company=company, resolved=False).count()
    return result


def sync_catalog(company, connector):
    from catalog.models import ProductGroup, Warehouse
    from partners.models import Partner, PartnerGroup

    from .direct import _import_lists, _import_partner, _item, _link, _linked_object

    result = {
        "products_read": 0, "new_products": 0, "products_sent": 0, "partners_sent": 0,
        "balances": 0, "partner_balances": 0, "conflicts": 0, "errors": [],
    }
    with transaction.atomic():
        SyncConflict.objects.filter(company=company, resolved=False).delete()
        _import_lists(connector)
        for row in connector.warehouses():
            if not _linked_object(company, "warehouse", row["code"]):
                warehouse, _ = Warehouse.objects.get_or_create(company=company, name=row["name"][:100])
                _link(company, "warehouse", warehouse, row["code"])
        product_groups = _import_groups(ProductGroup, _folders(connector, "product_groups", result))
        partner_groups = _import_groups(PartnerGroup, _folders(connector, "partner_groups", result))
        product_rows = _read_products(company, connector, result)
        _import_banks(connector, result)
        partner_rows = [row for row in connector.partners() if not is_separator(row["name"])]
        for row in partner_rows:
            if not _linked_object(company, "partner", row["code"]):
                partner, _ = _import_partner(company, row)
                if _item(company, "partner", partner.pk) is None:
                    _link(company, "partner", partner, row["code"])
        _place(company, "product", Product, product_rows, product_groups)
        _place(company, "partner", Partner, partner_rows, partner_groups)
        for row in partner_rows:
            partner = Partner.objects.filter(pk=_linked_object(company, "partner", row["code"])).first()
            if partner is not None:
                fill_partner(company, partner, row)
        _hide_separators()
    _push_groups(connector, result)
    _send(company, connector, result)
    _move_products(company, connector, product_rows, result)
    _read_balances(connector, result)
    try:
        _read_partner_balances(connector, result)
    except Exception as error:  # Datoriile sunt doar informative: o eroare aici nu opreste sincronizarea.
        result["errors"].append({"label": "Datoriile partenerilor", "message": f"Nu s-au putut citi din 1C: {error}"})
    result["conflicts"] = SyncConflict.objects.filter(company=company, resolved=False).count()
    return result


def resolve(conflict, choice):
    """Alegerea operatorului pentru o diferenta. Intoarce produsul atins, daca e cazul."""
    company, product = conflict.company, conflict.product
    allowed = {
        SyncConflict.NAME_CHANGED: ("take_1c", "keep_dm"),
        SyncConflict.NEW_IN_1C: ("import", "ignore"),
        SyncConflict.SAME_NAME: ("link", "separate"),
        SyncConflict.CODE_TAKEN: ("new_code", "link"),
    }[conflict.kind]
    if choice not in allowed:
        from core.exceptions import BusinessError

        raise BusinessError("Alegere necunoscută.")
    with transaction.atomic():
        if choice == "take_1c":
            product.name = conflict.name_1c
            product.save(update_fields=["name"])
            link(company, product, conflict.code_1c)
        elif choice == "keep_dm":
            ExchangeItem.objects.filter(company=company, kind="product", object_id=product.pk).update(state=ExchangeItem.PENDING)
        elif choice in ("import", "separate"):
            product = create_from_1c(company, conflict.data)
        elif choice == "link":
            code_free = not Product.objects.filter(code=conflict.code_1c).exclude(pk=product.pk).exists()
            if conflict.kind == SyncConflict.SAME_NAME and code_free:
                product.code = conflict.code_1c[:30]
                product.save(update_fields=["code"])
            link(company, product, conflict.code_1c)
        elif choice == "new_code":
            product.code = next_code()
            product.save(update_fields=["code"])
            items = ExchangeItem.objects.filter(company=company, kind="product", object_id=product.pk)
            items.update(state=ExchangeItem.PENDING, message="")
        conflict.resolved, conflict.choice = True, choice
        conflict.save(update_fields=["resolved", "choice"])
    return product
