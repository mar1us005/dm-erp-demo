import base64
import hashlib
import re
from functools import lru_cache

from django.conf import settings
from django.middleware.gzip import GZipMiddleware

# Raspunsurile care poarta o cheie de acces raman necomprimate (atacul BREACH ghiceste prin marimea comprimata).
UNCOMPRESSED = ("/api/login/", "/api/me/password/", "/api/me/2fa/")


class CompressMiddleware(GZipMiddleware):
    """Comprima raspunsurile API: o lista de 600 KB ajunge la aproximativ 60 KB."""

    def process_response(self, request, response):
        if request.path.startswith(UNCOMPRESSED):
            return response
        return super().process_response(request, response)


INLINE_SCRIPT = re.compile(r"<script>(.*?)</script>", re.S)


def inline_script_hashes(page):
    """Scripturile scrise direct in pagina (fara src) au voie sa ruleze doar daca sunt exact cele din index.html."""
    return [
        "'sha256-" + base64.b64encode(hashlib.sha256(body.encode()).digest()).decode() + "'"
        for body in INLINE_SCRIPT.findall(page)
    ]


def content_policy(script_hashes=()):
    """Doar scripturile proprii; stilurile din pagina raman permise (tiparirile si previzualizarile le folosesc)."""
    return "; ".join([
        "default-src 'self'",
        " ".join(["script-src 'self'", *script_hashes]),
        "style-src 'self' 'unsafe-inline'",
        "img-src 'self' data: blob:",
        "font-src 'self' data:",
        "connect-src 'self'",
        "object-src 'none'",
        "base-uri 'self'",
        "form-action 'self'",
        "frame-ancestors 'none'",
    ])


@lru_cache(maxsize=1)
def _policy():
    index = settings.FRONTEND_DIST / "index.html"
    page = index.read_text(encoding="utf-8") if index.is_file() else ""
    return content_policy(inline_script_hashes(page))


class SecurityHeadersMiddleware:
    """Politica de continut pe fiecare raspuns: o eventuala bucata de cod strecurata intr-o pagina nu ruleaza."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        response.setdefault("Content-Security-Policy", _policy())
        return response
