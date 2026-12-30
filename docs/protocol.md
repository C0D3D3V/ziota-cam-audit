# Technischer Anhang: Protokollanalyse

Dieser Anhang dokumentiert das untersuchte Protokoll im Detail und belegt die Befunde aus
[../README.md](../README.md).

Legende: **gemessen** = an der Kamera beobachtet, **aus der App** = im dekompilierten Code
von Z-IOT CAM 1.13.0 gelesen, an der Kamera noch nicht getestet.

## Kernbefund: keine Verschlüsselung (F-01)

Auf allen Wegen laufen Steuerung und Video im Klartext, ohne TLS und ohne erkennbare
Nutzlast-Verschlüsselung:

- Lokales Video: RTSP auf Port 7070, unverschlüsseltes MJPEG. Mit `ffmpeg` direkt lesbar,
  ohne Passwort.
- Cloud-API: `http://ipc.gps555.net/api`, reines HTTP. Als Anmeldung genügt ein Gast-Name
  ohne Passwort, der direkt als Bearer-Token dient.
- Signalisierung Kamera zu Server (TCP 8882): eigenes Rahmenformat, Geräte-ID und Firmware
  im Klartext.
- Lochstanzen (P2P): die ASCII-Texte `App send hello` und `msg from firmware`, ohne
  Authentisierung.
- STUN: Standardprotokoll im Klartext.

Praktische Folge: Wer den Funkverkehr oder einen Netzknoten sieht, kann Geräte-ID,
Firmware, Adressen und das Video mitlesen. Die Geräte-ID ist faktisch das einzige
Geheimnis und reicht für viele Server-Abfragen bereits aus (siehe F-08).

## Netzwerk (gemessen)

| | |
|---|---|
| Hotspot | `ZIOTA_<Nummer>`, offen, 2,4 GHz |
| IP der Kamera | `192.168.1.1`, Clients per DHCP ab `192.168.1.100` |
| TCP 7070 | RTSP, ohne Passwort |
| TCP 8266 | Steuerung, sendet von sich aus nichts |
| andere TCP-Ports | alle geschlossen (1 bis 65535 geprüft) |

UDP wurde nur stichprobenartig geprüft. Port 53 und 67 antworteten nicht eindeutig, die
übrigen geprüften Ports waren geschlossen.

## Video (gemessen)

- `rtsp://192.168.1.1:7070/webcam` und `/webcam2`
- MJPEG 640x480, Ton PCMU 8 kHz mono
- Nur RTP über UDP. Über TCP antwortet die Kamera mit `461 Unsupported Transport`.

## Bluetooth LE (gemessen)

- Gerätename wie der Hotspot, Werbedaten mit Service `a201`
- Dienst `36000001-0001-0002-0003-010203040506`
- `36000002-...`: write, write-no-resp
- `36000003-...`: read, notify

Laut App-Code geht über diesen Dienst dasselbe WLAN-Paket wie über TCP 8266, aufgeteilt in
Teilstücke.

## Paketformat auf TCP 8266 (aus der App, WLAN-Befehl an der Kamera bestätigt)

Alle Zahlen sind Big Endian.

| Offset | Länge | Inhalt |
|---|---|---|
| 0 | 2 | `86 86` |
| 2 | 2 | n + 5 |
| 4 | 2 | Sequenznummer, beginnt bei 1 |
| 6 | 2 | n, Länge der Nutzdaten |
| 8 | n | Nutzdaten, beginnen mit `00 <Befehl>` |
| 8 + n | 1 | XOR über alle Bytes davor |
| 9 + n | 1 | `0D` |

### Nutzdaten für WLAN (Befehl 1) [belegt F-03]

    00 01
    <Länge 1 Byte> <SSID UTF-8>
    <Länge 1 Byte> <Passwort UTF-8>
    <Länge 1 Byte> <Signalisierungsserver host:port>
    <Zeitzone 2 Byte, Minuten zu UTC, negative Werte + 0x8000>

SSID und WLAN-Passwort werden also im Klartext über den offenen Hotspot übertragen. Die
App trägt als Server standardmäßig `sig.gps555.net:8882` ein. Nur bei Geräten mit der
Platzhalter-ID `FFFFFFFFFFFF` hängt sie noch einen 4 Byte langen Registrierungscode an.

Antwort der Kamera (gemessen), gleicher Rahmen mit Sequenznummer 0:

    80 01                  Antwort auf Befehl 1
    00                     Status, vermutlich 0 = OK
    <Länge 1 Byte> <Geräte-ID ASCII>

## Verhalten im eigenen WLAN (gemessen, Internet gesperrt) [belegt F-05]

- Die Kamera holt sich per DHCP eine Adresse und fragt etwa 3 Sekunden später per DNS nach
  dem eingetragenen Server.
- Danach verbindet sie sich per TCP mit diesem Server (`sig.gps555.net:8882`, Alibaba
  Cloud, registriert in China). Andere Ziele hat sie in knapp 3 Minuten nicht angesprochen.
- Ist der Server nicht erreichbar, meldet sie sich etwa alle 26 bis 29 Sekunden neu im
  WLAN an und versucht es wieder.
- In diesem Zustand sind TCP 7070 und 8266 geschlossen, es gibt also kein lokales Video.

### Befehle (CmdAPType, lokaler Kanal)

Die Nummern sind dezimal, das Befehls-Byte ist die Dezimalzahl (Nr. 20 = 0x14). Im Detail
entschlüsselt sind Befehl 1 (wifiConnect), 19 (definition) und 20 (pushVideo).

| Nr. | Name in der App | Nr. | Name in der App |
|---|---|---|---|
| 1 | wifiConnect | 11 | originHorizontal |
| 2 | pullVideo | 12 | originVertical |
| 3 | light | 13 | phoneTimestamp |
| 4 | infraredLight | 14 | appVoice |
| 5 | switchStatus | 15 | motorControl |
| 6 | restart | 16 | speakControl |
| 7 | reset | 17 | lampLight |
| 8 | sdState | 18 | deviceType |
| 9 | sdReset | 19 | definition |
| 10 | sdVideoRecorde | 20 | pushVideo |

Vorsicht mit 7 (`reset`) und 9 (`sdReset`): Dem Namen nach löschen sie Einstellungen oder
die SD-Karte.

## Signalisierungsserver auf TCP 8882 (gemessen)

Alles unverschlüsselt. Rahmen beginnt mit `86 86`, endet mit XOR-Prüfsumme und `0d`,
enthält Befehl, Sequenznummer und die Geräte-ID als ASCII.

Beobachteter Ablauf nach dem Verbinden:

1. Kamera -> Server: Anmeldung (Befehl 1) mit Geräte-ID und Firmware `TXW817_A_V1.0.11.84`.
2. Server -> Kamera: Antwort mit der öffentlichen IP der Kamera, der Uhrzeit,
   `stun.gps555.net:13478` und einer zweiten Adresse (vermutlich Relay `47.97.71.82:8885`).
3. Kamera fragt per DNS nach dem STUN-Namen und kontaktiert ihn auf Port 13478.
4. Danach etwa alle 30 Sekunden ein Lebenszeichen (Befehl 2), das der Server kurz
   bestätigt.
5. Weitere Statuspakete (Befehle 3, 4, 5) mit Werten wie Lautstärke und Auflösung.

Solange die Kamera nur hier angemeldet ist und niemand zuschaut, fließt kein Video. In
rund 3 Minuten gingen nur wenige Kilobyte an den Server.

### Rahmenformat des 8882-Kanals (gemessen)

    86 86 | cmd (2) | datalen (2) | seq (2) | uidlen (2) | uid | data | xor (1) | 0d
    datalen zählt uid + data. Antworten/Pushes vom Server haben das hohe Bit im cmd (0x80).

Beim Aufruf von `send-stun-addr` reicht der Server die übergebene Adresse als Befehl 0x8101
an die Kamera durch (Beispiel, alles Klartext):

    86 86 81 01 00 4c <seq> 00 0c 0123456789AB \
    guest_1798557268819 00 \
    "10.42.0.1" +00-Padding auf 20 Byte  ea 60 \
    "10.42.0.1" +00-Padding auf 20 Byte  ea 60 \
    <xor> 0d

- cmd 0x8101 = Zieladresse(n) der App an die Kamera geben.
- data = appId (Gast-Token, nullterminiert) + zwei Adressen.
- Jede Adresse = IP als nullterminierter String, Feld 20 Byte, dann 2-Byte-Port
  (ea 60 = 60000).

Die Kamera stanzt danach ein Loch zu dieser Adresse (sendet `msg from firmware`).

### Stream-Start und Status über 8882 (gemessen, Codec verifiziert)

Nach dem Login hält die Kamera die 8882-Verbindung dauerhaft offen. Der Server treibt den
Stream darüber. Kamera -> Server hat das hohe cmd-Bit nicht gesetzt, Server -> Kamera schon
(0x80.. bzw. 0x90..). Beobachtete Befehle:

- Kamera `0x0001` Login (uid + Firmware `TXW817_A_V1.0.11.84`), Server `0x8000` Antwort mit
  Media-/STUN-/Relay-Server (im Mitschnitt `156.246.16.24:10000`, `stun.gps555.net:13478`,
  `47.110.77.193:8885`).
- Kamera `0x0002` Heartbeat (~30 s, nur uid), Server `0x8001` Ack.
- Kamera `0x0003` meldet die **eigene P2P-Adresse** (public und private LAN, mit Port, hier
  `10.42.0.251:54384`). Diesen Port gibt der Server später per `send-stun-addr` als
  IpcPrivatePort an die App weiter.
- Kamera `0x0004`/`0x0005` Statuswerte (Lautstärke, Auflösung ...), Server generischer Ack
  `0x8001` mit data = `seq(2) + cmd(2) + 00` (die seq der Kamera gespiegelt). Falscher Ack
  (z.B. `cmd|0x8000`) lässt die Kamera die Verbindung nach ~4 s abbrechen.
- Server `0x8101`: Ziel-Adresse(n) der App an die Kamera (sonst ausgelöst durch
  `send-stun-addr`). data = appId (**genau 20 Byte**) + zwei Adressen (IP als 20-Byte-String,
  dann 2-Byte-Port). Ein um ein Byte falscher appId verschiebt die Adresse, die Kamera pusht
  dann nicht.
- Server `0x8004`: Live-Event (sonst ausgelöst durch `notify-live-event`). data = appId
  (**genau 20 Byte**) + eventType (2 Byte): `00 01` = start, `00 00` = keepAlive, `00 03` =
  stop. start löst den RTP-Push an die per 0x8101 genannte Adresse aus.

Rahmen (verifiziert): `86 86 | cmd(2) | datalen(2) | seq(2) | uidlen(2) | uid | data | xor(1)
| 0d`, datalen = uidlen + datalänge, xor über alles ab 86 86 bis Datenende.

### STUN und Daten-Hello (gemessen)

Zwischen `0x0004` und `0x0003` macht die Kamera **STUN** (RFC 5389 Binding), um ihre eigene
Adresse zu lernen; den STUN-Server bekommt sie aus der 0x8000-Antwort (dort
`stun.gps555.net:13478`). Erst mit dem STUN-Ergebnis sendet sie `0x0003`. Ohne STUN-Antwort
hängt sie und bricht ab. Ein eigener Server braucht also auch einen **lokalen STUN-Responder**.

Nach dem Start pusht die Kamera nur, solange sie ein **Daten-Hello** bekommt: an den Port,
auf den sie pusht, muss `App send hello` (alle 1 s) und `App send heart for stun` (alle 4 s)
gesendet werden, sonst hört sie nach kurzer Zeit auf (wie bei der App).

### Vollständig lokal ohne China (verifiziert)

`tools/sigserver.py` setzt das alles um: 8882-Signalisierung, lokaler STUN (UDP 13478) und
ein Media-Relay, das auf dem Zielport lauscht, der Kamera Hello/Heart schickt und das RTP an
den Player weiterreicht (Video pt 26 -> 5004, Audio pt 0 -> 5006). Die Kamera wird per DNS
auf diesen Server gezeigt (`lab_ap.sh --sigserver` biegt `sig.gps555.net` und
`stun.gps555.net` auf den Lab-AP um) oder beim WLAN-Einrichten
(`wifi_setup.py <SSID> --server <server-ip>:8882 --send`). Reboot per `tools/restart.py`
(send-cmd restart) löst den Reconnect aus. Ergebnis: durchgehender RTP/MJPEG-Stream (~83 %
Bild-Abdeckung), stabil und lagarm, ganz ohne Hersteller-Cloud. Abspielen mit einer SDP
(m=video 5004 / m=audio 5006) und ffplay/ffmpeg, Einbindung in Home Assistant per go2rtc.

## Cloud-API und Stream-Start ohne App (gemessen) [belegt F-06, F-07]

Die App spricht mit `http://ipc.gps555.net/api` (reines HTTP). Anmeldung: POST
`/v1/sys-user/register-guest` mit leerem Body liefert einen Gast-Namen `guest_<zeit>`.
Dieser Name dient direkt als Bearer-Token, ohne Passwort. Header:
`Authorization: Bearer guest_...`.

Stream anstoßen: GET `/v1/ipc/send-stun-addr` mit Query `appId, uid, publicIp, publicPort,
privateIp, privatePort`. Der Server speichert diese Adresse für die Kamera und liefert
zugleich die aktuelle Adresse der Kamera zurück (`IpcPublicIP/Port`, `IpcPrivateIP/Port`).
Danach stößt die Kamera selbst eine UDP-Verbindung zur angegebenen Adresse an.

Lochstanzen, alles im Klartext:

- Die Kamera sendet `App send hello` bzw. empfängt es und meldet sich mit
  `msg from firmware` an der angekündigten Adresse.
- Der Server meldet als Kamera-Port den NAT-Port, nicht den echten LAN-Port. Man muss der
  Kamera auf den Quellport ihres ersten Pakets antworten.

`/v1/ipc/notify-live-event` und `get-sig-ip` geben mit einem reinen Gast-Token 401. Sie
brauchen ein an die Kamera gebundenes Konto. `send-stun-addr` ist die Ausnahme, die schon
mit dem Gast-Token funktioniert.

## Konto, Login und Kamera binden (gemessen, ohne App) [belegt F-04, F-06]

Alles reines HTTP gegen `http://ipc.gps555.net/api`. Kein Signatur-Header, nur
Content-Type, Language, Authorization.

Konto anlegen: POST `/v1/sys-user/register` mit `{username, email, password}`. Passwort im
Klartext, kein E-Mail-Code nötig, Antwort code 200 mit der userId in data. Der Server hasht
das Passwort selbst (MD5) und speichert es.

Anmelden: POST `/v1/login` mit

    {"loginType":"2", "username":<email>, "password":<md5(klartext) lowercase 32 hex>,
     "pushFunc":"1", "pushKey":"", "lang":"en"}

`loginType` ist ein STRING, nicht eine Zahl; für ein E-Mail-Konto ist "2" der richtige
Wert. Das Passwort wird als MD5 des (getrimmten) Klartexts gesendet, klein. Erfolg: code
200, Token (JWT) in data.token, danach als `Authorization: Bearer` genutzt.

Kamera ans Konto binden: POST `/v1/family/add-ipc` mit `{uid, force:false, regCode:0}` und
dem Bearer-Token. Für ein bereits provisioniertes Gerät reicht die uid. Antwort code 200.

Ist die Kamera schon an ein anderes Konto gebunden, lehnt `force:false` ab:
`code 500, "device already bound"`. Mit `force:true` bindet derselbe Aufruf die Kamera
dennoch an das anfragende Konto um, Antwort `code 200, "OK"`. Gemessen mit einem frisch
angelegten Konto ohne Vorbeziehung zum Gerät, allein mit der uid, ohne Besitznachweis.
Danach lieferte der Live-Abruf (`stream.py`) über das neue Konto Video (Befund F-10).

Wirkung des Bindens: Aufrufe, die als Gast 401 gaben, funktionieren jetzt. `get-sig-ip`
liefert `sig.gps555.net:8882`, `send-stun-addr` und `notify-live-event` sind frei
(`notify-live-event` braucht aber die richtigen Parameter, liefert sonst 500).

**Sicherheitsbefund (F-04).** Ein Konto lässt sich ohne E-Mail-Bestätigung anlegen und mit
nur der Geräte-ID (uid) an das Konto binden. Wer die uid einer fremden, noch nicht
gebundenen Kamera kennt, kann sie an sein eigenes Konto binden. Die uid steht im Klartext
im Funkverkehr und auf dem Gerät.

**Sicherheitsbefund (F-10, kritisch).** `add-ipc` mit `force:true` übernimmt auch eine
bereits an ein anderes Konto gebundene, aktiv genutzte Kamera, allein mit der uid und ohne
Besitznachweis. Der bisherige Besitzer wird aus der Bindung verdrängt, das übernehmende
Konto erhält den vollständigen Live-Stream. Empfehlung: `force` nur dem gebundenen Konto
oder nach einem Besitznachweis am Gerät erlauben.

Werkzeug: `tools/account.py` (register, login, bind, list, use, remove, status; `bind`
nimmt `--force`). Mehrere Konten liegen gleichzeitig unter kurzen Aliasen in
`captures/account.json` (gitignoriert), eines ist aktiv; `stream.py` nutzt das aktive oder
ein per `-a` gewähltes Konto.

## Vollständiger Videoabruf über die Cloud ohne App (gemessen, funktioniert)

Mit gebundenem Konto streamt die Kamera. Entscheidend ist die Reihenfolge: erst die eigene
Adresse registrieren, dann den Start auslösen. Wird start zuerst gesendet, hat die Kamera
kein Ziel und schiebt nur einen kurzen Burst (das war die Ursache des harten Lags). Der
vollständige Ablauf, wie ihn auch die App macht:

1. Konto anlegen, anmelden, Kamera binden (siehe oben, `tools/account.py`).
2. GET `/v1/ipc/send-stun-addr?appId=<userId>&uid=<uid>&publicIp=<ich>&publicPort=60000`
   `&privateIp=<ich>&privatePort=60000`. Registriert die eigene Adresse und liefert
   zugleich die Adresse der Kamera (IpcPrivateIP/Port, IpcPublicIP/Port). appId ist die
   eigene userId des Kontos.
3. GET `/v1/ipc/stun-addr/<uid>` (liest die STUN-Adresse der Kamera).
4. GET `/v1/ipc/notify-live-event?appId=<userId>&uid=<uid>&eventType=1` (1 = start). Erst
   JETZT, nachdem die Adresse registriert ist.
5. Loch stanzen und halten: an den Kamera-Port (IpcPrivatePort) `App send hello` alle 1 s
   und `App send heart for stun` alle 4 s senden.
6. Session offen halten: GET `notify-live-event?...&eventType=0` (keepAlive) alle 5 s. Nie
   erneut start senden, das setzt den RTP-Strom zurück (SSRC-Sprung) und ruckelt.
7. Die Kamera schiebt RTP durchgehend an `<ich>:60000`.

Im selben LAN (Kamera und Abrufer am selben Router) läuft das direkt (LAN-direkt), flüssig
mit rund 66 % Bild-Abdeckung. Scheitert LAN-direkt, z.B. weil das Gerät beim send-stun-addr
eine fremde private IP meldet (etwa die Mobilfunk-IP), nutzt die App stattdessen
eventType 5 (relay) und zieht das Video vom Relay-Server (rund 51 % Abdeckung).

Stream: RTP, Videopayload-Typ 26 (Motion JPEG, RFC 2435), dazu Payload-Typ 0 (PCMU-Ton).
SSRC = 0x456789AB, abgeleitet aus der Geräte-ID (die letzten 8 Hex-Zeichen). Alles
unverschlüsselt. Dekodiert mit einem SDP (m=video RTP/AVP 26, JPEG/90000) und ffmpeg:
640x480, Bitrate rund 440 kbit/s.

Werkzeug: `tools/stream.py` (registriert, löst aus, hält mit keepAlive/hello/heart und
leitet das RTP-JPEG an einen Player oder schreibt ein Bild). Das frühere Verhalten, bei
Stocken erneut start zu senden, ist nur noch optionaler Fallback (`--rearm`, Standard aus).

## Videowege (aus der App, teils gemessen)

Die App kennt drei Wege, im Code benannt:

- direkt über den Hotspot (`directConnectVideo`)
- direkt zum Handy per Lochstanzen mit STUN (`startStun`, Nachricht `App send hello`)
- Weiterleitung über einen Relay-Server (`requestSendRelay`, `setupRelayVideo`), genutzt
  wenn die direkte Verbindung scheitert

Den Videostart löst der Signalisierungsserver auf dem letzten Stück zur Kamera aus. Die App
spricht beim Zuschauen nicht direkt mit der Kamera, sondern geht über die Hersteller-API
(`/v1/ipc/send-stun-addr`, `/v1/cmd/send-cmd`) an den Signalisierungsserver.

### Steuerrahmen (lokal TCP 8266 und P2P-UDP, aus der App bestätigt)

    86 86 | len+5 (2) | seq (2) | n (2) | payload (n) | xor (1) | 0d
    - alle Zahlen Big-Endian, len+5 = n+5
    - xor = XOR über alle Bytes von len+5 bis Payload-Ende (die zwei 86 heben sich auf)
    - payload beginnt mit cmd (2 Byte), Form 00 <nr>, wobei nr die DEZIMALzahl des
      Befehls ist, z.B. pushVideo Nr. 20 -> 00 14, definition Nr. 19 -> 00 13

Zwei getrennte Befehlssätze mit eigener Nummerierung:

- CmdAPType: lokaler Kanal (TCP 8266 und P2P-UDP). Nummern siehe Tabelle oben.
- CameraCMDType: Cloud-Kanal über POST `/v1/cmd/send-cmd`. Andere Nummern, und wichtig:
  dieser Satz enthält KEINEN Video-Start-Befehl, nur Einstellungen und Schwenken
  (restart 1, light 3, formatSDCard 5, PTZ 10-18, definition 22, sensitivity 25 usw.). Der
  Videostart läuft also nicht über `send-cmd`.

Videostart (Push, aus der App): pushVideo (CmdAPType Nr. 20 = cmd 0x14) mit Zielport als
2 Byte Big-Endian. Für Port 60000 (0xEA60): payload `00 14 EA 60`. Die Kamera schiebt dann
RTP an Ziel-IP:Port. Die Ziel-IP erfährt sie je nach Weg. Das Handy stellt den empfangenen
RTP lokal als `rtsp://0.0.0.0:8554/` für seinen Player bereit; 8554 ist nur lokal, kein
Ziel der Kamera.

Drei Videowege:

1. AP-direkt: Handy im Kamera-Hotspot, Steuerung über TCP, Kamera kennt die Ziel-IP aus
   der TCP-Verbindung, Port aus pushVideo.
2. P2P: Handy und Kamera tauschen über den Server Adressen (send-stun-addr), stanzen per
   UDP ein Loch (`App send hello` / `msg from firmware`), Kamera schiebt RTP an den
   gelochten Port.
3. Relay: über den Server, Kamera schiebt zum Relay, Handy zieht per RTSP.

### Cloud-API-Übersicht (http://ipc.gps555.net/api, alles HTTP)

- POST `/v1/sys-user/register-guest`, Body {} -> Gast-Name guest_<zeit>, direkt als
  `Authorization: Bearer guest_...` nutzbar, ohne Passwort.
- GET `/v1/ipc/send-stun-addr?appId&uid&publicIp&publicPort&privateIp&privatePort`: Server
  merkt sich die Adresse für die Kamera und liefert zugleich die aktuelle Adresse der
  Kamera (IpcPublicIP/Port, IpcPrivateIP/Port). Im selben LAN ist IpcPrivatePort der echte
  LAN-Port der Kamera. Muss VOR notify-live-event start kommen, sonst nur ein Burst.
- GET `/v1/ipc/stun-addr/<uid>`: liefert die STUN-Adresse der Kamera. Die App ruft es
  direkt vor dem Start.
- GET `/v1/ipc/?terminalFamilyId=<userId>`: die am Konto gebundenen Kameras (data.list mit
  uid, name, deviceType, onlineState, mediaState, version, power, sdState usw.). Werkzeug
  `tools/devices.py`.
- GET `/v1/ipc/notify-live-event` (Param appId, uid, eventType: 0 keepAlive, 1 start,
  2 pause, 3 stop, 4 connected, 5 relay) schaltet Live- und Relay-Events. start löst den
  Push aus, keepAlive (alle 5 s) hält die Session, relay lässt die Kamera zum Relay schieben.
- GET `/v1/ipc-function/get-sig-ip` (Param supportLoadBalance=1) liefert Signalisierungs-
  und Lastverteiler-IP.
- POST `/v1/cmd/send-cmd` schickt cloud-vermittelt einen Befehl an die Kamera.
- Relay-Adresse: GET auf requestDeviceRelayIP liefert relay_ip, Stream dann unter
  `rtsp://<relay>/rtp/<uid ohne erste 8 Zeichen>` (neu) oder `rtsp://<relay>/live/<uid>`
  (alt).

### Phoning home

Standardmäßig trägt die App den Server `sig.gps555.net:8882` ein. Die Kamera kontaktiert
ihn sofort nach dem WLAN-Beitritt. Die Server liegen in der Alibaba Cloud in China, die IP
wechselt (gesehen: 47.97.71.82, 47.110.77.193).

## Auflösung und der definition-Befehl (gemessen) [belegt F-09]

Die App kennt drei Stufen: FHD (1080p), HD (720p), SD (480p). Umgeschaltet wird mit dem
Befehl definition (Nr. 19 = cmd 0x13). Werte: FHD=0, HD=1, SD=2 (kleinere Zahl = höher).
Wert-Befehle im Standardzweig hängen an den cmd die Länge des Wertstrings und den
Zahlenwert an, also [00 13 strlen wert].

Fertige Pakete (seq=1):

    FHD 1080p: 86 86 00 09 00 01 00 04 00 13 01 00 1e 0d
    HD  720p : 86 86 00 09 00 01 00 04 00 13 01 01 1f 0d
    SD  480p : 86 86 00 09 00 01 00 04 00 13 01 02 1c 0d

Test: Das FHD-Paket über Port 8266 gesendet, die Kamera nahm es ohne Fehler an. Die lokalen
RTSP-Streams 7070 /webcam und /webcam2 blieben danach bei 640x480, auch nach Neuaufbau der
Verbindung. Über die Cloud ist der Befehl POST `/v1/cmd/send-cmd` mit Body
`{uid, cmdType, content}`, wobei cmdType ein STRING ist (definition = "22"); content "0",
"1" oder "2" wird mit code 200 angenommen. In allen Fällen blieb die Auflösung 640x480.

Schlussfolgerung: Der eingebaute RTSP-Server auf 7070 liefert nur 640x480. Die App nutzt
7070 nicht, sondern bekommt das Video über den P2P/Cloud-Push. Ein 1080p-Live-Stream ließ
sich auf keinem Weg erreichen. "1080P" bezieht sich vermutlich auf Marketing oder gilt nur
für Standfotos. Ob sich Qualität oder Bitrate mit dem definition-Befehl ändern, ist nicht
belastbar belegt: Die JPEG-Größen schwankten, aber die Szene war nicht konstant.

## Stand der Verifikation

- AP-RTSP-Video (7070) bestätigt, 640x480, unverschlüsselt.
- Cloud-API, Gast-Token, send-stun-addr und das Lochstanzen funktionieren ohne App.
- Vollständiger Cloud-Live-Abruf ohne App bestätigt (Konto binden + notify-live-event start
  + send-stun-addr + pushVideo), 640x480.
- Der definition-Befehl (FHD) wird lokal (8266) und über die Cloud (send-cmd) angenommen,
  ändert die Auflösung aber nicht.
- Cloud send-cmd scheidet als Video-Auslöser aus (kein Video-Befehl in CameraCMDType).
- Offen: Relay-Weg (Event relay), Ersatz des Signalisierungsservers durch einen eigenen,
  und ob ein 1080p-Stream überhaupt existiert (Hardware-Weg).
