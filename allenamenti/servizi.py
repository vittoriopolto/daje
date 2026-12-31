"""Le regole degli allenamenti: valori da usare, avvio, conferma, chiusura."""

from django.db import IntegrityError, transaction
from django.db.models import Max
from django.utils import timezone

from .models import Attivita, EsercizioSvolto, Preset, TipoAttivita, Valori


class AttivitaGiaInCorso(Exception):
    pass


class EsercizioGiaInCorso(Exception):
    pass


def valori_effettivi(esercizio, voce=None, preset=None):
    """I valori della scheda; dove mancano, quelli del preset dell'utente."""
    risultato = dict.fromkeys(Valori.CAMPI)
    for campo in Valori.campi_per(esercizio):
        valore = getattr(voce, campo, None)
        risultato[campo] = valore if valore is not None else getattr(preset, campo, None)
    return risultato


def preset_di(utente, esercizi):
    return {p.esercizio_id: p for p in Preset.objects.filter(utente=utente, esercizio__in=esercizi)}


def prossimo_ordine(voci, sezione):
    massimo = voci.filter(sezione=sezione).aggregate(m=Max("ordine"))["m"]
    return 0 if massimo is None else massimo + 1


@transaction.atomic
def inizia_attivita(utente, tipo, scheda=None):
    try:
        with transaction.atomic():
            attivita = Attivita.objects.create(
                utente=utente, tipo=tipo, scheda=scheda, nome=scheda.nome if scheda else ""
            )
    except IntegrityError as errore:
        raise AttivitaGiaInCorso from errore

    if scheda:
        voci = list(
            scheda.voci.filter(sezione__in=scheda.sezioni).select_related("esercizio")
        )
        preset = preset_di(utente, [v.esercizio_id for v in voci])
        EsercizioSvolto.objects.bulk_create(
            EsercizioSvolto(
                attivita=attivita,
                esercizio=voce.esercizio,
                sezione=voce.sezione,
                ordine=voce.ordine,
                **valori_effettivi(voce.esercizio, voce, preset.get(voce.esercizio_id)),
            )
            for voce in voci
        )
    return attivita


def tipo_palestra():
    return TipoAttivita.objects.get(codice=TipoAttivita.PALESTRA, utente=None)


def aggiungi_esercizio(attivita, esercizio, sezione):
    preset = preset_di(attivita.utente, [esercizio.pk]).get(esercizio.pk)
    return EsercizioSvolto.objects.create(
        attivita=attivita,
        esercizio=esercizio,
        sezione=sezione,
        ordine=prossimo_ordine(attivita.svolti, sezione),
        **valori_effettivi(esercizio, preset=preset),
    )


def inizio_recupero(svolti):
    """Da quando si riposa: la fine dell'ultimo esercizio, se nessuno è in corso."""
    if any(s.in_corso for s in svolti):
        return None
    return max((s.fine for s in svolti if s.fatto), default=None)


def inizia_esercizio(svolto):
    if svolto.inizio:
        return
    if svolto.attivita.svolti.filter(inizio__isnull=False, fine=None).exists():
        raise EsercizioGiaInCorso
    svolto.inizio = timezone.now()
    svolto.save(update_fields=["inizio"])


def segna_serie(svolto, numero):
    """`numero` è il totale di serie fatte: un doppio tocco non ne conta due."""
    if not svolto.in_corso:
        return
    numero = max(0, min(numero, svolto.serie or 0))
    if numero != svolto.serie_fatte:
        svolto.serie_fatte = numero
        svolto.ultima_serie_alle = timezone.now() if numero else None
        svolto.save(update_fields=["serie_fatte", "ultima_serie_alle"])
    if svolto.serie and svolto.serie_fatte == svolto.serie:
        conferma_esercizio(svolto)


def conferma_esercizio(svolto):
    if svolto.fatto:
        return
    adesso = timezone.now()
    if svolto.inizio is None:
        # Confermato senza premere "Inizia": parte da dove è finito il precedente.
        ultima_fine = svolto.attivita.svolti.aggregate(m=Max("fine"))["m"]
        svolto.inizio = ultima_fine or svolto.attivita.inizio
    svolto.fine = adesso
    svolto.serie_fatte = svolto.serie or 0
    svolto.save(update_fields=["inizio", "fine", "serie_fatte"])


def azzera_esercizio(svolto):
    """Torna "da fare", per un avvio o una conferma toccati per sbaglio."""
    svolto.inizio = svolto.fine = svolto.ultima_serie_alle = None
    svolto.serie_fatte = 0
    svolto.save(update_fields=["inizio", "fine", "serie_fatte", "ultima_serie_alle"])


@transaction.atomic
def termina_attivita(attivita):
    in_corso = attivita.svolti.filter(inizio__isnull=False, fine=None).first()
    if in_corso:
        # Le serie restano quelle davvero segnate.
        in_corso.fine = timezone.now()
        in_corso.save(update_fields=["fine"])
    attivita.fine = timezone.now()
    attivita.save(update_fields=["fine"])


def sposta(voci, voce, dati, mobili=None):
    """Cambia posto a una voce della sua sezione. `voci` sono tutte, già in ordine.

    Si scambiano di posto solo le `mobili`; le altre restano dove sono.
    """
    mobili = list(voci if mobili is None else mobili)
    if voce not in mobili:
        return False
    qui = mobili.index(voce)
    try:
        # Trascinata: il posto d'arrivo. Da tastiera: un passo su o giù.
        posto = int(dati["posizione"])
    except (KeyError, ValueError):
        posto = qui + {"su": -1, "giu": 1}.get(dati.get("verso"), 0)
    if posto == qui or not 0 <= posto < len(mobili):
        return False
    posti = [voci.index(v) for v in mobili]
    mobili.insert(posto, mobili.pop(qui))
    voci = list(voci)
    for n, v in zip(posti, mobili):
        voci[n] = v
    for ordine, v in enumerate(voci):
        v.ordine = ordine
    type(voce).objects.bulk_update(voci, ["ordine"])
    return True
