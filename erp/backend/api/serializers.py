import re
from decimal import Decimal

from django.db import transaction
from rest_framework import serializers

from cash.models import Category, MoneyAccount
from cash.services import account_balance
from catalog import services as catalog_services
from catalog.models import Currency, Product, ProductGroup, Unit, VatRate, Warehouse
from core.exceptions import BusinessError
from core.models import Company
from core.serials import clean as clean_serial
from documents.models import Document, DocumentLine, LineSerial
from efactura.models import EInvoice, IncomingInvoice, IncomingLine
from partners.models import Bank, BankAccount, Partner, PartnerGroup
from settlements.services import partner_balance

from .access import can_view


class CompanySerializer(serializers.ModelSerializer):
    class Meta:
        model = Company
        fields = "__all__"

    def validate_logo(self, value):
        if value and (not value.startswith("data:image/") or len(value) > 400_000):
            raise BusinessError("Logo-ul trebuie să fie o imagine de cel mult 300 KB.")
        return value


class CategorySerializer(serializers.ModelSerializer):
    used = serializers.SerializerMethodField()
    in_1c = serializers.SerializerMethodField()

    class Meta:
        model = Category
        fields = "__all__"

    def get_used(self, category):
        from documents.models import Document

        return Document.objects.filter(category=category).count()

    def get_in_1c(self, category):
        from sync1c.models import ExchangeItem

        return ExchangeItem.objects.filter(kind="category", object_id=category.pk).exclude(code_1c="").exists()

    def validate_name(self, value):
        value = value.strip()
        if not value:
            raise serializers.ValidationError("Scrie denumirea articolului.")
        others = Category.objects.exclude(pk=self.instance.pk) if self.instance else Category.objects.all()
        if others.filter(name__iexact=value).exists():
            raise serializers.ValidationError("Există deja un articol cu această denumire.")
        return value


class MoneyAccountSerializer(serializers.ModelSerializer):
    balance = serializers.SerializerMethodField()
    balances = serializers.SerializerMethodField()

    class Meta:
        model = MoneyAccount
        fields = "__all__"

    def get_balance(self, account):
        request = self.context.get("request")
        if request is not None and not can_view(request.user, "treasury"):
            return None
        return f"{account_balance(account):.2f}"

    def get_balances(self, account):
        from cash.services import balances

        request = self.context.get("request")
        if request is not None and not can_view(request.user, "treasury"):
            return None
        return {currency: f"{value:.2f}" for currency, value in balances(account).items()}

    def validate(self, data):
        kind = data.get("kind", getattr(self.instance, "kind", "cash"))
        currencies = [c for c in (data.get("currencies", getattr(self.instance, "currencies", None)) or ["MDL"]) if c]
        if any(c not in ("MDL", "USD", "EUR") for c in currencies):
            raise BusinessError("Valutele permise: MDL, USD, EUR.")
        if kind == "bank" and len(currencies) != 1:
            raise BusinessError("Un cont bancar are o singură valută.")
        data["currencies"] = list(dict.fromkeys(currencies))
        return data


class GroupSerializer(serializers.ModelSerializer):
    """Grupa cu numarul de elemente direct in ea; nu poate deveni subgrupa propriei subgrupe."""

    count = serializers.IntegerField(read_only=True, default=0)

    def validate_parent(self, parent):
        node = parent
        while node is not None and self.instance is not None:
            if node.pk == self.instance.pk:
                raise serializers.ValidationError("O grupă nu poate fi mutată în ea însăși sau în subgrupa ei.")
            node = node.parent
        return parent


class ProductGroupSerializer(GroupSerializer):
    class Meta:
        model = ProductGroup
        fields = "__all__"
        read_only_fields = ["code_1c", "onec_dirty"]


class PartnerGroupSerializer(GroupSerializer):
    class Meta:
        model = PartnerGroup
        fields = "__all__"


class ProductSerializer(serializers.ModelSerializer):
    """Codul se genereaza in seria 1C; unitatea, TVA si valuta vin din listele preluate din 1C."""

    code = serializers.CharField(max_length=30, required=False, allow_blank=True)
    unit = serializers.CharField(max_length=25, required=False, allow_blank=True)
    in_1c = serializers.BooleanField(read_only=True, default=False)

    class Meta:
        model = Product
        fields = "__all__"
        extra_kwargs = {"vat_rate": {"required": False}}

    def validate_code(self, value):
        value = value.strip()
        others = Product.objects.exclude(pk=self.instance.pk) if self.instance else Product.objects.all()
        if len(value) > 10:
            raise serializers.ValidationError("Codul poate avea cel mult 10 caractere, cât acceptă 1C.")
        if value and others.filter(code=value).exists():
            raise serializers.ValidationError("Codul este deja folosit de alt produs.")
        return value

    def validate_unit(self, value):
        value = value.strip()
        if value and Unit.objects.exists() and not Unit.objects.filter(name=value).exists():
            raise serializers.ValidationError("Alege o unitate de măsură din lista 1C.")
        return value

    def validate(self, data):
        if self.instance is None:
            data["code"] = (data.get("code") or "").strip() or catalog_services.next_code()
            data["unit"] = data.get("unit") or catalog_services.default_unit()
            data["vat"] = data.get("vat") or catalog_services.default_vat()
            data["currency"] = data.get("currency") or catalog_services.default_currency()
        elif "code" in data and not data["code"].strip():
            data.pop("code")
        if self.instance is None:
            service = data.get("kind") == Product.SERVICE
            sent = self.initial_data
            if "tracks_serials" not in sent:
                data["tracks_serials"] = not service
            if "warranty_months" not in sent:
                data["warranty_months"] = None if service else 24
        if data.get("vat"):
            data["vat_rate"] = data["vat"].rate
        return data


class UnitSerializer(serializers.ModelSerializer):
    class Meta:
        model = Unit
        fields = ["id", "code", "name"]


class VatRateSerializer(serializers.ModelSerializer):
    class Meta:
        model = VatRate
        fields = ["id", "code", "name", "rate"]


class CurrencySerializer(serializers.ModelSerializer):
    class Meta:
        model = Currency
        fields = ["id", "code", "name"]


class WarehouseSerializer(serializers.ModelSerializer):
    onec = serializers.SerializerMethodField()

    class Meta:
        model = Warehouse
        fields = "__all__"

    def get_onec(self, warehouse):
        """Depozitul virtual 1C: cate pozitii si ce valoare are contabilitatea 1C la ultima sincronizare."""
        if warehouse.kind != Warehouse.ONEC:
            return None
        from django.db.models import Count, Sum

        from sync1c.models import OneCBalance

        data = OneCBalance.objects.exclude(qty=0).aggregate(n=Count("id"), q=Sum("qty"), v=Sum("amount"))
        return {"positions": data["n"] or 0, "qty": f"{data['q'] or 0:.3f}", "value": f"{data['v'] or 0:.2f}"}

    def validate(self, data):
        kind = data.get("kind", getattr(self.instance, "kind", Warehouse.REAL))
        if kind == Warehouse.ONEC and data.get("is_default"):
            raise BusinessError("Depozitul virtual 1C nu poate fi implicit în documente.")
        if self.instance and self.instance.kind != kind:
            from documents.models import Document
            from stock.models import Lot

            used = Lot.objects.filter(warehouse=self.instance).exists() or Document.objects.filter(warehouse=self.instance).exists()
            if used:
                raise BusinessError("Depozitul e folosit în documente; tipul nu se mai schimbă.")
        return data


class BankSerializer(serializers.ModelSerializer):
    class Meta:
        model = Bank
        fields = ["id", "name", "bic", "branch", "swift", "acc", "address", "corr_account", "code_1c"]


class BankAccountSerializer(serializers.ModelSerializer):
    id = serializers.IntegerField(required=False)
    bank_name = serializers.CharField(source="bank.name", read_only=True, default="")

    class Meta:
        model = BankAccount
        fields = ["id", "name", "account", "account2", "bank", "bank_name", "main", "code_1c"]
        read_only_fields = ["code_1c"]

    def validate_account(self, value):
        return value.replace(" ", "").upper()

    @staticmethod
    def check_iban(account):
        """Un IBAN din Moldova are 24 de caractere. Conturile vechi, fara IBAN, raman cum sunt."""
        if account.startswith("MD") and (len(account) != 24 or not account.isalnum()):
            raise serializers.ValidationError({"accounts": f"IBAN-ul {account} nu are 24 de caractere."})


def kind_from_code(code):
    """IDNP (persoana fizica) are 13 cifre si incepe cu 2; restul sunt organizatii."""
    code = code or ""
    return Partner.PERSON if len(code) == 13 and code.isdigit() and code.startswith("2") else Partner.ORGANIZATION


class PartnerSerializer(serializers.ModelSerializer):
    """Fisa ca in 1C: datele generale si conturile bancare, salvate impreuna."""

    balance = serializers.SerializerMethodField()
    in_1c = serializers.BooleanField(read_only=True, default=False)
    code_1c = serializers.CharField(read_only=True, default="", allow_null=True)
    sync = serializers.SerializerMethodField()
    accounts = BankAccountSerializer(many=True, required=False)

    class Meta:
        model = Partner
        fields = "__all__"
        extra_kwargs = {"iban": {"read_only": True}}

    def validate_accounts(self, accounts):
        if sum(1 for account in accounts if account.get("main")) > 1:
            raise serializers.ValidationError("Un singur cont poate fi principal.")
        if accounts and not any(account.get("main") for account in accounts):
            accounts[0]["main"] = True
        return accounts

    def validate_fiscal_code(self, value):
        """Un cod fiscal apartine unui singur agent. Se verifica la creare si cand codul se schimba."""
        code = (value or "").strip()
        if code and (self.instance is None or code != self.instance.fiscal_code.strip()):
            twin = Partner.objects.filter(fiscal_code=code, disabled=False).exclude(pk=getattr(self.instance, "pk", None)).first()
            if twin is not None:
                raise serializers.ValidationError(f"Codul fiscal îl are deja „{twin.name}”. Deschide-l pe acela.")
        return code

    def validate(self, data):
        if self.instance is None and "kind" not in self.initial_data:
            data["kind"] = kind_from_code(data.get("fiscal_code"))
        return data

    @staticmethod
    def _save_accounts(partner, accounts):
        if accounts is None:
            return
        kept = []
        for data in accounts:
            data = dict(data)
            account = partner.accounts.filter(pk=data.pop("id", None)).first() or BankAccount(partner=partner)
            if data.get("account") and data["account"] != account.account:
                BankAccountSerializer.check_iban(data["account"])
            for field, value in data.items():
                setattr(account, field, value)
            account.save()
            kept.append(account.pk)
        partner.accounts.exclude(pk__in=kept).delete()
        main = partner.accounts.filter(main=True).first()
        partner.iban = main.account if main else ""
        partner.save(update_fields=["iban"])

    @transaction.atomic
    def create(self, validated):
        from partners.services import ensure_contracts, send_after_save

        accounts = validated.pop("accounts", None)
        partner = super().create(validated)
        self._save_accounts(partner, accounts)
        ensure_contracts(partner)
        transaction.on_commit(send_after_save)
        return partner

    @transaction.atomic
    def update(self, partner, validated):
        from partners.services import send_after_save

        accounts = validated.pop("accounts", None)
        partner = super().update(partner, validated)
        self._save_accounts(partner, accounts)
        transaction.on_commit(send_after_save)
        return partner

    def get_sync(self, partner):
        """Starea fata de 1C: ok, error sau pending (inca de trimis)."""
        state = getattr(partner, "sync_state", None)
        return {"confirmed": "ok", "error": "error"}.get(state, "pending")

    def get_balance(self, partner):
        request = self.context.get("request")
        if request is not None and not can_view(request.user, "partners"):
            return None
        value = getattr(partner, "balance_value", None)
        return f"{partner_balance(partner) if value is None else value:.2f}"


class LineSerializer(serializers.ModelSerializer):
    product_name = serializers.CharField(source="product.name", read_only=True)
    serials = serializers.ListField(
        child=serializers.CharField(max_length=100, allow_blank=True), source="serial_numbers", required=False
    )
    # Costul fiecarei serii, in aceeasi ordine ca seriile; null = pretul randului.
    serial_costs = serializers.ListField(
        child=serializers.DecimalField(max_digits=18, decimal_places=4, min_value=Decimal("0"), allow_null=True),
        required=False,
    )

    class Meta:
        model = DocumentLine
        fields = [
            "id", "product", "product_name", "qty", "book_qty", "price", "vat_rate", "amount", "vat_amount", "serials",
            "serial_costs", "role", "discount", "note", "places", "warranty_months", "expiry_date", "new_sale_price", "account",
            "list_price",
        ]
        read_only_fields = ["amount", "vat_amount"]

    def validate(self, data):
        """Seriile se tin la fel peste tot: fara spatii, cu litere mari. Randurile goale se arunca, impreuna cu costul
        lor; costurile merg pereche cu seriile."""
        numbers = data.get("serial_numbers")
        costs = data.get("serial_costs")
        if costs is not None and len(costs) != len(numbers or []):
            raise serializers.ValidationError({"serial_costs": "Câte un cost pentru fiecare serie."})
        if numbers is not None:
            kept = [index for index, number in enumerate(numbers) if number]
            data["serial_numbers"] = [numbers[index] for index in kept]
            if costs is not None:
                data["serial_costs"] = [costs[index] for index in kept]
        return data

    def validate_serials(self, value):
        return [clean_serial(item) for item in value]

    def validate_account(self, value):
        value = (value or "").strip()
        if value and not re.fullmatch(r"\d{3}(\.\d{1,2}){0,2}", value):
            raise serializers.ValidationError("Contul se scrie ca 217.1 sau 713.9.")
        return value


class IncomingLineSerializer(serializers.ModelSerializer):
    class Meta:
        model = IncomingLine
        fields = ["id", "code", "name", "unit", "qty", "price", "vat_rate", "product"]


class IncomingSerializer(serializers.ModelSerializer):
    lines = IncomingLineSerializer(many=True, read_only=True)
    # Cate randuri au deja produsul lor si daca furnizorul exista in agenti: se vad in lista, inainte de a deschide factura.
    known_lines = serializers.SerializerMethodField()
    partner = serializers.SerializerMethodField()
    # Intrarea pe care factura (de transport, de vama) este cheltuiala; citita o data pentru toata lista.
    cost_of = serializers.SerializerMethodField()
    cost_hint = serializers.SerializerMethodField()

    def get_cost_of(self, incoming):
        from efactura.costs import linked_receipts

        cache = self.root.__dict__
        if "_cost_links" not in cache:
            cache["_cost_links"] = linked_receipts()
        return cache["_cost_links"].get(incoming.id)

    def get_cost_hint(self, incoming):
        """Factura pare de transport sau de vama: felul cheltuielii, ca lista s-o arate si s-o deschida ca cheltuiala."""
        from efactura.costs import hint, previous_kinds

        if self.get_cost_of(incoming):
            return None
        cache = self.root.__dict__
        if "_cost_kinds" not in cache:
            cache["_cost_kinds"] = previous_kinds()
        return hint(incoming, cache["_cost_kinds"])

    def get_known_lines(self, incoming):
        return sum(1 for line in incoming.lines.all() if line.product_id)

    def get_partner(self, incoming):
        from partners.models import Partner

        cache = self.root.__dict__.setdefault("_suppliers", {})
        code = incoming.supplier_idno
        if code not in cache:
            cache[code] = Partner.objects.filter(fiscal_code=code).values_list("id", flat=True).first()
        return cache[code]

    class Meta:
        model = IncomingInvoice
        exclude = ["xml"]


class DocumentSerializer(serializers.ModelSerializer):
    lines = LineSerializer(many=True, required=False)
    efactura = serializers.SerializerMethodField()
    partner_name = serializers.CharField(source="partner.name", read_only=True, default="")
    warehouse_name = serializers.CharField(source="warehouse.name", read_only=True, default="")
    to_warehouse_name = serializers.CharField(source="to_warehouse.name", read_only=True, default="")
    money_account_name = serializers.CharField(source="money_account.name", read_only=True, default="")
    contract_name = serializers.CharField(source="contract.name", read_only=True, default="")
    contract_kind = serializers.CharField(source="contract.kind", read_only=True, default="")
    money_account_kind = serializers.CharField(source="money_account.kind", read_only=True, default="")
    margins = serializers.SerializerMethodField()
    seller_name = serializers.SerializerMethodField()
    incoming = serializers.SerializerMethodField()
    stage = serializers.SerializerMethodField()
    expense = serializers.SerializerMethodField()
    owed = serializers.SerializerMethodField()
    rate_name = serializers.SerializerMethodField()

    class Meta:
        model = Document
        fields = [
            "id", "company", "doc_type", "number", "date", "due_date", "partner", "partner_name", "warehouse",
            "warehouse_name", "to_warehouse", "to_warehouse_name", "money_account", "money_account_name",
            "to_money_account", "category", "efactura", "status", "total", "vat_total", "note", "paid", "is_auto", "source", "lines",
            "margins", "seller", "seller_name", "contract", "contract_name", "contract_kind",
            "money_account_kind", "posted_at", "created_at", "currency", "amount_currency", "rate", "rate_manual", "rate_type",
            "details", "incoming",
            "flow", "stage", "expense", "owed", "rate_name",
        ]
        # Cursul se scrie doar la documentul de marfa cu „curs manual”; altfel il pune serverul.
        read_only_fields = ["number", "status", "vat_total", "paid", "is_auto", "posted_at", "created_at", "flow"]

    def validate_details(self, value):
        from documents.details import clean, keep_cost_links

        # Legatura unui rand de cheltuiala cu factura din e-Factura o pune doar efactura.costs.link; la salvarea
        # documentului ramane doar pe randurile care o aveau deja.
        before = (self.instance.details or {}) if self.instance is not None else {}
        return keep_cost_links(clean(value), before)

    def validate(self, data):
        partner = data.get("partner", getattr(self.instance, "partner", None))
        contract = data.get("contract", getattr(self.instance, "contract", None))
        if contract is not None and (partner is None or contract.partner_id != partner.pk):
            if "partner" in data and "contract" not in data:
                # Partenerul s-a schimbat: contractul vechi nu mai e valabil.
                data["contract"] = None
            else:
                raise BusinessError("Contractul ales nu este al acestui partener.")
        # Cine trimite doar bifa veche „curs manual” primeste tipul de curs potrivit ei.
        if "rate_type" not in data and "rate_manual" in data:
            data["rate_type"] = "manual" if data["rate_manual"] else ""
        return data

    def get_margins(self, doc):
        """Costul si marja pe linie, doar pentru cine vede banii si doar la vanzari inregistrate."""
        from insights.profit import SALES, line_margins

        from .access import can_view

        request = self.context.get("request")
        if not request or doc.doc_type not in SALES or doc.status == Document.DRAFT or not can_view(request.user, "treasury"):
            return None
        return {str(key): value for key, value in line_margins(doc).items()}

    def get_rate_name(self, doc):
        """Tipul de curs al documentului in valuta, cu numele lui („BNM”, „maib vinde”); gol la lei."""
        from insights import rate_types

        if not doc.currency or doc.currency == "MDL" or not doc.rate_type:
            return ""
        names = self.root.__dict__.get("_rate_names")
        if names is None:
            names = {row["key"]: row["name"] for row in rate_types.catalog()}
            self.root.__dict__["_rate_names"] = names
        return "scris de mână" if doc.rate_type == rate_types.MANUAL else names.get(doc.rate_type, doc.rate_type)

    def get_owed(self, doc):
        """Cat a ramas neplatit din factura; gol la celelalte documente. Se socoteste o data pe cerere."""
        if doc.doc_type != "invoice" or doc.status == Document.DRAFT or doc.paid or doc.partner_id is None:
            return None
        cache = self.root.__dict__.get("_owed")
        if cache is None:
            from partners.services import owed_map

            cache = owed_map(None if getattr(self.root, "many", False) else [doc.partner_id])
            self.root.__dict__["_owed"] = cache
        return f"{cache.get(doc.pk, 0):.2f}"

    def get_stage(self, doc):
        """Eticheta de stare: Ciornă, La depozit, Scanat, Înregistrat, Finalizat."""
        from documents import flow
        from sync1c.models import ExchangeItem

        if doc.status == Document.DRAFT or doc.doc_type not in flow.FLOW_TYPES:
            return flow.stage(doc)
        # Documentele ajunse in 1C se citesc o data pe cerere, nu pentru fiecare rand al jurnalului.
        cache = self.root.__dict__.setdefault("_in_1c", None)
        if cache is None:
            cache = set(ExchangeItem.objects.filter(kind="document", state=ExchangeItem.CONFIRMED).values_list("object_id", flat=True))
            self.root.__dict__["_in_1c"] = cache
        try:
            numbered = bool(doc.einvoice.number)
        except EInvoice.DoesNotExist:
            numbered = False
        return flow.stage(doc, in_1c=doc.pk in cache, numbered=numbered)

    def get_expense(self, doc):
        """Cheltuiala aditionala a facturii, in lei: cea inregistrata sau, la ciorna, cea calculata."""
        from documents.services import EXPENSE, expense_of

        if doc.doc_type != "invoice":
            return None
        if doc.status != Document.DRAFT:
            child = doc.derived.filter(doc_type=EXPENSE).first()
            return {"total": f"{child.total:.2f}", "document": child.id, "number": child.number} if child else None
        try:
            data = expense_of(doc)
        except BusinessError:
            return None
        return {"total": f"{data['total']:.2f}", "document": None, "number": ""} if data else None

    def get_incoming(self, doc):
        """e-Factura primita din care a fost creata intrarea, cu datele ei."""
        if doc.doc_type != "receipt":
            return None
        item = doc.incominginvoice_set.first()
        if item is None:
            return None
        return {
            "id": item.id, "seria": item.seria, "number": item.number, "issued_on": item.issued_on,
            "supplier_name": item.supplier_name, "supplier_idno": item.supplier_idno,
            "total": f"{item.total:.2f}", "vat_total": f"{item.vat_total:.2f}", "lines": item.lines.count(),
        }

    def get_efactura(self, doc):
        try:
            item = doc.einvoice
        except EInvoice.DoesNotExist:
            return None
        return {
            "state": item.state,
            "label": item.status_label,
            "active": item.is_active,
            "seria": item.seria,
            "number": item.number,
            "message": item.message,
        }

    @staticmethod
    def _save_lines(doc, lines):
        from documents.services import apply_serial_costs

        for data in lines:
            numbers = data.pop("serial_numbers", [])
            costs = data.pop("serial_costs", None) or [None] * len(numbers)
            line = DocumentLine.objects.create(document=doc, **data)
            LineSerial.objects.bulk_create(LineSerial(line=line, number=number, cost=cost) for number, cost in zip(numbers, costs))
            apply_serial_costs(line)

    def get_seller_name(self, doc):
        return (doc.seller.get_full_name() or doc.seller.username) if doc.seller_id else ""

    @transaction.atomic
    def create(self, validated):
        request = self.context.get("request")
        if request and request.user.is_authenticated and (not validated.get("seller") or not self._may_assign(request)):
            # Vanzatorul obisnuit vinde doar in numele lui; contabilul si administratorul atribuie altcuiva.
            validated["seller"] = request.user
        lines = validated.pop("lines", [])
        doc = Document(**validated)
        self._money(doc)
        doc.save()
        self._save_lines(doc, lines)
        return doc

    @staticmethod
    def _money(doc):
        """Documentele de bani: suma in valuta, cursul zilei si suma in lei se calculeaza la fiecare salvare."""
        from cash.services import apply_currency
        from documents.registry import get_handler

        handler = get_handler(doc.doc_type)
        if handler.uses_money:
            apply_currency(doc)
        elif handler.uses_lines:
            from documents.services import apply_rate

            apply_rate(doc, strict=False)

    @staticmethod
    def _may_assign(request):
        from .access import can_view

        return can_view(request.user, "treasury")

    @transaction.atomic
    def update(self, doc, validated):
        request = self.context.get("request")
        if "seller" in validated and validated["seller"] != doc.seller and not (request and self._may_assign(request)):
            raise BusinessError("Doar contabilul sau administratorul schimbă vânzătorul documentului.")
        if doc.status != Document.DRAFT or doc.is_auto:
            raise BusinessError("Doar ciornele pot fi modificate.")
        if doc.flow:
            raise BusinessError("Documentul este la depozit. Adu-l înapoi ca să-l modifici.")
        lines = validated.pop("lines", None)
        for field, value in validated.items():
            setattr(doc, field, value)
        self._money(doc)
        doc.save()
        if lines is not None:
            doc.lines.all().delete()
            self._save_lines(doc, lines)
        return doc


class DocumentListSerializer(DocumentSerializer):
    """Jurnalele arata doar antetul; randurile vin cand se deschide documentul."""

    class Meta(DocumentSerializer.Meta):
        fields = [name for name in DocumentSerializer.Meta.fields if name not in ("lines", "margins", "incoming", "expense")]
