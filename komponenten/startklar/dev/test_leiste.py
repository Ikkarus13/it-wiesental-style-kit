#!/usr/bin/env python3
"""tools/leiste.py gegen eigene Einstellungen (Keyfile im Temp-Ordner, nie dconf)."""
import ast
import os
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORK = tempfile.TemporaryDirectory(prefix="sk-leiste-")
os.environ.update(GSETTINGS_BACKEND="keyfile", XDG_CONFIG_HOME=WORK.name)
BACKUP = os.path.join(WORK.name, "vorher.txt")
START = ["panel1:left:0:Cinnamenu@json:1", "panel1:right:0:systray@cinnamon.org:2"]
fails = 0


def check(name, got, want):
    global fails
    print(("ok   " if got == want else "FEHL ") + name + ("" if got == want else f": {got}"))
    fails += got != want


def gsettings(*args):               # eigener Prozess: liest immer den Stand der Datei
    return subprocess.run(["gsettings", args[0], "org.cinnamon", *args[1:]],
                          check=True, capture_output=True, text=True).stdout


def setze(applets):
    gsettings("set", "enabled-applets", str(applets))
    assert os.path.exists(os.path.join(WORK.name, "glib-2.0", "settings", "keyfile"))


def leiste(cmd):
    subprocess.run([sys.executable, os.path.join(ROOT, "tools", "leiste.py"), cmd, BACKUP],
                   check=True, stdout=subprocess.DEVNULL)
    return ast.literal_eval(gsettings("get", "enabled-applets").replace("@as ", ""))


def install(applets=START, next_id=3):
    if os.path.exists(BACKUP):
        os.unlink(BACKUP)
    setze(applets)
    gsettings("set", "next-applet-id", str(next_id))
    return leiste("ersetzen")


now = install()
check("eingesetzt", now, ["panel1:left:0:startklar@sascha:3", START[1]])
check("unverändert zurück", leiste("zurueck"), START)
check("Sicherung verbraucht", os.path.exists(BACKUP), False)

install()
setze(["panel1:right:0:neu@test:4", "panel1:center:2:startklar@sascha:3"])
check("spätere Änderungen bleiben", leiste("zurueck"),
      ["panel1:right:0:neu@test:4", "panel1:center:2:Cinnamenu@json:1"])

install()
setze(["panel1:left:0:startklar@sascha:3", "panel1:left:1:menu@cinnamon.org:5"])
check("kein zweites Menü", leiste("zurueck"), ["panel1:left:1:menu@cinnamon.org:5"])

ZWEI = [START[0], "panel2:left:0:menu@cinnamon.org:2"]
install(ZWEI)
check("zwei Menüs: das getauschte kommt zurück", leiste("zurueck"), ZWEI)
install(ZWEI)
setze(["panel1:left:0:startklar@sascha:3", START[0].replace(":0:", ":1:"), ZWEI[1]])
check("getauschtes Menü schon wieder da", leiste("zurueck"),
      [START[0].replace(":0:", ":1:"), ZWEI[1]])

install()
setze([START[1]])
check("Startknopf von Hand entfernt", leiste("zurueck"), [START[1], START[0]])

install()
setze(["panel1:left:0:startklar@sascha:3", "panel1:right:0:neu@test:1"])
check("Nummer schon vergeben", leiste("zurueck"),
      ["panel1:left:0:Cinnamenu@json:4", "panel1:right:0:neu@test:1"])

install([START[1]])
check("ohne altes Menü nur entfernen", leiste("zurueck"), [START[1]])
setze(["panel1:left:0:startklar@sascha:3", START[1]])
check("ohne Sicherung nur entfernen", leiste("zurueck"), [START[1]])
print("Fehler:", fails)
sys.exit(1 if fails else 0)
