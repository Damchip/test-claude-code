"""Tests v1.87 — favoris par prestation : des noms de cartes rangés sous une prestation, valables pour tous les Damos."""
import json
import os
import sys
import tempfile
import unittest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(__file__))

import catalogue
import damos_bib
import damos_favoris
import fabrique_ols as fab
from test_demandes import _base, _client, _creer


class FavorisTests(unittest.TestCase):
    def setUp(self):
        import app as outil
        self.o = outil
        self.tmp = tempfile.TemporaryDirectory()
        t = self.d = self.tmp.name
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
        self.id = damos_bib.importer(self.d, "p.ols", fab.projet(self.cartes, self.ori))["id"]
        self.p = damos_bib.charger(self.d, self.id)
        self.ix = lambda nom, p=None: next(k for k, c in enumerate((p or self.p)["cartes"]) if c["nom"] == nom)

    def tearDown(self):
        (self.o.FS_DB, self.o.FS_FILES, self.o.PORTAL_CONFIG_PATH, self.o.DATA_DIR, self.o.CONFIG_PATH, self.o.PROD) = self.saved
        self.tmp.cleanup()

    def test_prestations_du_catalogue_seulement(self):
        self.assertEqual(damos_favoris.prestations()[:4], ["Stage 1", "E85 / Flexfuel", "Vmax off", "DTC off"])
        self.assertEqual(sorted(damos_favoris.prestations()), sorted(catalogue.TYPES_AUTO))
        for mauvaise in ("FAP off", "", None, "stage 1", 3):
            with self.assertRaises(damos_bib.ErreurDamos, msg=repr(mauvaise)):
                damos_favoris.marquer(self.d, self.p, mauvaise, [0])
        for cartes in ([], None, [len(self.p["cartes"])], [-1], ["0"], [True], list(range(damos_favoris.LOT_MAX + 1))):
            with self.assertRaises(damos_bib.ErreurDamos, msg=repr(cartes)[:40]):
                damos_favoris.marquer(self.d, self.p, "Stage 1", cartes)
        self.assertEqual(damos_favoris.lire(self.d), {})

    def test_mettre_et_retirer(self):
        a, b, c = self.ix("CARTE_3_1"), self.ix("CARTE_0_0"), self.ix("CARTE_1_0")
        e = damos_favoris.marquer(self.d, self.p, "Stage 1", [a, b])
        self.assertEqual((e["favoris"]["Stage 1"], e["favoris"]["E85 / Flexfuel"], e["noms"]["Stage 1"], e["prestations"]), (sorted([a, b]), [], 2, damos_favoris.prestations()))
        e = damos_favoris.marquer(self.d, self.p, "Stage 1", [a, c])                     # déjà là : pas de doublon
        self.assertEqual((e["favoris"]["Stage 1"], damos_favoris.lire(self.d)), (sorted([a, b, c]), {"Stage 1": ["CARTE_3_1", "CARTE_0_0", "CARTE_1_0"]}))
        damos_favoris.marquer(self.d, self.p, "E85 / Flexfuel", [a])                     # une carte peut être favorite de deux prestations
        e = damos_favoris.marquer(self.d, self.p, "Stage 1", [a, b], garder=False)
        self.assertEqual((e["favoris"]["Stage 1"], e["favoris"]["E85 / Flexfuel"]), ([c], [a]))
        e = damos_favoris.marquer(self.d, self.p, "Stage 1", [c], garder=False)
        self.assertEqual((e["favoris"]["Stage 1"], damos_favoris.lire(self.d)), ([], {"E85 / Flexfuel": ["CARTE_3_1"]}))

    def test_un_favori_suit_le_nom_dans_tous_les_damos(self):
        damos_favoris.marquer(self.d, self.p, "Stage 1", [self.ix("CARTE_3_1"), self.ix("CARTE_0_0")])
        # une autre version du logiciel : mêmes noms, autres places, une carte en moins
        B, _ = fab.deplacer(self.ori, self.blocs, [2, 0, 1, 5, 3, 4])
        cartes = [c for c in self.cartes if c["nom"] != "CARTE_0_0"]
        autre = damos_bib.importer(self.d, "v2.ols", fab.projet(cartes, B))["id"]
        self.assertNotEqual(autre, self.id)
        q = damos_bib.charger(self.d, autre)
        self.assertEqual(damos_favoris.etat(self.d, q)["favoris"]["Stage 1"], [self.ix("CARTE_3_1", q)])
        self.assertEqual(damos_favoris.etat(self.d, q)["noms"]["Stage 1"], 2)
        damos_bib.supprimer(self.d, self.id)                                             # les favoris ne sont pas ceux d'un seul Damos
        self.assertEqual(damos_favoris.etat(self.d, q)["favoris"]["Stage 1"], [self.ix("CARTE_3_1", q)])

    def test_fichier_abime_ou_prestation_retiree(self):
        chemin = os.path.join(self.d, "damos", "favoris.json")
        for contenu in ("{", "[1]", json.dumps({"Stage 1": "x", "FAP off": ["CARTE_3_1"], "Vmax off": ["CARTE_3_1", 4, None]})):
            with open(chemin, "w", encoding="utf-8") as fh:
                fh.write(contenu)
            e = damos_favoris.etat(self.d, self.p)
            self.assertEqual(sorted(e["favoris"]), sorted(damos_favoris.prestations()))
            self.assertNotIn("FAP off", e["favoris"])
            self.assertNotIn("FAP off", damos_favoris.lire(self.d))
        self.assertEqual(e["favoris"]["Vmax off"], [self.ix("CARTE_3_1")])

    def test_routes(self):
        a = self.ix("CARTE_3_1")
        r = self.c.get(f"/damos/{self.id}/favoris").get_json()
        self.assertEqual((r["prestations"][0], r["favoris"]["Stage 1"]), ("Stage 1", []))
        r = self.c.post(f"/damos/{self.id}/favoris", json={"prestation": "Stage 1", "cartes": [a]}).get_json()
        self.assertEqual((r["ok"], r["favoris"]["Stage 1"]), (True, [a]))
        self.assertEqual(self.c.get(f"/damos/{self.id}/favoris").get_json()["favoris"]["Stage 1"], [a])
        r = self.c.post(f"/damos/{self.id}/favoris", json={"prestation": "Stage 1", "cartes": [a], "garder": False}).get_json()
        self.assertEqual(r["favoris"]["Stage 1"], [])
        for corps in ({}, {"prestation": "FAP off", "cartes": [a]}, {"prestation": "Stage 1", "cartes": [99999]}, {"prestation": "Stage 1", "cartes": "0"}):
            self.assertEqual(self.c.post(f"/damos/{self.id}/favoris", json=corps).status_code, 400, corps)
        self.assertEqual(self.c.get("/damos/0000000000000000/favoris").status_code, 404)
        # en ligne : comme le reste de l'onglet, seulement si un administrateur a autorisé les Damos
        self.o.PROD = True
        self.o.equipe.init_db(self.o.FS_DB)
        with self.c.session_transaction() as s:
            s["tech_id"] = self.o.equipe.creer(self.o.FS_DB, "victor", "Victor", "technicien", "tech-solide-12")
        self.assertEqual(self.c.get(f"/damos/{self.id}/favoris").status_code, 403)
        self.assertEqual(self.c.post(f"/damos/{self.id}/favoris", json={"prestation": "Stage 1", "cartes": [a]}).status_code, 403)
        with open(self.o.CONFIG_PATH, "w", encoding="utf-8") as fh:
            json.dump({"secret_key": "x", "damos_en_ligne": True}, fh)
        self.assertEqual(self.c.post(f"/damos/{self.id}/favoris", json={"prestation": "Stage 1", "cartes": [a]}).get_json()["favoris"]["Stage 1"], [a])

    def test_les_prestations_de_la_demande(self):
        self.assertEqual(catalogue.types_de("vl", ["e85", "stage1", "e85", "clonage", "inconnu", None]), ["E85 / Flexfuel", "Stage 1"])
        self.assertEqual((catalogue.types_de("vl", []), catalogue.types_de("zz", ["stage1"]), catalogue.types_de(None, None)), ([], [], []))
        cid = _client(self.o.FS_DB)
        did = _creer(self.o.FS_DB, self.o.FS_FILES, cid, fichier_nom="c.bin", contenu=self.ori)
        d = self.c.post(f"/fs/demandes/{did}/damos", json={}).get_json()
        attendu = catalogue.types_de(self.o.demandes.get(self.o.FS_DB, did)["categorie"], self.o.demandes.get(self.o.FS_DB, did)["prestations"])
        self.assertTrue(attendu)
        self.assertEqual(d["demande"]["types"], attendu)
        r = self.c.post(f"/damos/{self.id}/analyser", data={"sha": d["cible"]["sha"], "nom": "c.bin"}, content_type="multipart/form-data").get_json()
        self.assertEqual(r["cible"]["demande"]["types"], attendu)

    def test_page(self):
        with open(os.path.join(ROOT, "static", "app.js"), encoding="utf-8") as fh:
            js = fh.read()
        with open(os.path.join(ROOT, "templates", "index.html"), encoding="utf-8") as fh:
            page = fh.read()
        for attendu in ("function dmFavorisPoser", "function dmFavorisPuces", "dm_fav_lot_ok", "dm_fav_lot_retirer", "favs && !favs.has(l[DM_C.i])", "dmFavorisCharger();"):
            self.assertIn(attendu, js)
        for attendu in ('id="dm_favoris"', 'id="dm_fav_demande"'):
            self.assertIn(attendu, page)


if __name__ == "__main__":
    unittest.main()
