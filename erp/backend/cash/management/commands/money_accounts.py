"""Pune in ordine conturile si casele: contul principal, o casa in toate valutele, fara conturi nefolosite.

Fara --apply doar arata ce ar face. Un cont cu miscari, documente sau extrase nu se sterge niciodata.
Exemplu: python manage.py money_accounts --main 0001 --cash "Casa oficiu" --currencies MDL,USD,EUR --apply
"""
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from bank import maib
from bank.maib import account_label
from bank.models import BankImport
from cash.models import MoneyAccount, MoneyMove
from documents.models import Document


def used(account):
    return (
        MoneyMove.objects.filter(account=account).exists()
        or Document.objects.filter(money_account=account).exists()
        or Document.objects.filter(to_money_account=account).exists()
        or BankImport.objects.filter(account=account).exists()
    )


class Command(BaseCommand):
    help = "Contul principal, casa in toate valutele si stergerea conturilor nefolosite."
    transport = None  # testele dau aici o banca falsa

    def add_arguments(self, parser):
        parser.add_argument("--main", required=True, help="Ultimele cifre ale IBAN-ului contului principal.")
        parser.add_argument("--cash", default="Casa oficiu")
        parser.add_argument("--currencies", default="MDL,USD,EUR")
        parser.add_argument("--apply", action="store_true")

    @transaction.atomic
    def handle(self, *args, **options):
        say = self.stdout.write
        if maib.is_configured():
            # Intai lista proaspata din maib: cardurile se marcheaza, conturile lipsa se adauga.
            try:
                maib.link_accounts(maib.maib_company(), self.transport)
            except Exception as error:  # fara banca se lucreaza cu ce e deja in DM
                say(f"maib nu a raspuns ({error}); lucrez cu conturile din DM.")
        banks = list(MoneyAccount.objects.filter(kind="bank").order_by("id"))
        main = [a for a in banks if a.iban.replace(" ", "").endswith(options["main"])]
        if len(main) != 1:
            raise CommandError(f"Contul principal ...{options['main']} trebuie sa fie unul singur; gasite: {len(main)}.")
        main = main[0]
        refs = {}
        for account in banks:
            if account.bank_ref:
                refs.setdefault(account.bank_ref, []).append(account)
        # De sters: conturile bancare nelegate de maib si dublurile de card fara IBAN ale unui cont care exista deja.
        remove = [
            account for account in banks
            if not account.bank_ref or (len(refs[account.bank_ref]) > 1 and account.bank_group == "Card" and not account.iban)
        ]
        for account in banks:
            if account in remove:
                continue
            name = account_label(account.currency_list[0], account.iban, account.bank_ref, account.is_card)
            if account.pk == main.pk:
                name += " (principal)"
            if account.name != name:
                say(f"redenumesc {account.name!r} -> {name!r}")
                account.name = name
                account.save(update_fields=["name"])
        cash = list(MoneyAccount.objects.filter(kind="cash").order_by("-is_default", "id"))
        currencies = [code.strip().upper() for code in options["currencies"].split(",") if code.strip()]
        if cash:
            office = cash[0]
            say(f"casa {office.name!r} -> {options['cash']!r}, valute {', '.join(currencies)}")
            office.name, office.currencies, office.is_default = options["cash"], currencies, False
            office.save()
            remove += cash[1:]
        else:
            say(f"creez casa {options['cash']!r}, valute {', '.join(currencies)}")
            MoneyAccount.objects.create(company=main.company, kind="cash", name=options["cash"], currencies=currencies)
        main.refresh_from_db()
        if not main.is_default:
            say(f"contul principal pentru plati: {main.name}")
            main.is_default = True
            main.save()
        for account in remove:
            if used(account):
                say(f"PASTREZ {account.name!r}: are miscari, documente sau extrase")
            else:
                say(f"sterg {account.name!r} (nefolosit)")
                account.delete()
        if options["apply"]:
            say("Gata.")
        else:
            transaction.set_rollback(True)
            say("Doar proba: nimic salvat. Ruleaza din nou cu --apply.")
