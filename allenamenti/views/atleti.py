from django.contrib import messages
from django.db import transaction
from django.db.models import Prefetch
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from ..forms import AtletaForm
from ..models import Scheda
from ..permessi import solo_atleta, solo_trainer
from .attivita import contesto_dettaglio, contesto_storico


def con_schede(trainer):
    """Gli atleti con `schede_mie`: solo le schede scritte da questo trainer."""
    schede = Scheda.objects.filter(autore=trainer).con_conteggio().prefetch_related("muscoli")
    return trainer.atleti_attivi().prefetch_related(
        Prefetch("schede", queryset=schede, to_attr="schede_mie")
    )


@solo_trainer
def elenco(request):
    form = AtletaForm(request.user, request.POST or None)
    if request.method == "POST" and form.is_valid():
        request.user.richieste.add(form.atleta)
        messages.success(request, f"Richiesta inviata: {form.atleta.nome} deve accettarla.")
        return redirect("atleti")
    contesto = {
        "form": form,
        "atleti": con_schede(request.user),
        "in_attesa": request.user.richieste.order_by("first_name", "username"),
    }
    return render(request, "atleti/elenco.html", contesto)


@require_POST
@solo_atleta
def rispondi(request, pk):
    """L'atleta accetta o rifiuta un trainer: prima di un sì il trainer non vede niente."""
    trainer = get_object_or_404(request.user.richieste_ricevute(), pk=pk)
    accetta = request.POST.get("risposta") == "accetta"
    with transaction.atomic():
        trainer.richieste.remove(request.user)
        if accetta:
            trainer.atleti.add(request.user)
    if accetta:
        messages.success(request, f"Ora {trainer.nome} ti segue come trainer.")
    else:
        messages.success(request, f"Hai rifiutato la richiesta di {trainer.nome}.")
    return redirect("oggi")


@solo_trainer
def storico(request, pk):
    """Quello che ha fatto un atleta seguito, in sola lettura."""
    atleta = get_object_or_404(request.user.atleti_attivi(), pk=pk)
    contesto = {"atleta": atleta, **contesto_storico(atleta)}
    return render(request, "attivita/elenco.html", contesto)


@solo_trainer
def attivita(request, pk, attivita_pk):
    atleta = get_object_or_404(request.user.atleti_attivi(), pk=pk)
    conclusa = get_object_or_404(atleta.attivita.concluse().select_related("tipo"), pk=attivita_pk)
    contesto = {"atleta": atleta, **contesto_dettaglio(conclusa, request.user)}
    return render(request, "attivita/dettaglio.html", contesto)


@require_POST
@solo_trainer
def togli(request, pk):
    in_attesa = request.user.richieste.filter(pk=pk).first()
    if in_attesa:
        request.user.richieste.remove(in_attesa)
        messages.success(request, f"Richiesta a {in_attesa.nome} annullata.")
        return redirect("atleti")
    atleta = get_object_or_404(request.user.atleti, pk=pk)
    request.user.atleti.remove(atleta)
    messages.success(
        request, f"Non segui più {atleta.nome}. Le schede già create restano nel suo account."
    )
    return redirect("atleti")
