/* Dossiers en posts (delen/), in drie stappen: foto's kiezen op de tijdlijn,
   tekst erbij, en delen via het deelmenu van de telefoon. */
(function () {
  /* ── Wat er gekozen is ──
     Staat onderin op volgorde, oudste eerst: zo staat het straks ook in de
     post. Tik daar op een foto om hem eraf te halen. Elk punt is
     {src, dag, weg}; `laatste` is de plek die in beeld moet komen. */
  var gekozen = document.getElementById("deel-gekozen");
  function toonGekozen(punten, maximum, laatste) {
    var teller = document.getElementById("deel-aantal");
    gekozen.textContent = "";
    punten.forEach(function (punt, plek) {
      var regel = document.createElement("li");
      var knop = document.createElement("button");
      var img = document.createElement("img");
      var dag = document.createElement("span");
      knop.type = "button";
      knop.setAttribute("aria-label", "Foto " + (plek + 1) + " van " + punt.dag + " eraf halen");
      img.src = punt.src;
      img.alt = "";
      dag.textContent = punt.dag;
      knop.append(img, dag);
      knop.addEventListener("click", punt.weg);
      regel.appendChild(knop);
      gekozen.appendChild(regel);
    });
    var aantal = punten.length;
    gekozen.hidden = !aantal;
    if (laatste >= 0) {
      var punt = gekozen.children[laatste];
      gekozen.scrollLeft = punt.offsetLeft - gekozen.clientWidth / 2;
    }
    teller.parentNode.disabled = !aantal || aantal > maximum;
    teller.textContent = aantal > maximum
      ? "Hoogstens " + maximum + " foto's, je koos er " + aantal
      : aantal ? "Volgende met " + aantal + (aantal === 1 ? " foto" : " foto's") : "Kies een foto";
  }

  /* ── Stap 1: kiezen op de tijdlijn ── */
  var kiezen = document.querySelector(".deel-kiezen");
  if (kiezen) {
    var bij = function (laatste) {
      // De tijdlijn staat nieuwste eerst, dus omgekeerd is oudste eerst.
      var vinkjes = Array.from(kiezen.querySelectorAll('input[name="foto"]:checked')).reverse();
      toonGekozen(vinkjes.map(function (vinkje) {
        return {
          src: vinkje.parentNode.querySelector("img").src, dag: vinkje.dataset.dag,
          weg: function () { vinkje.checked = false; bij(); }
        };
      }), Number(kiezen.dataset.maximum), vinkjes.indexOf(laatste));
    };
    kiezen.addEventListener("change", function (e) { bij(e.target.checked ? e.target : null); });
    // Terug met de terugknop: de browser zet de vinkjes soms pas later terug.
    window.addEventListener("pageshow", function () { bij(); });
    bij();
    var eerste = kiezen.querySelector('input[name="foto"]:checked');
    if (eerste) eerste.parentNode.scrollIntoView({ block: "center" });
  }

  /* ── Kiezen in Media ──
     "Maak nieuwe post": een tik op een foto kiest hem in plaats van hem te
     openen. De keuze staat los van het raster en ook in sessionStorage, want
     zoeken, filteren en Meer laden vervangen de foto's op het scherm. */
  var media = document.getElementById("media-kies");
  if (media) {
    var OPSLAG = "media-post";
    var start = document.getElementById("media-start");
    var keuze = new Map(); // pk -> {src, dag, tijd}
    var aan = false;
    start.hidden = false;

    var teken = function (laatste) {
      document.body.classList.toggle("media-kiezen", aan);
      document.querySelectorAll(".fotoraster [data-pk]").forEach(function (knop) {
        if (aan) knop.setAttribute("aria-pressed", keuze.has(knop.dataset.pk));
        else knop.removeAttribute("aria-pressed");
      });
      var rij = Array.from(keuze).sort(function (a, b) {
        return a[1].tijd < b[1].tijd ? -1 : a[1].tijd > b[1].tijd ? 1 : a[0] - b[0];
      });
      toonGekozen(rij.map(function (paar) {
        return { src: paar[1].src, dag: paar[1].dag, weg: function () { keuze.delete(paar[0]); teken(); } };
      }), Number(media.dataset.maximum), rij.findIndex(function (paar) { return paar[0] === laatste; }));
      try {
        if (aan) sessionStorage.setItem(OPSLAG, JSON.stringify(rij));
        else sessionStorage.removeItem(OPSLAG);
      } catch (fout) { /* dan onthoudt hij het alleen op deze pagina */ }
    };
    var stop = function () { aan = false; keuze.clear(); teken(); };

    start.addEventListener("click", function () { aan = true; teken(); });
    document.getElementById("media-stop").addEventListener("click", stop);
    // Vóór de overlay (_fotopopup.html), die op dezelfde tik luistert.
    document.addEventListener("click", function (e) {
      var knop = aan && e.target.closest && e.target.closest(".fotoraster [data-pk]");
      if (!knop) return;
      e.preventDefault();
      e.stopPropagation();
      var pk = knop.dataset.pk;
      if (keuze.has(pk)) keuze.delete(pk);
      else keuze.set(pk, { src: knop.querySelector("img").src, dag: knop.dataset.dag, tijd: knop.dataset.tijd });
      teken(pk);
    }, true);
    media.addEventListener("submit", function () {
      media.querySelectorAll('[name="foto"]').forEach(function (veld) { veld.remove(); });
      keuze.forEach(function (_, pk) {
        var veld = document.createElement("input");
        veld.type = "hidden";
        veld.name = "foto";
        veld.value = pk;
        media.appendChild(veld);
      });
      try { sessionStorage.removeItem(OPSLAG); } catch (fout) { /* niets te wissen */ }
    });
    // Zoeken en filteren zetten een nieuw raster neer: de vinkjes erop terug.
    new MutationObserver(function (wijzigingen) {
      var raster = wijzigingen.some(function (w) {
        return Array.from(w.addedNodes).some(function (n) { return n.nodeType === 1 && n.matches(".fotoraster-resultaten"); });
      });
      if (aan && raster) teken();
    }).observe(document.querySelector(".fotoraster-resultaten").parentNode, { childList: true });

    try {
      var bewaard = JSON.parse(sessionStorage.getItem(OPSLAG));
      if (bewaard) { keuze = new Map(bewaard); aan = true; }
    } catch (fout) { /* onleesbaar: gewoon leeg beginnen */ }
    teken();
  }

  /* ── Stap 2: opslaan terwijl je bezig bent ──
     Eén verzoek tegelijk. Een ouder verzoek dat na een nieuwer aankomt, zou
     anders je laatste woorden weer terugdraaien. */
  var formulier = document.getElementById("deel-formulier");
  if (formulier) {
    var strook = formulier.querySelector(".deel-strook");
    var status = document.getElementById("deel-status");
    var gewijzigd = false, bezig = null, klok = null;

    var kaarten = function () { return Array.from(strook.querySelectorAll(".deel-kaart")); };
    // Waar het voorbeeld van een kaart van afhangt; alleen verversen als dat verandert.
    var kenmerk = function (kaart, plek) {
      var label = kaart.querySelector("input[type=checkbox]:checked");
      return [label ? label.value : "", kaart.querySelector("input[type=text]").value.trim(),
        plek === 0 ? "eerste" : ""].join("|");
    };
    var getoond = new Map();
    var knoppen = function () {
      var alle = kaarten();
      alle.forEach(function (kaart, plek) {
        kaart.querySelector(".eerder").hidden = plek === 0;
        kaart.querySelector(".later").hidden = plek === alle.length - 1;
      });
    };
    var bewaar = function () {
      clearTimeout(klok);
      klok = null;
      if (bezig) return bezig.then(function () { return gewijzigd ? bewaar() : true; });
      if (!gewijzigd) return Promise.resolve(true);
      gewijzigd = false;
      status.textContent = "Opslaan…";
      var gegevens = new FormData(formulier);
      gegevens.set("actie", "vanzelf");
      var stand = new Map(kaarten().map(function (kaart, plek) { return [kaart, kenmerk(kaart, plek)]; }));
      bezig = fetch(formulier.action, { method: "POST", body: gegevens, credentials: "same-origin" })
        .then(function (r) {
          if (r.status === 409) { location.reload(); return null; }
          if (!r.ok || r.redirected) throw new Error();
          return r.json();
        })
        .then(function (antwoord) {
          bezig = null;
          if (!antwoord) return false;
          status.textContent = "Alles is opgeslagen";
          stand.forEach(function (nu, kaart) {
            var img = kaart.querySelector("[data-voorbeeld]");
            if (img && getoond.get(kaart) !== nu) img.src = img.src.split("?")[0] + "?v=" + Date.now();
            getoond.set(kaart, nu);
          });
          return true;
        })
        .catch(function () {
          bezig = null;
          gewijzigd = true;
          status.textContent = "Opslaan lukt niet. We proberen het zo weer.";
          if (!klok) klok = setTimeout(bewaar, 5000);
          return false;
        });
      return bezig;
    };
    var veranderd = function (wacht) {
      gewijzigd = true;
      clearTimeout(klok);
      klok = setTimeout(bewaar, wacht);
    };

    formulier.addEventListener("input", function (e) {
      if (e.target.type !== "checkbox") { veranderd(700); return; }
      // Voor of na, niet allebei; nog eens tikken zet het uit.
      if (e.target.checked) {
        e.target.closest(".keuzes").querySelectorAll("input").forEach(function (ander) {
          if (ander !== e.target) ander.checked = false;
        });
      }
      veranderd(0);
    });
    formulier.addEventListener("click", function (e) {
      var schuif = e.target.closest("[data-schuif]");
      if (!schuif) return;
      var kaart = schuif.closest(".deel-kaart");
      if (schuif.dataset.schuif === "-1") strook.insertBefore(kaart, kaart.previousElementSibling);
      else strook.insertBefore(kaart.nextElementSibling, kaart);
      kaart.scrollIntoView({ block: "nearest", inline: "center" });
      knoppen();
      veranderd(300);
    });

    // Volgende: eerst een lopende opslag laten landen.
    formulier.addEventListener("submit", function (e) {
      clearTimeout(klok);
      if (bezig) {
        e.preventDefault();
        var knop = e.submitter;
        bezig.then(function () { formulier.requestSubmit(knop); });
        return;
      }
      gewijzigd = false; // het formulier zelf neemt alles mee
    });
    // Naar een ander scherm terwijl er nog iets open staat: eerst opslaan.
    document.addEventListener("click", function (e) {
      var link = e.target.closest("a[href]");
      if (!link || link.target || e.defaultPrevented || e.ctrlKey || e.metaKey || !(gewijzigd || bezig)) return;
      e.preventDefault();
      bewaar().then(function (gelukt) {
        if (gelukt || confirm("Je laatste wijziging is niet opgeslagen. Toch weggaan?")) location.href = link.href;
      });
    });
    window.addEventListener("pagehide", function () {
      if (!gewijzigd || !navigator.sendBeacon) return;
      var gegevens = new FormData(formulier);
      gegevens.set("actie", "vanzelf");
      navigator.sendBeacon(formulier.action, gegevens);
    });

    kaarten().forEach(function (kaart, plek) { getoond.set(kaart, kenmerk(kaart, plek)); });
    knoppen();
  }

  /* ── Stap 3: wachten op de reel ── */
  var reel = document.getElementById("deel-reel");
  if (reel) {
    var kijk = function () {
      fetch(reel.dataset.stand, { credentials: "same-origin" })
        .then(function (r) { return r.json(); })
        .then(function (antwoord) {
          if (antwoord.stand === "bezig") setTimeout(kijk, 3000);
          else location.reload();
        })
        .catch(function () { setTimeout(kijk, 6000); });
    };
    setTimeout(kijk, 3000);
  }

  /* ── Kopiëren ── */
  document.querySelectorAll("[data-kopieer]").forEach(function (knop) {
    var tekst = knop.textContent;
    knop.addEventListener("click", function () {
      if (!navigator.clipboard) { prompt("Kopieer dit:", knop.dataset.kopieer); return; }
      navigator.clipboard.writeText(knop.dataset.kopieer).then(
        function () {
          knop.textContent = "Gekopieerd";
          setTimeout(function () { knop.textContent = tekst; }, 2000);
        },
        function () { prompt("Kopieer dit:", knop.dataset.kopieer); }
      );
    });
  });

  /* ── Link naar de klant ── */
  var link = document.getElementById("deel-link");
  if (link && navigator.share) {
    link.hidden = false;
    document.getElementById("deel-link-kopie").hidden = true; // zit al in het deelmenu
    link.addEventListener("click", function () {
      navigator.share({ url: link.dataset.link }).catch(function () {});
    });
  }

  /* ── Beelden en reel ──
     Vooraf ophalen: een telefoon opent het deelmenu alleen vlak na de tik.
     Kan dit toestel geen bestanden delen, dan blijft Downloaden over. */
  var social = document.getElementById("deel-social");
  if (!social) return;
  function haal(url, naam, type) {
    return fetch(url, { credentials: "same-origin" }).then(function (r) {
      if (!r.ok) throw new Error();
      return r.blob();
    }).then(function (blob) { return new File([blob], naam, { type: type }); });
  }
  social.querySelectorAll("[data-deel]").forEach(function (knop) {
    var tekst = knop.textContent;
    var proef = knop.dataset.deel === "reel"
      ? new File(["x"], "x.mp4", { type: "video/mp4" })
      : new File(["x"], "x.jpg", { type: "image/jpeg" });
    if (!navigator.share || !navigator.canShare || !navigator.canShare({ files: [proef] })) {
      knop.hidden = true;
      return;
    }
    knop.disabled = true;
    knop.textContent = "Even klaarzetten…";
    var werk;
    if (knop.dataset.deel === "reel") {
      werk = haal(knop.dataset.reel, social.dataset.naam + "-reel.mp4", "video/mp4").then(function (f) { return [f]; });
    } else {
      // Een voor een: elk beeld wordt op de server gemaakt.
      werk = Array.from(document.querySelectorAll("[data-beeld]")).reduce(function (keten, img, i) {
        return keten.then(function (bestanden) {
          return haal(img.src, social.dataset.naam + "-" + (i + 1) + ".jpg", "image/jpeg")
            .then(function (f) { return bestanden.concat(f); });
        });
      }, Promise.resolve([]));
    }
    werk.then(function (bestanden) {
      knop.disabled = false;
      knop.textContent = tekst;
      knop.addEventListener("click", function () {
        if (!navigator.canShare({ files: bestanden })) {
          alert("Zoveel bestanden kan dit toestel niet tegelijk delen. Kies Downloaden.");
          return;
        }
        navigator.share({ files: bestanden }).catch(function () {});
      });
    }).catch(function () { knop.hidden = true; });
  });
})();
