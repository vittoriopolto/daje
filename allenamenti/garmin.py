"""Import dello storico Garmin: uno ZIP con attivita.csv e un GPX per ogni uscita.

Distanza, durata e dislivello vengono dal CSV; il GPX serve solo per mappa e grafici.
"""

import csv
import io
from collections import defaultdict
from datetime import datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from xml.etree.ElementTree import ParseError
from zipfile import BadZipFile, ZipFile

from django.db import transaction

from . import tracce
from .models import Attivita, TipoAttivita, Traccia

INDICE = "attivita.csv"
GPX_MAX_BYTE = 100 * 1024 * 1024
# Sport nel CSV: codice, nome e colore del tipo in Daje.
SPORT = {
    "Corsa": ("corsa", "Corsa", "giallo"),
    "Ciclismo": ("bici", "Bici", "menta"),
    "Escursionismo": ("escursionismo", "Escursionismo", "lilla"),
}


class ZipNonValido(Exception):
    pass


class Archivio:
    def __init__(self, percorso):
        try:
            self.zip = ZipFile(percorso)
            indice = next(n for n in self.zip.namelist() if n.rpartition("/")[2] == INDICE)
            testo = self.zip.read(indice).decode("utf-8-sig")
        except StopIteration:
            raise ZipNonValido(f"Nello ZIP non c'è il file {INDICE}.")
        except (BadZipFile, OSError, UnicodeDecodeError) as errore:
            raise ZipNonValido("Il file non è uno ZIP leggibile.") from errore
        self.cartella = indice[: -len(INDICE)]
        self.righe = list(csv.DictReader(io.StringIO(testo)))
        if not self.righe or not {"inizio_utc", "sport", "durata_s", "file_gpx"} <= set(self.righe[0]):
            raise ZipNonValido(f"{INDICE} è vuoto o non ha le colonne previste.")

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.zip.close()

    def tratti(self, riga):
        nome = self.cartella + riga["file_gpx"]
        if self.zip.getinfo(nome).file_size > GPX_MAX_BYTE:
            raise ValueError("GPX troppo grande")
        with self.zip.open(nome) as file:
            return tracce.leggi_gpx(file)


def _intero(testo):
    return int(Decimal(testo).quantize(0, ROUND_HALF_UP)) if testo else None


def chiave(riga):
    return datetime.fromisoformat(riga["inizio_utc"])


def descrivi(riga):
    return f"{riga['inizio_locale']}, {riga['sport']}, {riga['distanza_km']} km: {riga['titolo']}"


def tipo_per(sport):
    codice, nome, colore = SPORT[sport]
    comuni = TipoAttivita.objects.filter(utente=None)
    return (
        comuni.filter(codice=codice).first()
        or comuni.filter(nome__iexact=nome).first()
        or TipoAttivita.objects.create(codice=codice, nome=nome, colore=colore, ordine=5)
    )


def _campi(riga):
    return {
        "nome": riga["titolo"][:60],
        "distanza_km": Decimal(riga["distanza_km"]) if riga["distanza_km"] else None,
        "dislivello_pos": _intero(riga["salita_m"]),
        "dislivello_neg": _intero(riga["discesa_m"]),
        "kcal": _intero(riga["calorie"]),
        "fc_media": _intero(riga["fc_media"]),
        "fc_max": _intero(riga["fc_max"]),
        "in_movimento_s": _intero(riga["in_movimento_s"]),
        "id_garmin": riga["id_garmin"],
    }


def _gia_registrata(utente, tipo, inizio, fine):
    """Un'attività dello stesso tipo segnata in Daje mentre c'era questa uscita."""
    candidate = utente.attivita.concluse().filter(
        tipo__nome__iexact=tipo.nome, chiave_import=None, inizio__lt=fine, fine__gt=inizio
    )
    return max(
        candidate, key=lambda a: min(a.fine, fine) - max(a.inizio, inizio), default=None
    )


@transaction.atomic
def importa(archivio, riga, utente):
    """Importa un'uscita. Restituisce (esito, problema): nuova, completata o presente."""
    inizio = chiave(riga)
    attivita = utente.attivita.filter(chiave_import=inizio).first()
    if attivita and Traccia.objects.filter(attivita=attivita).exists():
        return "presente", None

    problema, tratti = None, []
    try:
        tratti = archivio.tratti(riga)
    except (KeyError, ValueError, TypeError, IndexError, ParseError, BadZipFile):
        problema = "GPX mancante o illeggibile: importata senza percorso"

    esito = "completata"
    if attivita is None:
        tipo, durata = tipo_per(riga["sport"]), _intero(riga["durata_s"])
        # Con le pause l'uscita finisce più tardi di inizio + durata.
        fine = max(inizio + timedelta(seconds=durata), tracce.ultimo_orario(tratti) or inizio)
        campi = _campi(riga)
        attivita = _gia_registrata(utente, tipo, inizio, fine)
        if attivita:
            for campo, valore in campi.items():
                if getattr(attivita, campo) in (None, ""):
                    setattr(attivita, campo, valore)
            attivita.chiave_import = inizio
            attivita.save()
        else:
            esito = "nuova"
            attivita = Attivita.objects.create(
                utente=utente, tipo=tipo, origine=Attivita.Origine.IMPORT, inizio=inizio, fine=fine,
                durata_s=durata, chiave_import=inizio, **campi,
            )
    elif not tratti:
        esito = "presente"
    if tratti:
        linea, punti = tracce.prepara(
            tratti, attivita.distanza_km, di_corsa=riga["sport"] == "Corsa"
        )
        Traccia.objects.create(attivita=attivita, linea=linea, punti=punti)
    return esito, problema


def verifica(archivio, utente):
    """Confronta il CSV con quello che c'è davvero in Daje."""
    salvate = dict(
        utente.attivita.exclude(chiave_import=None)
        .values_list("chiave_import", "distanza_km")
    )
    sport = defaultdict(lambda: {"attese": 0, "km_attesi": 0, "trovate": 0, "km": 0})
    mancanti, diverse = [], []
    for riga in archivio.righe:
        conto = sport[riga["sport"]]
        attesi = Decimal(riga["distanza_km"] or 0)
        conto["attese"] += 1
        conto["km_attesi"] += attesi
        try:
            quando = chiave(riga)
        except ValueError:
            quando = None
        if quando not in salvate:
            mancanti.append(descrivi(riga))
            continue
        km = salvate[quando] or 0
        conto["trovate"] += 1
        conto["km"] += km
        if km != attesi:
            diverse.append(f"{descrivi(riga)} (in Daje {km} km, non li ho cambiati)")
    return {
        "sport": [
            {"nome": nome, **conto, "torna": conto["attese"] == conto["trovate"] and conto["km"] == conto["km_attesi"]}
            for nome, conto in sport.items()
        ],
        "mancanti": mancanti,
        "diverse": diverse,
    }
