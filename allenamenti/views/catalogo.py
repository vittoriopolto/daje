from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render

from ..forms import form_valori
from ..models import Esercizio, Muscolo, Preset, riepilogo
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
        request, "esercizi/dettaglio.html", {"esercizio": esercizio, "form": form, "ultimi": ultimi}
    )
