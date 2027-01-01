"""L'import dello storico Garmin nel backoffice.

Lo ZIP arriva a pezzi e si elabora poco per volta: così nessuna richiesta dura troppo per il server.
Sul server resta in una cartella temporanea privata, e si cancella appena finito.
"""

import time
from pathlib import Path
from tempfile import gettempdir

from django.contrib import admin
from django.db import DatabaseError
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, render
from django.views.decorators.http import require_POST

from .. import garmin
from ..models import Utente

ZIP_MAX_BYTE = 300 * 1024 * 1024
SECONDI_PER_GIRO = 4


def _zip_di(admin_):
    cartella = Path(gettempdir()) / "daje-import"
    cartella.mkdir(mode=0o700, exist_ok=True)
    return cartella / f"{admin_.pk}.zip"


def _errore(testo):
    return JsonResponse({"errore": testo}, status=400)


def _numero(request, nome):
    try:
        return max(0, int(request.POST[nome]))
    except (KeyError, ValueError):
        return 0


def pagina(request):
    _zip_di(request.user).unlink(missing_ok=True)
    contesto = {
        **admin.site.each_context(request),
        "title": "Importa lo storico Garmin",
        "persone": Utente.objects.filter(is_active=True, ruolo_atleta=True).order_by("username"),
    }
    return render(request, "admin/allenamenti/utente/importa_garmin.html", contesto)


@require_POST
def carica(request):
    """Aggiunge un pezzo allo ZIP. `da` è la posizione: se non combacia si è perso qualcosa."""
    percorso, da, pezzo = _zip_di(request.user), _numero(request, "da"), request.FILES.get("pezzo")
    if da == 0:
        percorso.unlink(missing_ok=True)
        percorso.touch(mode=0o600)
    if not pezzo or not percorso.exists() or percorso.stat().st_size != da:
        return _errore("Il caricamento si è interrotto: ricomincia.")
    if da + pezzo.size > ZIP_MAX_BYTE:
        percorso.unlink()
        return _errore("Lo ZIP è troppo grande.")
    with percorso.open("ab") as file:
        for blocco in pezzo.chunks():
            file.write(blocco)
    return JsonResponse({"ricevuti": da + pezzo.size})


@require_POST
def avanza(request):
    """Importa le uscite da `da` in poi per qualche secondo; all'ultima aggiunge la verifica."""
    persona = get_object_or_404(Utente, pk=_numero(request, "persona"), is_active=True, ruolo_atleta=True)
    percorso, fatte = _zip_di(request.user), _numero(request, "da")
    if not percorso.exists():
        return _errore("Lo ZIP non è più sul server: ricaricalo.")
    esiti, problemi = {"nuova": 0, "completata": 0, "presente": 0}, []
    try:
        with garmin.Archivio(percorso) as archivio:
            limite = time.monotonic() + SECONDI_PER_GIRO
            for riga in archivio.righe[fatte:]:
                try:
                    esito, problema = garmin.importa(archivio, riga, persona)
                    esiti[esito] += 1
                except (ValueError, KeyError, TypeError, ArithmeticError, DatabaseError):
                    problema = "non importata: dati non validi"
                if problema:
                    problemi.append(f"{garmin.descrivi(riga)}. {problema}")
                fatte += 1
                if time.monotonic() > limite:
                    break
            risposta = {
                "fatte": fatte, "totale": len(archivio.righe), "esiti": esiti, "problemi": problemi,
            }
            if fatte >= len(archivio.righe):
                risposta["verifica"] = garmin.verifica(archivio, persona)
    except garmin.ZipNonValido as errore:
        percorso.unlink(missing_ok=True)
        return _errore(str(errore))
    if "verifica" in risposta:
        percorso.unlink(missing_ok=True)
    return JsonResponse(risposta)
