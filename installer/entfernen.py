"""Komponenten wieder entfernen (über die eigenen Deinstallations-Skripte,
wo es sie gibt). Systempakete, Browser und Web-App-Richtlinien bleiben –
die Richtlinien entfernt ein erneuter Installer-Lauf ohne Web-Apps."""
import json
import os
import shutil
import subprocess
import time

from . import ablauf, leiste

Z = ablauf.ZIEL


def _sh(kid, skript, *args):
    """Deinstallations-Skript ausführen. Scheitert es, kommt eine Ausnahme – dann bleiben
    Ordner und Eintrag erhalten, damit man es noch einmal versuchen kann."""
    pfad = os.path.join(Z, kid, skript)
    if not os.path.exists(pfad):
        return f"{skript} fehlt"
    zeilen = []
    inst = ablauf.Installation(ablauf.Auswahl([]))
    inst.melde = lambda art, *d: zeilen.append(d[0])
    try:
        inst.lauf(["/bin/bash", pfad, *args], cwd=os.path.join(Z, kid), timeout=300)
    except ablauf.Abbruch as e:
        _protokoll(kid, zeilen)
        letzte = next((z for z in reversed(zeilen[1:]) if z.strip()), "")
        raise ablauf.Abbruch(f"{skript}: {e}" + (f" {letzte.strip()}" if letzte else "")) from e
    return "\n".join(zeilen[1:]).strip()      # ohne die Befehlszeile


def _protokoll(kid, zeilen):
    try:
        with open(os.path.join(Z, "installation.log"), "a", encoding="utf-8") as f:
            f.write(f"\n===== {time.strftime('%Y-%m-%d %H:%M:%S')} – {kid} entfernen: Fehler\n"
                    + "\n".join(zeilen) + "\n")
    except OSError:
        pass


def _design():
    sicherung = os.path.join(Z, "design-vorher.txt")
    offen = set(ablauf._FARBSCHEMA_KEYS)
    try:
        with open(sicherung, encoding="utf-8") as f:
            for zeile in f:
                teile = zeile.rstrip("\n").split(" ", 2)
                if len(teile) == 3 and teile[2]:
                    wert = teile[2]
                    if wert.startswith('"'):     # sonst ältere Sicherung mit blankem Wert
                        wert = json.loads(wert)
                    ablauf._gs_set(teile[0], teile[1], wert, optional=True)
                    offen.discard((teile[0], teile[1]))
        for schema, key in offen:            # ältere Sicherungen kennen das Farbschema nicht
            ablauf._gs_reset(schema, key)
        os.unlink(sicherung)
    except (OSError, ValueError):
        pass
    leiste.wiederherstellen(os.path.join(Z, "leiste-vorher.txt"))
    try:
        os.unlink(os.path.join(Z, "leiste-vorher.txt"))
    except OSError:
        pass
    return "Design und Leiste wie vorher (Designs bleiben in ~/.themes)."


def _tray_collapse():
    leiste.applet_entfernen(leiste.TRAY_COLLAPSE)
    shutil.rmtree(os.path.join(ablauf.DATA, "cinnamon", "applets", leiste.TRAY_COLLAPSE),
                  ignore_errors=True)
    return "Applet entfernt."


def _pwa_tray():
    d = os.path.join(Z, "pwa-tray")
    subprocess.run(["pkill", "-u", str(os.getuid()), "-f", f"^python3 {d}/pwa_tray.py"])
    for p in (os.path.join(ablauf.CONF, "autostart", "pwa-tray.desktop"),
              os.path.join(ablauf.CONF, "microsoft-edge", "NativeMessagingHosts", "ch.sascha.pwa_tray.json"),
              os.path.join(ablauf.CONF, "google-chrome", "NativeMessagingHosts", "ch.sascha.pwa_tray.json")):
        try:
            os.unlink(p)
        except OSError:
            pass
    return "PWA-Tray beendet und Autostart entfernt."


AKTIONEN = {
    "design": _design,
    "startklar": lambda: _sh("startklar", "deinstallieren.sh"),
    "filefenster": lambda: _sh("filefenster", "deinstallieren.sh"),
    "tray-collapse": _tray_collapse,
    "pwa-notifications": lambda: _sh("pwa-notifications", "uninstall.sh"),
    "pwa-tray": _pwa_tray,
    "emoji-panel": lambda: _sh("emoji-panel", "deinstallieren.sh"),
    "pwa-link-organizer": lambda: _sh("pwa-link-organizer", "install.sh", "--remove"),
    "onedrive": lambda: _sh("onedrive", "uninstall.sh"),
}


def reihenfolge(ids):
    """«design» zuletzt: Erst setzt Startklar das alte Menü wieder ein, dann kommt die Leiste
    aus der Mitte zurück."""
    return sorted(ids, key=lambda k: k == "design")


def entfernen(kid):
    text = AKTIONEN[kid]()
    if kid != "design":
        shutil.rmtree(os.path.join(Z, kid), ignore_errors=True)
    try:
        with open(ablauf.STATUS, encoding="utf-8") as f:
            status = json.load(f)
    except (OSError, ValueError):
        return text
    status.get("komponenten", {}).pop(kid, None)
    ablauf.json_schreiben(ablauf.STATUS, status)
    ablauf.verwaltet_schreiben(list(status.get("komponenten", {})))
    return text


def installiert():
    try:
        with open(ablauf.STATUS, encoding="utf-8") as f:
            return json.load(f).get("komponenten", {})
    except (OSError, ValueError):
        return {}
