"""Tests v1.72.4 — lecture des projets WinOLS au format 503 (enregistrements plus longs, commentaires, libellés d'axes,
nombres à virgule, cartes potentielles) à côté du format 479."""
import gzip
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
import fabrique_ols as fab
from matcher import damos, ols


def _projet_503(gros_boutiste=False, **k):
    """Une calibration habillée comme un projet récent : commentaires, libellés d'axes, valeurs à virgule."""
    binaire, cartes, blocs = fab.calibration(3, gros_boutiste)
    binaire = bytearray(binaire)
    for c in cartes:
        c["commentaire"] = "Map:\r\nResponsible::\r\nBosch; SSD"
    carte = next(c for c in cartes if c["type"] == "carte")
    carte["x"]["etiquettes"] = ["Stage_0", "Stage_1", "", "Stage_3"]
    carte["y"]["etiquettes"] = ["Normal"] * 16
    # trois valeurs à virgule écrites dans une zone libre du binaire
    libre = 0x1000
    ordre = ">" if gros_boutiste else "<"
    binaire[libre:libre + 12] = struct.pack(ordre + "3f", 1000.0, 450.5, float("nan"))
    flottantes = [{"nom": "AirFlt_dvolAirMax_C", "desc": "débit maxi", "type": "valeur", "taille": 4, "flottant": True,
                   "adresse": libre, "dossier": 10, "commentaire": "x" * 5000},
                  {"nom": "AirFlt_Courbe", "desc": "trois points", "type": "courbe", "cols": 3, "taille": 4,
                   "flottant": True, "adresse": libre, "dossier": 10, "unite": "m3/h", "facteur": 2.0,
                   "x": {"valeurs": [1.0, 2.0, 3.0]}}]
    return bytes(binaire), cartes + flottantes, blocs, k


class Format503Tests(unittest.TestCase):
    def test_lecture(self):
        for gros in (False, True):
            binaire, cartes, blocs, _ = _projet_503(gros)
            contenu = fab.projet(cartes, binaire, {"marque": "New Holland", "calculateur": "EDC17CV41"},
                                 {10: "B101: \"SSD_Bosch\""}, version_format=503, base=0, gros_boutiste=gros)
            p = ols.lire(contenu)
            self.assertEqual((p["infos"]["format"], p["infos"]["marque"], p["gros_boutiste"], p["base"]), (503, "New Holland", gros, 0))
            self.assertEqual((p["annoncees"], p["lues"], p["ignorees"], p["potentielles"]), (len(cartes) + 1, len(cartes) + 1, 0, 0))
            self.assertEqual((len(p["cartes"]), p["binaire"], p["dossiers"][10]), (len(cartes), binaire, 'B101: "SSD_Bosch"'))
            for lu, attendu in zip(p["cartes"], cartes):
                self.assertEqual((lu["nom"], lu["type"], lu["adresse"], lu["taille"], lu["cols"], lu["rows"]),
                                 (attendu["nom"], attendu["type"], attendu["adresse"], attendu["taille"],
                                  attendu.get("cols", 1), attendu.get("rows", 1)))
            carte = next(c for c in p["cartes"] if c["type"] == "carte")
            v = damos.valeurs_carte(p, carte)
            self.assertTrue(all(a < b for a, b in zip(v["x"], v["x"][1:])))                 # les libellés n'ont rien décalé
            self.assertEqual(carte["y"]["unite"], "mbar")

    def test_nombres_a_virgule(self):
        binaire, cartes, _, _ = _projet_503()
        p = ols.lire(fab.projet(cartes, binaire, version_format=503, gros_boutiste=False))
        v, c = (next(x for x in p["cartes"] if x["nom"] == n) for n in ("AirFlt_dvolAirMax_C", "AirFlt_Courbe"))
        self.assertTrue(v["flottant"] and c["flottant"] and not v["signe"])
        self.assertNotIn("flottant", p["cartes"][0])
        self.assertEqual(damos.valeurs_carte(p, v)["z"], [[1000.0]])
        self.assertEqual(damos.valeurs_carte(p, c)["z"], [[2000.0, 901.0, None]])           # facteur 2 ; NaN → pas de valeur
        self.assertEqual(ols.valeurs(binaire, 0x1000, 3, 4, False, flottant=True), [1000.0, 450.5, None])
        self.assertEqual(ols.valeurs(binaire, 0x1000, 1, 4, False), [struct.unpack("<I", struct.pack("<f", 1000.0))[0]])
        self.assertIsNone(ols.valeurs(binaire, len(binaire) - 2, 1, 4, False, flottant=True))

    def test_type_5_et_cartes_inexploitables(self):
        binaire, cartes, _, _ = _projet_503()
        carte = next(c for c in cartes if c["type"] == "carte")
        carte["genre"] = 5                                                                  # l'autre type de carte de WinOLS
        inconnues = [dict(cartes[1], nom="TYPE_9", genre=9), dict(cartes[2], nom="RANGEMENT_12", org=12),
                     dict(cartes[3], nom="HUIT_OCTETS", taille=8, org=5)]
        p = ols.lire(fab.projet(cartes[:5] + inconnues + cartes[5:], binaire, version_format=503, gros_boutiste=False))
        self.assertEqual((len(p["cartes"]), p["ignorees"], p["lues"]), (len(cartes), 3, len(cartes) + 4))
        self.assertEqual(next(c for c in p["cartes"] if c["nom"] == carte["nom"])["type"], "carte")
        self.assertFalse({"TYPE_9", "RANGEMENT_12", "HUIT_OCTETS"} & {c["nom"] for c in p["cartes"]})
        self.assertEqual([c["nom"] for c in p["cartes"]], [c["nom"] for c in cartes])      # la lecture ne s'est pas décalée

    def test_cartes_potentielles_passees(self):
        binaire, cartes, _, _ = _projet_503()
        potentielles = [{"desc": 'Map "Bosch III 8"', "type": "carte", "cols": 6, "rows": 5, "taille": 1, "adresse": 0x2000 + 30 * i,
                         "x": {"adresse": 0x1800, "taille": 1}, "y": {"adresse": 0x1810, "taille": 1}} for i in range(7)]
        for version in (479, 503):
            p = ols.lire(fab.projet(cartes if version == 503 else cartes[:-2], binaire, dossiers={10: "B101", 218: "Potential maps"},
                                    version_format=version, gros_boutiste=False, potentielles=potentielles))
            self.assertEqual(p["potentielles"], 7, version)
            self.assertFalse(any(c["desc"].startswith("Map \"Bosch") for c in p["cartes"]))
            self.assertEqual(p["dossiers"][218], "Potential maps")                          # les dossiers, écrits après, sont lus

    def test_ordre_des_octets_sans_axe(self):
        """Un projet sans axe dans le binaire : on suit le rangement que le projet note pour ses cartes."""
        for gros in (False, True):
            binaire, cartes, _ = fab.calibration(2, gros)
            sans_axe = [c for c in cartes if c["type"] == "valeur"]
            p = ols.lire(fab.projet(sans_axe, binaire, version_format=503, gros_boutiste=gros))
            self.assertEqual((p["gros_boutiste"], p["ordre_declare"], p["axes_lus"]), (gros, gros, (0, 0)))

    def test_lecture_interrompue_signalee(self):
        binaire, cartes, _, _ = _projet_503()
        contenu = bytearray(fab.projet(cartes, binaire, version_format=503, gros_boutiste=False))
        o = contenu.index(b"CARTE_4_0")
        contenu[o - 4:o] = b"\x7f\x7f\x7f\x7f"                                               # un enregistrement abîmé
        p = ols.lire(bytes(contenu))
        self.assertEqual(p["annoncees"], len(cartes) + 1)
        self.assertLess(p["lues"], p["annoncees"])
        self.assertTrue(all(c["nom"] != "CARTE_4_0" for c in p["cartes"]))
        self.assertEqual(p["cartes"][0]["nom"], cartes[0]["nom"])

    def test_format_inconnu_refuse(self):
        binaire, cartes, _, _ = _projet_503()
        bon = fab.projet(cartes, binaire, version_format=503, gros_boutiste=False)
        o = bon.index(b"\x77\x33\x88\x11") + 5
        for mauvais in (bon[:o] + struct.pack("<i", 0) + bon[o + 4:],                       # zéro carte annoncée
                        bon[:o + 9] + b"\x00" * 7 + bon[o + 9:],                            # enregistrements décalés
                        bon.replace(fab.MARQUEUR + struct.pack("<i", 31) + b"Map:", b"\x00\x00\x00\x01" + struct.pack("<i", 31) + b"Map:")):
            with self.assertRaises(ols.ErreurOls) as e:
                ols.lire(mauvais)
            self.assertIn("format non reconnu (version 503)", str(e.exception))


class Bibliotheque503Tests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        damos_bib._projets.clear()
        damos_bib._cibles.clear()

    def tearDown(self):
        self.tmp.cleanup()

    def test_import_recherche_et_fiche(self):
        binaire, cartes, blocs, _ = _projet_503()
        potentielles = [{"desc": "Map", "type": "carte", "cols": 3, "rows": 3, "taille": 1, "adresse": 0x2000}]
        m = damos_bib.importer(self.tmp.name, "nh.ols", fab.projet(cartes, binaire, {"marque": "New Holland"}, version_format=503,
                                                                  gros_boutiste=False, potentielles=potentielles))
        self.assertEqual((m["annoncees"], m["lues"], m["ignorees"], m["potentielles"], m["gros_boutiste"], m["infos"]["format"]),
                         (len(cartes) + 1, len(cartes) + 1, 0, 1, False, 503))
        p = damos_bib.charger(self.tmp.name, m["id"])
        i = next(k for k, c in enumerate(p["cartes"]) if c["nom"] == "AirFlt_Courbe")
        d = damos_bib.detail(p, i)
        self.assertEqual((d["flottant"], d["valeurs"]["z"], d["valeurs"]["x"]), (True, [[2000.0, 901.0, None]], [1.0, 2.0, 3.0]))
        json.dumps(d, allow_nan=False)                                                      # rien que le navigateur refuse
        self.assertFalse(damos_bib.detail(p, 0)["flottant"])
        self.assertIn(";à virgule;", damos_bib.export_csv(p))
        cible, dec = fab.deplacer(binaire, blocs, [2, 0, 4, 1, 5, 3])
        _, _, r = damos_bib.analyser(self.tmp.name, m["id"], damos_bib.deposer_cible(self.tmp.name, cible))
        for c, x in zip(p["cartes"], r):
            if c["adresse"] >= blocs[0][0]:
                self.assertEqual(x["adresse"], c["adresse"] + fab.decalage_de(blocs, dec, c["adresse"]), c["nom"])

    def test_reponses_compressees(self):
        import app as outil
        from test_demandes import _base
        t = self.tmp.name
        saved = (outil.FS_DB, outil.FS_FILES, outil.PORTAL_CONFIG_PATH, outil.DATA_DIR, outil.CONFIG_PATH, outil.PROD)
        try:
            outil.FS_DB, outil.FS_FILES = _base(t), os.path.join(t, "fichiers")
            outil.PORTAL_CONFIG_PATH, outil.DATA_DIR, outil.CONFIG_PATH = os.path.join(t, "c.json"), t, os.path.join(t, "config.json")
            with open(outil.CONFIG_PATH, "w", encoding="utf-8") as fh:
                json.dump({"secret_key": "x"}, fh)
            outil.PROD = False
            outil._fs_init()
            c = outil.app.test_client()
            binaire, cartes, _, _ = _projet_503()
            r = c.post("/damos/importer", data={"fichier": (io.BytesIO(fab.projet(cartes, binaire, version_format=503, gros_boutiste=False)), "a.ols")},
                       content_type="multipart/form-data")
            self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
            ident = r.get_json()["id"]
            clair = c.get(f"/damos/{ident}/cartes")
            self.assertEqual((clair.headers.get("Content-Encoding"), len(clair.get_json()["lignes"])), (None, len(cartes)))
            gz = c.get(f"/damos/{ident}/cartes", headers={"Accept-Encoding": "gzip, deflate"})
            self.assertEqual(gz.headers["Content-Encoding"], "gzip")
            self.assertEqual(json.loads(gzip.decompress(gz.data)), clair.get_json())
            self.assertLess(len(gz.data), len(clair.data) / 3)
            a = c.post(f"/damos/{ident}/analyser", data={"fichier": (io.BytesIO(binaire), "o.bin")},
                       content_type="multipart/form-data", headers={"Accept-Encoding": "gzip"})
            self.assertEqual(json.loads(gzip.decompress(a.data))["bilan"]["identique"], len(cartes))
        finally:
            (outil.FS_DB, outil.FS_FILES, outil.PORTAL_CONFIG_PATH, outil.DATA_DIR, outil.CONFIG_PATH, outil.PROD) = saved


if __name__ == "__main__":
    unittest.main()
