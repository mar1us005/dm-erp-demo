import uuid

from django.db import models


class ExchangePackage(models.Model):
    company = models.ForeignKey("core.Company", on_delete=models.PROTECT)
    number = models.PositiveIntegerField()
    format = models.CharField(max_length=10, default="neutral")
    xml = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-number"]
        constraints = [models.UniqueConstraint(fields=["company", "number"], name="uniq_package_number")]


class ExchangeItem(models.Model):
    """Un obiect transferat in 1C. uid ramane acelasi, deci reluarea nu creeaza dubluri in 1C."""

    PENDING, SENT, CONFIRMED, ERROR = "pending", "sent", "confirmed", "error"

    company = models.ForeignKey("core.Company", on_delete=models.CASCADE)
    kind = models.CharField(max_length=20)
    object_id = models.PositiveBigIntegerField()
    label = models.CharField(max_length=250, blank=True)
    uid = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    version = models.PositiveIntegerField(default=0)
    payload_hash = models.CharField(max_length=64, blank=True)
    state = models.CharField(max_length=10, default=PENDING)
    package = models.ForeignKey(ExchangePackage, null=True, blank=True, on_delete=models.SET_NULL)
    code_1c = models.CharField(max_length=50, blank=True)
    message = models.CharField(max_length=500, blank=True)
    # Ce a citit DM inapoi din 1C dupa inregistrare si ce nu se potriveste cu ce astepta: {actual, problems, time}.
    readback = models.JSONField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["company", "kind", "object_id"], name="uniq_exchange_item")]
        indexes = [models.Index(fields=["company", "state"])]


class SyncJob(models.Model):
    """O cerere din aplicatie, executata de agentul care comanda 1C."""

    QUEUED, RUNNING, DONE, ERROR = "queued", "running", "done", "error"

    company = models.ForeignKey("core.Company", on_delete=models.CASCADE)
    action = models.CharField(max_length=10)
    state = models.CharField(max_length=10, default=QUEUED)
    message = models.CharField(max_length=500, blank=True)
    result = models.JSONField(default=dict, blank=True)
    params = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    finished_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-id"]


class OneCBalance(models.Model):
    """Soldul contabil din 1C (contul 217) pe cod de produs, citit la ultima sincronizare."""

    code = models.CharField(max_length=50, unique=True)
    qty = models.DecimalField(max_digits=18, decimal_places=3)
    amount = models.DecimalField(max_digits=18, decimal_places=2)
    read_at = models.DateTimeField()


class OneCPartnerBalance(models.Model):
    """Datoriile din contabilitatea 1C pe partener: clientul ne datoreaza (221), noi datoram furnizorului (521)."""

    code = models.CharField(max_length=50, unique=True)
    receivable = models.DecimalField(max_digits=18, decimal_places=2, default=0)
    payable = models.DecimalField(max_digits=18, decimal_places=2, default=0)
    read_at = models.DateTimeField()


class SyncConflict(models.Model):
    """O diferenta gasita la sincronizare, care asteapta alegerea operatorului."""

    NEW_IN_1C, SAME_NAME, NAME_CHANGED, CODE_TAKEN = "new_in_1c", "same_name", "name_changed", "code_taken"

    company = models.ForeignKey("core.Company", on_delete=models.CASCADE)
    kind = models.CharField(max_length=20)
    product = models.ForeignKey("catalog.Product", null=True, blank=True, on_delete=models.CASCADE)
    code_1c = models.CharField(max_length=50, blank=True)
    name_1c = models.CharField(max_length=250, blank=True)
    data = models.JSONField(default=dict, blank=True)
    resolved = models.BooleanField(default=False)
    choice = models.CharField(max_length=20, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["id"]
        indexes = [models.Index(fields=["company", "resolved"])]
