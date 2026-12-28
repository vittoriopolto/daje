from django.conf import settings


def app(request):
    utente = getattr(request, "user", None)
    in_corso = None
    if utente is not None and utente.is_authenticated:
        in_corso = utente.attivita.in_corso().select_related("tipo").first()
    return {
        "APP_NAME": settings.APP_NAME,
        "REGISTRAZIONE_APERTA": settings.REGISTRAZIONE_APERTA,
        "attivita_in_corso": in_corso,
    }
