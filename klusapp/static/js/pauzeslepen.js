/* Pauzes in de agenda van Mijn uren (uren/pauzes.py).

   Tikken op een pauze opent het pauzevenster met zijn tijden. Slepen
   verschuift hem in stappen van een kwartier: met een muis meteen, met een
   vinger na even vasthouden (zoals een nieuw blok tekenen in kalender.js),
   anders is slepen niet van scrollen te onderscheiden. Loslaten slaat de
   nieuwe tijd op en laadt de agenda opnieuw, met de nieuwe aftrek.

   "+ Pauze" opent hetzelfde venster leeg, voor een pauze erbij. */
(function () {
  var venster = document.getElementById("pauze-venster");
  if (!venster) return;
  var formulier = venster.querySelector("form");
  var nieuwUrl = formulier.dataset.nieuwUrl;
  var wegKnop = formulier.querySelector("[data-pauze-weg]");
  var veldDag = formulier.querySelector('[name="pauze-datum"]');
  var veldVan = formulier.querySelector('[name="pauze-begintijd"]');
  var veldTot = formulier.querySelector('[name="pauze-eindtijd"]');
  var csrf = formulier.querySelector('[name="csrfmiddlewaretoken"]').value;
  var weergave = formulier.querySelector('[name="weergave"]').value;

  var START_MIN = 6 * 60, EIND_MIN = 20 * 60, VAK_MIN = 30, RIJ_H = 26, STAP = 15;
  var PX_PER_MIN = RIJ_H / VAK_MIN;
  var VASTHOUD_MS = 350;

  function minuten(tekst) {
    var delen = tekst.split(":");
    return Number(delen[0]) * 60 + Number(delen[1]);
  }
  function klok(min) {
    return String(Math.floor(min / 60)).padStart(2, "0") + ":" + String(min % 60).padStart(2, "0");
  }
  function zetTijd(select, tekst) {
    // Een tijd van vóór 05:00 staat niet in de lijst; dan erbij zetten.
    if (!Array.prototype.some.call(select.options, function (o) { return o.value === tekst; })) {
      select.add(new Option(tekst, tekst));
    }
    select.value = tekst;
  }

  function openVenster(dag, van, tot, url, wegUrl) {
    formulier.action = url || nieuwUrl;
    veldDag.value = dag;
    zetTijd(veldVan, van);
    zetTijd(veldTot, tot);
    wegKnop.hidden = !wegUrl;
    wegKnop.setAttribute("formaction", wegUrl || "");
    window.openSheet(venster);
  }

  var nieuwKnop = document.querySelector("[data-pauze-nieuw]");
  if (nieuwKnop) {
    nieuwKnop.addEventListener("click", function () {
      openVenster(nieuwKnop.dataset.dag, "12:00", "12:30", null, null);
    });
  }

  function opslaan(pauze, van, tot) {
    var data = new FormData();
    data.append("csrfmiddlewaretoken", csrf);
    data.append("weergave", weergave);
    data.append("pauze-datum", pauze.dataset.dag);
    data.append("pauze-begintijd", klok(van));
    data.append("pauze-eindtijd", klok(tot));
    pauze.classList.add("bezig");
    fetch(pauze.dataset.url, {
      method: "POST",
      body: data,
      headers: { "X-Requested-With": "XMLHttpRequest" },
      credentials: "same-origin",
    })
      .then(function (antwoord) {
        if (antwoord.ok) {
          window.location.href = antwoord.headers.get("X-Naar") || window.location.href;
          return;
        }
        return antwoord.text().then(function (tekst) {
          window.alert(tekst || "Opslaan lukte niet.");
          window.location.reload();
        });
      })
      .catch(function () {
        window.alert("Opslaan lukte niet. Heb je verbinding?");
        window.location.reload();
      });
  }

  document.querySelectorAll(".pauze[data-pauze]").forEach(function (pauze) {
    var van0 = minuten(pauze.dataset.van), tot0 = minuten(pauze.dataset.tot);
    var top0 = parseFloat(pauze.style.top);
    var startY = null, startX = null, laatsteY = null, pointerId = null, timer = null;
    var modus = null; // "wachten" | "slepen" | "scrollen"
    var verschuiving = 0;
    var gesleept = false;

    function stap(dy) {
      var min = Math.round(dy / PX_PER_MIN / STAP) * STAP;
      // Binnen de agenda blijven.
      return Math.max(START_MIN - van0, Math.min(EIND_MIN - tot0, min));
    }
    function toon() {
      pauze.style.top = top0 + verschuiving * PX_PER_MIN + "px";
      pauze.querySelector("span").textContent =
        "Pauze " + klok(van0 + verschuiving) + "–" + klok(tot0 + verschuiving);
    }
    function begin() {
      modus = "slepen";
      pauze.classList.add("slepen");
      if (navigator.vibrate) navigator.vibrate(10);
    }
    function stop() {
      if (timer) { clearTimeout(timer); timer = null; }
      pauze.classList.remove("slepen");
      var was = modus;
      modus = null;
      pointerId = null;
      if (was === "slepen" && verschuiving !== 0) {
        gesleept = true;
        opslaan(pauze, van0 + verschuiving, tot0 + verschuiving);
      } else if (was === "slepen") {
        gesleept = true; // vastgehouden zonder te schuiven: geen venster
      }
    }

    pauze.addEventListener("pointerdown", function (e) {
      // De agenda eronder mag hier niet een nieuw blok gaan tekenen.
      e.stopPropagation();
      if (pointerId !== null) return;
      pointerId = e.pointerId;
      startY = laatsteY = e.clientY;
      startX = e.clientX;
      verschuiving = 0;
      gesleept = false;
      // Meteen vasthouden: anders gaat de muis bij de eerste beweging al
      // over het uurblok eronder en komt de beweging hier nooit aan.
      try { pauze.setPointerCapture(e.pointerId); } catch (fout) { /* oude browser */ }
      if (e.pointerType === "mouse") {
        // Geen tekstselectie of ingebouwd slepen van de browser: dat breekt
        // de beweging af met een pointercancel.
        e.preventDefault();
        modus = "wachten";
        return;
      }
      modus = "wachten";
      timer = setTimeout(function () { timer = null; if (modus === "wachten") begin(); }, VASTHOUD_MS);
    });

    pauze.addEventListener("pointermove", function (e) {
      if (e.pointerId !== pointerId) return;
      var dy = e.clientY - startY, dx = e.clientX - startX;
      var stapjeY = e.clientY - laatsteY;
      laatsteY = e.clientY;
      if (modus === "wachten") {
        if (e.pointerType === "mouse") {
          if (Math.abs(dy) > 4) begin();
        } else if (Math.abs(dy) > 10 || Math.abs(dx) > 10) {
          // Bewogen voordat het vasthouden telde: de vinger wilde scrollen.
          clearTimeout(timer);
          timer = null;
          modus = "scrollen";
        }
      }
      if (modus === "scrollen") {
        // De agendakolom heeft touch-action:none (app.css), dus net als
        // kalender.js zelf meescrollen.
        var scroller = document.scrollingElement || document.body;
        scroller.scrollTop -= stapjeY;
        return;
      }
      if (modus !== "slepen") return;
      e.preventDefault();
      verschuiving = stap(dy);
      toon();
    });

    pauze.addEventListener("pointerup", function (e) {
      if (e.pointerId !== pointerId) return;
      e.stopPropagation();
      stop();
    });
    pauze.addEventListener("pointercancel", function (e) {
      if (e.pointerId !== pointerId) return;
      verschuiving = 0;
      toon();
      modus = null;
      stop();
    });

    pauze.addEventListener("dragstart", function (e) { e.preventDefault(); });

    pauze.addEventListener("click", function (e) {
      e.stopPropagation();
      if (gesleept) { gesleept = false; return; }
      openVenster(pauze.dataset.dag, pauze.dataset.van, pauze.dataset.tot, pauze.dataset.url, pauze.dataset.wegUrl);
    });
  });
})();
