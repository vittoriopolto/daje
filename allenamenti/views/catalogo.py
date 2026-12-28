from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, redirect, render

from ..forms import EsercizioForm, form_valori
from ..models import Esercizio, Muscolo, Preset, riepilogo
from ..permessi import gestisce_catalogo
from ..servizi import preset_di


def catalogo_per(utente):
    """Esercizi attivi con muscoli e preset dell'utente, pronti per il filtro in pagina."""
    esercizi = list(Esercizio.objects.filter(attivo=True).prefetch_related("muscoli"))
    preset = preset_di(utente, esercizi)
    for esercizio in esercizi:
        mio = preset.get(esercizio.pk)
        esercizio.mio_preset = riepilogo(mio.valori()) if mio else ""
    return {"esercizi": esercizi, "muscoli": Muscolo.objects.all()}


def elenco(request):
    return render(request, "esercizi/elenco.html", catalogo_per(request.user))


def dettaglio(request, pk):
    esercizio = get_object_or_404(Esercizio.objects.prefetch_related("muscoli"), pk=pk)
    preset = Preset.objects.filter(utente=request.user, esercizio=esercizio).first() or Preset(
        utente=request.user, esercizio=esercizio
    )
    form = form_valori(Preset, esercizio, request.POST or None, instance=preset)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Preset salvato.")
        return redirect(esercizio)
    ultimi = (
        esercizio.svolti.filter(attivita__utente=request.user)
        .exclude(fine=None)
        .select_related("esercizio", "attivita__tipo")
        .order_by("-inizio")[:8]
    )
    return render(
        request, "esercizi/dettaglio.html", {"esercizio": esercizio, "modificabile": esercizio.modificabile_da(request.user), "form": form, "ultimi": ultimi}
    )


def _form_esercizio(request, esercizio, messaggio):
    form = EsercizioForm(request.POST or None, request.FILES or None, instance=esercizio)
    if request.method == "POST" and form.is_valid():
        esercizio = form.save()
        messages.success(request, messaggio.format(esercizio))
        return redirect(esercizio)
    return render(request, "esercizi/form.html", {"form": form, "nuovo": not esercizio.pk})


@gestisce_catalogo
def nuovo(request):
    return _form_esercizio(
        request, Esercizio(creato_da=request.user), "«{}» è nel catalogo, visibile a tutti."
    )


@gestisce_catalogo
def modifica(request, pk):
    esercizio = get_object_or_404(Esercizio, pk=pk)
    if not esercizio.modificabile_da(request.user):
        raise PermissionDenied
    return _form_esercizio(request, esercizio, "«{}» aggiornato.")
