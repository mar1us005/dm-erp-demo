"""Numele agentului scris ca in nomenclatorul nostru.

In nomenclator trei sferturi din agenti sunt cu majuscule, fara ghilimele, cu forma juridica la sfarsit si fara puncte:
„BETA GRUP SRL”. Furnizorii si SFS scriu „S.C. "Beta Grup" S.R.L.” sau forma juridica in cuvinte. Formele care
la noi stau in fata numelui (ICS, BC, ONG) raman in fata.
"""
import re

QUOTES = "\"'„”“«»‘’`"
# Forma juridica scrisa in cuvinte -> prescurtarea ei.
WORDS = (
    (r"societatea\s+cu\s+r[ăa]spundere\s+limitat[ăa]", "SRL"),
    (r"societatea\s+pe\s+ac[țtţ]iuni", "SA"),
    (r"[îi]ntreprinderea?\s+individual[ăa]", "II"),
    (r"[îi]ntreprindere\s+cu\s+capital\s+str[ăa]in", "ICS"),
    (r"gospod[ăa]ri[ae]\s+[țtţ][ăa]r[ăa]neasc[ăa]", "GT"),
    (r"asocia[țtţ]i[ae]\s+ob[șsş]teasc[ăa]", "AO"),
)
# Prescurtarile cu sau fara puncte. Cele din LAST se pun la sfarsit; cele din FIRST raman in fata numelui.
LAST = ("SRL", "SA", "II", "GT")
FIRST = ("ICS", "IM", "BC", "ONG", "AO", "IP", "SC")
DOTTED = re.compile(r"(?<![\w.])((?:[A-ZÎȘȚ]\.){1,3}[A-ZÎȘȚ]\.?)(?![\w])")
PLAIN = {"Î": "I", "Ș": "S", "Ş": "S", "Ț": "T", "Ţ": "T"}


def _short(text):
    letters = "".join(PLAIN.get(ch, ch) for ch in text.upper() if ch.isalpha())
    return letters


def styled_name(raw):
    """„S.C. "Beta Grup" S.R.L.” -> „BETA GRUP SRL”. Numele fara forma juridica ramane doar cu majuscule."""
    text = " ".join(str(raw or "").split())
    for pattern, short in WORDS:
        text = re.sub(pattern, f" {short} ", text, flags=re.IGNORECASE)
    text = "".join(" " if ch in QUOTES else ch for ch in text)
    # „S.R.L.” -> „SRL”, doar pentru formele cunoscute; initialele unui om („A. Russo”) raman cum sunt.
    text = DOTTED.sub(lambda found: _short(found.group(1)) if _short(found.group(1)) in LAST + FIRST else found.group(1), text.upper())
    words = text.split()
    # Virgula dinaintea formei juridice („AITEC CA, SRL”) dispare; cele din interiorul numelui raman.
    if len(words) > 1 and words[-1].strip(",;") in LAST:
        words = words[:-2] + [words[-2].rstrip(",;"), words[-1].strip(",;")]
    # Forma juridica se muta la sfarsit doar daca sta la un capat al numelui: in mijloc poate fi parte din nume.
    form = ""
    if len(words) > 1 and words[-1] in LAST:
        form, words = words[-1], words[:-1]
    elif len(words) > 1 and words[0] in LAST:
        form, words = words[0], words[1:]
    # „SC” in fata unui nume care are deja SRL sau SA nu spune nimic in plus: la noi nu se scrie.
    if form and len(words) > 1 and words[0] == "SC":
        words = words[1:]
    return " ".join(words + ([form] if form else []))[:200]
