"""Tests v1.86 — rapport des retouches : page à imprimer et export CSV."""
import io
import json
import os
import sys
import tempfile
import unittest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(__file__))

import damos_bib
import damos_projets
import fabrique_ols as fab
from test_demandes import _base


class RapportTests(unittest.TestCase):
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
        self.B, _ = fab.deplacer(self.ori, self.blocs, [2, 0, 1, 5, 3, 4])
        self.sha = damos_bib.deposer_cible(self.d, self.B)
        self.p, _, self.r = damos_bib.analyser(self.d, self.id, self.sha)
        self.ix = lambda nom: next(k for k, c in enumerate(self.p["cartes"]) if c["nom"] == nom)
        self.i = self.ix("CARTE_3_1")
        v = damos_bib.detail(self.p, self.i, self.B, self.r)["valeurs"]
        self.z, self.x, self.y = v["z_cible"], v["x_cible"], v["y_cible"]

    def tearDown(self):
        (self.o.FS_DB, self.o.FS_FILES, self.o.PORTAL_CONFIG_PATH, self.o.DATA_DIR, self.o.CONFIG_PATH, self.o.PROD) = self.saved
        self.tmp.cleanup()

    def retoucher(self):
        damos_bib.modifier(self.d, self.id, self.sha, self.i, [[0, 1, self.z[0][1] + 1.0], [2, 3, self.z[2][3] * 2]])
        damos_bib.modifier_axe(self.d, self.id, self.sha, self.i, "x", [[1, self.x[1] + 1]])
        v = self.ix(next(c["nom"] for c in self.p["cartes"] if c["type"] == "valeur" and self.r[self.ix(c["nom"])]["statut"] == "identique"))
        damos_bib.modifier(self.d, self.id, self.sha, v, [[0, 0, 3.0]])
        return v

    def test_donnees(self):
        v = self.retoucher()
        r = damos_bib.rapport(self.d, self.id, self.sha, "client.bin")
        self.assertEqual((r["fichier"], r["cellules"], r["points_axes"], sorted(c["i"] for c in r["cartes"]), r["controle"]["source"]),
                         ("client.bin", 3, 1, sorted([self.i, v]), "retouches"))
        c = next(c for c in r["cartes"] if c["i"] == self.i)
        self.assertEqual([(x["ligne"], x["col"], x["x"], x["y"], x["avant"], x["apres"], x["ecart"]) for x in c["cellules"]],
                         [(0, 1, self.x[1] + 1, self.y[0], self.z[0][1], self.z[0][1] + 1.0, 1.0), (2, 3, self.x[3], self.y[2], self.z[2][3], self.z[2][3] * 2, self.z[2][3])])
        self.assertAlmostEqual(c["cellules"][1]["pct"], 100.0)
        self.assertEqual((c["axes"], c["ecart_min"], c["ecart_max"], c["adresse"]),
                         ([{"axe": "X", "rang": 1, "avant": self.x[1], "apres": self.x[1] + 1}], min(1.0, self.z[2][3]), max(1.0, self.z[2][3]), self.r[self.i]["adresse"]))
        seule = next(c for c in r["cartes"] if c["i"] == v)
        self.assertEqual((seule["type"], len(seule["cellules"]), seule["cellules"][0]["x"], seule["cellules"][0]["y"]), ("valeur", 1, None, None))
        json.dumps(r, allow_nan=False)
        self.assertEqual(damos_bib.rapport(self.d, self.id, damos_bib.deposer_cible(self.d, self.ori))["cartes"], [])      # un fichier sans retouche

    def test_csv(self):
        self.retoucher()
        r = self.c.get(f"/damos/{self.id}/modifs/rapport.csv?cible={self.sha}&nom=C:\\clients\\Clio IV.bin")
        self.assertEqual((r.status_code, r.headers["Content-Disposition"]), (200, 'attachment; filename="retouches_Clio_IV.csv"'))
        texte = r.data.decode("utf-8")
        self.assertTrue(texte.startswith("\ufeffcarte;description;unité;adresse;élément;ligne;colonne;axe X;axe Y;avant;après;écart;pour cent\r\n"))
        lignes = [l.split(";") for l in texte.strip().split("\r\n")[1:]]
        self.assertEqual((len(lignes), sorted({l[4] for l in lignes})), (4, ["axe X", "cellule"]))
        ligne = next(l for l in lignes if l[0] == "CARTE_3_1" and l[4] == "cellule" and l[5:7] == ["1", "2"])
        n = lambda v: f"{v:.6f}".rstrip("0").rstrip(".").replace(".", ",")
        self.assertEqual((ligne[3], ligne[9], ligne[10], ligne[11]), (f"0x{self.r[self.i]['adresse']:X}", n(self.z[0][1]), n(self.z[0][1] + 1.0), "1"))
        self.assertEqual(next(l for l in lignes if l[4] == "axe X")[5:12], ["", "2", "", "", n(self.x[1]), n(self.x[1] + 1), "1"])
        self.assertTrue(all("." not in x for l in lignes for x in l[7:]))                # virgule décimale partout

    def test_csv_jamais_de_formule(self):
        carte = {"nom": "=HYPERLINK(\"http://x\")", "desc": "+cmd|' /C calc'!A0; suite", "unite": "@u", "adresse": 16,
                 "axes": [], "cellules": [{"ligne": 0, "col": 0, "x": -40.0, "y": None, "avant": -1.5, "apres": 2.0, "ecart": 3.5, "pct": None}]}
        ligne = damos_bib.rapport_csv({"cartes": [carte], "base": 0}).split("\r\n")[1]
        self.assertTrue(ligne.startswith("\"'=HYPERLINK(\"\"http://x\"\")\";\"'+cmd|' /C calc'!A0; suite\";'@u;0x10;cellule;1;1;-40;;-1,5;2;3,5;"), ligne)

    def test_page_a_imprimer(self):
        self.retoucher()
        damos_projets.enregistrer(self.d, self.id, self.sha, "Clio.bin", "Clio de M. Martin", "Avance +1 à bas régime.\n<script>alert(1)</script>", {"id": 3, "libelle": "Martin · AB-123-CD"})
        r = self.c.get(f"/damos/{self.id}/modifs/rapport?cible={self.sha}&nom=Clio.bin")
        self.assertEqual(r.status_code, 200)
        page = r.get_data(as_text=True)
        for attendu in ("Rapport de retouches", "Clio.bin", "CARTE_3_1", "3 cellules dans 2 cartes, 1 point d'axe", "Contrôle avant envoi", "Clio de M. Martin", "dossier Martin · AB-123-CD",
                        "Avance +1 à bas régime.", "&lt;script&gt;alert(1)&lt;/script&gt;", "window.print()", "Checksums", "Axe X"):
            self.assertIn(attendu, page)
        self.assertNotIn("<script>alert(1)</script>", page)
        # une carte très retouchée est résumée : le détail part dans le CSV
        i = next(k for k, c in enumerate(self.p["cartes"]) if c["type"] == "carte" and c["cols"] * c["rows"] > damos_bib.RAPPORT_CELLULES and self.r[k]["statut"] == "identique")
        z = damos_bib.detail(self.p, i, self.B, self.r)["valeurs"]["z_cible"]
        damos_bib.modifier(self.d, self.id, self.sha, i, [[a, b, v + 1.0] for a, l in enumerate(z) for b, v in enumerate(l)])
        page = self.c.get(f"/damos/{self.id}/modifs/rapport?cible={self.sha}").get_data(as_text=True)
        self.assertIn(f"Plus de {damos_bib.RAPPORT_CELLULES} cellules", page)
        self.assertEqual(self.c.get(f"/damos/{self.id}/modifs/rapport.csv?cible={self.sha}").data.decode("utf-8").count("\r\n"), 1 + 4 + len(z) * len(z[0]))

    def test_erreurs(self):
        for url in (f"/damos/{self.id}/modifs/rapport", f"/damos/{self.id}/modifs/rapport.csv?cible={'e' * 64}", f"/damos/zzzz/modifs/rapport?cible={self.sha}"):
            self.assertEqual(self.c.get(url).status_code, 400, url)
        self.o.PROD = True
        self.o.equipe.init_db(self.o.FS_DB)
        with self.c.session_transaction() as s:
            s["tech_id"] = self.o.equipe.creer(self.o.FS_DB, "victor", "Victor", "technicien", "tech-solide-12")
        for url in (f"/damos/{self.id}/modifs/rapport?cible={self.sha}", f"/damos/{self.id}/modifs/rapport.csv?cible={self.sha}"):
            self.assertEqual(self.c.get(url).status_code, 403, url)
        with open(os.path.join(ROOT, "static", "app.js"), encoding="utf-8") as fh:
            js = fh.read()
        self.assertIn("/modifs/rapport?cible=", js)
        self.assertIn("/modifs/rapport.csv?cible=", js)


if __name__ == "__main__":
    unittest.main()
