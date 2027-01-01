import json
from datetime import datetime, timedelta
from decimal import Decimal
from io import BytesIO
from tempfile import TemporaryDirectory

from PIL import Image
from django.conf import settings
from django.contrib.staticfiles import finders
from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from allenamenti.tempi import fotografia
from allenamenti.models import (
    Attivita, Esercizio, EsercizioSvolto, Preset, Scheda, TipoAttivita, Utente, VoceScheda,
)


class Base(TestCase):
    def setUp(self):
        self.anna = Utente.objects.create_user("anna", password="x", ruolo_trainer=True)
        self.bruno = Utente.objects.create_user("bruno", password="x")
        self.client.force_login(self.anna)
        self.panca = Esercizio.objects.get(nome="Panca piana")
        self.croci = Esercizio.objects.get(nome="Croci ai cavi")
        self.tapis = Esercizio.objects.get(nome="Tapis roulant")
        self.corsa = TipoAttivita.objects.get(codice="corsa")

    def posta(self, nome, /, *args, **dati):
        return self.client.post(reverse(nome, args=args), dati)

    def scheda(self, utente=None, **extra):
        return Scheda.objects.create(utente=utente or self.anna, nome="Petto", **extra)

    def avvia(self):
        """Allenamento con panca (4 serie) e tapis roulant."""
        scheda = self.scheda()
        VoceScheda.objects.create(
            scheda=scheda, esercizio=self.panca, sezione="funzionale", serie=4, ripetizioni=10
        )
        VoceScheda.objects.create(scheda=scheda, esercizio=self.tapis, sezione="cardio", durata_min=15)
        self.posta("scheda_inizia", scheda.pk)
        attivita = Attivita.objects.get(utente=self.anna)
        return attivita, *attivita.svolti.order_by("pk")


class AccessoTest(Base):
    def test_senza_accesso_si_va_al_login(self):
        self.client.logout()
        for nome in ("oggi", "schede", "esercizi", "attivita", "live"):
            self.assertRedirects(
                self.client.get(reverse(nome)), f"/accedi/?next={reverse(nome)}"
            )

    def test_registrazione(self):
        self.client.logout()
        r = self.posta(
            "registrati", username="carla", password1="unaPassw0rd!", password2="unaPassw0rd!"
        )
        self.assertRedirects(r, "/")

    def test_registrazione_chiusa(self):
        self.client.logout()
        with self.settings(REGISTRAZIONE_APERTA=False):
            self.assertEqual(self.client.get("/registrati/").status_code, 404)

    def test_dati_altrui_irraggiungibili(self):
        scheda = self.scheda(self.bruno)
        voce = VoceScheda.objects.create(scheda=scheda, esercizio=self.panca, sezione="funzionale")
        ora = timezone.now()
        fatta = Attivita.objects.create(utente=self.bruno, tipo=self.corsa, inizio=ora, fine=ora)
        svolto = EsercizioSvolto.objects.create(
            attivita=fatta, esercizio=self.panca, sezione="funzionale"
        )
        privato = TipoAttivita.objects.create(nome="Segreto", utente=self.bruno)
        for nome, pk in [
            ("scheda", scheda.pk), ("scheda_modifica", scheda.pk),
            ("attivita_dettaglio", fatta.pk), ("attivita_modifica", fatta.pk),
            ("svolto_valori", svolto.pk),
        ]:
            self.assertEqual(self.client.get(reverse(nome, args=[pk])).status_code, 404, nome)
        for nome, pk in [
            ("scheda_elimina", scheda.pk), ("scheda_aggiungi", scheda.pk),
            ("scheda_inizia", scheda.pk), ("voce_valori", voce.pk), ("voce_sposta", voce.pk),
            ("voce_rimuovi", voce.pk), ("attivita_elimina", fatta.pk), ("svolto_valori", svolto.pk),
        ]:
            self.assertEqual(self.posta(nome, pk).status_code, 404, nome)
        self.posta("attivita_nuova", tipo=privato.pk)
        self.assertFalse(self.anna.attivita.exists())
        self.assertNotContains(self.client.get("/attivita/nuova/"), "Segreto")


class SchedeTest(Base):
    def test_funzionale_chiede_i_muscoli(self):
        r = self.posta("scheda_nuova", utente=self.anna.pk, nome="Gambe", tipo="funzionale")
        self.assertContains(r, "Scegli almeno un muscolo")
        self.posta("scheda_nuova", utente=self.anna.pk, nome="Gambe", tipo="funzionale", muscoli=[1])
        self.assertEqual(self.anna.schede.get().sezioni, ["funzionale"])

    def test_full_non_diventa_funzionale_perdendo_esercizi(self):
        scheda = self.scheda()
        VoceScheda.objects.create(scheda=scheda, esercizio=self.tapis, sezione="cardio")
        r = self.posta("scheda_modifica", scheda.pk, nome="P", tipo="funzionale", muscoli=[1])
        self.assertContains(r, "toglili prima")

    def test_aggiungi_sposta_togli(self):
        scheda = self.scheda()
        for e in (self.panca, self.croci):
            self.posta("scheda_aggiungi", scheda.pk, esercizio=e.pk, sezione="funzionale")
        prima, seconda = scheda.voci.all()
        self.posta("voce_sposta", seconda.pk, verso="su")
        self.assertEqual(list(scheda.voci.all()), [seconda, prima])
        self.posta("voce_sposta", seconda.pk, verso="su")
        self.assertEqual(list(scheda.voci.all()), [seconda, prima])
        self.posta("voce_rimuovi", seconda.pk)
        self.assertEqual(list(scheda.voci.all()), [prima])

    def test_trascina(self):
        scheda = self.scheda()
        a, b, c, d = (
            VoceScheda.objects.create(scheda=scheda, esercizio=self.panca, sezione=s, ordine=n)
            for n, s in ((0, "funzionale"), (1, "funzionale"), (2, "funzionale"), (0, "cardio"))
        )
        funzionali = scheda.voci.filter(sezione="funzionale")
        for posizione, atteso in ((2, [b, c, a]), (0, [a, b, c]), (9, [a, b, c]), (-1, [a, b, c]), ("x", [a, b, c])):
            self.posta("voce_sposta", a.pk, posizione=posizione)
            self.assertEqual(list(funzionali.all()), atteso, posizione)
        d.refresh_from_db()
        self.assertEqual(d.ordine, 0)

    def test_valori_salvati_o_rifiutati(self):
        scheda = self.scheda()
        voce = VoceScheda.objects.create(scheda=scheda, esercizio=self.panca, sezione="funzionale")
        url, testa = reverse("voce_valori", args=[voce.pk]), {"X-Requested-With": "fetch"}
        p = f"v{voce.pk}-"
        r = self.client.post(url, {p + "serie": 4, p + "peso": "62.5"}, headers=testa)
        self.assertEqual(r.json(), {"errori": {}})
        r = self.client.post(url, {p + "serie": 99}, headers=testa)
        self.assertEqual(r.status_code, 400)
        voce.refresh_from_db()
        self.assertEqual((voce.serie, voce.peso), (4, Decimal("62.5")))

    def test_pagina_mostra_il_preset(self):
        Preset.objects.create(utente=self.anna, esercizio=self.panca, peso=Decimal("60.00"))
        scheda = self.scheda()
        VoceScheda.objects.create(scheda=scheda, esercizio=self.panca, sezione="funzionale")
        self.assertContains(self.client.get(scheda.get_absolute_url()), 'placeholder="60"')


class LiveTest(Base):
    def test_valori_scheda_poi_preset(self):
        Preset.objects.create(utente=self.anna, esercizio=self.panca, serie=3, peso=60)
        Preset.objects.create(utente=self.bruno, esercizio=self.panca, peso=100)
        _, panca, _ = self.avvia()
        self.assertEqual((panca.serie, panca.ripetizioni, panca.peso), (4, 10, 60))

    def test_serie_dopo_serie(self):
        _, panca, _ = self.avvia()
        self.posta("svolto_azione", panca.pk, "inizia")
        for _ in range(2):  # doppio tocco
            self.posta("svolto_azione", panca.pk, "serie", numero=1)
        panca.refresh_from_db()
        self.assertEqual(panca.serie_fatte, 1)
        self.assertTrue(panca.in_corso)
        self.assertContains(self.client.get("/live/"), "Serie 2 fatta")
        self.posta("svolto_azione", panca.pk, "serie", numero=4)
        panca.refresh_from_db()
        self.assertTrue(panca.fatto)
        self.assertLess(panca.inizio, panca.fine)

    def test_trascina_quelli_da_fare(self):
        _, a, _ = self.avvia()
        b, c, d = (
            EsercizioSvolto.objects.create(
                attivita=a.attivita, esercizio=self.panca, sezione=a.sezione, ordine=a.ordine + n
            )
            for n in (1, 2, 3)
        )
        elenco = a.attivita.svolti.filter(sezione=a.sezione)
        self.posta("svolto_azione", b.pk, "inizia")
        self.posta("svolto_azione", b.pk, "sposta", posizione=0)  # in corso: resta dov'è
        self.assertEqual(list(elenco.all()), [a, b, c, d])
        self.posta("svolto_azione", a.pk, "sposta", posizione=2)
        self.assertEqual(list(elenco.all()), [c, b, d, a])
        self.posta("svolto_azione", a.pk, "sposta", verso="su")
        self.assertEqual(list(elenco.all()), [c, b, a, d])
        self.posta("svolto_azione", b.pk, "conferma")
        self.posta("svolto_azione", d.pk, "scegli")
        self.posta("svolto_azione", a.pk, "sposta", posizione=0)
        self.assertEqual(self.client.get("/live/").context["attuale"], a)
        self.client.force_login(self.bruno)
        self.posta("svolto_azione", a.pk, "sposta", posizione=2)
        self.assertEqual(list(elenco.all()), [a, b, c, d])

    def test_tempo_tra_le_serie(self):
        _, panca, tapis = self.avvia()
        self.posta("svolto_azione", panca.pk, "inizia")
        self.assertNotContains(self.client.get("/live/"), "data-giro")
        self.posta("svolto_azione", panca.pk, "serie", numero=1)
        panca.refresh_from_db()
        prima = panca.ultima_serie_alle
        self.assertContains(self.client.get("/live/"), 'data-giro="60"')
        self.posta("svolto_azione", panca.pk, "serie", numero=1)  # doppio tocco
        panca.refresh_from_db()
        self.assertEqual(panca.ultima_serie_alle, prima)
        self.posta("svolto_azione", panca.pk, "serie", numero=2)
        panca.refresh_from_db()
        self.assertGreater(panca.ultima_serie_alle, prima)
        self.posta("svolto_azione", panca.pk, "serie", numero=4)
        self.assertNotContains(self.client.get("/live/"), "Serie 5")
        self.posta("svolto_azione", panca.pk, "azzera")
        panca.refresh_from_db()
        self.assertIsNone(panca.ultima_serie_alle)

    def test_tempo_tra_le_serie_solo_nel_funzionale(self):
        _, panca, _ = self.avvia()
        EsercizioSvolto.objects.filter(pk=panca.pk).update(sezione="riscaldamento")
        self.posta("svolto_azione", panca.pk, "inizia")
        self.posta("svolto_azione", panca.pk, "serie", numero=1)
        self.assertNotContains(self.client.get("/live/"), "data-giro")

    def test_recupero_dopo_l_ultima_serie(self):
        _, panca, tapis = self.avvia()
        aggiungi, valori = reverse("live_aggiungi", args=["cardio"]), reverse("svolto_valori", args=[tapis.pk])
        self.assertNotContains(self.client.get("/live/"), "Recupero")
        self.posta("svolto_azione", panca.pk, "inizia")
        self.posta("svolto_azione", panca.pk, "serie", numero=3)
        for url in ("/live/", aggiungi, valori):
            self.assertNotContains(self.client.get(url), "Recupero")
        self.posta("svolto_azione", panca.pk, "serie", numero=4)
        panca.refresh_from_db()
        self.assertEqual(self.client.get("/live/").context["recupero"], panca.fine)
        for url in ("/live/", aggiungi, valori):
            self.assertContains(self.client.get(url), "Recupero")
        self.posta("svolto_azione", tapis.pk, "inizia")
        self.assertNotContains(self.client.get("/live/"), "Recupero")
        # Anche quando non resta niente: nell'allenamento libero si aggiunge un esercizio per volta.
        self.posta("svolto_azione", tapis.pk, "conferma")
        self.assertContains(self.client.get("/live/"), "Recupero")

    def test_scegliere_il_prossimo(self):
        _, panca, tapis = self.avvia()
        self.assertEqual(self.client.get("/live/").context["attuale"], panca)
        self.posta("svolto_azione", tapis.pk, "scegli")
        self.assertEqual(self.client.get("/live/").context["attuale"], tapis)
        tapis.refresh_from_db()
        self.assertIsNone(tapis.inizio)
        self.posta("svolto_azione", tapis.pk, "conferma")
        self.assertEqual(self.client.get("/live/").context["attuale"], panca)

    def test_l_esercizio_in_corso_resta_nell_elenco(self):
        _, panca, tapis = self.avvia()
        self.assertContains(self.client.get("/live/"), "esercizio 1 di 2")
        self.posta("svolto_azione", tapis.pk, "inizia")
        pagina = self.client.get("/live/")
        self.assertContains(pagina, "<strong>In corso</strong>", count=1)
        self.assertContains(pagina, "<h3>Tapis roulant</h3>", count=1)
        self.assertContains(pagina, "<h3>Panca piana</h3>", count=1)
        self.posta("svolto_azione", tapis.pk, "conferma")
        self.assertContains(self.client.get("/live/"), "esercizio 2 di 2")

    def test_schermo_acceso_solo_con_un_esercizio_in_corso(self):
        _, panca, _ = self.avvia()
        self.assertNotContains(self.client.get("/live/"), "data-sveglio")
        self.posta("svolto_azione", panca.pk, "inizia")
        self.assertContains(self.client.get("/live/"), "data-sveglio")
        self.posta("svolto_azione", panca.pk, "conferma")
        self.assertNotContains(self.client.get("/live/"), "data-sveglio")

    def test_un_solo_esercizio_in_corso(self):
        _, panca, tapis = self.avvia()
        self.posta("svolto_azione", panca.pk, "inizia")
        r = self.client.post(reverse("svolto_azione", args=[tapis.pk, "inizia"]), follow=True)
        self.assertContains(r, "Prima chiudi l&#x27;esercizio in corso")
        tapis.refresh_from_db()
        self.assertIsNone(tapis.inizio)

    def test_conferma_diretta_parte_dal_precedente(self):
        attivita, panca, tapis = self.avvia()
        self.posta("svolto_azione", panca.pk, "conferma")
        self.posta("svolto_azione", tapis.pk, "conferma")
        panca.refresh_from_db(), tapis.refresh_from_db()
        self.assertEqual(panca.inizio, attivita.inizio)
        self.assertEqual(tapis.inizio, panca.fine)

    def test_conferma_durante_un_altro_esercizio(self):
        _, panca, tapis = self.avvia()
        self.posta("svolto_azione", panca.pk, "inizia")
        self.posta("svolto_azione", tapis.pk, "conferma")
        tapis.refresh_from_db()
        self.assertTrue(tapis.fatto)

    def test_aggiungi_togli_riapri(self):
        attivita, panca, tapis = self.avvia()
        self.posta("live_aggiungi", "riscaldamento", esercizio=self.croci.pk)
        self.assertEqual(attivita.svolti.filter(sezione="riscaldamento").count(), 1)
        for _ in range(2):
            self.assertRedirects(self.posta("svolto_azione", tapis.pk, "rimuovi"), "/live/")
        self.posta("svolto_azione", panca.pk, "conferma")
        self.posta("svolto_azione", panca.pk, "azzera")
        panca.refresh_from_db()
        self.assertEqual((panca.inizio, panca.fine, panca.serie_fatte), (None, None, 0))
        self.assertEqual(attivita.scheda.voci.count(), 2)

    def test_cambia_valori_e_preset(self):
        _, panca, _ = self.avvia()
        self.posta("svolto_valori", panca.pk, serie=3, ripetizioni=8, peso="65")
        self.assertFalse(Preset.objects.exists())
        self.posta("svolto_valori", panca.pk, serie=3, ripetizioni=8, peso="65", preset=1)
        self.assertEqual(Preset.objects.get(utente=self.anna).peso, 65)

    def test_una_sola_attivita_per_volta(self):
        self.avvia()
        self.posta("live_nuovo", cosa="libero")
        self.posta("attivita_nuova", tipo=self.corsa.pk)
        self.assertEqual(self.anna.attivita.count(), 1)

    def test_termina(self):
        attivita, panca, tapis = self.avvia()
        self.posta("svolto_azione", panca.pk, "inizia")
        self.posta("svolto_azione", panca.pk, "serie", numero=2)
        self.assertContains(self.client.get("/live/termina/"), "con 2 serie su 4")
        r = self.posta("live_termina")
        self.assertRedirects(r, attivita.get_absolute_url())
        attivita.refresh_from_db(), panca.refresh_from_db(), tapis.refresh_from_db()
        self.assertLessEqual(panca.fine, attivita.fine)
        self.assertEqual(panca.serie_fatte, 2)
        self.assertFalse(tapis.fatto)
        self.assertContains(self.client.get(attivita.get_absolute_url()), "fatte 2 serie su 4")

    def test_annulla(self):
        self.avvia()
        self.posta("live_annulla")
        self.assertFalse(Attivita.objects.exists())


class AttivitaTest(Base):
    def test_inizia_ferma_completa(self):
        self.assertRedirects(self.posta("attivita_nuova", tipo=self.corsa.pk), "/live/")
        corsa = self.anna.attivita.get()
        modifica = reverse("attivita_modifica", args=[corsa.pk])
        self.assertRedirects(self.posta("live_termina"), modifica)
        corsa.refresh_from_db()
        locale = {
            c: timezone.localtime(getattr(corsa, c)).strftime("%Y-%m-%dT%H:%M:%S")
            for c in ("inizio", "fine")
        }
        r = self.client.post(modifica, {**locale, "distanza_km": "5.2", "dislivello_pos": 80})
        self.assertRedirects(r, corsa.get_absolute_url())
        dopo = self.anna.attivita.get()
        self.assertEqual((dopo.inizio, dopo.fine), (corsa.inizio, corsa.fine))
        self.assertContains(self.client.get(corsa.get_absolute_url()), "5,2 km")

    def test_orari_impossibili(self):
        ora = timezone.now()
        corsa = Attivita.objects.create(utente=self.anna, tipo=self.corsa, inizio=ora, fine=ora)
        r = self.posta(
            "attivita_modifica", corsa.pk, inizio="2026-01-02T10:00:00", fine="2026-01-02T09:00:00"
        )
        self.assertContains(r, "La fine deve venire dopo")

    def test_orari_che_tagliano_gli_esercizi(self):
        attivita, panca, _ = self.avvia()
        self.posta("svolto_azione", panca.pk, "conferma")
        self.posta("live_termina")
        prima = timezone.localtime() - timedelta(days=1)
        r = self.posta(
            "attivita_modifica", attivita.pk,
            inizio=prima.strftime("%Y-%m-%dT%H:%M:%S"), fine=prima.strftime("%Y-%m-%dT%H:%M:%S"),
        )
        self.assertContains(r, "fuori dall")

    def test_tipo_personale_non_si_duplica(self):
        self.posta("attivita_nuova", altro="Nuoto")
        self.posta("live_annulla")
        self.posta("attivita_nuova", altro="nuoto")
        self.assertEqual(TipoAttivita.objects.filter(utente=self.anna).count(), 1)
        self.posta("live_annulla")
        self.posta("attivita_nuova", altro="corsa")
        self.assertEqual(self.anna.attivita.get().tipo, self.corsa)


class TempiTest(Base):
    """Tapis 10:00-10:10, panca 10:12-10:22, croci 10:23-10:31; allenamento fino alle 10:32."""

    def setUp(self):
        super().setUp()
        self.base = timezone.make_aware(datetime(2026, 12, 29, 10))
        self.attivita = Attivita.objects.create(
            utente=self.anna, tipo=TipoAttivita.objects.get(codice="palestra"),
            inizio=self.base, fine=self.ora(32),
        )
        self.primo, self.medio, self.ultimo = (
            EsercizioSvolto.objects.create(
                attivita=self.attivita, esercizio=e, sezione=sezione,
                inizio=self.ora(da), fine=self.ora(a),
            )
            for e, sezione, da, a in (
                (self.tapis, "riscaldamento", 0, 10),
                (self.panca, "funzionale", 12, 22),
                (self.croci, "funzionale", 23, 31),
            )
        )

    def ora(self, minuti):
        return self.base + timedelta(minutes=minuti)

    def correggi(self, svolto, prima=0, dopo=0, sposta=0, orari=None, **valori):
        orari = orari or fotografia(Attivita.objects.get(pk=self.attivita.pk))
        return self.posta(
            "svolto_valori", svolto.pk, prima=prima * 60000, dopo=dopo * 60000,
            sposta=sposta, orari=json.dumps(orari), **valori,
        )

    def minuti(self):
        """Inizio e fine di ogni esercizio, poi dell'allenamento, in minuti dalle 10."""
        self.attivita.refresh_from_db()
        righe = [*self.attivita.svolti.order_by("pk"), self.attivita]
        return [tuple((t - self.base) / timedelta(minutes=1) for t in (r.inizio, r.fine)) for r in righe]

    def test_iniziato_prima_usa_la_pausa(self):
        self.assertRedirects(self.correggi(self.medio, prima=2), self.attivita.get_absolute_url())
        self.assertEqual(self.minuti(), [(0, 10), (10, 22), (23, 31), (0, 32)])

    def test_iniziato_prima_accorcia_il_precedente(self):
        self.correggi(self.medio, prima=5)
        self.assertEqual(self.minuti(), [(0, 7), (7, 22), (23, 31), (0, 32)])

    def test_finito_dopo_accorcia_il_successivo(self):
        self.correggi(self.medio, dopo=3)
        self.assertEqual(self.minuti(), [(0, 10), (12, 25), (25, 31), (0, 32)])

    def test_finito_dopo_sposta_il_resto(self):
        self.correggi(self.medio, dopo=3, sposta=1)
        self.assertEqual(self.minuti(), [(0, 10), (12, 25), (26, 34), (0, 35)])

    def test_accorcia(self):
        self.correggi(self.medio, dopo=-3, sposta=1)
        self.assertEqual(self.minuti(), [(0, 10), (12, 19), (20, 28), (0, 29)])

    def test_primo_e_ultimo_allungano_l_allenamento(self):
        self.correggi(self.primo, prima=4)
        self.correggi(self.ultimo, dopo=5)
        self.assertEqual(self.minuti(), [(-4, 10), (12, 22), (23, 36), (-4, 36)])

    def test_correzioni_impossibili(self):
        prima = self.minuti()
        for dati in ({"prima": 12}, {"dopo": 9}, {"dopo": -10}):
            r = self.correggi(self.medio, serie=5, **dati)
            self.assertContains(r, 'role="alert"')
        self.assertEqual(self.minuti(), prima)
        self.medio.refresh_from_db()
        self.assertIsNone(self.medio.serie)

    def test_orari_cambiati_nel_frattempo(self):
        vecchi = fotografia(self.attivita)
        self.correggi(self.medio, prima=1)
        self.assertContains(self.correggi(self.medio, prima=1, orari=vecchi), "cambiati nel frattempo")
        self.assertEqual(self.minuti()[1], (11, 22))

    def test_chi_si_sovrappone_resta_com_e(self):
        EsercizioSvolto.objects.filter(pk=self.primo.pk).update(fine=self.ora(20))
        self.correggi(self.medio, prima=3)
        self.assertEqual(self.minuti()[:2], [(0, 20), (9, 22)])

    def test_insieme_ai_valori(self):
        self.correggi(self.medio, prima=1, serie=4, ripetizioni=10, peso="60")
        self.medio.refresh_from_db()
        self.assertEqual((self.medio.serie, self.medio.inizio), (4, self.ora(11)))

    def test_annulla(self):
        prima = self.minuti()
        self.correggi(self.medio, dopo=3, sposta=1)
        url = self.attivita.get_absolute_url()
        self.assertContains(self.client.get(url), "Tempi aggiornati")
        self.assertNotContains(self.client.get(url), "Tempi aggiornati")
        self.posta("attivita_annulla_tempi", self.attivita.pk)
        self.assertEqual(self.minuti(), prima)
        r = self.client.post(reverse("attivita_annulla_tempi", args=[self.attivita.pk]), follow=True)
        self.assertContains(r, "Non posso più annullare")

    def test_dettaglio(self):
        r = self.client.get(self.attivita.get_absolute_url())
        self.assertContains(r, "left:37.50%;width:31.25%")
        self.assertContains(r, "Pause <b>4 min</b>")
        self.assertEqual([f"{timezone.localtime(t['ora']):%H:%M}" for t in r.context["tempo"]["tacche"]], ["10:10", "10:20"])

    def test_il_trainer_vede_ma_non_corregge(self):
        self.bruno.ruolo_trainer = True
        self.bruno.save()
        self.bruno.atleti.add(self.anna)
        self.client.force_login(self.bruno)
        r = self.client.get(reverse("atleta_svolta", args=[self.anna.pk, self.attivita.pk]))
        self.assertContains(r, 'id="barra-tempo"')
        self.assertNotContains(r, "/valori/")

    def test_riepilogo_in_ordine_di_esecuzione(self):
        EsercizioSvolto.objects.filter(pk=self.primo.pk).update(ordine=9)
        self.ultimo.inizio, self.ultimo.fine = self.ora(-9), self.ora(-1)
        self.ultimo.save()
        r = self.client.get(self.attivita.get_absolute_url())
        self.assertEqual(r.context["fatti"], [self.ultimo, self.primo, self.medio])

    def test_solo_i_propri(self):
        self.client.force_login(self.bruno)
        for r in (self.correggi(self.medio, prima=1), self.posta("attivita_annulla_tempi", self.attivita.pk)):
            self.assertEqual(r.status_code, 404)


class PagineTest(Base):
    def test_pagine_piene_e_vuote(self):
        nomi = ("oggi", "schede", "scheda_nuova", "esercizi", "attivita", "attivita_nuova")
        for nome in nomi:
            self.assertEqual(self.client.get(reverse(nome)).status_code, 200)
        self.scheda(giorno=timezone.localdate().weekday())
        self.posta("attivita_nuova", tipo=self.corsa.pk)
        self.posta("live_termina")
        for nome in nomi:
            self.assertEqual(self.client.get(reverse(nome)).status_code, 200)
        self.assertContains(self.client.get("/"), "La scheda di oggi")
        for e in (self.panca, self.tapis):
            self.assertEqual(self.client.get(e.get_absolute_url()).status_code, 200)

    def test_elenchi_in_ordine(self):
        ora = timezone.now()
        for giorni in (3, 1, 2):
            quando = ora - timedelta(days=giorni)
            Attivita.objects.create(
                utente=self.anna, tipo=self.corsa, nome=f"a{giorni}", inizio=quando, fine=quando
            )
        for giorno in (4, None, 1):
            self.scheda(giorno=giorno)
        pagina = self.client.get("/attivita/").context["elenco"]
        self.assertEqual([a.nome for a in pagina], ["a1", "a2", "a3"])
        schede = self.client.get("/schede/").context["schede"]
        self.assertEqual([s.giorno for s in schede], [1, 4, None])

    def test_preset(self):
        self.posta("esercizio", self.panca.pk, serie=4, ripetizioni=10, peso="60")
        self.posta("esercizio", self.panca.pk, serie=4, ripetizioni=10, peso="62.5")
        self.assertContains(self.client.get("/esercizi/"), "Preset: 4 × 10 · 62,5 kg")

    def test_backoffice(self):
        self.client.force_login(Utente.objects.create_superuser("capo", password="x"))
        for modello in ("esercizio", "muscolo", "tipoattivita", "utente"):
            url = reverse(f"admin:allenamenti_{modello}_changelist")
            self.assertEqual(self.client.get(url).status_code, 200, modello)
        url = reverse("admin:allenamenti_esercizio_change", args=[self.panca.pk])
        self.assertContains(self.client.get(url), "Nessuna GIF caricata")

    def test_carica_gif(self):
        self.client.force_login(Utente.objects.create_superuser("capo", password="x"))
        url = reverse("admin:allenamenti_esercizio_change", args=[self.panca.pk])
        dati = {"nome": "Panca piana", "tipo": "pesi", "macchina": "", "muscoli": [1], "attivo": "on"}
        with TemporaryDirectory() as cartella, self.settings(MEDIA_ROOT=cartella):
            for formato, accettato in (("png", False), ("gif", True)):
                file = BytesIO()
                Image.new("RGB", (4, 4), "red").save(file, formato)
                file.seek(0)
                file.name = f"panca.{formato}"
                self.client.post(url, {**dati, "gif": file})
                self.panca.refresh_from_db()
                self.assertEqual(bool(self.panca.gif), accettato, formato)
            self.assertContains(self.client.get(self.panca.get_absolute_url()), self.panca.gif.url)


class IconaTest(TestCase):
    def test_nome_e_icona_per_la_schermata_home(self):
        pagina = self.client.get("/accedi/")
        self.assertContains(pagina, 'name="apple-mobile-web-app-title" content="Daje"')
        self.assertContains(pagina, 'rel="apple-touch-icon"')
        dati = self.client.get("/manifest.webmanifest").json()
        self.assertEqual((dati["short_name"], dati["display"]), ("Daje", "standalone"))
        for icona in dati["icons"]:
            nome = icona["src"].removeprefix(settings.STATIC_URL)
            self.assertIsNotNone(finders.find(nome), nome)
        for nome in ("apple-touch-icon.png", "apple-touch-icon-precomposed.png"):
            r = self.client.get(f"/{nome}")
            self.assertRedirects(r, "/static/icona-180.png", fetch_redirect_response=False)
        self.assertContains(self.client.get("/backoffice/login/"), 'rel="apple-touch-icon"')


class RuoliTest(Base):
    def imposta(self, utente, trainer):
        self.anna.ruolo_atleta, self.anna.ruolo_trainer = utente, trainer
        self.anna.save()

    def stato(self, nome, *args):
        return self.client.get(reverse(nome, args=args)).status_code

    def test_solo_atleta_lancia_ma_non_crea(self):
        self.imposta(True, False)
        scheda = self.scheda()
        voce = VoceScheda.objects.create(scheda=scheda, esercizio=self.panca, sezione="funzionale")
        for nome, args in [
            ("scheda_nuova", []), ("scheda_modifica", [scheda.pk]), ("esercizio_nuovo", []),
        ]:
            self.assertEqual(self.stato(nome, *args), 403, nome)
        for nome, pk in [
            ("scheda_aggiungi", scheda.pk), ("scheda_elimina", scheda.pk),
            ("voce_valori", voce.pk), ("voce_sposta", voce.pk), ("voce_rimuovi", voce.pk),
        ]:
            self.assertEqual(self.posta(nome, pk).status_code, 403, nome)
        pagina = self.client.get(scheda.get_absolute_url())
        self.assertContains(pagina, "Inizia allenamento")
        self.assertNotContains(pagina, "Aggiungi esercizi")
        self.assertRedirects(self.posta("scheda_inizia", scheda.pk), "/live/")

    def test_scelta_prima_di_iniziare(self):
        self.assertContains(self.client.get("/live/nuovo/"), "Non hai ancora schede")
        scheda = self.scheda()
        altrui = self.scheda(utente=self.bruno)
        pagina = self.client.get(f"/live/nuovo/?scheda={scheda.pk}")
        self.assertContains(pagina, f'<option value="{scheda.pk}" selected>Petto</option>', html=True)
        self.assertContains(pagina, "Allenamento libero")
        self.assertFalse(self.anna.attivita.exists())
        for dati in ({"cosa": "scheda"}, {"cosa": "scheda", "scheda": altrui.pk}, {}):
            self.assertEqual(self.posta("live_nuovo", **dati).status_code, 200)
        self.assertFalse(self.anna.attivita.exists())
        self.assertRedirects(self.posta("live_nuovo", cosa="scheda", scheda=scheda.pk), "/live/")
        self.assertEqual(self.anna.attivita.get().scheda, scheda)
        self.assertRedirects(self.client.get("/live/nuovo/"), "/live/")

    def test_libero_ignora_la_scheda(self):
        self.posta("live_nuovo", cosa="libero", scheda=self.scheda().pk)
        self.assertIsNone(self.anna.attivita.get().scheda)

    def test_solo_atleta_fa_anche_l_allenamento_libero(self):
        self.imposta(True, False)
        self.assertContains(self.client.get("/"), "/live/nuovo/")
        self.assertRedirects(self.posta("live_nuovo"), "/live/")
        self.posta("live_aggiungi", "funzionale", esercizio=self.panca.pk)
        self.assertEqual(self.anna.attivita.get().svolti.get().esercizio, self.panca)

    def test_solo_trainer_crea_ma_non_si_allena(self):
        self.imposta(False, True)
        scheda = self.scheda()
        self.assertTemplateUsed(self.client.get("/"), "home_trainer.html")
        self.anna.atleti.add(self.bruno)
        self.assertEqual(self.stato("scheda_nuova"), 200)
        self.assertEqual(self.posta("scheda_inizia", scheda.pk).status_code, 403)
        for nome in ("live", "attivita", "attivita_nuova"):
            self.assertEqual(self.stato(nome), 403, nome)

    def test_nuovo_esercizio(self):
        r = self.posta("esercizio_nuovo", nome="Arnold press", tipo="pesi")
        self.assertContains(r, "Scegli almeno un muscolo")
        self.posta("esercizio_nuovo", nome="Arnold press", tipo="pesi", muscoli=[1, 3])
        nuovo = Esercizio.objects.get(nome="Arnold press")
        self.assertEqual((nuovo.creato_da, nuovo.muscoli.count()), (self.anna, 2))
        self.assertEqual(self.stato("esercizio_modifica", nuovo.pk), 200)
        self.assertEqual(self.stato("esercizio_modifica", self.panca.pk), 200)
        self.imposta(True, False)
        self.assertEqual(self.stato("esercizio_modifica", nuovo.pk), 403)

    def test_almeno_un_accesso(self):
        self.anna.ruolo_atleta = self.anna.ruolo_trainer = False
        with self.assertRaises(ValidationError):
            self.anna.full_clean()

    def test_admin(self):
        self.assertEqual(self.stato("admin:index"), 302)
        self.anna.is_staff = True
        self.imposta(False, False)
        self.anna.full_clean()
        self.assertRedirects(self.client.get("/"), "/backoffice/")
        self.assertNotContains(self.client.get("/esercizi/"), ">Schede<")
        self.assertEqual(self.stato("esercizio_modifica", self.panca.pk), 200)
        self.assertEqual(self.stato("admin:allenamenti_utente_add"), 200)
        pagina = self.client.get(reverse("admin:allenamenti_utente_change", args=[self.bruno.pk]))
        self.assertContains(pagina, "ruolo_trainer")
        self.assertEqual(self.client.get(reverse("admin:allenamenti_utente_changelist")).status_code, 200)

    def test_superuser_ha_entrambi(self):
        capo = Utente.objects.create_superuser("capo", password="x")
        self.assertTrue(capo.ruolo_atleta and capo.ruolo_trainer)


class TrainerTest(Base):
    """Anna fa la trainer, Bruno è solo utente."""

    def scheda_per_bruno(self):
        self.anna.atleti.add(self.bruno)
        self.posta("scheda_nuova", utente=self.bruno.pk, nome="Forza", tipo="full")
        return self.bruno.schede.get()

    def test_aggiungi_atleta(self):
        self.posta("atleti", username="BRUNO")
        self.assertFalse(self.anna.atleti.exists())
        self.assertContains(self.posta("atleti", username="bruno"), "deve ancora accettare")
        self.assertEqual(self.client.get(reverse("atleta", args=[self.bruno.pk])).status_code, 404)
        self.assertNotContains(self.client.get("/schede/nuova/"), "bruno")

        self.client.force_login(self.bruno)
        self.assertContains(self.client.get("/"), "anna vuole seguirti come trainer")
        self.posta("richiesta", self.anna.pk, risposta="accetta")
        self.assertNotContains(self.client.get("/"), "vuole seguirti")
        self.assertEqual(list(self.anna.atleti.all()), [self.bruno])
        self.assertFalse(self.anna.richieste.exists() or self.bruno.atleti.exists())
        self.client.force_login(self.anna)
        for nome, errore in [
            ("bruno", "Segui già"), ("anna", "Questo sei tu"), ("nessuno", "Non trovo"),
        ]:
            self.assertContains(self.posta("atleti", username=nome), errore)

    def test_richiesta_rifiutata_annullata_o_inventata(self):
        self.posta("atleti", username="bruno")
        self.assertEqual(self.posta("richiesta", self.bruno.pk, risposta="accetta").status_code, 404)
        self.client.force_login(self.bruno)
        self.posta("richiesta", self.anna.pk, risposta="rifiuta")
        self.assertFalse(self.anna.atleti.exists() or self.anna.richieste.exists())
        self.assertEqual(self.posta("richiesta", self.anna.pk, risposta="accetta").status_code, 404)
        self.client.force_login(self.anna)
        self.posta("atleti", username="bruno")
        self.posta("atleta_togli", self.bruno.pk)
        self.assertFalse(self.anna.atleti.exists() or self.anna.richieste.exists())

    def test_home_del_trainer(self):
        tipo = TipoAttivita.objects.get(codice="corsa")
        ora = timezone.now()
        carla = Utente.objects.create_user("carla", password="x")
        self.anna.atleti.add(self.bruno, carla)
        self.anna.richieste.add(Utente.objects.create_user("dario", password="x"))
        for n in range(7):
            for chi in (self.bruno, carla):
                inizio = ora - timedelta(days=n + 1)
                chi.attivita.create(tipo=tipo, inizio=inizio, fine=inizio + timedelta(minutes=30))
            Scheda.objects.create(utente=self.bruno, autore=self.anna, nome=f"Scheda {n}")
        self.bruno.attivita.create(tipo=tipo, inizio=ora)
        pagina = self.client.get("/")
        testo = pagina.content.decode()
        ordine = [testo.index(t) for t in ("Oppure fai altro", ">Atleti</h2>", "Ultime schede create")]
        self.assertEqual(ordine, sorted(ordine))
        self.assertEqual([a.username for a in pagina.context["atleti"]], ["bruno", "carla"])
        for atleta in pagina.context["atleti"]:
            self.assertEqual(
                [(ora - a.inizio).days for a in atleta.ultime], [1, 2, 3, 4, 5], atleta
            )
            self.assertContains(
                pagina, reverse("atleta_svolta", args=[atleta.pk, atleta.ultime[0].pk])
            )
        self.assertEqual([s.nome for s in pagina.context["ultime_schede"]], [f"Scheda {n}" for n in (6, 5, 4, 3, 2)])

    def test_home_con_entrambi_i_ruoli_senza_atleti(self):
        self.assertNotContains(self.client.get("/"), ">Atleti</h2>")
        self.assertNotContains(self.client.get("/"), "Ultime schede create")
        self.scheda()
        self.assertContains(self.client.get("/"), "Ultime schede create")
        self.client.force_login(self.bruno)
        self.scheda(utente=self.bruno)
        self.assertNotContains(self.client.get("/"), "Ultime schede create")

    def test_solo_atleta_non_ha_atleti(self):
        self.client.force_login(self.bruno)
        self.assertEqual(self.client.get("/atleti/").status_code, 403)
        self.assertNotContains(self.client.get("/"), "Atleti")

    def test_scheda_per_un_atleta(self):
        Preset.objects.create(utente=self.bruno, esercizio=self.panca, peso=80)
        Preset.objects.create(utente=self.anna, esercizio=self.panca, peso=30)
        scheda = self.scheda_per_bruno()
        self.posta("scheda_aggiungi", scheda.pk, esercizio=self.panca.pk, sezione="funzionale")
        pagina = self.client.get(scheda.get_absolute_url())
        self.assertContains(pagina, 'placeholder="80"')
        self.assertNotContains(pagina, "Inizia allenamento")
        self.assertEqual(self.posta("scheda_inizia", scheda.pk).status_code, 404)

        self.client.force_login(self.bruno)
        self.assertContains(self.client.get("/schede/"), "di anna")
        self.posta("scheda_inizia", scheda.pk)
        self.assertEqual(self.bruno.attivita.get().svolti.get().peso, 80)

    def test_solo_per_chi_segue(self):
        self.posta("scheda_nuova", utente=self.bruno.pk, nome="Forza", tipo="full")
        self.assertFalse(Scheda.objects.exists())

    def test_tolto_l_atleta_la_scheda_resta_ma_non_si_modifica(self):
        scheda = self.scheda_per_bruno()
        self.posta("atleta_togli", self.bruno.pk)
        self.assertEqual(self.client.get(scheda.get_absolute_url()).status_code, 404)
        self.assertEqual(self.posta("scheda_elimina", scheda.pk).status_code, 404)
        self.client.force_login(self.bruno)
        self.assertEqual(self.client.get(scheda.get_absolute_url()).status_code, 200)

    def test_un_trainer_non_vede_le_schede_di_un_altro(self):
        scheda = self.scheda_per_bruno()
        carla = Utente.objects.create_user("carla", password="x", ruolo_trainer=True)
        carla.atleti.add(self.bruno)
        self.client.force_login(carla)
        self.assertNotContains(self.client.get("/schede/"), "Forza")
        self.assertEqual(self.client.get(scheda.get_absolute_url()).status_code, 404)

    def test_allenamenti_dell_atleta_in_sola_lettura(self):
        self.client.force_login(self.bruno)
        self.posta("attivita_nuova", altro="Nuoto")
        self.anna.atleti.add(self.bruno)
        attivita = self.bruno.attivita.get()
        lista = reverse("atleta", args=[self.bruno.pk])
        pagina = reverse("atleta_svolta", args=[self.bruno.pk, attivita.pk])
        self.assertEqual(self.client.get(lista).status_code, 403)

        self.client.force_login(self.anna)
        self.assertEqual(self.client.get(pagina).status_code, 404)  # ancora in corso
        attivita.fine = timezone.now()
        attivita.save()
        self.assertContains(self.client.get(lista), pagina)
        self.assertNotContains(self.client.get(pagina), "Elimina</button>")
        self.assertEqual(self.posta("attivita_elimina", attivita.pk).status_code, 404)
        self.anna.atleti.clear()
        self.assertEqual(self.client.get(lista).status_code, 404)
        self.assertEqual(self.client.get(pagina).status_code, 404)

        self.anna.atleti.add(self.bruno)
        self.client.force_login(self.bruno)
        self.assertContains(self.client.get("/attivita/"), "Il tuo trainer vede quello che fai: anna")

    def test_solo_trainer_senza_atleti(self):
        self.anna.ruolo_atleta = False
        self.anna.save()
        self.assertRedirects(self.client.get("/schede/nuova/"), "/atleti/")
        self.assertContains(self.client.get("/schede/"), "Aggiungi il primo")
