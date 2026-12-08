"""Setarile de afisare: ce valori sunt permise si cele implicite. Orice alta cheie sau valoare se ignora."""
import re

CHOICES = {
    "theme": ("light", "dark", "auto", "night", "contrast"),
    "accent": ("violet", "blue", "green", "orange", "graphite"),
    "scale": ("90", "100", "110", "125", "150"),
    "font": ("inter", "segoe", "arial"),
    "density": ("compact", "normal", "comfortable"),
    "toolbar": ("both", "icons", "text"),
    "buttons": ("small", "normal", "large"),
    "motion": ("normal", "reduced", "off"),
    "start": ("home", "products", "journal", "restore"),
    "corners": ("round", "soft", "square"),
    "zebra": ("off", "on"),
    "gridlines": ("off", "on"),
    "tablefont": ("small", "normal", "large"),
    "highlight": ("soft", "strong"),
    "statusbar": ("on", "off"),
    "shortcuts": ("on", "off"),
    "digits": ("normal", "tabular"),
    "weight": ("normal", "bold"),
    "numfmt": ("dot", "space"),
    "stickyhead": ("off", "on"),
    "rowhover": ("on", "off"),
    "wrapnames": ("off", "on"),
    "menuhover": ("off", "on"),
    "tabsplace": ("bottom", "top"),
    "focusring": ("normal", "strong"),
    "underline": ("off", "on"),
    "scansound": ("on", "off"),
    "bellsound": ("off", "on"),
    "bellevery": ("1", "2", "5"),
    "printlang": ("firm", "ro", "ru", "en"),
}
DEFAULTS = {
    "theme": "light", "accent": "violet", "scale": "100", "font": "inter", "density": "normal",
    "toolbar": "both", "buttons": "normal", "motion": "normal", "start": "home",
    "corners": "round", "zebra": "off", "gridlines": "off", "tablefont": "normal", "highlight": "soft",
    "statusbar": "on", "shortcuts": "on",
    "digits": "normal", "weight": "normal", "numfmt": "dot", "stickyhead": "off", "rowhover": "on",
    "wrapnames": "off", "menuhover": "off", "tabsplace": "bottom", "focusring": "normal", "underline": "off",
    "scansound": "on", "bellsound": "off", "bellevery": "1", "printlang": "firm",
}



# Actiunile cu combinatie de taste si combinatiile implicite (aceleasi ca in interfata, lib/keys.js).
KEY_DEFAULTS = {
    "products": "alt+h", "partners": "alt+k", "journal": "alt+j", "clientJournal": "alt+l", "bankJournal": "alt+b", "stock": "alt+s",
    "serials": "alt+f", "invoice": "alt+n", "receipt": "alt+o", "transfer": "alt+t", "inventory": "alt+i",
    "reservation": "ctrl+r", "cashIn": "", "cashOut": "", "search": "ctrl+k", "home": "", "display": "",
    "lock": "ctrl+shift+l", "menu": "f10", "company": "", "admin": "", "exchange": "",
    "nextWindow": "f8", "prevWindow": "shift+f8", "closeWindow": "alt+w", "reopenWindow": "alt+shift+t",
}
COMBO = re.compile(r"^(ctrl\+)?(alt\+)?(shift\+)?([a-z0-9]|f([1-9]|1[0-2]))$")


def clean_keys(keys):
    """Combinatiile permise pe actiunile cunoscute; o combinatie folosita de doua ori ramane la prima actiune."""
    keys = keys if isinstance(keys, dict) else {}
    used, result = set(), {}
    for action, fallback in KEY_DEFAULTS.items():
        combo = keys.get(action, fallback)
        combo = combo if isinstance(combo, str) and (combo == "" or COMBO.match(combo)) else fallback
        if combo and combo in used:
            combo = "" if fallback in used else fallback
        if combo:
            used.add(combo)
        result[action] = combo
    return result


# Coloanele proprii din liste (interfata, lib/columns.js): pe ce lista, cand apar si cu cate zecimale.
COLUMN_SHOW = {
    "products": ("always", "stock", "cost", "onec"), "partners": ("always", "stock", "onec"),
    "quotes": ("always", "stock", "cost", "onec"),  # randurile ofertei si ale contului de plata
}
COLUMN_DIGITS = (0, 2, 4)
# Formula e doar text: litere, cifre si operatii. O calculeaza interfata, pas cu pas; serverul nu o ruleaza.
FORMULA = re.compile(r"^[a-z0-9_ +\-*/().,]*$", re.IGNORECASE)
MAX_COLUMNS = 20


def clean_columns(columns):
    """Coloanele bine formate, fara dubluri; o regula necunoscuta revine la cea implicita."""
    seen, result = set(), []
    for column in columns if isinstance(columns, list) else []:
        if not isinstance(column, dict):
            continue
        ident = str(column.get("id") or "")[:20]
        where = str(column.get("list") or "")
        title = str(column.get("title") or "").strip()[:40]
        formula = str(column.get("formula") or "").strip()[:200]
        if not ident or ident in seen or where not in COLUMN_SHOW or not title or not formula or not FORMULA.match(formula):
            continue
        seen.add(ident)
        show = column.get("show") if column.get("show") in COLUMN_SHOW[where] else "always"
        digits = column.get("digits") if column.get("digits") in COLUMN_DIGITS else 2
        result.append({"id": ident, "list": where, "title": title, "formula": formula, "show": show, "digits": digits})
    return result[:MAX_COLUMNS]


def clean(data):
    """Pastreaza doar valorile permise; restul revin la implicit."""
    data = data if isinstance(data, dict) else {}
    values = {key: (str(data.get(key)) if str(data.get(key)) in allowed else DEFAULTS[key]) for key, allowed in CHOICES.items()}
    return {**values, "keys": clean_keys(data.get("keys")), "columns": clean_columns(data.get("columns"))}


FIRM_DEFAULT = "display_default"


def firm_defaults():
    """Setarile cu care porneste un cont nou: cele alese de administrator, altfel cele din program."""
    from .models import SecuritySetting

    return clean(SecuritySetting.get(FIRM_DEFAULT) or DEFAULTS)
