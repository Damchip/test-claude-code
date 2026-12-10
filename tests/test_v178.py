"""Tests v1.78 — exporter le Damos en A2L, recalé aux adresses retrouvées dans le fichier à modifier.

Le fichier écrit est vérifié en le relisant avec le lecteur A2L de l'outil : mêmes cartes, mêmes adresses, mêmes
valeurs et mêmes axes que ce que l'éditeur montre du fichier à modifier."""
import io
import json
import os
import re
import struct
import sys
import tempfile
import unittest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(__file__))

import damos_bib
import fabrique_a2l as fa
import fabrique_ols as fab
from matcher import a2l, a2l_ecrit, damos


def comparer(test, projet, cible, resultats, relu, deduites=False):
    """Chaque carte exportée se relit à la même adresse, avec les mêmes valeurs et les mêmes axes."""
    par_adresse = {}
    for c in relu["cartes"]:
        par_adresse.setdefault((c["adresse"], c.get("masque", 0)), []).append(c)
    n = 0
    for c, r in zip(projet["cartes"], resultats):
        if r.get("adresse") is None or (r["statut"] == damos.DEDUITE and not deduites):
            continue
        n += 1
        c2 = next(x for x in par_adresse[(r["adresse"], c.get("masque", 0))] if x["nom"] == re.sub(r"[^A-Za-z0-9_.\[\]]", "_", c["nom"]))
        v, v2 = damos.valeurs_carte(projet, c, cible, r), damos.valeurs_carte(relu, c2)
        test.assertEqual(v2["z"], v["z_cible"], c["nom"])
        test.assertEqual((c2["type"], c2["cols"], c2["rows"], c2["unite"], c2["desc"].replace(" [position à vérifier]", "")),
                         (c["type"], c["cols"], c["rows"], c["unite"], c["desc"]), c["nom"])
        for k in ("x", "y"):
            if (r.get(k) or {}).get("adresse") is not None or "valeurs" in (c.get(k) or {}):
                test.assertEqual(v2[k], v[k + "_cible"], (c["nom"], k))
    test.assertEqual(len(relu["cartes"]), n)
    return n


class RecaleOlsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.d = self.tmp.name
        damos_bib._projets.clear()
        damos_bib._cibles.clear()
        self.ori, self.cartes, self.blocs = fab.calibration()
        self.id = damos_bib.importer(self.d, "p.ols", fab.projet(self.cartes, self.ori, dossiers={10: 'SBKP: "Breakpoints"', 11: "Avance"}))["id"]
        self.B, _ = fab.deplacer(self.ori, self.blocs, [2, 0, 1, 5, 3, 4])
        self.sha = damos_bib.deposer_cible(self.d, self.B)
        self.p, self.cible, self.r = damos_bib.analyser(self.d, self.id, self.sha)

    def tearDown(self):
        self.tmp.cleanup()

    def test_recale_aux_adresses_du_fichier(self):
        contenu, bilan = damos_bib.export_a2l(self.p, self.r, 0, "Projet d'essai", taille=len(self.B))
        self.assertTrue(a2l.est_a2l(contenu))
        relu = a2l.lire(contenu, 0, self.B)
        n = comparer(self, self.p, self.B, self.r, relu)
        self.assertEqual((bilan["cartes"], bilan["introuvables"], relu.get("raisons")), (n, sum(1 for r in self.r if r.get("adresse") is None), {}))
        self.assertGreater(n, 100)
        self.assertNotEqual([r["adresse"] for r in self.r], [c["adresse"] for c in self.p["cartes"]])      # le fichier n'a pas les adresses du Damos
        # les dossiers deviennent des fonctions
        self.assertIn('F_Avance: "Avance"', relu["dossiers"].values())
        self.assertIn('F_SBKP: "Breakpoints"', relu["dossiers"].values())
        self.assertEqual(bilan["dossiers"], 6)

    def test_base_ajoutee(self):
        contenu, _ = damos_bib.export_a2l(self.p, self.r, 0x800000, "p")
        self.assertTrue(f"0x{self.r[0]['adresse'] + 0x800000:X}".encode() in contenu)
        comparer(self, self.p, self.B, self.r, a2l.lire(contenu, 0x800000, self.B))
        self.assertEqual(a2l.zones(damos_bib.export_a2l(self.p, self.r, 0x800000, "p", taille=len(self.B))[0]), [0x800000])

    def test_damos_seul_a_ses_adresses(self):
        contenu, bilan = damos_bib.export_a2l(self.p, None, 0, "p")
        relu = a2l.lire(contenu, 0, self.ori)
        self.assertEqual((bilan["cartes"], bilan["introuvables"], bilan["deduites"]), (len(self.p["cartes"]), 0, 0))
        self.assertEqual(sorted(c["adresse"] for c in relu["cartes"]), sorted(c["adresse"] for c in self.p["cartes"]))

    def test_positions_deduites_et_introuvables(self):
        r = [dict(x, statut=damos.IDENTIQUE) if x["statut"] == damos.DEDUITE else dict(x) for x in self.r]
        i, j = (next(k for k, c in enumerate(self.p["cartes"]) if c["nom"] == nom) for nom in ("CARTE_3_1", "COURBE_2_1"))
        r[i] = dict(r[i], statut=damos.DEDUITE)
        r[j] = dict(r[j], adresse=None, statut=damos.INTROUVABLE)
        sans, b1 = damos_bib.export_a2l(self.p, r, 0, "p")
        avec, b2 = damos_bib.export_a2l(self.p, r, 0, "p", deduites=True)
        self.assertEqual((b1["deduites"], b1["deduites_incluses"], b2["deduites_incluses"], b2["cartes"] - b1["cartes"]), (1, False, True, 1))
        self.assertFalse(b"CHARACTERISTIC CARTE_3_1 " in sans)
        self.assertTrue(b'CHARACTERISTIC CARTE_3_1 "Carte 1 du bloc 3 [position \xe0 v\xe9rifier]"' in avec)
        self.assertFalse(b"CHARACTERISTIC COURBE_2_1 " in avec)
        comparer(self, self.p, self.B, r, a2l.lire(avec, 0, self.B), deduites=True)

    def test_axe_non_retrouve_ecrit_en_indices(self):
        r = [dict(x) for x in self.r]
        i = next(k for k, c in enumerate(self.p["cartes"]) if c["nom"] == "CARTE_3_1")
        r[i] = dict(r[i], x=dict(r[i]["x"], adresse=None, statut=damos.INTROUVABLE))
        contenu, bilan = damos_bib.export_a2l(self.p, r, 0, "p")
        c = next(c for c in a2l.lire(contenu, 0, self.B)["cartes"] if c["nom"] == "CARTE_3_1")
        self.assertEqual((bilan["axes_sans_points"], c["x"]["valeurs"], "adresse" in c["y"]), (1, [float(k) for k in range(c["cols"])], True))


class EcritureTests(unittest.TestCase):
    def test_noms_et_textes(self):
        noms = a2l_ecrit._Noms()
        self.assertEqual([noms(n, "SECOURS") for n in ("Avance max", "Avance max", "AVANCE_MAX", "", "", "3D map", "été/hiver", "A.B[2]")],
                         ["Avance_max", "Avance_max_2", "AVANCE_MAX_3", "SECOURS", "SECOURS_2", "_3D_map", "_t__hiver", "A.B[2]"])
        self.assertEqual(a2l_ecrit._texte('Carte "X"\nligne\\2'), '"Carte \'X\' ligne/2"')
        self.assertEqual([a2l_ecrit._n(v) for v in (1, 2.0, 0.03125, -0.5, 1e-05, None, True)], ["1", "2", "0.03125", "-0.5", "1e-05", "0", "0"])
        self.assertEqual(a2l_ecrit._bornes(2, True, False, 0.5, 10), (-16374.0, 16393.5))
        self.assertEqual(a2l_ecrit._bornes(1, False, False, -1, 0), (-255, 0))
        self.assertEqual(a2l_ecrit._bornes(2, False, False, 1, 0, masque=0x0F00), (0, 15))

    def test_cartes_sans_nom_ou_de_meme_nom(self):
        ori, cartes, _ = fab.calibration()
        cartes = [dict(c) for c in cartes]
        cartes[0]["nom"], cartes[1]["nom"], cartes[2]["nom"] = "", "Même nom", "Même nom"
        with tempfile.TemporaryDirectory() as d:
            damos_bib._projets.clear()
            p = damos_bib.charger(d, damos_bib.importer(d, "p.ols", fab.projet(cartes, ori))["id"])
            contenu, bilan = damos_bib.export_a2l(p, None, 0, 'Titre "entre guillemets"')
            relu = a2l.lire(contenu, 0, ori)
            noms = [c["nom"] for c in relu["cartes"]]
            self.assertEqual((len(noms), len(set(noms)), bilan["cartes"]), (len(p["cartes"]), len(p["cartes"]), len(p["cartes"])))
            self.assertTrue(all(re.fullmatch(r"[A-Za-z_][A-Za-z0-9_.\[\]]*", n) for n in noms))
            self.assertIn("M_me_nom_2", noms)
            self.assertTrue(any(n.startswith("CARTE_") and re.fullmatch(r"CARTE_[0-9A-F]+", n) for n in noms))


class RecaleA2lTests(unittest.TestCase):
    """Un Damos importé d'un A2L (masques de bits, virgule flottante, rangement par colonnes), petit ou gros-boutiste."""
    def test_aller_retour(self):
        for gros in (True, False):
            binaire, cartes, _ = fab.calibration(1, gros)
            cartes = [dict(c) for c in cartes]
            mem = bytearray(binaire)
            k = next(i for i, c in enumerate(cartes) if c["type"] == "carte")
            cartes[k]["par_colonnes"] = True
            t = next(i for i, c in enumerate(cartes) if c["type"] == "courbe")
            cartes[t]["facteur"], cartes[t]["decalage"], cartes[t]["unite"] = 0.75, -40.0, "degC"      # une conversion avec décalage
            v = next(i for i, c in enumerate(cartes) if c["type"] == "valeur" and c["taille"] == 2)
            cartes[v]["masque"] = 0x0FF0
            f = next(i for i, c in enumerate(cartes) if c["type"] == "valeur" and c["taille"] == 1 and i > v + 2)
            libre = 0x1000
            struct.pack_into((">" if gros else "<") + "f", mem, libre, 12.75)
            cartes.append({"nom": "VIRGULE", "desc": "Une valeur à virgule", "type": "valeur", "taille": 4, "flottant": True, "adresse": libre, "dossier": 10})
            base = 0x80040000
            with tempfile.TemporaryDirectory() as d:
                damos_bib._projets.clear()
                damos_bib._cibles.clear()
                ident = damos_bib.importer(d, "x.a2l", fa.a2l(cartes, base, gros), fa.hexa(base, bytes(mem)), "x.hex")["id"]
                sha = damos_bib.deposer_cible(d, fa.hexa(base, bytes(mem)))
                p, cible, r = damos_bib.analyser(d, ident, sha)
                self.assertEqual(damos_bib.base_cible(d, p, sha), base)
                contenu, bilan = damos_bib.export_a2l(p, r, base, "x", deduites=True, taille=len(cible))
                for attendu in (b"BYTE_ORDER MSB_FIRST" if gros else b"BYTE_ORDER MSB_LAST", b"BIT_MASK 0xFF0", b"FLOAT32_IEEE", b"COLUMN_DIR"):
                    self.assertTrue(attendu in contenu, attendu)
                relu = a2l.lire(contenu, base, cible)
                comparer(self, p, cible, r, relu, deduites=True)
                self.assertEqual(next(damos.valeurs_carte(relu, c)["z"] for c in relu["cartes"] if c["nom"] == "VIRGULE"), [[12.75]])
                self.assertEqual(sum(1 for c in relu["cartes"] if c.get("par_colonnes")), 1)
                d1, d2 = ([(c["facteur"], c["decalage"]) for c in x["cartes"] if c["nom"] == cartes[t]["nom"]] for x in (p, relu))
                self.assertEqual((d1, round(d1[0][1], 6)), (d2, -40.0))                    # la conversion se relit à l'identique


class RoutesTests(unittest.TestCase):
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
        self.id = self.c.post("/damos/importer", data={"fichier": (io.BytesIO(fab.projet(self.cartes, self.ori, base=0x800000)), "Mon projet.ols")},
                              content_type="multipart/form-data").get_json()["id"]
        self.B, _ = fab.deplacer(self.ori, self.blocs, [1, 0, 2, 3, 5, 4])

    def tearDown(self):
        (self.o.FS_DB, self.o.FS_FILES, self.o.PORTAL_CONFIG_PATH, self.o.DATA_DIR, self.o.CONFIG_PATH, self.o.PROD) = self.saved
        self.tmp.cleanup()

    def test_export(self):
        r = self.c.get(f"/damos/{self.id}/export.a2l")                                    # le Damos seul
        self.assertEqual(r.status_code, 200)
        b = json.loads(r.headers["X-Damos-Export"])
        self.assertEqual((b["adresses"], b["base"], b["cartes"]), ("fichier", 0, len(self.cartes)))
        self.assertRegex(r.headers["Content-Disposition"], r'filename="[A-Za-z0-9._-]+\.a2l"')
        self.assertNotIn("_recale", r.headers["Content-Disposition"])
        self.assertEqual(len(a2l.lire(r.data, 0, self.ori)["cartes"]), len(self.cartes))
        sha = self.c.post(f"/damos/{self.id}/analyser", data={"fichier": (io.BytesIO(self.B), "client 1.bin")}, content_type="multipart/form-data").get_json()["cible"]["sha"]
        r = self.c.get(f"/damos/{self.id}/export.a2l?cible={sha}&nom=client 1.bin")        # recalé : positions dans le fichier
        b = json.loads(r.headers["X-Damos-Export"])
        self.assertEqual((b["adresses"], b["base"], r.headers["Content-Disposition"]), ("fichier", 0, 'attachment; filename="client_1_recale.a2l"'))
        self.assertEqual(len(a2l.lire(r.data, 0, self.B)["cartes"]), b["cartes"])
        r = self.c.get(f"/damos/{self.id}/export.a2l?cible={sha}&adresses=calculateur&deduites=1")
        b = json.loads(r.headers["X-Damos-Export"])
        self.assertEqual((b["adresses"], b["base"], b["deduites_incluses"]), ("calculateur", 0x800000, True))
        self.assertEqual(len(a2l.lire(r.data, 0x800000, self.B)["cartes"]), b["cartes"])
        # un fichier HEX dit lui-même où il commence : adresses du calculateur d'office
        sha = self.c.post(f"/damos/{self.id}/analyser", data={"fichier": (io.BytesIO(fa.hexa(0x30000, self.B)), "client.hex")}, content_type="multipart/form-data").get_json()["cible"]["sha"]
        b = json.loads(self.c.get(f"/damos/{self.id}/export.a2l?cible={sha}").headers["X-Damos-Export"])
        self.assertEqual((b["adresses"], b["base"]), ("calculateur", 0x30000))

    def test_erreurs(self):
        self.assertEqual(self.c.get("/damos/zzzz/export.a2l").status_code, 404)
        self.assertEqual(self.c.get(f"/damos/{self.id}/export.a2l?cible={'e' * 64}").status_code, 404)
        self.o.PROD = True
        self.o.equipe.init_db(self.o.FS_DB)
        with self.c.session_transaction() as s:
            s["tech_id"] = self.o.equipe.creer(self.o.FS_DB, "victor", "Victor", "technicien", "tech-solide-12")
        self.assertEqual(self.c.get(f"/damos/{self.id}/export.a2l").status_code, 404)       # Damos non autorisés en ligne

    def test_page(self):
        page = self.c.get("/").get_data(as_text=True)
        for attendu in ('id="dm_a2l"', 'id="dm_a2l_adr"', 'id="dm_a2l_ded"'):
            self.assertIn(attendu, page)
        with open(os.path.join(ROOT, "static", "app.js"), encoding="utf-8") as fh:
            js = fh.read()
        for attendu in ("async function dmExporterA2l()", "/export.a2l?", "X-Damos-Export"):
            self.assertIn(attendu, js)


if __name__ == "__main__":
    unittest.main()
