from django.conf import settings
from django.contrib import admin
from django.urls import include, path, re_path
from django.views.generic import TemplateView

# Pagina /admin/ a Django ocoleste verificarea in doi pasi si limitele de autentificare: exista doar la dezvoltare.
urlpatterns = [path("admin/", admin.site.urls)] if settings.DEBUG else []
urlpatterns += [
    path("api/", include("api.urls")),
    # Interfata React: orice alta adresa incarca aplicatia web.
    re_path(r"^(?!api/|admin/|static/).*$", TemplateView.as_view(template_name="index.html")),
]
