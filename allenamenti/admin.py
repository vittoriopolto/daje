from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from django.urls import path
from django.utils.html import format_html

from .models import Esercizio, Muscolo, TipoAttivita, Utente
from .views import importa


@admin.register(Utente)
class UtenteAdmin(UserAdmin):
    list_display = ["username", "first_name", "is_staff", "ruolo_atleta", "ruolo_trainer"]
    list_editable = ["is_staff", "ruolo_atleta", "ruolo_trainer"]
    list_filter = ["is_staff", "ruolo_atleta", "ruolo_trainer", "is_active"]
    fieldsets = [
        UserAdmin.fieldsets[0],
        ("Ruoli", {"fields": ["is_staff", "ruolo_atleta", "ruolo_trainer"]}),
        ("Persona", {"fields": ["first_name", "last_name", "email", "is_active"]}),
        ("Date", {"fields": ["last_login", "date_joined"]}),
    ]
    add_fieldsets = [
        *UserAdmin.add_fieldsets,
        ("Ruoli", {"fields": ["first_name", "is_staff", "ruolo_atleta", "ruolo_trainer"]}),
    ]

    def get_urls(self):
        protetta = self.admin_site.admin_view
        return [
            path("importa-garmin/", protetta(importa.pagina), name="importa_garmin"),
            path("importa-garmin/carica/", protetta(importa.carica), name="importa_garmin_carica"),
            path("importa-garmin/avanza/", protetta(importa.avanza), name="importa_garmin_avanza"),
            *super().get_urls(),
        ]


@admin.register(Muscolo)
class MuscoloAdmin(admin.ModelAdmin):
    list_display = ["nome", "ordine"]
    list_editable = ["ordine"]


@admin.register(Esercizio)
class EsercizioAdmin(admin.ModelAdmin):
    list_display = ["nome", "tipo", "macchina", "elenco_muscoli", "ha_gif", "attivo"]
    list_filter = ["tipo", "attivo", "muscoli"]
    search_fields = ["nome", "macchina"]
    filter_horizontal = ["muscoli"]
    readonly_fields = ["anteprima"]
    fields = ["nome", "tipo", "macchina", "muscoli", "gif", "anteprima", "attivo"]

    def get_queryset(self, request):
        return super().get_queryset(request).prefetch_related("muscoli")

    @admin.display(description="muscoli")
    def elenco_muscoli(self, esercizio):
        return ", ".join(m.nome for m in esercizio.muscoli.all())

    @admin.display(description="gif", boolean=True)
    def ha_gif(self, esercizio):
        return bool(esercizio.gif)

    @admin.display(description="anteprima")
    def anteprima(self, esercizio):
        if not esercizio.gif:
            return "Nessuna GIF caricata"
        return format_html('<img src="{}" alt="" style="max-height:240px">', esercizio.gif.url)


@admin.register(TipoAttivita)
class TipoAttivitaAdmin(admin.ModelAdmin):
    """Solo i tipi comuni: quelli personali restano privati di chi li crea."""

    list_display = ["nome", "colore", "ordine"]
    list_editable = ["ordine"]
    fields = ["nome", "colore", "ordine"]

    def get_queryset(self, request):
        return super().get_queryset(request).filter(utente=None)

    def has_delete_permission(self, request, obj=None):
        if obj is not None and obj.palestra:
            return False
        return super().has_delete_permission(request, obj)

    def get_actions(self, request):
        azioni = super().get_actions(request)
        azioni.pop("delete_selected", None)
        return azioni
