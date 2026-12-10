"""Tests v1.76.1 — report d'un travail : le pourcentage quand la carte diffère, façon choisie carte par carte, et
pourcentage relu aux points des axes quand ils ne sont pas les mêmes."""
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


class Socle(unittest.TestCase):
    """Le travail est fait sur la version A ; le fichier à modifier est une version B dont les blocs sont rangés
    autrement. Chaque essai y change ce qu'il lui faut."""
    ORDRE = [2, 0, 1, 5, 3, 4]

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.d = self.tmp.name
        damos_bib._projets.clear()
        damos_bib._cibles.clear()
        self.oriA, self.cartes, self.blocs = fab.calibration()
        self.id = damos_bib.importer(self.d, "p.ols", fab.projet(self.cartes, self.oriA))["id"]
        self.p = damos_bib.charger(self.d, self.id)
        B, self.dec = fab.deplacer(self.oriA, self.blocs, self.ORDRE)
        self.B = bytearray(B)
        self.vrai = lambda a: a + fab.decalage_de(self.blocs, self.dec, a)
        # une carte dont toutes les valeurs sont nettement positives : les pourcentages y sont parlants
        self.i = next(k for k, c in enumerate(self.p["cartes"]) if c["type"] == "carte" and min(self.brutes(k, self.oriA)) > 200)
        self.c = self.p["cartes"][self.i]
        self.a = self.c["adresse"]

    def tearDown(self):
        self.tmp.cleanup()

    def brutes(self, i, fichier, adresse=None):
        c = self.p["cartes"][i]
        return list(struct.unpack_from(f">{c['cols'] * c['rows']}h", fichier, c["adresse"] if adresse is None else adresse))

    def deposer(self, mod):
        self.sha, self.shaO, self.shaM = (damos_bib.deposer_cible(self.d, bytes(x)) for x in (self.B, self.oriA, mod))
        _, _, self.r = damos_bib.analyser(self.d, self.id, self.sha)

    def ecrites(self, i=None):
        """Les valeurs brutes de la carte dans le fichier à modifier, retouches comprises."""
        i = self.i if i is None else i
        c, modifs = self.p["cartes"][i], damos_bib.lire_modifs(self.d, self.id, self.sha)
        a = self.r[i]["adresse"]
        return [struct.unpack(">h", modifs.get(a + 2 * k, bytes(self.B[a + 2 * k:a + 2 * k + 2])))[0] for k in range(c["cols"] * c["rows"])]

    def reporter(self, *args, **kw):
        return damos_bib.reporter(self.d, self.id, self.sha, self.shaO, self.shaM, *args, **kw)


class PourcentageTests(Socle):
    def setUp(self):
        super().setUp()
        self.o = self.brutes(self.i, self.oriA)
        mod = bytearray(self.oriA)
        self.m = list(self.o)
        for k in (0, 1, 2):                                                   # +10 % sur trois cellules
            self.m[k] = round(self.o[k] * 1.1)
        struct.pack_into(f">{len(self.m)}h", mod, self.a, *self.m)
        # dans la version B, la carte part 20 % plus haut sur les cellules 0 et 1 ; la cellule 2 part de la même valeur
        self.b = list(self.o)
        self.b[0], self.b[1] = round(self.o[0] * 1.2), round(self.o[1] * 1.2)
        struct.pack_into(f">{len(self.b)}h", self.B, self.vrai(self.a), *self.b)
        self.deposer(mod)

    def test_par_defaut_la_carte_qui_differe_recoit_le_pourcentage(self):
        f = self.reporter([self.i])
        self.assertEqual((f["cartes"], f["cellules"], f["facons"], f["relues"], f["en_ecart"], f["refusees"]), (1, 3, {"pct": 1}, 0, 0, []))
        e = self.ecrites()
        for k in (0, 1):
            self.assertAlmostEqual(e[k], self.b[k] * self.m[k] / self.o[k], delta=0.5)
            self.assertNotEqual(e[k], self.m[k])                              # ni la valeur du MOD…
            self.assertNotEqual(e[k], self.b[k] + self.m[k] - self.o[k])      # … ni le même écart
        self.assertEqual(e[2], self.m[2])                                     # même départ : la valeur du MOD, exactement
        self.assertEqual(e[3:], self.b[3:])

    def test_meme_depart_toutes_les_facons_donnent_la_valeur_du_mod(self):
        for mode in damos_bib.MODES_REPORT:
            self.assertEqual(damos_bib._nouvelle(mode, 0.3, 0.3, 0.9), 0.9, mode)      # 0.3 * (0.9 / 0.3) et 0.3 + (0.9 - 0.3) n'y tombent pas
        self.assertEqual(damos_bib._nouvelle("pct", 12.0, 10.0, 11.0), 12.0 * 1.1)
        self.assertEqual(damos_bib._nouvelle("pct", 12.0, 0.0, 3.0), 15.0)    # départ nul dans le travail : l'écart
        self.assertEqual(damos_bib._nouvelle("ecart", 12.0, 10.0, 11.0), 13.0)
        self.assertEqual(damos_bib._nouvelle("valeur", 12.0, 10.0, 11.0), 11.0)

    def test_facon_choisie_carte_par_carte(self):
        autre = next(k for k, c in enumerate(self.p["cartes"]) if c["type"] == "carte" and k != self.i)
        mod = bytearray(damos_bib.lire_cible(self.d, self.shaM))
        o2 = self.brutes(autre, self.oriA)
        struct.pack_into(">h", mod, self.p["cartes"][autre]["adresse"], o2[0] + 50)
        b2 = self.vrai(self.p["cartes"][autre]["adresse"])
        struct.pack_into(">h", self.B, b2, o2[0] + 10)                        # elle aussi part d'ailleurs dans la version B
        self.deposer(mod)
        f = self.reporter([self.i, autre], "pct", {str(autre): "ecart"})
        self.assertEqual((f["cartes"], f["facons"]), (2, {"pct": 1, "ecart": 1}))
        self.assertEqual(self.ecrites(autre)[0], o2[0] + 10 + 50)
        self.assertAlmostEqual(self.ecrites()[0], self.b[0] * self.m[0] / self.o[0], delta=0.5)
        f = self.reporter([self.i, autre], "valeur", {autre: "pct", self.i: "valeur"})      # clés en nombres acceptées
        self.assertEqual((f["facons"], self.ecrites()[0]), ({"valeur": 1, "pct": 1}, self.m[0]))
        with self.assertRaises(damos_bib.ErreurDamos):
            self.reporter([self.i], "pct", {str(self.i): "au hasard"})
        self.assertEqual(self.reporter([self.i], "pct", "n'importe quoi")["facons"], {"pct": 1})

    def test_depart_nul_dans_le_travail(self):
        mod = bytearray(self.oriA)
        ori = bytearray(self.oriA)
        struct.pack_into(">h", ori, self.a + 8, 0)                            # cellule 4 : zéro dans l'ORI du travail
        struct.pack_into(">h", mod, self.a + 8, 64)
        self.oriA = bytes(ori)
        self.deposer(mod)
        plan = {x["i"]: x for x in damos_bib.plan_report(self.d, self.id, self.sha, self.shaO, self.shaM)["cartes"]}
        self.assertEqual((plan[self.i]["cellules"], plan[self.i]["pct_min"], plan[self.i]["pct_max"], plan[self.i]["facon"]), (1, None, None, "ecart"))
        f = self.reporter([self.i])                                           # la façon proposée : l'écart
        self.assertEqual((f["cellules"], f["facons"], f["en_ecart"], self.ecrites()[4]), (1, {"ecart": 1}, 0, self.b[4] + 64))
        f = self.reporter([self.i], "pct")                                    # le pourcentage demandé : la cellule passe quand même en écart, et c'est dit
        self.assertEqual((f["cellules"], f["facons"], f["en_ecart"], self.ecrites()[4]), (1, {"pct": 1}, 1, self.b[4] + 64))

    def test_carte_autour_de_zero_l_ecart_est_propose(self):
        o, m, b = [-2.0, 4.0, 6.0], [-1.0, 5.0, 6.0], [1.0, 5.0, 6.0]
        self.assertEqual(damos_bib._facon_proposee(o, m), "ecart")            # cellules changées de part et d'autre de zéro
        self.assertEqual(damos_bib._facon_proposee([2.0, 4.0, -6.0], [3.0, 5.0, -6.0]), "pct")       # la cellule négative n'est pas changée
        self.assertEqual(damos_bib._facon_proposee([2.0, 4.0, -6.0], [3.0, 5.0, -6.0], [2.5, 4.0, -6.0]), "pct")
        self.assertEqual(damos_bib._facon_proposee([2.0, 4.0, -6.0], [3.0, 5.0, -6.0], [-2.5, 4.0, -6.0]), "ecart")   # ici la cellule est de l'autre côté
        self.assertEqual(damos_bib._facon_proposee([2.0, 4.0, 6.0], [3.0, 5.0, 6.0], [2.5, 4.0, -6.0]), "pct")
        self.assertEqual(damos_bib._facon_proposee([2.0, 4.0, 6.0], [3.0, 5.0, 6.0], [2.5, 4.0, -6.0], partout=True), "ecart")
        self.assertEqual(damos_bib._facon_proposee([0.0, 4.0], [3.0, 5.0]), "ecart")
        self.assertEqual(damos_bib._facon_proposee([0.3, 40.0], [1.8, 40.0]), "ecart")       # tout près de zéro : +1,5 ferait « +500 % »
        self.assertEqual(damos_bib._facon_proposee([10.0, 40.0], [11.0, 44.0]), "pct")
        self.assertEqual(damos_bib._facon_proposee([-10.0, -40.0], [-11.0, -44.0]), "pct")
        self.assertEqual(damos_bib._facon_proposee([14.35], [9.8]), "pct")                   # une valeur seule
        self.assertEqual(damos_bib._facon_proposee([None, 4.0], [3.0, 5.0]), "pct")
        # sur un fichier : la cellule 0 passe sous zéro dans l'ORI du travail
        ori, mod = bytearray(self.oriA), bytearray(damos_bib.lire_cible(self.d, self.shaM))
        struct.pack_into(">h", ori, self.a, -self.o[0])
        struct.pack_into(">h", mod, self.a, -self.o[0] + 30)
        self.oriA = bytes(ori)
        self.deposer(mod)
        x = next(x for x in damos_bib.plan_report(self.d, self.id, self.sha, self.shaO, self.shaM)["cartes"] if x["i"] == self.i)
        self.assertEqual((x["facon"], x["pct_min"], x["cellules"]), ("ecart", None, 3))
        f = self.reporter([self.i])
        self.assertEqual((f["facons"], self.ecrites()[0], self.ecrites()[1]), ({"ecart": 1}, self.b[0] + 30, self.b[1] + self.m[1] - self.o[1]))
        f = self.reporter([self.i], damos_bib.MODE_PROPOSE, {str(self.i): "pct"})
        self.assertEqual(f["facons"], {"pct": 1})
        self.assertAlmostEqual(self.ecrites()[1], self.b[1] * self.m[1] / self.o[1], delta=0.5)

    def test_plan_donne_les_pourcentages(self):
        x = next(x for x in damos_bib.plan_report(self.d, self.id, self.sha, self.shaO, self.shaM)["cartes"] if x["i"] == self.i)
        pct = [(self.m[k] / self.o[k] - 1) * 100 for k in (0, 1, 2)]
        self.assertEqual((x["etat"], x["coche"], x["relu"], x["touchees_differentes"], x["facon"]), ("differente", False, False, 2, "pct"))
        self.assertAlmostEqual(x["pct_min"], min(pct))
        self.assertAlmostEqual(x["pct_max"], max(pct))
        self.assertTrue(9 < x["pct_min"] <= x["pct_max"] < 11)
        json.dumps(x, allow_nan=False)


class AxesDifferentsTests(Socle):
    """La version B a d'autres points sur l'axe X de la carte : chaque point tombe à mi-chemin entre deux points de la
    version A. Le travail monte toute la colonne J de 10 %."""
    J = 3

    def setUp(self):
        super().setUp()
        self.cols, self.rows = self.c["cols"], self.c["rows"]
        self.o = self.brutes(self.i, self.oriA)
        self.m = list(self.o)
        for l in range(self.rows):
            self.m[l * self.cols + self.J] = round(self.o[l * self.cols + self.J] * 1.1)
        self.mod = bytearray(self.oriA)
        struct.pack_into(f">{len(self.m)}h", self.mod, self.a, *self.m)
        self.ax = self.c["x"]["adresse"]
        self.x = list(struct.unpack_from(f">{self.cols}H", self.oriA, self.ax))
        milieux = [(p + q) // 2 for p, q in zip(self.x, self.x[1:])] + [self.x[-1] + 50]
        self.part = [(mi - p) / (q - p) for mi, p, q in zip(milieux, self.x, self.x[1:])]   # où tombe chaque point de B
        struct.pack_into(f">{self.cols}H", self.B, self.vrai(self.ax), *milieux)

    def attendu(self, l, k, mode):
        """La valeur attendue à (l, k) de la version B : le changement du travail relu entre les colonnes k et k + 1 de A."""
        def changement(kk):
            o, m = self.o[l * self.cols + kk], self.m[l * self.cols + kk]
            return m / o if mode == "pct" else m - o
        g = changement(k) if k == self.cols - 1 else changement(k) + (changement(k + 1) - changement(k)) * self.part[k]
        b = self.o[l * self.cols + k]
        return b * g if mode == "pct" else b + g

    def test_plan(self):
        self.deposer(self.mod)
        x = next(x for x in damos_bib.plan_report(self.d, self.id, self.sha, self.shaO, self.shaM)["cartes"] if x["i"] == self.i)
        self.assertEqual((x["etat"], x["coche"], x["relu"], x["cellules"], x["touchees_differentes"]), ("axes", False, True, self.rows, 0))

    def test_pourcentage_et_ecart_relus_aux_points_des_axes(self):
        self.deposer(self.mod)
        for mode in ("pct", "ecart"):
            damos_bib.annuler_modifs(self.d, self.id, self.sha)
            f = self.reporter([self.i], mode)
            self.assertEqual((f["cartes"], f["cellules"], f["relues"], f["en_ecart"]), (1, 2 * self.rows, 1, 0), mode)
            e = self.ecrites()
            for l in range(self.rows):
                for k in range(self.cols):
                    v = e[l * self.cols + k]
                    if k in (self.J - 1, self.J):                             # les deux points de B qui encadrent la colonne J de A
                        self.assertAlmostEqual(v, self.attendu(l, k, mode), delta=0.51, msg=(mode, l, k))
                        self.assertGreater(v, self.o[l * self.cols + k] + 3)                       # un vrai changement…
                        self.assertLess(v, self.m[l * self.cols + self.J] - 3 if k == self.J else 10 ** 6)   # … mais pas tout le +10 %
                    else:
                        self.assertEqual(v, self.o[l * self.cols + k], (mode, l, k))

    def test_valeur_du_mod_reste_cellule_a_cellule(self):
        self.deposer(self.mod)
        f = self.reporter([self.i], "valeur")
        self.assertEqual((f["cellules"], f["relues"], self.ecrites()), (self.rows, 0, self.m))

    def test_axe_qui_ne_permet_pas_de_relire(self):
        desordre = list(struct.unpack_from(f">{self.cols}H", self.B, self.vrai(self.ax)))
        desordre[2], desordre[3] = desordre[3], desordre[2]                   # un axe qui n'est plus croissant
        struct.pack_into(f">{self.cols}H", self.B, self.vrai(self.ax), *desordre)
        self.deposer(self.mod)
        x = next(x for x in damos_bib.plan_report(self.d, self.id, self.sha, self.shaO, self.shaM)["cartes"] if x["i"] == self.i)
        self.assertEqual((x["etat"], x["relu"]), ("axes", False))
        f = self.reporter([self.i], "pct")
        self.assertEqual((f["cellules"], f["relues"], self.ecrites()), (self.rows, 0, self.m))    # cellule à cellule, même départ

    def test_depart_nul_toute_la_carte_relue_en_ecart(self):
        ori = bytearray(self.oriA)
        struct.pack_into(">h", ori, self.a + 2 * self.J, 0)                   # (0, J) part de zéro dans l'ORI du travail
        self.oriA = bytes(ori)
        self.o[self.J] = 0
        self.deposer(self.mod)
        f = self.reporter([self.i], "pct")
        self.assertEqual((f["relues"], f["en_ecart"], f["cellules"]), (1, 2 * self.rows, 2 * self.rows))
        e = self.ecrites()
        b = self.brutes(self.i, self.B, self.r[self.i]["adresse"])
        l = 1
        ecart = self.m[l * self.cols + self.J] - self.o[l * self.cols + self.J]
        self.assertAlmostEqual(e[l * self.cols + self.J] - b[l * self.cols + self.J], ecart * (1 - self.part[self.J]), delta=0.51)

    def test_le_travail_change_aussi_les_axes(self):
        y = self.c["y"]["adresse"]
        struct.pack_into(">H", self.mod, y + 2, struct.unpack_from(">H", self.mod, y + 2)[0] + 1)
        self.deposer(self.mod)
        x = next(x for x in damos_bib.plan_report(self.d, self.id, self.sha, self.shaO, self.shaM)["cartes"] if x["i"] == self.i)
        self.assertEqual((x["etat"], x["coche"], x["relu"]), ("axes_travail", False, False))
        f = self.reporter([self.i], "pct")
        self.assertEqual((f["relues"], f["cellules"], self.ecrites()), (0, self.rows, self.m))


class RelectureTests(unittest.TestCase):
    def test_poids(self):
        self.assertEqual(damos_bib._poids([1, 2, 3], [1, 2, 3], 3), [(0, 0.0), (1, 0.0), (2, 0.0)])
        self.assertEqual(damos_bib._poids(None, None, 2), [(0, 0.0), (1, 0.0)])
        self.assertEqual(damos_bib._poids(None, [5.0], 1), [(0, 0.0)])                       # une seule cellule : rien à relire
        self.assertEqual(damos_bib._poids([0, 10, 20], [-5, 5, 25], 3), [(0, 0.0), (0, 0.5), (2, 0.0)])   # hors de l'axe : au bord
        self.assertEqual(damos_bib._poids([0, 10, 20], [10, 15, 20], 3), [(1, 0.0), (1, 0.5), (2, 0.0)])
        for source, cible in (([0, 10, 10], [0, 5, 20]), ([0, 10, 20], [0, 30, 20]), (None, [0, 5, 20]), ([0, 10, 20], [0, None, 20]), ([0, 10], [0, 5, 20])):
            self.assertIsNone(damos_bib._poids(source, cible, 3), (source, cible))

    def test_relu_sur_deux_axes(self):
        grille = [[1.0, 2.0], [3.0, 4.0]]
        px, py = damos_bib._poids([0, 10], [0, 5], 2), damos_bib._poids([0, 100], [50, 100], 2)
        self.assertEqual([[damos_bib._relu(grille, px, py, l, k) for k in range(2)] for l in range(2)], [[2.0, 2.5], [3.0, 3.5]])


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
        self.id = self.c.post("/damos/importer", data={"fichier": (io.BytesIO(fab.projet(self.cartes, self.ori)), "p.ols")},
                              content_type="multipart/form-data").get_json()["id"]
        self.i1, self.i2 = (k for k, c in enumerate(self.cartes) if c["type"] == "carte" and c["nom"] in ("CARTE_0_0", "CARTE_1_0"))
        mod = bytearray(self.ori)
        B, dec = fab.deplacer(self.ori, self.blocs, [1, 0, 2, 3, 5, 4])
        B = bytearray(B)
        self.depart = {}
        for i in (self.i1, self.i2):
            a = self.cartes[i]["adresse"]
            v = struct.unpack_from(">h", self.ori, a)[0]
            struct.pack_into(">h", mod, a, v + 64)
            struct.pack_into(">h", B, a + fab.decalage_de(self.blocs, dec, a), v + 32)      # la version B part d'ailleurs
            self.depart[i] = v
        self.mod, self.B = bytes(mod), bytes(B)
        self.sha = self.c.post(f"/damos/{self.id}/analyser", data={"fichier": (io.BytesIO(self.B), "client.bin")},
                               content_type="multipart/form-data").get_json()["cible"]["sha"]

    def tearDown(self):
        (self.o.FS_DB, self.o.FS_FILES, self.o.PORTAL_CONFIG_PATH, self.o.DATA_DIR, self.o.CONFIG_PATH, self.o.PROD) = self.saved
        self.tmp.cleanup()

    def test_facons_par_carte_et_journal(self):
        self.o.equipe.init_db(self.o.FS_DB)
        self.o.equipe.creer(self.o.FS_DB, "damien", "Damien", "admin", "admin-solide-1")
        with self.c.session_transaction() as s:
            s["tech_id"] = self.o.equipe.creer(self.o.FS_DB, "victor", "Victor", "technicien", "tech-solide-12")
        d = self.c.post(f"/damos/{self.id}/report?cible={self.sha}", data={"ori": (io.BytesIO(self.ori), "o.bin"), "mod": (io.BytesIO(self.mod), "m.bin")},
                        content_type="multipart/form-data").get_json()
        plan = {x["i"]: x for x in d["cartes"]}
        self.assertEqual([(plan[i]["etat"], plan[i]["coche"], plan[i]["touchees_differentes"]) for i in (self.i1, self.i2)], [("differente", False, 1)] * 2)
        corps = {"ori": d["ori"]["sha"], "mod": d["mod"]["sha"], "cartes": [self.i1, self.i2], "modes": {str(self.i2): "ecart"}}
        f = self.c.post(f"/damos/{self.id}/report/appliquer?cible={self.sha}", json=corps)             # sans « mode » : le pourcentage
        self.assertEqual(f.status_code, 200, f.get_data(as_text=True))
        self.assertEqual((f.get_json()["cartes"], f.get_json()["facons"], f.get_json()["relues"]), (2, {"pct": 1, "ecart": 1}, 0))
        pas = self.cartes[self.i1]["facteur"]
        z = lambda i: self.c.get(f"/damos/{self.id}/carte/{i}?cible={self.sha}").get_json()["valeurs"]["z_cible"][0][0] / pas
        v1 = self.depart[self.i1]
        self.assertAlmostEqual(z(self.i1), (v1 + 32) * (v1 + 64) / v1, delta=0.51)
        self.assertEqual(z(self.i2), self.depart[self.i2] + 32 + 64)
        j = next(j for j in self.o.equipe.journal(self.o.FS_DB) if j["action"] == "Damos : travail reporté sur un fichier")
        self.assertEqual(j["detail"], "2 carte(s) · 2 cellule(s) · façons « ecart » ×1, « pct » ×1")
        self.assertEqual(self.c.post(f"/damos/{self.id}/report/appliquer?cible={self.sha}", json=corps | {"modes": {str(self.i1): "x"}}).status_code, 400)

    def test_page(self):
        with open(os.path.join(ROOT, "static", "app.js"), encoding="utf-8") as fh:
            js = fh.read()
        for attendu in ("function dmFaconReport(x)", 'class="dm-rep-facon"', "modes, cartes", "x.pct_min", "relu sur tes axes", "axes_travail:", 'data-propose="${x.facon}"'):
            self.assertIn(attendu, js)
        self.assertLess(js.index('<option value="auto">la façon proposée'), js.index('<option value="ecart">le même écart'))   # la façon proposée d'abord


if __name__ == "__main__":
    unittest.main()
