from django.conf import settings
from django.contrib.auth.decorators import login_not_required
from django.http import JsonResponse
from django.shortcuts import redirect
from django.templatetags.static import static


@login_not_required
def manifest(request):
    """Nome e icona quando l'app viene aggiunta alla schermata Home."""
    icone = [
        {"src": static(f"icona-{lato}.png"), "sizes": f"{lato}x{lato}", "type": "image/png"}
        for lato in (192, 512)
    ]
    dati = {
        "name": settings.APP_NAME,
        "short_name": settings.APP_NAME,
        "lang": "it",
        "start_url": "/",
        "scope": "/",
        "display": "standalone",
        "background_color": "#1d1147",
        "theme_color": "#1d1147",
        "icons": [
            *icone,
            {**icone[1], "src": static("icona-maschera-512.png"), "purpose": "maskable"},
        ],
    }
    return JsonResponse(dati, content_type="application/manifest+json")


@login_not_required
def icona_ios(request):
    """iOS prova anche questi indirizzi fissi quando una pagina non indica l'icona."""
    return redirect(static("icona-180.png"))
