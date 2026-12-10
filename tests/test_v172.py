"""Tests v1.72 — Damos : lecture des projets WinOLS (.ols) et recherche de leurs cartes dans un fichier à modifier."""
import io
import json
import os
import random
import struct
import sys
import tempfile
import time
import unittest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(__file__))

import damos_bib
import fabrique_ols as fab
from matcher import damos, ols

INFOS = {"marque": "Alfa Romeo", "modele": "Giulia", "moteur": "2.0 GME", "annee": "2017", "fabricant": "Marelli",
         "calculateur": "MM10JA", "materiel": "G492AA0A", "logiciel": "52084189"}


def _projet(graine=1, gros_boutiste=True, **k):
    binaire, cartes, blocs = fab.calibration(graine, gros_boutiste)
    contenu = fab.projet(cartes, binaire, INFOS, {10 + i: f"BLOC{i}: \"bloc {i}\"" for i in range(len(blocs))},
                         gros_boutiste=gros_boutiste, **k)
    return contenu, binaire, cartes, blocs


class LectureTests(unittest.TestCase):
    def test_projet_complet(self):
        contenu, binaire, cartes, _ = _projet()
        p = ols.lire(contenu)
        self.assertEqual(p["infos"], {"format": 479} | INFOS)
        self.assertEqual(p["binaire"], binaire)
        self.assertTrue(p["gros_boutiste"])
        self.assertEqual(len(p["cartes"]), len(cartes))
        self.assertEqual(p["dossiers"][10], 'BLOC0: "bloc 0"')
        self.assertEqual(p["dossiers"][1], "Hexdump")
        for lu, attendu in zip(p["cartes"], cartes):
            for cle in ("nom", "desc", "type", "adresse", "dossier"):
                self.assertEqual(lu[cle], attendu[cle], cle)
            self.assertEqual((lu["cols"], lu["rows"], lu["taille"]), (attendu.get("cols", 1), attendu.get("rows", 1), attendu["taille"]))
            self.assertEqual(lu["signe"], bool(attendu.get("signe")))
            self.assertEqual((lu["unite"], lu["facteur"], lu["decimales"]),
                             (attendu.get("unite", ""), attendu.get("facteur", 1.0), attendu.get("decimales", 0)))
        carte = next(c for c in p["cartes"] if c["type"] == "carte")
        self.assertEqual((carte["x"]["unite"], carte["x"]["taille"], carte["y"]["unite"], carte["y"]["facteur"], carte["y"]["decimales"]),
                         ("rpm", 2, "mbar", 0.5, 1))
        self.assertNotIn("y", next(c for c in p["cartes"] if c["type"] == "courbe"))
        self.assertNotIn("x", next(c for c in p["cartes"] if c["type"] == "valeur"))

    def test_valeurs_et_axes(self):
        contenu, binaire, _, _ = _projet()
        p = ols.lire(contenu)
        carte = next(c for c in p["cartes"] if c["type"] == "carte")
        v = damos.valeurs_carte(p, carte)
        self.assertEqual((len(v["x"]), len(v["y"]), len(v["z"]), len(v["z"][0])), (carte["cols"], carte["rows"], carte["rows"], carte["cols"]))
        self.assertTrue(all(a < b for a, b in zip(v["x"], v["x"][1:])))              # un axe se lit en valeurs croissantes
        self.assertEqual(v["y"][0], struct.unpack_from(">H", binaire, carte["y"]["adresse"])[0] * 0.5)
        brut = struct.unpack_from(">h", binaire, carte["adresse"])[0]
        self.assertEqual(v["z"][0][0], brut * 0.03125)
        self.assertIsNone(v["z_cible"])
        courbe = next(c for c in p["cartes"] if c["type"] == "courbe")
        self.assertEqual(damos.valeurs_carte(p, courbe)["x"], [float(i * 10) for i in range(courbe["cols"])])   # axe à valeurs fixes
        self.assertEqual(courbe["x"]["unite"], "degC")

    def test_ordre_des_octets_deduit_des_axes(self):
        for gros in (True, False):
            contenu, binaire, _, _ = _projet(gros_boutiste=gros)
            p = ols.lire(contenu)
            self.assertEqual(p["gros_boutiste"], gros)
            self.assertEqual(p["axes_lus"][0], p["axes_lus"][1])                       # tous les axes se lisent
            carte = next(c for c in p["cartes"] if c["type"] == "carte")
            x = damos.valeurs_carte(p, carte)["x"]
            self.assertTrue(all(a < b for a, b in zip(x, x[1:])))

    def test_variables_de_mesure_ecartees(self):
        binaire, cartes, _ = fab.calibration()
        mesures = [{"nom": f"zVar{i}", "desc": "variable", "type": "valeur", "taille": 2, "adresse": 0x1005000 + 2 * i,
                    "hors_binaire": True, "dossier": 334} for i in range(7)]
        p = ols.lire(fab.projet(cartes[:4] + mesures + cartes[4:], binaire))
        self.assertEqual((len(p["cartes"]), p["hors_binaire"]), (len(cartes), 7))
        self.assertFalse(any(c["nom"].startswith("zVar") for c in p["cartes"]))

    def test_marqueurs_sans_texte_et_nombres_non_finis(self):
        binaire, cartes, _ = fab.calibration()
        cartes[0] = dict(cartes[0], unite=-3, facteur=float("nan"), decalage=float("inf"),
                         x=dict(cartes[0]["x"], unite=-1, desc=-2))
        cartes[1] = dict(cartes[1], x={"valeurs": [0.0, float("nan"), 2.0] + [3.0] * (cartes[1]["cols"] - 3)})
        p = ols.lire(fab.projet(cartes, binaire))
        c = p["cartes"][0]
        self.assertEqual((c["unite"], c["facteur"], c["decalage"], c["x"]["unite"], c["x"]["desc"]), ("", 1.0, 0.0, "", ""))
        self.assertEqual(p["cartes"][1]["x"]["valeurs"][:3], [0.0, None, 2.0])
        json.dumps(p["cartes"], allow_nan=False)                                       # rien qui casse le navigateur

    def test_binaire_parmi_plusieurs_versions(self):
        contenu, binaire, _, _ = _projet(versions=3)
        self.assertEqual(ols.lire(contenu)["binaire"], binaire)

    def test_fichiers_refuses(self):
        contenu, _, _, _ = _projet()
        for mauvais, attendu in ((b"", "pas un projet WinOLS"), (b"MZ" + bytes(4000), "pas un projet WinOLS"),
                                 (contenu[:2000], "format non reconnu"), (ols.SIGNATURE + bytes(5000), "format non reconnu"),
                                 (contenu[:len(contenu) // 2], "binaire")):
            with self.assertRaises(ols.ErreurOls) as e:
                ols.lire(mauvais)
            self.assertIn(attendu, str(e.exception), mauvais[:20])
        # un enregistrement abîmé au milieu : la lecture s'arrête là, sans se décaler ni planter
        o = contenu.index(b"CARTE_3_0")
        abime = contenu[:o - 60] + b"\x7f" * 40 + contenu[o - 20:]
        try:
            p = ols.lire(abime)
            self.assertLess(len(p["cartes"]), 150)
        except ols.ErreurOls:
            pass
        rnd = random.Random(5)
        for _ in range(30):                                                           # octets quelconques après la signature
            with self.assertRaises(ols.ErreurOls):
                ols.lire(ols.SIGNATURE + bytes(rnd.randrange(256) for _ in range(3000)))

    def test_version_de_format_dans_le_message(self):
        with self.assertRaises(ols.ErreurOls) as e:
            ols.lire(ols.SIGNATURE + struct.pack("<2i", 612, 0) + bytes(3000))
        self.assertIn("version 612", str(e.exception))


class RechercheTests(unittest.TestCase):
    def setUp(self):
        contenu, self.binaire, _, self.blocs = _projet()
        self.p = ols.lire(contenu)
        self.cartes = self.p["cartes"]

    def _verifier(self, resultats, vrai, tolerer=()):
        """Chaque adresse donnée est la bonne ; renvoie le nombre d'éléments situés."""
        n = 0
        for c, r in zip(self.cartes, resultats):
            if r["adresse"] is None:
                self.assertEqual(r["statut"], damos.INTROUVABLE)
                continue
            n += 1
            if c["nom"] not in tolerer:
                self.assertEqual(r["adresse"], vrai(c["adresse"]), c["nom"])
            for k in ("x", "y"):
                if k in r and r[k]["adresse"] is not None:
                    self.assertEqual(r[k]["adresse"], vrai(c[k]["adresse"]), c["nom"] + " axe " + k)
        return n

    def test_meme_fichier(self):
        r = damos.retrouver(self.p, self.binaire)
        self.assertEqual(damos.bilan(r), {"identique": len(self.cartes), "modifiee": 0, "deduite": 0, "introuvable": 0})
        self.assertTrue(all(x["adresse"] == c["adresse"] and x["confiance"] == 100 and not x["modifiee"] for c, x in zip(self.cartes, r)))

    def test_blocs_deplaces(self):
        cible, dec = fab.deplacer(self.binaire, self.blocs, [3, 0, 5, 1, 4, 2])
        r = damos.retrouver(self.p, cible)
        self.assertEqual(self._verifier(r, lambda a: a + fab.decalage_de(self.blocs, dec, a)), len(self.cartes))
        self.assertEqual(damos.bilan(r)["introuvable"], 0)
        self.assertGreaterEqual(damos.bilan(r)["identique"], 0.8 * len(self.cartes))
        for c, x in zip(self.cartes, r):                                              # « à vérifier » : seulement des valeurs
            if x["statut"] == damos.DEDUITE:                                          # seules, au bord d'un bloc déplacé
                self.assertEqual((c["type"], x["confiance"]), ("valeur", 60), c["nom"])
        self.assertGreater(len({x["adresse"] - c["adresse"] for c, x in zip(self.cartes, r)}), 3)

    def test_carte_retouchee_dans_un_fichier_deplace(self):
        cible, dec = fab.deplacer(self.binaire, self.blocs, [2, 4, 0, 5, 3, 1])
        vrai = lambda a: a + fab.decalage_de(self.blocs, dec, a)
        cible = bytearray(cible)
        carte = next(c for c in self.cartes if c["nom"] == "CARTE_3_1")
        t = vrai(carte["adresse"])
        for i in range(0, carte["cols"] * carte["rows"], 3):                          # +2 sur une cellule sur trois
            cible[t + 2 * i + 1] = (cible[t + 2 * i + 1] + 2) & 0xFF
        valeur = next(c for c in self.cartes if c["nom"] == "VAL_1_1_2")
        cible[vrai(valeur["adresse"])] ^= 0x15
        r = damos.retrouver(self.p, bytes(cible))
        self._verifier(r, vrai)
        rc = r[self.cartes.index(carte)]
        self.assertEqual((rc["statut"], rc["adresse"], rc["modifiee"]), (damos.MODIFIEE, t, True))
        self.assertEqual((rc["x"]["statut"], rc["y"]["statut"]), (damos.IDENTIQUE, damos.IDENTIQUE))
        rv = r[self.cartes.index(valeur)]
        self.assertEqual((rv["statut"], rv["adresse"], rv["modifiee"]), (damos.MODIFIEE, vrai(valeur["adresse"]), True))
        v = damos.valeurs_carte(self.p, carte, bytes(cible), rc)
        self.assertEqual(v["x_cible"], v["x"])
        self.assertAlmostEqual(v["z_cible"][0][0] - v["z"][0][0], 2 * 0.03125)
        self.assertEqual(v["z_cible"][0][1], v["z"][0][1])
        self.assertEqual(sum(x["modifiee"] for x in r), 2)

    def test_bloc_absent_de_la_cible(self):
        a, b = self.blocs[2]
        rnd = random.Random(9)
        cible = bytearray(self.binaire)
        cible[a:b] = bytes(rnd.randrange(256) for _ in range(b - a))                  # ce bloc n'existe plus dans cette version
        r = damos.retrouver(self.p, bytes(cible))
        for c, x in zip(self.cartes, r):
            if a <= c["adresse"] < b:
                self.assertEqual((x["statut"], x["adresse"], x["confiance"]), (damos.INTROUVABLE, None, 0), c["nom"])
            else:
                self.assertEqual(x["adresse"], c["adresse"], c["nom"])

    def test_tables_jumelles(self):
        """Deux courbes au même contenu ; l'une est retouchée dans la cible : elle ne doit pas être prise pour l'autre."""
        binaire = bytearray(self.binaire)
        courbes = [c for c in self.cartes if c["type"] == "courbe" and c["cols"] >= 9]     # assez longues pour être cherchées seules
        c1, c2 = next((a, b) for a in courbes for b in courbes
                      if a["cols"] == b["cols"] and a["nom"][7] != b["nom"][7] and a["nom"] < b["nom"])   # deux blocs différents
        n = c1["cols"]
        jumelle = bytes(40 + 11 * i for i in range(n))
        binaire[c1["adresse"]:c1["adresse"] + n] = jumelle
        binaire[c2["adresse"]:c2["adresse"] + n] = jumelle
        p = dict(self.p, binaire=bytes(binaire))
        cible, dec = fab.deplacer(bytes(binaire), self.blocs, [5, 4, 3, 2, 1, 0])
        vrai = lambda a: a + fab.decalage_de(self.blocs, dec, a)
        cible = bytearray(cible)
        t2 = vrai(c2["adresse"])
        for i in range(n):
            cible[t2 + i] = 200 - 7 * i                                               # c2 n'a plus rien à voir
        for i in range(1, 25):                                                        # … et son entourage non plus : on la
            cible[t2 - i] ^= 0x5A                                                     # cherchera donc par son contenu, qui
            cible[t2 + c2["cols"] + i - 1] ^= 0x5A                                    # n'existe plus que chez sa jumelle
        r = damos.retrouver(p, bytes(cible))
        r1, r2 = r[self.cartes.index(c1)], r[self.cartes.index(c2)]
        self.assertEqual(r1["adresse"], vrai(c1["adresse"]))
        self.assertIn(r2["adresse"], (None, t2))                                      # introuvable ou à sa vraie place, jamais chez c1
        self.assertNotEqual(r2["adresse"], vrai(c1["adresse"]))

    def test_deux_elements_au_meme_endroit(self):
        rech = damos._Recherche(self.binaire, self.binaire, (0, len(self.binaire)), (0, len(self.binaire)), True)
        rech.blocs = {(0x20000, 16): (0, damos.IDENTIQUE, 100), (0x20100, 16): (-0x100, damos.MODIFIEE, 60),     # même cible
                      (0x20200, 16): (0, damos.IDENTIQUE, 90), (0x20300, 16): (-0x100 + 8, damos.IDENTIQUE, 90),  # recouvrement
                      (0x20400, 32): (0, damos.IDENTIQUE, 100), (0x20408, 8): (0, damos.IDENTIQUE, 100)}          # imbriqués dans le Damos
        self.assertEqual(rech.conflits(), 3)
        self.assertEqual([k for k, v in sorted(rech.blocs.items()) if v], [(0x20000, 16), (0x20400, 32), (0x20408, 8)])

    def test_fichier_partiel(self):
        debut = self.blocs[0][0] - 0x400                                              # calibration seule : tout est plus bas
        r = damos.retrouver(self.p, self.binaire[debut:])
        self.assertEqual(self._verifier(r, lambda a: a - debut), len(self.cartes))
        self.assertEqual({x["adresse"] - c["adresse"] for c, x in zip(self.cartes, r)}, {-debut})

    def test_fichiers_sans_rapport(self):
        rnd = random.Random(3)
        for cible in (b"", b"\xff" * len(self.binaire), bytes(len(self.binaire)),
                      bytes(rnd.randrange(256) for _ in range(len(self.binaire)))):
            r = damos.retrouver(self.p, cible)
            self.assertEqual(damos.bilan(r)["introuvable"], len(self.cartes), len(cible))

    def test_petit_boutiste(self):
        contenu, binaire, _, blocs = _projet(graine=4, gros_boutiste=False)
        p = ols.lire(contenu)
        cible, dec = fab.deplacer(binaire, blocs, [1, 3, 5, 0, 2, 4])
        r = damos.retrouver(p, cible)
        for c, x in zip(p["cartes"], r):
            self.assertEqual(x["adresse"], c["adresse"] + fab.decalage_de(blocs, dec, c["adresse"]), c["nom"])

    def test_plateau_et_position_deduite(self):
        """Une courbe toute à zéro ne prouve rien par elle-même : elle n'est située que par ses voisines."""
        binaire = bytearray(self.binaire)
        c = next(c for c in self.cartes if c["nom"] == "COURBE_2_1")
        binaire[c["adresse"]:c["adresse"] + c["cols"]] = bytes(c["cols"])
        p = dict(self.p, binaire=bytes(binaire))
        cible, dec = fab.deplacer(bytes(binaire), self.blocs, [4, 1, 3, 0, 5, 2])
        r = damos.retrouver(p, cible)
        x = r[self.cartes.index(c)]
        self.assertEqual(x["adresse"], c["adresse"] + fab.decalage_de(self.blocs, dec, c["adresse"]))
        # et si ses voisines immédiates ont changé aussi, on ne prétend rien
        t = x["adresse"]
        cible = bytearray(cible)
        cible[t - 40:t] = bytes(range(60, 100))
        cible[t + c["cols"]:t + c["cols"] + 40] = bytes(range(100, 140))
        x = damos.retrouver(p, bytes(cible))[self.cartes.index(c)]
        self.assertIn(x["statut"], (damos.DEDUITE, damos.INTROUVABLE, damos.IDENTIQUE))
        if x["adresse"] is not None:
            self.assertEqual(x["adresse"], t)

    def test_temps_borne(self):
        debut = time.perf_counter()
        damos.retrouver(self.p, bytes(range(256)) * (len(self.binaire) // 256))
        self.assertLess(time.perf_counter() - debut, 10)


class BibliothequeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.d = self.tmp.name
        self.contenu, self.binaire, self.cartes, self.blocs = _projet()
        damos_bib._projets.clear()
        damos_bib._cibles.clear()

    def tearDown(self):
        self.tmp.cleanup()

    def test_importer_lister_charger_supprimer(self):
        m = damos_bib.importer(self.d, "C:\\damos\\Giulia (dam).ols", self.contenu)
        self.assertEqual(m["titre"], "Alfa Romeo Giulia 2.0 GME — Marelli MM10JA — 52084189")
        self.assertEqual((m["fichier"], m["taille_binaire"], m["gros_boutiste"]), ("Giulia (dam).ols" if os.sep == "\\" else m["fichier"], len(self.binaire), True))
        self.assertEqual(sum(m["cartes"].values()), len(self.cartes))
        self.assertRegex(m["id"], r"^[0-9a-f]{16}$")
        self.assertEqual([x["id"] for x in damos_bib.lister(self.d)], [m["id"]])
        self.assertEqual(damos_bib.importer(self.d, "encore.ols", self.contenu)["id"], m["id"])    # même projet : pas de doublon
        self.assertEqual(len(damos_bib.lister(self.d)), 1)
        damos_bib._projets.clear()                                                    # autre processus : relu du disque
        p = damos_bib.charger(self.d, m["id"])
        self.assertEqual((p["binaire"], len(p["cartes"]), p["dossiers"][10]), (self.binaire, len(self.cartes), 'BLOC0: "bloc 0"'))
        self.assertIs(damos_bib.charger(self.d, m["id"]), p)                          # gardé en mémoire
        self.assertFalse(any(f.endswith(".ols") for f in os.listdir(os.path.join(self.d, "damos"))))  # le projet n'est pas conservé
        damos_bib.supprimer(self.d, m["id"])
        self.assertEqual(damos_bib.lister(self.d), [])
        with self.assertRaises(damos_bib.ErreurDamos):
            damos_bib.charger(self.d, m["id"])

    def test_projet_illisible(self):
        with self.assertRaises(damos_bib.ErreurDamos) as e:
            damos_bib.importer(self.d, "x.ols", b"pas un projet")
        self.assertIn("WinOLS", str(e.exception))
        self.assertEqual(damos_bib.lister(self.d), [])

    def test_identifiants_surveilles(self):
        damos_bib.importer(self.d, "a.ols", self.contenu)
        for mauvais in ("", "../../etc/passwd", "0" * 15, "Z" * 16, "0123456789abcdef/..", None):
            with self.assertRaises(damos_bib.ErreurDamos):
                damos_bib.charger(self.d, mauvais)
            with self.assertRaises(damos_bib.ErreurDamos):
                damos_bib.supprimer(self.d, mauvais)
        for mauvais in ("", "../x", "0" * 63, "g" * 64):
            with self.assertRaises(damos_bib.ErreurDamos):
                damos_bib.lire_cible(self.d, mauvais)

    def test_analyse_gardee_puis_purgee(self):
        m = damos_bib.importer(self.d, "a.ols", self.contenu)
        cible, _ = fab.deplacer(self.binaire, self.blocs, [1, 0, 2, 3, 5, 4])
        sha = damos_bib.deposer_cible(self.d, cible)
        p, c, r = damos_bib.analyser(self.d, m["id"], sha)
        self.assertEqual((c, len(r)), (cible, len(self.cartes)))
        from unittest import mock
        with mock.patch("matcher.damos.retrouver", side_effect=AssertionError("déjà calculé")):
            damos_bib._projets.clear()
            damos_bib._cibles.clear()
            self.assertEqual(damos_bib.analyser(self.d, m["id"], sha)[2], r)          # relu du disque, pas recalculé
        with self.assertRaises(damos_bib.ErreurDamos):
            damos_bib.deposer_cible(self.d, b"")
        # 48 h plus tard : le fichier déposé et son résultat sont effacés
        self.assertEqual(damos_bib.purger_cibles(self.d, time.time() + 49 * 3600), 2)
        damos_bib._cibles.clear()
        with self.assertRaises(damos_bib.ErreurDamos) as e:
            damos_bib.lire_cible(self.d, sha)
        self.assertIn("dépose-le de nouveau", str(e.exception))
        self.assertEqual(len(damos_bib.lister(self.d)), 1)                            # le Damos, lui, reste

    def test_lignes_detail_et_csv(self):
        m = damos_bib.importer(self.d, "a.ols", self.contenu)
        p = damos_bib.charger(self.d, m["id"])
        seul = damos_bib.lignes(p)
        self.assertEqual(len(seul[0]), len(damos_bib.COLONNES))
        self.assertEqual((seul[0][1], seul[0][3], seul[0][9], seul[0][10]), ("CARTE_0_0", "carte", None, ""))
        cible, dec = fab.deplacer(self.binaire, self.blocs, [1, 0, 2, 3, 5, 4])
        _, c, r = damos_bib.analyser(self.d, m["id"], damos_bib.deposer_cible(self.d, cible))
        L = damos_bib.lignes(p, r)
        self.assertEqual((L[0][9], L[0][10], L[0][11], L[0][13]), (self.cartes[0]["adresse"] + dec[self.blocs[0][0]], "identique", 100, "ok"))
        self.assertEqual(damos_bib.dossiers_utilises(p)[0][:2], (10, 'BLOC0: "bloc 0"'))
        d = damos_bib.detail(p, 0, c, r)
        self.assertEqual((d["nom"], d["statut"], d["adresse"], d["axes"]["x"]["unite"], d["axes"]["y"]["facteur"]),
                         ("CARTE_0_0", "identique", L[0][9], "rpm", 0.5))
        self.assertEqual(d["valeurs"]["z_cible"], d["valeurs"]["z"])
        json.dumps(d, allow_nan=False)
        self.assertIsNone(damos_bib.detail(p, 0)["valeurs"]["z_cible"])
        with self.assertRaises(damos_bib.ErreurDamos):
            damos_bib.detail(p, len(self.cartes))
        csv = damos_bib.export_csv(p, r)
        self.assertTrue(csv.startswith("\ufeffnom;description;type;"))
        lignes = csv.strip().split("\r\n")
        self.assertEqual(len(lignes), len(self.cartes) + 1)
        self.assertEqual(lignes[1].split(";")[:3] + lignes[1].split(";")[10:13],
                         ["CARTE_0_0", "Carte 0 du bloc 0", "carte", f"0x{self.cartes[0]['adresse']:X}", f"0x{L[0][9]:X}", "identique"])
        self.assertEqual(damos_bib.export_csv(p).strip().split("\r\n")[1].split(";")[11:14], ["", "", ""])

    def test_csv_sans_formule(self):
        binaire, cartes, _ = fab.calibration()
        cartes[0] = dict(cartes[0], nom="=HYPERLINK(1)", desc='a;b "c"')
        p = ols.lire(fab.projet(cartes, binaire))
        ligne = damos_bib.export_csv(p).split("\r\n")[1]
        self.assertTrue(ligne.startswith("'=HYPERLINK(1);\"a;b \"\"c\"\"\";carte;"), ligne[:60])


class RoutesTests(unittest.TestCase):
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
        self.contenu, self.binaire, self.cartes, self.blocs = _projet()
        self.cible, self.dec = fab.deplacer(self.binaire, self.blocs, [2, 0, 1, 5, 4, 3])
        damos_bib._projets.clear()
        damos_bib._cibles.clear()
        self.c = outil.app.test_client()

    def tearDown(self):
        (self.o.FS_DB, self.o.FS_FILES, self.o.PORTAL_CONFIG_PATH, self.o.DATA_DIR, self.o.CONFIG_PATH, self.o.PROD) = self.saved
        self.tmp.cleanup()

    def _importer(self, contenu=None, nom="giulia.ols"):
        return self.c.post("/damos/importer", data={"fichier": (io.BytesIO(contenu if contenu is not None else self.contenu), nom)},
                           content_type="multipart/form-data")

    def _analyser(self, ident, contenu=None):
        return self.c.post(f"/damos/{ident}/analyser", data={"fichier": (io.BytesIO(contenu if contenu is not None else self.cible), "origine.bin")},
                           content_type="multipart/form-data")

    def test_parcours_complet(self):
        d = self.c.get("/damos").get_json()
        self.assertEqual((d["damos"], d["autorise"], d["en_ligne"]), ([], True, False))
        r = self._importer()
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        ident = r.get_json()["id"]
        self.assertEqual(self.c.get("/damos").get_json()["damos"][0]["titre"], "Alfa Romeo Giulia 2.0 GME — Marelli MM10JA — 52084189")
        seul = self.c.get(f"/damos/{ident}/cartes").get_json()
        self.assertEqual((len(seul["lignes"]), seul["lignes"][0][10], len(seul["dossiers"])), (len(self.cartes), "", len(self.blocs)))
        self.assertIsNone(self.c.get(f"/damos/{ident}/carte/0").get_json()["valeurs"]["z_cible"])
        a = self._analyser(ident).get_json()
        self.assertEqual((a["cible"]["nom"], a["cible"]["taille"], a["cible"]["meme_taille"]), ("origine.bin", len(self.cible), True))
        self.assertEqual(a["bilan"]["introuvable"], 0)
        self.assertEqual(sum(a["bilan"].values()), len(self.cartes))
        ligne = a["lignes"][0]
        self.assertEqual(ligne[9], self.cartes[0]["adresse"] + self.dec[self.blocs[0][0]])
        det = self.c.get(f"/damos/{ident}/carte/0?cible={a['cible']['sha']}").get_json()
        self.assertEqual((det["adresse"], det["statut"], det["valeurs"]["z_cible"]), (ligne[9], "identique", det["valeurs"]["z"]))
        csv = self.c.get(f"/damos/{ident}/export.csv?cible={a['cible']['sha']}")
        self.assertEqual(csv.status_code, 200)
        self.assertIn("attachment", csv.headers["Content-Disposition"])
        self.assertIn(f"0x{ligne[9]:X}", csv.get_data(as_text=True))
        self.assertEqual(self.c.post(f"/damos/{ident}/supprimer", json={}).get_json()["titre"], "Alfa Romeo Giulia 2.0 GME — Marelli MM10JA — 52084189")
        self.assertEqual(self.c.get("/damos").get_json()["damos"], [])
        self.assertEqual(self.c.get(f"/damos/{ident}/cartes").status_code, 404)

    def test_erreurs_lisibles(self):
        self.assertEqual(self._importer(b"rien").status_code, 400)
        self.assertIn("WinOLS", self._importer(b"rien").get_json()["error"])
        self.assertEqual(self.c.post("/damos/importer", data={}, content_type="multipart/form-data").status_code, 400)
        ident = self._importer().get_json()["id"]
        self.assertEqual(self._analyser(ident, b"").status_code, 400)
        self.assertEqual(self._analyser("0" * 16).status_code, 400)
        self.assertEqual(self.c.get(f"/damos/{ident}/carte/99999").status_code, 404)
        self.assertEqual(self.c.get(f"/damos/{ident}/carte/0?cible={'a' * 64}").status_code, 404)   # jamais déposé
        self.assertEqual(self.c.get("/damos/..%2f..%2fconfig/cartes").status_code, 404)
        self.assertEqual(self.c.post("/damos/zzzz/supprimer", json={}).status_code, 404)

    def test_en_ligne_interdit_sans_reglage(self):
        self.o.PROD = True
        self.o.equipe.init_db(self.o.FS_DB)
        admin = self.o.equipe.creer(self.o.FS_DB, "damien", "Damien", "admin", "admin-solide-1")
        with self.c.session_transaction() as s:
            s["tech_id"] = admin
        d = self.c.get("/damos").get_json()
        self.assertEqual((d["autorise"], d["en_ligne"], d["damos"]), (False, True, []))
        self.assertEqual(self._importer().status_code, 403)
        self.assertEqual(self._analyser("0" * 16).status_code, 403)
        self.assertFalse(os.path.isdir(os.path.join(self.tmp.name, "damos")))         # rien n'a été écrit sur le serveur
        self.assertTrue(self.c.post("/damos/reglage", json={"en_ligne": True}).get_json()["autorise"])
        ident = self._importer().get_json()["id"]
        self.assertEqual(self._analyser(ident).status_code, 200)
        self.assertFalse(self.c.post("/damos/reglage", json={"en_ligne": False}).get_json()["autorise"])
        self.assertEqual(self.c.get("/damos").get_json()["damos"], [])                 # masqués dès que c'est interdit
        self.assertEqual(self.c.get(f"/damos/{ident}/cartes").status_code, 404)
        actions = [j["action"] for j in self.o.equipe.journal(self.o.FS_DB)]
        self.assertEqual(actions.count("Damos en ligne (réglage)"), 2)
        j = next(j for j in self.o.equipe.journal(self.o.FS_DB) if j["action"] == "Damos importé")
        self.assertEqual((j["technicien"], j["cible"]), ("Damien", "Alfa Romeo Giulia 2.0 GME — Marelli MM10JA — 52084189"))

    def test_roles(self):
        self.o.equipe.init_db(self.o.FS_DB)
        admin = self.o.equipe.creer(self.o.FS_DB, "damien", "Damien", "admin", "admin-solide-1")
        tech = self.o.equipe.creer(self.o.FS_DB, "victor", "Victor", "technicien", "tech-solide-12")
        with self.c.session_transaction() as s:
            s["tech_id"] = admin
        ident = self._importer().get_json()["id"]
        with self.c.session_transaction() as s:
            s["tech_id"] = tech
        self.assertEqual(self._importer().status_code, 403)                            # importer, supprimer, régler : administrateur
        self.assertEqual(self.c.post(f"/damos/{ident}/supprimer", json={}).status_code, 403)
        self.assertEqual(self.c.post("/damos/reglage", json={"en_ligne": True}).status_code, 403)
        self.assertEqual(self._analyser(ident).status_code, 200)                       # chercher les cartes : tout technicien
        self.assertEqual(self.c.get(f"/damos/{ident}/cartes").status_code, 200)
        with self.c.session_transaction() as s:
            s.clear()
        self.assertEqual(self.c.get("/damos").status_code, 401)                        # jamais sans session
        self.assertEqual(self.c.get(f"/damos/{ident}/export.csv").status_code, 401)

    def test_interface(self):
        page = self.c.get("/").get_data(as_text=True)
        for attendu in ('data-view="damos"', 'id="view-damos"', 'id="dm_ols"', 'id="dm_fichier"', 'id="dm_q"', 'id="dm_enligne"'):
            self.assertIn(attendu, page)
        with open(os.path.join(ROOT, "static", "app.js"), encoding="utf-8") as fh:
            js = fh.read()
        self.assertIn('"viz", "damos", "patch"', js)
        self.assertIn("/analyser", js)
        # les indices de colonnes du script suivent l'ordre envoyé par le serveur
        import re
        indices = dict(re.findall(r"(\w+): (\d+)", re.search(r"const DM_C = \{([^}]+)\}", js).group(1)))
        self.assertEqual([int(indices[k]) for k in ("i", "nom", "desc", "type", "cols", "rows", "unite", "dossiers", "adrDamos",
                                                     "adr", "statut", "confiance", "modifiee", "axes", "octets", "retouches", "manuel")],
                         list(range(len(damos_bib.COLONNES))))


if __name__ == "__main__":
    unittest.main()
