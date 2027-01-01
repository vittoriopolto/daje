from datetime import timedelta

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_not_required
from django.db.models import Count, Prefetch, Q
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.dates import MONTHS
from django.views.decorators.http import require_POST

from .. import tempi, tracce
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
    """Prima la parte da atleta, sotto quella da trainer: ognuno vede quelle dei suoi ruoli."""
    persona = request.user
    if not persona.ruolo_atleta and not persona.ruolo_trainer:
        return redirect("admin:index")
    contesto = contesto_trainer(persona) if persona.ruolo_trainer else {}
    if not persona.ruolo_atleta:
        return render(request, "home_trainer.html", contesto)
    return render(request, "oggi.html", {**contesto, **contesto_atleta(persona)})


def contesto_trainer(persona):
    ultime = concluse_con_conteggio(Attivita.objects)[:5]
    atleti = persona.atleti_attivi().prefetch_related(
        Prefetch("attivita", queryset=ultime, to_attr="ultime")
    )
    schede = (
        Scheda.objects.modificabili_da(persona)
        .filter(Q(autore=persona) | Q(autore=None))
        .con_conteggio()
        .select_related("utente")
        .prefetch_related("muscoli")
        .order_by("-creata")[:5]
    )
    return {"atleti": atleti, "ultime_schede": schede}


def contesto_atleta(persona):
    data = timezone.localdate()
    lunedi = data - timedelta(days=data.weekday())
    schede = list(persona.schede.con_conteggio().select_related("autore").prefetch_related("muscoli"))
    settimana = list(
        persona.attivita.concluse()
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
    return {
        "richieste": persona.richieste_ricevute(),
        "data": data,
        "giorni": giorni,
        "schede_oggi": [s for s in schede if s.giorno == data.weekday()],
        "altre_schede": [s for s in schede if s.giorno != data.weekday()],
        "tipi": TipoAttivita.objects.per(persona).exclude(codice=TipoAttivita.PALESTRA),
        "totale": len(settimana),
        "tempo": sum((a.durata for a in settimana), timedelta()),
    }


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


def contesto_storico(atleta):
    """Tutto lo storico in una pagina: a filtrarlo pensa il browser (attivita.js)."""
    elenco = list(concluse_con_conteggio(atleta.attivita))
    date = [timezone.localdate(a.inizio) for a in elenco]
    return {
        "elenco": elenco,
        "tipi": sorted({a.tipo for a in elenco}, key=lambda t: (t.ordine, t.nome)),
        "anni": sorted({d.year for d in date}, reverse=True),
        "mesi": [(n, MONTHS[n]) for n in sorted({d.month for d in date})],
    }


@solo_atleta
def storico(request):
    trainer = request.user.trainer.filter(is_active=True, ruolo_trainer=True)
    contesto = {**contesto_storico(request.user), "trainer": trainer}
    return render(request, "attivita/elenco.html", contesto)


def _conclusa(request, pk):
    return get_object_or_404(
        request.user.attivita.concluse().select_related("tipo", "scheda"), pk=pk
    )


def contesto_dettaglio(attivita, chi_guarda):
    svolti = list(attivita.svolti.select_related("esercizio"))
    fatti = sorted((s for s in svolti if s.fatto), key=lambda s: s.inizio)
    return {
        "attivita": attivita,
        "fatti": fatti,
        "tempo": tempi.linea_del_tempo(attivita, fatti),
        "traccia": tracce.per_la_pagina(attivita, chi_guarda),
        "saltati": [s for s in svolti if not s.fatto],
    }


@solo_atleta
def dettaglio(request, pk):
    contesto = contesto_dettaglio(_conclusa(request, pk), request.user)
    correzione = request.session.get("tempi")
    if correzione and correzione["attivita"] == pk and correzione["mostra"]:
        contesto["tempi_corretti"] = True
        request.session["tempi"] = {**correzione, "mostra": False}
    return render(request, "attivita/dettaglio.html", contesto)


@require_POST
@solo_atleta
def annulla_tempi(request, pk):
    attivita = _conclusa(request, pk)
    correzione = request.session.get("tempi")
    if (
        correzione
        and correzione["attivita"] == pk
        and tempi.ripristina(attivita, correzione["vecchi"], correzione["nuovi"])
    ):
        del request.session["tempi"]
        messages.success(request, "Sono tornati gli orari di prima.")
    else:
        messages.error(request, "Non posso più annullare: gli orari sono cambiati di nuovo.")
    return redirect(attivita)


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
