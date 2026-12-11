"""Tests v1.90 — les tables que chaque fiche touche, nommées par le Damos le plus ressemblant (sans IA, PC seulement)."""
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(__file__))

import damos_appris
import damos_bib
import damos_fiches
import fabrique_ols as fab
from matcher import db
from test_v177 import Socle


class FichesTests(Socle):
    def setUp(self):
        super().setUp()
        self.peupler()
        self.lire = lambda i: damos_fiches.reconnaitre(self.base, self.d, i)

    def test_avant_toute_lecture(self):
        e = damos_fiches.etat(self.base, self.d)
        self.assertEqual((e["total"], e["hors_catalogue"], e["sans_fichiers"], e["lisibles"], sorted(e["a_faire"]), e["reconnues"], e["sans_damos"], e["damos"]),
                         (7, 2, 1, 4, sorted([self.f1, self.f2, self.f4, self.f6]), [], [], 1))

    def test_fiche_du_meme_calculateur(self):
        e = self.lire(self.f1)
        self.assertEqual((e["niveau"], e["damos"], e["type"], e["label"], e["raison"], e["score"] >= damos_appris.SCORE_MIN), ("sur", self.id, "E85 / Flexfuel", "Clio A", "", True))
        self.assertEqual(sorted((c["nom"], c["cellules"]) for c in e["cartes"]), [("CARTE_2_0", 1), ("CARTE_3_1", 2)])
        self.assertEqual({c["desc"] for c in e["cartes"]}, {self.p["cartes"][self.ix(n)]["desc"] for n in ("CARTE_2_0", "CARTE_3_1")})
        self.assertEqual(e["cartes"][0]["nom"], "CARTE_3_1")                              # la plus touchée d'abord
        e = self.lire(self.f2)                                                            # autre version du logiciel : les cartes ont bougé
        self.assertEqual((e["niveau"], sorted(c["nom"] for c in e["cartes"])), ("sur", ["CARTE_1_0", "CARTE_3_1"]))
        self.assertEqual(damos_appris.lire(self.d, self.id)["fiches"], {})                # l'apprentissage du Damos n'est pas touché
        json.dumps(damos_fiches.lire(self.d), allow_nan=False)

    def test_rien_n_est_devine_sans_damos(self):
        avec = mock.Mock(side_effect=AssertionError("fiche passée dans un Damos qui ne lui ressemble pas"))
        with mock.patch.object(damos_appris, "lire_fiche", avec):
            e = self.lire(self.f4)
            self.assertEqual((e["niveau"], e["damos"], e["cartes"], e["raison"], e["score"] < damos_fiches.SEUIL_MODELE),
                             (None, None, [], "Aucun Damos de la bibliothèque ne ressemble à ce fichier.", True))
            with mock.patch.object(damos_appris, "ressemblance", return_value=damos_fiches.SEUIL_MODELE - 1):
                self.assertEqual(self.lire(self.f1)["niveau"], None)
            damos_bib.supprimer(self.d, self.id)
            self.assertEqual(self.lire(self.f1)["raison"], "La bibliothèque de Damos est vide.")
        for mauvaise in (self.f3, self.f5, self.f7, 99999):                               # hors catalogue, sans fichiers, inconnue
            with self.assertRaises(damos_bib.ErreurDamos, msg=mauvaise):
                self.lire(mauvaise)
        self.assertNotIn(str(self.f3), damos_fiches.lire(self.d)["fiches"])

    def test_calculateur_parent_par_ressemblance(self):
        with mock.patch.object(damos_appris, "ressemblance", return_value=30):
            e = self.lire(self.f1)
        self.assertEqual((e["niveau"], e["score"], sorted(c["nom"] for c in e["cartes"])), ("modele", 30, ["CARTE_2_0", "CARTE_3_1"]))
        with mock.patch.object(damos_appris, "ressemblance", return_value=damos_appris.SCORE_MIN):
            self.assertEqual(self.lire(self.f1)["niveau"], "sur")
        # le meilleur Damos est choisi parmi plusieurs
        B = damos_bib.importer(self.d, "b.ols", fab.projet(self.cartes, self.oriB))["id"]
        with mock.patch.object(damos_appris, "ressemblance", side_effect=lambda d, ident, chemin: 80 if ident == B else 60):
            e = self.lire(self.f2)
            self.assertEqual((e["damos"], e["score"]), (B, 80))
        # le plus ressemblant ne nomme rien (il ne décrit pas les cartes touchées) : le suivant est essayé
        C = damos_bib.importer(self.d, "c.ols", fab.projet(self.cartes[:3], self.oriA))["id"]
        with mock.patch.object(damos_appris, "ressemblance", side_effect=lambda d, ident, chemin: 90 if ident == C else 40 if ident == self.id else 0):
            e = self.lire(self.f1)
            self.assertEqual((e["damos"], e["score"], e["niveau"], e["raison"]), (self.id, 40, "modele", ""))

    def test_bilan_et_remise_a_faire(self):
        for i in (self.f1, self.f2, self.f4, self.f6):
            self.lire(i)
        e = damos_fiches.etat(self.base, self.d)
        self.assertEqual((e["a_faire"], [x["label"] for x in e["reconnues"]], e["sans_damos"]),
                         ([], ["Clio A", "Clio B", "Golf"], [{"plateforme": "plateforme non renseignée", "fiches": 1}]))
        e85 = next(t for t in e["tables"] if t["type"] == "E85 / Flexfuel")
        self.assertEqual((e85["fiches"], [(c["nom"], c["fiches"]) for c in e85["cartes"]]), (2, [("CARTE_3_1", 2), ("CARTE_1_0", 1), ("CARTE_2_0", 1)]))
        self.assertEqual([t["type"] for t in e["tables"]], ["E85 / Flexfuel", "Stage 1 + DTC off"])
        # un MOD remplacé : la fiche est à relire ; un Damos de plus dans la bibliothèque : toutes le sont
        s = db.get_solution(self.base, self.f6)
        with open(s["solution_file"], "ab") as fh:
            fh.write(b"\x00")
        self.assertEqual(damos_fiches.etat(self.base, self.d)["a_faire"], [self.f6])
        damos_bib.importer(self.d, "b.ols", fab.projet(self.cartes[:10], self.oriB))
        self.assertEqual(sorted(damos_fiches.etat(self.base, self.d)["a_faire"]), sorted([self.f1, self.f2, self.f4, self.f6]))
        damos_fiches.oublier(self.d)
        self.assertEqual(damos_fiches.lire(self.d), {"fiches": {}})

    def test_fiche_illisible_dans_son_damos(self):
        s = db.get_solution(self.base, self.f1)
        with open(s["solution_file"], "wb") as fh:
            fh.write(self.oriA[:len(self.oriA) // 2])                                     # un MOD qui n'est pas la version retouchée de l'ORI
        e = self.lire(self.f1)
        self.assertEqual((e["niveau"], e["cartes"], bool(e["raison"])), (None, [], True))
        etat = damos_fiches.etat(self.base, self.d)
        self.assertEqual(([x["label"] for x in etat["non_lues"]], etat["sans_damos"]), (["Clio A"], []))

    def test_routes_fermees_en_ligne(self):
        import app as outil
        from test_demandes import _base
        saved = (outil.DB_PATH, outil.DATA_DIR, outil.PROD, outil.CONFIG_PATH, outil.FS_DB)
        outil.DB_PATH, outil.DATA_DIR, outil.PROD, outil.CONFIG_PATH, outil.FS_DB = self.base, self.d, False, os.path.join(self.d, "config.json"), _base(self.d)
        with open(outil.CONFIG_PATH, "w", encoding="utf-8") as fh:
            json.dump({"secret_key": "x"}, fh)
        try:
            c = outil.app.test_client()
            self.assertEqual((c.get("/solutions/tables").get_json()["disponible"], len(c.get("/solutions/tables").get_json()["a_faire"])), (True, 4))
            r = c.post(f"/solutions/tables/{self.f1}", json={}).get_json()
            self.assertEqual((r["ok"], r["niveau"], r["cartes"]), (True, "sur", 2))
            self.assertEqual(c.post(f"/solutions/tables/{self.f3}", json={}).status_code, 400)
            self.assertEqual(len(c.get("/solutions/tables").get_json()["reconnues"]), 1)
            outil.PROD = True
            outil.equipe.init_db(outil.FS_DB)
            outil.equipe.creer(outil.FS_DB, "damien", "Damien", "admin", "admin-solide-1")
            with c.session_transaction() as s:
                s["tech_id"] = 1
            with mock.patch.object(damos_fiches, "reconnaitre", mock.Mock(side_effect=AssertionError("base lue en ligne"))), \
                    mock.patch.object(damos_fiches, "etat", mock.Mock(side_effect=AssertionError("base lue en ligne"))), \
                    mock.patch.object(damos_fiches, "oublier", mock.Mock(side_effect=AssertionError("effacé en ligne"))):
                self.assertEqual(c.get("/solutions/tables").get_json(), {"disponible": False})
                for r in (c.post(f"/solutions/tables/{self.f1}", json={}), c.post("/solutions/tables/oublier", json={})):
                    self.assertEqual(r.status_code, 403)
        finally:
            outil.DB_PATH, outil.DATA_DIR, outil.PROD, outil.CONFIG_PATH, outil.FS_DB = saved
        self.assertEqual(len(damos_fiches.lire(self.d)["fiches"]), 1)                     # « oublier » n'a rien effacé en ligne

    def test_page(self):
        with open(os.path.join(ROOT, "static", "app.js"), encoding="utf-8") as fh:
            js = fh.read()
        with open(os.path.join(ROOT, "templates", "index.html"), encoding="utf-8") as fh:
            page = fh.read()
        for attendu in ("function stLancer", "/solutions/tables/${id}", "par ressemblance", "stCharger();"):
            self.assertIn(attendu, js)
        for attendu in ('id="st_bloc"', "Sans IA"):
            self.assertIn(attendu, page)


if __name__ == "__main__":
    unittest.main()
