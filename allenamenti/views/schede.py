from django.contrib import messages
from django.db import transaction
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from ..forms import SchedaForm, form_valori
from ..models import Esercizio, Scheda, VoceScheda, formatta_numero, riepilogo
from ..permessi import solo_trainer
from ..servizi import preset_di, prossimo_ordine, valori_effettivi
from .atleti import con_schede
from .catalogo import catalogo_per


def elenco(request):
    mie = request.user.schede.con_conteggio().select_related("autore").prefetch_related("muscoli")
    atleti = con_schede(request.user) if request.user.ruolo_trainer else []
    return render(request, "schede/elenco.html", {"schede": mie, "atleti": atleti})


@solo_trainer
def nuova(request):
    if not request.user.ruolo_atleta and not request.user.atleti_attivi().exists():
        messages.error(request, "Prima aggiungi un atleta: poi puoi creare le sue schede.")
        return redirect("atleti")
    form = SchedaForm(
        request.POST or None,
        instance=Scheda(autore=request.user),
        initial={"utente": request.GET.get("per")},
    )
    if request.method == "POST" and form.is_valid():
        return redirect(form.save())
    return render(request, "schede/form.html", {"form": form})


@solo_trainer
def modifica(request, pk):
    scheda = get_object_or_404(Scheda.objects.modificabili_da(request.user), pk=pk)
    form = SchedaForm(request.POST or None, instance=scheda)
    if request.method == "POST" and form.is_valid():
        return redirect(form.save())
    return render(request, "schede/form.html", {"form": form, "scheda": scheda})


@require_POST
@solo_trainer
def elimina(request, pk):
    scheda = get_object_or_404(Scheda.objects.modificabili_da(request.user), pk=pk)
    scheda.delete()
    messages.success(request, f"Scheda «{scheda.nome}» eliminata. Gli allenamenti fatti restano.")
    return redirect("schede")


def _visibili(utente):
    if utente.ruolo_trainer:
        return Scheda.objects.modificabili_da(utente)
    return utente.schede


def dettaglio(request, pk):
    scheda = get_object_or_404(_visibili(request.user), pk=pk)
    voci = list(scheda.voci.select_related("esercizio").prefetch_related("esercizio__muscoli"))
    preset = preset_di(scheda.utente, [v.esercizio_id for v in voci])
    for voce in voci:
        mio = preset.get(voce.esercizio_id)
        voce.form = form_valori(VoceScheda, voce.esercizio, instance=voce, prefix=f"v{voce.pk}")
        voce.riepilogo = riepilogo(valori_effettivi(voce.esercizio, voce, mio))
        # I campi vuoti mostrano in grigio il valore del preset.
        for campo in voce.form:
            valore = getattr(mio, campo.name, None)
            campo.field.widget.attrs["placeholder"] = (
                "–" if valore is None else formatta_numero(valore) if campo.name == "peso" else valore
            )
    sezioni = [(s, [v for v in voci if v.sezione == s]) for s in scheda.sezioni]
    if not request.user.ruolo_trainer:
        return render(request, "schede/lettura.html", {"scheda": scheda, "sezioni": sezioni})
    contesto = {
        "scheda": scheda,
        "sezioni": sezioni,
        "totale": len(voci),
        **catalogo_per(scheda.utente),
    }
    return render(request, "schede/dettaglio.html", contesto)


@require_POST
@solo_trainer
def aggiungi(request, pk):
    scheda = get_object_or_404(Scheda.objects.modificabili_da(request.user), pk=pk)
    esercizio = get_object_or_404(Esercizio, pk=request.POST.get("esercizio"), attivo=True)
    sezione = request.POST.get("sezione")
    if sezione not in scheda.sezioni:
        sezione = scheda.sezioni[0]
    VoceScheda.objects.create(
        scheda=scheda,
        esercizio=esercizio,
        sezione=sezione,
        ordine=prossimo_ordine(scheda.voci, sezione),
    )
    return redirect(scheda)


def _voce(request, pk):
    return get_object_or_404(
        VoceScheda.objects.select_related("esercizio", "scheda").filter(
            scheda__in=Scheda.objects.modificabili_da(request.user)
        ),
        pk=pk,
    )


@require_POST
@solo_trainer
def voce_valori(request, pk):
    voce = _voce(request, pk)
    form = form_valori(
        VoceScheda, voce.esercizio, request.POST, instance=voce, prefix=f"v{voce.pk}"
    )
    valido = form.is_valid()
    if valido:
        form.save()
    if request.headers.get("X-Requested-With") == "fetch":
        errori = {f"v{voce.pk}-{campo}": e[0] for campo, e in form.errors.items()}
        return JsonResponse({"errori": errori}, status=200 if valido else 400)
    if not valido:
        messages.error(request, "Valori non validi: " + " ".join(e[0] for e in form.errors.values()))
    return redirect(voce.scheda)


@require_POST
@solo_trainer
@transaction.atomic
def voce_sposta(request, pk):
    voce = _voce(request, pk)
    voci = list(voce.scheda.voci.select_for_update().filter(sezione=voce.sezione))
    qui = voci.index(voce)
    try:
        # Trascinata: il posto d'arrivo. Da tastiera: un passo su o giù.
        nuova_posizione = int(request.POST["posizione"])
    except (KeyError, ValueError):
        nuova_posizione = qui + {"su": -1, "giu": 1}.get(request.POST.get("verso"), 0)
    if nuova_posizione != qui and 0 <= nuova_posizione < len(voci):
        voci.insert(nuova_posizione, voci.pop(qui))
        for ordine, v in enumerate(voci):
            v.ordine = ordine
        VoceScheda.objects.bulk_update(voci, ["ordine"])
    return redirect(voce.scheda)


@require_POST
@solo_trainer
def voce_rimuovi(request, pk):
    voce = _voce(request, pk)
    voce.delete()
    return redirect(voce.scheda)
