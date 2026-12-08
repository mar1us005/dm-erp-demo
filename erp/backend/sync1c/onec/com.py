"""Legatura OLE cu 1C 7.7, partea de baza. Foloseste aceeasi logica de creare ca ZagruzkaEFactura.ert.

Metodele se apeleaza explicit, nu prin atribute Python: un apel ca proprietate ar putea
executa de doua ori metode ca Zapisati.
"""
import re

from django.conf import settings

# Ce ajunge intr-o expresie 1C (EvalExpr) trebuie sa fie doar un cod de cont sau de element, niciodata text liber.
ACCOUNT_CODE = re.compile(r"^\d{3}(\.\d{1,3}){0,3}$")
ELEMENT_CODE = re.compile(r"^[0-9A-Za-z/._-]{1,30}$")
# Numele unui nomenclator 1C (Затраты, Налоги, ДенежныеСредства...): doar litere, cifre si _.
SUBCONTO_KIND = re.compile(r"^[A-Za-zА-Яа-яЁё_][A-Za-zА-Яа-яЁё0-9_]{0,29}$")


def account_code(code):
    code = str(code or "").strip()
    if not ACCOUNT_CODE.match(code):
        raise ValueError(f"Contul 1C „{code}” nu are forma 242.1.")
    return code


class OneCError(Exception):
    pass


class CodeTaken(OneCError):
    """Codul produsului nou este deja folosit in 1C de alt produs."""

    def __init__(self, code):
        super().__init__(f"Codul {code} este deja folosit în 1C de alt produs.")
        self.code = code


# Nomenclatorul 1C cu conturile bancare ale firmei.
COMPANY_ACCOUNTS = "РасчетныеСчетаФирмы"


class OneCBase:
    """Legatura OLE de baza cu 1C 7.7: pornirea, apelurile explicite si citirea valorilor (coduri, date, conturi)."""

    def __init__(self):
        import pythoncom

        self._com = pythoncom
        pythoncom.CoInitialize()
        self.app = pythoncom.new(settings.ONEC_PROGID)
        from ..base import current

        base = current()
        params = f'/D"{base}\\" /N{settings.ONEC_USER} /P{settings.ONEC_PASSWORD}'
        if not self._call(self.app, "Initialize", self._get(self.app, "RMTrade"), params, "NO_SPLASH_SHOW"):
            raise OneCError("1C nu a pornit.")

    def _id(self, target, name):
        found = target.GetIDsOfNames(name)
        return found[0] if isinstance(found, tuple) else found

    def _call(self, target, name, *args):
        return target.Invoke(self._id(target, name), 0, self._com.DISPATCH_METHOD, True, *args)

    def _get(self, target, name):
        return target.Invoke(self._id(target, name), 0, self._com.DISPATCH_PROPERTYGET, True)

    def _put(self, target, name, value):
        target.Invoke(self._id(target, name), 0, self._com.DISPATCH_PROPERTYPUT, False, value)

    def _create(self, kind):
        return self._call(self.app, "CreateObject", kind)

    def _eval(self, expression):
        return self._call(self.app, "EvalExpr", expression)

    def _account(self, code):
        return self._eval(f'СчетПоКоду("{account_code(code)}")')

    def _text(self, value):
        if value is None:
            return ""
        if hasattr(value, "GetIDsOfNames"):
            try:
                return str(self._get(value, "Наименование") or "").strip()
            except self._com.com_error:
                return ""  # „Не задан вид”: subconto gol
        return str(value).strip()

    def base_path(self):
        return self._eval("КаталогИБ()")

    def close(self):
        try:
            self._call(self.app, "ExitSystem", 0)
        except self._com.com_error:
            pass  # 1C inchide legatura in timpul apelului.
        self.app = None

    def _code_of(self, value):
        """Codul unui element de nomenclator, gol daca atributul nu e completat."""
        if value is None or not hasattr(value, "GetIDsOfNames"):
            return ""
        try:
            return str(self._get(value, "Код") or "").strip()
        except self._com.com_error:
            return ""

    def _inner(self, value):
        """Forma interna 1C a unei valori: prin OLE valorile de enumerare nu au metode citibile."""
        return str(self._call(self.app, "ЗначениеВСтрокуВнутр", value))

    def _document_key(self, value):
        """Forma interna a unui document dintr-un camp de tip „orice document”: acolo forma interna nu poarta felul
        documentului (0 in loc de 7201), deci se ia prin ТекущийДокумент(), ca la documentul citit direct."""
        try:
            return self._inner(self._call(value, "ТекущийДокумент"))
        except (self._com.com_error, AttributeError):
            return ""  # camp gol: nu e legat de niciun document

    def _kind_of(self, value):
        if not hasattr(self, "_service"):
            self._service = self._inner(self._eval("Перечисление.ВидыТоваров.Услуга"))
        try:
            return "service" if self._inner(value) == self._service else "goods"
        except self._com.com_error:
            return "goods"

    def _all(self, kind):
        """Elementele unui nomenclator fara grupe (Валюты, СтавкиНДС...)."""
        catalog = self._create(f"Справочник.{kind}")
        self._call(catalog, "ВыбратьЭлементы")
        while self._call(catalog, "ПолучитьЭлемент") == 1:
            if self._call(catalog, "ПометкаУдаления") == 1:
                continue
            yield catalog

    def _pairs(self, kind):
        return [
            {"code": self._text(self._get(item, "Код")), "name": self._text(self._get(item, "Наименование"))}
            for item in self._all(kind)
        ]

    def _find(self, catalog, code):
        return bool(code) and (self._call(catalog, "НайтиПоКоду", code, 2) == 1 or self._call(catalog, "НайтиПоКоду", code, 0) == 1)

    def _reference(self, kind, code):
        catalog = self._create(f"Справочник.{kind}")
        if not self._find(catalog, code):
            raise OneCError(f"Codul {code} nu există în {kind}.")
        return self._call(catalog, "ТекущийЭлемент")

    def _try_put(self, document, name, value):
        try:
            self._put(document, name, value)
        except self._com.com_error:
            pass

    def _day(self, day):
        return self._eval(f"Дата({day.year},{day.month},{day.day})")

    def _date_of(self, value):
        """Data din 1C ca text AAAA-LL-ZZ (prin OLE vine ca data COM)."""
        try:
            return value.strftime("%Y-%m-%d")
        except AttributeError:
            text = str(value)
            return text[:10]

    def _subconto(self, value):
        if value is None or not hasattr(value, "GetIDsOfNames"):
            return {"code": "", "name": self._text(value), "fiscal_code": ""}
        try:
            fiscal = self._text(self._get(value, "ФискКод"))
        except self._com.com_error:
            fiscal = ""
        return {"code": self._code_of(value), "name": self._text(value), "fiscal_code": fiscal}

    def _currency(self, iso):
        """Valuta din nomenclatorul „Валюты” dupa codul ISO: in 1C codul e numeric (840), iar numele e „USD”."""
        wanted = iso.strip().upper()
        for item in self._all("Валюты"):
            names = (self._text(self._get(item, "Код")).upper(), self._text(self._get(item, "Наименование")).upper())
            if wanted in names:
                return self._call(item, "ТекущийЭлемент")
        return None

    def _catalog_of(self, value):
        """Numele nomenclatorului din care face parte un element („РасчетныеСчетаФирмы”, „Контрагенты”...)."""
        if value is None or not hasattr(value, "GetIDsOfNames"):
            return ""
        try:
            return str(self._call(value, "Вид") or "")
        except self._com.com_error:
            return ""

    def _lei(self):
        """Valuta lei: variabila globala „Леи” din configuratie; altfel elementul din Валюты cu codul 498 sau numele lei."""
        try:
            return self._eval("Леи")
        except self._com.com_error:
            for item in self._all("Валюты"):
                code, name = self._text(self._get(item, "Код")), self._text(self._get(item, "Наименование")).lower()
                if code in ("498", "MDL") or "лей" in name or "lei" in name:
                    return self._call(item, "ТекущийЭлемент")
            raise OneCError("Nu găsesc valuta lei în 1C.") from None

    def _element(self, value):
        """Elementul ca valoare: 1C refuza un obiect de nomenclator in campurile cu tip compus („Используйте .ТекущийЭлемент()”)."""
        try:
            return self._call(value, "ТекущийЭлемент")
        except (self._com.com_error, AttributeError):
            return value

    def _value(self, kind, code):
        if not kind or not code:
            return None
        if not SUBCONTO_KIND.match(str(kind)) or not ELEMENT_CODE.match(str(code)):
            raise OneCError(f"Subconto necunoscut: {kind} {code}.")
        if kind == "Контрагенты":
            catalog = self._create("Справочник.Контрагенты")
            if not self._find(catalog, code):
                raise OneCError(f"Partenerul {code} nu există în 1C.")
            return self._element(catalog)
        value = self._element(self._eval(f'ВернутьПоКоду("{kind}","{code}")'))
        if self._call(self.app, "ПустоеЗначение", value) == 1 and "/" in str(code):
            value = self._by_path(kind, str(code))
        if value is None or self._call(self.app, "ПустоеЗначение", value) == 1:
            # Un subconto gol ar trece contabil fara analitica; mai bine ziua nu pleaca si regula se corecteaza.
            raise OneCError(f"Subconto-ul {kind} {code} nu există în 1C. Corectează regula.")
        return value

    def _by_path(self, kind, path):
        """Codul pe dosare: 3/2/14/13 = dosarul 3, in el dosarul 2, apoi 14, apoi elementul 13."""
        catalog = self._create(f"Справочник.{kind}")
        parent = None
        try:
            for part in path.split("/"):
                if parent is not None:
                    self._call(catalog, "ИспользоватьРодителя", parent)
                if self._call(catalog, "НайтиПоКоду", part, 0) != 1:
                    return None
                parent = self._call(catalog, "ТекущийЭлемент")
        except self._com.com_error:
            return None  # un cod din cale nu e dosar
        return parent

    def _path_of(self, value):
        """Codul elementului cu dosarele lui, de sus in jos (3/2/14/13), ca sa se gaseasca exact acelasi element."""
        parts, current = [self._code_of(value)], value
        for _ in range(10):
            try:
                parent = self._get(current, "Родитель")
            except self._com.com_error:
                break
            code = self._code_of(parent)
            if not code:
                break
            parts.insert(0, code)
            current = parent
        return "/".join(part for part in parts if part)

    def _kind_and_code(self, value):
        """Felul (numele nomenclatorului) si codul unei valori de subconto; gol pentru valori simple."""
        if value is None or not hasattr(value, "GetIDsOfNames"):
            return {"kind": "", "code": "", "name": ""}
        try:
            kind = str(self._call(value, "Вид") or "")
        except self._com.com_error:
            return {"kind": "", "code": "", "name": ""}
        code = self._code_of(value) if kind == "Контрагенты" else self._path_of(value)
        return {"kind": kind, "code": code, "name": self._text(value)}
