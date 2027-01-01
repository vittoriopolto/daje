import json
from datetime import datetime, timedelta, timezone as tz
from io import BytesIO
from unittest import mock
from zipfile import ZipFile

from django.urls import reverse

from allenamenti import tracce
from allenamenti.models import Attivita, TipoAttivita, Traccia, Utente

from .test_app import Base

COLONNE = (
    "id_garmin,inizio_locale,inizio_utc,sport,titolo,distanza_km,durata_s,in_movimento_s,"
    "salita_m,discesa_m,fc_media,fc_max,calorie,punti_gps,file_gpx,file_fit"
)
INIZIO = datetime(2026, 3, 1, 9, tzinfo=tz.utc)
# Un grado di latitudine è lungo circa 111 km: 0.0001 sono 11 metri.
PASSO = 0.0001


def gpx(tratti):
    """Ogni tratto è (latitudine di partenza, minuto di partenza, numero di punti)."""
    testo = '<gpx xmlns="http://www.topografix.com/GPX/1/1" xmlns:t="urn:t"><trk>'
    for lat, minuto, quanti in tratti:
        testo += "<trkseg>"
        for n in range(quanti):
            quando = INIZIO + timedelta(minutes=minuto, seconds=n)
            testo += (
                f'<trkpt lat="{lat + n * PASSO}" lon="7.0"><ele>{200 + n}</ele>'
                f"<time>{quando:%Y-%m-%dT%H:%M:%SZ}</time><extensions><t:TrackPointExtension>"
                "<t:hr>140</t:hr><t:cad>85</t:cad></t:TrackPointExtension></extensions></trkpt>"
            )
        testo += "</trkseg>"
    return testo + "</trk></gpx>"


def archivio(*righe, file=None):
    dati = BytesIO()
    with ZipFile(dati, "w") as z:
        z.writestr("A/attivita.csv", "\ufeff" + "\n".join([COLONNE, *righe]))
        for nome, testo in (file or {}).items():
            z.writestr(f"A/{nome}", testo)
    return dati.getvalue()


CORSA = "1,2026-03-01 10:00:00,2026-03-01T09:00:00Z,Corsa,Giro,2.50,600,580,30,28,140,160,300,200,a.gpx,x"
BICI = ",2026-03-02 10:00:00,2026-03-02T09:00:00Z,Ciclismo,Salita,20.10,3600,,500,490,,,,0,manca.gpx,x"
TRACCIA = {"a.gpx": gpx([(45.0, 0, 100), (46.0, 15, 100)])}


class ImportTest(Base):
    def setUp(self):
        super().setUp()
        self.client.force_login(Utente.objects.create_superuser("capo", password="x"))

    def carica(self, dati, da=0):
        pezzo = BytesIO(dati)
        pezzo.name = "pezzo"
        return self.posta("admin:importa_garmin_carica", da=da, pezzo=pezzo)

    def importa(self, dati, persona=None):
        meta = len(dati) // 2
        self.assertEqual(self.carica(dati[:meta]).status_code, 200)
        self.assertEqual(self.carica(dati[meta:], da=meta).status_code, 200)
        return self.posta("admin:importa_garmin_avanza", da=0, persona=(persona or self.anna).pk)

    def test_import_completo_e_ripetuto(self):
        zip_ = archivio(CORSA, BICI, file=TRACCIA)
        r = self.importa(zip_).json()
        self.assertEqual(r["esiti"], {"nuova": 2, "completata": 0, "presente": 0})
        self.assertIn("senza percorso", r["problemi"][0])
        self.assertTrue(all(s["torna"] for s in r["verifica"]["sport"]))

        corsa, bici = self.anna.attivita.order_by("inizio")
        self.assertEqual((corsa.tipo, corsa.origine, corsa.nome), (self.corsa, "import", "Giro"))
        self.assertEqual(corsa.durata, timedelta(minutes=10))
        # La seconda parte comincia dopo una pausa: l'uscita finisce con l'ultimo punto.
        self.assertEqual(corsa.fine, INIZIO + timedelta(minutes=15, seconds=99))
        self.assertEqual((corsa.fc_media, corsa.fc_max, corsa.kcal), (140, 160, 300))
        self.assertEqual((bici.tipo.codice, bici.fc_media, bici.in_movimento), ("bici", None, None))

        # Il salto di un grado tra i due tratti non conta come strada.
        self.assertEqual(len(corsa.traccia.linea), 2)
        self.assertEqual([len(t) for t in corsa.traccia.linea], [2, 2])
        self.assertEqual(corsa.traccia.linea[0][-1][2], corsa.traccia.linea[1][0][2])
        self.assertEqual(corsa.traccia.linea[1][-1][2], 2500)
        self.assertEqual(corsa.traccia.punti[0][1:], [200, 140, 170, None])

        # Corretta a mano, resta così anche rilanciando l'import.
        Attivita.objects.filter(pk=corsa.pk).update(inizio=INIZIO + timedelta(minutes=1), distanza_km=3)
        r = self.importa(zip_).json()
        self.assertEqual(r["esiti"], {"nuova": 0, "completata": 0, "presente": 2})
        self.assertEqual(self.anna.attivita.count(), 2)
        self.assertEqual(len(r["verifica"]["diverse"]), 1)
        # Lo ZIP è stato cancellato.
        self.assertEqual(self.posta("admin:importa_garmin_avanza", persona=self.anna.pk).status_code, 400)

    def test_gpx_arrivato_dopo(self):
        self.importa(archivio(CORSA))
        self.assertFalse(Traccia.objects.exists())
        r = self.importa(archivio(CORSA, file=TRACCIA)).json()
        self.assertEqual(r["esiti"]["completata"], 1)
        self.assertTrue(self.anna.attivita.get().traccia)

    def test_completa_senza_sovrascrivere(self):
        mia = Attivita.objects.create(
            utente=self.anna, tipo=self.corsa, inizio=INIZIO + timedelta(minutes=2),
            fine=INIZIO + timedelta(minutes=9), dislivello_pos=7, note="bella",
        )
        palestra = Attivita.objects.create(
            utente=self.anna, tipo=TipoAttivita.objects.get(codice="palestra"),
            inizio=INIZIO, fine=INIZIO + timedelta(hours=1),
        )
        self.assertEqual(self.importa(archivio(CORSA, file=TRACCIA)).json()["esiti"]["completata"], 1)
        mia.refresh_from_db()
        self.assertEqual((mia.dislivello_pos, mia.note, mia.durata), (7, "bella", timedelta(minutes=7)))
        self.assertEqual((str(mia.distanza_km), mia.dislivello_neg, mia.nome), ("2.50", 28, "Giro"))
        self.assertTrue(mia.traccia)
        palestra.refresh_from_db()
        self.assertIsNone(palestra.chiave_import)

    def test_uscite_mancanti_elencate(self):
        r = self.importa(archivio(CORSA, BICI.replace("Ciclismo", "Nuoto"), file=TRACCIA)).json()
        self.assertEqual(len(r["verifica"]["mancanti"]), 1)
        self.assertIn("Salita", r["verifica"]["mancanti"][0])
        self.assertIn("dati non validi", r["problemi"][0])

    def test_a_giri(self):
        dati = archivio(CORSA, BICI, file=TRACCIA)
        with mock.patch("allenamenti.views.importa.SECONDI_PER_GIRO", -1):
            r = self.importa(dati).json()
            self.assertEqual((r["fatte"], r["totale"], "verifica" in r), (1, 2, False))
            r = self.posta("admin:importa_garmin_avanza", da=1, persona=self.anna.pk).json()
            self.assertIn("verifica", r)

    def test_file_sbagliati(self):
        self.assertEqual(self.importa(b"non sono uno zip").status_code, 400)
        self.assertEqual(self.carica(b"abc", da=10).status_code, 400)
        self.assertEqual(self.client.get(reverse("admin:importa_garmin")).status_code, 200)
        self.assertContains(self.client.get(reverse("admin:index")), "Importa lo storico Garmin")

    def test_solo_admin(self):
        self.client.force_login(self.anna)
        self.assertEqual(self.client.get(reverse("admin:importa_garmin")).status_code, 302)
        for nome in ("carica", "avanza"):
            self.assertEqual(self.posta(f"admin:importa_garmin_{nome}").status_code, 302)


class TracciaTest(Base):
    def uscita(self, utente, linea, punti=()):
        attivita = Attivita.objects.create(
            utente=utente, tipo=self.corsa, inizio=INIZIO, fine=INIZIO + timedelta(hours=1), durata_s=3000
        )
        Traccia.objects.create(attivita=attivita, linea=linea, punti=list(punti))
        return attivita

    def dati(self, risposta):
        testo = risposta.content.decode().split('<script id="dati-traccia" type="application/json">')
        return json.loads(testo[1].split("</script>")[0]) if len(testo) > 1 else None

    def test_intera_per_chi_l_ha_fatta_tagliata_per_il_trainer(self):
        linea = [[[45.0, 7.0, 0], [45.001, 7.0, 111], [45.02, 7.0, 2224]]]
        uscita = self.uscita(self.bruno, linea, [[m, 1, 1, 1, 1] for m in range(0, 2224, 100)])
        self.anna.atleti.add(self.bruno)
        r = self.client.get(reverse("atleta_svolta", args=[self.bruno.pk, uscita.pk]))
        visibile = self.dati(r)
        primo, ultimo = visibile["linea"][0][0], visibile["linea"][-1][-1]
        self.assertAlmostEqual(tracce.distanza([45.0, 7.0], primo), 310, delta=11)
        self.assertAlmostEqual(tracce.distanza([45.02, 7.0], ultimo), 310, delta=11)
        self.assertEqual((visibile["punti"][0][0], visibile["punti"][-1][0]), (400, 1900))
        self.assertNotContains(r, "[45.0, 7.0, 0]")

        self.client.force_login(self.bruno)
        self.assertEqual(self.dati(self.client.get(uscita.get_absolute_url()))["linea"], linea)

    def test_corta_o_a_tratti(self):
        corta = [[[45.0, 7.0, 0], [45.005, 7.0, 556]]]
        self.assertEqual(tracce.senza_estremi(corta, [[200, 1, 1, 1, 1]]), ([], []))
        self.anna.atleti.add(self.bruno)
        r = self.client.get(reverse("atleta_svolta", args=[self.bruno.pk, self.uscita(self.bruno, corta).pk]))
        self.assertIsNone(self.dati(r))
        # I 300 metri si contano anche attraverso le pause.
        tratti = [[[45.0, 7.0, 0], [45.002, 7.0, 222]], [[45.002, 7.0, 222], [45.02, 7.0, 2224]]]
        linea, _ = tracce.senza_estremi(tratti, [])
        self.assertEqual(len(linea), 1)
        self.assertAlmostEqual(tracce.distanza([45.0, 7.0], linea[0][0]), 310, delta=11)

    def test_nascosti_anche_i_passaggi_a_meta(self):
        # Andata, ritorno a casa a metà strada e di nuovo fuori, con arrivo lontano.
        linea = [[[45.0, 7.0, 0], [45.01, 7.0, 1112], [45.0, 7.0, 2224], [45.0, 7.03, 4583]]]
        punti = [[m, 1, 1, 1, 1] for m in range(0, 4583, 50)]
        visibile, grafico = tracce.senza_estremi(linea, punti)
        self.assertEqual(len(visibile), 2)
        for estremo in ([45.0, 7.0], [45.0, 7.03]):
            for tratto in visibile:
                for p in tracce._infittisci(tratto):
                    self.assertGreater(tracce.distanza(estremo, p), 299)
        vuoti = [p[0] for p in grafico if p[1] is None]
        self.assertEqual(vuoti, [visibile[1][0][2]])
        self.assertFalse([p for p in grafico if 1930 < p[0] < 2520 and p[1]])

    def test_semplifica(self):
        dritta = [[45 + n * PASSO, 7.0, n] for n in range(50)]
        self.assertEqual(tracce.semplifica(dritta), [dritta[0], dritta[-1]])
        dritta[25][1] = 7.001
        self.assertIn(dritta[25], tracce.semplifica(dritta))

    def test_la_durata_segue_gli_orari_corretti(self):
        uscita = self.uscita(self.anna, [])
        self.posta("attivita_modifica", uscita.pk, inizio="2026-03-01T10:00:00", fine="2026-03-01T10:55:00")
        uscita.refresh_from_db()
        self.assertEqual(uscita.durata, timedelta(minutes=45))

    def test_dati_per_i_filtri(self):
        uscita = self.uscita(self.anna, [])
        Attivita.objects.filter(pk=uscita.pk).update(distanza_km="1234.50")
        r = self.client.get("/attivita/")
        self.assertContains(r, f'data-tipo="{self.corsa.pk}" data-km="1234.50" data-secondi-totali="3000"')
        self.assertContains(r, 'data-mese="2026-3"')
        self.assertContains(r, "<option>2026</option>")
