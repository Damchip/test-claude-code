"""Tests v1.88 — traduction des descriptions par le service d'IA : rien ne part sans l'accord d'un administrateur."""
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


class _Reponse(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def _service(appels, rendre=None, stop="end_turn"):
    """Un faux service d'IA : note ce qu'il reçoit, rend « FR: <texte> » pour chaque description."""
    def ouvrir(req, timeout=0):
        corps = json.loads(req.data.decode("utf-8"))
        appels.append({"url": req.full_url, "cle": req.get_header("X-api-key"), "corps": corps})
        textes = json.loads(corps["messages"][0]["content"])
        texte = rendre(textes) if rendre else json.dumps(["FR: " + t for t in textes], ensure_ascii=False)
        return _Reponse(json.dumps({"content": [{"type": "text", "text": texte}], "stop_reason": stop}).encode("utf-8"))
    return ouvrir


class TraductionTests(unittest.TestCase):
    def setUp(self):
        import app as outil
        self.o = outil
        self.tmp = tempfile.TemporaryDirectory()
        t = self.d = self.tmp.name
        self.saved = (outil.FS_DB, outil.FS_FILES, outil.PORTAL_CONFIG_PATH, outil.DATA_DIR, outil.CONFIG_PATH, outil.PROD)
        outil.FS_DB, outil.FS_FILES = _base(t), os.path.join(t, "fichiers")
        outil.PORTAL_CONFIG_PATH, outil.DATA_DIR, outil.CONFIG_PATH = os.path.join(t, "c.json"), t, os.path.join(t, "config.json")
        self.reglages({})
        outil.PROD = False
        outil._fs_init()
        damos_bib._projets.clear()
        damos_bib._cibles.clear()
        damos_traduction._cache.update(cle=None, d={})
        self.env = mock.patch.dict(os.environ, {"ANTHROPIC_API_KEY": ""})
        self.env.start()
        self.c = outil.app.test_client()
        self.ori, self.cartes, self.blocs = fab.calibration()
        descs = ["Ignition advance  at\tfull load", "Ignition advance at full load", "Boost pressure setpoint", "-", "12 %", "", "Lambda target"]
        for k, c in enumerate(self.cartes):
            c["desc"] = descs[k] if k < len(descs) else f"Torque limit {k}"
        self.id = damos_bib.importer(self.d, "p.ols", fab.projet(self.cartes, self.ori))["id"]
        self.p = damos_bib.charger(self.d, self.id)
        self.n = len(self.p["cartes"])
        self.ix = lambda nom: next(k for k, c in enumerate(self.p["cartes"]) if c["nom"] == nom)
        self.i = [self.ix(c["nom"]) for c in self.cartes[:7]]                         # les sept cartes aux descriptions choisies

    def tearDown(self):
        self.env.stop()
        (self.o.FS_DB, self.o.FS_FILES, self.o.PORTAL_CONFIG_PATH, self.o.DATA_DIR, self.o.CONFIG_PATH, self.o.PROD) = self.saved
        self.tmp.cleanup()

    def reglages(self, plus):
        with open(self.o.CONFIG_PATH, "w", encoding="utf-8") as fh:
            json.dump({"secret_key": "x"} | plus, fh)

    def test_ce_qui_se_traduit(self):
        s = damos_traduction.source
        self.assertEqual((s("Ignition advance  at\tfull load"), s(" -"), s("12 %"), s(""), s(None), s("ab 12"), s("Öl"), s("Öltemperatur")),
                         ("Ignition advance at full load", "", "", "", "", "", "", "Öltemperatur"))
        self.assertEqual(len(s("x" * 50 + " mot " * 100)), damos_traduction.TEXTE_MAX)
        e = damos_traduction.etat(self.d, self.p)
        uniques = {s(c.get("desc")) for c in self.p["cartes"]} - {""}
        self.assertEqual((e["traductions"], e["restantes"], e["caracteres"]), ({}, len(uniques), sum(len(u) for u in uniques)))
        self.assertIn("Ignition advance at full load", uniques)                           # deux cartes, une seule description à payer

    def test_traduire_garder_et_ne_pas_repayer(self):
        vus = []

        def traducteur(textes):
            vus.append(list(textes))
            return ["  Avance   à pleine charge ", "Consigne de pression de suralimentation", ""][:len(textes)]
        avant = damos_traduction.etat(self.d, self.p)["restantes"]
        r = damos_traduction.traduire(self.d, self.p, self.i[:6] + self.i[:2], traducteur)
        self.assertEqual(vus, [["Ignition advance at full load", "Boost pressure setpoint"]])       # ni doublon, ni « - », ni « 12 % », ni vide
        self.assertEqual((r["traductions"], r["nouvelles"], r["envoyees"], r["reportees"], r["restantes"]),
                         ({str(self.i[0]): "Avance à pleine charge", str(self.i[1]): "Avance à pleine charge", str(self.i[2]): "Consigne de pression de suralimentation"}, 2, 2, [], avant - 2))
        r = damos_traduction.traduire(self.d, self.p, self.i[:3], traducteur)             # déjà traduites : personne n'est appelé
        self.assertEqual((len(vus), r["nouvelles"], r["envoyees"], r["traductions"]), (1, 0, 0, {}))
        self.assertTrue(os.path.exists(os.path.join(self.d, "damos", "traductions.json.gz")))
        # une traduction vide n'est pas gardée ; un autre Damos aux mêmes descriptions est traduit sans rien envoyer
        r = damos_traduction.traduire(self.d, self.p, [self.i[6]], lambda t: [""])
        self.assertEqual((r["nouvelles"], r["traductions"]), (0, {}))
        B, _ = fab.deplacer(self.ori, self.blocs, [2, 0, 1, 5, 3, 4])
        autre = damos_bib.charger(self.d, damos_bib.importer(self.d, "v2.ols", fab.projet(self.cartes, B))["id"])
        e = damos_traduction.etat(self.d, autre)
        self.assertEqual((sorted(e["traductions"].values()), e["restantes"]), (["Avance à pleine charge"] * 2 + ["Consigne de pression de suralimentation"], avant - 2))

    def test_reponse_douteuse_rien_n_est_garde(self):
        for rendu in (["une seule"], "texte", None, ["a", 3], ["a", "b", "c"]):
            with self.assertRaises(damos_bib.ErreurDamos, msg=repr(rendu)):
                damos_traduction.traduire(self.d, self.p, self.i[:3], lambda t: rendu)
        self.assertEqual(damos_traduction.lire(self.d), {})
        for cartes in ([], None, [self.n], [-1], ["0"], [True], list(range(damos_traduction.LOT + 1))):
            with self.assertRaises(damos_bib.ErreurDamos, msg=repr(cartes)[:40]):
                damos_traduction.traduire(self.d, self.p, cartes, lambda t: self.fail("appelé"))
        with open(os.path.join(self.d, "damos", "traductions.json.gz"), "wb") as fh:
            fh.write(b"pas du gzip")
        self.assertEqual((damos_traduction.lire(self.d), damos_traduction.etat(self.d, self.p)["traductions"]), ({}, {}))

    def test_trop_de_texte_d_un_coup(self):
        for k, c in enumerate(self.p["cartes"][:5]):
            c["desc"] = f"Long text number {k} " + "word " * 300                     # 300 caractères gardés chacune
        with mock.patch.object(damos_traduction, "CARACTERES_LOT", 700):
            vus = []
            r = damos_traduction.traduire(self.d, self.p, [0, 1, 2, 3, 4], lambda t: vus.append(len(t)) or ["x"] * len(t))
        self.assertEqual((vus, r["envoyees"], r["reportees"]), ([2], 2, [2, 3, 4]))

    def test_rien_ne_part_sans_accord_ni_cle(self):
        interdit = mock.Mock(side_effect=AssertionError("le service a été contacté"))
        with mock.patch("urllib.request.urlopen", interdit):
            self.assertEqual(self.c.get("/damos").get_json()["traduction"], {"autorisee": False, "cle": False})
            e = self.c.get(f"/damos/{self.id}/traductions").get_json()
            self.assertEqual((e["autorisee"], e["cle"], e["traductions"], e["lot"]), (False, False, {}, damos_traduction.LOT))
            r = self.c.post(f"/damos/{self.id}/traduire", json={"cartes": self.i[:3]})                 # réglage d'origine : fermé
            self.assertEqual((r.status_code, "n'est pas autorisée" in r.get_json()["error"]), (403, True))
            self.reglages({"api_key": "sk-test"})                                                         # une clé ne vaut pas accord
            self.assertEqual(self.c.post(f"/damos/{self.id}/traduire", json={"cartes": self.i[:3]}).status_code, 403)
            self.reglages({})
            r = self.c.post("/damos/traduction/reglage", json={"autorisee": True}).get_json()
            self.assertEqual(r["traduction"], {"autorisee": True, "cle": False})
            r = self.c.post(f"/damos/{self.id}/traduire", json={"cartes": self.i[:3]})                 # accord sans clé : rien non plus
            self.assertEqual((r.status_code, "Aucune clé" in r.get_json()["error"]), (400, True))
            self.assertEqual(ai.translate(["Boost pressure"], ""), {"ok": False, "error": "Aucune clé d'IA : renseigne-la dans les réglages de l'outil."})
        interdit.assert_not_called()
        self.assertEqual(damos_traduction.lire(self.d), {})

    def test_seul_le_texte_des_descriptions_part(self):
        self.reglages({"api_key": "sk-test", "damos_traduction": True})
        appels = []
        with mock.patch("urllib.request.urlopen", _service(appels)):
            r = self.c.post(f"/damos/{self.id}/traduire", json={"cartes": self.i})
        d = r.get_json()
        self.assertEqual((r.status_code, d["ok"], d["nouvelles"], d["traductions"][str(self.i[2])]), (200, True, 3, "FR: Boost pressure setpoint"))
        self.assertEqual((len(appels), appels[0]["url"], appels[0]["cle"]), (1, ai.API_URL, "sk-test"))
        corps = appels[0]["corps"]
        self.assertEqual((sorted(corps), len(corps["messages"]), corps["system"]), (["max_tokens", "messages", "model", "system"], 1, ai.SYSTEM_TRADUCTION))
        self.assertEqual(json.loads(corps["messages"][0]["content"]), ["Ignition advance at full load", "Boost pressure setpoint", "Lambda target"])
        envoye = json.dumps(corps, ensure_ascii=False)
        for secret in [c["nom"] for c in self.cartes] + ["p.ols", self.id]:
            self.assertNotIn(secret, envoye)
        e = self.c.get(f"/damos/{self.id}/traductions").get_json()
        self.assertEqual((len(e["traductions"]), e["autorisee"], e["cle"]), (4, True, True))
        # l'accord retiré : plus rien ne part, mais ce qui est traduit reste lisible
        self.c.post("/damos/traduction/reglage", json={"autorisee": False})
        with mock.patch("urllib.request.urlopen", mock.Mock(side_effect=AssertionError("contacté"))):
            self.assertEqual(self.c.post(f"/damos/{self.id}/traduire", json={"cartes": [self.n - 1]}).status_code, 403)
            self.assertEqual(len(self.c.get(f"/damos/{self.id}/traductions").get_json()["traductions"]), 4)

    def test_pannes_du_service(self):
        self.reglages({"api_key": "sk-test", "damos_traduction": True})
        def erreur(code):
            return mock.Mock(side_effect=urllib.error.HTTPError(ai.API_URL, code, "x", {}, io.BytesIO(b"{}")))
        for ouvrir, attendu in ((erreur(401), "Clé d'IA refusée"), (erreur(429), "ralentir"), (erreur(500), "erreur (500)"), (mock.Mock(side_effect=OSError("réseau coupé")), "injoignable"),
                                (_service([], lambda t: "désolé, pas de JSON"), "illisible"), (_service([], lambda t: '["coupé', stop="max_tokens"), "trop de texte"),
                                (_service([], lambda t: '["une seule"]'), "une traduction par description")):
            with mock.patch("urllib.request.urlopen", ouvrir):
                r = self.c.post(f"/damos/{self.id}/traduire", json={"cartes": self.i[:3]})
            self.assertEqual((r.status_code, attendu in r.get_json()["error"]), (400, True), r.get_json()["error"])
        self.assertEqual(damos_traduction.lire(self.d), {})
        with mock.patch("urllib.request.urlopen", _service([], lambda t: "```json\n" + json.dumps(["a"] * len(t)) + "\n```")):       # le JSON entouré de texte est lu quand même
            self.assertEqual(self.c.post(f"/damos/{self.id}/traduire", json={"cartes": self.i[:3]}).get_json()["nouvelles"], 2)
        for corps in ({}, {"cartes": [self.n]}, {"cartes": "0"}):
            self.assertEqual(self.c.post(f"/damos/{self.id}/traduire", json=corps).status_code, 400, corps)
        self.assertEqual(self.c.post("/damos/0000000000000000/traduire", json={"cartes": [0]}).status_code, 404)

    def test_reglage_reserve_a_l_administrateur_et_journal(self):
        self.o.PROD = True
        self.reglages({"damos_en_ligne": True})
        self.o.equipe.init_db(self.o.FS_DB)
        admin = self.o.equipe.creer(self.o.FS_DB, "damien", "Damien", "admin", "admin-solide-1")
        tech = self.o.equipe.creer(self.o.FS_DB, "victor", "Victor", "technicien", "tech-solide-12")
        with self.c.session_transaction() as s:
            s["tech_id"] = tech
        self.assertEqual(self.c.post("/damos/traduction/reglage", json={"autorisee": True}).status_code, 403)
        self.assertFalse(self.o.load_config().get("damos_traduction"))
        with self.c.session_transaction() as s:
            s["tech_id"] = admin
        self.assertEqual(self.c.post("/damos/traduction/reglage", json={"autorisee": True}).get_json()["traduction"]["autorisee"], True)
        self.c.post("/damos/traduction/reglage", json={})
        j = [(x["technicien"], x["detail"]) for x in self.o.equipe.journal(self.o.FS_DB) if "Traduction des descriptions" in x["action"]]
        self.assertEqual(sorted(j), [("Damien", "autorisée"), ("Damien", "interdite")])
        self.reglages({})                                                                 # Damos interdits en ligne : la traduction aussi
        for r in (self.c.get(f"/damos/{self.id}/traductions"), self.c.post(f"/damos/{self.id}/traduire", json={"cartes": [0]})):
            self.assertEqual(r.status_code, 403)

    def test_page(self):
        with open(os.path.join(ROOT, "static", "app.js"), encoding="utf-8") as fh:
            js = fh.read()
        with open(os.path.join(ROOT, "templates", "index.html"), encoding="utf-8") as fh:
            page = fh.read()
        for attendu in ("function dmTraduire", "function dmIndexer", "/damos/traduction/reglage", "dmTradCharger();", "file.unshift(...r.reportees)"):
            self.assertIn(attendu, js)
        self.assertIn('<input type="checkbox" id="dm_trad_ok"> Autoriser la traduction', page)             # la case n'est pas cochée dans la page
        self.assertIn("Désactivé de base", page)


if __name__ == "__main__":
    unittest.main()
