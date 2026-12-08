from rest_framework import viewsets

from core.models import Company

from .. import serializers as s
from ..access import needs


class CompanyViewSet(viewsets.ModelViewSet):
    permission_classes = [needs("admin", read="any")]
    queryset = Company.objects.all()
    serializer_class = s.CompanySerializer

    def perform_create(self, serializer):
        """O firma noua porneste cu o casa in lei, un depozit real si depozitul virtual 1C."""
        from cash.models import MoneyAccount
        from catalog.models import Warehouse

        company = serializer.save()
        MoneyAccount.objects.create(company=company, name="Casa", kind="cash", currencies=["MDL"], is_default=True)
        Warehouse.objects.create(company=company, name="Depozit principal", kind=Warehouse.REAL, is_default=True)
        Warehouse.objects.create(company=company, name="Depozit 1C", kind=Warehouse.ONEC)

    def perform_destroy(self, company):
        from core.exceptions import BusinessError
        from documents.models import Document

        if Document.objects.filter(company=company).exists() or Company.objects.count() == 1:
            raise BusinessError("Firma are documente sau e singura; nu se poate șterge.")
        company.delete()
