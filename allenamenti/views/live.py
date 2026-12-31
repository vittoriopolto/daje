from django.contrib import messages
from django.db import transaction
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from .. import servizi, tempi
from ..forms import InizioForm, TempiForm, form_valori, salva_preset
from ..models import Esercizio, EsercizioSvolto, Sezione
from ..permessi import solo_atleta
from .catalogo import catalogo_per


def _avvia(request, tipo, scheda=None):
    try:
        servizi.inizia_attivita(request.user, tipo, scheda)
    except servizi.AttivitaGiaInCorso:
        messages.error(request, "Hai già un'attività in corso: chiudila prima di iniziarne un'altra.")
    return redirect("live")


@require_POST
@solo_atleta
def inizia_scheda(request, pk):
    scheda = get_object_or_404(request.user.schede, pk=pk)
    return _avvia(request, servizi.tipo_palestra(), scheda)


@solo_atleta
def nuovo(request):
    """Prima schermata: allenamento libero o scheda. Il tempo parte solo con Inizia."""
    if _in_corso(request):
        return redirect("live")
    dati = request.POST if request.method == "POST" else None
    form = InizioForm(request.user, dati, initial={"scheda": request.GET.get("scheda")})
    if form.is_valid():
        return _avvia(request, servizi.tipo_palestra(), form.cleaned_data["scheda"])
    return render(request, "live/nuovo.html", {"form": form})


def _in_corso(request, blocca=False):
    attivita = request.user.attivita.in_corso().select_related("tipo")
    if blocca:
        attivita = attivita.select_for_update(of=("self",))
    return attivita.first()


@solo_atleta
def live(request):
    attivita = _in_corso(request)
    if attivita is None:
        return redirect("oggi")
    if not attivita.tipo.palestra:
        return render(request, "live/semplice.html", {"attivita": attivita})

    svolti = list(attivita.svolti.select_related("esercizio").prefetch_related("esercizio__muscoli"))
    sezioni = []
    for sezione in Sezione:
        suoi = [s for s in svolti if s.sezione == sezione]
        sezioni.append(
            {
                "sezione": sezione,
                "svolti": suoi,
                "fatti": sum(s.fatto for s in suoi),
                "ordinabili": sum(s.inizio is None for s in suoi) > 1,
            }
        )
    in_ordine = [s for gruppo in sezioni for s in gruppo["svolti"]]
    attuale = next((s for s in in_ordine if s.in_corso), None)
    # Tra un esercizio e l'altro si può scegliere quale viene dopo, altrimenti è il primo da fare.
    da_fare = [s for s in in_ordine if not s.fatto]
    scelto = next((s for s in da_fare if s.pk == request.session.get("prossimo")), None)
    contesto = {
        "attivita": attivita,
        "sezioni": sezioni,
        "attuale": attuale or scelto or next(iter(da_fare), None),
        "recupero": servizi.inizio_recupero(svolti),
        "giro_recupero": EsercizioSvolto.GIRO_PAUSA,
        "occupato": attuale is not None,
        "totale": len(svolti),
        "fatti": sum(s.fatto for s in svolti),
    }
    return render(request, "live/palestra.html", contesto)


@solo_atleta
def aggiungi(request, sezione):
    if sezione not in Sezione.values:
        raise Http404
    if request.method == "POST":
        with transaction.atomic():
            attivita = _in_corso(request, blocca=True)
            if attivita is None or not attivita.tipo.palestra:
                return redirect("oggi")
            esercizio = get_object_or_404(Esercizio, pk=request.POST.get("esercizio"), attivo=True)
            servizi.aggiungi_esercizio(attivita, esercizio, sezione)
        return redirect("live")
    attivita = _in_corso(request)
    if attivita is None or not attivita.tipo.palestra:
        return redirect("oggi")
    contesto = {
        "sezione": Sezione(sezione),
        "recupero": servizi.inizio_recupero(attivita.svolti.all()),
        **catalogo_per(request.user),
    }
    return render(request, "live/aggiungi.html", contesto)


@require_POST
@solo_atleta
@transaction.atomic
def azione(request, pk, azione):
    attivita = _in_corso(request, blocca=True)
    if attivita is None:
        return redirect("oggi")
    svolto = attivita.svolti.select_related("esercizio").filter(pk=pk).first()
    if svolto is None:
        # Già rimosso, per esempio da un doppio tocco.
        return redirect("live")
    match azione:
        case "scegli":
            request.session["prossimo"] = svolto.pk
        case "inizia":
            try:
                servizi.inizia_esercizio(svolto)
            except servizi.EsercizioGiaInCorso:
                messages.error(request, "Prima chiudi l'esercizio in corso.")
        case "serie":
            try:
                numero = int(request.POST.get("numero", ""))
            except ValueError:
                raise Http404 from None
            servizi.segna_serie(svolto, numero)
        case "conferma":
            servizi.conferma_esercizio(svolto)
        case "azzera":
            servizi.azzera_esercizio(svolto)
        case "sposta":
            suoi = list(attivita.svolti.filter(sezione=svolto.sezione))
            da_fare = [s for s in suoi if s.inizio is None]
            servizi.sposta(suoi, svolto, request.POST, da_fare)
            # Portato in cima, passa davanti a quello scelto prima nella stessa sezione.
            primo = min(da_fare, key=lambda s: s.ordine, default=None)
            if primo == svolto and request.session.get("prossimo") in [s.pk for s in da_fare]:
                request.session["prossimo"] = svolto.pk
        case "rimuovi":
            svolto.delete()
        case _:
            raise Http404
    return redirect("live")


@solo_atleta
def valori(request, pk):
    svolto = get_object_or_404(
        EsercizioSvolto.objects.select_related("esercizio", "attivita"),
        pk=pk,
        attivita__utente=request.user,
    )
    attivita = svolto.attivita
    ritorno = "live" if attivita.fine is None else attivita
    serie_prima = svolto.serie
    form = form_valori(EsercizioSvolto, svolto.esercizio, request.POST or None, instance=svolto)
    # Ad allenamento finito si può correggere anche quanto è durato.
    form_tempi = None
    if attivita.fine and svolto.fatto:
        iniziali = {"orari": tempi.fotografia(attivita)}
        inviato = request.POST if "orari" in request.POST else None
        form_tempi = TempiForm(inviato, initial=iniziali)
    if request.method == "POST" and form.is_valid() and _correggi_tempi(request, svolto, form_tempi):
        svolto = form.save(commit=False)
        serie = svolto.serie or 0
        if svolto.fatto and svolto.serie_fatte == (serie_prima or 0):
            svolto.serie_fatte = serie
        svolto.serie_fatte = min(svolto.serie_fatte, serie)
        # Solo i campi toccati, per non sovrascrivere orari cambiati nel frattempo.
        svolto.save(update_fields=[*form.fields, "serie_fatte"])
        if request.POST.get("preset"):
            salva_preset(request.user, svolto.esercizio, form.cleaned_data)
        return redirect(ritorno)
    contesto = {"svolto": svolto, "form": form, "attivita": attivita}
    if attivita.fine is None:
        contesto["recupero"] = servizi.inizio_recupero(attivita.svolti.all())
    if form_tempi:
        if form_tempi.errors:
            contesto["errore_tempi"] = " ".join(form_tempi.non_field_errors()) or "Orari non validi: riprova."
            form_tempi = TempiForm(initial=iniziali)
        contesto |= {"tempi": form_tempi, "dati_tempi": tempi.per_la_pagina(attivita, svolto)}
        if "durata_min" in form.fields:
            form.fields["durata_min"].label = "Durata prevista (min)"
    return render(request, "live/valori.html", contesto)


def _correggi_tempi(request, svolto, form):
    """False se gli orari chiesti non vanno bene; ricorda quelli vecchi per poter annullare."""
    if form is None or not form.is_bound:
        return True
    if not form.is_valid():
        return False
    dati = form.cleaned_data
    if not dati["prima"] and not dati["dopo"]:
        return True
    try:
        vecchi, nuovi = tempi.correggi(svolto.attivita, svolto.pk, **dati)
    except tempi.TempiImpossibili as errore:
        form.add_error(None, str(errore))
        return False
    request.session["tempi"] = {
        "attivita": svolto.attivita_id, "vecchi": vecchi, "nuovi": nuovi, "mostra": True
    }
    return True


@solo_atleta
def termina(request):
    if request.method == "POST":
        with transaction.atomic():
            attivita = _in_corso(request, blocca=True)
            if attivita is None:
                return redirect("oggi")
            servizi.termina_attivita(attivita)
        if attivita.tipo.palestra:
            messages.success(request, "Allenamento finito. Daje!")
            return redirect(attivita)
        return redirect("attivita_modifica", attivita.pk)
    attivita = _in_corso(request)
    if attivita is None:
        return redirect("oggi")
    mancanti = attivita.svolti.filter(fine=None).select_related("esercizio")
    return render(request, "live/termina.html", {"attivita": attivita, "mancanti": mancanti})


@require_POST
@solo_atleta
def annulla(request):
    attivita = _in_corso(request)
    if attivita is not None:
        attivita.delete()
        messages.success(request, "Attività annullata: non è stata salvata.")
    return redirect("oggi")
