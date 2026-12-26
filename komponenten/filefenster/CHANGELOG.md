# Änderungen

Ältere Versionen: siehe die GitHub-Releases.

## 0.16.5

- Ersetzen: Die alte Datei bleibt unversehrt, wenn das Kopieren scheitert (Platte voll, Stick gezogen, Netz weg). Bisher blieb eine abgeschnittene Datei zurück.
- Verschieben erkennt, wenn Quelle und Ziel dieselbe Datei sind (gleicher Ordner über einen anderen Pfad oder Servernamen), und löscht sie nicht mehr.
- Eine Verknüpfung ersetzt nie mehr die Datei, auf die sie selbst zeigt (der Inhalt war danach weg).
- Verschieben auf ein anderes Laufwerk oder in ein ZIP: Wird die Quelle währenddessen geändert, bleibt sie am alten Ort und wird gemeldet.
- TAR extrahieren: Feste Links bekommen nicht mehr den Inhalt einer gleichnamigen Datei, die schon im Zielordner lag.
- Scheitert das Kopieren, wird eine Datei, die ein anderes Programm inzwischen am Ziel angelegt hat, nicht mehr gelöscht.
- Ersetzen auf dem Handy (MTP): Die alte Datei wird erst entfernt, wenn die neue vollständig dort ist, sofern das Gerät Umbenennen erlaubt.
- Ersetzen und Extrahieren gehen auch bei langen Namen mit Umlauten auf NTFS- und FAT-Datenträgern.
- Ist das Ziel gerade nicht abfragbar, wird das gemeldet statt „gibt es noch nicht“ angenommen.
- Rückgängig/Wiederholen fasst nur Dateien an, die der Vorgang selbst angelegt oder bewegt hat. Wurde dabei etwas ersetzt oder zusammengeführt, meldet Strg+Z das, statt den Vorgang davor zurückzunehmen.
- Ein Doppelklick auf „Ersetzen“ beantwortet nicht mehr auch die nächste Rückfrage, auch nicht die eines anderen Vorgangs, der unter den Mauszeiger rutscht.
- Das Fortschrittsfenster nimmt beim Erscheinen den Fokus nicht mehr: Wer gerade tippt, bricht mit der Leertaste keinen Vorgang mehr ab. Ist es verdeckt, blinkt es bei einer Rückfrage in der Taskleiste.
- Strg+Z nach „Alle extrahieren“ mit Ersetzen und nach Änderungen in einem ZIP (Kopieren, Verschieben, Löschen, Umbenennen, Neuer Ordner) nimmt nicht mehr den Vorgang davor zurück.
- USB-Sticks: Schreibfehler am Schluss werden gemeldet. Beim Verschieben auf einen Stick (auch in ein ZIP dort) werden die Quellen erst gelöscht, wenn alles auf dem Stick ist.
- ZIP: Kopieren aus einem ZIP und Einfügen nach dem Wechsel in einen anderen Ordner funktioniert. Ein Lesefehler beim Komprimieren hinterlässt keine abgeschnittene Datei im ZIP.
- Alle extrahieren: Ein beschädigter oder nicht schreibbarer Eintrag beendet nicht mehr das ganze Extrahieren (ist der Datenträger voll oder weg, steht in der Meldung, dass der Rest fehlt), auf Netzlaufwerken ohne Dateirechte kommt alles an, passwortgeschützte ZIPs werden verständlich gemeldet, Verknüpfungen bleiben Verknüpfungen (nur innerhalb des Zielordners).
- „Beide behalten“ beim Wiederherstellen verwendet den ursprünglichen Namen.
- Umbenennen: Nur die Gross-/Kleinschreibung zu ändern sollte auch auf FAT/NTFS gehen.
- Dieser PC: Zwei gleiche leere Sticks erscheinen beide, ein hängendes Laufwerk friert das Fenster nicht mehr ein.
- Detailansicht: Verschwindet oder wandert die markierte Datei, wird nicht mehr die Nachbardatei markiert (Entf konnte die falsche Datei treffen).
- Das Kontextmenü wirkt immer auf die Dateien, für die es geöffnet wurde.
- Grosse Ordner laden viel schneller (50'000 Dateien: rund 2 statt 52 Sekunden).
- Symbolansicht und Detailbereich laden „nur online“-Dateien von OneDrive nicht mehr herunter.
- Ein beschäftigtes OneDrive oder Netzlaufwerk blockiert Dateiliste, Umbenennen, „Neuer Ordner“, „Neue Datei“ und die Eigenschaften (Öffnen und Übernehmen) nicht mehr.
- Adresszeile: Änderungen im Ordner brechen die Eingabe nicht mehr ab.
- Entf, F2 und Strg+X im Navigationsbereich wirken nicht mehr auf Dateien im Inhalt.
- Rückfrage beim Öffnen von mehr als 15 Elementen.
- F2 ohne Änderung entfernt keine Leerzeichen am Namensrand mehr; „Versteckt“ erhält Namen mit ungültigen Zeichen.
- Vorschaubilder belegen höchstens 128 MB pro Tab und entstehen erst, wenn die Bilder in Sichtweite kommen. F5 erzeugt sie nicht neu, beim Schliessen des Tabs wird der Speicher frei.
- Dateiliste: Überholen sich Änderungsmeldungen auf einem langsamen Laufwerk, zeigt die Liste trotzdem den neuesten Stand. Meldungen aus dem Ordner landen nicht mehr in den Suchtreffern.
- Dieser PC, Katalog usw. springen nicht mehr weg, wenn der zuvor gezeigte Ordner gelöscht wird.
- Öffnen per Doppelklick, Start mit Dateien, Rechtsklick und Ordnerwechsel auf einem hängenden Netzlaufwerk oder OneDrive frieren das Fenster nicht mehr ein. Ein ungeduldiger zweiter Doppelklick öffnet die Datei nicht doppelt.
- Detailbereich: Nach einem Fehlversuch wird die Datei beim nächsten Markieren neu abgefragt.

## 0.16.0

- Verwaltung durch ein Style Kit: Steht «filefenster» in `~/.config/style-kit/verwaltet.json`, sucht und installiert FileFenster keine Updates mehr selbst (kein Punkt am „···“-Knopf). „Nach Updates suchen“ sagt dann «Updates für FileFenster kommen über das …» und bietet einen Knopf zum Öffnen des Kits.
