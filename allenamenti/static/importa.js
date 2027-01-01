// Import Garmin nel backoffice: manda lo ZIP a pezzi, poi chiede al server di avanzare finché ha finito.
const PEZZO = 1024 * 1024;
const form = document.getElementById("importa");
const stato = document.getElementById("stato");
const barra = document.getElementById("avanzamento");
const esito = document.getElementById("esito");
const km = (n) => Number(n).toLocaleString("it", { minimumFractionDigits: 1, maximumFractionDigits: 1, useGrouping: "always" });

async function manda(url, dati) {
  const corpo = new FormData();
  corpo.append("csrfmiddlewaretoken", form.elements.csrfmiddlewaretoken.value);
  for (const [nome, valore] of Object.entries(dati)) corpo.append(nome, valore);
  const risposta = await fetch(url, { method: "POST", body: corpo });
  const json = await risposta.json().catch(() => ({}));
  if (!risposta.ok) throw new Error(json.errore ?? `Il server ha risposto con un errore (${risposta.status}).`);
  return json;
}

function elemento(tipo, testo, ...figli) {
  const e = document.createElement(tipo);
  e.textContent = testo;
  e.append(...figli);
  return e;
}

function elenco(titolo, voci) {
  return voci.length ? [elemento("h2", titolo), elemento("ul", "", ...voci.map((v) => elemento("li", v)))] : [];
}

function mostra({ sport, mancanti, diverse }, conti, problemi) {
  const riga = (tipo, ...celle) => elemento("tr", "", ...celle.map((c) => elemento(tipo, c)));
  esito.replaceChildren(
    elemento("p", `Nuove: ${conti.nuova}. Già in Daje e completate: ${conti.completata}. Già importate: ${conti.presente}.`),
    elemento("table", "", riga("th", "Sport", "Uscite in Daje", "Km in Daje", "Uscite nel file", "Km nel file", "Verifica"),
      ...sport.map((s) => riga("td", s.nome, s.trovate, km(s.km), s.attese, km(s.km_attesi), s.torna ? "✓ Torna" : "✗ Non torna"))),
    ...elenco("Uscite mancanti", mancanti),
    ...elenco("Distanza diversa dal file", diverse),
    ...elenco("Da controllare", problemi),
  );
}

form.addEventListener("submit", async (evento) => {
  evento.preventDefault();
  const file = document.getElementById("zip").files[0];
  const persona = form.elements.persona.value;
  const bottone = form.querySelector("[type=submit]");
  bottone.disabled = true;
  barra.hidden = false;
  esito.replaceChildren();
  try {
    for (let da = 0; da < file.size; da += PEZZO) {
      stato.textContent = "Carico lo ZIP. Lascia aperta questa pagina.";
      barra.value = da / file.size;
      await manda(form.dataset.carica, { da, pezzo: file.slice(da, da + PEZZO) });
    }
    const conti = { nuova: 0, completata: 0, presente: 0 };
    const problemi = [];
    let r = { fatte: 0 };
    barra.value = 0;
    stato.textContent = "Leggo le uscite. Lascia aperta questa pagina.";
    while (!r.verifica) {
      r = await manda(form.dataset.avanza, { da: r.fatte, persona });
      for (const nome in conti) conti[nome] += r.esiti[nome];
      problemi.push(...r.problemi);
      barra.value = r.fatte / r.totale;
      stato.textContent = `Importo: ${r.fatte} uscite su ${r.totale}. Lascia aperta questa pagina.`;
    }
    stato.textContent = "Import finito.";
    mostra(r.verifica, conti, problemi);
  } catch (errore) {
    stato.textContent = `Import interrotto. ${errore.message} Puoi rilanciarlo: riprende da quello che manca.`;
  } finally {
    barra.hidden = true;
    bottone.disabled = false;
  }
});
