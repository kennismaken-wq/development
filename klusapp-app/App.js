/* De klusapp van De Groene M als app: een schil om de website.

   De website blijft de enige plek waar functies worden gebouwd; deze app laadt
   hem en regelt alleen wat een website in een app niet zelf kan:
   - andere sites, bellen en mailen openen buiten de app;
   - terugvegen (iOS) en de terugknop (Android);
   - een eigen scherm als de site niet laadt (geen bereik);
   - bestanden die de site als download aanbiedt (urenexport, documenten)
     openen in het deelmenu, om op te slaan of door te sturen;
   - pushmeldingen, want Web Push werkt niet in een app. De site vraagt
     erom via static/js/app-brug.js; tikken op een melding opent de pagina
     uit de melding;
   - de testschakelaar voor de keurder van Apple en Google: vijf keer op het
     logo op het inlogscherm wisselt naar de testomgeving met testdata.

   Welk adres hij laadt staat in app.json (extra.basisUrl): de echte
   omgeving van De Groene M, degroenem.handigerai.nl. De testschakelaar gaat
   naar extra.testUrl, develop.handigerai.nl. */
import { useCallback, useEffect, useRef, useState } from 'react';
import { ActivityIndicator, BackHandler, Keyboard, Linking, Platform, Pressable, StyleSheet, Text, View } from 'react-native';
import { StatusBar } from 'expo-status-bar';
import { SafeAreaProvider, useSafeAreaInsets } from 'react-native-safe-area-context';
import Constants from 'expo-constants';
import * as Notifications from 'expo-notifications';
import * as Haptics from 'expo-haptics';
import * as SecureStore from 'expo-secure-store';
import * as Sharing from 'expo-sharing';
import { Directory, File, Paths } from 'expo-file-system';
import { WebView } from 'react-native-webview';

const KLEUR = '#1D1D1B';
const GROEN = '#95BF1D';
const extra = Constants.expoConfig?.extra ?? {};
const BASIS_URL = extra.basisUrl ?? 'https://develop.handigerai.nl';
const TEST_URL = extra.testUrl ?? 'https://develop.handigerai.nl';
const TOEGESTAAN = extra.toegestaneHosts ?? ['develop.handigerai.nl'];
const OMGEVING_SLEUTEL = 'omgeving';

// Een melding die binnenkomt terwijl de app open is, toch laten zien.
Notifications.setNotificationHandler({
  handleNotification: async () => ({
    shouldPlaySound: true,
    shouldSetBadge: false,
    shouldShowBanner: true,
    shouldShowList: true,
  }),
});

/* `new URL()` kent in React Native niet alle onderdelen, dus de host met een
   eenvoudige regel. */
function hostVan(url) {
  const m = /^https?:\/\/([^/:?#]+)/i.exec(url);
  return m ? m[1].toLowerCase() : null;
}

function hoortInDeApp(url) {
  const host = hostVan(url);
  return host !== null && TOEGESTAAN.includes(host);
}

function openBuiten(url) {
  Linking.openURL(url).catch(() => {});
}

/* Een foto of document van de site (/media/...). In een nieuw venster
   geopend toonde de WebView het kaal, zonder sluitknop; op iOS gaat het
   daarom naar het deelmenu (bekijken, bewaren, doorsturen). Android laat de
   WebView het zelf downloaden en openen. */
function isBestand(url) {
  return /^https?:\/\/[^/]+\/media\//i.test(url);
}

/* De url uit een melding is een pad op de site (/klussen/12/chat/). */
function volledig(basis, pad) {
  if (!pad || typeof pad !== 'string') return null;
  if (/^https?:\/\//i.test(pad)) return hoortInDeApp(pad) ? pad : null;
  return pad.startsWith('/') ? basis + pad : null;
}

/* Een download (Content-Disposition: attachment) kan een WebView op iOS niet
   zelf opslaan. We halen het bestand op met dezelfde cookies als de site
   (sharedCookiesEnabled) en bieden het aan in het deelmenu. Android regelt
   downloads in de WebView zelf. */
async function deelDownload(url) {
  try {
    const map = new Directory(Paths.cache, 'downloads');
    map.create({ idempotent: true, intermediates: true });
    const bestand = await File.createDownloadTask(url, map).downloadAsync();
    if (bestand && (await Sharing.isAvailableAsync())) {
      await Sharing.shareAsync(bestand.uri);
    }
  } catch (e) {
    // Mislukt de download, dan gewoon niets: de site blijft staan.
  }
}

/* Toestemming en token voor meldingen. Geeft wat de site in app-brug.js
   verwacht: status "aan" (met token), "geweigerd", "nog-niet" of
   "niet-beschikbaar" (Expo Go, of nog geen EAS-project). */
async function meldingenStand(vragen) {
  try {
    if (Platform.OS === 'android') {
      await Notifications.setNotificationChannelAsync('standaard', {
        name: 'Meldingen',
        importance: Notifications.AndroidImportance.HIGH,
      });
    }
    let { status } = await Notifications.getPermissionsAsync();
    if (status !== 'granted' && vragen) {
      ({ status } = await Notifications.requestPermissionsAsync());
    }
    if (status === 'denied') return { status: 'geweigerd' };
    if (status !== 'granted') return { status: 'nog-niet' };
    const projectId = Constants.expoConfig?.extra?.eas?.projectId ?? Constants.easConfig?.projectId;
    if (!projectId) return { status: 'niet-beschikbaar' };
    const token = (await Notifications.getExpoPushTokenAsync({ projectId })).data;
    return { status: 'aan', token, platform: Platform.OS };
  } catch (e) {
    return { status: 'niet-beschikbaar' };
  }
}

function GeenVerbinding({ opnieuw }) {
  return (
    <View style={stijl.melding}>
      <Text style={stijl.kop}>Geen verbinding</Text>
      <Text style={stijl.tekst}>De klusapp kon niet laden. Controleer je bereik of wifi en probeer het opnieuw.</Text>
      <Pressable onPress={opnieuw} style={({ pressed }) => [stijl.knop, pressed && { opacity: 0.85 }]} accessibilityRole="button">
        <Text style={stijl.knopTekst}>Opnieuw proberen</Text>
      </Pressable>
    </View>
  );
}

export default function App() {
  return (
    <SafeAreaProvider>
      <Klusapp />
    </SafeAreaProvider>
  );
}

function Klusapp() {
  /* Veilige randen (camera-eiland, statusbalk, thuisbalk). Op iOS geeft de
     WebView ze door aan de site als env(safe-area-inset-*), en die houdt er
     zelf rekening mee. De Android-WebView doet dat niet betrouwbaar; daar
     houdt de app de randen zelf vrij. */
  const randen = useSafeAreaInsets();
  const [voortgang, setVoortgang] = useState(1);
  const [statusStijl, setStatusStijl] = useState('light');
  const [toetsenbord, setToetsenbord] = useState(0); // hoogte boven de onderrand, alleen Android
  const web = useRef(null);
  const kanTerug = useRef(false);
  const [sleutel, setSleutel] = useState(0); // verhogen = WebView helemaal opnieuw laden
  const [basis, setBasis] = useState(null); // null = nog aan het uitzoeken
  const [startUrl, setStartUrl] = useState(null);
  const opTest = basis === TEST_URL && BASIS_URL !== TEST_URL;

  // Opstarten: welke omgeving (testschakelaar), en is de app geopend door
  // op een melding te tikken?
  useEffect(() => {
    (async () => {
      let gekozen = BASIS_URL;
      try {
        if ((await SecureStore.getItemAsync(OMGEVING_SLEUTEL)) === 'test') gekozen = TEST_URL;
      } catch (e) {}
      let eerste = null;
      try {
        const antwoord = await Notifications.getLastNotificationResponseAsync();
        eerste = volledig(gekozen, antwoord?.notification?.request?.content?.data?.url);
      } catch (e) {}
      setBasis(gekozen);
      setStartUrl(eerste ?? gekozen);
    })();
  }, []);

  // Tikken op een melding terwijl de app al draait.
  useEffect(() => {
    if (!basis) return undefined;
    const abonnement = Notifications.addNotificationResponseReceivedListener((antwoord) => {
      const doel = volledig(basis, antwoord?.notification?.request?.content?.data?.url);
      if (doel) web.current?.injectJavaScript(`window.location.href = ${JSON.stringify(doel)}; true;`);
    });
    return () => abonnement.remove();
  }, [basis]);

  /* Android tekent de app achter het toetsenbord door in plaats van hem
     kleiner te maken. Zonder deze ruimte verdwijnt bijvoorbeeld het
     berichtvak van de chat erachter. iOS regelt dit in de WebView zelf. */
  useEffect(() => {
    if (Platform.OS !== 'android') return undefined;
    const open = Keyboard.addListener('keyboardDidShow', (e) => setToetsenbord(e.endCoordinates?.height ?? 0));
    const dicht = Keyboard.addListener('keyboardDidHide', () => setToetsenbord(0));
    return () => { open.remove(); dicht.remove(); };
  }, []);

  // Android: de terugknop gaat eerst terug in de site, pas daarna uit de app.
  useEffect(() => {
    const abonnement = BackHandler.addEventListener('hardwareBackPress', () => {
      if (kanTerug.current && web.current) {
        web.current.goBack();
        return true;
      }
      return false;
    });
    return () => abonnement.remove();
  }, []);

  const wisselOmgeving = useCallback(async (naarTest) => {
    try {
      if (naarTest) await SecureStore.setItemAsync(OMGEVING_SLEUTEL, 'test');
      else await SecureStore.deleteItemAsync(OMGEVING_SLEUTEL);
    } catch (e) {}
    const nieuw = naarTest ? TEST_URL : BASIS_URL;
    setBasis(nieuw);
    setStartUrl(nieuw);
    setSleutel((s) => s + 1);
  }, []);

  const antwoordSite = useCallback((bericht) => {
    const js = `window.dispatchEvent(new CustomEvent("degroenem-app", { detail: ${JSON.stringify(bericht)} })); true;`;
    web.current?.injectJavaScript(js);
  }, []);

  const opBericht = useCallback(async ({ nativeEvent }) => {
    // Alleen berichten van onze eigen site serieus nemen.
    if (!hoortInDeApp(nativeEvent.url || '')) return;
    let bericht;
    try { bericht = JSON.parse(nativeEvent.data); } catch (e) { return; }
    if (bericht.soort === 'meldingen-status' || bericht.soort === 'meldingen-aanzetten') {
      const stand = await meldingenStand(bericht.soort === 'meldingen-aanzetten');
      antwoordSite({ soort: 'meldingen', ...stand });
    } else if (bericht.soort === 'statusbalk') {
      // Licht inlogscherm (HandigerAI) → donkere klok; daarna weer licht.
      setStatusStijl(bericht.stijl === 'dark' ? 'dark' : 'light');
    } else if (bericht.soort === 'voel') {
      /* Haptics, zoals in een gewone app: een tikje bij het wisselen van
         tabblad, een bevestiging als iets is opgeslagen, een waarschuwing
         bij een fout. De site zegt wanneer (app-brug.js). */
      if (bericht.wat === 'tik') Haptics.selectionAsync().catch(() => {});
      else if (bericht.wat === 'gelukt') Haptics.notificationAsync(Haptics.NotificationFeedbackType.Success).catch(() => {});
      else if (bericht.wat === 'fout') Haptics.notificationAsync(Haptics.NotificationFeedbackType.Error).catch(() => {});
    } else if (bericht.soort === 'omgeving-wisselen' && BASIS_URL !== TEST_URL && !opTest) {
      wisselOmgeving(true);
    }
  }, [antwoordSite, wisselOmgeving, opTest]);

  const magLaden = useCallback((verzoek) => {
    const { url } = verzoek;
    if (url.startsWith('about:') || url.startsWith('data:') || url.startsWith('blob:')) return true;
    // iframes binnen de site (iOS geeft isTopFrame mee) laten we gewoon laden
    if (verzoek.isTopFrame === false) return true;
    if (hoortInDeApp(url)) return true;
    openBuiten(url); // andere sites, tel:, mailto:, WhatsApp
    return false;
  }, []);

  const nieuwVenster = useCallback(({ nativeEvent }) => {
    const url = nativeEvent.targetUrl;
    if (!url) return;
    if (hoortInDeApp(url) && isBestand(url) && Platform.OS === 'ios') {
      deelDownload(url);
    } else if (hoortInDeApp(url)) {
      web.current?.injectJavaScript(`window.location.href = ${JSON.stringify(url)}; true;`);
    } else {
      openBuiten(url);
    }
  }, []);

  if (!startUrl) {
    return (
      <View style={stijl.laden}>
        <StatusBar style="light" />
        <ActivityIndicator color={GROEN} size="large" />
      </View>
    );
  }

  /* Ruimte die de app zelf vrijhoudt. Met de testbalk staat die bovenin, in
     de statusbalk; de WebView begint eronder en krijgt dan van iOS geen
     bovenrand meer door, zodat de site niet dubbel inspringt. Op Android
     houdt de app boven- en onderrand altijd zelf vrij. */
  const android = Platform.OS === 'android';
  const ruimteBoven = opTest ? 0 : android ? randen.top : 0;
  const ruimteOnder = android ? randen.bottom + toetsenbord : 0;
  // De laadbalk loopt net onder de statusbalk, waar de pagina begint.
  const laadbalkBoven = opTest || android ? 0 : randen.top;

  return (
    <View style={stijl.scherm}>
      <StatusBar style={opTest ? 'dark' : statusStijl} />
      {opTest && (
        <Pressable
          onPress={() => wisselOmgeving(false)}
          style={({ pressed }) => [stijl.testbalk, { paddingTop: randen.top + 4 }, pressed && { opacity: 0.85 }]}
          accessibilityRole="button"
          accessibilityLabel="Testomgeving. Tik om terug te gaan naar de gewone omgeving."
        >
          <Text style={stijl.testbalkTekst} numberOfLines={1}>Testomgeving · tik om terug te gaan</Text>
        </Pressable>
      )}
      <View style={[stijl.web, { paddingTop: ruimteBoven, paddingBottom: ruimteOnder }]}>
      <WebView
        key={sleutel}
        ref={web}
        source={{ uri: startUrl }}
        style={stijl.web}
        containerStyle={stijl.web}
        applicationNameForUserAgent="DeGroeneMApp/1"
        originWhitelist={['*']}
        onShouldStartLoadWithRequest={magLaden}
        onOpenWindow={nieuwVenster}
        onMessage={opBericht}
        setSupportMultipleWindows={false}
        onNavigationStateChange={(staat) => { kanTerug.current = staat.canGoBack; }}
        allowsBackForwardNavigationGestures
        // Geen website-gedrag: geen voorbeeldvenster bij lang indrukken van een
        // link (iOS) en geen zoomknoppen of knijpzoom (Android). Zie ook de
        // viewport en html.in-app op de site.
        allowsLinkPreview={false}
        setBuiltInZoomControls={false}
        setDisplayZoomControls={false}
        sharedCookiesEnabled
        onFileDownload={({ nativeEvent }) => deelDownload(nativeEvent.downloadUrl)}
        allowsInlineMediaPlayback
        mediaCapturePermissionGrantType="grantIfSameHostElsePrompt"
        contentInsetAdjustmentBehavior="never"
        // iOS: verend scrollen zoals elke app, en omlaag trekken om te
        // verversen met een witte draaier op de donkere achtergrond.
        bounces
        pullToRefreshEnabled
        refreshControlLightMode
        overScrollMode="never"
        startInLoadingState
        renderLoading={() => (
          <View style={stijl.laden}><ActivityIndicator color={GROEN} size="large" /></View>
        )}
        renderError={() => <GeenVerbinding opnieuw={() => setSleutel((s) => s + 1)} />}
        onLoadProgress={({ nativeEvent }) => setVoortgang(nativeEvent.progress)}
        // Geen Safari-balk (‹ › Gereed) boven het toetsenbord.
        hideKeyboardAccessoryView
        keyboardDisplayRequiresUserAction={false}
      />
      {voortgang < 1 && (
        <View
          pointerEvents="none"
          style={[stijl.laadbalk, { top: laadbalkBoven + ruimteBoven, width: `${Math.max(8, voortgang * 100)}%` }]}
        />
      )}
      </View>
    </View>
  );
}

const stijl = StyleSheet.create({
  scherm: { flex: 1, backgroundColor: KLEUR },
  web: { flex: 1, backgroundColor: KLEUR },
  laden: { ...StyleSheet.absoluteFillObject, backgroundColor: KLEUR, alignItems: 'center', justifyContent: 'center' },
  melding: { ...StyleSheet.absoluteFillObject, backgroundColor: KLEUR, alignItems: 'center', justifyContent: 'center', padding: 32 },
  kop: { color: '#FFFFFF', fontSize: 24, fontWeight: '600', marginBottom: 10, fontStyle: 'italic' },
  tekst: { color: 'rgba(255,255,255,0.7)', fontSize: 16, lineHeight: 23, textAlign: 'center', marginBottom: 28, maxWidth: 320 },
  knop: { backgroundColor: GROEN, borderRadius: 999, paddingVertical: 14, paddingHorizontal: 28, minHeight: 50, justifyContent: 'center' },
  knopTekst: { color: '#1A1A18', fontSize: 15, fontWeight: '600' },
  testbalk: { backgroundColor: '#E07B5F', paddingBottom: 8, paddingHorizontal: 16, alignItems: 'center' },
  testbalkTekst: { color: '#1A1A18', fontSize: 13, fontWeight: '600' },
  laadbalk: { position: 'absolute', left: 0, height: 2, backgroundColor: GROEN, borderTopRightRadius: 2, borderBottomRightRadius: 2 },
});
