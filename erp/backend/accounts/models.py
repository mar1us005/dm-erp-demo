"""Conturi: sesiuni pe dispozitiv, verificare in doi pasi, istoric de conectari, jurnal de schimbari, trafic."""
from django.conf import settings
from django.db import models

USER = settings.AUTH_USER_MODEL


class DeviceSession(models.Model):
    """O conectare de pe un dispozitiv. Cheia se pastreaza doar ca amprenta SHA-256."""

    user = models.ForeignKey(USER, on_delete=models.CASCADE, related_name="device_sessions")
    key_hash = models.CharField(max_length=64, unique=True)
    created_at = models.DateTimeField(auto_now_add=True)
    last_seen = models.DateTimeField()
    ip = models.GenericIPAddressField(null=True, blank=True)
    user_agent = models.CharField(max_length=300, blank=True)
    # Codul tinut minte de browser pe aparat si denumirea data de administrator („Casa 1”).
    device = models.CharField(max_length=64, blank=True, default="", db_index=True)
    name = models.CharField(max_length=60, blank=True, default="")
    # Ecran blocat: pana la parola, sesiunea primeste doar deblocarea si iesirea.
    locked = models.BooleanField(default=False)
    lock_failures = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["-last_seen"]


class DeviceName(models.Model):
    """Denumirea unui aparat ramane si dupa ce sesiunea lui se inchide."""

    device = models.CharField(max_length=64, unique=True)
    name = models.CharField(max_length=60)


class AccountSecurity(models.Model):
    user = models.OneToOneField(USER, on_delete=models.CASCADE, related_name="security")
    totp_secret = models.CharField(max_length=64, blank=True)
    totp_enabled = models.BooleanField(default=False)
    totp_last_step = models.BigIntegerField(default=0)
    failed_logins = models.PositiveIntegerField(default=0)
    locked_until = models.DateTimeField(null=True, blank=True)


class LoginEvent(models.Model):
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    username = models.CharField(max_length=150)
    user = models.ForeignKey(USER, null=True, blank=True, on_delete=models.SET_NULL)
    ok = models.BooleanField(default=False)
    reason = models.CharField(max_length=80, blank=True)
    ip = models.GenericIPAddressField(null=True, blank=True)
    user_agent = models.CharField(max_length=300, blank=True)
    device = models.CharField(max_length=60, blank=True, default="")

    class Meta:
        ordering = ["-id"]


class ChangeEntry(models.Model):
    """Cine a schimbat ce: valorile vechi si noi ale fiecarui camp."""

    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    user = models.ForeignKey(USER, null=True, blank=True, on_delete=models.SET_NULL)
    action = models.CharField(max_length=20)
    model = models.CharField(max_length=60, db_index=True)
    object_id = models.CharField(max_length=40, blank=True)
    title = models.CharField(max_length=200, blank=True)
    changes = models.JSONField(default=dict, blank=True)
    ip = models.GenericIPAddressField(null=True, blank=True)
    device = models.CharField(max_length=60, blank=True, default="")

    class Meta:
        ordering = ["-id"]


class TrafficDay(models.Model):
    day = models.DateField()
    username = models.CharField(max_length=150, blank=True)
    requests = models.PositiveIntegerField(default=0)
    errors = models.PositiveIntegerField(default=0)
    total_ms = models.BigIntegerField(default=0)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["day", "username"], name="uniq_traffic_day_user")]


class SecuritySetting(models.Model):
    key = models.CharField(max_length=60, unique=True)
    value = models.JSONField(default=None, null=True)

    @classmethod
    def get(cls, key, default=None):
        from django.core.cache import cache

        cached = cache.get(f"dm-setting:{key}", cls)
        if cached is cls:
            row = cls.objects.filter(key=key).first()
            cached = None if row is None else row.value
            cache.set(f"dm-setting:{key}", cached, 30)
        return default if cached is None else cached

    @classmethod
    def put(cls, key, value):
        from django.core.cache import cache

        cls.objects.update_or_create(key=key, defaults={"value": value})
        cache.delete(f"dm-setting:{key}")


class DisplayPreference(models.Model):
    """Setarile de afisare ale utilizatorului (tema, marimea, densitatea...). Pe server, ca sa fie aceleasi
    de pe orice calculator din retea."""

    user = models.OneToOneField(USER, on_delete=models.CASCADE, related_name="display")
    data = models.JSONField(default=dict, blank=True)
    updated_at = models.DateTimeField(auto_now=True)
