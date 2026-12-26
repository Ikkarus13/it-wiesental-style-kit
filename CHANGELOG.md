# Änderungen

## 1.2.6

- Enthalten: Cloud Sync 2.6.1. Schützt die Desktop-Sicherung vor Datenverlust.
  - Ordner werden beim Verschieben nach OneDrive zuerst kopiert und verglichen, erst dann werden die Originale gelöscht.
  - Eingehängte Laufwerke, versteckte und schreibgeschützte Ordner bleiben auf dem PC. Gleichnamige Ordner in OneDrive werden nicht mehr überschrieben oder vermischt.
  - Ist nicht eindeutig, was gelöscht werden soll, hält der Abgleich an und fragt nach; das Leistensymbol zeigt eine Warnung.
- Enthalten: FileFenster 0.16.5.
  - Ersetzen, Verschieben und Extrahieren verlieren keine Dateien mehr, wenn unterwegs etwas scheitert oder Quelle und Ziel dieselbe Datei sind.
  - Rückgängig fasst nur Dateien an, die der Vorgang selbst angelegt oder bewegt hat.
  - Hängende Laufwerke frieren das Fenster nicht mehr ein, grosse Ordner laden viel schneller.
- Enthalten: Startklar 0.4.2. «Altes Menü zurück» tauscht nur noch den Startknopf, die übrige Leiste bleibt, wie sie ist. Die Update-Suche bleibt nach einem Verbindungsabbruch nicht mehr stehen.
- Enthalten: Emoji-Panel 1.1.2. Kurz nach dem Einfügen Kopiertes bleibt in der Zwischenablage.
- Enthalten: PWA-Benachrichtigungen 1.5.2. Die Anruf-Knöpfe drücken das Tastenkürzel nur noch, wenn Teams wirklich im Vordergrund ist.
- Enthalten: PWA-Tray 1.1.3. Startet auch mit unvollständiger Knopfgrösse in der Konfiguration.
- Enthalten: neuer Stand von Tray-Collapse. Symbole beendeter Programme bleiben nicht mehr leer zurück.
- Entfernen von «Design» setzt nur noch Startknopf und Fensterliste an ihren alten Platz. Andere Applets und ihre Einstellungen bleiben in der Leiste. Auch das Farbschema (hell/dunkel für andere Programme) wird zurückgestellt; wurde «Design» mit einer früheren Kit-Version installiert, auf den Standardwert.
- Scheitert bei einem Update ein Teil oder wird die Passwortabfrage abgebrochen, bietet die Verwaltung das Update weiter an, statt «auf dem neuesten Stand» zu melden. Dasselbe gilt, wenn mit einem neueren Paket nur einzelne Komponenten installiert wurden.
- Scheitert das Entfernen einer Komponente, bleibt sie eingetragen und lässt sich erneut entfernen; der Grund wird angezeigt.
- Veränderte oder fremde Designs in `~/.themes` werden bei Installation und Update nicht mehr überschrieben, sondern als «Name.vorher-Datum» behalten. Liegt ein Design aus einer früheren Kit-Version dort, entsteht dabei einmalig ebenfalls eine solche Kopie.
- Hängende Installationsschritte werden nach Ablauf des Zeitlimits wirklich beendet.
- Läuft gerade die Aktualisierungsverwaltung, wartet die Paketinstallation bis zu fünf Minuten, statt sofort abzubrechen.
- Die Update-Suche nach der Anmeldung wiederholt sich, wenn das Netz noch nicht da ist.
- Bei voller Platte geht die Liste der installierten Komponenten nicht mehr verloren; Fehler beim Abschluss werden als Fehler angezeigt.

## 1.2.5

- Enthalten: Cloud Sync 2.6.0 (offline keine Fehlermeldungen mehr, nur das Leistensymbol zeigt «Offline»; sobald wieder Internet da ist, wird sofort neu verbunden).

## 1.2.4

- Enthalten: FileFenster 0.16.4.
  - Ziehen von Dateien friert nicht mehr ein, wenn OneDrive gerade beschäftigt ist.
  - Schreibvorgänge auf Wechseldatenträgern (z. B. USB-Sticks) werden sofort zurückgeschrieben.
  - Auswahlrahmen: In der Detailansicht lassen sich Dateien wieder durch Aufziehen eines Rahmens aus der freien Fläche auswählen.

## 1.2.3

- Enthalten: PWA-Tray 1.1.2. Teams wird mit neueren Edge-Versionen (ab etwa 159) wieder erkannt: Edge benennt die Fenster von Web-Apps neu, PWA-Tray fand Teams deshalb nicht mehr (kein Tray-Symbol, das ✕ beendete Teams). Erkannt wird jetzt über die App-ID.

## 1.2.2

- Enthalten: Startklar 0.4.1. Das Startmenü friert nicht mehr ein, wenn OneDrive oder ein anderes Netzlaufwerk gerade nicht antwortet; zuletzt verwendete Dateien werden im Hintergrund geprüft, Öffnen blockiert das Menü nicht mehr.

## 1.2.1

- Enthalten: PWA link organizer 1.2.3. Links in einer per Doppelklick geöffneten Mail gehen jetzt auch an Edge; bisher gingen sie in Chrome auf. Neu sind ausserdem «Letzte Entscheidungen» in den Einstellungen der Erweiterung, und die Prüfung wiederholt sich, statt aufzugeben.

## 1.2.0

- Enthalten: Cloud Sync 2.5.0 – neu: Freigeben wie unter Windows (Link für jeden oder die Organisation, ansehen/bearbeiten, Ablaufdatum, Kennwort; Personen einladen; Zugriff verwalten). Dazu: online gelöschte Dateien verschwinden spätestens nach 5 Minuten auch lokal, zuverlässiges Wiederverbinden nach einem Netzausfall.
- Enthalten: FileFenster 0.16.1 («Freigeben …» im Rechtsklickmenü von Cloud-Ordnern).

## 1.1.4

- Aktualisieren zeigt beim Überlauf-Pfeil und beim PWA link organizer keine Anleitungen für die Erstinstallation mehr (nur bei einem Fehler).

## 1.1.3

- Aktualisieren lässt Einstellungen in Ruhe: Startklar, FileFenster, PWA-Benachrichtigungen und Emoji-Panel laufen im Update-Modus (Leiste, Standard-Dateimanager, Autostart und abgeschaltete Erweiterungen bleiben), der Überlauf-Pfeil wird nicht wieder eingefügt, keine alten «Noch zu tun»-Hinweise mehr.
- Cloud Sync wird beim Aktualisieren ohne Rückfragen erneuert und danach neu gestartet; Nemo-Fenster bleiben offen.
- Systemteil: rclone in fester Version mit Prüfsumme (vorher scheiterte der Download an einer Sperre des Servers), Signaturschlüssel von Edge und Chrome werden am Fingerabdruck geprüft, Downloads nur über https.
- verwaltet.json für mehrere Kits; nur Kits mit Update-Quelle übernehmen die Updates der Programme.
- Updates des Kits sind signiert (Ed25519); ein Paket ohne gültige Signatur wird abgelehnt.
- Die Programme im Kit tragen die Datei .kit-verwaltet: Ihre eigene Update-Suche bleibt fest abgeschaltet.
- Enthalten: Emoji-Panel 1.1.1, PWA-Tray 1.1.1 (Teams-Diagnose nur noch auf Wunsch), PWA-Benachrichtigungen 1.5.1, Cloud Sync 2.4.2.

## 1.1.2

- Nach der Installation: «Gefällt dir das Style Kit?» mit Stern auf GitHub und Unterstützen per PayPal (5 / 10 / 20 € oder anderer Betrag). Zwei Wochen später einmalig eine Erinnerung, danach nie wieder.
- GitHub: Sponsor-Knopf (FUNDING.yml) und Abschnitt «Unterstützen» in der README.

## 1.1.1

- Cloud Sync 2.4.1: Quelle heisst jetzt Ikkarus13/cloud-sync (Repository umbenannt).

## 1.1.0

- Lizenz: Freeware – kostenlos nutzbar, privat und geschäftlich, aber nicht Open Source (LICENSE, auch in jeder Komponente).
- Cloud Sync durchgehend als «IT-Wiesental Cloud Sync» (Branding, README, Datenschutzhinweis), ohne Entwickler-Dateien.
- Updates nur noch über das Kit: Die Programme suchen nicht mehr selbst. Das Kit prüft beim Anmelden auf eine neue Version und meldet sie; Startmenü → IT-Wiesental Style Kit → «Jetzt aktualisieren» (Design, Leiste und Browser bleiben).
- Release enthält das Paket zusätzlich unter festem Namen (Download-Link «latest» für die Homepage).
- Enthalten: Startklar 0.4.0, FileFenster 0.16.0, Emoji-Panel 1.1.0, PWA-Tray 1.1.0, PWA-Benachrichtigungen 1.5.0, Cloud Sync 2.4.0.

## 1.0.7

- README: Leistenbilder neu, mit dem aktuellen Cloud-Sync-Symbol.

## 1.0.6

- README: neuer Abschnitt «So sieht es aus» mit Bildern aller Werkzeuge.

## 1.0.5

- PWA-Benachrichtigungen 1.4.0: Teams-Anrufe lassen sich direkt aus der Meldung annehmen, mit Video annehmen oder ablehnen (Teams selbst schickt keine Knöpfe mit).

## 1.0.4

- PWA-Tray 1.0.3: Das rote ✕ sitzt auch bei nicht maximiertem Teams-Fenster genau auf dem Schliessen-Knopf (vorher erschien es versetzt neben dem echten Knopf).

## 1.0.3

- Cloud Sync 2.3.1: Leistensymbol in voller Leistengrösse.

## 1.0.2

- Cloud Sync 2.3.0: neues Leistensymbol (Wolke mit Haken im Ruhezustand, passt sich heller und dunkler Leiste an).

## 1.0.1

- Seitenleiste zeigt unter der Wortmarke nur noch «Style Kit» statt den Namen doppelt.

## 1.0.0

- Erste Version des IT-Wiesental Style Kit: Linux Mint im Stil von Windows 11, gleicher Installer
  wie die anderen Style Kits, Gestaltung von it-wiesental.de (Farben, Schriften, Wortmarke).
- Enthält Design, Startklar, FileFenster, Infobereich-Überlauf, PWA-Benachrichtigungen, PWA-Tray,
  Emoji-Panel, PWA link organizer und IT-Wiesental Cloud Sync (für Microsoft OneDrive).
