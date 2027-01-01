"""Le tracce GPS: dal file GPX ai pochi punti che servono per la mappa e i grafici."""

from datetime import datetime
from math import cos, hypot, radians
from xml.etree import ElementTree

METRI_PER_GRADO = 111_195
# Di quanto la linea sulla mappa può scostarsi da quella vera, in metri.
TOLLERANZA = 4
# Quanti punti al massimo ha un grafico.
PUNTI_GRAFICO = 500
# Agli altri non si mostrano la partenza e l'arrivo: rivelerebbero dove abita la persona.
NASCOSTI = 300


def _nome(elemento):
    return elemento.tag.rpartition("}")[2]


def leggi_gpx(file):
    """I tratti del GPX: liste di (lat, lon, orario, quota, battito, cadenza, temperatura)."""
    tratti, valori = [], {}
    for evento, elemento in ElementTree.iterparse(file, events=("start", "end")):
        nome = _nome(elemento)
        if evento == "start":
            if nome == "trkseg":
                tratti.append([])
            elif nome == "trkpt":
                valori = {}
        elif nome in ("ele", "hr", "cad", "atemp"):
            valori[nome] = float(elemento.text) if elemento.text else None
        elif nome == "time":
            valori[nome] = elemento.text
        elif nome == "trkpt":
            tratti[-1].append(
                (
                    float(elemento.get("lat")), float(elemento.get("lon")), valori.get("time"),
                    valori.get("ele"), valori.get("hr"), valori.get("cad"), valori.get("atemp"),
                )
            )
            elemento.clear()
        elif nome == "trkseg":
            elemento.clear()
    return [t for t in tratti if t]


def ultimo_orario(tratti):
    orari = [p[2] for t in tratti for p in t if p[2]]
    return datetime.fromisoformat(orari[-1]) if orari else None


def distanza(a, b):
    """Metri tra due punti vicini (lat, lon, ...)."""
    return METRI_PER_GRADO * hypot(a[0] - b[0], (a[1] - b[1]) * cos(radians((a[0] + b[0]) / 2)))


def semplifica(punti, tolleranza=TOLLERANZA):
    """Douglas-Peucker: toglie i punti che non cambiano la forma della linea."""
    if len(punti) < 3:
        return punti
    stretto = cos(radians(punti[0][0])) * METRI_PER_GRADO
    piani = [(p[1] * stretto, p[0] * METRI_PER_GRADO) for p in punti]
    tenuti = {0, len(punti) - 1}
    da_fare = [(0, len(punti) - 1)]
    while da_fare:
        primo, ultimo = da_fare.pop()
        x0, y0 = piani[primo]
        dx, dy = piani[ultimo][0] - x0, piani[ultimo][1] - y0
        lungo = dx * dx + dy * dy
        massimo, dove = tolleranza * tolleranza, None
        for i in range(primo + 1, ultimo):
            x, y = piani[i][0] - x0, piani[i][1] - y0
            if lungo:
                t = min(1, max(0, (x * dx + y * dy) / lungo))
                x, y = x - t * dx, y - t * dy
            scarto = x * x + y * y
            if scarto > massimo:
                massimo, dove = scarto, i
        if dove is not None:
            tenuti.add(dove)
            da_fare += [(primo, dove), (dove, ultimo)]
    return [punti[i] for i in sorted(tenuti)]


def _media(valori, cifre=0):
    valori = [v for v in valori if v is not None]
    return round(sum(valori) / len(valori), cifre or None) if valori else None


def prepara(tratti, distanza_km=None, di_corsa=False):
    """Restituisce (linea, punti) come li salva il modello Traccia.

    I metri servono solo a sapere dove si è: si adattano alla distanza ufficiale dell'attività.
    """
    con_metri, metri = [], 0
    for tratto in tratti:
        nuovo, prima = [], None
        for p in tratto:
            if prima:
                metri += distanza(prima, p)
            nuovo.append((p, metri))
            prima = p
        con_metri.append(nuovo)
    scala = float(distanza_km) * 1000 / metri if distanza_km and metri else 1

    linea = [
        semplifica([(round(p[0], 5), round(p[1], 5), round(m * scala)) for p, m in tratto])
        for tratto in con_metri
        if len(tratto) > 1
    ]
    gruppi = {}
    for tratto in con_metri:
        for p, m in tratto:
            gruppi.setdefault(int(m / metri * (PUNTI_GRAFICO - 1)) if metri else 0, []).append((p, m))
    # L'orologio conta i passi di una gamba sola.
    gambe = 2 if di_corsa else 1
    punti = []
    for _, gruppo in sorted(gruppi.items()):
        # Da fermi la cadenza è zero: non deve abbassare la media.
        cadenza = _media([p[5] * gambe for p, _ in gruppo if p[5]])
        punti.append(
            [
                round(_media([m for _, m in gruppo], 1) * scala),
                _media([p[3] for p, _ in gruppo], 1),
                _media([p[4] for p, _ in gruppo]),
                cadenza,
                _media([p[6] for p, _ in gruppo]),
            ]
        )
    return linea, punti


def _infittisci(tratto, passo=20):
    """Aggiunge punti sui lati lunghi, per poterli spezzare vicino al bordo della zona nascosta."""
    fitto = tratto[:1]
    for a, b in zip(tratto, tratto[1:]):
        parti = int(distanza(a, b) // passo) + 1
        for n in range(1, parti + 1):
            t = n / parti
            fitto.append([x + (y - x) * t for x, y in zip(a, b)])
    return fitto


def senza_estremi(linea, punti):
    """Toglie tutto quello che passa entro 300 metri dalla partenza o dall'arrivo.

    Comprende i primi e gli ultimi 300 metri, e anche i passaggi a metà percorso.
    """
    if not linea:
        return [], []
    estremi = linea[0][0], linea[-1][-1]
    visibile = []
    for tratto in linea:
        pezzo = []
        for p in [*_infittisci(tratto), None]:
            if p and all(distanza(e, p) > NASCOSTI for e in estremi):
                pezzo.append(p)
                continue
            if len(pezzo) > 1:
                visibile.append(
                    [[round(x, 5), round(y, 5), round(m)] for x, y, m in semplifica(pezzo, 1)]
                )
            pezzo = []
    grafico, finora = [], None
    for tratto in visibile:
        dentro = [p for p in punti if tratto[0][2] <= p[0] <= tratto[-1][2]]
        if grafico and tratto[0][2] > finora:
            # Un punto vuoto interrompe la linea del grafico.
            grafico.append([tratto[0][2], None, None, None, None])
        grafico += dentro
        finora = tratto[-1][2]
    return visibile, grafico


def per_la_pagina(attivita, chi_guarda):
    """La traccia da mandare al browser: intera solo a chi l'ha fatta."""
    traccia = getattr(attivita, "traccia", None)
    if traccia is None:
        return None
    linea, punti = traccia.linea, traccia.punti
    if chi_guarda != attivita.utente:
        linea, punti = senza_estremi(linea, punti)
    return {"linea": linea, "punti": punti} if linea else None
