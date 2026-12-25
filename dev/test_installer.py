#!/usr/bin/env python3
"""Regressionstests für den Installer:   dev/test_installer.py

Läuft ohne Fenster in einem eigenen Test-HOME, mit Einstellungen nur im Speicher
(GSETTINGS_BACKEND=memory) und ohne Systemteil (WST_TROCKEN=1).
"""
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

HEIM = tempfile.mkdtemp(prefix="wst-test-")
for _k in ("XDG_DATA_HOME", "XDG_CONFIG_HOME", "XDG_CACHE_HOME", "DISPLAY", "WAYLAND_DISPLAY",
           "DBUS_SESSION_BUS_ADDRESS"):
    os.environ.pop(_k, None)
os.environ.update(HOME=HEIM, GSETTINGS_BACKEND="memory", WST_TROCKEN="1")
sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from installer import ablauf, aktualisierung, entfernen, leiste  # noqa: E402

STARTKLAR = os.path.join(ablauf.KOMP_ORDNER, "startklar", "tools", "leiste.py")
START = ["panel1:left:0:menu@cinnamon.org:1", "panel1:left:1:grouped-window-list@cinnamon.org:2",
         "panel1:right:0:systray@cinnamon.org:3"]


def schreiben(pfad, text, modus=0o644):
    os.makedirs(os.path.dirname(pfad), exist_ok=True)
    with open(pfad, "w", encoding="utf-8") as f:
        f.write(text)
    os.chmod(pfad, modus)


def lesen(pfad):
    with open(pfad, encoding="utf-8") as f:
        return f.read()


class Basis(unittest.TestCase):
    def setUp(self):
        for n in os.listdir(HEIM):
            shutil.rmtree(os.path.join(HEIM, n), ignore_errors=True)
        os.makedirs(ablauf.ZIEL)
        self.paket = os.path.join(HEIM, "paket")

    def status(self):
        return json.loads(lesen(ablauf.STATUS))


@unittest.skipIf(leiste._settings() is None, "ohne Cinnamon-Einstellungen")
class Leiste(Basis):
    def setUp(self):
        super().setUp()
        self.s = leiste._settings()
        self.s.set_strv("enabled-applets", START)
        self.s.set_int("next-applet-id", 10)
        self.sicherung = os.path.join(ablauf.ZIEL, "leiste-vorher.txt")
        leiste.mittig(self.sicherung)

    def applets(self):
        return list(self.s.get_strv("enabled-applets"))

    def test_hin_und_zurueck(self):
        self.assertNotEqual(self.applets(), START)
        leiste.wiederherstellen(self.sicherung)
        self.assertEqual(self.applets(), START)

    def test_andere_applets_bleiben(self):
        self.s.set_strv("enabled-applets", [a.replace("menu@cinnamon.org:1", "startklar@sascha:10")
                                            for a in self.applets()])
        leiste.applet_hinzufuegen_vor_tray()
        self.s.set_strv("enabled-applets", self.applets() + ["panel1:right:9:weather@mockturtl:20"])
        leiste.wiederherstellen(self.sicherung)
        a = self.applets()
        self.assertIn("panel1:left:0:startklar@sascha:10", a)
        self.assertIn("panel1:left:1:grouped-window-list@cinnamon.org:2", a)
        self.assertTrue(any("tray-collapse@sascha" in x for x in a))
        self.assertIn("panel1:right:9:weather@mockturtl:20", a)

    @unittest.skipIf('set_strv("enabled-applets", old)' in lesen(STARTKLAR),
                     "Startklar im Kit setzt noch die ganze Leiste zurück")
    def test_mit_startklar_alles_entfernen(self):
        spec = importlib.util.spec_from_file_location("startklar_leiste", STARTKLAR)
        sk = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(sk)
        wetter = "panel1:right:9:weather@mockturtl:20"
        for folge in (("startklar", "design"), ("design", "startklar")):
            with self.subTest(folge=folge), mock.patch.object(sk, "settings", lambda: self.s):
                self.s.set_strv("enabled-applets", START)
                schreiben(self.sicherung, "\n".join(START) + "\n")
                leiste.mittig(self.sicherung)
                sk.replace(os.path.join(HEIM, "startklar.txt"))
                self.s.set_strv("enabled-applets", self.applets() + [wetter])
                for teil in folge:
                    if teil == "design":
                        leiste.wiederherstellen(self.sicherung)
                    else:
                        sk.restore(os.path.join(HEIM, "startklar.txt"))
                self.assertEqual(self.applets(), START + [wetter])

    def test_cinnvii_menue(self):
        start = [a.replace("menu@cinnamon.org", "CinnVIIStarkMenu@NikoKrause") for a in START]
        self.s.set_strv("enabled-applets", start)
        schreiben(self.sicherung, "\n".join(start) + "\n")
        leiste.mittig(self.sicherung)
        self.assertIn("panel1:center:0:CinnVIIStarkMenu@NikoKrause:1", self.applets())
        leiste.wiederherstellen(self.sicherung)
        self.assertEqual(self.applets(), start)

    def test_selbst_verschobenes_bleibt(self):
        self.s.set_strv("enabled-applets", [a.replace("center:1", "right:7") for a in self.applets()])
        leiste.wiederherstellen(self.sicherung)
        self.assertIn("panel1:right:7:grouped-window-list@cinnamon.org:2", self.applets())


class Befehle(Basis):
    def lauf(self, skript, **kw):
        return ablauf.Installation(ablauf.Auswahl([])).lauf(["/bin/bash", "-c", skript], **kw)

    def test_zeitlimit_ohne_ausgabe(self):
        marke = os.path.join(HEIM, "kind-lebt")
        t = time.monotonic()
        with self.assertRaisesRegex(ablauf.Abbruch, "zu lange"):
            self.lauf(f"(sleep 4; touch {marke}) ; true", timeout=1)
        self.assertLess(time.monotonic() - t, 3.5)
        time.sleep(4)
        self.assertFalse(os.path.exists(marke), "Kindprozess lief weiter")

    def test_normal_und_fehler(self):
        self.assertEqual(self.lauf("echo ok", timeout=5), 0)
        with self.assertRaisesRegex(ablauf.Abbruch, "Fehler 3"):
            self.lauf("exit 3")


class Entfernen(Basis):
    def setUp(self):
        super().setUp()
        self.skript = os.path.join(ablauf.ZIEL, "emoji-panel", "deinstallieren.sh")
        ablauf.json_schreiben(ablauf.STATUS, {"komponenten": {"emoji-panel": "1", "design": "1"}})

    def test_fehler_loescht_nichts(self):
        schreiben(self.skript, "echo Platte voll; exit 1\n")
        with self.assertRaisesRegex(ablauf.Abbruch, "Platte voll"):
            entfernen.entfernen("emoji-panel")
        self.assertTrue(os.path.exists(self.skript))
        self.assertIn("emoji-panel", self.status()["komponenten"])
        self.assertIn("Platte voll", lesen(os.path.join(ablauf.ZIEL, "installation.log")))

    def test_erfolg(self):
        schreiben(self.skript, "echo weg\n")
        self.assertEqual(entfernen.entfernen("emoji-panel"), "weg")
        self.assertFalse(os.path.exists(self.skript))
        self.assertNotIn("emoji-panel", self.status()["komponenten"])

    def test_design_zuletzt(self):
        self.assertEqual(entfernen.reihenfolge(["design", "startklar", "onedrive"]),
                         ["startklar", "onedrive", "design"])


class Design(Basis):
    def setUp(self):
        super().setUp()
        self.ziel = os.path.join(ablauf.THEMES, "Win11-Dark")
        self.quelle = os.path.join(ablauf.ZIEL, "design", "Win11-Dark", "index.theme")
        schreiben(self.quelle, "v1")

    def installieren(self):
        inst = ablauf.Installation(ablauf.Auswahl(["design"], aktualisieren=True))
        inst._inst_design()
        return inst.hinweise

    def inhalt(self):
        return sorted(os.listdir(ablauf.THEMES))

    def test_eigenes_wird_ersetzt(self):
        self.assertEqual(self.installieren(), [])
        schreiben(self.quelle, "v2")
        self.assertEqual(self.installieren(), [])
        self.assertEqual(self.inhalt(), ["Win11-Dark"])
        self.assertEqual(lesen(self.ziel + "/index.theme"), "v2")

    def test_veraendertes_bleibt_erhalten(self):
        self.installieren()
        for runde in ("eins", "zwei"):
            schreiben(self.ziel + "/gtk.css", runde)
            schreiben(self.quelle, "neu " + runde)
            self.assertEqual(len(self.installieren()), 1)
        alt = [n for n in self.inhalt() if ".vorher-" in n]
        self.assertEqual({lesen(os.path.join(ablauf.THEMES, n, "gtk.css")) for n in alt},
                         {"eins", "zwei"})
        self.assertFalse(os.path.exists(self.ziel + "/gtk.css"))

    def test_symlink(self):
        fremd = os.path.join(HEIM, "arbeit")
        schreiben(fremd + "/index.theme", "meins")
        os.makedirs(ablauf.THEMES)
        os.symlink(fremd, self.ziel)
        self.assertEqual(len(self.installieren()), 1)
        self.assertEqual(lesen(fremd + "/index.theme"), "meins")
        self.assertFalse(os.path.islink(self.ziel))

    def test_volle_platte(self):
        self.installieren()
        schreiben(self.quelle, "v2")
        with mock.patch("shutil.copytree", side_effect=OSError("Platte voll")):
            self.assertRaises(OSError, self.installieren)
        self.assertEqual(self.inhalt(), ["Win11-Dark"])
        self.assertEqual(lesen(self.ziel + "/index.theme"), "v1")

    def test_farbschema_zurueck(self):
        werte = {("org.x.apps.portal", "color-scheme"): "default",
                 ("org.cinnamon.desktop.interface", "gtk-color-scheme"): "a:#fff\nb:#000",
                 ("org.cinnamon.desktop.interface", "gtk-theme"): "Mein Design",
                 ("org.cinnamon.desktop.wm.preferences", "theme"): "Mint-Y",
                 ("org.cinnamon.theme", "name"): "Mint-Y"}
        vorher = dict(werte)

        def setzen(schema, key, wert, optional=False):
            werte[(schema, key)] = wert
            return True
        with mock.patch.multiple(ablauf, _gs_get=lambda s, k: werte[(s, k)], _gs_set=setzen,
                                 _schema=lambda s, k: True):
            ablauf.Installation(ablauf.Auswahl(["design"], leiste_mittig=False))._inst_design()
            self.assertEqual(werte[("org.x.apps.portal", "color-scheme")], "prefer-dark")
            entfernen._design()
        self.assertEqual(werte, vorher)


    def test_farbschema_ohne_gesicherten_wert(self):
        schreiben(os.path.join(ablauf.ZIEL, "design-vorher.txt"),
                  "org.cinnamon.desktop.interface gtk-theme Mint-Y\n")
        with mock.patch.object(ablauf, "_gs_set") as setzen, \
                mock.patch.object(ablauf, "_gs_reset") as standard:
            entfernen._design()
            entfernen._design()             # zweites Mal: ohne Sicherung nichts anfassen
        setzen.assert_called_once_with("org.cinnamon.desktop.interface", "gtk-theme", "Mint-Y",
                                       optional=True)
        self.assertEqual({c.args for c in standard.call_args_list}, set(ablauf._FARBSCHEMA_KEYS))
        self.assertEqual(standard.call_count, 2)


class Status(Basis):
    def test_volle_platte(self):
        ablauf.json_schreiben(ablauf.STATUS, {"a": 1})
        with mock.patch("os.replace", side_effect=OSError("Platte voll")):
            self.assertRaises(OSError, ablauf.json_schreiben, ablauf.STATUS, {"a": 2})
        self.assertEqual(self.status(), {"a": 1})
        self.assertEqual(os.listdir(ablauf.ZIEL), ["installiert.json"])

    def test_abschlussfehler_ist_ein_fehler(self):
        inst = ablauf.Installation(ablauf.Auswahl([]))
        with mock.patch.object(inst, "_abschluss", side_effect=OSError("Platte voll")), \
                mock.patch.object(inst, "braucht_root", return_value=False):
            self.assertFalse(inst.ausfuehren(lambda *e: None))


class Update(Basis):
    """Ein Update, bei dem ein Teil scheitert, wird weiter angeboten."""
    def aktualisieren(self, skript, *optionen):
        quelle = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        shutil.rmtree(self.paket, ignore_errors=True)
        for d in ("installer", "branding"):
            shutil.copytree(os.path.join(quelle, d), os.path.join(self.paket, d),
                            ignore=shutil.ignore_patterns("__pycache__"))
        schreiben(self.paket + "/VERSION", "99.0.0\n")
        schreiben(self.paket + "/komponenten/manifest.json",
                  '{"emoji-panel": {"version": "9"}, "startklar": {"version": "9"}}')
        schreiben(self.paket + "/komponenten/emoji-panel/installieren.sh", skript)
        return subprocess.run([sys.executable, "-B", self.paket + "/installer/main.py",
                               *(optionen or ("--aktualisieren",))], stdin=subprocess.DEVNULL,
                              capture_output=True, text=True)

    def pruefen(self, version="99.0.0"):
        n = f"{aktualisierung.marke.KURZ}-{version}.tar.gz"
        release = {"tag_name": "v" + version, "assets": [
            {"name": n + e, "browser_download_url": "https://x"} for e in ("", ".sha256", ".sig")]}
        pfad = os.path.join(HEIM, "release.json")
        schreiben(pfad, json.dumps(release))
        with mock.patch.object(aktualisierung, "REPO", "a/b"), \
                mock.patch.object(aktualisierung, "_get", lambda *a, **k: open(pfad, "rb")):
            return aktualisierung.pruefen()

    def test_wird_wieder_angeboten(self):
        ablauf.json_schreiben(ablauf.STATUS, {"komponenten": {"emoji-panel": "1"}})
        p = self.aktualisieren("exit 1\n")
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertIn("nicht vollständig", p.stdout)
        self.assertNotIn("ist jetzt auf Version", p.stdout)
        self.assertEqual(ablauf.unvollstaendig(), ["emoji-panel"])
        self.assertTrue(self.pruefen()["wiederholen"])
        self.assertIsNone(self.pruefen("98.0.0"), "ältere Version darf nie angeboten werden")

        p = self.aktualisieren("exit 0\n")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn("ist jetzt auf Version 99.0.0", p.stdout)
        self.assertEqual(ablauf.unvollstaendig(), [])
        self.assertIsNone(self.pruefen())

    def test_nur_einzelne_teile(self):
        """Neueres Paket mit --nur: Der Rest bleibt in der Verwaltung angeboten, ohne Meldung."""
        ablauf.json_schreiben(ablauf.STATUS, {"komponenten": {"emoji-panel": "1", "startklar": "1"}})
        p = self.aktualisieren("exit 0\n", "--nur", "emoji-panel")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual(ablauf.unvollstaendig(), ["startklar"])
        info = self.pruefen()
        self.assertTrue(info["wiederholen"])
        with mock.patch.object(aktualisierung, "pruefen", return_value=info), \
                mock.patch.object(aktualisierung, "_melden") as melden:
            self.assertFalse(aktualisierung._update_melden())
        melden.assert_not_called()
        entfernen.entfernen("startklar")
        self.assertIsNone(self.pruefen())

    def test_installer_kopie_bleibt_bei_fehler(self):
        ziel = os.path.join(ablauf.ZIEL, "installer")
        schreiben(ziel + "/main.py", "alt")
        with mock.patch("shutil.copytree", side_effect=OSError("Platte voll")):
            self.assertRaises(OSError, ablauf._ordner_tauschen, ablauf.HIER, ziel)
        self.assertEqual(lesen(ziel + "/main.py"), "alt")
        ablauf._ordner_tauschen(ablauf.HIER, ziel)
        self.assertIn("Style Kit", lesen(ziel + "/main.py"))
        self.assertEqual(os.listdir(ablauf.ZIEL), ["installer"])

    def test_suche_wartet_auf_netz(self):
        info = {"version": "99.0.0", "wiederholen": False}
        antworten = [aktualisierung.Fehler("kein Netz"), aktualisierung.Fehler("kein Netz"), info]
        with mock.patch.object(aktualisierung, "REPO", "a/b"), \
                mock.patch.object(aktualisierung, "pruefen", side_effect=antworten), \
                mock.patch.object(aktualisierung, "_melden", return_value=(True, "")), \
                mock.patch("time.sleep") as schlaf:
            self.assertTrue(aktualisierung._update_melden())
        self.assertEqual([c.args[0] for c in schlaf.call_args_list], [120, 600])

    def test_ohne_quelle_kein_warten(self):
        with mock.patch.object(aktualisierung, "REPO", ""), mock.patch("time.sleep") as schlaf:
            self.assertFalse(aktualisierung._update_melden())
        schlaf.assert_not_called()


if __name__ == "__main__":
    try:
        unittest.main(verbosity=2)
    finally:
        shutil.rmtree(HEIM, ignore_errors=True)
