"""Regulile seriilor, aceleasi peste tot in DM: la intrari, la vanzari, la scanarea din depozit si la inventariere."""


def clean(value):
    """Seria asa cum se tine in evidenta: fara niciun spatiu si cu litere mari. „ sn 12-ab ” -> „SN12-AB”.
    Asa aceeasi serie scrisa sau scanata diferit ramane o singura serie."""
    return "".join(str(value if value is not None else "").split()).upper()


def same_style(first, number):
    """Doua serii au aceeasi forma cand au aceeasi lungime si semnele (liniuta, punct, bara) in aceleasi locuri.
    Literele si cifrele se pot amesteca oricum: „5CD123X7” si „5CD12AB3” sunt la fel."""
    def shape(value):
        return "".join("x" if ch.isalnum() else ch for ch in clean(value))

    return shape(first) == shape(number)
