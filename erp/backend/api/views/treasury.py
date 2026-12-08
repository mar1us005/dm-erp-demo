from rest_framework import viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from cash.models import Category, MoneyAccount
from cash.services import account_statement
from core.exceptions import BusinessError

from .. import serializers as s
from ..access import needs
from .common import statement_response


class CategoryViewSet(viewsets.ModelViewSet):
    permission_classes = [needs("treasury", read="any")]
    queryset = Category.objects.all()
    serializer_class = s.CategorySerializer

    def perform_update(self, serializer):
        from sync1c.services import queue_category

        queue_category(serializer.save())

    def perform_destroy(self, category):
        """Un articol folosit in documente sau deja trimis in 1C ramane; se poate doar redenumi."""
        from documents.models import Document
        from sync1c.models import ExchangeItem

        used = Document.objects.filter(category=category).count()
        if used:
            raise BusinessError(f"Articolul este folosit în {used} documente și nu se poate șterge. Poți să-l redenumești.")
        if ExchangeItem.objects.filter(kind="category", object_id=category.pk).exclude(code_1c="").exists():
            raise BusinessError("Articolul este deja în 1C și nu se poate șterge din DM.")
        ExchangeItem.objects.filter(kind="category", object_id=category.pk).delete()
        category.delete()

    @action(detail=True, methods=["post"])
    def merge(self, request, pk=None):
        """Uneste o dublura in alt articol: documentele, regulile si randurile de extras trec la el, dublura se sterge."""
        from django.db import transaction

        from bank.models import BankLine, BankRule
        from documents.models import Document
        from sync1c.models import ExchangeItem

        twin = self.get_object()
        keep = Category.objects.filter(pk=request.data.get("into") or 0).first()
        if keep is None or keep.pk == twin.pk:
            raise BusinessError("Alege articolul în care se unește.")
        if keep.kind != twin.kind:
            raise BusinessError("Un venit nu se poate uni cu o cheltuială.")
        if ExchangeItem.objects.filter(kind="category", object_id=twin.pk).exclude(code_1c="").exists():
            raise BusinessError("Articolul este deja în 1C; unește-l invers, păstrându-l pe acesta.")
        with transaction.atomic():
            moved = Document.objects.filter(category=twin).update(category=keep)
            BankRule.objects.filter(category=twin).update(category=keep)
            BankLine.objects.filter(category=twin).update(category=keep)
            ExchangeItem.objects.filter(kind="category", object_id=twin.pk).delete()
            twin.delete()
        return Response({"moved": moved, "into": keep.pk})


class MoneyAccountViewSet(viewsets.ModelViewSet):
    permission_classes = [needs("treasury", read="any")]
    queryset = MoneyAccount.objects.all()
    serializer_class = s.MoneyAccountSerializer

    def perform_destroy(self, account):
        """Se sterge doar un cont pe care nu s-a lucrat: fara documente, fara extrase si nelegat de banca."""
        from django.db.models import Q

        from bank.models import BankDay, BankImport, OneCBankRow
        from cash.models import MoneyMove
        from documents.models import Document

        used = Document.objects.filter(Q(money_account=account) | Q(to_money_account=account)).count()
        if used or MoneyMove.objects.filter(account=account).exists():
            raise BusinessError(f"Contul este folosit în {used} documente și nu se poate șterge.")
        if account.bank_ref or BankImport.objects.filter(account=account).exists() or BankDay.objects.filter(account=account).exists() \
                or OneCBankRow.objects.filter(account=account).exists():
            raise BusinessError("Contul este legat de bancă sau are extrase și nu se poate șterge.")
        account.delete()

    @action(detail=True, methods=["get"], permission_classes=[needs("treasury")])
    def statement(self, request, pk=None):
        params = request.query_params
        return statement_response(account_statement(self.get_object(), params.get("date_from"), params.get("date_to")))
