"""Numerotarea documentelor: prefixul si urmatorul numar pe fiecare tip, alese de administrator."""
import re

from accounts.audit import record
from core.exceptions import BusinessError

from .models import Document, Sequence
from .registry import all_handlers, get_handler

PREFIX = re.compile(r"^[A-Za-z0-9]{1,6}$")


def prefix_of(sequence, handler):
    return sequence.prefix or handler.prefix


def _highest(company, doc_type, prefix):
    """Cel mai mare numar deja dat cu acest prefix, ca urmatorul sa nu repete unul existent."""
    start, top = f"{prefix}-", 0
    numbers = Document.objects.filter(company=company, doc_type=doc_type, number__startswith=start).values_list("number", flat=True)
    for number in numbers:
        tail = number[len(start):]
        if tail.isdigit():
            top = max(top, int(tail))
    return top


def rows(company):
    known = {sequence.doc_type: sequence for sequence in Sequence.objects.filter(company=company)}
    result = []
    for handler in all_handlers():
        sequence = known.get(handler.code)
        prefix = prefix_of(sequence, handler) if sequence else handler.prefix
        last = sequence.last if sequence else 0
        result.append({
            "doc_type": handler.code, "title": handler.title, "prefix": prefix, "default_prefix": handler.prefix,
            "last": last, "next": last + 1, "example": f"{prefix}-{last + 1:06d}",
        })
    return result


def change(company, doc_type, prefix=None, next_number=None):
    handler = get_handler(doc_type)
    sequence, _ = Sequence.objects.get_or_create(company=company, doc_type=doc_type)
    before = f"{prefix_of(sequence, handler)}-{sequence.last + 1:06d}"
    if prefix is not None:
        prefix = str(prefix).strip().upper()
        if not PREFIX.match(prefix):
            raise BusinessError("Prefixul are între 1 și 6 litere sau cifre, fără spații.")
        sequence.prefix = "" if prefix == handler.prefix else prefix
    if next_number is not None:
        try:
            wanted = int(next_number)
        except (TypeError, ValueError):
            raise BusinessError("Următorul număr este un număr întreg.") from None
        if wanted < 1:
            raise BusinessError("Următorul număr începe de la 1.")
        sequence.last = wanted - 1
    top = _highest(company, doc_type, prefix_of(sequence, handler))
    if sequence.last < top:
        raise BusinessError(f"Există deja documentul {prefix_of(sequence, handler)}-{top:06d}. Următorul număr este cel puțin {top + 1}.")
    sequence.save()
    after = f"{prefix_of(sequence, handler)}-{sequence.last + 1:06d}"
    if after != before:
        record("update", "Numerotarea documentelor", "", handler.title, {"următorul număr": [before, after]})
    return sequence
