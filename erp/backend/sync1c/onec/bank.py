"""Banca in 1C: conturile firmei, extrasele, soldul unui cont si regulile contabilului.

Se compune cu OneCBase in V77Connector (sync1c/onec/__init__.py)."""
from django.conf import settings  # noqa: F401

from .com import COMPANY_ACCOUNTS, ELEMENT_CODE, SUBCONTO_KIND, CodeTaken, OneCError, account_code  # noqa: F401


class BankMixin:
    def company_accounts(self):
        """Conturile bancare ale firmei din 1C (Справочник.РасчетныеСчетаФирмы)."""
        return [
            {"code": self._text(self._get(item, "Код")), "name": self._text(self._get(item, "Наименование")),
             "iban": self._text(self._get(item, "РасчетныйСчет1")).replace(" ", "").upper()}
            for item in self._all("РасчетныеСчетаФирмы")
        ]

    def bank_statements(self, date_from, date_to):
        """Extrasele din 1C in perioada data, cu toate randurile."""
        document = self._create("Документ.ВыпискиБанка")
        self._call(document, "ВыбратьДокументы", self._day(date_from), self._day(date_to))
        found = []
        while self._call(document, "ПолучитьДокумент") == 1:
            if self._call(document, "ПометкаУдаления") == 1:
                continue
            rows = []
            self._call(document, "ВыбратьСтроки")
            while self._call(document, "ПолучитьСтроку") == 1:
                rows.append({
                    "corr": self._code_of(self._get(document, "КорСч")),
                    "subconto": self._subconto(self._get(document, "СубкСч")),
                    "in": float(self._get(document, "СумПрих") or 0), "out": float(self._get(document, "СумРасх") or 0),
                    "in_lei": float(self._get(document, "СумЛей") or 0), "out_lei": float(self._get(document, "СумЛейРасх") or 0),
                    "comment": self._text(self._get(document, "Ком")),
                    "number": self._text(self._get(document, "НомПлатПорОтКонтрагента")),
                })
            found.append({
                "date": self._date_of(self._get(document, "ДатаДок")),
                "number": self._text(self._get(document, "НомерДок")),
                "account_code": self._code_of(self._get(document, "РасчетныйСчет")),
                "bank_account": self._code_of(self._get(document, "СчБанка")),
                "posted": self._call(document, "Проведен") == 1,
                "rows": rows,
            })
        return found

    def bank_balance(self, account, company_account_code, day, currency=""):
        """Soldul contului bancar al firmei la sfarsitul zilei, din contabilitate: in lei sau, cu `currency` („USD”), in valuta.

        Contul 242.1 are mai multe subconto-uri (articolul de flux de bani, contul firmei...), in ordine care difera intre
        configuratii. Contul firmei se cauta pe fiecare: elementul din „РасчетныеСчетаФирмы” cu codul cerut.
        Suma in valuta iese doar cand valuta e data la interogare (al cincilea parametru); altfel 1C intoarce zero.
        None daca nu se gaseste; un sold luat de pe alt subconto ar fi gresit. Verificat cu deploy/probes/probe_bank_*.py."""
        code = account_code(account)
        when = self._day(day)
        query = (when, when, code)
        if currency:
            unit = self._currency(currency)
            if unit is None:
                return None
            query = (when, when, code, "", unit)
        for index in (1, 2, 3):
            try:
                kind = self._eval(f'СчетПоКоду("{code}").ВидСубконто({index})')
                totals = self._create("БухгалтерскиеИтоги")
                self._call(totals, "ИспользоватьСубконто", kind)
                self._call(totals, "ВыполнитьЗапрос", *query)
                self._call(totals, "ВыбратьСубконто", kind)
            except self._com.com_error:
                continue  # contul nu are atatea subconto-uri
            while self._call(totals, "ПолучитьСубконто", kind) == 1:
                element = self._call(totals, "Субконто", kind)
                if self._catalog_of(element) != COMPANY_ACCOUNTS or self._code_of(element) != company_account_code:
                    continue
                amount = "В" if currency else "С"
                return float(self._call(totals, "СКД", amount) or 0) - float(self._call(totals, "СКК", amount) or 0)
        return None

    def save_statement(self, data):
        """Extrasul zilei pentru contul firmei: randurile cu acelasi numar de plata se inlocuiesc, apoi se inregistreaza.

        data: date, company_account_code, bank_account (242.1), currency_code, rows[{corr, sub_kind, sub_code,
        sub2_kind, sub2_code, in, out, in_lei, out_lei, comment, number}]."""
        day = self._day(data["date"])
        company_account = self._reference("РасчетныеСчетаФирмы", data["company_account_code"])
        document = self._create("Документ.ВыпискиБанка")
        self._call(document, "ВыбратьДокументы", day, day)
        found = False
        while self._call(document, "ПолучитьДокумент") == 1:
            same = self._code_of(self._get(document, "РасчетныйСчет")) == data["company_account_code"]
            if self._call(document, "ПометкаУдаления") != 1 and same:
                found = True
                break
        if found:
            current = self._call(document, "ТекущийДокумент")
            document = self._create("Документ")
            self._call(document, "НайтиДокумент", current)
        else:
            document = self._create("Документ.ВыпискиБанка")
            self._call(document, "Новый")
            self._put(document, "ДатаДок", day)
            self._put(document, "РасчетныйСчет", company_account)
            self._put(document, "Дата_курса", day)
            self._put(document, "СчБанка", self._account(data["bank_account"]))
            currency = data.get("currency_code")
            self._put(document, "Валюта", self._reference("Валюты", currency) if currency else self._lei())
        numbers = {row["number"] for row in data["rows"] if row["number"]}
        index = self._call(document, "КоличествоСтрок")
        while index > 0:
            self._call(document, "ПолучитьСтрокуПоНомеру", index)
            if self._text(self._get(document, "НомПлатПорОтКонтрагента")) in numbers:
                self._call(document, "УдалитьСтроку")
            index -= 1
        for row in data["rows"]:
            self._call(document, "НоваяСтрока")
            self._put(document, "КорСч", self._account(row["corr"]))
            # Subconto-urile au tip compus: 1C le primeste doar prin УстановитьАтрибут (ca la facturi).
            sub = self._value(row["sub_kind"], row["sub_code"])
            if sub is not None:
                self._call(document, "УстановитьАтрибут", "СубкСч", sub)
            sub2 = self._value(row.get("sub2_kind"), row.get("sub2_code"))
            if sub2 is not None:
                self._call(document, "УстановитьАтрибут", "СубкСч2", sub2)
            self._put(document, "СумПрих", float(row["in"]))
            self._put(document, "СумЛей", float(row["in_lei"]))
            self._put(document, "СумРасх", float(row["out"]))
            self._put(document, "СумЛейРасх", float(row["out_lei"]))
            cashflow = self._value("ДенежныеСредства", row.get("cashflow_code"))
            if cashflow is not None:
                self._call(document, "УстановитьАтрибут", "СубкДенежСр", cashflow)
            self._put(document, "Ком", row["comment"][:300])
            self._put(document, "НомПлатПорОтКонтрагента", row["number"][:15])
        self._call(document, "Записать")
        self._call(document, "Провести")
        if self._call(document, "Проведен") != 1:
            raise OneCError("1C a scris extrasul, dar nu l-a înregistrat.")
        return self._text(self._get(document, "НомерДок"))

    def bank_rules(self):
        """Regulile contabilului pentru maib din „КБ_НастройкаОперации”, doar citire."""
        maib = self._inner(self._eval("Перечисление.КБ_Программы.МАИБ"))
        document = self._create("Документ.КБ_НастройкаОперации")
        self._call(document, "ВыбратьДокументы", self._eval("Дата(1990,1,1)"), self._eval("Дата(2100,1,1)"))
        rules = []
        while self._call(document, "ПолучитьДокумент") == 1:
            if self._call(document, "ПометкаУдаления") == 1:
                continue
            try:
                if self._inner(self._get(document, "Программа")) != maib:
                    continue
            except self._com.com_error:
                continue
            comments, accounts = [], []
            self._call(document, "ВыбратьСтроки")
            while self._call(document, "ПолучитьСтроку") == 1:
                comments.append(self._text(self._get(document, "коммент")))
                accounts.append(self._text(self._get(document, "контКореспондент")))
            rules.append({
                "number": self._text(self._get(document, "НомерДок")),
                "corr": self._code_of(self._get(document, "КорСч")),
                "sub": self._kind_and_code(self._get(document, "СубкСч")),
                "sub2": self._kind_and_code(self._get(document, "СубкСч2")),
                "account_code": self._code_of(self._get(document, "РасчетныйСчет")),
                "by_fiscal": self._get(document, "ИскатьСубконто1ПоФискКоду") == 1,
                "comments": comments, "accounts": accounts,
            })
        return rules
