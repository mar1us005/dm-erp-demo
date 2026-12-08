import secrets

from django.contrib.auth.models import User
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.models import DeviceSession
from accounts.sessions import digest
from api.access import assign_role

PASSWORD = "parola-de-test-1"


def user_with_role(username, role):
    user = User.objects.create_user(username, password=PASSWORD)
    assign_role(user, role)
    return user


def session_key(user):
    key = secrets.token_urlsafe(32)
    DeviceSession.objects.create(user=user, key_hash=digest(key), last_seen=timezone.now())
    return key


def api_for(user):
    api = APIClient()
    api.credentials(HTTP_AUTHORIZATION=f"Token {session_key(user)}")
    return api
