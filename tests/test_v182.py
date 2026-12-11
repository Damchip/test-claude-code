"""Tests v1.82 — projets de travail : fichier, retouches et notes gardés au-delà de 48 h, rattachés à un dossier."""
import io
import json
import os
import sys
import tempfile
import time
import unittest
from unittest import mock

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(__file__))

import damos_bib
import damos_projets
import demandes
import fabrique_a2l as fa
import fabrique_ols as fab
from matcher import dossiers
from test_demandes import _base, _client, _creer


class Socle(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.d = self.tmp.name
        damos_bib._projets.clear()
        damos_bib._cibles.clear()
        self.ori, self.cartes, self.blocs = fab.calibration()
        self.id = damos_bib.importer(self.d, "p.ols", fab.projet(self.cartes, self.ori))["id"]
        self.B, _ = fab.deplacer(self.ori, self.blocs, [2, 0, 1, 5, 3, 4])
        self.sha = damos_bib.deposer_cible(self.d, self.B)
        self.p, _, self.r = damos_bib.analyser(self.d, self.id, self.sha)
        self.i = next(k for k, c in enumerate(self.p["cartes"]) if c["type"] == "carte" and self.r[k]["statut"] == "identique")

    def tearDown(self):
        self.tmp.cleanup()

    def retoucher(self, ligne=0, col=0, valeur=1.0):
        damos_bib.modifier(self.d, self.id, self.sha, self.i, [[ligne, col, valeur]])

    def vider_le_depot(self):
        """Ce que fait la purge au bout de 48 h : plus rien du fichier déposé ni de ses retouches."""
        d = os.path.join(self.d, "damos", "cibles")
        for f in os.listdir(d):
            os.utime(os.path.join(d, f), (1, 1))
        damos_bib.purger_cibles(self.d)
        damos_bib._cibles.clear()
        self.assertEqual(os.listdir(d), [])


class ProjetsTests(Socle):
    def test_garde_au_dela_de_48_h(self):
        self.retoucher()
        f = damos_projets.enregistrer(self.d, self.id, self.sha, "C:\\clients\\Clio.bin", "Clio de M. Martin", "Avance +2 à mi-charge.\nÀ revoir : ralenti.", None, "Victor")
        self.assertEqual((f["nom"], f["fichier"], f["notes"], f["cellules"], f["cartes"], f["taille"], f["cree_par"], f["dossier"], f["demande"], f["sha"]),
                         ("Clio de M. Martin", "Clio.bin", "Avance +2 à mi-charge.\nÀ revoir : ralenti.", 1, 1, len(self.B), "Victor", None, None, self.sha))
        self.assertEqual(damos_projets.pour_cible(self.d, self.id, self.sha), f["id"])
        avant = damos_bib.lire_modifs(self.d, self.id, self.sha)
        self.vider_le_depot()
        with self.assertRaises(damos_bib.ErreurDamos):
            damos_bib.lire_cible(self.d, self.sha)
        self.assertIsNone(damos_projets.pour_cible(self.d, self.id, self.sha))
        self.assertEqual([x["id"] for x in damos_projets.lister(self.d)], [f["id"]])      # le projet, lui, est toujours là
        g = damos_projets.ouvrir(self.d, f["id"])
        self.assertEqual((g["sha"], damos_bib.lire_cible(self.d, self.sha), damos_bib.lire_modifs(self.d, self.id, self.sha)), (self.sha, self.B, avant))
        self.assertEqual(damos_projets.pour_cible(self.d, self.id, self.sha), f["id"])
        _, _, r = damos_bib.analyser(self.d, self.id, self.sha)
        self.assertEqual(damos_bib.lignes(self.p, r, avant, self.B)[self.i][damos_bib.COLONNES.index("retouches")], 1)

    def test_chaque_retouche_suit_dans_le_projet(self):
        f = damos_projets.enregistrer(self.d, self.id, self.sha, "a.bin")
        self.assertEqual((f["nom"], f["cellules"]), ("a.bin", 0))
        self.retoucher(0, 0)
        self.retoucher(0, 1, 2.0)
        self.assertEqual((damos_projets.fiche(self.d, f["id"])["cellules"], damos_projets.fiche(self.d, f["id"])["cartes"]), (2, 1))
        voulu = damos_bib.lire_modifs(self.d, self.id, self.sha)
        self.vider_le_depot()
        damos_projets.ouvrir(self.d, f["id"])
        self.assertEqual(damos_bib.lire_modifs(self.d, self.id, self.sha), voulu)
        damos_bib.annuler_modifs(self.d, self.id, self.sha)                                # tout annuler vide aussi le projet
        self.assertEqual(damos_projets.fiche(self.d, f["id"])["cellules"], 0)
        # un fichier sans projet : retoucher ne crée rien
        autre = damos_bib.deposer_cible(self.d, self.ori)
        damos_bib.analyser(self.d, self.id, autre)
        damos_bib.modifier(self.d, self.id, autre, self.i, [[0, 0, 1.0]])
        self.assertEqual(len(damos_projets.lister(self.d)), 1)

    def test_un_seul_projet_par_fichier_et_mise_a_jour(self):
        f = damos_projets.enregistrer(self.d, self.id, self.sha, "a.bin", "Premier", "n1", {"id": 7, "libelle": "Martin · AB-123-CD"})
        time.sleep(0.01)
        g = damos_projets.enregistrer(self.d, self.id, self.sha, "autre_nom.bin", "Renommé", "n2", None)
        self.assertEqual((g["id"], g["nom"], g["notes"], g["fichier"], g["dossier"], g["cree_le"], len(damos_projets.lister(self.d))),
                         (f["id"], "Renommé", "n2", "a.bin", None, f["cree_le"], 1))
        self.assertEqual(f["dossier"], {"id": 7, "libelle": "Martin · AB-123-CD"})
        h = damos_projets.modifier_fiche(self.d, f["id"], notes="n3")
        self.assertEqual((h["nom"], h["notes"], h["dossier"]), ("Renommé", "n3", None))
        h = damos_projets.modifier_fiche(self.d, f["id"], nom="  ", dossier={"id": 9, "libelle": "x" * 500})
        self.assertEqual((h["nom"], h["dossier"]["id"], len(h["dossier"]["libelle"])), ("Renommé", 9, 200))
        self.assertEqual([x["id"] for x in damos_projets.lister(self.d, 9)], [f["id"]])
        self.assertEqual(damos_projets.lister(self.d, 7), [])
        self.assertEqual((len(damos_projets.enregistrer(self.d, self.id, self.sha, "a.bin", "n" * 500, "t" * 9000)["nom"]),
                          len(damos_projets.fiche(self.d, f["id"])["notes"])), (120, 5000))

    def test_fichier_hex_et_demande_retrouves(self):
        base = 0x30000
        sha = damos_bib.deposer_cible(self.d, fa.hexa(base, self.B))
        damos_bib.lier_demande(self.d, sha, {"origine": "fs", "did": 4, "numero": "F-00004", "societe": "Garage Test", "fichier_nom": "c.hex", "prestations": "Stage 1"})
        damos_bib.analyser(self.d, self.id, sha)
        f = damos_projets.enregistrer(self.d, self.id, sha, "c.hex")
        self.assertEqual((f["demande"]["numero"], damos_bib.info_cible(self.d, sha)["forme"]), ("F-00004", "hex"))
        self.vider_le_depot()
        damos_projets.ouvrir(self.d, f["id"])
        self.assertEqual((damos_bib.info_cible(self.d, sha)["forme"], damos_bib.info_cible(self.d, sha)["base"], damos_bib.demande_liee(self.d, sha)["did"]), ("hex", base, 4))

    def test_damos_supprime_puis_reimporte(self):
        f = damos_projets.enregistrer(self.d, self.id, self.sha, "a.bin")
        damos_bib.supprimer(self.d, self.id)
        self.assertEqual([(x["id"], x["damos_present"]) for x in damos_projets.lister(self.d)], [(f["id"], False)])
        with self.assertRaises(damos_bib.ErreurDamos) as e:
            damos_projets.ouvrir(self.d, f["id"])
        self.assertIn("Damos introuvable", str(e.exception))
        damos_bib._projets.clear()
        self.assertEqual(damos_bib.importer(self.d, "p.ols", fab.projet(self.cartes, self.ori))["id"], self.id)       # le même fichier redonne le même Damos
        self.assertEqual((damos_projets.lister(self.d)[0]["damos_present"], damos_projets.ouvrir(self.d, f["id"])["id"]), (True, f["id"]))

    def test_supprimer_et_erreurs(self):
        f = damos_projets.enregistrer(self.d, self.id, self.sha, "a.bin")
        chemin = os.path.join(self.d, "damos", "projets", f["id"])
        self.assertEqual(sorted(os.listdir(chemin)), ["fichier.bin.gz", "modifs.json", "projet.json"])
        with open(os.path.join(chemin, "fichier.bin.gz"), "wb") as fh:                    # fichier abîmé
            fh.write(b"pas du gzip")
        with self.assertRaises(damos_bib.ErreurDamos) as e:
            damos_projets.ouvrir(self.d, f["id"])
        self.assertIn("illisible", str(e.exception))
        self.assertEqual(damos_projets.supprimer(self.d, f["id"])["id"], f["id"])
        self.assertEqual((os.path.exists(chemin), damos_projets.lister(self.d), damos_projets.pour_cible(self.d, self.id, self.sha)), (False, [], None))
        for pid in (f["id"], "../../etc", "", None, "zzzzzzzzzzzz"):
            for action in (damos_projets.fiche, damos_projets.ouvrir, damos_projets.supprimer):
                with self.assertRaises(damos_bib.ErreurDamos):
                    action(self.d, pid)
        for ident, sha in (("0" * 16, self.sha), (self.id, "e" * 64)):
            with self.assertRaises(damos_bib.ErreurDamos):
                damos_projets.enregistrer(self.d, ident, sha, "a.bin")
        with mock.patch.object(damos_projets, "PROJETS_MAX", 1):
            damos_projets.enregistrer(self.d, self.id, self.sha, "a.bin")
            autre = damos_bib.deposer_cible(self.d, self.ori)
            with self.assertRaises(damos_bib.ErreurDamos) as e:
                damos_projets.enregistrer(self.d, self.id, autre, "b.bin")
            self.assertIn("Trop de projets", str(e.exception))

    def test_un_projet_en_panne_n_empeche_pas_de_retoucher(self):
        damos_projets.enregistrer(self.d, self.id, self.sha, "a.bin")
        self.assertIn(damos_projets._suivre, damos_bib.APRES_RETOUCHES)
        with mock.patch.object(damos_projets, "_retouches", side_effect=RuntimeError("disque plein")):
            self.retoucher()                                                               # le suivi du projet échoue…
        self.assertEqual(len(damos_bib.lire_modifs(self.d, self.id, self.sha)), 1)             # … la retouche est faite quand même

    def test_effacement_des_donnees_d_un_client(self):
        for did, nom in ((4, "a"), (5, "b")):
            sha = damos_bib.deposer_cible(self.d, self.B + bytes([did]))
            damos_bib.lier_demande(self.d, sha, {"origine": "fs", "did": did, "numero": f"F-{did}", "societe": "G", "fichier_nom": nom, "prestations": ""})
            damos_projets.enregistrer(self.d, self.id, sha, nom)
        damos_projets.enregistrer(self.d, self.id, self.sha, "sans_demande.bin")
        self.assertEqual(damos_projets.supprimer_pour_demandes(self.d, "enligne", [4, 5]), 0)
        self.assertEqual(damos_projets.supprimer_pour_demandes(self.d, "fs", [4, 99]), 1)
        self.assertEqual(sorted(f["fichier"] for f in damos_projets.lister(self.d)), ["b", "sans_demande.bin"])


class RoutesTests(Socle):
    def setUp(self):
        super().setUp()
        import app as outil
        self.o = outil
        t = self.d
        self.saved = (outil.FS_DB, outil.FS_FILES, outil.PORTAL_CONFIG_PATH, outil.DATA_DIR, outil.CONFIG_PATH, outil.PROD, outil.DB_PATH)
        outil.FS_DB, outil.FS_FILES = _base(t), os.path.join(t, "fichiers")
        outil.PORTAL_CONFIG_PATH, outil.DATA_DIR, outil.CONFIG_PATH, outil.DB_PATH = os.path.join(t, "c.json"), t, os.path.join(t, "config.json"), os.path.join(t, "solutions.db")
        with open(outil.CONFIG_PATH, "w", encoding="utf-8") as fh:
            json.dump({"secret_key": "x"}, fh)
        outil.PROD = False
        from matcher import db
        db.init_db(outil.DB_PATH)
        outil._fs_init()
        self.c = outil.app.test_client()

    def tearDown(self):
        (self.o.FS_DB, self.o.FS_FILES, self.o.PORTAL_CONFIG_PATH, self.o.DATA_DIR, self.o.CONFIG_PATH, self.o.PROD, self.o.DB_PATH) = self.saved
        super().tearDown()

    def test_parcours_et_journal(self):
        self.o.equipe.init_db(self.o.FS_DB)
        self.o.equipe.creer(self.o.FS_DB, "damien", "Damien", "admin", "admin-solide-1")
        with self.c.session_transaction() as s:
            s["tech_id"] = self.o.equipe.creer(self.o.FS_DB, "victor", "Victor", "technicien", "tech-solide-12")
        dossier = dossiers.create(self.o.DB_PATH, client_name="M. Martin", plate="AB-123-CD", vehicle_label="Clio IV 1.2 TCe")
        self.assertEqual(self.c.get("/damos/projets").get_json(), {"projets": []})
        self.c.post(f"/damos/{self.id}/carte/{self.i}/modifier?cible={self.sha}", json={"cellules": [[0, 0, 1.0]]})
        r = self.c.post(f"/damos/{self.id}/projet?cible={self.sha}", json={"fichier": "Clio.bin", "nom": "Clio Martin", "notes": "Stage 1", "dossier_id": dossier})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True)[:300])
        f = r.get_json()["projet"]
        self.assertEqual((f["nom"], f["cellules"], f["cree_par"], f["dossier"]["id"], "Martin" in f["dossier"]["libelle"] and "AB123CD" in f["dossier"]["libelle"].replace("-", "")),
                         ("Clio Martin", 1, "Victor", dossier, True))
        a = self.c.post(f"/damos/{self.id}/analyser", data={"sha": self.sha, "nom": "Clio.bin"}, content_type="multipart/form-data").get_json()
        self.assertEqual(a["cible"]["projet"]["id"], f["id"])                              # le fichier analysé rappelle son projet
        self.assertEqual([x["id"] for x in self.c.get(f"/damos/projets?dossier={dossier}").get_json()["projets"]], [f["id"]])
        self.assertEqual(self.c.get("/damos/projets?dossier=999").get_json()["projets"], [])
        g = self.c.post(f"/damos/projets/{f['id']}", json={"notes": "Stage 1, retour client OK"}).get_json()["projet"]
        self.assertEqual((g["notes"], g["nom"], g["dossier"]["id"]), ("Stage 1, retour client OK", "Clio Martin", dossier))      # dossier non cité : inchangé
        self.assertIsNone(self.c.post(f"/damos/projets/{f['id']}", json={"dossier_id": None}).get_json()["projet"]["dossier"])
        self.vider_le_depot()
        self.assertEqual(self.c.post(f"/damos/{self.id}/analyser", data={"sha": self.sha, "nom": "Clio.bin"}, content_type="multipart/form-data").status_code, 400)
        o = self.c.post(f"/damos/projets/{f['id']}/ouvrir", json={}).get_json()
        self.assertEqual(o["cible"], {"sha": self.sha, "nom": "Clio.bin"})
        a = self.c.post(f"/damos/{self.id}/analyser", data={"sha": self.sha, "nom": "Clio.bin"}, content_type="multipart/form-data").get_json()
        self.assertEqual((a["cible"]["projet"]["id"], a["modifs"]["cellules"]), (f["id"], 1))
        self.assertEqual(self.c.post(f"/damos/projets/{f['id']}/supprimer", json={}).get_json()["projet"]["id"], f["id"])
        self.assertEqual(self.c.get("/damos/projets").get_json()["projets"], [])
        j = [(x["action"], x["cible"], x["detail"]) for x in self.o.equipe.journal(self.o.FS_DB) if "projet de travail" in x["action"]]
        self.assertEqual(sorted(j), sorted([("Damos : projet de travail enregistré", "Clio Martin", f"Clio.bin · 1 cellule(s) retouchée(s) · dossier {f['dossier']['libelle']}"),
                                            ("Damos : projet de travail supprimé", "Clio Martin", "Clio.bin · 1 cellule(s) retouchée(s)")]))

    def test_erreurs_et_fermeture_en_ligne(self):
        self.assertEqual(self.c.post(f"/damos/{self.id}/projet", json={}).status_code, 400)
        self.assertEqual(self.c.post(f"/damos/{self.id}/projet?cible={self.sha}", json={"dossier_id": "abc"}).get_json()["projet"]["dossier"], None)
        for url in ("/damos/projets/000000000000", "/damos/projets/000000000000/supprimer"):
            self.assertEqual(self.c.post(url, json={}).status_code, 404, url)
        self.assertEqual(self.c.post("/damos/projets/000000000000/ouvrir", json={}).status_code, 400)
        pid = damos_projets.lister(self.d)[0]["id"]
        damos_bib.supprimer(self.d, self.id)
        r = self.c.post(f"/damos/projets/{pid}/ouvrir", json={})
        self.assertEqual((r.status_code, "réimporte-le" in r.get_json()["error"]), (400, True))
        self.o.PROD = True
        self.o.equipe.init_db(self.o.FS_DB)
        with self.c.session_transaction() as s:
            s["tech_id"] = self.o.equipe.creer(self.o.FS_DB, "victor", "Victor", "technicien", "tech-solide-12")
        self.assertEqual(self.c.get("/damos/projets").get_json(), {"projets": []})
        for url in (f"/damos/{self.id}/projet?cible={self.sha}", f"/damos/projets/{pid}", f"/damos/projets/{pid}/ouvrir", f"/damos/projets/{pid}/supprimer"):
            self.assertEqual(self.c.post(url, json={}).status_code, 403, url)

    def test_client_efface_ses_projets_aussi(self):
        cid = _client(self.o.FS_DB)
        did = _creer(self.o.FS_DB, self.o.FS_FILES, cid, fichier_nom="c.bin", contenu=self.B)
        sha = self.c.post(f"/fs/demandes/{did}/damos", json={}).get_json()["cible"]["sha"]
        self.c.post(f"/damos/{self.id}/analyser", data={"sha": sha, "nom": "c.bin"}, content_type="multipart/form-data")
        self.c.post(f"/damos/{self.id}/projet?cible={sha}", json={"fichier": "c.bin"})
        autre = damos_bib.deposer_cible(self.d, self.ori)
        damos_projets.enregistrer(self.d, self.id, autre, "atelier.bin")
        self.assertEqual(len(damos_projets.lister(self.d)), 2)
        self.assertEqual(self.c.post("/clients/supprimer", json={"id": cid}).status_code, 400)                     # sans confirmation : rien
        self.assertEqual(len(damos_projets.lister(self.d)), 2)
        r = self.c.post("/clients/supprimer", json={"id": cid, "confirmation": "SUPPRIMER"}).get_json()
        self.assertEqual((r["ok"], r["projets"], [f["fichier"] for f in damos_projets.lister(self.d)]), (True, 1, ["atelier.bin"]))

    def test_page(self):
        page = self.c.get("/").get_data(as_text=True)
        for attendu in ('id="dm_projets_bloc"', 'id="dm_projets_liste"', 'id="dm_projet"'):
            self.assertIn(attendu, page)
        with open(os.path.join(ROOT, "static", "app.js"), encoding="utf-8") as fh:
            js = fh.read()
        for attendu in ("async function dmProjetsCharger()", "async function dmProjetOuvrir(pid)", "/projet?cible=", "data-projet-ouvrir=", 'id="dm_pj_notes"'):
            self.assertIn(attendu, js)


if __name__ == "__main__":
    unittest.main()


class PasserelleTests(unittest.TestCase):
    """Clé de passerelle refusée : le PC ne doit plus se faire suspendre, et le message doit dire la cause."""
    def setUp(self):
        import app as outil
        import passerelle
        self.o, self.p = outil, passerelle
        self.tmp = tempfile.TemporaryDirectory()
        t = self.tmp.name
        self.saved = (outil.FS_DB, outil.FS_FILES, outil.PORTAL_CONFIG_PATH, outil.DATA_DIR, outil.CONFIG_PATH, outil.PROD, outil.AUTOMATE)
        outil.FS_DB, outil.FS_FILES = _base(t), os.path.join(t, "fichiers")
        outil.PORTAL_CONFIG_PATH, outil.DATA_DIR, outil.CONFIG_PATH = os.path.join(t, "c.json"), t, os.path.join(t, "config.json")
        self.reglages = {"url": "https://atelier.exemple.fr", "cle": "e85pc_ancienne"}
        with open(outil.CONFIG_PATH, "w", encoding="utf-8") as fh:
            json.dump({"secret_key": "x", "passerelle": self.reglages}, fh)
        outil.PROD = False
        outil._fs_init()
        outil.LIMITEUR_PASSERELLE._echecs.clear()
        self.c = outil.app.test_client()
        self.cle = self.c.post("/fs/passerelle/creer", json={"nom": "PC atelier"}).get_json()["cle"]
        self.a = passerelle.Automate(lambda: dict(self.reglages), None, t, None, None, None, tic=0.01)

    def tearDown(self):
        (self.o.FS_DB, self.o.FS_FILES, self.o.PORTAL_CONFIG_PATH, self.o.DATA_DIR, self.o.CONFIG_PATH, self.o.PROD, self.o.AUTOMATE) = self.saved
        self.o.LIMITEUR_PASSERELLE._echecs.clear()
        self.tmp.cleanup()

    def appel(self, cle):
        return self.c.get("/passerelle/v1/etat", headers={"Authorization": "Bearer " + cle})

    def test_une_cle_valable_passe_meme_apres_des_refus(self):
        for _ in range(20):
            self.assertEqual(self.appel("e85pc_ancienne").status_code, 401)
        r = self.appel("e85pc_ancienne")                                                   # la 21e clé refusée : accès suspendu, et on dit pourquoi
        self.assertEqual(r.status_code, 429)
        self.assertIn("Clé de passerelle refusée trop de fois", r.get_json()["error"])
        self.assertIn("crée-en une nouvelle", r.get_json()["error"])
        self.assertEqual(self.appel(self.cle).status_code, 200)                           # la bonne clé, depuis la même connexion, passe
        self.assertEqual(self.appel("e85pc_ancienne").status_code, 429)
        self.assertEqual(self.appel("").status_code, 429)

    def test_le_client_distingue_les_refus(self):
        import urllib.error
        for code, attendu in ((401, self.p.CleRefusee), (429, self.p.AccesSuspendu), (500, self.p.ErreurPasserelle)):
            erreur = urllib.error.HTTPError("u", code, "x", {}, io.BytesIO(b'{"error": "non"}'))
            with mock.patch("urllib.request.urlopen", side_effect=erreur):
                with self.assertRaises(attendu) as e:
                    self.p.Client("https://atelier.exemple.fr", "e85pc_x").etat()
            self.assertEqual((type(e.exception), str(e.exception)), (attendu, "non"))

    def test_apres_un_refus_le_pc_cesse_d_interroger(self):
        appels = []

        def refuse():
            appels.append(1)
            raise self.p.CleRefusee("Clé de passerelle refusée (révoquée ou invalide).")
        fin = time.time() + 0.4

        def reglages():
            if time.time() > fin:
                raise SystemExit                                                          # arrête la boucle de l'essai
            return dict(self.reglages)
        self.a.reglages = reglages
        with mock.patch.object(self.a, "servir_fichiers", side_effect=refuse):
            try:
                self.a.boucle()
            except SystemExit:
                pass
        self.assertEqual(len(appels), 1)                                                   # un seul appel en 0,4 s, au lieu d'un par tic
        self.a.reglages = lambda: dict(self.reglages)
        for etat in (self.a.fichiers, self.a.base, self.a.derniere):
            self.assertIn("Clé refusée par l'outil en ligne", etat["message"])
        self.assertIn("Crée une nouvelle clé", self.a.suspendu())
        self.reglages["cle"] = "e85pc_nouvelle"                                           # la clé change : le PC réessaie
        self.assertIsNone(self.a.suspendu())

    def test_acces_suspendu_un_quart_d_heure_d_attente(self):
        r = dict(self.reglages)
        message = self.a.arreter(r, self.p.AccesSuspendu("x"))
        self.assertEqual((message, self.a.suspendu(r)), (self.p.MSG_SUSPENDU, self.p.MSG_SUSPENDU))
        with mock.patch("time.time", return_value=time.time() + self.p.ATTENTE_SUSPENSION - 5):
            self.assertIsNotNone(self.a.suspendu(r))
        with mock.patch("time.time", return_value=time.time() + self.p.ATTENTE_SUSPENSION + 5):
            self.assertIsNone(self.a.suspendu(r))                                         # l'attente finie, il réessaie de lui-même
        self.a.arreter(r, self.p.CleRefusee("x"))                                         # une clé refusée, elle, n'expire pas
        with mock.patch("time.time", return_value=time.time() + 10 * self.p.ATTENTE_SUSPENSION):
            self.assertEqual(self.a.suspendu(r), self.p.MSG_CLE_REFUSEE)
        self.a.reprendre()
        self.assertIsNone(self.a.suspendu(r))

    def test_l_onglet_en_ligne_n_insiste_pas(self):
        self.o.AUTOMATE = self.a
        client = mock.Mock()
        client.demandes.side_effect = self.p.CleRefusee("Clé de passerelle refusée (révoquée ou invalide).")
        client.etat.side_effect = self.p.AccesSuspendu("Trop de tentatives")
        with mock.patch.object(self.o, "_enligne_client", return_value=client):
            r = self.c.get("/enligne/demandes")
            self.assertEqual((r.status_code, r.get_json()["error"]), (400, self.p.MSG_CLE_REFUSEE))
            for _ in range(5):                                                             # l'onglet se rafraîchit : plus aucun appel ne part
                self.assertEqual(self.c.get("/enligne/demandes").get_json()["error"], self.p.MSG_CLE_REFUSEE)
            self.assertEqual(client.demandes.call_count, 1)
            r = self.c.post("/enligne/test", json={})                                      # « Enregistrer et tester » : un vrai essai
            self.assertEqual((client.etat.call_count, r.get_json()["error"]), (1, self.p.MSG_SUSPENDU))
            client.etat.side_effect = None
            client.etat.return_value = {"ok": True}
            self.assertEqual((self.c.post("/enligne/test", json={}).status_code, client.etat.call_count), (200, 2))
            client.demandes.side_effect = None
            client.demandes.return_value = []
            self.assertEqual(self.c.get("/enligne/demandes").status_code, 200)
