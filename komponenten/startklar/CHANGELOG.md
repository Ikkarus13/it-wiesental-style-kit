# Änderungen

## 0.4.2

- «Altes Menü zurück» und Deinstallieren tauschen nur noch den Startknopf gegen das alte Menü. Applets, die seit der Installation dazugekommen, verschoben oder entfernt worden sind, bleiben so. Vorher wurde die ganze Leiste auf den Stand der Installation zurückgesetzt.
- Update-Suche: Scheitert sie (z. B. kein Netz), wird nicht mehr alle 2 Minuten neu gesucht, sondern erst nach 6 Stunden.
- Bricht die Verbindung mitten in der Update-Suche ab, kommt eine Meldung, und «Nach Updates suchen» funktioniert weiter. Vorher reagierte es bis zum Neustart nicht mehr.
- Waren zwei Menüs in der Leiste (z. B. auf zwei Bildschirmen), holt «Altes Menü zurück» auch dann das ersetzte zurück.
- Kit-Fassung: Datei .kit-verwaltet schaltet die eigene Update-Suche fest ab (auch ohne verwaltet.json).

## 0.4.1

- Startmenü fror ein, wenn OneDrive (oder ein anderes Netzlaufwerk) gerade nicht antwortete: Dateien hinter Verknüpfungen wie ~/Dokumente → OneDrive wurden beim Öffnen abgefragt. Solche Pfade werden jetzt erkannt, ohne das Laufwerk anzufassen.
- „Zuletzt verwendet“ wird im Hintergrund geprüft; das Menü öffnet sofort mit dem letzten bekannten Stand
- Dateien öffnen und „Dateispeicherort öffnen“ laufen asynchron und blockieren das Menü nicht mehr

## 0.4.0

- Verwaltung durch ein Style Kit: Steht «startklar» in `~/.config/style-kit/verwaltet.json`, sucht und installiert Startklar keine Updates mehr selbst (kein Punkt am Ein/Aus-Knopf, keine Meldung). «Nach Updates suchen» und die Einstellungen sagen dann «Updates für Startklar kommen über das …» und bieten einen Knopf zum Öffnen des Kits.

## 0.3.2

- Doku für Benutzer und Entwickler getrennt (docs/ENTWICKLUNG.md), Lizenzdatei angepasst

## 0.3.1

- Eigenes Startsymbol (Kreis mit Punkten) statt eines Windows-ähnlichen Logos
- Lizenzdatei ergänzt

## 0.3.0

- Einstellungsfenster (Rechtsklick auf den Startknopf → „Startklar-Einstellungen“, Rechtsklick auf eine freie Stelle im Menü oder `startklar --settings`)
- Layout wie bei Windows: Mehr Pins, Standard, Mehr Empfehlungen
- Symbolgrösse (klein, mittel, gross) und Menübreite (schmal, normal, breit)
- Bereiche ein/aus: Empfohlen, kürzlich hinzugefügte Apps, zuletzt geöffnete Dateien, „Alle“
- Ordner neben Ein/Aus zum Ankreuzen, Design und Acryl, Dateisuche, Anbieter der Websuche (auch ganz aus)
- Angeheftete Apps zurücksetzen, Update-Suche ein/aus und „Jetzt suchen“

## 0.2.1

- Win+X-Menü: Untermenü „Herunterfahren oder abmelden“ blieb offen und sperrte das Hauptmenü – ein Klick daneben, Esc oder ein anderer Eintrag schliessen es jetzt zuverlässig
- Beschriftung des Eintrags wieder linksbündig wie die übrigen Einträge

## 0.2.0

- Angeheftete Apps per Ziehen umsortieren; Apps aus „Alle“ in „Angeheftet“ ziehen
- „An Taskleiste anheften“ / „Von Taskleiste lösen“ (Kontextmenü und Suche)
- Update-Suche: täglich im Hintergrund (Punkt am Ein/Aus-Knopf) und über Rechtsklick auf den Startknopf, nur signierte Pakete
- Win+X-Menü: „Herunterfahren oder abmelden“ öffnet sich rechts daneben, schon beim Darüberfahren
- Installer lädt das Applet zuverlässig neu

## 0.1.0

- Erste Version: Startmenü im Stil von Windows 11 mit Angeheftet, Empfohlen und Alle (Kategorie, Raster, Liste)
- Suche über Apps, Einstellungen, Dokumente, Ordner und Web mit Detailbereich
- Konto-, Ordner- und Ein/Aus-Schaltflächen in der Fusszeile
- Cinnamon-Applet als Startknopf mit Super-Taste und Win+X-Menü
