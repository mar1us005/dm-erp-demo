"""Registrul tipurilor de documente.

Un modul nou adauga un tip de document scriind un handler si inregistrandu-l
in AppConfig.ready(). Nucleul se ocupa de stari, numerotare, perioada si audit.
"""
from core.exceptions import BusinessError

# Rolul documentului in refacerea cronologica a stocului.
IN = "in"
OUT = "out"
TRANSFER = "transfer"
RETURN_IN = "return_in"
RETURN_OUT = "return_out"
INVENTORY = "inventory"
ASSEMBLY = "assembly"  # consuma componente si produce un produs nou (sau invers)
REVALUE = "revalue"  # muta marfa (seriile alese) intr-un lot nou, cu alt cost; cantitatea nu se schimba


class DocumentHandler:
    code = ""
    title = ""
    new_title = ""       # textul din meniu pentru document nou
    prefix = ""
    uses_lines = True    # totalul se calculeaza din linii
    uses_money = False   # documentul are cont de bani
    allows_zero_qty = False  # linia poate avea cantitate zero
    stock_role = None    # IN, OUT, TRANSFER, RETURN_IN, RETURN_OUT
    payable = False      # poate fi marcat ca platit
    needs_source = False # se creeaza doar dintr-un alt document
    derives = ()         # tipuri care se pot crea pe baza acestui document

    def derive_lines(self, doc, doc_type):
        """Liniile si cantitatile copiate intr-un document derivat."""
        return [(line, line.qty) for line in doc.lines.all()]

    def derive_total(self, doc, doc_type):
        """Suma preluata intr-un document derivat fara linii."""
        return doc.total

    def prepare(self, doc):
        """Completeaza randurile inainte de calculul totalurilor (de exemplu costul seriilor)."""

    def validate(self, doc):
        """Refuza documentul cu BusinessError. Nu scrie nimic."""

    def post(self, doc):
        """Scrie miscarile in registre."""

    def unpost(self, doc):
        """Sterge miscarile si reface registrele."""


_handlers = {}
_unpost_guards = []


def register_unpost_guard(guard):
    """Un modul poate refuza anularea unui document, fara ca nucleul sa-l cunoasca."""
    if guard not in _unpost_guards:
        _unpost_guards.append(guard)


def unpost_guards():
    return list(_unpost_guards)


def register(handler_class):
    handler = handler_class()
    _handlers[handler.code] = handler
    return handler_class


def get_handler(code):
    try:
        return _handlers[code]
    except KeyError:
        raise BusinessError(f"Tip de document necunoscut: {code}") from None


def all_handlers():
    return list(_handlers.values())


def stock_roles():
    return {h.code: h.stock_role for h in _handlers.values() if h.stock_role}
