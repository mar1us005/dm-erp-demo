"""Legatura cu 1C 7.7 prin OLE, impartita pe teme: com (baza), catalogs, documents, bank.
Restul programului importa de aici, ca inainte: from sync1c.onec import V77Connector, OneCError."""
from .bank import BankMixin
from .catalogs import CatalogsMixin
from .com import ACCOUNT_CODE, COMPANY_ACCOUNTS, ELEMENT_CODE, SUBCONTO_KIND, CodeTaken, OneCBase, OneCError, account_code
from .documents import DocumentsMixin

__all__ = ["ACCOUNT_CODE", "COMPANY_ACCOUNTS", "ELEMENT_CODE", "SUBCONTO_KIND", "CodeTaken", "OneCError", "V77Connector", "account_code"]


class V77Connector(CatalogsMixin, DocumentsMixin, BankMixin, OneCBase):
    """Conectorul 1C: legatura de baza plus nomenclatoarele, documentele si banca."""
