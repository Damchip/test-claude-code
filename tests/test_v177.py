"""Tests v1.77 — ce que la base de solutions apprend à un Damos (cartes touchées par prestation)."""
import io
import json
import os
import random
import struct
import sys
import tempfile
import unittest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(__file__))

import damos_appris
import damos_bib
import fabrique_ols as fab
from matcher import db


class Socle(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.d = self.tmp.name
        damos_bib._projets.clear()
        damos_bib._cibles.clear()
        self.base = os.path.join(self.d, "solutions.db")
        db.init_db(self.base)
        self.oriA, self.cartes, self.blocs = fab.calibration()
        self.oriB, self.dec = fab.deplacer(self.oriA, self.blocs, [2, 0, 1, 5, 3, 4])           # autre version du logiciel
        self.vrai = lambda a: a + fab.decalage_de(self.blocs, self.dec, a)
        self.id = damos_bib.importer(self.d, "p.ols", fab.projet(self.cartes, self.oriA))["id"]
        self.p = damos_bib.charger(self.d, self.id)
        self.ix = lambda nom: next(k for k, c in enumerate(self.p["cartes"]) if c["nom"] == nom)
        self.adr = lambda nom: self.p["cartes"][self.ix(nom)]["adresse"]
        self.n = 0

    def tearDown(self):
        self.tmp.cleanup()

    def mod(self, ori, changements, vraie=None):
        """Le fichier `ori` où chaque (carte, rang, +brut) est appliqué — vraie : adresses de la version B."""
        m = bytearray(ori)
        for nom, rang, plus in changements:
            a = self.adr(nom)
            a = (vraie(a) if vraie else a) + 2 * rang
            struct.pack_into(">h", m, a, struct.unpack_from(">h", m, a)[0] + plus)
        return bytes(m)

    def fiche(self, type_, ori, mod, label, version="SW1", sur_disque=True):
        self.n += 1
        po, pm = os.path.join(self.d, f"f{self.n}.ori"), os.path.join(self.d, f"f{self.n}.mod")
        if sur_disque:
            with open(po, "wb") as fh:
                fh.write(ori)
            with open(pm, "wb") as fh:
                fh.write(mod)
        return db.add_solution(self.base, ecu_version=version, vehicle_label=label, solution_type=type_,
                               original_file=po, solution_file=pm)

    def peupler(self):
        # la carte dont le premier brut est assez grand pour qu'un pourcentage soit parlant
        self.f1 = self.fiche("E85 / Flexfuel", self.oriA, self.mod(self.oriA, [("CARTE_3_1", 0, 32), ("CARTE_3_1", 1, 64), ("CARTE_2_0", 5, 16)]), "Clio A")
        self.f2 = self.fiche("e85 / flexfuel", self.oriB, self.mod(self.oriB, [("CARTE_3_1", 0, 40), ("CARTE_1_0", 2, 8)], self.vrai), "Clio B", "SW2")
        self.f3 = self.fiche("Stage 1 + DPF/FAP off", self.oriA, self.mod(self.oriA, [("CARTE_0_0", 0, 9)]), "Hors catalogue")
        autre = bytes(random.Random(5).randrange(256) for _ in range(len(self.oriA)))
        self.f4 = self.fiche("Stage 1", autre, autre[:-1] + b"\x00", "Autre calculateur")
        self.f5 = self.fiche("Stage 1", b"", b"", "Sans fichiers", sur_disque=False)
        self.f6 = self.fiche("dtc off + stage 1", self.oriA, self.mod(self.oriA, [("CARTE_4_2", 3, 12)]), "Golf")
        self.f7 = self.fiche("Origine (stock)", self.oriA, self.oriA, "Origine")


class TypesTests(unittest.TestCase):
    def test_seules_les_prestations_du_catalogue(self):
        for brut, attendu in (("Stage 1", "Stage 1"), ("e85 / flexfuel", "E85 / Flexfuel"), ("DTC off + Stage 1", "Stage 1 + DTC off"),
                              ("Stage 1 + E85 / Flexfuel + Vmax off", "Stage 1 + E85 / Flexfuel + Vmax off"), ("  vmax off ", "Vmax off"),
                              ("Stage 1 + Stage 1", "Stage 1")):
            self.assertEqual(damos_appris.type_appris(brut), attendu, brut)
        for brut in ("", None, "Origine (stock)", "AdBlue/SCR off", "Stage 1 + AdBlue/SCR off", "DPF/FAP off + EGR off", "Stage 1 + EGR off",
                     "Stage 1 + DPF/FAP off + EGR off + AdBlue/SCR off + DTC off", "Stage 2", "Stage 1 +", "E85"):
            self.assertIsNone(damos_appris.type_appris(brut), brut)


class ApprendreTests(Socle):
    def test_fiches_qui_correspondent(self):
        self.peupler()
        c = damos_appris.candidates(self.base, self.d, self.id)
        self.assertEqual(sorted((f["id"], f["type"], f["appris"]) for f in c["fiches"]),
                         sorted([(self.f1, "E85 / Flexfuel", False), (self.f2, "E85 / Flexfuel", False), (self.f6, "Stage 1 + DTC off", False)]))
        self.assertEqual(c["ecartees"], {"type": 2, "fichiers": 1, "autre_calculateur": 1})
        self.assertTrue(all(f["score"] >= 50 for f in c["fiches"]))
        self.assertEqual(os.listdir(os.path.join(self.d, "damos", "cibles")) if os.path.isdir(os.path.join(self.d, "damos", "cibles")) else [], [])   # rien n'est copié pour chercher
        # les ressemblances sont gardées : une seconde recherche ne relit pas les fichiers
        vrai, damos_appris._octets = damos_appris._octets, lambda chemin: self.fail("fichier relu")
        try:
            self.assertEqual(len(damos_appris.candidates(self.base, self.d, self.id)["fiches"]), 3)
        finally:
            damos_appris._octets = vrai

    def test_apprendre_et_bilan(self):
        self.peupler()
        f = damos_appris.apprendre(self.base, self.d, self.id, self.f1)
        self.assertEqual((f["type"], f["label"], sorted(c["nom"] for c in f["cartes"]), f["non_comparees"]), ("E85 / Flexfuel", "Clio A", ["CARTE_2_0", "CARTE_3_1"], 0))
        c31 = next(c for c in f["cartes"] if c["nom"] == "CARTE_3_1")
        self.assertEqual((c31["cellules"], c31["ecart_min"], c31["ecart_max"]), (2, 1.0, 2.0))
        damos_appris.apprendre(self.base, self.d, self.id, self.f2)                      # autre version : cartes cherchées dans son ORI
        damos_appris.apprendre(self.base, self.d, self.id, self.f6)
        b = damos_appris.bilan(self.d, self.id, self.p)
        self.assertEqual([(t["type"], len(t["fiches"])) for t in b["types"]], [("E85 / Flexfuel", 2), ("Stage 1 + DTC off", 1)])
        e85 = b["types"][0]
        self.assertEqual([(self.p["cartes"][c["i"]]["nom"], c["fiches"]) for c in e85["cartes"]][0], ("CARTE_3_1", 2))          # la plus fréquente d'abord
        self.assertEqual(sorted(self.p["cartes"][c["i"]]["nom"] for c in e85["cartes"]), ["CARTE_1_0", "CARTE_2_0", "CARTE_3_1"])
        c31 = e85["cartes"][0]
        self.assertEqual((c31["ecart_min"], c31["ecart_max"], c31["cellules"]), (1.0, 2.0, 1))                                # 2 cellules puis 1 : médiane 1,5 → 1
        self.assertEqual([f["label"] for f in e85["fiches"]], ["Clio A", "Clio B"])
        json.dumps(b, allow_nan=False)
        self.assertEqual(sorted((f["id"], f["appris"]) for f in damos_appris.candidates(self.base, self.d, self.id)["fiches"]),
                         sorted([(self.f1, True), (self.f2, True), (self.f6, True)]))

    def test_pourcentages(self):
        i = next(k for k, c in enumerate(self.p["cartes"]) if c["type"] == "carte" and min(struct.unpack_from(f">{c['cols'] * c['rows']}h", self.oriA, c["adresse"])) > 200)
        nom, a = self.p["cartes"][i]["nom"], self.p["cartes"][i]["adresse"]
        v = struct.unpack_from(">3h", self.oriA, a)
        m = bytearray(self.oriA)
        struct.pack_into(">3h", m, a, round(v[0] * 1.10), round(v[1] * 1.20), round(v[2] * 1.30))
        f = damos_appris.apprendre(self.base, self.d, self.id, self.fiche("Stage 1", self.oriA, bytes(m), "Pct"))
        c = next(c for c in f["cartes"] if c["nom"] == nom)
        self.assertAlmostEqual(c["pct_min"], 10, delta=0.5)
        self.assertAlmostEqual(c["pct_med"], 20, delta=0.5)
        self.assertAlmostEqual(c["pct_max"], 30, delta=0.5)
        # une carte autour de zéro : pas de pourcentage
        m = bytearray(self.oriA)
        struct.pack_into(">2h", m, a, -v[0], v[1] + 5)
        ori = bytearray(self.oriA)
        struct.pack_into(">h", ori, a, -v[0] - 10)
        f = damos_appris.apprendre(self.base, self.d, self.id, self.fiche("Stage 1", bytes(ori), bytes(m), "Zéro"))
        c = next(c for c in f["cartes"] if c["nom"] == nom)
        self.assertEqual((c["pct_min"], c["pct_med"], c["pct_max"], c["cellules"]), (None, None, None, 2))
        t = damos_appris.bilan(self.d, self.id, self.p)["types"][0]
        self.assertEqual((t["cartes"][0]["fiches"], t["cartes"][0]["pct_med"]), (2, None))          # une fiche sans pourcentage : l'écart seul

    def test_refus(self):
        self.peupler()
        for fiche, texte in ((self.f3, "catalogue"), (self.f7, "catalogue"), (self.f5, "pas sur ce PC"), (99999, "introuvable")):
            with self.assertRaises(damos_bib.ErreurDamos) as e:
                damos_appris.apprendre(self.base, self.d, self.id, fiche)
            self.assertIn(texte, str(e.exception))
        with self.assertRaises(damos_bib.ErreurDamos) as e:                                # ORI et MOD identiques
            damos_appris.apprendre(self.base, self.d, self.id, self.fiche("Stage 1", self.oriA, self.oriA, "Pareil"))
        self.assertIn("identiques", str(e.exception))
        with self.assertRaises(damos_bib.ErreurDamos) as e:                                # le « MOD » est un autre logiciel
            damos_appris.apprendre(self.base, self.d, self.id, self.fiche("Stage 1", self.oriA, self.oriB, "Mélange"))
        self.assertIn("découpage", str(e.exception))
        self.assertEqual(damos_appris.bilan(self.d, self.id)["types"], [])
        with self.assertRaises(damos_bib.ErreurDamos):
            damos_appris.fichiers_fiche(self.base, self.d, self.id, self.f1)                # pas apprise

    def test_fichier_change_oublier_supprimer(self):
        self.peupler()
        damos_appris.apprendre(self.base, self.d, self.id, self.f1)
        damos_appris.apprendre(self.base, self.d, self.id, self.f6)
        chemin = os.path.join(self.d, "f1.mod")
        os.utime(chemin, (1, 1))                                                          # le MOD de la fiche a été remplacé
        self.assertEqual({f["id"]: f["appris"] for f in damos_appris.candidates(self.base, self.d, self.id)["fiches"]}[self.f1], False)
        damos_appris.oublier(self.d, self.id, self.f1)
        self.assertEqual([t["type"] for t in damos_appris.bilan(self.d, self.id)["types"]], ["Stage 1 + DTC off"])
        damos_appris.oublier(self.d, self.id)
        self.assertEqual(damos_appris.bilan(self.d, self.id)["types"], [])
        self.assertTrue(os.path.exists(os.path.join(self.d, "damos", self.id + ".appris.json")))
        damos_bib.supprimer(self.d, self.id)
        self.assertFalse(os.path.exists(os.path.join(self.d, "damos", self.id + ".appris.json")))

    def test_carte_qui_ne_porte_plus_ce_nom(self):
        self.peupler()
        damos_appris.apprendre(self.base, self.d, self.id, self.f1)
        faux = {"cartes": [dict(c) for c in self.p["cartes"]]}
        faux["cartes"][self.ix("CARTE_3_1")]["nom"] = "AUTRE"
        t = damos_appris.bilan(self.d, self.id, faux)["types"][0]
        self.assertEqual([faux["cartes"][c["i"]]["nom"] for c in t["cartes"]], ["CARTE_2_0"])


class RoutesTests(Socle):
    def setUp(self):
        super().setUp()
        import app as outil
        self.o = outil
        t = self.d
        from test_demandes import _base
        self.saved = (outil.FS_DB, outil.FS_FILES, outil.PORTAL_CONFIG_PATH, outil.DATA_DIR, outil.CONFIG_PATH, outil.PROD, outil.DB_PATH)
        outil.FS_DB, outil.FS_FILES = _base(t), os.path.join(t, "fichiers")
        outil.PORTAL_CONFIG_PATH, outil.DATA_DIR, outil.CONFIG_PATH, outil.DB_PATH = os.path.join(t, "c.json"), t, os.path.join(t, "config.json"), self.base
        with open(outil.CONFIG_PATH, "w", encoding="utf-8") as fh:
            json.dump({"secret_key": "x"}, fh)
        outil.PROD = False
        outil._fs_init()
        self.c = outil.app.test_client()
        self.peupler()

    def tearDown(self):
        (self.o.FS_DB, self.o.FS_FILES, self.o.PORTAL_CONFIG_PATH, self.o.DATA_DIR, self.o.CONFIG_PATH, self.o.PROD, self.o.DB_PATH) = self.saved
        super().tearDown()

    def test_parcours(self):
        self.assertEqual(self.c.get(f"/damos/{self.id}/appris").get_json(), {"disponible": True, "types": []})
        d = self.c.post(f"/damos/{self.id}/appris/chercher", json={}).get_json()
        self.assertEqual((len(d["fiches"]), d["ecartees"]["type"]), (3, 2))
        for f in d["fiches"]:
            r = self.c.post(f"/damos/{self.id}/appris/{f['id']}", json={})
            self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        self.assertEqual(self.c.post(f"/damos/{self.id}/appris/{self.f3}", json={}).status_code, 400)
        b = self.c.get(f"/damos/{self.id}/appris").get_json()
        self.assertEqual([(t["type"], len(t["fiches"]), len(t["cartes"])) for t in b["types"]], [("E85 / Flexfuel", 2, 3), ("Stage 1 + DTC off", 1, 1)])
        # reporter le travail d'une fiche apprise sur un fichier à modifier
        sha = self.c.post(f"/damos/{self.id}/analyser", data={"fichier": (io.BytesIO(self.oriB), "client.bin")}, content_type="multipart/form-data").get_json()["cible"]["sha"]
        plan = self.c.post(f"/damos/{self.id}/report?cible={sha}", data={"fiche": str(self.f1)}, content_type="multipart/form-data")
        self.assertEqual(plan.status_code, 200, plan.get_data(as_text=True))
        plan = plan.get_json()
        self.assertEqual((plan["ori"]["nom"], sorted(self.p["cartes"][x["i"]]["nom"] for x in plan["cartes"]), {x["etat"] for x in plan["cartes"]}),
                         ("ORI de « Clio A »", ["CARTE_2_0", "CARTE_3_1"], {"identique"}))
        fait = self.c.post(f"/damos/{self.id}/report/appliquer?cible={sha}", json={"ori": plan["ori"]["sha"], "mod": plan["mod"]["sha"], "cartes": [x["i"] for x in plan["cartes"]]}).get_json()
        self.assertEqual((fait["cartes"], fait["cellules"]), (2, 3))
        for corps in ({"fiche": str(self.f3)}, {"fiche": "abc"}, {"fiche": "99999"}):
            self.assertEqual(self.c.post(f"/damos/{self.id}/report?cible={sha}", data=corps, content_type="multipart/form-data").status_code, 400, corps)
        r = self.c.post(f"/damos/{self.id}/appris/oublier", json={"id": self.f6}).get_json()
        self.assertEqual([t["type"] for t in r["types"]], ["E85 / Flexfuel"])
        self.assertEqual(self.c.post(f"/damos/{self.id}/appris/oublier", json={}).get_json()["types"], [])
        self.assertEqual(self.c.post("/damos/zzzz/appris/oublier", json={}).status_code, 400)

    def test_rien_en_ligne(self):
        damos_appris.apprendre(self.base, self.d, self.id, self.f1)
        self.o.PROD = True
        self.o.equipe.init_db(self.o.FS_DB)
        with open(self.o.CONFIG_PATH, "w", encoding="utf-8") as fh:
            json.dump({"secret_key": "x", "damos_en_ligne": True}, fh)
        with self.c.session_transaction() as s:
            s["tech_id"] = self.o.equipe.creer(self.o.FS_DB, "damien", "Damien", "admin", "admin-solide-1")
        self.assertEqual(self.c.get(f"/damos/{self.id}/appris").get_json(), {"disponible": False, "types": []})
        for url in (f"/damos/{self.id}/appris/chercher", f"/damos/{self.id}/appris/{self.f1}", f"/damos/{self.id}/appris/oublier"):
            self.assertEqual(self.c.post(url, json={}).status_code, 403, url)
        sha = self.c.post(f"/damos/{self.id}/analyser", data={"fichier": (io.BytesIO(self.oriB), "client.bin")}, content_type="multipart/form-data").get_json()["cible"]["sha"]
        r = self.c.post(f"/damos/{self.id}/report?cible={sha}", data={"fiche": str(self.f1)}, content_type="multipart/form-data")
        self.assertEqual((r.status_code, "PC de l'atelier" in r.get_json()["error"]), (400, True))

    def test_page(self):
        page = self.c.get("/").get_data(as_text=True)
        for attendu in ('id="dm_appris_bloc"', 'id="dm_appris_chercher"', 'id="dm_appris_type"', 'id="dm_appris_bilan"'):
            self.assertIn(attendu, page)
        with open(os.path.join(ROOT, "static", "app.js"), encoding="utf-8") as fh:
            js = fh.read()
        for attendu in ("async function dmApprisChercher()", "async function dmApprisLancer()", "/appris/chercher", "data-appris-reporter=", "appris && !appris.has("):
            self.assertIn(attendu, js)


if __name__ == "__main__":
    unittest.main()
