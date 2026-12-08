"""Roluri si drepturi. Regulile se aplica aici, pe server; interfata doar ascunde ce nu e permis."""
from dataclasses import dataclass

from django.contrib.auth.models import Group
from rest_framework.permissions import SAFE_METHODS, BasePermission

from documents.registry import all_handlers

SALES_DOCUMENTS = ("offer", "proforma", "invoice", "reservation", "client_return", "cash_in")
WAREHOUSE_DOCUMENTS = ("receipt", "vendor_return", "transfer", "inventory", "assembly", "disassembly")
WORK_AREAS = ("products", "partners", "treasury", "efactura", "incoming", "sync1c")
# Operatorul lucreaza cu documentele de zi cu zi; inventarierea, asamblarea si mutarile de bani raman adminului.
OPERATOR_DOCUMENTS = (*SALES_DOCUMENTS, "receipt", "vendor_return", "transfer", "cash_out")


@dataclass(frozen=True)
class Role:
    title: str
    areas: tuple = ()
    documents: tuple | None = ()  # None inseamna toate tipurile.
    sees_all: bool = False
    scans: bool = False  # poate scana seriile documentelor trimise la depozit


ROLES = {
    "admin": Role("Administrator", (*WORK_AREAS, "admin"), None, True, True),
    # Operatorul creeaza si inregistreaza documente, dar nu lucreaza in trecut si nu ajunge la setari.
    "operator": Role("Operator", ("products", "partners", "efactura", "incoming"), OPERATOR_DOCUMENTS, False, True),
    # Depozitarul doar scaneaza seriile documentelor trimise la depozit; nu vede preturi, costuri sau solduri.
    "storekeeper": Role("Depozitar", (), (), False, True),
    "accountant": Role("Contabil", WORK_AREAS, None, True),
    "director": Role("Director", (), (), True),
    "seller": Role("Vânzător", ("partners",), SALES_DOCUMENTS),
    "warehouse": Role("Depozit", ("products", "incoming"), WAREHOUSE_DOCUMENTS),
}


# Rolurile care se mai pot atribui. Celelalte raman doar pentru conturile vechi care le au deja.
ASSIGNABLE = ("admin", "operator", "storekeeper")
# Rolurile ale caror drepturi le poate schimba administratorul din Administrare → Drepturi pe roluri.
EDITABLE = ("operator", "storekeeper")
ROLE_SETTING = "roles"
SCAN_TITLE = "Scanarea seriilor și inventarierea pe scaner"


def effective(code):
    """Rolul cu drepturile alese de administrator; fara alegere, cele din program."""
    base = ROLES[code]
    if code not in EDITABLE:
        return base
    from accounts.models import SecuritySetting

    custom = (SecuritySetting.get(ROLE_SETTING) or {}).get(code)
    if not custom:
        return base
    return Role(base.title, tuple(custom.get("areas", base.areas)), tuple(custom.get("documents", base.documents or ())),
                base.sees_all, bool(custom.get("scans", base.scans)))


def can_scan(user):
    role = role_of(user)
    return role is not None and role.scans


def role_code(user):
    """Rolul se citeste o data pe obiectul utilizatorului, nu la fiecare rand dintr-o lista."""
    if not user.is_authenticated:
        return None
    if "_dm_role" not in user.__dict__:
        names = user.groups.filter(name__in=ROLES).values_list("name", flat=True)
        user.__dict__["_dm_role"] = next(iter(names), "admin" if user.is_superuser else None)
    return user.__dict__["_dm_role"]


def role_of(user):
    code = role_code(user)
    return effective(code) if code else None


def assign_role(user, code):
    user.groups.remove(*user.groups.filter(name__in=ROLES))
    user.groups.add(Group.objects.get_or_create(name=code)[0])
    user.__dict__.pop("_dm_role", None)
    user.is_superuser = False
    user.is_staff = code == "admin"
    user.save(update_fields=["is_superuser", "is_staff"])


def can(user, area):
    role = role_of(user)
    return role is not None and area in role.areas


def can_view(user, area):
    role = role_of(user)
    return role is not None and (role.sees_all or area in role.areas)


def writable_documents(user):
    role = role_of(user)
    if role is None:
        return ()
    return tuple(handler.code for handler in all_handlers()) if role.documents is None else role.documents


def can_write_document(user, doc_type):
    return doc_type in writable_documents(user)


def access_of(user):
    role = role_of(user)
    return {
        "role": role_code(user),
        "role_title": role.title if role else "",
        "areas": list(role.areas) if role else [],
        "documents": list(writable_documents(user)),
        "sees_all": role.sees_all if role else False,
        "scans": role.scans if role else False,
    }


class HasRole(BasePermission):
    """Fara rol nu exista acces, chiar daca parola este corecta."""

    message = "Contul tău nu are un rol. Cere-i administratorului să ți-l atribuie."

    def has_permission(self, request, view):
        return role_of(request.user) is not None


def needs(area, read="view"):
    """read: "any" orice rol, "view" cine vede tot sau are domeniul, "write" doar cine are domeniul."""

    class AreaPermission(HasRole):
        message = "Rolul tău nu permite această operațiune."

        def has_permission(self, request, view):
            if role_of(request.user) is None:
                self.message = HasRole.message
                return False
            if request.method not in SAFE_METHODS or read == "write":
                return can(request.user, area)
            return read == "any" or can_view(request.user, area)

    return AreaPermission


AREA_TITLES = {
    "products": "Produse, prețuri și stocuri",
    "partners": "Agenți și contracte",
    "treasury": "Bani: casă, bancă și rapoarte financiare",
    "efactura": "e-Factura: facturi trimise",
    "incoming": "e-Factura: facturi primite",
    "sync1c": "Sincronizare 1C",
    "admin": "Administrare: utilizatori, setări, jurnale",
}
# Reguli care nu tin de un domeniu sau de un tip de document: (ce, {rol: cum}).
SPECIAL_RULES = (
    ("Documente cu altă dată decât azi", {"admin": "da", "operator": "nu"}),
    ("Anularea înregistrării", {"admin": "orice document", "operator": "doar ale lui, în aceeași zi"}),
    ("Înregistrarea mărfii cu serii fără scanare la depozit", {"admin": "da", "operator": "nu"}),
    ("Produse noi și redactarea lor de pe scaner", {"admin": "da", "operator": "da", "storekeeper": "fără prețuri și TVA"}),
    ("Pornirea unei inventarieri", {"admin": "da", "operator": "da"}),
    ("Închiderea, jurnalul și ștergerea inventarierii", {"admin": "da"}),
)


def rights():
    """Tabelul de drepturi al rolurilor care se pot atribui. Operatorul si depozitarul se pot schimba; administratorul nu."""
    codes = list(ASSIGNABLE)
    roles = {code: effective(code) for code in codes}

    def row(title, values, kind="rule", key=""):
        return {"title": title, "kind": kind, "key": key, "values": {code: values.get(code, "—") for code in codes}}

    def level(role, allowed):
        return "lucrează" if allowed else "doar vede" if role.sees_all else "—"

    areas = [
        # Administrarea ramane doar a administratorului: randul se arata, dar nu se poate bifa.
        row(title, {code: level(roles[code], area in roles[code].areas) for code in codes}, "area" if area in WORK_AREAS else "rule", area)
        for area, title in AREA_TITLES.items()
    ]
    documents = [
        row(handler.title, {
            code: level(roles[code], roles[code].documents is None or handler.code in roles[code].documents) for code in codes
        }, "document", handler.code)
        for handler in all_handlers()
    ]
    scans = row(SCAN_TITLE, {code: "lucrează" if roles[code].scans else "—" for code in codes}, "scan", "scans")
    return {
        "roles": [{"code": code, "title": ROLES[code].title, "editable": code in EDITABLE} for code in codes],
        "groups": [
            {"title": "Domenii", "rows": areas},
            {"title": "Documente", "rows": documents},
            {"title": "Depozit", "rows": [scans]},
            {"title": "Reguli fixe", "rows": [row(title, values) for title, values in SPECIAL_RULES]},
        ],
    }


def set_right(code, kind, key, on):
    """Da sau ia un drept unui rol care se poate schimba. Intoarce (ce, vechi, nou) pentru jurnal, sau None daca nu s-a schimbat nimic."""
    from accounts.models import SecuritySetting
    from core.exceptions import BusinessError

    if code not in EDITABLE:
        raise BusinessError("Drepturile administratorului nu se schimbă.")
    role = effective(code)
    areas, documents, scans = list(role.areas), list(role.documents or ()), role.scans
    if kind == "area" and key in WORK_AREAS:
        title, before = AREA_TITLES[key], key in areas
        areas = [area for area in WORK_AREAS if (area in areas and area != key) or (area == key and on)]
    elif kind == "document" and key in {handler.code for handler in all_handlers()}:
        title, before = next(handler.title for handler in all_handlers() if handler.code == key), key in documents
        kept = {code for code in documents if code != key} | ({key} if on else set())
        documents = [handler.code for handler in all_handlers() if handler.code in kept]
    elif kind == "scan":
        title, before, scans = SCAN_TITLE, scans, bool(on)
    else:
        raise BusinessError("Drept necunoscut.")
    if before == bool(on):
        return None
    stored = dict(SecuritySetting.get(ROLE_SETTING) or {})
    stored[code] = {"areas": areas, "documents": documents, "scans": scans}
    SecuritySetting.put(ROLE_SETTING, stored)
    return f"{ROLES[code].title}: {title}", "da" if before else "nu", "da" if on else "nu"
