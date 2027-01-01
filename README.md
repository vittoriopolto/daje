# Daje

App web multiutente per pianificare e registrare allenamenti e attività fisiche.
Django 5.2 LTS (Python 3.10 o successivo) e PostgreSQL 15 o successivo.

## Provarla in locale

```sh
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env          # DEBUG=1 e i dati del database
python manage.py migrate      # crea le tabelle e il catalogo iniziale
python manage.py createsuperuser
python manage.py runserver
```

Test: `python manage.py test` (l'utente del database deve poter creare database).

## Come è fatta

- **Backoffice** (`/backoffice/`): catalogo comune di esercizi con muscoli e GIF, tipi di attività, utenti.
- **Ruoli**: ogni persona può essere admin (backoffice), atleta (lancia le schede) e trainer (le crea), anche insieme. Si accendono dal backoffice; le regole sono in `allenamenti/permessi.py`.
- **Atleti**: il trainer invia una richiesta con il nome utente; quando la persona accetta dalla sua home, crea le sue schede. Vede i preset e, in sola lettura, gli allenamenti svolti.
- **Esercizi**: il catalogo è unico e condiviso; ogni trainer e ogni admin può aggiungerne e modificarli.
- **Preset**: peso, serie, ripetizioni, durata e livello di ogni utente per ogni esercizio.
- **Schede**: full (riscaldamento, funzionale, cardio) o funzionali. I valori lasciati vuoti seguono il preset.
- **Inizio**: libero o con una scheda, scelto nella prima schermata; vale per ogni atleta.
- **Live**: all'avvio i valori vengono copiati nell'allenamento, poi si segnano inizio e fine di ogni esercizio.
- **Tempo tra le serie**: nella parte funzionale un secondo anello riparte a ogni serie fatta, un giro ogni `GIRO_PAUSA` secondi (`EsercizioSvolto`). Lo schermo resta acceso solo con un esercizio in corso.
- **Import Garmin** (dal backoffice): uno ZIP con `attivita.csv` e i GPX. Numeri dal CSV, GPX solo per mappa e grafici; si può ripetere senza doppioni. Regole in `allenamenti/garmin.py`.
- **Tracce**: nel database resta solo il percorso semplificato (`allenamenti/tracce.py`); a chi non è il proprietario il server toglie i tratti entro 300 metri dalla partenza e dall'arrivo. Mai mettere GPX nel repository. La mappa usa Leaflet (in `static/leaflet`) e OpenStreetMap.

Le regole dell'allenamento sono in `allenamenti/servizi.py`.
Il nome dell'app si cambia con `APP_NAME` nel file `.env`.

## Produzione

Ogni push su `main` fa girare i test e, se passano, aggiorna il server (`.github/workflows/deploy.yml`).
Serve il secret `DEPLOY_SSH_KEY`: una chiave che sul server può solo lanciare l'aggiornamento.

Per un'installazione nuova, con `DEBUG=0` servono `SECRET_KEY` e `ALLOWED_HOSTS` nel file `.env`, poi:

```sh
python manage.py migrate
python manage.py collectstatic --noinput
gunicorn config.wsgi --bind 127.0.0.1:8000
```

Davanti va messo un web server con HTTPS che passi `Host` e `X-Forwarded-Proto` e serva i file
caricati (`MEDIA_ROOT`) su `/media/`. Con Caddy basta:

```
daje.phvitto.app {
	handle_path /media/* {
		root * /var/lib/daje/media
		file_server
	}
	handle {
		reverse_proxy 127.0.0.1:8005
	}
}
```
