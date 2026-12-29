"""Il tempo di un allenamento concluso: la barra con gli esercizi e la correzione delle durate."""

from datetime import timedelta

from django.db import transaction
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from .models import Attivita, Sezione

# Accorciando un esercizio ne resta almeno un minuto.
MINIMO = timedelta(minutes=1)
PASSI_ASSE = (10, 15, 30, 60, 120, 240)


class TempiImpossibili(Exception):
    pass


def millisecondi(momento):
    return int(momento.timestamp() * 1000)


def linea_del_tempo(attivita, fatti):
    """Posizioni in percentuale, tacche degli orari e totali per sezione.

    `fatti` è in ordine di inizio; ogni esercizio riceve `.stile` con il suo posto sulla barra.
    """
    inizio, totale = attivita.inizio, attivita.durata
    if not fatti or not totale:
        return None

    def quota(momento):
        return (momento - inizio) / totale * 100

    occupato, finora = timedelta(), inizio
    sezioni = {}
    for s in fatti:
        s.stile = f"left:{quota(s.inizio):.2f}%;width:{s.durata / totale * 100:.2f}%"
        sezioni[s.sezione] = sezioni.get(s.sezione, timedelta()) + s.durata
        # Due esercizi possono sovrapporsi: il tempo in comune conta una volta sola.
        occupato += max(timedelta(), s.fine - max(finora, s.inizio))
        finora = max(finora, s.fine)

    passo = next(
        (m for m in PASSI_ASSE if timedelta(minutes=m) / totale >= 0.2), PASSI_ASSE[-1]
    )
    mezzanotte = timezone.localtime(inizio).replace(hour=0, minute=0, second=0, microsecond=0)
    tacca = mezzanotte + timedelta(minutes=passo) * ((inizio - mezzanotte) // timedelta(minutes=passo) + 1)
    tacche = []
    while tacca < attivita.fine:
        # Vicino ai bordi si scriverebbe sopra gli orari di inizio e fine.
        if 17 < quota(tacca) < 83:
            tacche.append({"ora": tacca, "stile": f"left:{quota(tacca):.2f}%"})
        tacca += timedelta(minutes=passo)
    return {
        "tacche": tacche,
        "sezioni": [(valore, nome, sezioni[valore]) for valore, nome in Sezione.choices if valore in sezioni],
        "pause": max(timedelta(), totale - occupato),
    }


def fotografia(attivita):
    """Tutti gli orari dell'allenamento, per accorgersi se cambiano e per tornare indietro."""
    orari = attivita.svolti.exclude(fine=None).order_by("pk").values_list("pk", "inizio", "fine")
    return {
        "attivita": [attivita.inizio.isoformat(), attivita.fine.isoformat()],
        "svolti": {str(pk): [i.isoformat(), f.isoformat()] for pk, i, f in orari},
    }


def per_la_pagina(attivita, svolto):
    """Quello che serve al browser per mostrare in anticipo cosa succede ai vicini."""
    svolti = attivita.svolti.exclude(fine=None).select_related("esercizio").order_by("inizio", "pk")
    return {
        "fuso": timezone.get_current_timezone_name(),
        "scelto": svolto.pk,
        "inizio": millisecondi(attivita.inizio),
        "fine": millisecondi(attivita.fine),
        "esercizi": [
            {
                "id": s.pk,
                "nome": s.esercizio.nome,
                "sezione": s.sezione,
                "da": millisecondi(s.inizio),
                "a": millisecondi(s.fine),
            }
            for s in svolti
        ],
    }


def _abbastanza_lungo(prima, dopo):
    return dopo >= min(prima, MINIMO)


@transaction.atomic
def correggi(attivita, pk, orari, prima, dopo, sposta):
    """Allunga (o accorcia, con valori negativi) un esercizio dall'inizio e dalla fine.

    Prima si usa la pausa, poi si accorcia il vicino. Con `sposta` quello che viene dopo slitta
    intero. Restituisce gli orari di prima e di dopo. Le stesse regole sono in tempi.js.
    """
    attivita = Attivita.objects.select_for_update().get(pk=attivita.pk)
    vecchi = fotografia(attivita)
    if vecchi != orari:
        raise TempiImpossibili("Gli orari sono cambiati nel frattempo: controlla e riprova.")
    svolti = list(attivita.svolti.exclude(fine=None).order_by("inizio", "pk"))
    svolto = next(s for s in svolti if s.pk == pk)
    altri = [s for s in svolti if s is not svolto]
    inizio, fine, durata = svolto.inizio, svolto.fine, svolto.durata

    # Chi già si sovrappone resta com'è: i vicini sono quelli che stanno del tutto prima o dopo.
    precedenti = [s for s in altri if s.fine <= inizio and s.inizio < inizio]
    successivi = [s for s in altri if s.inizio >= fine and s not in precedenti]
    svolto.inizio, svolto.fine = inizio - prima, fine + dopo
    if svolto.fine < svolto.inizio or not _abbastanza_lungo(durata, svolto.durata):
        raise TempiImpossibili("L'esercizio deve durare almeno un minuto.")

    if sposta:
        for s in successivi:
            s.inizio, s.fine = s.inizio + dopo, s.fine + dopo
        attivita.fine += dopo
    vicini = precedenti if sposta else precedenti + successivi
    for s in vicini:
        era = s.durata
        if s in precedenti:
            s.fine = min(s.fine, svolto.inizio)
        else:
            s.inizio = max(s.inizio, svolto.fine)
        if s.fine < s.inizio or not _abbastanza_lungo(era, s.durata):
            raise TempiImpossibili("Non c'è abbastanza spazio: l'esercizio vicino sparirebbe.")

    attivita.inizio = min(attivita.inizio, svolto.inizio)
    attivita.fine = max(attivita.fine, *(s.fine for s in svolti))
    for s in svolti:
        s.save(update_fields=["inizio", "fine"])
    attivita.save(update_fields=["inizio", "fine"])
    return vecchi, fotografia(attivita)


@transaction.atomic
def ripristina(attivita, vecchi, nuovi):
    """Torna agli orari vecchi, ma solo se da allora non è cambiato niente."""
    attivita = Attivita.objects.select_for_update().get(pk=attivita.pk)
    if fotografia(attivita) != nuovi:
        return False
    attivita.inizio, attivita.fine = map(parse_datetime, vecchi["attivita"])
    attivita.save(update_fields=["inizio", "fine"])
    for s in attivita.svolti.exclude(fine=None):
        s.inizio, s.fine = map(parse_datetime, vecchi["svolti"][str(s.pk)])
        s.save(update_fields=["inizio", "fine"])
    return True
