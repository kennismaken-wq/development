/* Koppeling tussen de site en de app uit de App Store en Google Play
   (klusapp-app/). Alleen geladen als de site in die app draait (basis.html,
   in_app). De pagina praat met de app via berichten:

     pagina → app:  window.ReactNativeWebView.postMessage(JSON-tekst)
     app → pagina:  een "degroenem-app"-event op window, met het antwoord
                    in event.detail

   Twee dingen lopen hierlangs:
   - Meldingen. Web Push werkt niet in een app, dus het blok "Meldingen" op
     het startscherm (#meldingen-aan) vraagt de app om toestemming en een
     token, en meldt dat token aan bij de server (/push/app-aanmelden/).
   - De testschakelaar voor de keurder van Apple en Google. Op het
     inlogscherm vijf keer snel op het logo tikken vraagt de app om naar de
     testomgeving te wisselen; de app beslist zelf of dat mag. */
(function () {
  var app = window.ReactNativeWebView;
  if (!app) return;

  function naarApp(bericht) {
    app.postMessage(JSON.stringify(bericht));
  }

  var csrf = document.querySelector('meta[name="csrf-token"]');
  csrf = csrf ? csrf.getAttribute("content") : "";

  /* ── Meldingen ── */
  var blok, knop, uitleg, gevraagd = false;

  function meldAan(token, platform) {
    return fetch("/push/app-aanmelden/", {
      method: "POST",
      credentials: "same-origin",
      headers: { "Content-Type": "application/json", "X-CSRFToken": csrf },
      body: JSON.stringify({ token: token, platform: platform }),
    });
  }

  function opMeldingen(antwoord) {
    if (!blok) return;
    if (antwoord.status === "aan" && antwoord.token) {
      // Elke keer opnieuw aanmelden: logt iemand anders in op deze telefoon,
      // dan gaan de meldingen voortaan naar die persoon.
      meldAan(antwoord.token, antwoord.platform).catch(function () {});
      if (gevraagd) {
        uitleg.textContent = "Aan! Je krijgt nu een melding bij een nieuw bericht.";
        knop.hidden = true;
        blok.hidden = false;
      } else {
        blok.hidden = true;
      }
    } else if (antwoord.status === "geweigerd" && !gevraagd && /Android/i.test(navigator.userAgent)) {
      // Android meldt "geweigerd" ook als er nog nooit om toestemming is
      // gevraagd. Dus eerst de knop laten zien; is het echt geweigerd, dan
      // komt na de tik hetzelfde antwoord en volgt de uitleg hieronder.
      knop.disabled = false;
      knop.hidden = false;
      blok.hidden = false;
    } else if (antwoord.status === "geweigerd") {
      uitleg.textContent = "Meldingen staan uit. Zet ze aan bij Instellingen → De Groene M → Meldingen.";
      knop.hidden = true;
      blok.hidden = false;
    } else if (antwoord.status === "niet-beschikbaar") {
      uitleg.textContent = "Meldingen zijn op dit toestel nu niet beschikbaar. Probeer het later nog eens.";
      knop.hidden = true;
      blok.hidden = !gevraagd;
    } else {
      // nog niet gevraagd: de knop "Aanzetten" laten zien
      knop.disabled = false;
      blok.hidden = false;
    }
  }

  /* ── Testschakelaar ── */
  function testschakelaar() {
    var opInlogscherm = document.querySelector('form input[name="password"]');
    var logo = document.querySelector(".kop a");
    if (!opInlogscherm || !logo) return;
    var tikken = [];
    logo.addEventListener("click", function (e) {
      e.preventDefault(); // het logo linkt naar het startscherm; hier niet
      var nu = Date.now();
      tikken = tikken.filter(function (t) { return nu - t < 3000; });
      tikken.push(nu);
      if (tikken.length >= 5) {
        tikken = [];
        naarApp({ soort: "omgeving-wisselen" });
      }
    });
  }

  /* ── Voelen en drukken ──
     Een lege touchstart-luisteraar: zonder die krijgen knoppen op iOS geen
     :active-staat en voelt een tik als "er gebeurt niets" (app.css).
     Daarnaast haptics via de app: een tikje bij het wisselen van tabblad,
     een bevestiging of waarschuwing bij een melding na opslaan. */
  document.addEventListener("touchstart", function () {}, { passive: true });
  document.addEventListener("click", function (e) {
    if (e.target.closest && e.target.closest(".side-icon")) naarApp({ soort: "voel", wat: "tik" });
  });
  function meldingVoelen() {
    if (document.querySelector(".meldingen .melding.error")) naarApp({ soort: "voel", wat: "fout" });
    else if (document.querySelector(".meldingen .melding.success")) naarApp({ soort: "voel", wat: "gelukt" });
  }

  window.addEventListener("degroenem-app", function (e) {
    var antwoord = e.detail || {};
    if (antwoord.soort === "meldingen") opMeldingen(antwoord);
  });

  document.addEventListener("DOMContentLoaded", function () {
    testschakelaar();
    meldingVoelen();
    // Alle schermen zijn donker genoeg voor een witte klok en batterij. Een
    // licht scherm kan hier "dark" sturen; de app zet de statusbalk dan om.
    naarApp({ soort: "statusbalk", stijl: "light" });
    blok = document.getElementById("meldingen-aan");
    if (!blok) return;
    knop = blok.querySelector("button");
    uitleg = blok.querySelector(".installeer-tekst span");
    knop.addEventListener("click", function () {
      knop.disabled = true;
      gevraagd = true;
      naarApp({ soort: "meldingen-aanzetten" });
    });
    // Hoe staat het ervoor? Het antwoord komt als "degroenem-app"-event.
    naarApp({ soort: "meldingen-status" });
  });
})();
