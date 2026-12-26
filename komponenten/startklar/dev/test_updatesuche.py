#!/usr/bin/env python3
"""Update-Suche bei Abbrüchen, Zeitgeber und Kit-Marke (kein GitHub, kein Schlüssel).

    DISPLAY=:99 STARTKLAR_CONFIG_DIR=<leer> dev/test_updatesuche.py
"""
import os
import socket
import sys
import tempfile
import threading
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
assert os.environ.get("STARTKLAR_CONFIG_DIR"), "STARTKLAR_CONFIG_DIR setzen"
assert os.environ.get("DISPLAY", ":0").split(".")[0] != ":0", "eigenen Testbildschirm benutzen"
WORK = tempfile.TemporaryDirectory(prefix="sk-suche-")
os.environ.update(XDG_CONFIG_HOME=WORK.name, XDG_CACHE_HOME=WORK.name,
                  STARTKLAR_INDEX_ROOT=WORK.name, PATH="/usr/bin:/bin")
os.environ.pop("STARTKLAR_NO_UPDATE_CHECK", None)

import gi  # noqa: E402

for ns, v in (("Gtk", "3.0"), ("Gdk", "3.0"), ("GdkX11", "3.0"), ("Pango", "1.0")):
    gi.require_version(ns, v)
from gi.repository import Gio, GLib  # noqa: E402

srv = socket.create_server(("127.0.0.1", 0))


def serve():
    while True:                     # Antwort beginnt, dann ist die Verbindung weg
        c, _a = srv.accept()
        c.recv(4096)
        c.sendall(b'HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\n400\r\n{"tag')
        c.close()


threading.Thread(target=serve, daemon=True).start()
os.environ["STARTKLAR_UPDATE_API"] = f"http://127.0.0.1:{srv.getsockname()[1]}"
from startklar import app as appmod, updater  # noqa: E402

updater._token = lambda: None
fails = 0


def check(name, cond):
    global fails
    print(("ok   " if cond else "FEHL ") + name)
    fails += 0 if cond else 1


timers = {}
real_timeout = GLib.timeout_add_seconds
GLib.timeout_add_seconds = lambda sec, fn, *a: timers.setdefault(sec, fn) and 0
app = appmod.App()
app.set_flags(Gio.ApplicationFlags.NON_UNIQUE)
app.register(None)
GLib.timeout_add_seconds = real_timeout
notes = []
app.notify = lambda title, body, *a: notes.append(title)


def wait():
    end = time.monotonic() + 10
    while app._busy and time.monotonic() < end:
        GLib.MainContext.default().iteration(False)
        time.sleep(0.01)
    return not app._busy


# 1. Zeitgeber
real_check, app.check_update = app.check_update, lambda manual: None
check("erste Suche nach 120 s läuft nur einmal", timers[120]() is False)
check("danach alle 6 Stunden", timers[6 * 3600]() is True)
app.check_update = real_check

# 2. Abbruch mitten in der Antwort
app.check_update(manual=True)
check("Suche endet trotz Abbruch", wait() and notes == ["Update-Suche fehlgeschlagen"])
app.check_update(manual=True)
check("zweite Suche möglich", wait() and len(notes) == 2)


def boom(*_a):
    raise RuntimeError("unerwartet")


updater.check = boom
app.check_update(manual=True)
check("unerwarteter Fehler sperrt die Suche nicht", wait() and len(notes) == 3)
updater.install = boom
app._release = {"version": "9.9.9"}
app.install_update()
check("unerwarteter Fehler sperrt die Installation nicht",
      wait() and notes[-1] == "Update fehlgeschlagen")

# 3. Kit-Marke ohne verwaltet.json
check("ohne Marke eigener Updater", updater.kit_verwaltet() is None)
updater._KIT_MARKE = os.path.join(WORK.name, ".kit-verwaltet")
with open(updater._KIT_MARKE, "w", encoding="utf-8") as f:
    f.write("Test Kit\n")
check("Marke → verwaltet", updater.kit_verwaltet() == "Test Kit")
check("ohne Befehl kein Knopf", not updater.kit_oeffnen())
from startklar import settings  # noqa: E402

try:
    settings.SettingsWindow(app)
    offen = True
except Exception as e:
    print(repr(e))
    offen = False
check("Einstellungen öffnen auch ohne Knopf", offen)
print("Fehler:", fails)
sys.stdout.flush()
os._exit(1 if fails else 0)
