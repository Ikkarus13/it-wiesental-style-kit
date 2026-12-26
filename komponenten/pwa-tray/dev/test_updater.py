#!/usr/bin/env python3
"""Tests für Updater und Konfiguration, ohne Internet und ohne Fenster: python3 dev/test_updater.py"""
import hashlib
import io
import json
import os
import sys
import tarfile
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest import mock

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import updater  # noqa: E402

GESEHEN, DATEIEN = [], {}


class Server(BaseHTTPRequestHandler):
    def do_GET(self):
        GESEHEN.append((self.server.name, self.path, self.headers.get("Authorization")))
        ziel = DATEIEN.get(self.path)
        if isinstance(ziel, str):
            self.send_response(302)
            self.send_header("Location", ziel)
            self.end_headers()
            return
        self.send_response(200 if ziel is not None else 404)
        self.end_headers()
        self.wfile.write(ziel or b"")

    def log_message(self, *a):
        pass


def server(name):
    s = HTTPServer(("127.0.0.1", 0), Server)
    s.name = name
    threading.Thread(target=s.serve_forever, daemon=True).start()
    return s, f"http://127.0.0.1:{s.server_port}"


class Updater(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.s1, cls.api = server("api")
        cls.s2, cls.cdn = server("cdn")

    @classmethod
    def tearDownClass(cls):
        for s in (cls.s1, cls.s2):
            s.shutdown()
            s.server_close()

    def setUp(self):
        GESEHEN.clear()
        DATEIEN.clear()
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.ziel = Path(tmp.name)
        for p in (mock.patch.object(updater, "APP_DIR", self.ziel),
                  mock.patch.object(updater, "kit_verwaltet", lambda: None)):
            p.start()
            self.addCleanup(p.stop)
        puffer = io.BytesIO()
        with tarfile.open(fileobj=puffer, mode="w:gz") as t:
            for name in ("pwa_tray.py", "install.sh"):
                ti = tarfile.TarInfo("pwa-tray-9.9.9/" + name)
                ti.size = 3
                t.addfile(ti, io.BytesIO(b"neu"))
        self.paket = puffer.getvalue()
        DATEIEN["/paket"] = self.cdn + "/p.tar.gz"
        DATEIEN["/p.tar.gz"] = self.paket
        DATEIEN["/summe"] = (hashlib.sha256(self.paket).hexdigest() + "  pwa-tray-9.9.9.tar.gz\n").encode()
        self.info = {"tarball": self.api + "/paket", "is_asset": True, "sha256": self.api + "/summe"}

    def test_token_bleibt_beim_ersten_server(self):
        updater.install(self.info, "TEST")
        self.assertEqual(GESEHEN, [("api", "/paket", "Bearer TEST"), ("cdn", "/p.tar.gz", None),
                                   ("api", "/summe", "Bearer TEST")])
        self.assertEqual((self.ziel / "pwa_tray.py").read_text(), "neu")

    def test_token_bleibt_bei_umleitung_auf_demselben_server(self):
        DATEIEN["/alt"] = self.api + "/summe"
        updater._get(self.api + "/alt", "TEST").close()
        self.assertEqual([g[2] for g in GESEHEN], ["Bearer TEST"] * 2)

    def test_falsche_oder_fehlende_pruefsumme(self):
        for summe, info in ((b"0" * 64 + b"  x\n", self.info), (b"", self.info),
                            (b"", {**self.info, "sha256": None})):
            DATEIEN["/summe"] = summe
            with self.assertRaisesRegex(RuntimeError, "Prüfsumme"):
                updater.install(info, None)
            self.assertEqual(list(self.ziel.iterdir()), [])

    def test_quellarchiv_ohne_pruefsumme(self):
        updater.install({"tarball": self.api + "/paket", "is_asset": False, "sha256": None})
        self.assertTrue((self.ziel / "install.sh").exists())

    def test_check_findet_pruefsumme(self):
        def antwort(assets):
            rel = {"tag_name": "v9.9.9", "tarball_url": "quelle", "assets": [{"name": n, "url": "u:" + n} for n in assets]}
            return lambda *a, **k: io.BytesIO(json.dumps(rel).encode())
        for assets, soll in ((["a.tar.gz.sha256", "a.tar.gz"], ("u:a.tar.gz", True, "u:a.tar.gz.sha256")),
                             (["a.tar.gz"], ("u:a.tar.gz", True, None)), ([], ("quelle", False, None))):
            with mock.patch.object(updater, "_get", antwort(assets)):
                i = updater.check()
            self.assertEqual((i["tarball"], i["is_asset"], i["sha256"]), soll)


class Konfiguration(unittest.TestCase):
    def test_button_wird_ergaenzt(self):
        import pwa_tray
        with tempfile.TemporaryDirectory() as tmp:
            pfad = os.path.join(tmp, "config.json")
            with mock.patch.object(pwa_tray, "CONFIG_PATH", pfad):
                for user, soll in (({"button": {"width": 50}}, {"width": 50, "height": 40}),
                                   ({"button": None}, {"width": 34, "height": 40}), ({}, {"width": 34, "height": 40})):
                    Path(pfad).write_text(json.dumps({**user, "hover_color": "#000000"}))
                    cfg = pwa_tray.load_config()
                    self.assertEqual((cfg["button"], cfg["hover_color"]), (soll, "#000000"))


if __name__ == "__main__":
    unittest.main()
