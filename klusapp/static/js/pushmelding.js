/* Pushmeldingen aanzetten (zie pushberichten/). Alleen geladen als
   settings.PUSHMELDINGEN aan staat, via basis.html.
   Op het startscherm staat een knop "Aanzetten" (#meldingen-aan). Op de
   iPhone werkt dat alleen in de app op het beginscherm, en iOS vraagt pas
   toestemming na een tik: daarom een knop en geen automatische vraag. */
(function () {
  if (!("serviceWorker" in navigator) || !("PushManager" in window) || !("Notification" in window)) return;

  var csrf = document.querySelector('meta[name="csrf-token"]');
  csrf = csrf ? csrf.getAttribute("content") : "";

  function abonnement() {
    return navigator.serviceWorker.ready.then(function (reg) {
      return reg.pushManager.getSubscription();
    });
  }

  function base64NaarBytes(tekst) {
    var opgevuld = (tekst + "===".slice((tekst.length + 3) % 4)).replace(/-/g, "+").replace(/_/g, "/");
    var ruw = atob(opgevuld);
    var bytes = new Uint8Array(ruw.length);
    for (var i = 0; i < ruw.length; i++) bytes[i] = ruw.charCodeAt(i);
    return bytes;
  }

  function aanzetten() {
    return Notification.requestPermission().then(function (keuze) {
      if (keuze !== "granted") throw new Error("geen toestemming");
      return fetch("/push/sleutel/", { credentials: "same-origin" });
    }).then(function (r) { return r.json(); }).then(function (data) {
      return navigator.serviceWorker.ready.then(function (reg) {
        return reg.pushManager.subscribe({
          userVisibleOnly: true,
          applicationServerKey: base64NaarBytes(data.sleutel),
        });
      });
    }).then(function (abo) {
      return fetch("/push/aanmelden/", {
        method: "POST",
        credentials: "same-origin",
        headers: { "Content-Type": "application/json", "X-CSRFToken": csrf },
        body: JSON.stringify(abo.toJSON()),
      });
    });
  }

  document.addEventListener("DOMContentLoaded", function () {
    var blok = document.getElementById("meldingen-aan");
    if (!blok) return;
    var knop = blok.querySelector("button");
    var uitleg = blok.querySelector(".installeer-tekst span");
    if (Notification.permission === "denied") return;
    abonnement().then(function (abo) {
      if (abo && Notification.permission === "granted") return;
      blok.hidden = false;
    }).catch(function () {});
    knop.addEventListener("click", function () {
      knop.disabled = true;
      aanzetten().then(function () {
        uitleg.textContent = "Aan! Je krijgt nu een melding bij een nieuw bericht.";
        knop.hidden = true;
      }).catch(function () {
        uitleg.textContent = "Dat lukte niet. Op de iPhone werkt het alleen in de app op je beginscherm.";
        knop.disabled = false;
      });
    });
  });
})();
