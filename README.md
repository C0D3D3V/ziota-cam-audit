# Sicherheitsanalyse: X5 Mini-Kamera 1080P (App "Z-IOT CAM")

Technischer Prüfbericht zu einer handelsüblichen WLAN-Minikamera. Untersucht wurden das
lokale Protokoll, die Einrichtung über die Hersteller-App, die Cloud-Anbindung und das
Datenverhalten des Geräts. Die vollständige Protokollzerlegung steht in
[docs/protocol.md](docs/protocol.md).

## 1. Zusammenfassung

Die Kamera überträgt Steuerung und Video auf allen untersuchten Wegen im Klartext, ohne
TLS und ohne erkennbare Nutzlast-Verschlüsselung. Sie meldet sich unmittelbar nach dem
WLAN-Beitritt an Servern des Herstellers in China an. Die Cloud-Dienste lassen sich ohne
die App vollständig nachbilden: Kontoanlage, Anmeldung, Gerätebindung und Live-Abruf
funktionieren mit frei verfügbaren Werkzeugen.

Das einzige wirksame Geheimnis des Geräts ist seine Geräte-ID (uid). Sie steht im
Klartext im Funkverkehr und auf dem Gerät und genügt bereits, um eine noch nicht
gebundene Kamera an ein beliebiges Konto zu binden. Schwerer noch: eine bereits an ein
anderes Konto gebundene, aktiv genutzte Kamera lässt sich allein mit der uid über
`add-ipc` mit `force` übernehmen, der bisherige Besitzer wird dabei verdrängt.

Trotz der Produktbezeichnung "1080P" liefert der Live-Stream auf allen beobachteten
Wegen 640x480.

Die wichtigsten Befunde:

| ID | Befund | Schweregrad |
|---|---|---|
| F-10 | Übernahme einer bereits gebundenen Kamera allein mit der Geräte-ID | Kritisch |
| F-01 | Durchgängig unverschlüsselte Kommunikation | Hoch |
| F-02 | Offener Hotspot, Video ohne Passwort | Hoch |
| F-03 | WLAN-Zugangsdaten im Klartext über offenen Funk übertragen | Hoch |
| F-04 | Gerätebindung allein mit der Geräte-ID (Übernahme fremder Kameras) | Hoch |
| F-05 | Datenabfluss an Server in China ohne Nutzerzustimmung | Mittel |
| F-06 | Kontoanlage ohne E-Mail-Bestätigung | Mittel |
| F-07 | Gast-Token ohne Passwort als gültiger Bearer-Token | Mittel |
| F-08 | Geräte-ID als alleiniges Geheimnis, im Klartext einsehbar | Mittel |
| F-09 | Produktangabe "1080P" vom Live-Stream nicht gedeckt | Informativ |

## 2. Umfang und Zielsetzung

Geprüft wurde ein einzelnes, dem Prüfer gehörendes Exemplar der "X5 Mini-Kamera 1080P".
Ziel war festzustellen, ob sich die Kamera ohne die Hersteller-App betreiben und in ein
eigenes Netz einbinden lässt, und das dabei verwendete Protokoll sowie das
Datenschutz- und Sicherheitsverhalten zu bewerten.

Nicht im Umfang: Angriffe gegen fremde Geräte, Dienste Dritter oder die Server-Infrastruktur
des Herstellers über das zur Befundbestätigung nötige Maß hinaus. Die Hardware-Ebene
(UART, Firmware-Dump) wurde nicht untersucht und ist als offener Punkt vermerkt.

**Rechtlicher Hinweis.** Die beschriebenen Verfahren und Werkzeuge sind ausschließlich
für die eigene Kamera bestimmt. Der offene Hotspot und das passwortlose Video bedeuten,
dass jede Person in Funkreichweite mitsehen und das übertragene WLAN-Passwort mitlesen kann.

## 3. Prüfgegenstand

| | |
|---|---|
| Produkt | "X5 Mini-Kamera 1080P" |
| App | Z-IOT CAM, Paket `com.flu.flutter_wifi_camera`, Version 1.13.0 |
| App-Prüfsumme (SHA-256) | `79d7b76e6810769f81c0ecdfee742a800308816deb2e09adaa6da2aac7f53312` |
| Firmware | `TXW817_A_V1.0.11.84` |
| Hersteller-Server | `sig.gps555.net:8882`, `ipc.gps555.net`, `stun.gps555.net` (Alibaba Cloud, China) |

Die App wurde über den QR-Code der beiliegenden Anleitung von
`https://web.gps555.net/mobile/download/` bezogen. Die in der App hinterlegten BLE-UUIDs
stimmen mit denen der Kamera überein, das Gerät gehört also zu dieser App.

## 4. Schweregradskala

| Stufe | Bedeutung |
|---|---|
| Kritisch | Vollständige Übernahme oder Kompromittierung des Geräts ohne nennenswerte Vorbedingungen |
| Hoch | Vertraulichkeit oder Kontrolle über das Gerät unmittelbar gefährdet, geringer Aufwand |
| Mittel | Ausnutzbar unter zusätzlichen Bedingungen oder mit begrenzter Wirkung |
| Niedrig | Geringe praktische Auswirkung |
| Informativ | Kein Sicherheitsmangel im engeren Sinn, aber für die Bewertung relevant |

## 5. Befunde im Detail

### F-10 Übernahme einer bereits gebundenen Kamera allein mit der Geräte-ID (Kritisch)

`POST /v1/family/add-ipc` mit `{uid, force:true}` bindet eine Kamera auch dann an ein
fremdes Konto, wenn sie bereits an ein anderes Konto gebunden ist. Ohne `force` lehnt der
Server mit `code 500, "device already bound"` ab; mit `force:true` antwortet er `code 200,
"OK"` und überträgt das Gerät an das anfragende Konto. Ein Nachweis des Besitzes wird nicht
verlangt, es genügt die Kenntnis der uid.

**Auswirkung.** Wer die uid kennt, übernimmt eine fremde, aktiv genutzte Kamera
vollständig: Der bisherige Besitzer wird aus der Bindung verdrängt, das Angreiferkonto
erhält den Live-Stream über die Cloud. Da die uid im Klartext im Funkverkehr und auf dem
Gerät steht (F-08), ist die einzige Hürde ihre Kenntnis. Dies ist die Eskalation von F-04
von einer noch nicht gebundenen auf eine bereits gebundene Kamera.

**Nachweis.** Mit einem frisch angelegten Konto ohne jede Vorbeziehung zum Gerät:
`tools/account.py bind <uid> --force` liefert ohne `force` die Antwort
`500 "device already bound"`, mit `force:true` die Antwort `200 "OK"`. Anschließend
lieferte `tools/stream.py <uid>` über dasselbe Angreiferkonto das Live-Bild.

**Empfehlung.** `force` nur dem bereits gebundenen Konto oder nach einem Besitznachweis am
Gerät erlauben. Die Übernahme eines gebundenen Geräts ohne vorherige Entbindung
grundsätzlich verweigern und den bisherigen Besitzer über eine Neubindung benachrichtigen.

### F-01 Durchgängig unverschlüsselte Kommunikation (Hoch)

Steuerung und Video laufen auf allen untersuchten Kanälen im Klartext.

- Lokales Video: RTSP auf Port 7070, unverschlüsseltes MJPEG, ohne Passwort.
- Cloud-API: `http://ipc.gps555.net/api`, reines HTTP ohne TLS.
- Signalisierung Kamera zu Server (TCP 8882): eigenes Rahmenformat, Geräte-ID und
  Firmware im Klartext.
- P2P-Lochstanzen: die ASCII-Texte `App send hello` und `msg from firmware`, ohne
  Authentisierung.
- STUN: Standardprotokoll im Klartext.

**Auswirkung.** Wer den Funkverkehr oder einen Netzknoten auf dem Weg einsehen kann,
liest Geräte-ID, Firmware, Server-Adressen und das Videobild mit.

**Nachweis.** Mitschnitte mit `tcpdump`/`tshark`, lokale Wiedergabe mit `ffmpeg`, siehe
[docs/protocol.md](docs/protocol.md).

**Empfehlung.** TLS für API und Signalisierung, authentisierte und verschlüsselte
Medienübertragung (z. B. SRTP), Passwortschutz für den lokalen RTSP-Server.

### F-02 Offener Hotspot, Video ohne Passwort (Hoch)

Der Einrichtungs-Hotspot `ZIOTA_<id>` ist offen (2,4 GHz, keine Verschlüsselung). Der
lokale RTSP-Stream unter `rtsp://192.168.1.1:7070/webcam` ist ohne Passwort abrufbar.

**Auswirkung.** Jede Person in Funkreichweite kann sich verbinden und das Live-Bild ansehen.

**Empfehlung.** Gesicherter Einrichtungsmodus, Zugangsschutz für den lokalen Stream.

### F-03 WLAN-Zugangsdaten im Klartext über offenen Funk übertragen (Hoch)

Bei der Einrichtung sendet die App SSID und WLAN-Passwort als Klartext-Nutzlast über den
offenen Hotspot an die Kamera (TCP 8266 oder BLE), siehe Paketformat in
[docs/protocol.md](docs/protocol.md).

**Auswirkung.** Das Passwort des Heim-WLANs kann während der Einrichtung mitgelesen werden.

**Empfehlung.** Übertragung der Zugangsdaten nur über einen verschlüsselten Kanal.

### F-04 Gerätebindung allein mit der Geräte-ID (Hoch)

Ein Konto lässt sich ohne E-Mail-Bestätigung anlegen und anschließend mit nur der
Geräte-ID über `POST /v1/family/add-ipc` an die Kamera binden. Für ein bereits
provisioniertes, noch nicht gebundenes Gerät genügt die uid.

**Auswirkung.** Wer die uid einer fremden, noch nicht gebundenen Kamera kennt, kann sie
an das eigene Konto binden. Die uid steht im Klartext im Funkverkehr und auf dem Gerät
(siehe F-08). Eine bereits gebundene Kamera lässt sich zudem per `force` übernehmen
(siehe F-10).

**Nachweis.** Nachgebildet mit `tools/account.py` (register, login, bind).

**Empfehlung.** Bindung an einen Nachweis des physischen Besitzes koppeln (z. B.
Einmalcode am Gerät), Bindung bereits gebundener Geräte ohne Entbindung verweigern.

### F-05 Datenabfluss an Server in China ohne Nutzerzustimmung (Mittel)

Unmittelbar nach dem WLAN-Beitritt fragt die Kamera per DNS den eingetragenen Server ab
und verbindet sich mit `sig.gps555.net:8882`. Die Server liegen in der Alibaba Cloud und
sind in China registriert (beobachtete IPs: `47.97.71.82`, `47.110.77.193`). In rund drei
Minuten sprach die Kamera kein anderes Ziel an.

**Auswirkung.** Geräte-ID, Firmware und Statusdaten werden ohne gesonderte Zustimmung an
Dritte in einem Drittland übertragen.

**Empfehlung.** Transparenz über die Gegenstellen, Möglichkeit, einen eigenen
Signalisierungsserver einzutragen (siehe offener Punkt).

### F-06 Kontoanlage ohne E-Mail-Bestätigung (Mittel)

`POST /v1/sys-user/register` legt ein Konto ohne Bestätigung der angegebenen E-Mail an.
Das Passwort wird im Klartext gesendet und serverseitig als MD5 gespeichert.

**Auswirkung.** Keine Prüfung, ob der Anmelder die E-Mail-Adresse kontrolliert; MD5 ist
als Passwort-Hash nicht mehr angemessen.

**Empfehlung.** E-Mail-Bestätigung, Passwortübertragung nur über TLS, moderner
Passwort-Hash (z. B. bcrypt/argon2).

### F-07 Gast-Token ohne Passwort als gültiger Bearer-Token (Mittel)

`POST /v1/sys-user/register-guest` liefert mit leerem Body einen Namen `guest_<zeit>`, der
ohne Passwort direkt als `Authorization: Bearer` dient. Damit ist `GET
/v1/ipc/send-stun-addr` aufrufbar, also der Server anweisbar, die Kamera zu einer frei
gewählten Adresse senden zu lassen.

**Empfehlung.** Auch für Vorab-Funktionen eine belastbare Authentisierung und Bindung an
das betroffene Gerät verlangen.

### F-08 Geräte-ID als alleiniges Geheimnis (Mittel)

Die uid ist faktisch das einzige Geheimnis des Geräts und genügt für zahlreiche
Server-Abfragen. Sie steht im Klartext im Funkverkehr (Hotspot-Name, BLE-Name,
Signalisierung) und auf dem Gerät.

**Empfehlung.** Sicherheitsrelevante Operationen nicht allein von der Kenntnis der uid
abhängig machen.

### F-09 Produktangabe "1080P" vom Live-Stream nicht gedeckt (Informativ)

Der Live-Stream ist auf allen beobachteten Wegen (lokales RTSP, P2P-Push) 640x480. Der
`definition`-Befehl (FHD/HD/SD) wird lokal und über die Cloud angenommen, ändert die
Auflösung aber nicht. Ein 1080p-Live-Stream wurde nicht erreicht; "1080P" bezieht sich
vermutlich auf Marketing oder auf Standfotos.

## 6. Ergebnistabelle (Prüfpunkte)

| Prüfpunkt | Ergebnis |
|---|---|
| Video und Ton ohne App über den Hotspot | funktioniert |
| Protokoll der WLAN-Einrichtung | aus der App zerlegt |
| WLAN-Einrichtung mit `wifi_setup.py` | funktioniert |
| Verbindung zum Hersteller | bestätigt: sofortiger Kontakt zu `sig.gps555.net:8882` (China) |
| Video im eigenen WLAN bei gesperrtem Internet | nicht möglich, Port 7070 dort geschlossen |
| Cloud-API ohne App nachgebaut | ja: Gast-Token und `send-stun-addr` funktionieren |
| Kamera sendet an frei gewählte Adresse | ja, nachgewiesen mit `app_client.py` |
| Verschlüsselung | keine auf allen Kanälen (HTTP-API, Steuerung, STUN, P2P, lokales RTSP) |
| Live-Abruf über die Cloud komplett ohne App | funktioniert und läuft durchgehend: Konto binden, `send-stun-addr` (Adresse registrieren) vor `notify-live-event` start, dann keepAlive, Kamera schiebt RTP/MJPEG 640x480 |
| Relay-Weg über China-Server | funktioniert: `notify-live-event` Event `relay`, Video als Klartext-RTP vom Relay-Server |
| Auflösung | 640x480 auf allen Wegen; `definition` ändert sie nicht; 1080p nicht erreicht |
| Konto ohne App anlegen | ja, ohne E-Mail-Bestätigung (`tools/account.py`) |
| Kamera ohne App binden | ja, nur mit der Geräte-ID über `/v1/family/add-ipc` |
| Bereits gebundene Kamera übernehmen | ja, per `add-ipc` mit `force:true`, nur mit der Geräte-ID, Besitzer wird verdrängt |

## 7. Methodik

1. **Gerät eingrenzen.** WLAN und Bluetooth vor und nach dem Einschalten gescannt;
   Gegenprobe durch Trennen der Stromversorgung.
2. **Verbinden und scannen.** Mit dem offenen Hotspot verbunden. Offen sind nur TCP 7070
   und 8266. Parallele nmap-Scans führten zu unbemerkten WLAN-Abbrüchen und ungültigen
   Ergebnissen; daher eigener Scanner `portscan.py` mit etwa 120 Ports pro Sekunde und
   Verbindungsprüfung.
3. **Video.** Port 7070 per RTSP abgefragt. Der Pfad `/webcam` stammt als Hinweis aus
   einem [Elektroda-Thread](https://www.elektroda.com/rtvforum/topic4033757-150.html) zu
   einer ähnlichen Kamera.
4. **Bluetooth.** BlueZ zeigte keine Dienste an, die direkte Abfrage über ATT schon.
5. **App beschaffen.** Bezug über den QR-Code der Anleitung, Prüfung von Version 1.13.0
   (SHA-256 oben).
6. **App zerlegen.** Die Logik liegt in `libapp.so` (Dart 3.10.8); `jadx` hilft dort
   nicht. `decompile_app.sh` erzeugt mit blutter lesbaren Assembler mit Funktionsnamen.
7. **Protokoll lesen.** Maßgeblich `custom_ble_protocol_packet.dart`
   (`combineRequestPackage`, `_handleApRequest`) und `device_add_controller.dart`
   (`_stepOnGetDeviceUID`).
8. **Einrichten und mitschneiden.** Test-WLAN mit `lab_ap.sh` gestartet, Kamera mit
   `wifi_setup.py ziota-lab --server sig.gps555.net:8882 --send` eingebucht, Mitschnitt mit
   `traffic_summary.sh` ausgewertet. Ergebnis: sofortiger Kontakt nach China.
9. **Cloud nachbilden.** Gast-Token geholt, `send-stun-addr` aufgerufen und mit
   `app_client.py` die Kamera zu einer frei gewählten Adresse senden lassen. Lochstanzen
   funktioniert, der Videoabruf über P2P zunächst nicht.
10. **Auflösung.** Steuerprotokoll und `definition`-Befehl aus der App gelesen,
    FHD-Paket an die Kamera gesendet. Der lokale 7070-Stream blieb 640x480.

## 8. Testumgebung und Werkzeuge

Benötigt wird Linux mit Python, ffmpeg und einer WLAN-Karte; eine zweite WLAN-Karte ist
praktisch (hier: Alfa mit AR9271). Alle Skripte liegen in `tools/`. Zugangsdaten und Token
landen in `captures/` (gitignoriert).

| Datei | Zweck |
|---|---|
| `tools/wifi_setup.py` | WLAN-Daten an die Kamera senden |
| `tools/lab_ap.sh` | Test-WLAN mit Mitschnitt, Internet gesperrt oder mit `--internet` erlaubt |
| `tools/traffic_summary.sh` | Mitschnitt auswerten: DNS, Verbindungen, Datenmenge je Gegenstelle |
| `tools/app_client.py` | Cloud-API der App nachspielen: Gast-Token, `send-stun-addr`, Lochstanzen zur Kamera |
| `tools/account.py` | Konten anlegen, anmelden, Kamera binden (mehrere Konten, `bind --force`) |
| `tools/stream.py` | Live-Video über die Cloud ziehen und ein Bild speichern (ohne App) |
| `tools/devices.py` | am Konto gebundene Kameras auflisten (uid, Status, Firmware, Akku, SD) |
| `tools/sigserver.py` | lokaler Signalisierungsserver (TCP 8882 + STUN + Media-Relay): Kamera ohne Hersteller-Cloud streamen |
| `tools/restart.py` | Kamera per Cloud neu starten (send-cmd restart), z.B. für Reconnect auf den lokalen Server |
| `tools/portscan.py` | alle TCP-Ports scannen, erkennt WLAN-Abbrüche und wiederholt betroffene Blöcke |
| `tools/ble_gatt_read.py` | Bluetooth-Dienste auslesen, ohne zu schreiben |
| `tools/decompile_app.sh` | Flutter-App mit blutter in Docker dekompilieren |
| `tests/test_wifi_setup.py` | Tests ohne Kamera: `python3 -m unittest discover tests` |

| Programm | Wofür |
|---|---|
| NetworkManager (`nmcli`), `iw` | WLANs scannen, mit dem Hotspot verbinden, Verbindung überwachen |
| BlueZ (`bluetoothctl`) | Bluetooth-Geräte und Werbedaten finden |
| `nmap` | erste Portscans |
| ffmpeg (`ffplay`, `ffprobe`) | Videostream prüfen und ansehen |
| poppler (`pdftoppm`), OpenCV | QR-Codes aus der Anleitung lesen |
| `curl`, `unzip`, `strings` | App laden, entpacken und nach Textkonstanten durchsuchen |
| Docker, [blutter](https://github.com/worawit/blutter) | Flutter-App dekompilieren |
| `tcpdump`, `tshark` | Netzwerkverkehr der Kamera mitschneiden und auswerten |
| `nft`, `dnsmasq` | Internetsperre und DHCP/DNS für das Test-WLAN |
| Python 3.10+ | eigene Skripte |

## 9. Reproduktion der Befunde

### 9.1 Lokales Video über den Hotspot (F-01, F-02)

1. Kamera einschalten (Taste 3 Sekunden) und mit dem Hotspot `ZIOTA_...` verbinden.
   `never-default` lässt das Internet auf der anderen Netzwerkkarte:

       nmcli connection add type wifi con-name ziota-cam ifname <WLAN-Karte> ssid <ZIOTA_...> \
         connection.autoconnect no ipv4.never-default yes ipv4.ignore-auto-dns yes
       nmcli connection up ziota-cam

2. Video ansehen:

       ffplay -rtsp_transport udp -fflags nobuffer -flags low_delay rtsp://192.168.1.1:7070/webcam

### 9.2 WLAN-Einrichtung mitlesen (F-03)

3. WLAN-Paket ansehen, ohne etwas zu senden:

       tools/wifi_setup.py <SSID>

4. WLAN-Daten senden, das Passwort wird abgefragt:

       tools/wifi_setup.py <SSID> --send

`wifi_setup.py` trägt als Server standardmäßig `127.0.0.1:8882` statt des Herstellerservers
ein. Ob die Kamera das akzeptiert, ist nicht getestet. Den Originalserver setzt
`--server sig.gps555.net:8882`.

Zurücksetzen laut Anleitung: Taste im Betrieb 5 Sekunden drücken, bis die LED erst
schnell und dann langsam blinkt.

### 9.3 Live-Abruf über die Cloud ohne App (F-04 bis F-07)

Voraussetzung: Linux, Python, ffmpeg, eine WLAN-Karte und das Lab-Skript, damit die
Kamera in einem WLAN mit Internet hängt und ihr Verkehr sichtbar wird.

Neue, noch nicht eingerichtete Kamera:

1. Kamera einschalten, mit dem Hotspot `ZIOTA_<id>` verbinden.
2. Geräte-ID ablesen (steht im Hotspot-Namen und im Bluetooth-Namen).
3. Kamera in ein WLAN mit Internet schicken und den Herstellerserver setzen:

       tools/wifi_setup.py ziota-lab --server sig.gps555.net:8882 --send

4. Lab mit Internet starten, damit die Kamera beitritt und mitgeschnitten wird:

       sudo tools/lab_ap.sh <WLAN-Karte> --internet

5. Konto anlegen und anmelden (einmalig, ohne App, ohne E-Mail-Bestätigung):

       tools/account.py register <wegwerf-email> <passwort>
       tools/account.py login

6. Kamera an das Konto binden (nur die Geräte-ID nötig):

       tools/account.py bind <geräte-id>

7. Live ansehen:

       tools/stream.py <geräte-id>

Bereits gebundene Kamera (Konto, Bindung und Kamera-WLAN bestehen, `captures/account.json`
vorhanden):

1. Lab mit Internet starten, falls nicht aktiv: `sudo tools/lab_ap.sh <WLAN-Karte> --internet`
2. Token auffrischen: `tools/account.py login`
3. Ansehen: `tools/stream.py <geräte-id>`

`stream.py` registriert erst die eigene Adresse (`send-stun-addr`, plus `stun-addr`-Abruf)
und löst dann den Start aus; dadurch schiebt die Kamera durchgehend statt in Bursts (das
behebt den früheren harten Lag). Die Session wird mit keepAlive (alle 5 s) sowie den
UDP-Keepalives `App send hello` (1 s) und `App send heart for stun` (4 s) gehalten.

Weitere Optionen von `stream.py`: `--snapshot bild.jpg` (ein Standbild statt Player),
`--player mpv`, `--no-audio`, `--definition FHD|HD|SD` (wird angenommen, ändert aber die
Auflösung nicht), `--local-ip`/`--cam-ip` (falls andere Adressen). `--rearm N` (Standard
aus) sendet bei längerem Stocken erneut start als Fallback; `--hello-interval`,
`--heart-interval`, `--keepalive-interval`, `--no-heart` stellen die Keepalives. Der Stream
ist RTP/MJPEG mit PCMU-Ton, 640x480, unverschlüsselt.

Gebundene Kameras am Konto auflisten (Status, Firmware, Akku, SD): `tools/devices.py`
(`-a <alias>` für ein anderes Konto, `--json` für die rohe Liste).

## 10. Offene Punkte

- Sendet die Kamera Video an den Hersteller, wenn niemand zuschaut? Bisher nicht beobachtet.
- Gibt es überhaupt einen 1080p-Live-Stream, oder nur 640x480? Der Hardware-Weg
  (UART/Firmware) könnte das klären.

Bereits geklärt: Der lokale RTSP-Stream (7070) ist nur im AP-Modus offen, im eigenen WLAN
nicht. Der Video-Start läuft über `notify-live-event` (eventType start), nicht über
`send-cmd`. Der Live-Stream ist 640x480 auf allen Wegen. Der durchgehende Abruf verlangt
die richtige Reihenfolge: erst `send-stun-addr` (Adresse registrieren), dann
`notify-live-event` start, sonst nur kurze Bursts. Der Relay-Weg (eventType `relay`)
funktioniert und liefert das Video ebenfalls als Klartext-RTP/MJPEG. Der
Signalisierungsserver lässt sich **vollständig lokal ersetzen** (`tools/sigserver.py` plus
`lab_ap.sh --sigserver`): Die Kamera streamt dann durchgehend RTP/MJPEG ohne jede
China-Verbindung, Signalisierung und STUN laufen lokal. Details in `docs/protocol.md`.

## 11. Verwandte Arbeiten

- [Gia90/X5-mini-camera_augentix-HC1703_reverse](https://github.com/Gia90/X5-mini-camera_augentix-HC1703_reverse)
  zerlegt eine baugleich aussehende "X5" Mini-Kamera auf Hardware-Ebene. Wichtig: dort
  sitzt ein **Augentix HC1703**, das hier untersuchte Gerät meldet Firmware **TXW817**,
  also eine andere Variante. Das Repo dokumentiert U-Boot (2016.03), das Firmware-Update
  über SD-Karte (Datei `xyx.upgrade.bin`, Header-Magic `27 05 19 56`, `xyx.config` mit
  `force_update=1` überspringt die Versionsprüfung) und das Flash-Layout. Nichts zu App,
  Stream, RTSP, Cloud oder Protokoll. Für die Netz- und App-Analyse also nicht direkt
  nutzbar, aber es zeigt den offenen **Hardware-Weg**: über UART-Bootlog oder einen
  Firmware-Dump an einen Root-Zugang kommen und so den echten Haupt-Stream samt 1080p
  direkt auslesen, unabhängig von App und Cloud. Das setzt voraus, die Kamera zu öffnen,
  und ein fehlerhaftes SD-Update kann das Gerät unbrauchbar machen.
