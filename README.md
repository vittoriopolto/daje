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
- **Accessi**: ogni persona può essere utente (lancia le schede), trainer (le crea) o entrambi. Si accendono dal backoffice; le regole sono in `allenamenti/permessi.py`.
- **Atleti**: il trainer aggiunge chi segue con il nome utente e crea le sue schede. Vede i preset, non gli allenamenti.
- **Esercizi**: ogni trainer può aggiungerne al catalogo comune e modificare i propri; chi è staff li modifica tutti.
- **Preset**: peso, serie, ripetizioni, durata e livello di ogni utente per ogni esercizio.
- **Schede**: full (riscaldamento, funzionale, cardio) o funzionali. I valori lasciati vuoti seguono il preset.
- **Live**: all'avvio i valori vengono copiati nell'allenamento, poi si segnano inizio e fine di ogni esercizio.
- `kcal`, `fc_media` e `origine` sono già nel modello `Attivita` ma non ancora usati: servono per l'import.

Le regole dell'allenamento sono in `allenamenti/servizi.py`.
Il nome dell'app si cambia con `APP_NAME` nel file `.env`.

## Produzione

Con `DEBUG=0` servono `SECRET_KEY` e `ALLOWED_HOSTS` nel file `.env`, poi:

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
