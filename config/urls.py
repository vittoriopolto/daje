from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path

admin.site.site_header = f"{settings.APP_NAME} · backoffice"
admin.site.site_title = settings.APP_NAME
admin.site.index_title = "Catalogo e utenti"

urlpatterns = [
    path("backoffice/", admin.site.urls),
    path("", include("allenamenti.urls")),
]
if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
