"""Tests v1.72.1 — Damos : une carte rangée dans plusieurs dossiers n'apparaît qu'une fois, adresses comme dans WinOLS,
recherche sur tous les types et par adresse."""
import gzip
import io
import json
import os
import re
import sys
import tempfile
import unittest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(__file__))

import damos_bib
import fabrique_ols as fab
from matcher import damos, ols


def _avec_doublons():
    """La première valeur seule du projet est rangée dans trois dossiers, la première carte dans deux."""
    binaire, cartes, blocs = fab.calibration()
    valeur = next(c for c in cartes if c["type"] == "valeur")
    carte = next(c for c in cartes if c["type"] == "carte")
    cartes = cartes + [dict(valeur, dossier=71), dict(valeur, dossier=72), dict(carte, dossier=71)]
    dossiers = {10 + i: f"BLOC{i}" for i in range(len(blocs))} | {71: "SBKP: \"System Breakpoint Tables\"", 72: "IASP: \"<void>\""}
    return binaire, cartes, blocs, dossiers, valeur, carte


class AdresseDeBaseTests(unittest.TestCase):
    def test_base_lue_dans_le_projet(self):
        binaire, cartes, _ = fab.calibration()
        for base, attendu in ((0x800000, 0x800000), (0x80000000, 0x80000000), (0, 0), (None, len(binaire))):
            p = ols.lire(fab.projet(cartes, binaire, base=base))
            self.assertEqual(p["base"], attendu, base)
            self.assertNotIn("base", p["cartes"][0])                                   # pas répétée sur chaque carte
            self.assertNotIn("dans_binaire", p["cartes"][0])

    def test_variables_de_mesure_sans_effet_sur_la_base(self):
        binaire, cartes, _ = fab.calibration()
        mesures = [{"nom": f"zVar{i}", "type": "valeur", "taille": 2, "adresse": 0x1005000 + 2 * i, "hors_binaire": True}
                   for i in range(len(cartes) + 50)]                                   # plus nombreuses que les cartes
        self.assertEqual(ols.lire(fab.projet(mesures + cartes, binaire, base=0x800000))["base"], 0x800000)


class DoublonsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.d = self.tmp.name
        self.binaire, self.cartes, self.blocs, self.dossiers, self.valeur, self.carte = _avec_doublons()
        self.contenu = fab.projet(self.cartes, self.binaire, dossiers=self.dossiers, base=0x800000)
        self.uniques = len(self.cartes) - 3
        damos_bib._projets.clear()
        damos_bib._cibles.clear()

    def tearDown(self):
        self.tmp.cleanup()

    def test_une_seule_ligne_par_carte(self):
        self.assertEqual(len(ols.lire(self.contenu)["cartes"]), len(self.cartes))      # le lecteur, lui, rend tout
        m = damos_bib.importer(self.d, "a.ols", self.contenu)
        self.assertEqual((sum(m["cartes"].values()), m["base"]), (self.uniques, 0x800000))
        p = damos_bib.charger(self.d, m["id"])
        self.assertEqual((len(p["cartes"]), p["base"]), (self.uniques, 0x800000))
        L = damos_bib.lignes(p)
        v = [l for l in L if l[1] == self.valeur["nom"]]
        self.assertEqual(len(v), 1)
        self.assertEqual((v[0][7], v[0][14]), ([self.valeur["dossier"], 71, 72], self.valeur["taille"]))
        c = next(l for l in L if l[1] == self.carte["nom"])
        self.assertEqual((c[7], c[14]), ([self.carte["dossier"], 71], self.carte["cols"] * self.carte["rows"] * 2))
        self.assertEqual([l[0] for l in L], list(range(self.uniques)))
        self.assertIn((72, "IASP", 1), damos_bib.dossiers_utilises(p))                 # dossier sans description : nom seul
        compte = {k: n for k, _, n in damos_bib.dossiers_utilises(p)}
        self.assertEqual((compte[71], compte[72]), (2, 1))                             # comptée dans chacun de ses dossiers
        det = damos_bib.detail(p, v[0][0])
        self.assertEqual((det["dossier"], det["base"]), (f"BLOC0 · SBKP: \"System Breakpoint Tables\" · IASP", 0x800000))
        self.assertEqual(len(damos_bib.export_csv(p).strip().split("\r\n")), self.uniques + 1)

    def test_meme_nom_contenu_different_non_fusionne(self):
        autre = dict(self.valeur, dossier=72, facteur=0.25)                            # même nom, autre conversion
        m = damos_bib.importer(self.d, "a.ols", fab.projet(self.cartes + [autre], self.binaire, dossiers=self.dossiers))
        self.assertEqual(sum(m["cartes"].values()), self.uniques + 1)

    def test_recherche_sur_le_projet_fusionne(self):
        m = damos_bib.importer(self.d, "a.ols", self.contenu)
        cible, dec = fab.deplacer(self.binaire, self.blocs, [3, 1, 0, 2, 5, 4])
        p, _, r = damos_bib.analyser(self.d, m["id"], damos_bib.deposer_cible(self.d, cible))
        self.assertEqual(len(r), self.uniques)
        for c, x in zip(p["cartes"], r):
            self.assertEqual(x["adresse"], c["adresse"] + fab.decalage_de(self.blocs, dec, c["adresse"]), c["nom"])
        self.assertEqual(sum(damos.bilan(r).values()), self.uniques)

    def test_damos_importe_avant_la_1_72_1(self):
        """Rangé par la 1.72.0 : doublons gardés, pas d'adresse de base, résultats gardés à l'ancien format."""
        m = damos_bib.importer(self.d, "a.ols", self.contenu)
        ancien = ols.lire(self.contenu)
        corps = {"cartes": ancien["cartes"], "dossiers": {str(k): v for k, v in ancien["dossiers"].items()},
                 "gros_boutiste": True, "infos": ancien["infos"]}
        chemin = os.path.join(self.d, "damos", m["id"])
        with open(chemin + ".json.gz", "wb") as fh:
            fh.write(gzip.compress(json.dumps(corps).encode("utf-8")))
        meta = dict(m, cartes=damos_bib._par_type(ancien["cartes"]))
        del meta["base"]
        with open(chemin + ".meta.json", "w", encoding="utf-8") as fh:
            json.dump(meta, fh)
        sha = damos_bib.deposer_cible(self.d, self.binaire)
        with open(os.path.join(self.d, "damos", "cibles", f"{sha}.{m['id']}.json.gz"), "wb") as fh:
            fh.write(gzip.compress(json.dumps({"version": 1, "resultats": [{"vieux": 1}] * len(self.cartes)}).encode("utf-8")))
        damos_bib._projets.clear()
        self.assertEqual(sum(damos_bib.lister(self.d)[0]["cartes"].values()), len(self.cartes))
        p = damos_bib.charger(self.d, m["id"])
        self.assertEqual((len(p["cartes"]), p["base"]), (self.uniques, 0))
        self.assertTrue(all("dossiers" in c for c in p["cartes"]))
        self.assertEqual(sum(damos_bib.lister(self.d)[0]["cartes"].values()), self.uniques)   # la fiche suit
        self.assertNotIn("base", damos_bib.lister(self.d)[0])                          # « réimporte le projet » reste affiché
        _, _, r = damos_bib.analyser(self.d, m["id"], sha)                             # ancien résultat : recalculé
        self.assertEqual((len(r), r[0]["statut"]), (self.uniques, damos.IDENTIQUE))
        self.assertNotIn("adresse Damos (WinOLS)", damos_bib.export_csv(p))            # base inconnue : pas de colonne

    def test_csv_adresses_winols(self):
        m = damos_bib.importer(self.d, "a.ols", self.contenu)
        cible, dec = fab.deplacer(self.binaire, self.blocs, [1, 0, 2, 3, 4, 5])
        p, _, r = damos_bib.analyser(self.d, m["id"], damos_bib.deposer_cible(self.d, cible))
        lignes = damos_bib.export_csv(p, r).strip().split("\r\n")
        self.assertEqual(lignes[0].split(";")[-2:], ["adresse Damos (WinOLS)", "adresse fichier (WinOLS)"])
        c = p["cartes"][0]
        self.assertEqual(lignes[1].split(";")[-2:], [f"{c['adresse'] + 0x800000:X}", f"{r[0]['adresse'] + 0x800000:X}"])
        self.assertEqual(damos_bib.export_csv(p).strip().split("\r\n")[1].split(";")[-2:], [f"{c['adresse'] + 0x800000:X}", ""])


class InterfaceTests(unittest.TestCase):
    def setUp(self):
        import app as outil
        self.o = outil
        self.tmp = tempfile.TemporaryDirectory()
        t = self.tmp.name
        from test_demandes import _base
        self.saved = (outil.FS_DB, outil.FS_FILES, outil.PORTAL_CONFIG_PATH, outil.DATA_DIR, outil.CONFIG_PATH, outil.PROD)
        outil.FS_DB, outil.FS_FILES = _base(t), os.path.join(t, "fichiers")
        outil.PORTAL_CONFIG_PATH, outil.DATA_DIR = os.path.join(t, "c.json"), t
        outil.CONFIG_PATH = os.path.join(t, "config.json")
        with open(outil.CONFIG_PATH, "w", encoding="utf-8") as fh:
            json.dump({"secret_key": "x"}, fh)
        outil.PROD = False
        outil._fs_init()
        damos_bib._projets.clear()
        damos_bib._cibles.clear()
        self.c = outil.app.test_client()

    def tearDown(self):
        (self.o.FS_DB, self.o.FS_FILES, self.o.PORTAL_CONFIG_PATH, self.o.DATA_DIR, self.o.CONFIG_PATH, self.o.PROD) = self.saved
        self.tmp.cleanup()

    def test_reponses_avec_base_et_taille(self):
        binaire, cartes, blocs, dossiers, _, _ = _avec_doublons()
        r = self.c.post("/damos/importer", data={"fichier": (io.BytesIO(fab.projet(cartes, binaire, dossiers=dossiers, base=0x800000)), "a.ols")},
                        content_type="multipart/form-data").get_json()
        self.assertEqual(self.c.get("/damos").get_json()["damos"][0]["base"], 0x800000)
        d = self.c.get(f"/damos/{r['id']}/cartes").get_json()
        self.assertEqual((d["base"], d["taille_binaire"], len(d["lignes"])), (0x800000, len(binaire), len(cartes) - 3))
        a = self.c.post(f"/damos/{r['id']}/analyser", data={"fichier": (io.BytesIO(binaire), "o.bin")},
                        content_type="multipart/form-data").get_json()
        self.assertEqual((a["base"], a["taille_binaire"], len(a["lignes"][0])), (0x800000, len(binaire), len(damos_bib.COLONNES)))
        self.assertEqual(self.c.get(f"/damos/{r['id']}/carte/0").get_json()["base"], 0x800000)

    def test_page(self):
        page = self.c.get("/").get_data(as_text=True)
        types = re.search(r'<select id="dm_type">(.*?)</select>', page, re.S).group(1)
        self.assertEqual(re.findall(r'<option value="([^"]*)"', types)[0], "")         # de base : tous les types, valeurs seules comprises
        for attendu in ('id="dm_winols"', 'id="dm_winols_wrap"', "(F362F0, f362, 0x7362F0)"):
            self.assertIn(attendu, page)
        with open(os.path.join(ROOT, "static", "app.js"), encoding="utf-8") as fh:
            js = fh.read()
        for attendu in ("function dmAdresses(", "function dmEcritures(", "t.startsWith(adr.debut)", "function dmDesigne(", "function dmApproches(", 'id="dm_tout"', "l[DM_C.dossiers].includes(+dossier)"):
            self.assertIn(attendu, js)


if __name__ == "__main__":
    unittest.main()
