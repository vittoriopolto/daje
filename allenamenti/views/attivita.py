from datetime import timedelta

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_not_required
from django.core.paginator import Paginator
from django.db.models import Count, Prefetch, Q
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from ..forms import AttivitaForm, NuovaAttivitaForm, RegistrazioneForm
from ..models import Attivita, Scheda, TipoAttivita
from ..permessi import solo_atleta
from ..servizi import AttivitaGiaInCorso, inizia_attivita


@login_not_required
def registrati(request):
    if request.user.is_authenticated:
        return redirect("oggi")
    if not settings.REGISTRAZIONE_APERTA:
        raise Http404
    form = RegistrazioneForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        login(request, form.save())
        return redirect("oggi")
    return render(request, "registration/registrati.html", {"form": form})


def home(request):
    """La home dell'atleta o quella del trainer; chi è entrambi passa dall'una all'altra."""
    persona = request.user
    if persona.ruolo_atleta and persona.ruolo_trainer:
        if request.GET.get("vista") in ("atleta", "trainer"):
            request.session["vista"] = request.GET["vista"]
        vista = request.session.get("vista", "atleta")
        return oggi(request) if vista == "atleta" else home_trainer(request)
    if persona.ruolo_atleta:
        return oggi(request)
    return home_trainer(request) if persona.ruolo_trainer else redirect("admin:index")


def home_trainer(request):
    ultime = concluse_con_conteggio(Attivita.objects)[:5]
    atleti = request.user.atleti_attivi().prefetch_related(
        Prefetch("attivita", queryset=ultime, to_attr="ultime")
    )
    schede = (
        Scheda.objects.modificabili_da(request.user)
        .filter(Q(autore=request.user) | Q(autore=None))
        .con_conteggio()
        .select_related("utente")
        .prefetch_related("muscoli")
        .order_by("-creata")[:5]
    )
    contesto = {
        "atleti": atleti,
        "schede": schede,
        "richieste": request.user.richieste_ricevute() if request.user.ruolo_atleta else [],
        "vista": "trainer",
    }
    return render(request, "home_trainer.html", contesto)


def oggi(request):
    data = timezone.localdate()
    lunedi = data - timedelta(days=data.weekday())
    schede = list(request.user.schede.con_conteggio().select_related("autore").prefetch_related("muscoli"))
    settimana = list(
        request.user.attivita.concluse()
        .filter(inizio__date__gte=lunedi, inizio__date__lt=lunedi + timedelta(days=7))
        .select_related("tipo")
        .order_by("inizio")
    )
    giorni = []
    for n, nome in Scheda.GIORNI:
        giorno = lunedi + timedelta(days=n)
        giorni.append(
            {
                "nome": nome,
                "data": giorno,
                "oggi": giorno == data,
                "fatte": [a for a in settimana if timezone.localdate(a.inizio) == giorno],
                "previste": [s for s in schede if s.giorno == n],
            }
        )
    contesto = {
        "richieste": request.user.richieste_ricevute(),
        "vista": "atleta",
        "data": data,
        "giorni": giorni,
        "schede_oggi": [s for s in schede if s.giorno == data.weekday()],
        "altre_schede": [s for s in schede if s.giorno != data.weekday()],
        "tipi": TipoAttivita.objects.per(request.user).exclude(codice=TipoAttivita.PALESTRA),
        "totale": len(settimana),
        "tempo": sum((a.durata for a in settimana), timedelta()),
    }
    return render(request, "oggi.html", contesto)


@solo_atleta
def nuova(request):
    form = NuovaAttivitaForm(request.user, request.POST or None)
    if request.method == "POST" and form.is_valid():
        try:
            attivita = inizia_attivita(request.user, form.tipo_scelto())
        except AttivitaGiaInCorso:
            messages.error(request, "Hai già un'attività in corso: chiudila prima di iniziarne un'altra.")
        else:
            messages.success(request, f"{attivita.titolo}: si parte!")
        return redirect("live")
    return render(request, "attivita/nuova.html", {"form": form, "tipi": form.fields["tipo"].queryset})


def concluse_con_conteggio(attivita):
    return (
        attivita.concluse()
        .select_related("tipo")
        .annotate(n=Count("svolti__fine"))
        .order_by("-inizio")
    )


def pagina_storico(request, atleta):
    return Paginator(concluse_con_conteggio(atleta.attivita), 30).get_page(request.GET.get("pagina"))


@solo_atleta
def storico(request):
    trainer = request.user.trainer.filter(is_active=True, ruolo_trainer=True)
    contesto = {"pagina": pagina_storico(request, request.user), "trainer": trainer}
    return render(request, "attivita/elenco.html", contesto)


def _conclusa(request, pk):
    return get_object_or_404(
        request.user.attivita.concluse().select_related("tipo", "scheda"), pk=pk
    )


def contesto_dettaglio(attivita):
    svolti = list(attivita.svolti.select_related("esercizio"))
    return {
        "attivita": attivita,
        "fatti": sorted((s for s in svolti if s.fatto), key=lambda s: s.inizio),
        "saltati": [s for s in svolti if not s.fatto],
    }


@solo_atleta
def dettaglio(request, pk):
    return render(request, "attivita/dettaglio.html", contesto_dettaglio(_conclusa(request, pk)))


@solo_atleta
def modifica(request, pk):
    attivita = _conclusa(request, pk)
    form = AttivitaForm(request.POST or None, instance=attivita)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Attività salvata.")
        return redirect(attivita)
    return render(request, "attivita/form.html", {"form": form, "attivita": attivita})


@require_POST
@solo_atleta
def elimina(request, pk):
    _conclusa(request, pk).delete()
    messages.success(request, "Attività eliminata.")
    return redirect("attivita")
