"""Tests v1.89 — choix du modèle d'IA dans les réglages (toutes les fonctions, et à part pour la traduction)."""
import io
import json
import os
import sys
import tempfile
import unittest
import urllib.error
from unittest import mock

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(__file__))

import damos_bib
import damos_traduction
import fabrique_ols as fab
from matcher import ai
from test_demandes import _base
from test_v188 import _Reponse, _service


class ModeleTests(unittest.TestCase):
    def setUp(self):
        import app as outil
        self.o = outil
        self.tmp = tempfile.TemporaryDirectory()
        t = self.d = self.tmp.name
        self.saved = (outil.FS_DB, outil.FS_FILES, outil.PORTAL_CONFIG_PATH, outil.DATA_DIR, outil.CONFIG_PATH, outil.PROD)
        outil.FS_DB, outil.FS_FILES = _base(t), os.path.join(t, "fichiers")
        outil.PORTAL_CONFIG_PATH, outil.DATA_DIR, outil.CONFIG_PATH = os.path.join(t, "c.json"), t, os.path.join(t, "config.json")
        with open(outil.CONFIG_PATH, "w", encoding="utf-8") as fh:
            json.dump({"secret_key": "x", "api_key": "sk-test", "damos_traduction": True}, fh)
        outil.PROD = False
        outil._fs_init()
        damos_bib._projets.clear()
        damos_traduction._cache.update(cle=None, d={})
        self.c = outil.app.test_client()

    def tearDown(self):
        (self.o.FS_DB, self.o.FS_FILES, self.o.PORTAL_CONFIG_PATH, self.o.DATA_DIR, self.o.CONFIG_PATH, self.o.PROD) = self.saved
        self.tmp.cleanup()

    def test_liste_et_reglage_d_origine(self):
        d = self.c.get("/settings").get_json()
        ids = [m["id"] for m in d["modeles"]]
        for attendu in ("claude-fable-5-2", "claude-opus-5-5", "claude-sonnet-5-5", "claude-haiku-5-5", "claude-sonnet-4-6"):
            self.assertIn(attendu, ids)
        self.assertEqual((d["ai_model"], d["ai_model_traduction"], d["modele_origine"]), ("", "", ai.MODEL))
        self.assertEqual((ai.modele(""), ai.modele(None), ai.modele("  claude-fable-5-2 "), ai.modele("x y"), ai.modele("a" * 81), ai.modele('m"}')),
                         (ai.MODEL, ai.MODEL, "claude-fable-5-2", ai.MODEL, ai.MODEL, ai.MODEL))
        self.assertEqual((self.o.resolve_model(), self.o.resolve_model("traduction")), ("", ""))

    def test_enregistrer_sans_toucher_a_la_cle(self):
        self.assertEqual(self.c.post("/settings", json={"ai_model": "claude-fable-5-2"}).get_json(), {"ok": True})
        self.assertEqual((self.o.resolve_api_key(), self.o.resolve_model(), self.o.resolve_model("traduction")), ("sk-test", "claude-fable-5-2", "claude-fable-5-2"))
        self.c.post("/settings", json={"ai_model_traduction": "claude-haiku-5-5"})
        self.assertEqual((self.o.resolve_model(), self.o.resolve_model("traduction")), ("claude-fable-5-2", "claude-haiku-5-5"))
        d = self.c.get("/settings").get_json()
        self.assertEqual((d["ai_model"], d["ai_model_traduction"]), ("claude-fable-5-2", "claude-haiku-5-5"))
        for mauvais in ("deux mots", "x" * 81, "a", 'modele"; rm', "é-modèle"):
            r = self.c.post("/settings", json={"ai_model": mauvais})
            self.assertEqual((r.status_code, self.o.resolve_model()), (400, "claude-fable-5-2"), mauvais)
        self.c.post("/settings", json={"ai_model": "", "ai_model_traduction": None})          # retour au modèle d'origine
        self.assertEqual((self.o.resolve_model(), self.o.resolve_model("traduction"), "ai_model" in self.o.load_config()), ("", "", False))

    def test_chaque_fonction_envoie_le_modele_choisi(self):
        self.c.post("/settings", json={"ai_model": "claude-opus-5-5", "ai_model_traduction": "claude-haiku-5-5"})
        appels = []

        def ouvrir(req, timeout=0):
            appels.append(json.loads(req.data.decode("utf-8"))["model"])
            return _Reponse(json.dumps({"content": [{"type": "text", "text": "[]"}]}).encode("utf-8"))
        with mock.patch("urllib.request.urlopen", ouvrir):
            r = self.c.post("/settings/test").get_json()
            self.assertEqual((r["ok"], r["model"], r["traduction"], appels), (True, "claude-opus-5-5", "claude-haiku-5-5", ["claude-opus-5-5", "claude-haiku-5-5"]))
            self.c.post("/zones/label", json={"zones": []})
            self.assertEqual(appels[-1], "claude-opus-5-5")
            with mock.patch.object(ai, "_sanitize", lambda r: {}):
                ai.explain({}, api_key="sk-test", model=self.o.resolve_model())
            self.assertEqual(appels[-1], "claude-opus-5-5")
            ai.ping("sk-test")
            self.assertEqual(appels[-1], ai.MODEL)                                             # sans choix : le modèle d'origine
        ori, cartes, _ = fab.calibration()
        cartes[0]["desc"] = "Boost pressure setpoint"
        ident = damos_bib.importer(self.d, "p.ols", fab.projet(cartes, ori))["id"]
        i = next(k for k, c in enumerate(damos_bib.charger(self.d, ident)["cartes"]) if c["nom"] == cartes[0]["nom"])
        vus = []
        with mock.patch("urllib.request.urlopen", _service(vus)):
            self.assertEqual(self.c.post(f"/damos/{ident}/traduire", json={"cartes": [i]}).get_json()["nouvelles"], 1)
        self.assertEqual(vus[0]["corps"]["model"], "claude-haiku-5-5")                       # la traduction a son propre modèle

    def test_modele_inconnu_du_service(self):
        self.c.post("/settings", json={"ai_model": "claude-nexiste-pas"})
        inconnu = mock.Mock(side_effect=urllib.error.HTTPError(ai.API_URL, 404, "x", {}, io.BytesIO(b"{}")))
        with mock.patch("urllib.request.urlopen", inconnu):
            r = self.c.post("/settings/test").get_json()
            self.assertEqual((r["ok"], "claude-nexiste-pas" in r["error"], "inconnu du service" in r["error"]), (False, True, True))
            t = ai.translate(["Boost"], "sk-test", "claude-nexiste-pas")
            self.assertEqual((t["ok"], "change-le dans les réglages" in t["error"]), (False, True))
        # le modèle de la traduction seul est faux : le test le dit
        self.c.post("/settings", json={"ai_model": "", "ai_model_traduction": "claude-nexiste-pas"})

        def ouvrir(req, timeout=0):
            if json.loads(req.data.decode("utf-8"))["model"] == "claude-nexiste-pas":
                raise urllib.error.HTTPError(ai.API_URL, 404, "x", {}, io.BytesIO(b"{}"))
            return _Reponse(b'{"content": []}')
        with mock.patch("urllib.request.urlopen", ouvrir):
            r = self.c.post("/settings/test").get_json()
        self.assertEqual((r["ok"], r["error"].startswith("Traduction : ")), (False, True))

    def test_reserve_a_l_administrateur_et_page(self):
        self.o.PROD = True
        self.o.equipe.init_db(self.o.FS_DB)
        self.o.equipe.creer(self.o.FS_DB, "damien", "Damien", "admin", "admin-solide-1")
        with self.c.session_transaction() as s:
            s["tech_id"] = self.o.equipe.creer(self.o.FS_DB, "victor", "Victor", "technicien", "tech-solide-12")
        self.assertEqual((self.c.post("/settings", json={"ai_model": "claude-fable-5-2"}).status_code, self.o.resolve_model()), (403, ""))
        with open(os.path.join(ROOT, "templates", "index.html"), encoding="utf-8") as fh:
            page = fh.read()
        with open(os.path.join(ROOT, "static", "app.js"), encoding="utf-8") as fh:
            js = fh.read()
        for attendu in ('id="set_model"', 'id="set_model_trad"', 'id="set_model_autre"'):
            self.assertIn(attendu, page)
        for attendu in ("function setModeles", "ai_model_traduction", "Autre identifiant"):
            self.assertIn(attendu, js)


if __name__ == "__main__":
    unittest.main()
