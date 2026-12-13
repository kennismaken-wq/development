# De Groene M als app (Expo-schil)

De klusapp als app voor iPhone en Android. Dit is een **schil om de website**:
de Django-app in `../klusapp/` blijft de enige plek waar functies worden
gebouwd, en deze app laadt die site. Wat op de site komt, staat dus ook meteen
in de app, zonder nieuwe keuring door Apple of Google.

## Wat de app zelf doet

- Laadt het adres uit `app.json` → `extra.basisUrl`. **Voorlopig
  `https://develop.handigerai.nl`**, de testomgeving met testdata; de echte
  omgeving van De Groene M (degroenem) blijft onaangeraakt tot we overstappen.
- Alleen de adressen in `extra.toegestaneHosts` laden in de app. Al het andere
  (Loondossier, WhatsApp, `tel:`, `mailto:`) opent buiten de app.
- Terugvegen op iOS, de terugknop op Android.
- Een eigen scherm "Geen verbinding" met "Opnieuw proberen" als de site niet laadt.
- Downloads van de site (urenexport, documenten) openen op iOS in het deelmenu.
  Android regelt downloads zelf.
- Herkenbaar voor de server: het user-agent eindigt op `DeGroeneMApp/1`. De
  site laat dan de installeerbalk en Web Push weg en laadt
  `klusapp/static/js/app-brug.js`.
- **Meldingen** (`expo-notifications`): het blok "Meldingen" op het startscherm
  vraagt via `app-brug.js` om toestemming en een Expo-token; de site bewaart dat
  als `AppToestel` en stuurt meldingen via de pushdienst van Expo. Tikken op een
  melding opent de pagina uit de melding (`data.url`). Werkt pas in een eigen
  build met een EAS-project (`extra.eas.projectId`); in Expo Go zegt het blok
  dat meldingen in deze testversie nog niet werken.
- **Testschakelaar voor de keurder:** op het inlogscherm vijf keer binnen drie
  seconden op het logo tikken wisselt naar `extra.testUrl` (develop, met
  testdata). Bovenin staat dan een balk "Testomgeving"; tikken gaat terug. Zolang
  `basisUrl` zelf develop is, doet de schakelaar niets.

## Berichten tussen site en app

| Van | Bericht | Antwoord |
|---|---|---|
| site | `{soort: "meldingen-status"}` | `{soort: "meldingen", status, token?, platform?}` |
| site | `{soort: "meldingen-aanzetten"}` | idem, na de toestemmingsvraag |
| site | `{soort: "omgeving-wisselen"}` | de app laadt de testomgeving |

`status` is `aan`, `geweigerd`, `nog-niet` of `niet-beschikbaar`. De app stuurt
het antwoord als `degroenem-app`-event op `window`, en luistert alleen naar
berichten van de toegestane adressen.

## Testen op je iPhone met Expo Go

1. Installeer **Expo Go** uit de App Store.
2. In deze map: `npm install` (eenmalig), dan `npx expo start`.
3. Scan de QR-code met de camera van je iPhone. Laptop en telefoon moeten op
   hetzelfde wifi-netwerk zitten; lukt dat niet, gebruik `npx expo start --tunnel`.

In Expo Go zie je nog niet het eigen icoon en opstartscherm, en werken
pushmeldingen niet. Dat kan pas in een eigen testversie via EAS, en daarvoor
zijn het Apple-account en een Expo-account nodig.

## Afspraken

- Pakketten toevoegen met `npx expo install <pakket>`, niet met `npm install`:
  dan krijg je de versie die bij deze Expo SDK hoort.
- `ios/` en `android/` niet zelf aanmaken: die maakt Expo bij het bouwen.
  Instellingen horen in `app.json`.
- Iconen en het opstartbeeld in `assets/` zijn gemaakt uit
  `../klusapp/static/img/logo-de-groene-m-licht.png`. Voor de winkels is een
  logo in hogere resolutie beter.
- Bundle-id en package: `nl.handigerai.degroenem`. Die zijn na de eerste
  publicatie niet meer te veranderen.
