"""Tests v1.76 — reporter un travail existant (ORI + MOD d'un autre fichier) sur le fichier à modifier."""
import io
import json
import os
import struct
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(__file__))

import damos_bib
import fabrique_ols as fab
from matcher import damos


class ReportTests(unittest.TestCase):
    """Le travail a été fait sur la version A du logiciel ; le fichier à modifier est une version B (blocs rangés
    autrement, et une carte dont les valeurs de départ ne sont pas les mêmes)."""
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.d = self.tmp.name
        damos_bib._projets.clear()
        damos_bib._cibles.clear()
        self.oriA, self.cartes, self.blocs = fab.calibration()
        self.id = damos_bib.importer(self.d, "p.ols", fab.projet(self.cartes, self.oriA))["id"]
        self.p = damos_bib.charger(self.d, self.id)
        ix = lambda nom: next(k for k, c in enumerate(self.p["cartes"]) if c["nom"] == nom)
        self.i1, self.i2, self.i3 = ix("CARTE_3_1"), ix("CARTE_1_0"), ix("COURBE_2_1")
        self.iv = next(k for k, c in enumerate(self.p["cartes"]) if c["type"] == "valeur" and c["taille"] == 2)
        adr = lambda i: self.p["cartes"][i]["adresse"]
        # MOD A : +1,0 et +2,0 sur deux cellules de CARTE_3_1, +10 % sur une cellule de CARTE_1_0, une courbe et une valeur changées
        mod = bytearray(self.oriA)
        self.b1 = struct.unpack_from(">2h", self.oriA, adr(self.i1))
        struct.pack_into(">2h", mod, adr(self.i1), self.b1[0] + 32, self.b1[1] + 64)
        self.b2 = struct.unpack_from(">h", self.oriA, adr(self.i2))[0]
        struct.pack_into(">h", mod, adr(self.i2), self.b2 + 100)
        mod[adr(self.i3)] ^= 0x04
        struct.pack_into(">H", mod, adr(self.iv), 1234)
        mod[0x100:0x104] = b"\x12\x34\x56\x78"                                           # un « checksum », hors de toute carte
        self.modA = bytes(mod)
        # fichier à modifier : version B
        B, self.dec = fab.deplacer(self.oriA, self.blocs, [2, 0, 1, 5, 3, 4])
        self.vrai = lambda a: a + fab.decalage_de(self.blocs, self.dec, a)
        B = bytearray(B)
        struct.pack_into(">h", B, self.vrai(adr(self.i2)), self.b2 + 40)                   # CARTE_1_0 ne part pas de la même valeur
        struct.pack_into(">h", B, self.vrai(adr(self.i1)) + 20, 77)                        # CARTE_3_1 diffère ailleurs que là où le MOD touche
        self.B = bytes(B)
        self.sha, self.shaO, self.shaM = (damos_bib.deposer_cible(self.d, x) for x in (self.B, self.oriA, self.modA))
        _, _, self.r = damos_bib.analyser(self.d, self.id, self.sha)

    def tearDown(self):
        self.tmp.cleanup()

    def test_plan(self):
        plan = damos_bib.plan_report(self.d, self.id, self.sha, self.shaO, self.shaM)
        c = {x["i"]: x for x in plan["cartes"]}
        self.assertEqual(sorted(c), sorted([self.i1, self.i2, self.i3, self.iv]))
        self.assertEqual((plan["mode_source"], plan["hors_cartes"], plan["plages_hors"], plan["non_comparees"]), ("memes_adresses", 4, [[0x100, 0x104]], 0))
        self.assertEqual((c[self.i3]["etat"], c[self.i3]["coche"], c[self.iv]["etat"], c[self.iv]["coche"]), ("identique", True, "identique", True))
        self.assertEqual((c[self.i1]["etat"], c[self.i1]["coche"], c[self.i1]["cellules"], c[self.i1]["differentes_de_la_source"], c[self.i1]["touchees_differentes"]),
                         ("differente", False, 2, 1, 0))
        self.assertEqual((c[self.i2]["etat"], c[self.i2]["touchees_differentes"], c[self.i2]["ecart_max"]), ("differente", 1, 100 * self.p["cartes"][self.i2]["facteur"]))
        json.dumps(plan, allow_nan=False)

    def _brut(self, i, rang=0):
        c = self.p["cartes"][i]
        a = self.r[i]["adresse"] + rang * c["taille"]
        return struct.unpack(">h", damos_bib.lire_modifs(self.d, self.id, self.sha).get(a, self.B[a:a + 2]))[0]

    def test_trois_facons_de_reporter(self):
        for mode, attendu in (("ecart", self.b2 + 40 + 100), ("valeur", self.b2 + 100), ("pct", (self.b2 + 40) * (self.b2 + 100) / self.b2)):
            damos_bib.annuler_modifs(self.d, self.id, self.sha)
            f = damos_bib.reporter(self.d, self.id, self.sha, self.shaO, self.shaM, [self.i1, self.i2, self.i3, self.iv], mode)
            self.assertEqual((f["cartes"], f["cellules"], f["refusees"]), (4, 5, []), mode)
            self.assertEqual((self._brut(self.i1), self._brut(self.i1, 1)), (self.b1[0] + 32, self.b1[1] + 64), mode)      # même départ : les trois façons s'accordent
            self.assertAlmostEqual(self._brut(self.i2), attendu, delta=0.5, msg=mode)
            self.assertEqual(self._brut(self.i1, 10), 77)                                 # la cellule propre à la version B n'est pas touchée
            self.assertEqual(struct.unpack(">H", damos_bib.lire_modifs(self.d, self.id, self.sha)[self.r[self.iv]["adresse"]])[0], 1234)
        self.assertEqual(len(damos_bib.lire_modifs(self.d, self.id, self.sha)), 5)
        self.assertEqual(damos_bib.lire_cible(self.d, self.sha), self.B)                   # le fichier déposé n'a pas bougé

    def test_reporter_deux_fois_ne_cumule_pas(self):
        for _ in range(2):
            damos_bib.reporter(self.d, self.id, self.sha, self.shaO, self.shaM, [self.i2], "pct")
        self.assertAlmostEqual(self._brut(self.i2), (self.b2 + 40) * (self.b2 + 100) / self.b2, delta=0.5)
        damos_bib.modifier(self.d, self.id, self.sha, self.i2, [[0, 0, 1.0], [0, 1, 2.0]])     # retouches à la main, puis report
        damos_bib.reporter(self.d, self.id, self.sha, self.shaO, self.shaM, [self.i2], "ecart")
        self.assertEqual(self._brut(self.i2), self.b2 + 40 + 100)                          # la cellule du report prend sa valeur
        self.assertEqual(self._brut(self.i2, 1) * self.p["cartes"][self.i2]["facteur"], 2.0)   # l'autre retouche reste

    def test_refus(self):
        f = damos_bib.reporter(self.d, self.id, self.sha, self.shaO, self.shaM, [self.i1, 0 if 0 not in (self.i1, self.i2, self.i3, self.iv) else 1, "x", True, self.i1])
        self.assertEqual((f["cartes"], [x["raison"] for x in f["refusees"]]), (1, ["le MOD source ne change pas cette carte"] * 3))
        with self.assertRaises(damos_bib.ErreurDamos):
            damos_bib.reporter(self.d, self.id, self.sha, self.shaO, self.shaM, [self.i1], "au hasard")
        with self.assertRaises(damos_bib.ErreurDamos):
            damos_bib.plan_report(self.d, self.id, self.sha, self.shaO, "e" * 64)
        self.assertEqual(damos_bib.reporter(self.d, self.id, self.sha, self.shaO, self.shaM, None)["cartes"], 0)

    def test_carte_introuvable_deduite_ou_axes_differents(self):
        resultats = [dict(x) for x in self.r]
        resultats[self.i1] = dict(resultats[self.i1], adresse=None, statut=damos.INTROUVABLE)
        resultats[self.i3] = dict(resultats[self.i3], statut=damos.DEDUITE)
        vrai = damos_bib.analyser

        def faux(data_dir, ident, sha):
            p, c, r = vrai(data_dir, ident, sha)
            return (p, c, resultats) if sha == self.sha else (p, c, r)
        with mock.patch.object(damos_bib, "analyser", side_effect=faux):
            plan = {x["i"]: x for x in damos_bib.plan_report(self.d, self.id, self.sha, self.shaO, self.shaM)["cartes"]}
            self.assertEqual((plan[self.i1]["etat"], plan[self.i1]["coche"], plan[self.i3]["etat"], plan[self.i3]["coche"]), ("introuvable", False, "deduite", False))
            f = damos_bib.reporter(self.d, self.id, self.sha, self.shaO, self.shaM, [self.i1, self.i3])
            self.assertEqual((f["cartes"], f["refusees"]), (1, [{"i": self.i1, "raison": "carte non retrouvée dans le fichier à modifier"}]))
        # un axe de la carte n'a pas les mêmes points dans la version B
        B = bytearray(self.B)
        axe = self.vrai(self.p["cartes"][self.i1]["x"]["adresse"])
        struct.pack_into(">H", B, axe + 2, struct.unpack_from(">H", B, axe + 2)[0] + 1)
        sha = damos_bib.deposer_cible(self.d, bytes(B))
        plan = {x["i"]: x for x in damos_bib.plan_report(self.d, self.id, sha, self.shaO, self.shaM)["cartes"]}
        self.assertEqual((plan[self.i1]["etat"], plan[self.i1]["coche"], plan[self.i3]["etat"]), ("axes", False, "identique"))


class RoutesReportTests(unittest.TestCase):
    def setUp(self):
        import app as outil
        self.o = outil
        self.tmp = tempfile.TemporaryDirectory()
        t = self.tmp.name
        from test_demandes import _base
        self.saved = (outil.FS_DB, outil.FS_FILES, outil.PORTAL_CONFIG_PATH, outil.DATA_DIR, outil.CONFIG_PATH, outil.PROD)
        outil.FS_DB, outil.FS_FILES = _base(t), os.path.join(t, "fichiers")
        outil.PORTAL_CONFIG_PATH, outil.DATA_DIR, outil.CONFIG_PATH = os.path.join(t, "c.json"), t, os.path.join(t, "config.json")
        with open(outil.CONFIG_PATH, "w", encoding="utf-8") as fh:
            json.dump({"secret_key": "x"}, fh)
        outil.PROD = False
        outil._fs_init()
        damos_bib._projets.clear()
        damos_bib._cibles.clear()
        self.c = outil.app.test_client()
        self.ori, self.cartes, self.blocs = fab.calibration()
        self.id = self.c.post("/damos/importer", data={"fichier": (io.BytesIO(fab.projet(self.cartes, self.ori)), "p.ols")},
                              content_type="multipart/form-data").get_json()["id"]
        mod = bytearray(self.ori)
        a = self.cartes[0]["adresse"]
        struct.pack_into(">h", mod, a, struct.unpack_from(">h", mod, a)[0] + 32)
        self.mod = bytes(mod)
        self.B, _ = fab.deplacer(self.ori, self.blocs, [1, 0, 2, 3, 5, 4])
        self.sha = self.c.post(f"/damos/{self.id}/analyser", data={"fichier": (io.BytesIO(self.B), "client.bin")},
                               content_type="multipart/form-data").get_json()["cible"]["sha"]

    def tearDown(self):
        (self.o.FS_DB, self.o.FS_FILES, self.o.PORTAL_CONFIG_PATH, self.o.DATA_DIR, self.o.CONFIG_PATH, self.o.PROD) = self.saved
        self.tmp.cleanup()

    def _plan(self, ori=None, mod=None):
        data = {}
        if ori is not None:
            data["ori"] = (io.BytesIO(ori), "travail_ORI.bin")
        if mod is not None:
            data["mod"] = (io.BytesIO(mod), "travail_MOD.bin")
        return self.c.post(f"/damos/{self.id}/report?cible={self.sha}", data=data, content_type="multipart/form-data")

    def test_parcours_et_journal(self):
        self.o.equipe.init_db(self.o.FS_DB)
        self.o.equipe.creer(self.o.FS_DB, "damien", "Damien", "admin", "admin-solide-1")
        with self.c.session_transaction() as s:
            s["tech_id"] = self.o.equipe.creer(self.o.FS_DB, "victor", "Victor", "technicien", "tech-solide-12")
        r = self._plan(self.ori, self.mod)
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        d = r.get_json()
        self.assertEqual((d["ori"]["nom"], d["mod"]["nom"], [(x["i"], x["etat"], x["coche"]) for x in d["cartes"]]), ("travail_ORI.bin", "travail_MOD.bin", [(0, "identique", True)]))
        f = self.c.post(f"/damos/{self.id}/report/appliquer?cible={self.sha}", json={"ori": d["ori"]["sha"], "mod": d["mod"]["sha"], "mode": "ecart", "cartes": [0]})
        self.assertEqual(f.status_code, 200, f.get_data(as_text=True))
        self.assertEqual((f.get_json()["cartes"], f.get_json()["cellules"], f.get_json()["modifs"]["cartes"][0]["i"]), (1, 1, 0))
        fiche = self.c.get(f"/damos/{self.id}/carte/0?cible={self.sha}").get_json()
        self.assertEqual((fiche["retouches"], fiche["valeurs"]["z_cible"][0][0] - fiche["valeurs"]["z_origine"][0][0]), (1, 32 * self.cartes[0]["facteur"]))
        j = next(j for j in self.o.equipe.journal(self.o.FS_DB) if j["action"] == "Damos : travail reporté sur un fichier")
        self.assertEqual((j["technicien"], j["detail"]), ("Victor", "1 carte(s) · 1 cellule(s) · façon « ecart »"))

    def test_erreurs(self):
        self.assertEqual(self._plan(self.ori).status_code, 400)
        self.assertIn("même fichier", self._plan(self.ori, self.ori).get_json()["error"])
        self.assertEqual(self.c.post(f"/damos/{self.id}/report", data={"ori": (io.BytesIO(self.ori), "a"), "mod": (io.BytesIO(self.mod), "b")},
                                     content_type="multipart/form-data").status_code, 400)                      # sans fichier à modifier
        self.assertEqual(self.c.post(f"/damos/{self.id}/report/appliquer?cible={self.sha}", json={"ori": "x", "mod": "y", "cartes": [0]}).status_code, 400)
        d = self._plan(self.ori, self.mod).get_json()
        self.assertEqual(self.c.post(f"/damos/{self.id}/report/appliquer?cible={self.sha}",
                                     json={"ori": d["ori"]["sha"], "mod": d["mod"]["sha"], "mode": "x", "cartes": [0]}).status_code, 400)
        self.o.PROD = True
        self.o.equipe.init_db(self.o.FS_DB)
        with self.c.session_transaction() as s:
            s["tech_id"] = self.o.equipe.creer(self.o.FS_DB, "victor", "Victor", "technicien", "tech-solide-12")
        self.assertEqual(self._plan(self.ori, self.mod).status_code, 403)
        self.assertEqual(self.c.post(f"/damos/{self.id}/report/appliquer?cible={self.sha}", json={}).status_code, 403)

    def test_page(self):
        page = self.c.get("/").get_data(as_text=True)
        for attendu in ('id="dm_report_bloc"', 'id="dm_rep_ori"', 'id="dm_rep_mod"', 'id="dm_rep_plan"'):
            self.assertIn(attendu, page)
        with open(os.path.join(ROOT, "static", "app.js"), encoding="utf-8") as fh:
            js = fh.read()
        for attendu in ("function dmPlanReport()", "/report/appliquer?cible=", '<option value="pct">', "DM_ETATS_REPORT"):
            self.assertIn(attendu, js)


if __name__ == "__main__":
    unittest.main()
