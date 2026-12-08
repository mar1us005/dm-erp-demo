"""Nomenclatoarele 1C: produse, grupe, agenti cu conturile lor, banci, depozite, solduri.

Se compune cu OneCBase in V77Connector (sync1c/onec/__init__.py)."""
from django.conf import settings  # noqa: F401

from .com import COMPANY_ACCOUNTS, ELEMENT_CODE, SUBCONTO_KIND, CodeTaken, OneCError, account_code  # noqa: F401


class CatalogsMixin:
    def references(self):
        return {
            "units": self._pairs("ВидыЕдиницИзмерения"),
            "vat_rates": [
                {
                    "code": self._text(self._get(item, "Код")),
                    "name": self._text(self._get(item, "Наименование")),
                    "rate": self._get(item, "Ставка"),
                }
                for item in self._all("СтавкиНДС")
            ],
            "currencies": self._pairs("Валюты"),
        }

    def balances(self, account="217"):
        """Soldul contabil pe produs la zi: cantitate si suma (fara TVA), din toate subconturile."""
        kind = self._eval("ВидыСубконто.Товары")
        totals = self._create("БухгалтерскиеИтоги")
        self._call(totals, "ИспользоватьСубконто", kind)
        today = self._eval("ТекущаяДата()")
        self._call(totals, "ВыполнитьЗапрос", today, today, account)
        self._call(totals, "ВыбратьСубконто", kind)
        rows = []
        while self._call(totals, "ПолучитьСубконто", kind) == 1:
            code = self._code_of(self._call(totals, "Субконто", kind))
            if code:
                rows.append({
                    "code": code,
                    "qty": self._call(totals, "СКД", "К"),
                    "amount": self._call(totals, "СКД", "С"),
                })
        return rows

    def _parent(self, catalog):
        """Codul dosarului in care sta elementul; gol pentru cele din radacina."""
        try:
            return self._code_of(self._get(catalog, "Родитель"))
        except self._com.com_error:
            return ""

    def _folders(self, kind):
        """Dosarele (grupele) unui nomenclator, cu codul dosarului parinte."""
        catalog = self._create(f"Справочник.{kind}")
        self._call(catalog, "ВключатьПодчиненные", 1)
        self._call(catalog, "ВыбратьЭлементы", 1)
        rows = []
        while self._call(catalog, "ПолучитьЭлемент") == 1:
            if self._call(catalog, "ЭтоГруппа") != 1 or self._call(catalog, "ПометкаУдаления") == 1:
                continue
            rows.append({
                "code": self._text(self._get(catalog, "Код")),
                "name": self._text(self._get(catalog, "Наименование")),
                "parent": self._parent(catalog),
            })
        return rows

    def product_groups(self):
        return self._folders("Товары")

    def partner_groups(self):
        return self._folders("Контрагенты")

    def partner_balances(self, receivable="221", payable="521"):
        """Datoriile pe partener din contabilitate: sold debitor pe 221, sold creditor pe 521."""
        kind = self._eval("ВидыСубконто.Контрагенты")
        today = self._eval("ТекущаяДата()")
        found = {}
        for account, field in ((receivable, "receivable"), (payable, "payable")):
            totals = self._create("БухгалтерскиеИтоги")
            self._call(totals, "ИспользоватьСубконто", kind)
            self._call(totals, "ВыполнитьЗапрос", today, today, account)
            self._call(totals, "ВыбратьСубконто", kind)
            while self._call(totals, "ПолучитьСубконто", kind) == 1:
                code = self._code_of(self._call(totals, "Субконто", kind))
                if not code:
                    continue
                debit, credit = self._call(totals, "СКД", "С") or 0, self._call(totals, "СКК", "С") or 0
                row = found.setdefault(code, {"code": code, "receivable": 0, "payable": 0})
                row[field] += (debit - credit) if field == "receivable" else (credit - debit)
        return list(found.values())

    def _elements(self, kind):
        catalog = self._create(f"Справочник.{kind}")
        if kind == "Товары":
            # Cota TVA este periodica: prin OLE e goala fara o data de lucru.
            self._call(catalog, "ИспользоватьДату", self._eval("ТекущаяДата()"))
        self._call(catalog, "ВключатьПодчиненные", 1)
        self._call(catalog, "ВыбратьЭлементы", 1)
        while self._call(catalog, "ПолучитьЭлемент") == 1:
            if self._call(catalog, "ЭтоГруппа") == 1 or self._call(catalog, "ПометкаУдаления") == 1:
                continue
            yield catalog

    def products(self):
        return [
            {
                "code": self._text(self._get(item, "Код")),
                "name": self._text(self._get(item, "Наименование")),
                "barcode": self._text(self._get(item, "ШтрихКод")),
                "unit": self._text(self._get(item, "ЕдИзм")),
                "kind": self._kind_of(self._get(item, "Тип")),
                "vat_code": self._code_of(self._get(item, "НДС")),
                "currency_code": self._code_of(self._get(item, "ВалютаПрод")),
                "group": self._parent(item),
            }
            for item in self._elements("Товары")
        ]

    def _partner_kind(self, value):
        if not hasattr(self, "_person"):
            self._person = self._inner(self._eval("Перечисление.ВидыКонтрагентов.ЧастноеЛицо"))
        try:
            return "person" if self._inner(value) == self._person else "organization"
        except self._com.com_error:
            return "organization"

    def _owner_accounts(self, catalog, partner):
        """Conturile bancare ale unui contragent. 1C le da doar cu proprietarul ales (ИспользоватьВладельца)."""
        self._call(catalog, "ИспользоватьВладельца", self._call(partner, "ТекущийЭлемент"))
        self._call(catalog, "ВыбратьЭлементы")
        found = []
        while self._call(catalog, "ПолучитьЭлемент") == 1:
            if self._call(catalog, "ПометкаУдаления") == 1:
                continue
            found.append({
                "code": self._text(self._get(catalog, "Код")),
                "name": self._text(self._get(catalog, "Наименование")),
                "account": self._text(self._get(catalog, "РасчетныйСчет1")),
                "account2": self._text(self._get(catalog, "РасчетныйСчет2")),
                "bank": self._code_of(self._get(catalog, "Банк")),
            })
        return found

    def partners(self):
        """Fisa de contragent completa: datele generale si conturile bancare, cu cel principal marcat."""
        accounts_catalog = self._create("Справочник.РасчетныеСчета")
        rows = []
        for item in self._elements("Контрагенты"):
            code = self._text(self._get(item, "Код"))
            main = self._code_of(self._get(item, "ОснРасчСчет"))
            try:
                accounts = self._owner_accounts(accounts_catalog, item)
            except self._com.com_error:
                accounts = []
            rows.append({
                "code": code,
                "name": self._text(self._get(item, "Наименование")),
                "kind": self._partner_kind(self._get(item, "ВидКонтрагента")),
                "fiscal_code": self._text(self._get(item, "ФискКод")),
                "vat_code": self._text(self._get(item, "РегНомНДС")),
                "address": self._text(self._get(item, "ЮрАдрес")),
                "postal_address": self._text(self._get(item, "ПочтАдрес")),
                "phones": self._text(self._get(item, "Телефоны")),
                "city": self._text(self._get(item, "Город")),
                "non_resident": self._get(item, "НеРезидент") == 1,
                "group": self._parent(item),
                "accounts": [{**account, "main": account["code"] == main} for account in accounts],
            })
        return rows

    def banks(self):
        return [
            {
                "code": self._text(self._get(item, "Код")),
                "name": self._text(self._get(item, "Наименование")),
                "bic": self._text(self._get(item, "BIC")),
                "swift": self._text(self._get(item, "SWIFTПол")),
                "address": self._text(self._get(item, "АдресБанка")),
                "corr_account": self._text(self._get(item, "КоррСчет")),
                "branch": self._text(self._get(item, "BRANCH")),
                "acc": self._text(self._get(item, "ACCПол")),
            }
            for item in self._all("Банки")
        ]

    def warehouses(self):
        return [
            {"code": self._text(self._get(item, "Код")), "name": self._text(self._get(item, "Наименование"))}
            for item in self._elements("Склады")
        ]

    def save_product(self, code, data):
        """Produsul nou primeste codul din aplicatie; un cod deja ocupat in 1C nu se suprascrie.

        Cota TVA este periodica: la produsul nou se scrie de la 01.01.2020, ca documentele vechi
        sa o gaseasca; la cel existent se schimba doar de azi si doar daca difera.
        """
        catalog = self._create("Справочник.Товары")
        existing = self._find(catalog, code)
        if not existing:
            if self._find(catalog, data["code"]):
                raise CodeTaken(data["code"])
            self._call(catalog, "ИспользоватьДату", self._eval("Дата(2020,1,1)"))
            self._call(catalog, "Новый")
            self._put(catalog, "Код", data["code"])
        else:
            self._call(catalog, "ИспользоватьДату", self._eval("ТекущаяДата()"))
        self._put(catalog, "Наименование", data["name"])
        self._put(catalog, "ШтрихКод", data["barcode"])
        kind = "Услуга" if data["kind"] == "service" else "Товар"
        self._put(catalog, "Тип", self._eval(f"Перечисление.ВидыТоваров.{kind}"))
        if data["unit_code"]:
            self._put(catalog, "ЕдИзм", self._reference("ВидыЕдиницИзмерения", data["unit_code"]))
        if data["currency_code"]:
            currency = self._reference("Валюты", data["currency_code"])
            self._put(catalog, "ВалютаПрод", currency)
            self._put(catalog, "ВалютаЗакуп", currency)
        if data["vat_code"] and (not existing or self._code_of(self._get(catalog, "НДС")) != data["vat_code"]):
            self._put(catalog, "НДС", self._reference("СтавкиНДС", data["vat_code"]))
        self._call(catalog, "Записать")
        return self._text(self._get(catalog, "Код"))

    def save_group(self, code, data):
        """Dosarul din Справочник.Товары: nou (cu codul dat de DM), redenumit sau mutat sub alt dosar.

        Verificat pe copia de pe E:: ИспользоватьРодителя + НоваяГруппа creeaza in dosarul parinte,
        iar mutarea se face scriind atributul Родитель.
        """
        catalog = self._create("Справочник.Товары")
        parent = self._reference("Товары", data["parent"]) if data.get("parent") else None
        if code and self._find(catalog, code):
            if self._call(catalog, "ЭтоГруппа") != 1:
                raise OneCError(f"Codul {code} din 1C nu este un dosar.")
            # Mutarea in alt dosar e verificata; spre radacina nu se muta (dosarul ramane unde e in 1C).
            if parent is not None and self._parent(catalog) != data["parent"]:
                self._put(catalog, "Родитель", parent)
        else:
            if data.get("code") and self._find(self._create("Справочник.Товары"), data["code"]):
                raise CodeTaken(data["code"])
            if parent is not None:
                self._call(catalog, "ИспользоватьРодителя", parent)
            self._call(catalog, "НоваяГруппа")
            if data.get("code"):
                self._put(catalog, "Код", data["code"])
        self._put(catalog, "Наименование", data["name"])
        self._call(catalog, "Записать")
        return self._text(self._get(catalog, "Код"))

    def move_product(self, code, parent_code):
        """Muta produsul in dosarul dat (verificat pe copia de pe E:)."""
        catalog = self._create("Справочник.Товары")
        if not self._find(catalog, code):
            raise OneCError(f"Produsul {code} nu există în 1C.")
        self._put(catalog, "Родитель", self._reference("Товары", parent_code))
        self._call(catalog, "Записать")

    def save_partner(self, code, data):
        catalog = self._create("Справочник.Контрагенты")
        found = self._find(catalog, code)
        if not found and data["fiscal_code"]:
            # Un contragent existent, gasit doar dupa codul fiscal, se leaga, dar nu se suprascrie:
            # altfel un partener nou din DM ar putea schimba datele si contul bancar al altuia.
            twin = self._code_by_fiscal(data["fiscal_code"])
            if twin:
                return twin
        if not found:
            self._call(catalog, "Новый")
        self._put(catalog, "Наименование", data["name"])
        self._put(catalog, "ФискКод", data["fiscal_code"])
        self._put(catalog, "РегНомНДС", data["vat_code"])
        kind = "ЧастноеЛицо" if data.get("kind") == "person" else "Организация"
        self._put(catalog, "ВидКонтрагента", self._eval(f"Перечисление.ВидыКонтрагентов.{kind}"))
        for field, key in (("ЮрАдрес", "address"), ("ПочтАдрес", "postal_address"), ("Телефоны", "phones"), ("Город", "city")):
            if key in data:
                self._put(catalog, field, data[key])
        self._put(catalog, "НеРезидент", 1 if data.get("non_resident") else 0)
        self._call(catalog, "Записать")
        code = self._text(self._get(catalog, "Код"))
        # Gasit dupa codul fiscal, elementul nu e „curent” pentru 1C: proprietarul conturilor se cauta din nou dupa cod.
        main = self._save_accounts(self._reference("Контрагенты", code), data.get("accounts") or [])
        if main is not None:
            self._put(catalog, "ОснРасчСчет", main)
            self._call(catalog, "Записать")
        return code

    def _code_by_fiscal(self, fiscal_code):
        for item in self._elements("Контрагенты"):
            if self._text(self._get(item, "ФискКод")) == fiscal_code:
                return self._text(self._get(item, "Код"))
        return ""

    def _save_accounts(self, partner, accounts):
        """Conturile bancare ale contragentului: se cauta dupa numarul contului; cele lipsa se adauga.

        Conturile care exista doar in 1C nu se sterg. Intoarce contul principal, daca exista.
        """
        if not accounts:
            return None
        catalog = self._create("Справочник.РасчетныеСчета")
        self._call(catalog, "ИспользоватьВладельца", partner)
        existing = {}
        self._call(catalog, "ВыбратьЭлементы")
        while self._call(catalog, "ПолучитьЭлемент") == 1:
            existing[self._text(self._get(catalog, "РасчетныйСчет1")).replace(" ", "").upper()] = self._call(catalog, "ТекущийЭлемент")
        main = None
        for account in accounts:
            number = account["account"].replace(" ", "").upper()
            element = existing.get(number)
            if element is None:
                self._call(catalog, "Новый")
            else:
                self._call(catalog, "НайтиЭлемент", element)
            self._put(catalog, "Наименование", account["name"])
            self._put(catalog, "РасчетныйСчет1", account["account"])
            self._put(catalog, "РасчетныйСчет2", account["account2"])
            if account["bank_code"]:
                self._put(catalog, "Банк", self._reference("Банки", account["bank_code"]))
            self._call(catalog, "Записать")
            if account["main"]:
                main = self._call(catalog, "ТекущийЭлемент")
        return main
