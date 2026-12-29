// Il tempo di un allenamento concluso: barra che evidenzia gli esercizi e correzione delle durate.
{
  const $ = (id) => document.getElementById(id);
  const crea = (tag, testo, classe) => {
    const el = document.createElement(tag);
    if (testo !== undefined) el.textContent = testo;
    if (classe) el.className = classe;
    return el;
  };

  // ---- dettaglio: barra ed elenco si evidenziano a vicenda
  const barra = $("barra-tempo");
  if (barra) {
    const pezzi = [...barra.querySelectorAll("button")];
    const quale = $("quale");
    const invito = quale.textContent;
    let scelto = null;
    const evidenzia = (pezzo) => {
      scelto = pezzo === scelto ? null : pezzo;
      barra.classList.toggle("scelta", Boolean(scelto));
      for (const p of pezzi) {
        p.setAttribute("aria-pressed", p === scelto);
        $(p.dataset.riga).classList.toggle("scelto", p === scelto);
      }
      quale.className = scelto ? `quale ${scelto.className}` : "quale";
      if (!scelto) return quale.replaceChildren(invito);
      quale.replaceChildren(crea("b", scelto.dataset.nome), crea("span", scelto.dataset.tempo));
      const calmo = matchMedia("(prefers-reduced-motion: reduce)").matches;
      $(scelto.dataset.riga).scrollIntoView({ block: "nearest", behavior: calmo ? "auto" : "smooth" });
    };
    barra.addEventListener("click", (e) => {
      const lontano = (p) => {
        const r = p.getBoundingClientRect();
        return Math.max(r.left - e.clientX, e.clientX - r.right, 0);
      };
      // Da tastiera vale il pezzo premuto; col dito il più vicino, così si prendono anche gli stretti.
      const pezzo = e.detail ? pezzi.reduce((m, p) => (lontano(p) < lontano(m) ? p : m)) : e.target;
      if (pezzi.includes(pezzo)) evidenzia(pezzo);
    });
    $("linea").addEventListener("click", (e) => {
      const riga = !e.target.closest("a") && e.target.closest("[id^=svolto-]");
      if (riga) evidenzia(pezzi.find((p) => p.dataset.riga === riga.id));
    });
  }

  // ---- modifica: quanto è durato, e cosa succede a chi sta prima e dopo
  if ($("dati-tempi")) {
    const M = 60000;
    const D = JSON.parse($("dati-tempi").textContent);
    const orologio = new Intl.DateTimeFormat("it-IT", { hour: "2-digit", minute: "2-digit", timeZone: D.fuso });
    const ora = (t) => orologio.format(t);
    const durata = (ms) => {
      const s = Math.round(Math.abs(ms) / 1000);
      const m = Math.floor(s / 60);
      return [(m || !s) && `${m} min`, s % 60 && `${s % 60} s`].filter(Boolean).join(" ");
    };
    const io = D.esercizi.find((x) => x.id === D.scelto);
    const altri = D.esercizi.filter((x) => x !== io);
    // Come sul server: chi già si sovrappone non è un vicino e resta com'è.
    const precedenti = altri.filter((x) => x.a <= io.da && x.da < io.da);
    const successivi = altri.filter((x) => x.da >= io.a && !precedenti.includes(x));
    const prec = precedenti.reduce((m, x) => (!m || x.a >= m.a ? x : m), null);
    const succ = successivi.reduce((m, x) => (!m || x.da < m.da ? x : m), null);
    const lungo = io.a - io.da;
    const minimo = (ms) => Math.min(ms, M);
    const spazioPrima = Math.min(60 * M, ...precedenti.map((x) => io.da - x.da - minimo(x.a - x.da)));
    const spazioDopo = Math.min(60 * M, ...successivi.map((x) => x.a - minimo(x.a - x.da) - io.a));

    const [campoPrima, campoDopo, campoSposta] = [$("id_prima"), $("id_dopo"), $("id_sposta")];
    let prima = Number(campoPrima.value) || 0;
    let dopo = Number(campoDopo.value) || 0;
    let modo = campoSposta.value === "1" ? "sposta" : dopo ? "accorcia" : "prima";

    const limita = (p, d, m) => {
      p = Math.min(p, spazioPrima);
      d = Math.min(d, m === "sposta" ? 60 * M : spazioDopo);
      const manca = minimo(lungo) - (lungo + p + d);
      if (manca > 0) m === "prima" ? (p += manca) : (d += manca);
      return [p, d];
    };
    const calcola = (p, d, m) => {
      const copia = (x) => x && { ...x };
      const r = { io: copia(io), prec: copia(prec), succ: copia(succ), inizio: D.inizio, fine: D.fine };
      r.io.da -= p;
      r.io.a += d;
      if (r.prec) r.prec.a = Math.min(r.prec.a, r.io.da);
      if (m === "sposta") {
        if (r.succ) (r.succ.da += d), (r.succ.a += d);
        r.fine += d;
      } else if (r.succ) {
        r.succ.da = Math.max(r.succ.da, r.io.a);
      }
      r.inizio = Math.min(r.inizio, r.io.da);
      r.fine = Math.max(r.fine, r.io.a);
      return r;
    };
    const descrivi = (m) => {
      const totale = prima + dopo;
      const [p, d] = limita(m === "prima" ? totale : 0, m === "prima" ? 0 : totale, m);
      if (p + d !== totale) return null;
      const r = calcola(p, d, m);
      const frasi = [m === "prima" ? `Inizia alle ${ora(r.io.da)}` : `Finisce alle ${ora(r.io.a)}`];
      for (const [vecchio, nuovo] of [[prec, r.prec], [succ, r.succ]]) {
        if (vecchio && nuovo.a - nuovo.da !== vecchio.a - vecchio.da) {
          frasi.push(`${vecchio.nome} passa da ${durata(vecchio.a - vecchio.da)} a ${durata(nuovo.a - nuovo.da)}`);
        }
      }
      if (m === "sposta") {
        frasi.push(`tutto quello che viene dopo si sposta di ${durata(d)} e l'allenamento finisce alle ${ora(r.fine)}`);
      } else if (frasi.length === 1) {
        frasi.push("gli altri esercizi non cambiano");
      }
      return `${frasi.join(", ")}.`;
    };

    const vicino = (dove, etichetta, vecchio, nuovo, limite, testoLimite) => {
      const righe = [crea("small", etichetta), crea("b", vecchio?.nome ?? testoLimite)];
      righe.push(crea("span", vecchio ? `${ora(nuovo.da)} – ${ora(nuovo.a)}` : ora(limite)));
      if (vecchio) {
        const diff = nuovo.a - nuovo.da - (vecchio.a - vecchio.da);
        const slitta = nuovo.da - vecchio.da;
        if (diff) righe.push(crea("em", `${durata(diff)} in ${diff < 0 ? "meno" : "più"}`));
        else if (slitta) righe.push(crea("em", `${durata(slitta)} più ${slitta > 0 ? "tardi" : "presto"}`));
      }
      dove.replaceChildren(...righe);
    };

    const disegna = () => {
      const r = calcola(prima, dopo, modo);
      const totale = prima + dopo;
      const margine = Math.max(10 * M, lungo * 0.7);
      const da = Math.min(io.da - margine, r.io.da - margine / 2);
      const largo = Math.max(io.a + margine, r.io.a + margine / 2) - da;
      const metti = (el, x) => {
        el.style.left = `${((x.da - da) / largo) * 100}%`;
        el.style.width = `${((x.a - x.da) / largo) * 100}%`;
      };
      metti($("tempo-suo"), r.io);
      metti($("tempo-era"), io);
      $("tempo-era").hidden = !prima && !dopo;
      for (const [id, x] of [["tempo-prec", r.prec], ["tempo-succ", r.succ]]) {
        $(id).hidden = !x;
        if (!x) continue;
        $(id).className = `vicino s-${x.sezione}`;
        metti($(id), x);
      }
      const nuova = r.io.a - r.io.da;
      const pixel = (nuova / largo) * $("tempo-zoom").clientWidth;
      $("tempo-durata").textContent = durata(nuova);
      $("tempo-durata").hidden = pixel < 50 + 10 * durata(nuova).length;
      $("tempo-orari").textContent = `${ora(r.io.da)} – ${ora(r.io.a)}`;
      $("tempo-orari").hidden = pixel < 135;
      vicino($("vicino-prec"), "Prima", prec, r.prec, r.inizio, "Inizio allenamento");
      vicino($("vicino-succ"), "Dopo", succ, r.succ, r.fine, "Fine allenamento");
      $("tempo-quanto").textContent = durata(nuova);
      for (const [id, verso] of [["tempo-meno", -1], ["tempo-piu", 1]]) {
        const [p, d] = cambia(passo(verso));
        $(id).disabled = p === prima && d === dopo;
      }
      for (const [id, valore] of [["presa-inizio", r.io.da], ["presa-fine", r.io.a]]) {
        $(id).setAttribute("aria-valuenow", Math.round(valore / 1000));
        $(id).setAttribute("aria-valuetext", ora(valore));
      }

      const piu = totale > 0;
      const scelte = [["prima", piu ? "Iniziato prima" : "Iniziato dopo"], ["accorcia", piu ? "Finito dopo" : "Finito prima"]];
      if (succ) scelte.push(["sposta", piu ? "Finito dopo, e sposta il resto" : "Finito prima, e anticipa il resto"]);
      const blocco = $("tempo-scelte");
      // Con tutti e due i bordi mossi a mano la scelta è già fatta.
      blocco.hidden = !totale || Boolean(prima && dopo);
      $("tempo-domanda").textContent = piu ? `Dove metto ${durata(totale)} in più?` : `Da dove tolgo ${durata(totale)}?`;
      blocco.querySelectorAll("label").forEach((l) => l.remove());
      if (!blocco.hidden) {
        for (const [m, nome] of scelte) {
          const testo = descrivi(m);
          if (!testo) continue;
          const radio = Object.assign(crea("input"), { type: "radio", name: "lato", value: m, id: `lato-${m}`, checked: m === modo });
          const voce = crea("label");
          voce.append(radio, crea("b", nome), crea("span", testo));
          blocco.append(voce);
        }
      }
      $("tempo-ripristina").hidden = !prima && !dopo;
      campoPrima.value = prima;
      campoDopo.value = dopo;
      campoSposta.value = modo === "sposta" ? 1 : 0;
    };
    const cambia = (delta) => limita(modo === "prima" ? prima + delta : prima, modo === "prima" ? dopo : dopo + delta, modo);
    // Un tocco porta al minuto intero successivo: da 13:22 a 14, poi 15.
    const passo = (verso) => {
      const s = Math.round((lungo + prima + dopo) / 1000);
      const minuti = verso > 0 ? Math.floor(s / 60) + 1 : Math.ceil(s / 60) - 1;
      return minuti * M - (lungo + prima + dopo);
    };
    const imposta = (p, d, m = modo) => {
      modo = m;
      [prima, dopo] = limita(p, d, m).map(Math.round);
      disegna();
    };

    for (const [id, verso] of [["tempo-meno", -1], ["tempo-piu", 1]]) {
      $(id).addEventListener("click", () => imposta(...cambia(passo(verso))));
    }
    $("tempo-ripristina").addEventListener("click", () => {
      imposta(0, 0, "prima");
      $("tempo-piu").focus();
    });
    $("tempo-scelte").addEventListener("change", (e) => {
      const totale = prima + dopo;
      const m = e.target.value;
      m === "prima" ? imposta(totale, 0, m) : imposta(0, totale, m);
      $(`lato-${m}`).focus();
    });
    const dopoModo = () => (modo === "sposta" ? "sposta" : "accorcia");
    for (const [id, lato] of [["presa-inizio", "prima"], ["presa-fine", "dopo"]]) {
      const presa = $(id);
      let via = null;
      const muovi = (p0, d0, delta) => {
        // La durata scatta di mezzo minuto in mezzo minuto.
        const segno = lato === "prima" ? -1 : 1;
        const intera = Math.round((lungo + p0 + d0 + segno * delta) / (M / 2)) * (M / 2);
        const extra = intera - lungo - p0 - d0;
        lato === "prima" ? imposta(p0 + extra, d0, "prima") : imposta(p0, d0 + extra, dopoModo());
      };
      presa.addEventListener("pointerdown", (e) => {
        presa.setPointerCapture(e.pointerId);
        const scala = (lungo + prima + dopo) / $("tempo-suo").clientWidth;
        via = { x: e.clientX, prima, dopo, scala };
      });
      presa.addEventListener("pointermove", (e) => {
        if (via && e.clientX !== via.x) muovi(via.prima, via.dopo, (e.clientX - via.x) * via.scala);
      });
      for (const fine of ["pointerup", "pointercancel"]) presa.addEventListener(fine, () => (via = null));
      presa.addEventListener("keydown", (e) => {
        const verso = { ArrowLeft: -1, ArrowRight: 1 }[e.key];
        if (!verso) return;
        e.preventDefault();
        muovi(prima, dopo, verso * M);
      });
    }
    $("tempo").hidden = false;
    imposta(prima, dopo);
    addEventListener("resize", disegna);
    // Tornando indietro il browser può rimettere valori vecchi nei campi nascosti.
    addEventListener("pageshow", (e) => e.persisted && location.reload());
  }
}
