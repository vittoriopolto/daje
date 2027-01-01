// Dettaglio di un'uscita: il percorso sulla mappa e i grafici, collegati tra loro.
const { linea, punti } = JSON.parse(document.getElementById("dati-traccia").textContent);
const colore = (nome) => getComputedStyle(document.documentElement).getPropertyValue(nome).trim();

// ---- mappa
const mappa = L.map("mappa", {
  // Sul telefono un dito scorre la pagina; la mappa si muove con due.
  dragging: !L.Browser.mobile,
  scrollWheelZoom: false,
});
L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
  maxZoom: 19,
  // OpenStreetMap vuole sapere da quale sito arriva la richiesta; la pagina precisa non la vede.
  referrerPolicy: "origin",
  attribution: '© <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>',
}).addTo(mappa);
mappa.attributionControl.setPrefix(false);
const percorso = linea.map((tratto) => tratto.map(([lat, lon]) => [lat, lon]));
L.polyline(percorso, { color: colore("--fondo"), weight: 8, interactive: false }).addTo(mappa);
L.polyline(percorso, { color: colore("--rosa"), weight: 4, interactive: false }).addTo(mappa);
const pallino = (dove, nome, riempi) =>
  L.circleMarker(dove, { radius: 8, color: colore("--fondo"), weight: 3, fillColor: colore(riempi), fillOpacity: 1 })
    .bindTooltip(nome)
    .addTo(mappa);
pallino(percorso.at(-1).at(-1), "Arrivo", "--giallo");
pallino(percorso[0][0], "Partenza", "--menta");
mappa.fitBounds(L.latLngBounds(percorso.flat()), { padding: [24, 24] });
const qui = L.circleMarker(percorso[0][0], { radius: 8, color: colore("--fondo"), weight: 3, fillColor: "#fff", fillOpacity: 1, interactive: false });

// Il punto della linea a una certa distanza dalla partenza.
function posizione(metri) {
  for (const tratto of linea) {
    if (metri > tratto.at(-1)[2]) continue;
    const i = Math.max(1, tratto.findIndex((p) => p[2] >= metri));
    const [a, b] = [tratto[i - 1], tratto[i]];
    const t = b[2] > a[2] ? Math.max(0, (metri - a[2]) / (b[2] - a[2])) : 0;
    return [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t];
  }
  return percorso.at(-1).at(-1);
}

// ---- grafici: uno per misura, tutti sulla stessa distanza
const GRAFICI = [
  { nome: "Altimetria", colonna: 1, unita: "m", colore: "--menta", alto: true, ampiezza: 20 },
  { nome: "Battito", colonna: 2, unita: "bpm", colore: "--rosa", ampiezza: 20 },
  { nome: "Cadenza", colonna: 3, unita: "al minuto", colore: "--giallo", ampiezza: 20 },
  { nome: "Temperatura", colonna: 4, unita: "°C", colore: "--azzurro", ampiezza: 4 },
];
const numero = (n, cifre = 0) => n.toLocaleString("it", { minimumFractionDigits: cifre, maximumFractionDigits: cifre, useGrouping: "always" });
const SX = 44, DX = 10, SU = 10, GIU = 24;
const svg = (tipo, attributi, testo) => {
  const e = document.createElementNS("http://www.w3.org/2000/svg", tipo);
  for (const nome in attributi) e.setAttribute(nome, attributi[nome]);
  if (testo !== undefined) e.textContent = testo;
  return e;
};
// Un passo tondo che divide l'intervallo in poche parti.
function passoTondo(intervallo, parti) {
  const base = 10 ** Math.floor(Math.log10(intervallo / parti));
  return [1, 2, 5, 10].map((n) => n * base).find((p) => intervallo / p <= parti);
}

const [primo, ultimo] = [punti[0]?.[0], punti.at(-1)?.[0]];
const grafici = ultimo > primo
  ? GRAFICI.filter((g) => punti.some((p) => p[g.colonna] !== null)).map((g) => {
      const valori = punti.map((p) => p[g.colonna]).filter((v) => v !== null);
      const [min, max] = [Math.min(...valori), Math.max(...valori)];
      const riquadro = document.createElement("section");
      riquadro.className = `grafico${g.alto ? " alto" : ""}`;
      riquadro.style.setProperty("--c", `var(${g.colore})`);
      const testata = document.createElement("header");
      const titolo = document.createElement("h2");
      titolo.textContent = g.nome;
      const lettura = document.createElement("p");
      lettura.className = "num";
      testata.append(titolo, lettura);
      const disegno = svg("svg", { tabindex: 0, role: "img" });
      const riassunto = `da ${numero(min)} a ${numero(max)} ${g.unita}`;
      disegno.setAttribute("aria-label", `${g.nome} lungo il percorso, ${riassunto}`);
      riquadro.append(testata, disegno);
      document.getElementById("grafici").append(riquadro);
      return { ...g, min, max, lettura, riassunto, disegno };
    })
  : [];

function disegna(g) {
  const { width: largo, height: alto } = g.disegno.getBoundingClientRect();
  // Un percorso piatto deve sembrare piatto: la scala non scende sotto una certa ampiezza.
  const centro = (g.min + g.max) / 2;
  const meta = Math.max(g.max - g.min, g.ampiezza) / 2;
  const passoY = passoTondo(meta * 2, 4);
  const sotto = Math.floor((centro - meta) / passoY) * passoY;
  const sopra = Math.ceil((centro + meta) / passoY) * passoY;
  g.x = (m) => SX + ((m - primo) / (ultimo - primo)) * (largo - SX - DX);
  g.y = (v) => SU + ((sopra - v) / (sopra - sotto)) * (alto - SU - GIU);
  g.largo = largo;
  const pezzi = [];
  for (let v = sotto; v <= sopra + passoY / 2; v += passoY) {
    pezzi.push(svg("line", { class: "rete", x1: SX, x2: largo - DX, y1: g.y(v), y2: g.y(v) }));
    pezzi.push(svg("text", { x: SX - 8, y: g.y(v) + 4, "text-anchor": "end" }, numero(v)));
  }
  const passoX = passoTondo((ultimo - primo) / 1000, largo > 600 ? 8 : 4);
  for (let k = Math.ceil(primo / 1000 / passoX) * passoX; k * 1000 <= ultimo; k += passoX) {
    if (g.x(k * 1000) > largo - 40) continue;
    pezzi.push(svg("text", { x: g.x(k * 1000), y: alto - 4, "text-anchor": "middle" }, numero(k, passoX < 1 ? 1 : 0)));
  }
  pezzi.push(svg("text", { x: largo - DX, y: alto - 4, "text-anchor": "end" }, "km"));
  // Un punto senza nessun dato segna un tratto nascosto: lì la linea si interrompe.
  const continui = [[]];
  for (const p of punti) {
    if (p[g.colonna] !== null) continui.at(-1).push(p);
    else if (p.slice(1).every((v) => v === null)) continui.push([]);
  }
  for (const pezzo of continui.filter((t) => t.length)) {
    const forma = pezzo.map((p) => `${g.x(p[0]).toFixed(1)},${g.y(p[g.colonna]).toFixed(1)}`).join("L");
    if (g.alto) {
      const base = alto - GIU;
      pezzi.push(svg("path", { class: "sotto", d: `M${g.x(pezzo[0][0])},${base}L${forma}L${g.x(pezzo.at(-1)[0])},${base}Z` }));
    }
    pezzi.push(svg("path", { class: "linea-g", d: `M${forma}` }));
  }
  g.mirino = svg("line", { class: "mirino", y1: SU, y2: alto - GIU });
  g.punto = svg("circle", { r: 5 });
  g.disegno.replaceChildren(...pezzi, g.mirino, g.punto);
}

let scelto = null;
function indica(i) {
  scelto = i;
  const p = i === null ? null : punti[i];
  for (const g of grafici) {
    const valore = p?.[g.colonna] ?? null;
    g.mirino.style.display = p ? "" : "none";
    g.punto.style.display = valore === null ? "none" : "";
    if (p) for (const lato of ["x1", "x2"]) g.mirino.setAttribute(lato, g.x(p[0]));
    if (valore !== null) {
      g.punto.setAttribute("cx", g.x(p[0]));
      g.punto.setAttribute("cy", g.y(valore));
    }
    g.lettura.textContent = p
      ? `${numero(p[0] / 1000, 1)} km · ${valore === null ? "nessun dato" : `${numero(valore)} ${g.unita}`}`
      : g.riassunto;
  }
  if (p) qui.setLatLng(posizione(p[0])).addTo(mappa);
  else qui.remove();
}

for (const g of grafici) {
  const segui = (evento) => {
    const metri = primo + ((evento.offsetX - SX) / (g.largo - SX - DX)) * (ultimo - primo);
    const dopo = punti.findIndex((p) => p[0] >= metri);
    const i = dopo === -1 ? punti.length - 1 : dopo;
    indica(i && metri - punti[i - 1][0] < punti[i][0] - metri ? i - 1 : i);
  };
  g.disegno.addEventListener("pointerdown", segui);
  g.disegno.addEventListener("pointermove", segui);
  g.disegno.addEventListener("pointerleave", () => indica(null));
  g.disegno.addEventListener("blur", () => indica(null));
  g.disegno.addEventListener("keydown", (evento) => {
    const verso = { ArrowLeft: -1, ArrowRight: 1 }[evento.key];
    if (!verso) return;
    evento.preventDefault();
    indica(Math.min(punti.length - 1, Math.max(0, (scelto ?? -1) + verso * (evento.shiftKey ? 25 : 5))));
  });
}
if (grafici.length) {
  new ResizeObserver(() => {
    grafici.forEach(disegna);
    indica(scelto);
  }).observe(document.getElementById("grafici"));
}
