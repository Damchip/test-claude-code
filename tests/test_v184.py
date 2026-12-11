"""Tests v1.84 — retoucher les points d'un axe rangé dans le fichier."""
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


class Socle(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.d = self.tmp.name
        damos_bib._projets.clear()
        damos_bib._cibles.clear()
        self.ori, cartes, self.blocs = fab.calibration()
        self.cartes = [dict(c) for c in cartes]
        modele = next(c for c in self.cartes if c["nom"] == "CARTE_1_0")
        # une seconde carte qui se sert du même axe X que CARTE_1_0
        self.cartes.append(dict(next(c for c in self.cartes if c["nom"] == "CARTE_1_1"), nom="JUMELLE", x=dict(modele["x"])))
        self.id = damos_bib.importer(self.d, "p.ols", fab.projet(self.cartes, self.ori))["id"]
        self.p = damos_bib.charger(self.d, self.id)
        B, self.dec = fab.deplacer(self.ori, self.blocs, [2, 0, 1, 5, 3, 4])
        self.B = bytes(B)
        self.sha = damos_bib.deposer_cible(self.d, self.B)
        self.r = damos_bib.analyser(self.d, self.id, self.sha)[2]
        self.ix = lambda nom: next(k for k, c in enumerate(self.p["cartes"]) if c["nom"] == nom)
        self.i = self.ix("CARTE_3_1")                                    # une carte dont les axes ne servent qu'à elle
        self.c = self.p["cartes"][self.i]
        self.x = damos_bib.detail(self.p, self.i, self.B, self.r)["valeurs"]["x_cible"]
        self.y = damos_bib.detail(self.p, self.i, self.B, self.r)["valeurs"]["y_cible"]

    def tearDown(self):
        self.tmp.cleanup()

    def axe(self, cle, points, i=None, **kw):
        return damos_bib.modifier_axe(self.d, self.id, self.sha, self.i if i is None else i, cle, points, **kw)


class AxesTests(Socle):
    def test_retoucher_un_point_puis_le_rendre(self):
        nouveau = (self.x[1] + self.x[2]) / 2
        f, bornees = self.axe("x", [[1, nouveau]])
        v = f["valeurs"]
        self.assertEqual((bornees, v["x_cible"][1], v["x_origine"], v["x_cible"][:1] + v["x_cible"][2:], v["y_origine"], v["z_origine"], f["retouches"]),
                         (0, round(nouveau), self.x, self.x[:1] + self.x[2:], None, None, 0))
        modifs = damos_bib.lire_modifs(self.d, self.id, self.sha)
        self.assertEqual(list(modifs), [self.r[self.i]["x"]["adresse"] + 2])            # rangé à l'adresse du point, dans le fichier
        self.assertEqual(struct.unpack(">H", modifs[self.r[self.i]["x"]["adresse"] + 2])[0], round(nouveau))
        self.assertEqual(damos_bib.retouches_par_carte(self.p, self.r, modifs, self.B), {self.i: 1})
        self.assertEqual(damos_bib.lignes(self.p, self.r, modifs, self.B)[self.i][damos_bib.COLONNES.index("retouches")], 1)
        f, _ = self.axe("y", [[0, self.y[0] + 0.5], [2, self.y[2] - 0.5]])                 # l'axe Y, facteur 0,5
        self.assertEqual((f["valeurs"]["y_cible"][0], f["valeurs"]["y_cible"][2], f["valeurs"]["y_origine"]), (self.y[0] + 0.5, self.y[2] - 0.5, self.y))
        self.assertEqual(damos_bib.retouches_par_carte(self.p, self.r, damos_bib.lire_modifs(self.d, self.id, self.sha), self.B), {self.i: 3})
        f, _ = self.axe("x", [[1, None]])                                                 # rendre le point : None, ou sa valeur d'origine
        self.assertEqual((f["valeurs"]["x_cible"], f["valeurs"]["x_origine"]), (self.x, None))
        f, _ = self.axe("y", [[0, self.y[0]], [2, self.y[2]]])
        self.assertEqual((f["valeurs"]["y_origine"], damos_bib.lire_modifs(self.d, self.id, self.sha)), (None, {}))

    def test_l_axe_doit_rester_croissant(self):
        for points in ([[1, self.x[2]]], [[1, self.x[2] + 5]], [[1, self.x[0]]], [[0, self.x[1] + 1]], [[2, self.x[1] - 1], [3, self.x[1] - 2]]):
            with self.assertRaises(damos_bib.ErreurDamos) as e:
                self.axe("x", points)
            self.assertIn("plus croissant", str(e.exception))
        self.assertEqual(damos_bib.lire_modifs(self.d, self.id, self.sha), {})
        self.axe("x", [[1, self.x[2] - 1], [2, self.x[3] - 1]])                           # deux points déplacés ensemble, toujours dans l'ordre
        f, bornees = self.axe("x", [[len(self.x) - 1, 10 ** 9]])                          # le dernier point peut monter : borné à ce que la cellule contient
        self.assertEqual((bornees, f["valeurs"]["x_cible"][-1]), (1, 65535))

    def test_refus(self):
        for cle, points, texte in (("z", [[0, 1]], "Axe inconnu"), ("x", [], "Aucun point"), ("x", [[99, 1]], "hors de l'axe"), ("x", [[0, "a"]], "illisible"),
                                   ("x", [[0, float("nan")]], "illisible"), ("x", [["a", 1]], "mal désigné"), ("x", "rien", "Aucun point")):
            with self.assertRaises(damos_bib.ErreurDamos) as e:
                self.axe(cle, points)
            self.assertIn(texte, str(e.exception), (cle, points))
        v = self.ix(next(c["nom"] for c in self.p["cartes"] if c["type"] == "valeur"))
        with self.assertRaises(damos_bib.ErreurDamos) as e:
            self.axe("x", [[0, 1]], i=v)                                                  # une valeur seule n'a pas d'axe
        self.assertIn("pas rangé dans le fichier", str(e.exception))
        for i in (-1, 10 ** 6, "3", True):
            with self.assertRaises(damos_bib.ErreurDamos):
                damos_bib.modifier_axe(self.d, self.id, self.sha, i, "x", [[0, 1]])
        r = [dict(x) for x in self.r]
        r[self.i] = dict(r[self.i], statut=damos.DEDUITE)
        with mock.patch.object(damos_bib, "_rechercher", return_value=(self.p, self.B, r)):
            with self.assertRaises(damos_bib.ErreurDamos) as e:
                self.axe("x", [[1, self.x[1] + 1]])
            self.assertIn("n'est pas prouvée", str(e.exception))
            self.assertEqual(self.axe("x", [[1, self.x[1] + 1]], confirme=True)[0]["valeurs"]["x_cible"][1], self.x[1] + 1)
        r[self.i] = dict(r[self.i], x={"adresse": None, "statut": damos.INTROUVABLE})
        with mock.patch.object(damos_bib, "_rechercher", return_value=(self.p, self.B, r)):
            with self.assertRaises(damos_bib.ErreurDamos):
                self.axe("x", [[1, self.x[1] + 1]], confirme=True)                        # axe non retrouvé dans le fichier

    def test_axe_partage_a_confirmer(self):
        i = self.ix("CARTE_1_0")
        x = damos_bib.detail(self.p, i, self.B, self.r)["valeurs"]["x_cible"]
        with self.assertRaises(damos_bib.AxePartage) as e:
            self.axe("x", [[1, x[1] + 1]], i=i)
        self.assertEqual((e.exception.cartes, "JUMELLE" in str(e.exception), damos_bib.lire_modifs(self.d, self.id, self.sha)), (["JUMELLE"], True, {}))
        f, _ = self.axe("x", [[1, x[1] + 1]], i=i, partage=True)
        self.assertEqual(f["valeurs"]["x_cible"][1], x[1] + 1)
        modifs = damos_bib.lire_modifs(self.d, self.id, self.sha)
        j = self.ix("JUMELLE")
        self.assertEqual(damos_bib.detail(self.p, j, self.B, self.r, modifs)["valeurs"]["x_cible"][1], x[1] + 1)      # l'autre carte a bougé avec
        self.assertEqual(damos_bib.retouches_par_carte(self.p, self.r, modifs, self.B), {i: 1, j: 1})
        self.assertEqual(self.axe("x", [[2, x[2]]], i=i)[1], 0)                           # un point remis tel quel ne change rien : pas de question

    def test_le_controle_et_le_recalage_en_tiennent_compte(self):
        self.axe("x", [[1, self.x[1] + 1]])
        d = damos_bib.controler(self.d, self.id, self.sha)
        axes = next(x for x in d["points"] if x["titre"] == "Axes")
        self.assertEqual((axes["niveau"], axes["detail"]), ("attention", f"1 axe modifié, toujours dans l'ordre : X de {self.c['nom']}."))
        hors = next(x for x in d["points"] if x["titre"] == "Octets hors des cartes")
        self.assertEqual((hors["niveau"], d["octets"]["hors_cartes"], d["octets"]["plages_hors"]), ("ok", 0, []))      # l'axe retouché n'est pas « hors des cartes »
        with self.assertRaises(damos_bib.ErreurDamos) as e:
            damos_bib.recaler(self.d, self.id, self.sha, self.i, self.r[self.i]["adresse"] + 2)
        self.assertIn("retouches", str(e.exception))
        with mock.patch("matcher.checksum.apply", return_value={"status": "inconnu", "note": "", "data": None, "ready": False}):
            damos_bib.preparer_fichier(self.d, self.id, self.sha)
        prepare = damos_bib.fichier_modifie(self.d, self.id, self.sha)
        a = self.r[self.i]["x"]["adresse"] + 2
        self.assertEqual(([k for k, (u, w) in enumerate(zip(self.B, prepare)) if u != w], struct.unpack_from(">H", prepare, a)[0]), ([a + 1], self.x[1] + 1))


class RoutesTests(Socle):
    def setUp(self):
        super().setUp()
        import app as outil
        self.o = outil
        t = self.d
        from test_demandes import _base
        self.saved = (outil.FS_DB, outil.FS_FILES, outil.PORTAL_CONFIG_PATH, outil.DATA_DIR, outil.CONFIG_PATH, outil.PROD)
        outil.FS_DB, outil.FS_FILES = _base(t), os.path.join(t, "fichiers")
        outil.PORTAL_CONFIG_PATH, outil.DATA_DIR, outil.CONFIG_PATH = os.path.join(t, "c.json"), t, os.path.join(t, "config.json")
        with open(outil.CONFIG_PATH, "w", encoding="utf-8") as fh:
            json.dump({"secret_key": "x"}, fh)
        outil.PROD = False
        outil._fs_init()
        self.cl = outil.app.test_client()

    def tearDown(self):
        (self.o.FS_DB, self.o.FS_FILES, self.o.PORTAL_CONFIG_PATH, self.o.DATA_DIR, self.o.CONFIG_PATH, self.o.PROD) = self.saved
        super().tearDown()

    def test_route(self):
        u = f"/damos/{self.id}/carte/{self.i}/axe?cible={self.sha}"
        r = self.cl.post(u, json={"axe": "x", "points": [[1, self.x[1] + 2]]})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True)[:300])
        d = r.get_json()
        self.assertEqual((d["carte"]["valeurs"]["x_cible"][1], d["carte"]["valeurs"]["x_origine"][1], d["modifs"]["cellules"], [m["i"] for m in d["modifs"]["cartes"]]),
                         (self.x[1] + 2, self.x[1], 1, [self.i]))
        self.assertEqual(self.cl.post(u, json={"axe": "x", "points": [[1, self.x[3]]]}).status_code, 400)
        i = self.ix("CARTE_1_0")
        x = damos_bib.detail(self.p, i, self.B, self.r)["valeurs"]["x_cible"]
        r = self.cl.post(f"/damos/{self.id}/carte/{i}/axe?cible={self.sha}", json={"axe": "x", "points": [[1, x[1] + 1]]})
        self.assertEqual((r.status_code, r.get_json()["partage"]), (409, ["JUMELLE"]))
        self.assertEqual(self.cl.post(f"/damos/{self.id}/carte/{i}/axe?cible={self.sha}", json={"axe": "x", "points": [[1, x[1] + 1]], "partage": True}).status_code, 200)
        self.o.PROD = True
        self.o.equipe.init_db(self.o.FS_DB)
        with self.cl.session_transaction() as s:
            s["tech_id"] = self.o.equipe.creer(self.o.FS_DB, "victor", "Victor", "technicien", "tech-solide-12")
        self.assertEqual(self.cl.post(u, json={"axe": "x", "points": [[1, self.x[1] + 2]]}).status_code, 403)

    def test_page(self):
        with open(os.path.join(ROOT, "static", "app.js"), encoding="utf-8") as fh:
            js = fh.read()
        for attendu in ("async function dmEcrireAxe(axe, points, message, sens, partage)", "function dmChoisirAxe(axe, rang)", 'data-axe="${k}"', "/axe?cible="):
            self.assertIn(attendu, js)


if __name__ == "__main__":
    unittest.main()
