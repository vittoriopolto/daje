from django.contrib import messages
from django.db.models import Prefetch
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from ..forms import AtletaForm
from ..models import Scheda
from ..permessi import solo_trainer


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
        request.user.atleti.add(form.atleta)
        messages.success(request, f"Ora segui {form.atleta.nome}: puoi creare le sue schede.")
        return redirect("atleti")
    return render(request, "atleti/elenco.html", {"form": form, "atleti": con_schede(request.user)})


@require_POST
@solo_trainer
def togli(request, pk):
    atleta = get_object_or_404(request.user.atleti, pk=pk)
    request.user.atleti.remove(atleta)
    messages.success(
        request, f"Non segui più {atleta.nome}. Le schede già create restano nel suo account."
    )
    return redirect("atleti")
