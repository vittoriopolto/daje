from datetime import timedelta

from django import forms
from django.contrib.auth.forms import UserCreationForm
from django.utils import timezone

from .models import Attivita, Esercizio, Preset, Scheda, TipoAttivita, Utente, formatta_numero


class RegistrazioneForm(UserCreationForm):
    class Meta:
        model = Utente
        fields = ["username", "first_name"]
        labels = {"username": "Nome utente", "first_name": "Come ti chiami?"}
        help_texts = {"username": ""}


class EsercizioForm(forms.ModelForm):
    class Meta:
        model = Esercizio
        fields = ["nome", "tipo", "muscoli", "macchina", "gif"]
        widgets = {"tipo": forms.RadioSelect, "muscoli": forms.CheckboxSelectMultiple}
        help_texts = {"macchina": ""}

    def clean(self):
        dati = super().clean()
        if dati.get("tipo") == Esercizio.Tipo.CARDIO:
            dati["muscoli"] = []
        elif not dati.get("muscoli") and "muscoli" not in self.errors:
            self.add_error("muscoli", "Scegli almeno un muscolo allenato.")
        return dati


class SchedaForm(forms.ModelForm):
    class Meta:
        model = Scheda
        fields = ["utente", "nome", "tipo", "giorno", "muscoli"]
        labels = {"utente": "Per chi"}
        widgets = {
            "nome": forms.TextInput(attrs={"placeholder": "Es. Petto e tricipiti"}),
            "tipo": forms.RadioSelect,
            "muscoli": forms.CheckboxSelectMultiple,
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        trainer = self.instance.autore
        if self.instance.pk:
            # I valori sono pensati per una persona: la scheda non cambia destinatario.
            del self.fields["utente"]
        else:
            atleti = list(trainer.atleti_attivi())
            persone = ([trainer] if trainer.ruolo_atleta else []) + atleti
            campo = self.fields["utente"]
            campo.queryset = Utente.objects.filter(pk__in=[p.pk for p in persone])
            campo.choices = [
                (p.pk, "Per me" if p == trainer else f"{p.nome} ({p.username})") for p in persone
            ]
            if not atleti:
                campo.widget = campo.hidden_widget()
                self.initial["utente"] = trainer.pk
        self.fields["giorno"].choices = [("", "Nessun giorno fisso"), *Scheda.GIORNI]

    def clean(self):
        dati = super().clean()
        if dati.get("tipo") == Scheda.Tipo.FUNZIONALE:
            if not dati.get("muscoli"):
                self.add_error("muscoli", "Scegli almeno un muscolo per una scheda funzionale.")
            if (
                self.instance.pk
                and self.instance.voci.exclude(sezione="funzionale").exists()
            ):
                self.add_error(
                    "tipo",
                    "Ci sono esercizi in Riscaldamento o Cardio: toglili prima di passare a Funzionale.",
                )
        else:
            dati["muscoli"] = []
        return dati


def form_valori(modello, esercizio, *args, **kwargs):
    """Form con i soli campi che servono a quell'esercizio (pesi o cardio)."""
    classe = forms.modelform_factory(modello, fields=modello.campi_per(esercizio))
    form = classe(*args, **kwargs)
    if "peso" in form.fields:
        # Le freccette del browser andrebbero di 0,01 kg alla volta.
        form.fields["peso"].widget.attrs["step"] = "any"
    if form.initial.get("peso") is not None:
        form.initial["peso"] = formatta_numero(form.initial["peso"]).replace(",", ".")
    return form


def salva_preset(utente, esercizio, valori):
    campi = Preset.campi_per(esercizio)
    Preset.objects.update_or_create(
        utente=utente, esercizio=esercizio, defaults={c: valori[c] for c in campi}
    )


class AtletaForm(forms.Form):
    username = forms.CharField(
        label="Nome utente",
        max_length=150,
        widget=forms.TextInput(attrs={"autocapitalize": "none", "autocomplete": "off"}),
    )

    def __init__(self, trainer, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.trainer = trainer

    def clean_username(self):
        nome = self.cleaned_data["username"]
        utenti = Utente.objects.filter(is_active=True, ruolo_atleta=True)
        self.atleta = (
            utenti.filter(username=nome).first() or utenti.filter(username__iexact=nome).first()
        )
        if self.atleta is None:
            raise forms.ValidationError("Non trovo nessun atleta con questo nome utente.")
        if self.atleta == self.trainer:
            raise forms.ValidationError("Questo sei tu: le tue schede le crei già da Schede.")
        if self.trainer.atleti.filter(pk=self.atleta.pk).exists():
            raise forms.ValidationError(f"Segui già {self.atleta.nome}.")
        if self.trainer.richieste.filter(pk=self.atleta.pk).exists():
            raise forms.ValidationError(f"{self.atleta.nome} deve ancora accettare la tua richiesta.")
        return nome


class SceltaScheda(forms.ModelChoiceField):
    def label_from_instance(self, scheda):
        giorno = f" ({scheda.get_giorno_display().lower()})" if scheda.giorno is not None else ""
        return f"{scheda.nome}{giorno}"


class InizioForm(forms.Form):
    """Allenamento libero o una scheda."""

    LIBERO, SCHEDA = "libero", "scheda"

    cosa = forms.ChoiceField(
        label="Cosa fai",
        choices=[(LIBERO, "Allenamento libero"), (SCHEDA, "Scegli scheda")],
        widget=forms.RadioSelect,
    )
    scheda = SceltaScheda(Scheda.objects.none(), required=False, empty_label="Scegli dall'elenco")

    def __init__(self, utente, *args, **kwargs):
        super().__init__(*args, **kwargs)
        schede = utente.schede.all()
        self.fields["scheda"].queryset = schede
        self.ha_schede = schede.exists()
        if not self.ha_schede:
            del self.fields["cosa"]
        oggi = schede.filter(giorno=timezone.localdate().weekday()).first()
        self.initial.setdefault("cosa", self.SCHEDA)
        self.initial["scheda"] = self.initial.get("scheda") or (oggi and oggi.pk)

    def clean(self):
        dati = super().clean()
        if not self.ha_schede or dati.get("cosa") == self.LIBERO:
            dati["scheda"] = None
        elif not dati.get("scheda") and not self.errors:
            self.add_error("scheda", "Scegli la scheda da iniziare.")
        return dati


class NuovaAttivitaForm(forms.Form):
    """Un tipo esistente oppure uno nuovo, che resta personale."""

    tipo = forms.ModelChoiceField(TipoAttivita.objects.none(), required=False)
    altro = forms.CharField(max_length=40, required=False)

    def __init__(self, utente, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.utente = utente
        self.fields["tipo"].queryset = TipoAttivita.objects.per(utente)

    def clean(self):
        dati = super().clean()
        if not dati.get("tipo") and not dati.get("altro") and not self.errors:
            raise forms.ValidationError("Scegli un'attività o scrivi il nome di una nuova.")
        return dati

    def tipo_scelto(self):
        if self.cleaned_data["tipo"]:
            return self.cleaned_data["tipo"]
        nome = self.cleaned_data["altro"]
        esistente = self.fields["tipo"].queryset.filter(nome__iexact=nome).first()
        return esistente or TipoAttivita.objects.create(nome=nome, utente=self.utente)


class TempiForm(forms.Form):
    """Millisecondi aggiunti (o tolti) all'inizio e alla fine: li calcola tempi.js."""

    MASSIMO = 12 * 60 * 60 * 1000

    prima = forms.IntegerField(
        min_value=-MASSIMO, max_value=MASSIMO, initial=0, widget=forms.HiddenInput
    )
    dopo = forms.IntegerField(
        min_value=-MASSIMO, max_value=MASSIMO, initial=0, widget=forms.HiddenInput
    )
    sposta = forms.TypedChoiceField(
        choices=[("0", ""), ("1", "")], coerce=lambda v: v == "1", initial="0",
        widget=forms.HiddenInput,
    )
    orari = forms.JSONField(widget=forms.HiddenInput)

    def clean(self):
        dati = super().clean()
        for campo in ("prima", "dopo"):
            if campo in dati:
                dati[campo] = timedelta(milliseconds=dati[campo])
        return dati


class AttivitaForm(forms.ModelForm):
    class Meta:
        model = Attivita
        fields = [
            "inizio", "fine", "distanza_km", "percorso", "dislivello_pos", "dislivello_neg", "note",
        ]
        widgets = {
            campo: forms.DateTimeInput(
                attrs={"type": "datetime-local", "step": 1}, format="%Y-%m-%dT%H:%M:%S"
            )
            for campo in ("inizio", "fine")
        } | {
            "note": forms.Textarea(attrs={"rows": 3}),
            "percorso": forms.TextInput(attrs={"placeholder": "Facoltativo"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["fine"].required = True
        if self.instance.tipo.palestra:
            for campo in ("distanza_km", "percorso", "dislivello_pos", "dislivello_neg"):
                del self.fields[campo]

    def clean(self):
        dati = super().clean()
        inizio, fine = dati.get("inizio"), dati.get("fine")
        if not inizio or not fine:
            return dati
        # Il campo mostra i secondi interi: se non è cambiato tieni l'orario esatto.
        for campo in ("inizio", "fine"):
            originale = getattr(self.instance, campo)
            if originale and originale.replace(microsecond=0) == dati[campo]:
                dati[campo] = originale
        if dati["fine"] < dati["inizio"]:
            self.add_error("fine", "La fine deve venire dopo l'inizio.")
            return dati
        fuori = self.instance.svolti.filter(inizio__lt=dati["inizio"]) | self.instance.svolti.filter(
            fine__gt=dati["fine"]
        )
        if fuori.exists():
            self.add_error(
                None, "Con questi orari alcuni esercizi resterebbero fuori dall'allenamento."
            )
        if self.instance.durata_s is not None:
            # La durata è senza pause: si allunga o si accorcia quanto gli orari.
            era = self.instance.fine - self.instance.inizio
            cambio = (dati["fine"] - dati["inizio"] - era).total_seconds()
            self.instance.durata_s = max(0, round(self.instance.durata_s + cambio))
        return dati
