"""Regulile contabile ale extraselor: conditiile, aplicarea de sus in jos, factura achitata si transferurile proprii."""
import re
import unicodedata
from datetime import timedelta
from decimal import Decimal

from django.db.models import Sum

from cash.models import MoneyAccount
from core.models import Company
from documents.models import Document

from .models import BankLine, BankRule

ACTIVE = (Document.POSTED, Document.PROTECTED)
# Transferul intre conturile proprii, ca in procesarea din 1C (comentata acolo): 245.1, ДенежныеСредства 6.
TRANSFER_ACCOUNT, TRANSFER_SUB = "245.1", ("ДенежныеСредства", "6")
RESULT_FIELDS = ("corr_account", "sub_kind", "sub_code", "sub2_kind", "sub2_code", "cashflow_code")


def plain(value):
    text = unicodedata.normalize("NFKD", value or "").encode("ascii", "ignore").decode().lower()
    return re.sub(r"\s+", " ", text).strip() or (value or "").lower()


def text_matches(words, text):
    """a|b: oricare din cuvinte; a&b: toate. Fara diacritice si fara majuscule."""
    words = (words or "").strip()
    if not words:
        return True
    haystack = f"{plain(text)} {(text or '').lower()}"
    if "&" in words:
        return all(plain(part) in haystack for part in words.split("&") if part.strip())
    return any(plain(part) and plain(part) in haystack for part in words.split("|"))


def matches(rule, line, account=None):
    account = account or line.bank_import.account
    if not rule.active:
        return False
    if rule.direction == BankRule.IN and line.amount <= 0 or rule.direction == BankRule.OUT and line.amount >= 0:
        return False
    if rule.account_id and rule.account_id != account.id:
        return False
    if rule.fiscal_code and rule.fiscal_code != line.fiscal_code:
        return False
    if rule.iban and rule.iban.replace(" ", "").upper() != (line.iban or "").upper():
        return False
    if rule.partner_id and rule.partner_id != line.partner_id:
        return False
    if rule.with_partner and not line.partner_id:
        return False
    amount = abs(line.amount)
    if rule.amount_min is not None and amount < rule.amount_min or rule.amount_max is not None and amount > rule.amount_max:
        return False
    return text_matches(rule.words, f"{line.purpose} {line.counterparty}")


def rules():
    return list(BankRule.objects.filter(active=True).select_related("category", "set_partner", "contract"))


def apply_rules(line, account=None, all_rules=None):
    """Fiecare regula potrivita completeaza doar ce a ramas gol; ce a ales omul nu se atinge."""
    account = account or line.bank_import.account
    for rule in all_rules if all_rules is not None else rules():
        if not matches(rule, line, account):
            continue
        used = False
        if rule.set_partner_id and not line.partner_id:
            line.partner = rule.set_partner
            used = True
        if rule.corr_account and not line.corr_account:
            for field in RESULT_FIELDS:
                setattr(line, field, getattr(rule, field) or getattr(line, field))
            used = True
        elif rule.cashflow_code and not line.cashflow_code:
            line.cashflow_code = rule.cashflow_code
        # Articolul de cheltuieli doar la plati fara partener (ca inainte), cel de venit doar la incasari.
        kind = "income" if line.amount > 0 else "expense"
        only_opex = kind == "expense" and line.partner_id and not rule.corr_account
        if rule.category_id and not line.category_id and rule.category.kind == kind and not only_opex:
            line.category = rule.category
            used = True
        if rule.contract_id and not line.contract_id and rule.contract.partner_id == line.partner_id:
            line.contract = rule.contract
            used = True
        if rule.transfer and not line.transfer:
            line.transfer = True
            used = True
        if used and line.rule_id is None:
            line.rule = rule
    return line


def own_ibans():
    return {a.iban.replace(" ", "").upper() for a in MoneyAccount.objects.exclude(iban="")}


def own_fiscal_codes():
    return {c.fiscal_code for c in Company.objects.exclude(fiscal_code="")}


def detect_transfer(line, account):
    """Bani intre conturile proprii: IBAN-ul contrapartidei e al nostru sau codul fiscal e al firmei."""
    iban = (line.iban or "").upper()
    own_iban = iban and iban in own_ibans() and iban != account.iban.replace(" ", "").upper()
    if own_iban or (line.fiscal_code and line.fiscal_code in own_fiscal_codes()):
        line.transfer = True
    if line.transfer:
        if not line.corr_account:
            line.corr_account = TRANSFER_ACCOUNT
            line.sub_kind, line.sub_code = TRANSFER_SUB
        line.partner = None
    return line


def find_pair(line, account):
    """Randul pereche din celalalt cont propriu: aceeasi suma cu semn opus, in 2 zile (la aceeasi valuta)."""
    candidates = BankLine.objects.filter(
        transfer=True, pair__isnull=True, date__range=(line.date - timedelta(days=2), line.date + timedelta(days=2)),
    ).exclude(bank_import__account=account).exclude(pk=line.pk).select_related("bank_import__account")
    same_currency = []
    other = []
    for item in candidates:
        if (item.amount > 0) == (line.amount > 0):
            continue
        if item.bank_import.account.currency_list[0] == account.currency_list[0]:
            if abs(item.amount) == abs(line.amount):
                same_currency.append(item)
        else:
            other.append(item)
    found = same_currency or other
    return min(found, key=lambda item: abs((item.date - line.date).days)) if found else None


def remaining(invoice):
    payments = Document.objects.filter(source=invoice, doc_type__in=("cash_in", "cash_out"), status__in=ACTIVE)
    paid = payments.aggregate(s=Sum("total"))["s"]
    return invoice.total - (paid or Decimal("0"))


def guess_invoice(line):
    """Factura achitata: numarul ei in destinatia platii, altfel singura factura neachitata cu restul egal cu suma."""
    if not line.partner_id:
        return None
    doc_type = "invoice" if line.amount > 0 else "receipt"
    open_docs = Document.objects.filter(doc_type=doc_type, partner_id=line.partner_id, status__in=ACTIVE, paid=False)
    open_docs = list(open_docs.order_by("date", "id"))
    text = plain(line.purpose)
    for doc in open_docs:
        number = plain(doc.number)
        digits = re.sub(r"\D", "", doc.number or "").lstrip("0")
        by_digits = digits and re.search(rf"(?<!\d)0*{digits}(?!\d)", text) and re.search(r"fac|fact|cont|invoice|nr", text)
        if number and (number in text or by_digits):
            return doc
    amount = abs(line.amount)
    exact = [doc for doc in open_docs if remaining(doc) == amount]
    return exact[0] if len(exact) == 1 else None


def open_lines(exclude=None):
    """Randurile inca nerezolvate (nici inregistrate, nici in 1C), pe care o regula noua le poate completa."""
    lines = BankLine.objects.filter(state__in=(BankLine.NEW, BankLine.READY), bank_import__account__kind="bank").exclude(onec_state="in1c")
    return lines.exclude(pk=exclude.pk) if exclude is not None else lines


LEARNED_ORDER, ONEC_ORDER = 40, 60


def learn(line, by="fiscal", words="", user=None):
    """Regula noua din alegerile facute pe un rand: dupa codul fiscal sau dupa textul din destinatie."""
    if not (line.corr_account or line.category_id or line.partner_id):
        raise ValueError("Rândul nu are încă nimic ales de ținut minte.")
    rule = BankRule(order=LEARNED_ORDER, source=BankRule.LEARNED, direction=BankRule.IN if line.amount > 0 else BankRule.OUT)
    if by == "fiscal" and line.fiscal_code:
        rule.fiscal_code = line.fiscal_code
        rule.name = f"{line.partner.name if line.partner_id else line.counterparty} ({line.fiscal_code})"
    else:
        rule.words = (words or " ".join(plain(line.purpose).split()[:3])).strip()[:300]
        if not rule.words:
            raise ValueError("Scrie textul după care se recunoaște plata.")
        rule.name = f"„{rule.words}”"
        rule.set_partner = line.partner
    for field in RESULT_FIELDS:
        setattr(rule, field, getattr(line, field))
    rule.category = line.category
    rule.contract = line.contract
    rule.transfer = line.transfer
    rule.name = rule.name[:120]
    rule.save()
    return rule, reapply(rule, exclude=line)


def reapply(rule, exclude=None):
    """Regula noua sau schimbata se aplica pe randurile nerezolvate pe care le prinde, peste propunerile automate."""
    from .journal import fill, is_ready

    changed = 0
    for line in open_lines(exclude).select_related("bank_import__account", "partner", "category", "contract"):
        if not matches(rule, line):
            continue
        if rule.corr_account:
            for field in RESULT_FIELDS:
                setattr(line, field, getattr(rule, field))
        if rule.set_partner_id:
            line.partner = rule.set_partner
        if rule.category_id:
            line.category = rule.category
        if rule.contract_id:
            line.contract = rule.contract
        line.rule = rule
        fill(line)
        line.state = BankLine.READY if is_ready(line) else BankLine.NEW
        line.save()
        changed += 1
    return changed


def preview(rule, days=120):
    """Ce randuri din ultimele zile ar prinde regula, inainte de a o salva."""
    from datetime import date

    lines = BankLine.objects.filter(date__gte=date.today() - timedelta(days=days)).select_related("bank_import__account", "partner")
    found = [line for line in lines.order_by("-date", "-id") if matches(rule, line)]
    return {"count": len(found), "lines": [
        {"id": line.id, "date": str(line.date), "amount": f"{line.amount:.2f}",
         "counterparty": line.partner.name if line.partner_id else line.counterparty,
         "purpose": line.purpose[:120], "corr_account": line.corr_account}
        for line in found[:20]
    ]}


def import_onec(rows, company):
    """Regulile contabilului din 1C (КБ_НастройкаОперации): textele din comentariu trebuie sa fie toate in destinatie;
    contul contrapartidei e o regula separata. Regulile aduse inainte din 1C se inlocuiesc."""
    from sync1c.models import ExchangeItem

    # Regulile raman in DM: o preluare noua (si din alta baza 1C) adauga doar ce lipseste, nu sterge nimic.
    accounts = {a.onec_code: a for a in MoneyAccount.objects.exclude(onec_code="")}
    created = 0

    def add(**fields):
        key = {name: fields.get(name, "") for name in ("words", "iban", "corr_account", "sub_kind", "sub_code")}
        if BankRule.objects.filter(source=BankRule.ONEC, **key).exists():
            return 0
        BankRule.objects.create(**fields)
        return 1

    for index, row in enumerate(rows):
        base = {
            "order": ONEC_ORDER, "source": BankRule.ONEC, "corr_account": row["corr"],
            "account": accounts.get(row.get("account_code") or ""), "sub2_kind": row["sub2"]["kind"], "sub2_code": row["sub2"]["code"],
        }
        if row["sub"]["kind"] == "Контрагенты":
            item = ExchangeItem.objects.filter(company=company, kind="partner", code_1c=row["sub"]["code"]).first()
            base["set_partner_id"] = item.object_id if item else None
        elif not row.get("by_fiscal"):
            base.update(sub_kind=row["sub"]["kind"], sub_code=row["sub"]["code"])
        name = f"1C {row.get('number') or index + 1}: {row['corr']} {row['sub']['name']}".strip()[:120]
        comments = [c for c in row["comments"] if c]
        if comments:
            created += add(name=name, words="&".join(comments)[:300], **base)
        for iban in [c for c in row["accounts"] if c]:
            created += add(name=f"{name} · {iban}"[:120], iban=iban.replace(" ", "").upper()[:34], **base)
    if created:
        # Regulile contabilului din 1C sunt cele bune: cele de baza din DM pentru comisioane si taxe se opresc
        # (raman doar 221.1 / 521.1 pentru partener). Se pot reporni din lista.
        BankRule.objects.filter(source=BankRule.DM, active=True, with_partner=False).exclude(corr_account="").update(active=False)
    return created


def partner_from_line(line, use_sfs=True):
    """Partener nou din contrapartida randului: nume, cod fiscal, IBAN; datele se completeaza de la SFS daca se poate."""
    from partners.models import Partner

    if line.partner_id:
        return line.partner
    if line.fiscal_code and Partner.objects.filter(fiscal_code=line.fiscal_code).exists():
        return Partner.objects.filter(fiscal_code=line.fiscal_code).first()
    name = (line.counterparty or line.fiscal_code or "Partener nou")[:200]
    data = {"name": name, "fiscal_code": line.fiscal_code[:20], "iban": line.iban[:34]}
    if use_sfs and line.fiscal_code:
        try:
            from efactura.services import is_configured, taxpayer_info

            if is_configured():
                info = taxpayer_info(line.fiscal_code)
                data.update(name=(info.get("name") or data["name"])[:200], address=(info.get("address") or "")[:250],
                            vat_code=(info.get("vat_code") or "")[:20])
        except Exception:  # fara SFS partenerul se creeaza din datele bancii
            pass
    return Partner.objects.create(**data)
