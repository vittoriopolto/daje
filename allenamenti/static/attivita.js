// Filtri dello storico: si applicano subito, senza ricaricare, e restano nell'indirizzo per quando si torna indietro.
const filtra = document.getElementById("filtra");

function applica() {
  const { tipo = "", anno, mese } = Object.fromEntries(new FormData(filtra));
  let uscite = 0, km = 0, secondi = 0;
  for (const gruppo of document.querySelectorAll(".mese")) {
    const [suoAnno, suoMese] = gruppo.dataset.mese.split("-");
    const nelPeriodo = (!anno || anno === suoAnno) && (!mese || mese === suoMese);
    let visibili = 0;
    for (const riga of gruppo.querySelectorAll(".riga")) {
      riga.hidden = !nelPeriodo || (tipo !== "" && tipo !== riga.dataset.tipo);
      if (riga.hidden) continue;
      visibili += 1;
      km += Number(riga.dataset.km);
      secondi += Number(riga.dataset.secondiTotali);
    }
    gruppo.hidden = !visibili;
    uscite += visibili;
  }
  const minuti = Math.round(secondi / 60);
  const numero = (n) => n.toLocaleString("it", { maximumFractionDigits: 1, useGrouping: "always" });
  document.getElementById("nessuna").hidden = uscite > 0;
  document.getElementById("totali").textContent = [
    `${numero(uscite)} attività`,
    km ? `${numero(km)} km` : "",
    minuti >= 60 ? `${numero(Math.floor(minuti / 60))} h ${String(minuti % 60).padStart(2, "0")}` : `${minuti} min`,
  ].filter(Boolean).join(" · ");
}

if (filtra) {
  // Solo valori che esistono davvero: un indirizzo vecchio non deve svuotare la pagina.
  for (const [nome, valore] of new URLSearchParams(location.search)) {
    const campo = filtra.elements[nome];
    const valori = campo && [...(campo.options ?? campo)].map((o) => o.value);
    if (valori?.includes(valore)) campo.value = valore;
  }
  filtra.addEventListener("submit", (evento) => evento.preventDefault());
  filtra.addEventListener("change", () => {
    applica();
    const scelti = new URLSearchParams([...new FormData(filtra)].filter(([, valore]) => valore));
    history.replaceState(null, "", scelti.size ? `?${scelti}` : location.pathname);
  });
  applica();
  addEventListener("pageshow", applica);
}
