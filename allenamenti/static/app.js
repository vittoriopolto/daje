// Migliora pagine che funzionano anche senza script: ogni azione è un normale <form>.
const avvisi = () => document.getElementById("avvisi");

function avvisa(testo) {
  const p = document.createElement("p");
  p.className = "avviso error";
  p.textContent = testo;
  avvisi().replaceChildren(p);
  p.scrollIntoView({ block: "nearest" });
}

// ---- cronometri: partono dai secondi calcolati dal server, così l'orologio del telefono non conta
function preparaCronometri(radice) {
  for (const el of radice.querySelectorAll("[data-secondi]")) {
    el.avvio = Date.now() - Number(el.dataset.secondi) * 1000;
  }
  aggiornaCronometri();
}

function aggiornaCronometri() {
  const due = (n) => String(n).padStart(2, "0");
  for (const el of document.querySelectorAll("[data-secondi]")) {
    const s = Math.max(0, Math.floor((Date.now() - el.avvio) / 1000));
    const ore = Math.floor(s / 3600);
    const minuti = Math.floor((s % 3600) / 60);
    el.textContent = ore ? `${ore}:${due(minuti)}:${due(s % 60)}` : `${minuti}:${due(s % 60)}`;
    const arco = el.dataset.durata && el.closest(".anello")?.querySelector(".avanza");
    if (arco) {
      const quota = Math.min(100, (s / (Number(el.dataset.durata) * 60)) * 100);
      arco.setAttribute("stroke-dasharray", `${quota} 100`);
    }
    if (el.dataset.giro) {
      // Tempo dall'ultima serie: a ogni giro riparte, dal secondo in poi cambia colore.
      const giri = Math.max(0, Date.now() - el.avvio) / 1000 / Number(el.dataset.giro);
      const svg = el.closest(".anello").querySelector("svg");
      svg.classList.toggle("oltre", giri >= 1);
      svg.querySelector(".giro").setAttribute("stroke-dasharray", `${(giri % 1) * 100} 100`);
    }
  }
}
setInterval(aggiornaCronometri, 250);

// ---- invio dei form senza ricaricare la pagina
async function inviaParziale(form, bottone) {
  const dati = new FormData(form, bottone);
  form.classList.add("in-invio");
  try {
    const risposta = await fetch(form.action, { method: "POST", body: dati });
    if (!risposta.ok) throw new Error(risposta.status);
    const pagina = new DOMParser().parseFromString(await risposta.text(), "text/html");
    const nuovo = pagina.querySelector(form.dataset.parziale);
    const vecchio = document.querySelector(form.dataset.parziale);
    if (!nuovo || !vecchio) {
      location.href = risposta.url;
      return;
    }
    const etichetta = bottone?.getAttribute("aria-label") ?? bottone?.textContent.trim();
    vecchio.replaceWith(nuovo);
    avvisi().replaceChildren(...pagina.getElementById("avvisi").children);
    preparaCronometri(nuovo);
    // Scelto un esercizio dall'elenco, si torna su a vederlo.
    if (form.hasAttribute("data-su")) scrollTo({ top: 0 });
    // Chi usa la tastiera ritrova il fuoco sul bottone equivalente.
    if (document.activeElement === document.body) {
      const bottoni = [...nuovo.querySelectorAll("button:not(:disabled)")];
      const stesso = bottoni.find((b) => (b.getAttribute("aria-label") ?? b.textContent.trim()) === etichetta);
      (stesso ?? bottoni[0])?.focus({ preventScroll: true });
    }
  } catch {
    avvisa("Non è stato salvato: controlla la connessione e riprova.");
  } finally {
    form.classList.remove("in-invio");
    regolaSchermo();
  }
}

let daConfermare = null;
document.addEventListener("submit", (evento) => {
  const { target: form, submitter } = evento;
  if (form.method === "dialog") return;
  if (form.dataset.conferma && daConfermare !== form) {
    evento.preventDefault();
    const finestra = document.getElementById("conferma");
    finestra.querySelector("p").textContent = form.dataset.conferma;
    finestra.querySelector("[value=si]").textContent = form.dataset.si ?? "Sì, elimina";
    finestra.returnValue = "";
    finestra.onclose = () => {
      if (finestra.returnValue !== "si") return;
      daConfermare = form;
      form.requestSubmit(submitter);
      daConfermare = null;
    };
    finestra.showModal();
    return;
  }
  if (form.dataset.parziale) {
    evento.preventDefault();
    if (!form.classList.contains("in-invio")) inviaParziale(form, submitter);
    // Subito, dentro il tocco: Safari può rifiutarlo se arriva dopo la risposta del server.
    if (form.hasAttribute("data-accendi")) accendiSchermo();
  } else if (form.hasAttribute("data-auto")) {
    evento.preventDefault();
    salvaDaSolo(form);
  } else if (form.classList.contains("in-invio")) {
    // Con la rete lenta un secondo tocco creerebbe un doppione.
    evento.preventDefault();
  } else {
    form.classList.add("in-invio");
    setTimeout(() => form.classList.remove("in-invio"), 10000);
  }
});
addEventListener("pageshow", () => {
  for (const form of document.querySelectorAll("form.in-invio")) form.classList.remove("in-invio");
});

// ---- valori della scheda: si salvano appena cambi un campo
async function salvaDaSolo(form) {
  const stato = form.querySelector(".stato");
  const giro = (form.giro = (form.giro ?? 0) + 1);
  const mostra = (testo, errore) => {
    if (giro !== form.giro) return;
    stato.textContent = testo;
    stato.classList.toggle("errore", errore);
  };
  // I salvataggi vanno in fila, così l'ultimo valore scritto è anche l'ultimo salvato.
  form.coda = (form.coda ?? Promise.resolve()).then(async () => {
    try {
      const risposta = await fetch(form.action, {
        method: "POST",
        body: new FormData(form),
        headers: { "X-Requested-With": "fetch" },
      });
      if (risposta.redirected) return location.reload();
      if (!risposta.ok && risposta.status !== 400) throw new Error(risposta.status);
      const { errori } = await risposta.json();
      for (const campo of form.querySelectorAll("input:not([type=hidden])")) {
        campo.setAttribute("aria-invalid", campo.name in errori);
      }
      const primo = Object.values(errori)[0];
      mostra(primo ?? "Salvato", Boolean(primo));
    } catch {
      mostra("Non salvato: controlla la connessione.", true);
    }
  });
}
document.addEventListener("change", (evento) => {
  const form = evento.target.closest("form[data-auto]");
  if (form) salvaDaSolo(form);
});

// ---- ordine degli esercizi, nella scheda e durante l'allenamento: si trascinano dalla maniglia, col dito o col mouse
async function salvaOrdine(voce, campo, valore, annulla) {
  const form = voce.querySelector(".ordina");
  // Prima finiscono i salvataggi dei valori, altrimenti la pagina nuova mostrerebbe quelli vecchi.
  await Promise.all([...document.querySelectorAll("form[data-auto]")].map((f) => f.coda));
  const dato = Object.assign(document.createElement("input"), { type: "hidden", name: campo, value: valore });
  form.append(dato);
  await inviaParziale(form);
  // Se la pagina non è stata sostituita, il salvataggio non è riuscito.
  if (voce.isConnected) {
    dato.remove();
    annulla?.();
    return;
  }
  // Il fuoco torna sulla stessa maniglia, per continuare con le frecce.
  const nome = voce.querySelector(".maniglia").ariaLabel;
  const maniglie = [...document.querySelectorAll(".maniglia")];
  maniglie.find((m) => m.ariaLabel === nome)?.focus({ preventScroll: true });
}

let trascina = null;
document.addEventListener("pointerdown", (evento) => {
  const maniglia = evento.target.closest(".maniglia");
  if (!maniglia || trascina || evento.button || document.querySelector(".in-invio")) return;
  evento.preventDefault();
  document.activeElement?.blur(); // salva il campo che si stava scrivendo
  const voce = maniglia.closest(".voce, .riga");
  const blocchi = document.querySelector(maniglia.form.dataset.parziale);
  const presa = evento.clientY - maniglia.getBoundingClientRect().top;
  // Si scambiano solo le righe con la maniglia: quelle fatte o in corso restano al loro posto.
  const tutte = () => [...voce.parentElement.querySelectorAll(":scope > .voce, :scope > .riga")];
  const righe = () => tutte().filter((riga) => riga.querySelector(".maniglia"));
  const prima = tutte();
  const inizio = righe();
  // Le righe si accorciano, così l'elenco sta sullo schermo; la pagina scorre per restare sotto il dito.
  blocchi.classList.add("ordinando");
  voce.classList.add("trascinata");
  scrollBy(0, maniglia.getBoundingClientRect().top + presa - evento.clientY);

  const t = (trascina = { id: evento.pointerId, y: evento.clientY });
  const scambia = (sopra, sotto) => {
    const elenco = tutte();
    const mezzo = elenco.slice(elenco.indexOf(sopra) + 1, elenco.indexOf(sotto));
    if (voce === sopra) voce.before(sotto, ...mezzo);
    else voce.after(...mezzo, sopra);
  };
  const posa = () => {
    voce.style.transform = "";
    // Si spostano le vicine, mai quella trascinata: togliendola dalla pagina il telefono perderebbe il dito.
    const meta = (riga) => riga.getBoundingClientRect().top + riga.offsetHeight / 2;
    for (let i = righe().indexOf(voce); i > 0 && t.y < meta(righe()[i - 1]); i--) scambia(righe()[i - 1], voce);
    for (let i = righe().indexOf(voce); i < inizio.length - 1 && t.y > meta(righe()[i + 1]); i++) scambia(voce, righe()[i + 1]);
    voce.style.transform = `translateY(${t.y - presa - maniglia.getBoundingClientRect().top}px)`;
  };
  const scorri = () => {
    if (trascina !== t) return;
    const passo = t.y < 90 ? -8 : t.y > innerHeight - 130 ? 8 : 0;
    if (passo) {
      scrollBy(0, passo);
      posa();
    }
    requestAnimationFrame(scorri);
  };
  const rimetti = () => prima.forEach((riga, i) => i && prima[i - 1].after(riga));
  const muovi = (e) => {
    if (e.pointerId !== t.id) return;
    t.y = e.clientY;
    posa();
  };
  const fine = (e) => {
    if (e.pointerId !== undefined && e.pointerId !== t.id) return;
    if (e.type === "keydown" && e.key !== "Escape") return;
    controllo.abort();
    trascina = null;
    voce.style.transform = "";
    voce.classList.remove("trascinata");
    blocchi.classList.remove("ordinando");
    scrollBy(0, maniglia.getBoundingClientRect().top + presa - t.y);
    if (e.type !== "pointerup") return rimetti();
    const posizione = righe().indexOf(voce);
    if (posizione !== inizio.indexOf(voce)) salvaOrdine(voce, "posizione", posizione, rimetti);
  };
  const controllo = new AbortController();
  const opzioni = { signal: controllo.signal };
  document.addEventListener("pointermove", muovi, opzioni);
  for (const tipo of ["pointerup", "pointercancel", "keydown"]) document.addEventListener(tipo, fine, opzioni);
  posa();
  requestAnimationFrame(scorri);
});
document.addEventListener("keydown", (evento) => {
  const verso = { ArrowUp: "su", ArrowDown: "giu" }[evento.key];
  if (!verso || !evento.target.matches?.(".maniglia") || trascina) return;
  evento.preventDefault();
  if (!document.querySelector(".in-invio")) salvaOrdine(evento.target.closest(".voce, .riga"), "verso", verso);
});

// ---- bottoni − e +
// Il peso va di 1 kg fino a 40 e di 5 kg oltre, senza mai scavalcare i 40.
function pesoAccanto(valore, verso) {
  if (verso > 0) return valore < 40 ? Math.min(40, valore + 1) : valore + 5;
  return valore <= 40 ? valore - 1 : Math.max(40, valore - 5);
}
document.addEventListener("click", (evento) => {
  const bottone = evento.target.closest("[data-passo]");
  if (!bottone) return;
  const campo = bottone.parentElement.querySelector("input");
  const minimo = Number(campo.min || 0);
  const [ora, passo] = [Number(campo.value || 0), Number(bottone.dataset.passo)];
  const valore = Math.max(minimo, campo.name === "peso" ? pesoAccanto(ora, passo) : ora + passo);
  campo.value = Math.round(valore * 100) / 100;
});
// Le frecce della tastiera seguono la stessa regola, anche nella scheda.
document.addEventListener("keydown", (evento) => {
  const campo = evento.target;
  const verso = { ArrowUp: 1, ArrowDown: -1 }[evento.key];
  if (!verso || !campo.matches("input[name$=peso]")) return;
  evento.preventDefault();
  campo.value = Math.round(Math.max(0, pesoAccanto(Number(campo.value || 0), verso)) * 100) / 100;
  campo.dispatchEvent(new Event("change", { bubbles: true }));
});

// ---- filtro del catalogo
function filtra(catalogo) {
  const pulisci = (t) => t.toLowerCase().normalize("NFD").replace(/\p{M}/gu, "");
  const parole = pulisci(catalogo.querySelector("input[type=search]").value).split(/\s+/).filter(Boolean);
  const scelto = catalogo.querySelector(".filtri [aria-pressed=true]")?.dataset.filtro ?? "";
  let visibili = 0;
  for (const voce of catalogo.querySelectorAll("[data-cerca]")) {
    const testo = pulisci(voce.dataset.cerca);
    const ok = parole.every((p) => testo.includes(p)) && (!scelto || voce.dataset.filtri.split(" ").includes(scelto));
    voce.hidden = !ok;
    visibili += ok;
  }
  catalogo.querySelector(".nessuno").hidden = visibili > 0;
}
document.addEventListener("input", (evento) => {
  const catalogo = evento.target.matches("input[type=search]") && evento.target.closest(".catalogo");
  if (catalogo) filtra(catalogo);
});
document.addEventListener("click", (evento) => {
  const bottone = evento.target.closest(".filtri button");
  if (!bottone) return;
  for (const b of bottone.parentElement.children) b.setAttribute("aria-pressed", b === bottone);
  filtra(bottone.closest(".catalogo"));
});

// ---- il gruppo di muscoli serve solo alle schede funzionali e agli esercizi con i pesi
function mostraMuscoli() {
  const blocco = document.getElementById("blocco-muscoli");
  const tipo = document.querySelector("[name=tipo]:checked");
  if (blocco && tipo) blocco.hidden = !["funzionale", "pesi"].includes(tipo.value);
}
document.addEventListener("change", (e) => e.target.name === "tipo" && mostraMuscoli());

// ---- schermo acceso solo mentre un esercizio è in corso
let schermo = null;
let chiedendo = false;
async function accendiSchermo() {
  if (chiedendo || (schermo && !schermo.released) || document.visibilityState !== "visible") return;
  chiedendo = true;
  try {
    schermo = await navigator.wakeLock?.request("screen");
  } catch {
    // Batteria scarica o browser che non lo permette: pazienza.
  }
  chiedendo = false;
  // Nel frattempo l'esercizio può essere finito.
  if (!document.querySelector("[data-sveglio], form.in-invio")) regolaSchermo();
}
function regolaSchermo() {
  if (document.querySelector("[data-sveglio]")) return accendiSchermo();
  schermo?.release();
  schermo = null;
}
document.addEventListener("visibilitychange", regolaSchermo);
// Se il browser l'aveva rifiutato, si riprova al primo tocco.
document.addEventListener("click", () => document.querySelector("[data-sveglio]") && accendiSchermo());

// Tornando indietro il browser può mostrare un allenamento vecchio: ricarica.
addEventListener("pageshow", (e) => {
  if (e.persisted && document.querySelector("[data-secondi]")) location.reload();
});

preparaCronometri(document);
// Il campo può essere già pieno: testo scritto prima dello script o ripristinato dal browser.
document.querySelectorAll(".catalogo").forEach(filtra);
mostraMuscoli();
regolaSchermo();
