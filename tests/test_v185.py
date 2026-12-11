"""Tests v1.85 — travaux gardés : un travail reporté est gardé (ORI, MOD, cartes cochées, façons) pour les fichiers suivants."""
import io
import json
import os
import struct
import sys
import tempfile
import unittest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(__file__))

import damos_bib
import damos_travaux
import fabrique_ols as fab
from test_demandes import _base, _client, _creer


class Socle(unittest.TestCase):
    """Le travail est fait sur la version A (deux cartes retouchées) ; les fichiers à modifier sont des versions B et C."""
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
        self.id = self.c.post("/damos/importer", data={"fichier": (io.BytesIO(fab.projet(self.cartes, self.ori)), "p.ols")}, content_type="multipart/form-data").get_json()["id"]
        self.p = damos_bib.charger(self.d, self.id)
        self.ix = lambda nom: next(k for k, c in enumerate(self.p["cartes"]) if c["nom"] == nom)
        self.i1, self.i2 = self.ix("CARTE_0_0"), self.ix("CARTE_3_1")
        mod = bytearray(self.ori)
        for i, plus in ((self.i1, 64), (self.i2, 32)):
            a = self.p["cartes"][i]["adresse"]
            struct.pack_into(">h", mod, a, struct.unpack_from(">h", self.ori, a)[0] + plus)
        self.mod = bytes(mod)
        self.B, self.decB = fab.deplacer(self.ori, self.blocs, [1, 0, 2, 3, 5, 4])
        self.C, self.decC = fab.deplacer(self.ori, self.blocs, [5, 4, 3, 2, 1, 0])
        self.sha = self.deposer(self.B, "clientB.bin")

    def tearDown(self):
        (self.o.FS_DB, self.o.FS_FILES, self.o.PORTAL_CONFIG_PATH, self.o.DATA_DIR, self.o.CONFIG_PATH, self.o.PROD) = self.saved
        self.tmp.cleanup()

    def deposer(self, contenu, nom):
        return self.c.post(f"/damos/{self.id}/analyser", data={"fichier": (io.BytesIO(contenu), nom)}, content_type="multipart/form-data").get_json()["cible"]["sha"]

    def plan(self, sha=None, **form):
        data = form or {"ori": (io.BytesIO(self.ori), "Clio_ORI.bin"), "mod": (io.BytesIO(self.mod), "Clio_Stage1.bin")}
        r = self.c.post(f"/damos/{self.id}/report?cible={sha or self.sha}", data=data, content_type="multipart/form-data")
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True)[:300])
        return r.get_json()

    def appliquer(self, plan, cartes, sha=None, **corps):
        r = self.c.post(f"/damos/{self.id}/report/appliquer?cible={sha or self.sha}", json={"ori": plan["ori"]["sha"], "mod": plan["mod"]["sha"], "cartes": cartes} | corps)
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True)[:300])
        return r.get_json()

    def valeur(self, sha, i, fichier, dec):
        a = self.p["cartes"][i]["adresse"]
        modifs = damos_bib.lire_modifs(self.d, self.id, sha)
        vraie = a + fab.decalage_de(self.blocs, dec, a)
        return struct.unpack(">h", modifs.get(vraie, fichier[vraie:vraie + 2]))[0]


class TravauxTests(Socle):
    def test_le_travail_reporte_est_garde_puis_rejoue_sur_un_autre_fichier(self):
        self.o.equipe.init_db(self.o.FS_DB)
        self.o.equipe.creer(self.o.FS_DB, "damien", "Damien", "admin", "admin-solide-1")
        with self.c.session_transaction() as s:
            s["tech_id"] = self.o.equipe.creer(self.o.FS_DB, "victor", "Victor", "technicien", "tech-solide-12")
        plan = self.plan()
        self.assertEqual((plan["source"], plan["travail"], sorted(x["i"] for x in plan["cartes"])), ("fichiers", None, sorted([self.i1, self.i2])))
        fait = self.appliquer(plan, [self.i1], mode="auto", modes={str(self.i1): "ecart"},
                              garder={"nom": "Clio Stage 1", "nom_ori": "Clio_ORI.bin", "nom_mod": "Clio_Stage1.bin"})
        t = fait["travail"]
        self.assertEqual((t["nom"], t["cartes"], t["modes"], t["mode"], t["nom_ori"], t["nom_mod"], t["reports"], t["cree_par"]),
                         ("Clio Stage 1", ["CARTE_0_0"], {"CARTE_0_0": "ecart"}, "auto", "Clio_ORI.bin", "Clio_Stage1.bin", 1, "Victor"))
        self.assertEqual([x["id"] for x in self.c.get(f"/damos/{self.id}/travaux").get_json()["travaux"]], [t["id"]])
        j = next(x for x in self.o.equipe.journal(self.o.FS_DB) if x["action"] == "Damos : travail reporté sur un fichier")
        self.assertIn("travail gardé « Clio Stage 1 »", j["detail"])
        # 48 h plus tard : plus rien du dépôt ; un autre véhicule (version C) arrive
        cibles = os.path.join(self.d, "damos", "cibles")
        for f in os.listdir(cibles):
            os.remove(os.path.join(cibles, f))
        damos_bib._cibles.clear()
        shaC = self.deposer(self.C, "clientC.bin")
        plan = self.plan(shaC, travail=t["id"])
        self.assertEqual((plan["source"], plan["travail"]["id"], plan["travail"]["choix"], plan["ori"]["nom"], plan["mod"]["nom"]),
                         ("travail", t["id"], {"cartes": [self.i1], "modes": {str(self.i1): "ecart"}, "mode": "auto"}, "Clio_ORI.bin", "Clio_Stage1.bin"))
        fait = self.appliquer(plan, plan["travail"]["choix"]["cartes"], shaC, modes=plan["travail"]["choix"]["modes"], garder={"nom": ""})
        self.assertEqual((fait["cartes"], fait["travail"]["reports"], fait["travail"]["nom"], len(self.c.get(f"/damos/{self.id}/travaux").get_json()["travaux"])), (1, 2, "Clio Stage 1", 1))
        a = self.p["cartes"][self.i1]["adresse"]
        self.assertEqual(self.valeur(shaC, self.i1, self.C, self.decC), struct.unpack_from(">h", self.ori, a)[0] + 64)       # le travail est bien écrit dans le fichier C
        self.assertEqual(self.valeur(shaC, self.i2, self.C, self.decC), struct.unpack_from(">h", self.ori, self.p["cartes"][self.i2]["adresse"])[0])   # la carte non cochée ne bouge pas

    def test_le_meme_couple_depose_de_nouveau_retrouve_son_travail(self):
        plan = self.plan()
        self.appliquer(plan, [self.i1, self.i2], garder={"nom": "Deux cartes"})
        plan = self.plan()                                                                # mêmes ORI et MOD choisis à la main
        self.assertEqual((plan["source"], plan["travail"]["nom"], sorted(plan["travail"]["choix"]["cartes"])), ("fichiers", "Deux cartes", sorted([self.i1, self.i2])))
        fait = self.appliquer(plan, [self.i2])                                            # sans « garder » : rien n'est touché
        self.assertIsNone(fait["travail"])
        self.assertEqual(self.c.get(f"/damos/{self.id}/travaux").get_json()["travaux"][0]["cartes"], ["CARTE_0_0", "CARTE_3_1"])

    def test_garder_les_retouches_en_cours(self):
        self.assertEqual(self.c.post(f"/damos/{self.id}/travaux?cible={self.sha}", json={"nom": "x"}).status_code, 400)       # rien à garder
        z = self.c.get(f"/damos/{self.id}/carte/{self.i2}?cible={self.sha}").get_json()["valeurs"]["z_cible"]
        self.c.post(f"/damos/{self.id}/carte/{self.i2}/modifier?cible={self.sha}", json={"cellules": [[0, 0, z[0][0] + 1.0], [0, 1, z[0][1] + 1.0]]})
        r = self.c.post(f"/damos/{self.id}/travaux?cible={self.sha}", json={"nom": "", "fichier": "C:\\\\x\\\\clientB.bin"})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True)[:300])
        t = r.get_json()["travail"]
        self.assertEqual((t["nom"], t["cartes"], t["nom_ori"], t["nom_mod"], t["sha_ori"]), ("clientB", ["CARTE_3_1"], "clientB.bin", "clientB_retouches.bin", self.sha))
        shaC = self.deposer(self.C, "clientC.bin")
        plan = self.plan(shaC, travail=t["id"])
        self.assertEqual(([(x["i"], x["cellules"], x["etat"]) for x in plan["cartes"]], plan["travail"]["choix"]["cartes"]), ([(self.i2, 2, "identique")], [self.i2]))

    def test_renommer_supprimer_erreurs(self):
        plan = self.plan()
        t = self.appliquer(plan, [self.i1], garder={"nom": "A"})["travail"]
        self.assertEqual(self.c.post(f"/damos/travaux/{t['id']}", json={"nom": "  Clio E85  "}).get_json()["travail"]["nom"], "Clio E85")
        self.assertEqual(self.c.post(f"/damos/travaux/{t['id']}", json={"nom": ""}).get_json()["travail"]["nom"], "Clio E85")
        chemin = os.path.join(self.d, "damos", "travaux", t["id"])
        self.assertEqual(sorted(os.listdir(chemin)), ["mod.bin.gz", "ori.bin.gz", "travail.json"])
        ori2, cartes2, _ = fab.calibration(1, False)                                      # un second Damos, d'un autre calculateur
        autre = self.c.post("/damos/importer", data={"fichier": (io.BytesIO(fab.projet(cartes2, ori2)), "autre.ols")}, content_type="multipart/form-data").get_json()["id"]
        sha2 = self.c.post(f"/damos/{autre}/analyser", data={"fichier": (io.BytesIO(ori2), "o.bin")}, content_type="multipart/form-data").get_json()["cible"]["sha"]
        r = self.c.post(f"/damos/{autre}/report?cible={sha2}", data={"travail": t["id"]}, content_type="multipart/form-data")
        self.assertEqual((r.status_code, "autre Damos" in r.get_json()["error"]), (400, True))
        self.assertEqual(self.c.get(f"/damos/{autre}/travaux").get_json()["travaux"], [])
        with open(os.path.join(chemin, "mod.bin.gz"), "wb") as fh:
            fh.write(b"abime")
        r = self.c.post(f"/damos/{self.id}/report?cible={self.sha}", data={"travail": t["id"]}, content_type="multipart/form-data")
        self.assertEqual((r.status_code, "illisibles" in r.get_json()["error"]), (400, True))
        self.assertEqual(self.c.post(f"/damos/travaux/{t['id']}/supprimer", json={}).status_code, 200)
        self.assertEqual((os.path.exists(chemin), self.c.get(f"/damos/{self.id}/travaux").get_json()["travaux"]), (False, []))
        for url in (f"/damos/travaux/{t['id']}", f"/damos/travaux/{t['id']}/supprimer", "/damos/travaux/..%2F..%2Fx/supprimer"):
            self.assertEqual(self.c.post(url, json={}).status_code, 404, url)
        self.assertEqual(self.c.post(f"/damos/{self.id}/report?cible={self.sha}", data={"travail": "zzz"}, content_type="multipart/form-data").status_code, 400)
        with self.assertRaises(damos_bib.ErreurDamos):
            damos_travaux.garder(self.d, self.id, self.sha, self.sha)                     # ORI et MOD identiques
        with self.assertRaises(damos_bib.ErreurDamos):
            damos_travaux.garder(self.d, self.id, self.sha, damos_bib.deposer_cible(self.d, self.B[:-4]))

    def test_fermeture_en_ligne_et_effacement_d_un_client(self):
        cid = _client(self.o.FS_DB)
        did = _creer(self.o.FS_DB, self.o.FS_FILES, cid, fichier_nom="c.bin", contenu=self.ori)
        sha_ori = self.c.post(f"/fs/demandes/{did}/damos", json={}).get_json()["cible"]["sha"]         # l'ORI du travail vient d'une demande
        t = damos_travaux.garder(self.d, self.id, sha_ori, damos_bib.deposer_cible(self.d, self.mod), "Du client", cartes=[self.i1])
        autre = damos_travaux.garder(self.d, self.id, self.sha, damos_bib.deposer_cible(self.d, self.B[:-1] + b"\x01"), "De l'atelier")
        self.assertEqual(t["demande"]["did"], did)
        r = self.c.post("/clients/supprimer", json={"id": cid, "confirmation": "SUPPRIMER"}).get_json()
        self.assertEqual((r["projets"], [x["id"] for x in damos_travaux.lister(self.d)]), (1, [autre["id"]]))
        self.o.PROD = True
        self.o.equipe.init_db(self.o.FS_DB)
        with self.c.session_transaction() as s:
            s["tech_id"] = self.o.equipe.creer(self.o.FS_DB, "victor", "Victor", "technicien", "tech-solide-12")
        self.assertEqual(self.c.get(f"/damos/{self.id}/travaux").get_json(), {"travaux": []})
        for url in (f"/damos/{self.id}/travaux?cible={self.sha}", f"/damos/travaux/{autre['id']}", f"/damos/travaux/{autre['id']}/supprimer"):
            self.assertEqual(self.c.post(url, json={}).status_code, 403, url)

    def test_page(self):
        page = self.c.get("/").get_data(as_text=True)
        self.assertIn('id="dm_trav"', page)
        with open(os.path.join(ROOT, "static", "app.js"), encoding="utf-8") as fh:
            js = fh.read()
        for attendu in ("async function dmTravauxCharger()", "async function dmTravailReporter(tid)", 'id="dm_rep_garder" checked', 'id="dm_garder_travail"', "data-trav-reporter="):
            self.assertIn(attendu, js)


if __name__ == "__main__":
    unittest.main()
