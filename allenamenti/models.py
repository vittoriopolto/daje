from datetime import timedelta

from django.contrib.auth.models import AbstractUser, UserManager
from django.core.exceptions import ValidationError
from django.core.validators import FileExtensionValidator, MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import F, Q
from django.db.models.functions import Lower
from django.urls import reverse
from django.utils import timezone

GIF_MAX_MB = 10


def formatta_numero(valore):
    """62.50 -> 62,5 e 60.00 -> 60"""
    testo = f"{valore:f}"
    if "." in testo:
        testo = testo.rstrip("0").rstrip(".")
    return testo.replace(".", ",")


class UtenteManager(UserManager):
    def create_superuser(self, *args, **extra):
        extra.setdefault("ruolo_trainer", True)
        return super().create_superuser(*args, **extra)


class Utente(AbstractUser):
    ruolo_atleta = models.BooleanField(
        "atleta", default=True, help_text="Lancia le schede e registra gli allenamenti."
    )
    ruolo_trainer = models.BooleanField(
        "trainer", default=False, help_text="Crea schede ed esercizi e segue i suoi atleti."
    )
    is_staff = models.BooleanField(
        "admin", default=False, help_text="Entra nel backoffice e gestisce persone e catalogo."
    )

    atleti = models.ManyToManyField(
        "self", symmetrical=False, related_name="trainer", blank=True, verbose_name="atleti seguiti"
    )
    richieste = models.ManyToManyField(
        "self", symmetrical=False, related_name="richieste_trainer", blank=True,
        verbose_name="atleti che devono ancora accettare",
    )

    objects = UtenteManager()

    class Meta:
        verbose_name = "utente"
        verbose_name_plural = "utenti"

    def clean(self):
        super().clean()
        if not (self.is_staff or self.ruolo_atleta or self.ruolo_trainer):
            raise ValidationError("Accendi almeno un ruolo: admin, atleta o trainer.")

    def has_perm(self, perm, obj=None):
        """Nel backoffice conta solo il ruolo admin, non i singoli permessi di Django."""
        return self.is_active and (self.is_staff or super().has_perm(perm, obj))

    def has_module_perms(self, app_label):
        return self.is_active and (self.is_staff or super().has_module_perms(app_label))

    @property
    def nome(self):
        return self.first_name or self.username

    def richieste_ricevute(self):
        """I trainer che aspettano una risposta da questa persona."""
        return self.richieste_trainer.filter(is_active=True, ruolo_trainer=True)

    def atleti_attivi(self):
        return self.atleti.filter(is_active=True, ruolo_atleta=True).order_by("first_name", "username")


class Colore(models.TextChoices):
    ROSA = "rosa", "Rosa"
    MENTA = "menta", "Menta"
    GIALLO = "giallo", "Giallo"
    AZZURRO = "azzurro", "Azzurro"
    ARANCIO = "arancio", "Arancio"
    LILLA = "lilla", "Lilla"


class Sezione(models.TextChoices):
    RISCALDAMENTO = "riscaldamento", "Riscaldamento"
    FUNZIONALE = "funzionale", "Funzionale"
    CARDIO = "cardio", "Cardio"


# ---------------------------------------------------------------- catalogo


class Muscolo(models.Model):
    nome = models.CharField(max_length=40, unique=True)
    ordine = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["ordine", "nome"]
        verbose_name = "muscolo"
        verbose_name_plural = "muscoli"

    def __str__(self):
        return self.nome


def valida_gif(file):
    if file.size > GIF_MAX_MB * 1024 * 1024:
        raise ValidationError(f"Il file supera i {GIF_MAX_MB} MB.")


class Esercizio(models.Model):
    """Esercizio condiviso da tutti: ogni trainer può aggiungerne e correggerli."""

    class Tipo(models.TextChoices):
        PESI = "pesi", "Pesi"
        CARDIO = "cardio", "Cardio"

    nome = models.CharField(max_length=80, unique=True)
    tipo = models.CharField(max_length=10, choices=Tipo.choices, default=Tipo.PESI)
    macchina = models.CharField(
        "macchina o attrezzo", max_length=80, blank=True, help_text="Facoltativo."
    )
    muscoli = models.ManyToManyField(
        Muscolo, blank=True, related_name="esercizi", verbose_name="muscoli allenati"
    )
    gif = models.ImageField(
        upload_to="esercizi/",
        blank=True,
        validators=[FileExtensionValidator(["gif", "webp"]), valida_gif],
        help_text=f"GIF o WebP animata, massimo {GIF_MAX_MB} MB.",
    )
    creato_da = models.ForeignKey(
        Utente, on_delete=models.SET_NULL, null=True, blank=True, editable=False, related_name="+"
    )
    attivo = models.BooleanField(
        default=True, help_text="Se lo spegni sparisce dal catalogo ma resta nello storico."
    )

    class Meta:
        ordering = ["nome"]
        verbose_name = "esercizio"
        verbose_name_plural = "esercizi"

    def __str__(self):
        return self.nome

    def get_absolute_url(self):
        return reverse("esercizio", args=[self.pk])

    @property
    def cardio(self):
        return self.tipo == self.Tipo.CARDIO


class TipoAttivitaQuerySet(models.QuerySet):
    def per(self, utente):
        return self.filter(Q(utente=None) | Q(utente=utente))


class TipoAttivita(models.Model):
    """Palestra, corsa, sci... Quelli senza utente sono comuni a tutti."""

    PALESTRA = "palestra"

    nome = models.CharField(max_length=40)
    codice = models.SlugField(
        blank=True, editable=False, help_text="Usato dal codice per riconoscere la palestra."
    )
    colore = models.CharField(max_length=10, choices=Colore.choices, default=Colore.LILLA)
    ordine = models.PositiveSmallIntegerField(default=50)
    utente = models.ForeignKey(
        Utente,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="tipi_attivita",
        help_text="Vuoto = disponibile per tutti.",
    )

    objects = TipoAttivitaQuerySet.as_manager()

    class Meta:
        ordering = ["ordine", "nome"]
        verbose_name = "tipo di attività"
        verbose_name_plural = "tipi di attività"
        constraints = [
            models.UniqueConstraint(
                Lower("nome"), "utente", name="tipo_unico_per_utente", nulls_distinct=False
            )
        ]

    def __str__(self):
        return self.nome

    @property
    def palestra(self):
        return self.codice == self.PALESTRA


# ------------------------------------------------------------------ valori


class Valori(models.Model):
    """I numeri di un esercizio: pesi usa i primi tre, cardio gli ultimi due."""

    CAMPI_PESI = ("serie", "ripetizioni", "peso")
    CAMPI_CARDIO = ("durata_min", "livello")
    CAMPI = CAMPI_PESI + CAMPI_CARDIO

    serie = models.PositiveSmallIntegerField(
        null=True, blank=True, validators=[MinValueValidator(1), MaxValueValidator(20)]
    )
    ripetizioni = models.PositiveSmallIntegerField(
        null=True, blank=True, validators=[MinValueValidator(1), MaxValueValidator(500)]
    )
    peso = models.DecimalField(
        "peso (kg)",
        max_digits=5,
        decimal_places=2,
        null=True,
        blank=True,
        validators=[MinValueValidator(0)],
    )
    durata_min = models.PositiveSmallIntegerField(
        "durata (min)", null=True, blank=True, validators=[MinValueValidator(1), MaxValueValidator(600)]
    )
    livello = models.PositiveSmallIntegerField(
        null=True, blank=True, validators=[MaxValueValidator(100)]
    )

    class Meta:
        abstract = True

    @classmethod
    def campi_per(cls, esercizio):
        return cls.CAMPI_CARDIO if esercizio.cardio else cls.CAMPI_PESI

    def valori(self):
        return {campo: getattr(self, campo) for campo in self.CAMPI}


def riepilogo(valori):
    """Testo breve: "4 × 10 · 60 kg" oppure "15 min · livello 6"."""
    parti = []
    serie, ripetizioni = valori.get("serie"), valori.get("ripetizioni")
    if serie and ripetizioni:
        parti.append(f"{serie} × {ripetizioni}")
    elif serie:
        parti.append(f"{serie} serie")
    elif ripetizioni:
        parti.append(f"{ripetizioni} ripetizioni")
    if valori.get("peso"):
        parti.append(f"{formatta_numero(valori['peso'])} kg")
    if valori.get("durata_min"):
        parti.append(f"{valori['durata_min']} min")
    if valori.get("livello") is not None:
        parti.append(f"livello {valori['livello']}")
    return " · ".join(parti)


class Preset(Valori):
    """I valori abituali di un utente per un esercizio condiviso."""

    utente = models.ForeignKey(Utente, on_delete=models.CASCADE, related_name="preset")
    esercizio = models.ForeignKey(Esercizio, on_delete=models.CASCADE, related_name="preset")

    class Meta:
        verbose_name_plural = "preset"
        constraints = [
            models.UniqueConstraint(fields=["utente", "esercizio"], name="preset_unico")
        ]

    def __str__(self):
        return f"{self.esercizio}: {riepilogo(self.valori())}"


# ------------------------------------------------------------------ schede


class SchedaQuerySet(models.QuerySet):
    def modificabili_da(self, trainer):
        """Le proprie e quelle scritte per gli atleti che segue ancora."""
        return self.filter(
            Q(utente=trainer) | Q(autore=trainer, utente__in=trainer.atleti_attivi())
        )

    def con_conteggio(self):
        # Con un conteggio Django ignora l'ordinamento del modello: va richiesto.
        return self.annotate(n=models.Count("voci")).order_by(*Scheda._meta.ordering)


class Scheda(models.Model):
    class Tipo(models.TextChoices):
        FULL = "full", "Full"
        FUNZIONALE = "funzionale", "Funzionale"

    GIORNI = [
        (0, "Lunedì"),
        (1, "Martedì"),
        (2, "Mercoledì"),
        (3, "Giovedì"),
        (4, "Venerdì"),
        (5, "Sabato"),
        (6, "Domenica"),
    ]

    utente = models.ForeignKey(Utente, on_delete=models.CASCADE, related_name="schede")
    autore = models.ForeignKey(
        Utente, on_delete=models.SET_NULL, null=True, blank=True, related_name="schede_scritte"
    )
    nome = models.CharField(max_length=60)
    tipo = models.CharField(max_length=12, choices=Tipo.choices, default=Tipo.FULL)
    giorno = models.PositiveSmallIntegerField(choices=GIORNI, null=True, blank=True)
    muscoli = models.ManyToManyField(
        Muscolo, blank=True, related_name="+", verbose_name="gruppo di muscoli"
    )
    creata = models.DateTimeField(auto_now_add=True)

    objects = SchedaQuerySet.as_manager()

    class Meta:
        ordering = [F("giorno").asc(nulls_last=True), "nome"]
        verbose_name_plural = "schede"

    def __str__(self):
        return self.nome

    def get_absolute_url(self):
        return reverse("scheda", args=[self.pk])

    @property
    def da_trainer(self):
        return self.autore if self.autore_id != self.utente_id else None

    @property
    def sezioni(self):
        if self.tipo == self.Tipo.FUNZIONALE:
            return [Sezione.FUNZIONALE]
        return list(Sezione)


class VoceScheda(Valori):
    """Un esercizio dentro una scheda. I valori vuoti seguono il preset dell'utente."""

    scheda = models.ForeignKey(Scheda, on_delete=models.CASCADE, related_name="voci")
    esercizio = models.ForeignKey(Esercizio, on_delete=models.PROTECT, related_name="+")
    sezione = models.CharField(max_length=14, choices=Sezione.choices)
    ordine = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["ordine", "pk"]


# ---------------------------------------------------------------- attività


class AttivitaQuerySet(models.QuerySet):
    def in_corso(self):
        return self.filter(fine=None)

    def concluse(self):
        return self.exclude(fine=None)


class Attivita(models.Model):
    class Origine(models.TextChoices):
        LIVE = "live", "Registrata dal vivo"
        IMPORT = "import", "Importata"

    utente = models.ForeignKey(Utente, on_delete=models.CASCADE, related_name="attivita")
    tipo = models.ForeignKey(TipoAttivita, on_delete=models.PROTECT, related_name="attivita")
    scheda = models.ForeignKey(
        Scheda, on_delete=models.SET_NULL, null=True, blank=True, related_name="attivita"
    )
    nome = models.CharField(max_length=60, blank=True)
    origine = models.CharField(max_length=10, choices=Origine.choices, default=Origine.LIVE)
    inizio = models.DateTimeField(default=timezone.now)
    fine = models.DateTimeField(null=True, blank=True)

    distanza_km = models.DecimalField(
        "distanza (km)",
        max_digits=6,
        decimal_places=2,
        null=True,
        blank=True,
        validators=[MinValueValidator(0)],
    )
    percorso = models.CharField(max_length=120, blank=True)
    dislivello_pos = models.PositiveIntegerField("dislivello + (m)", null=True, blank=True)
    dislivello_neg = models.PositiveIntegerField("dislivello − (m)", null=True, blank=True)
    note = models.TextField(blank=True)

    # Li riempie l'import (vedi garmin.py).
    kcal = models.PositiveIntegerField(null=True, blank=True)
    fc_media = models.PositiveSmallIntegerField("FC media", null=True, blank=True)
    fc_max = models.PositiveSmallIntegerField("FC massima", null=True, blank=True)
    durata_s = models.PositiveIntegerField(
        "durata (s)", null=True, blank=True, help_text="Senza le pause. Vuota = dall'inizio alla fine."
    )
    in_movimento_s = models.PositiveIntegerField("in movimento (s)", null=True, blank=True)
    id_garmin = models.CharField(max_length=30, blank=True)
    chiave_import = models.DateTimeField(
        null=True, blank=True, editable=False,
        help_text="L'inizio scritto nel file importato: resta fisso anche se si corregge l'orario.",
    )

    objects = AttivitaQuerySet.as_manager()

    class Meta:
        ordering = ["-inizio"]
        verbose_name = "attività"
        verbose_name_plural = "attività"
        constraints = [
            models.UniqueConstraint(
                fields=["utente"], condition=Q(fine=None), name="una_attivita_in_corso"
            ),
            models.CheckConstraint(
                condition=Q(fine=None) | Q(fine__gte=F("inizio")), name="attivita_fine_dopo_inizio"
            ),
            models.UniqueConstraint(fields=["utente", "chiave_import"], name="import_senza_doppioni"),
        ]

    def __str__(self):
        return self.titolo

    def get_absolute_url(self):
        return reverse("attivita_dettaglio", args=[self.pk])

    @property
    def titolo(self):
        return self.nome or self.tipo.nome

    @property
    def durata(self):
        if self.durata_s is not None:
            return timedelta(seconds=self.durata_s)
        return (self.fine or timezone.now()) - self.inizio

    @property
    def in_movimento(self):
        return None if self.in_movimento_s is None else timedelta(seconds=self.in_movimento_s)


class Traccia(models.Model):
    """Il percorso semplificato di un'attività. Agli altri si mostra solo con `tracce.per_la_pagina`."""

    attivita = models.OneToOneField(Attivita, on_delete=models.CASCADE, related_name="traccia")
    # Un elenco di punti [lat, lon, metri] per ogni tratto: tra un tratto e l'altro c'è una pausa.
    linea = models.JSONField(default=list)
    # Punti [metri, quota, battito, cadenza, temperatura]; None dove il dato manca.
    punti = models.JSONField(default=list)

    class Meta:
        verbose_name_plural = "tracce"


class EsercizioSvolto(Valori):
    """Un esercizio di un allenamento, con i suoi orari per incrociare poi la FC."""

    attivita = models.ForeignKey(Attivita, on_delete=models.CASCADE, related_name="svolti")
    esercizio = models.ForeignKey(Esercizio, on_delete=models.PROTECT, related_name="svolti")
    sezione = models.CharField(max_length=14, choices=Sezione.choices)
    ordine = models.PositiveSmallIntegerField(default=0)
    serie_fatte = models.PositiveSmallIntegerField(default=0)
    inizio = models.DateTimeField(null=True, blank=True)
    fine = models.DateTimeField(null=True, blank=True)
    ultima_serie_alle = models.DateTimeField(null=True, blank=True)

    # Secondi di un giro del tempo tra le serie. Fisso per ora, poi lo sceglierà la persona.
    GIRO_PAUSA = 60

    class Meta:
        ordering = ["ordine", "pk"]
        constraints = [
            models.UniqueConstraint(
                fields=["attivita"],
                condition=Q(inizio__isnull=False, fine=None),
                name="un_esercizio_in_corso",
            ),
            models.CheckConstraint(
                condition=Q(fine=None) | Q(inizio__isnull=False, fine__gte=F("inizio")),
                name="svolto_fine_dopo_inizio",
            ),
        ]

    def __str__(self):
        return self.esercizio.nome

    @property
    def fatto(self):
        return self.fine is not None

    @property
    def in_corso(self):
        return self.inizio is not None and self.fine is None

    @property
    def durata(self):
        return self.fine - self.inizio if self.fatto else None

    @property
    def riepilogo(self):
        return riepilogo(self.valori())

    @property
    def riepilogo_svolto(self):
        """Come il riepilogo, senza la durata prevista: accanto c'è quella vera."""
        return riepilogo({**self.valori(), "durata_min": None})

    @property
    def conta_pausa(self):
        """Il tempo tra una serie e l'altra si conta solo nella parte funzionale."""
        return self.in_corso and self.sezione == Sezione.FUNZIONALE and bool(self.serie)

    @property
    def giro(self):
        """Lunghezza dell'anello: 100 unità per ogni serie."""
        return (self.serie or 1) * 100

    @property
    def archi(self):
        """Uno spicchio per serie, con la sua posizione sull'anello."""
        return [
            {"scarto": -100 * n - 3, "fatta": self.fatto or n < self.serie_fatte}
            for n in range(self.serie or 1)
        ]

    @property
    def prossima_serie(self):
        return self.serie_fatte + 1

    @property
    def ultima_serie(self):
        return not self.serie or self.prossima_serie >= self.serie
