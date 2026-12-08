"""Documentele trimise in 1C: facturi, intrari, cheltuielile pe intrare, antetul si inregistrarile lor.

Se compune cu OneCBase in V77Connector (sync1c/onec/__init__.py)."""
from django.conf import settings  # noqa: F401

from .com import COMPANY_ACCOUNTS, ELEMENT_CODE, SUBCONTO_KIND, CodeTaken, OneCError, account_code  # noqa: F401


class DocumentsMixin:
    def _existing(self, kind, day, seria, number):
        document = self._create(f"Документ.{kind}")
        self._call(document, "ВыбратьДокументы", day, day)
        while self._call(document, "ПолучитьДокумент") == 1:
            same_series = self._text(self._get(document, "СерияСФ")) == seria
            if same_series and self._text(self._get(document, "НомерСФ")) == number:
                return self._text(self._get(document, "НомерДок"))
        return ""

    def post_document(self, data):
        sale = data["kind"] == "sale"
        kind = "РасхНалоговаяНакладная" if sale else "ПрихНалоговаяНакладная"
        date = data["date"]
        day = self._eval(f"Дата({date.year},{date.month},{date.day})")
        existing = self._existing(kind, day, data["seria"], data["number"])
        if existing:
            return existing
        document = self._create(f"Документ.{kind}")
        self._call(document, "Новый")
        self._put(document, "ДатаДок", day)
        self._call(self._create("ТОК_Общие"), "ЗаполнитьШапкуДокументаПоУмолчанию", document)
        self._put(document, "СерияСФ", data["seria"])
        self._put(document, "НомерСФ", data["number"])
        partner = self._reference("Контрагенты", data["partner_code"])
        self._call(document, "УстановитьАтрибут", "СубкПокупателя1" if sale else "СубкПоставщика1", partner)
        store = (
            self._reference("Склады", data["warehouse_code"]) if data["warehouse_code"] else self._eval("Константа.ОснКасса")
        )
        # Setarile contabile ale intrarii din DM; fara ele raman conturile puse de 1C implicit.
        for field, key in (("СчетПоставщика", "supplier_account"), ("СчетТМЦпоУм", "default_account"), ("СчетНДС", "vat_account")):
            if not sale and data.get(key):
                self._put(document, field, self._account(data[key]))
        # Vanzarea: contul cumparatorului si al TVA din schema contabila; fara ele raman cele puse de 1C implicit.
        for field, key in (("СчетПокупателя", "buyer_account"), ("СчетНДС", "vat_account")):
            if sale and data.get(key):
                self._put(document, field, self._account(data[key]))
        if sale:
            self._delivery(document, day, partner, data.get("delivery") or {})
        goods_account = self._account(data["goods_account"])
        rates = {}
        for line in data["lines"]:
            # Cota de TVA a randului, dupa codul ei din „СтавкиНДС”; fara cod ramane cota 20% (codul 1).
            vat_code = str(line.get("vat_code") or "1")
            if vat_code not in rates:
                rates[vat_code] = self._eval(f'ВернутьПоКоду("СтавкиНДС","{vat_code}")')
            rate = rates[vat_code]
            self._call(document, "НоваяСтрока")
            # Contul randului („Setări contabile” din document); fara el, contul implicit de marfa.
            self._put(document, "СчетТМЦ", self._account(line["account"]) if line.get("account") else goods_account)
            self._put(document, "ТМЦ1", self._reference("Товары", line["product_code"]))
            self._put(document, "ТМЦ2", store)
            self._put(document, "Количество", float(line["qty"]))
            self._put(document, "СумЛей", float(line["amount"]))
            if sale:
                self._price_and_unit(document, line)
            self._put(document, "НДС", float(line["vat"]))
            self._put(document, "СтНДС", rate)
            if sale:
                self._put(document, "СчетДоходов", self._account(data["revenue_account"]))
                self._put(document, "СчетСебестоимости", self._account(data["cost_account"]))
                self._put(document, "ВидДеятельности1", self._eval('ВернутьПоКоду("ВидыДеятельности","1")'))
        self._call(document, "Записать")
        self._call(document, "Провести")
        if self._call(document, "Проведен") != 1:
            raise OneCError("1C a scris documentul, dar nu l-a înregistrat.")
        return self._text(self._get(document, "НомерДок"))

    def post_receipt_costs(self, data):
        """Cheltuielile intrarii ca „Дополнительные расходы на приобретение”, cum le introduce contabilul: aceeasi zi cu
        intrarea, legate de ea, cate un rand pe cheltuiala, pe contul 539.3 si pe agentul ei, in lei, fara TVA. Daca exista
        deja unul legat de aceasta intrare, nu se face altul."""
        receipt = self._located({"kind": "purchase", "date": data["date"], "seria": data["seria"], "number": data["number"]})
        if receipt is None:
            raise OneCError("Intrarea nu s-a găsit în 1C, deci cheltuielile nu au de ce să se lege.")
        current = self._call(receipt, "ТекущийДокумент")
        target = self._inner(current)
        day = self._day(data["date"])
        existing = self._create("Документ.ДополнительныеРасходы")
        self._call(existing, "ВыбратьДокументы", day, day)
        while self._call(existing, "ПолучитьДокумент") == 1:
            if self._document_key(self._get(existing, "ДокументПоступления")) == target:
                return self._text(self._get(existing, "НомерДок"))
        document = self._create("Документ.ДополнительныеРасходы")
        self._call(document, "Новый")
        self._put(document, "ДатаДок", day)
        try:
            self._call(self._create("ТОК_Общие"), "ЗаполнитьШапкуДокументаПоУмолчанию", document)
        except self._com.com_error:
            pass  # antetul are doar intrarea; restul ramane cum il lasa 1C
        self._put(document, "ДокументПоступления", current)
        account, lei = self._account(data["account"]), self._lei()
        for line in data["lines"]:
            self._call(document, "НоваяСтрока")
            self._put(document, "НаименованиеЗатрат", str(line["name"])[:50])
            self._put(document, "КоррСчет", account)
            self._put(document, "Субконто1", self._reference("Контрагенты", line["partner_code"]))
            self._put(document, "Валюта", lei)
            self._put(document, "СумЛей", float(line["amount"]))
            self._put(document, "НДС", 0.0)
        self._call(document, "Записать")
        self._call(document, "Провести")
        if self._call(document, "Проведен") != 1:
            raise OneCError("1C a scris cheltuielile, dar nu le-a înregistrat.")
        return self._text(self._get(document, "НомерДок"))

    # Campurile text pe care completarea implicita din 1C le lasa cu „-”; pe facturile reale sunt goale.
    BLANK_ON_SALE = ("СерияПЛ", "НомерПЛ", "ПрилагДокум", "СерияДов", "НомерДов", "ВыдДов", "ПереАдр")

    def _delivery(self, document, day, partner, delivery):
        """Antetul facturii ca la cele introduse de mana in 1C: data livrarii (data documentului), descrierea, adresele
        de incarcare si descarcare, transportatorul si cine a predat marfa. Descarcarea este adresa juridica a
        clientului din 1C, altfel cea din DM. Ce nu se poate completa ramane gol si nu opreste documentul."""
        self._put(document, "ДатаПоставки", day)
        for name in self.BLANK_ON_SALE:
            self._try_put(document, name, "")
        self._try_put(document, "Основание", delivery.get("description") or "")
        self._try_put(document, "Погрузка", delivery.get("loading") or "")
        try:
            address = str(self._get(partner, "ЮрАдрес") or "").strip()
        except self._com.com_error:
            address = ""
        self._try_put(document, "Разгрузка", address or delivery.get("unloading") or "")
        # Cazurile rare, scrise de mana pe factura din DM. Lungimile sunt cele ale campurilor din 1C.
        for field, key, size in (("НомерАвто", "vehicle", 60), ("ПрилагДокум", "attached_docs", 200), ("НомерДов", "proxy_number", 10),
                                 ("ВыдДов", "proxy_person", 50)):
            if delivery.get(key):
                self._try_put(document, field, str(delivery[key])[:size])
        if delivery.get("proxy_date"):
            try:
                year, month, day_of = (int(part) for part in str(delivery["proxy_date"]).split("-"))
                self._put(document, "ДатаДов", self._eval(f"Дата({year},{month},{day_of})"))
            except (ValueError, self._com.com_error):
                pass
        people = (("Перевозчик", "Контрагенты", "carrier_code"), ("СдалМатериальныеЦенности", "Сотрудники", "handed_by_code"))
        for field, catalog, key in people:
            if delivery.get(key):
                try:
                    self._put(document, field, self._reference(catalog, delivery[key]))
                except (OneCError, self._com.com_error):
                    pass

    def _price_and_unit(self, document, line):
        """Pe rand, pretul cu TVA (suma / cantitate) si unitatea de masura a produsului, cum le pune forma din 1C."""
        qty = float(line["qty"])
        if qty:
            self._put(document, "Цена", round(float(line["amount"]) / qty, 4))
        try:
            self._put(document, "ЕдИзм", self._get(self._get(document, "ТМЦ1"), "ЕдИзм"))
        except self._com.com_error:
            pass

    def _located(self, data):
        """Documentul cu seria si numarul date, pozitionat pentru citire; None daca nu exista."""
        kind = "РасхНалоговаяНакладная" if data["kind"] == "sale" else "ПрихНалоговаяНакладная"
        day = self._day(data["date"])
        document = self._create(f"Документ.{kind}")
        self._call(document, "ВыбратьДокументы", day, day)
        while self._call(document, "ПолучитьДокумент") == 1:
            same_series = self._text(self._get(document, "СерияСФ")) == data["seria"]
            if same_series and self._text(self._get(document, "НомерСФ")) == data["number"]:
                return document
        return None

    def document_header(self, data):
        """Antetul facturii asa cum a ramas in 1C: data livrarii, descrierea, adresele, transportatorul, cine a predat
        marfa si cate randuri au ramas fara unitate sau fara pret. None daca documentul nu se gaseste. Doar citeste."""
        document = self._located(data)
        if document is None:
            return None
        read = lambda name: self._call(document, "ПолучитьАтрибут", name)  # noqa: E731
        delivered = self._date_of(read("ДатаПоставки")) or ""
        header = {
            "delivery_date": "" if delivered < "1900-01-02" else delivered,
            "description": self._text(read("Основание")),
            "loading": self._text(read("Погрузка")), "unloading": self._text(read("Разгрузка")),
            "carrier": self._code_of(read("Перевозчик")), "handed_by": self._code_of(read("СдалМатериальныеЦенности")),
            "lines": 0, "no_unit": 0, "no_price": 0,
        }
        self._call(document, "ВыбратьСтроки")
        while self._call(document, "ПолучитьСтроку") == 1:
            header["lines"] += 1
            header["no_unit"] += 0 if (self._code_of(read("ЕдИзм")) or self._text(read("ЕдИзм"))) else 1
            header["no_price"] += 0 if float(read("Цена") or 0) else 1
        return header

    def document_entries(self, data):
        """Inregistrarile contabile scrise de 1C la documentul cu seria si numarul date, din planul de conturi de baza:
        [{debit, credit, amount, qty}]. None daca documentul nu se gaseste. Doar citeste.

        1C scrie fiecare inregistrare de doua ori, a doua oara in planul НСБУ_2014 (unde TVA e pe 534.4, nu pe 534.2).
        Se pastreaza doar cele din planul de baza: planul contului (Счет.ПланСчетов()) e cel dat de ОсновнойПланСчетов().
        Verificat cu deploy/probes/probe_entries.py si probe_entry_plan.py pe copia de pe E:."""
        kind = "РасхНалоговаяНакладная" if data["kind"] == "sale" else "ПрихНалоговаяНакладная"
        date = data["date"]
        day = self._eval(f"Дата({date.year},{date.month},{date.day})")
        document = self._create(f"Документ.{kind}")
        self._call(document, "ВыбратьДокументы", day, day)
        found = None
        while self._call(document, "ПолучитьДокумент") == 1:
            same_series = self._text(self._get(document, "СерияСФ")) == data["seria"]
            if same_series and self._text(self._get(document, "НомерСФ")) == data["number"]:
                found = self._call(document, "ТекущийДокумент")
                break
        if found is None:
            return None
        operation = self._create("Операция")
        if self._call(operation, "НайтиОперацию", found) != 1:
            return []
        base_plan = self._inner(self._eval("ОсновнойПланСчетов()"))

        def in_main_plan(account):
            return self._inner(self._call(account, "ПланСчетов")) == base_plan

        rows = []
        self._call(operation, "ВыбратьПроводки")
        while self._call(operation, "ПолучитьПроводку") == 1:
            debit = self._get(self._get(operation, "Дебет"), "Счет")
            credit = self._get(self._get(operation, "Кредит"), "Счет")
            debit_code, credit_code = self._code_of(debit), self._code_of(credit)
            if not debit_code or not credit_code or not in_main_plan(debit):
                continue
            rows.append({
                "debit": debit_code, "credit": credit_code,
                "amount": round(float(self._get(operation, "Сумма") or 0), 2), "qty": float(self._get(operation, "Количество") or 0),
            })
        return rows
