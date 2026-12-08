"""Suma in litere, pentru documente tiparite."""
from decimal import ROUND_HALF_UP, Decimal

RO_MALE = ["", "unu", "doi", "trei", "patru", "cinci", "șase", "șapte", "opt", "nouă"]
RO_FEMALE = ["", "una", "două", "trei", "patru", "cinci", "șase", "șapte", "opt", "nouă"]
RO_TEENS = [
    "zece", "unsprezece", "doisprezece", "treisprezece", "paisprezece", "cincisprezece",
    "șaisprezece", "șaptesprezece", "optsprezece", "nouăsprezece",
]
RO_TENS = ["", "", "douăzeci", "treizeci", "patruzeci", "cincizeci", "șaizeci", "șaptezeci", "optzeci", "nouăzeci"]


def _ro_small(n, female):
    units = RO_FEMALE if female else RO_MALE
    parts = []
    hundreds, rest = divmod(n, 100)
    if hundreds == 1:
        parts.append("o sută")
    elif hundreds == 2:
        parts.append("două sute")
    elif hundreds:
        parts.append(f"{RO_MALE[hundreds]} sute")
    if 10 <= rest < 20:
        parts.append("douăsprezece" if rest == 12 and female else RO_TEENS[rest - 10])
    elif rest >= 20:
        tens, unit = divmod(rest, 10)
        parts.append(f"{RO_TENS[tens]} și {units[unit]}" if unit else RO_TENS[tens])
    elif rest:
        parts.append(units[rest])
    return " ".join(parts)


def _ro_de(n):
    rest = n % 100
    return " de" if rest == 0 or rest >= 20 else ""


def _ro_group(n, one, many):
    if n == 1:
        return one
    return f"{_ro_small(n, True)}{_ro_de(n)} {many}"


def _ro_number(n):
    millions, rest = divmod(n, 1_000_000)
    thousands, small = divmod(rest, 1000)
    parts = []
    if millions:
        parts.append(_ro_group(millions, "un milion", "milioane"))
    if thousands:
        parts.append(_ro_group(thousands, "o mie", "mii"))
    if small:
        parts.append(_ro_small(small, False))
    return " ".join(parts)


def _ro(n):
    if n == 0:
        return "zero lei"
    if n == 1:
        return "un leu"
    return f"{_ro_number(n)}{_ro_de(n)} lei"


RU_MALE = ["", "один", "два", "три", "четыре", "пять", "шесть", "семь", "восемь", "девять"]
RU_FEMALE = ["", "одна", "две", "три", "четыре", "пять", "шесть", "семь", "восемь", "девять"]
RU_TEENS = [
    "десять", "одиннадцать", "двенадцать", "тринадцать", "четырнадцать", "пятнадцать",
    "шестнадцать", "семнадцать", "восемнадцать", "девятнадцать",
]
RU_TENS = ["", "", "двадцать", "тридцать", "сорок", "пятьдесят", "шестьдесят", "семьдесят", "восемьдесят", "девяносто"]
RU_HUNDREDS = ["", "сто", "двести", "триста", "четыреста", "пятьсот", "шестьсот", "семьсот", "восемьсот", "девятьсот"]


def _ru_form(n, one, few, many):
    if 11 <= n % 100 <= 14:
        return many
    unit = n % 10
    if unit == 1:
        return one
    return few if 2 <= unit <= 4 else many


def _ru_small(n, female):
    units = RU_FEMALE if female else RU_MALE
    hundreds, rest = divmod(n, 100)
    parts = [RU_HUNDREDS[hundreds]] if hundreds else []
    if 10 <= rest < 20:
        parts.append(RU_TEENS[rest - 10])
    else:
        tens, unit = divmod(rest, 10)
        if tens:
            parts.append(RU_TENS[tens])
        if unit:
            parts.append(units[unit])
    return " ".join(parts)


def _ru(n):
    if n == 0:
        return "ноль леев"
    millions, rest = divmod(n, 1_000_000)
    thousands, small = divmod(rest, 1000)
    parts = []
    if millions:
        parts.append(f"{_ru_small(millions, False)} {_ru_form(millions, 'миллион', 'миллиона', 'миллионов')}")
    if thousands:
        parts.append(f"{_ru_small(thousands, True)} {_ru_form(thousands, 'тысяча', 'тысячи', 'тысяч')}")
    if small:
        parts.append(_ru_small(small, False))
    return f"{' '.join(parts)} {_ru_form(n, 'лей', 'лея', 'леев')}"


EN_UNITS = [
    "", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve",
    "thirteen", "fourteen", "fifteen", "sixteen", "seventeen", "eighteen", "nineteen",
]
EN_TENS = ["", "", "twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety"]


def _en_small(n):
    hundreds, rest = divmod(n, 100)
    parts = [f"{EN_UNITS[hundreds]} hundred"] if hundreds else []
    if rest >= 20:
        tens, unit = divmod(rest, 10)
        parts.append(f"{EN_TENS[tens]}-{EN_UNITS[unit]}" if unit else EN_TENS[tens])
    elif rest:
        parts.append(EN_UNITS[rest])
    return " ".join(parts)


def _en(n):
    if n == 0:
        return "zero lei"
    millions, rest = divmod(n, 1_000_000)
    thousands, small = divmod(rest, 1000)
    parts = []
    if millions:
        parts.append(f"{_en_small(millions)} million")
    if thousands:
        parts.append(f"{_en_small(thousands)} thousand")
    if small:
        parts.append(_en_small(small))
    return f"{' '.join(parts)} {'leu' if n == 1 else 'lei'}"


BUILDERS = {"ro": (_ro, "bani"), "ru": (_ru, "бань"), "en": (_en, "bani")}


def amount_in_words(value, lang):
    cents = int(abs(Decimal(value)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP) * 100)
    whole, rest = divmod(cents, 100)
    build, coin = BUILDERS[lang]
    text = build(whole)
    return f"{text[0].upper()}{text[1:]} {rest:02d} {coin}"
