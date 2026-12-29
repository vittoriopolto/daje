from django.contrib.auth.views import LoginView, LogoutView
from django.urls import path

from .views import atleti, attivita, catalogo, live, schede
from .views.manifest import icona_ios, manifest

urlpatterns = [
    path("", attivita.home, name="oggi"),
    path("accedi/", LoginView.as_view(redirect_authenticated_user=True), name="accedi"),
    path("esci/", LogoutView.as_view(), name="esci"),
    path("registrati/", attivita.registrati, name="registrati"),
    path("manifest.webmanifest", manifest, name="manifest"),
    path("apple-touch-icon.png", icona_ios),
    path("apple-touch-icon-precomposed.png", icona_ios),
    # Schede
    path("schede/", schede.elenco, name="schede"),
    path("schede/nuova/", schede.nuova, name="scheda_nuova"),
    path("schede/<int:pk>/", schede.dettaglio, name="scheda"),
    path("schede/<int:pk>/modifica/", schede.modifica, name="scheda_modifica"),
    path("schede/<int:pk>/elimina/", schede.elimina, name="scheda_elimina"),
    path("schede/<int:pk>/aggiungi/", schede.aggiungi, name="scheda_aggiungi"),
    path("schede/<int:pk>/inizia/", live.inizia_scheda, name="scheda_inizia"),
    path("voci/<int:pk>/valori/", schede.voce_valori, name="voce_valori"),
    path("voci/<int:pk>/sposta/", schede.voce_sposta, name="voce_sposta"),
    path("voci/<int:pk>/rimuovi/", schede.voce_rimuovi, name="voce_rimuovi"),
    # Atleti del trainer
    path("atleti/", atleti.elenco, name="atleti"),
    path("atleti/<int:pk>/", atleti.storico, name="atleta"),
    path("atleti/<int:pk>/attivita/<int:attivita_pk>/", atleti.attivita, name="atleta_svolta"),
    path("richieste/<int:pk>/", atleti.rispondi, name="richiesta"),
    path("atleti/<int:pk>/togli/", atleti.togli, name="atleta_togli"),
    # Catalogo e preset
    path("esercizi/", catalogo.elenco, name="esercizi"),
    path("esercizi/nuovo/", catalogo.nuovo, name="esercizio_nuovo"),
    path("esercizi/<int:pk>/", catalogo.dettaglio, name="esercizio"),
    path("esercizi/<int:pk>/modifica/", catalogo.modifica, name="esercizio_modifica"),
    # Attività
    path("attivita/", attivita.storico, name="attivita"),
    path("attivita/nuova/", attivita.nuova, name="attivita_nuova"),
    path("attivita/<int:pk>/", attivita.dettaglio, name="attivita_dettaglio"),
    path("attivita/<int:pk>/modifica/", attivita.modifica, name="attivita_modifica"),
    path("attivita/<int:pk>/annulla-tempi/", attivita.annulla_tempi, name="attivita_annulla_tempi"),
    path("attivita/<int:pk>/elimina/", attivita.elimina, name="attivita_elimina"),
    # Allenamento in corso
    path("live/", live.live, name="live"),
    path("live/nuovo/", live.nuovo, name="live_nuovo"),
    path("live/aggiungi/<str:sezione>/", live.aggiungi, name="live_aggiungi"),
    path("live/termina/", live.termina, name="live_termina"),
    path("live/annulla/", live.annulla, name="live_annulla"),
    path("svolti/<int:pk>/valori/", live.valori, name="svolto_valori"),
    path("svolti/<int:pk>/<str:azione>/", live.azione, name="svolto_azione"),
]
