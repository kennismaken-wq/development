/* Dossiers en posts (delen/): aantal gekozen foto's, volgorde, wachten op de
   reel, en delen via het deelmenu van de telefoon. */
(function () {
  /* ── Kiezen ── */
  var kiezen = document.querySelector(".deel-kiezen");
  if (kiezen) {
    var teller = document.getElementById("deel-aantal");
    var tel = function () {
      var aantal = kiezen.querySelectorAll('input[name="foto"]:checked').length;
      teller.textContent = aantal ? "Verder met " + aantal + (aantal === 1 ? " foto" : " foto's") : "Verder";
    };
    kiezen.addEventListener("change", tel);
    tel();
  }

  /* ── Volgorde: de rijen in de pagina zijn de volgorde die wordt verstuurd ── */
  document.addEventListener("click", function (e) {
    var knop = e.target.closest("[data-schuif]");
    if (!knop) return;
    var rij = knop.closest(".deel-rij");
    if (knop.dataset.schuif === "-1") {
      if (rij.previousElementSibling) rij.parentNode.insertBefore(rij, rij.previousElementSibling);
    } else if (rij.nextElementSibling) {
      rij.parentNode.insertBefore(rij.nextElementSibling, rij);
    }
    gewijzigd = true;
    knop.focus();
  });

  /* ── Wachten op de reel ──
     Typ je ondertussen, dan niet verversen: dat gooit je tekst weg. */
  var gewijzigd = false;
  var formulier = document.getElementById("deel-formulier");
  if (formulier) formulier.addEventListener("input", function () { gewijzigd = true; });
  var bezig = document.getElementById("reel-bezig");
  if (bezig) {
    var kijk = function () {
      fetch(bezig.dataset.stand, { credentials: "same-origin" })
        .then(function (r) { return r.json(); })
        .then(function (antwoord) {
          if (antwoord.stand === "bezig") setTimeout(kijk, 3000);
          else if (gewijzigd) bezig.textContent = "De reel is klaar, maar je hebt intussen iets gewijzigd. Sla eerst op.";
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
    link.addEventListener("click", function () {
      navigator.share({ url: link.dataset.link }).catch(function () {});
    });
  }

  /* ── Beelden en reel ──
     Vooraf ophalen: een telefoon opent het deelmenu alleen vlak na de tik.
     Kan dit toestel geen bestanden delen, dan blijft Alles downloaden over. */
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
          alert("Zoveel bestanden kan dit toestel niet tegelijk delen. Kies Alles downloaden.");
          return;
        }
        navigator.share({ files: bestanden }).catch(function () {});
      });
    }).catch(function () { knop.hidden = true; });
  });
})();
