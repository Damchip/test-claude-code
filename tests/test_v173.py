"""Tests v1.73 — Damos au format A2L avec sa mémoire (HEX, S-Record, binaire), fichier à modifier en HEX, et
recherche durcie pour les valeurs seules (bord de bloc, sosies, zones vides)."""
import io
import json
import os
import random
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
from matcher import a2l, damos, memoire, ols

BASE = 0x80000


class MemoireTests(unittest.TestCase):
    def test_hex_et_srec(self):
        donnees = bytes(random.Random(1).randrange(256) for _ in range(5000))
        for forme, ecrire in (("hex", fa.hexa), ("srec", fa.srec)):
            for base in (0, 0x30000, 0x80012345):
                texte = ecrire(base, donnees)
                self.assertEqual(memoire.est_texte_memoire(texte), forme)
                self.assertEqual(memoire.image(texte), (base, donnees), (forme, hex(base)))
        self.assertIsNone(memoire.est_texte_memoire(donnees))
        self.assertIsNone(memoire.est_texte_memoire(b""))
        self.assertIsNone(memoire.est_texte_memoire(b":bonjour\n:ceci n'est pas de l'hexa\n"))
        self.assertIsNone(memoire.est_texte_memoire(b"Salut\nS'il vous plait\n"))

    def test_trous_remplis_et_segments_fusionnes(self):
        a, b = bytes(range(40)), bytes(range(100, 164))
        texte = fa.hexa(0x1000, a).replace(b":00000001FF\r\n", b"") + fa.hexa(0x1100, b)
        base, img = memoire.image(texte)
        self.assertEqual((base, len(img), img[:40], img[40:0x100], img[0x100:]), (0x1000, 0x140, a, b"\xff" * (0x100 - 40), b))
        self.assertEqual([(s[0], len(s[1])) for s in memoire.segments(texte)], [(0x1000, 40), (0x1100, 64)])
        dans_le_desordre = fa.hexa(0x1100, b).replace(b":00000001FF\r\n", b"") + fa.hexa(0x1000, a)
        self.assertEqual(memoire.image(dans_le_desordre), (base, img))

    def test_fichiers_abimes(self):
        bon = fa.hexa(0x2000, bytes(64))
        long = fa.hexa(0x2000, bytes(range(256)) * 4)
        for mauvais, attendu in ((bon.replace(b":20200000", b":20200100", 1), "somme de contrôle"),
                                 (long.replace(b":20218000", b":2021800Z", 1), "illisible (ligne 14)"),
                                 (bon[:30] + b"ZZ" + bon[32:], "ni un HEX ni un S-Record"),
                                 (fa.hexa(0x2000, bytes(64)).replace(b":00000001FF\r\n", b"") + fa.hexa(0x2010, bytes(8)), "même endroit"),
                                 (fa.srec(0, bytes(64)).replace(b"S3250000000000", b"S3250000000001", 1), "somme de contrôle")):
            with self.assertRaises(memoire.ErreurMemoire) as e:
                memoire.image(mauvais)
            self.assertIn(attendu, str(e.exception))
        with self.assertRaises(memoire.ErreurMemoire):
            memoire.image(b":00000001FF\r\n")                                               # aucune donnée
        with self.assertRaises(memoire.ErreurMemoire):
            memoire.image(b"\x00\x01\x02 pas un fichier texte")

    def test_memoire_etalee(self):
        """Un morceau à l'autre bout de la mémoire : on garde le gros paquet, ou la plage demandée."""
        gros, petit = bytes(range(256)) * 16, b"\x55" * 32
        texte = fa.hexa(0x30000, gros).replace(b":00000001FF\r\n", b"") + fa.hexa(0xFFF80000, petit)
        self.assertEqual(memoire.image(texte), (0x30000, gros))
        self.assertEqual(memoire.image(texte, autour=(0xFFF80000, 0xFFF80010)), (0xFFF80000, petit))


class LectureA2lTests(unittest.TestCase):
    def test_memes_cartes_que_le_projet_ols(self):
        for gros in (True, False):
            binaire, cartes, _ = fab.calibration(1, gros)
            p = a2l.lire(fa.a2l(cartes, BASE, gros), BASE, binaire)
            o = ols.lire(fab.projet(cartes, binaire, gros_boutiste=gros))
            self.assertEqual((p["gros_boutiste"], p["base"], p["annoncees"], p["ignorees"], p["hors_binaire"]), (gros, BASE, len(cartes), 0, 0))
            self.assertEqual(p["axes_lus"][0], p["axes_lus"][1])
            for x, y in zip(p["cartes"], o["cartes"]):
                for cle in ("nom", "desc", "type", "cols", "rows", "taille", "signe", "unite", "decimales", "adresse"):
                    self.assertEqual(x[cle], y[cle], (x["nom"], cle))
                self.assertAlmostEqual(x["facteur"], y["facteur"])
                self.assertEqual(damos.valeurs_carte(p, x), damos.valeurs_carte(o, y), x["nom"])   # mêmes valeurs, mêmes axes
            self.assertEqual(p["infos"], {"format": "A2L 1.60", "marque": "Atelier", "fabricant": "Fabrique", "calculateur": "SH7058",
                                          "logiciel": "LOGICIEL_ESSAI_1"})
            self.assertEqual(p["dossiers"][p["cartes"][0]["dossier"]], 'F_10: "fonction F_10"')

    def _a2l(self, corps, octets="MSB_FIRST", alignement=1):
        return (f'ASAP2_VERSION 1 60\n/begin PROJECT P ""\n/begin MODULE M ""\n/begin MOD_COMMON "" BYTE_ORDER {octets} '
                f'ALIGNMENT_WORD {alignement} ALIGNMENT_LONG {alignement} ALIGNMENT_FLOAT32_IEEE {alignement} /end MOD_COMMON\n'
                '/begin COMPU_METHOD ID "" IDENTICAL "%6.1" "rpm" /end COMPU_METHOD\n'
                '/begin COMPU_METHOD LIN "" LINEAR "%6.2" "bar" COEFFS_LINEAR 0.5 -10 /end COMPU_METHOD\n'
                '/begin COMPU_METHOD TXT "" TAB_VERB "%3.0" "" COMPU_TAB_REF T /end COMPU_METHOD\n'
                '/begin COMPU_METHOD CARRE "" RAT_FUNC "%6.2" "V" COEFFS 1 2 0 0 0 1 /end COMPU_METHOD\n'
                + corps + "\n/end MODULE\n/end PROJECT\n").encode("latin-1")

    def test_axes_ranges_avec_la_carte_et_alignement(self):
        """STD_AXIS : nombre de points, axes puis valeurs dans le même enregistrement ; les mots sont alignés sur 2."""
        mem = bytearray(b"\xff" * 0x200)
        o = 0x101                                                    # adresse impaire : l'alignement doit jouer
        mem[o], mem[o + 1] = 3, 2                                     # 3 points en X, 2 en Y (maxima annoncés : 5 et 4)
        struct.pack_into(">3H", mem, 0x104, 1000, 2000, 3000)         # 0x103 → aligné sur 0x104
        struct.pack_into(">2H", mem, 0x10A, 10, 20)
        struct.pack_into(">6H", mem, 0x10E, 11, 21, 12, 22, 13, 23)   # par colonnes : pour chaque X, tous les Y
        texte = self._a2l('/begin RECORD_LAYOUT KF NO_AXIS_PTS_X 1 UBYTE NO_AXIS_PTS_Y 2 UBYTE AXIS_PTS_X 3 UWORD INDEX_INCR DIRECT '
                          'AXIS_PTS_Y 4 UWORD INDEX_INCR DIRECT FNC_VALUES 5 UWORD COLUMN_DIR DIRECT /end RECORD_LAYOUT\n'
                          '/begin CHARACTERISTIC KF_Essai "carte" MAP 0x4101 KF 0 LIN 0 100\n'
                          ' /begin AXIS_DESCR STD_AXIS Regime ID 5 0 8000 /end AXIS_DESCR\n'
                          ' /begin AXIS_DESCR STD_AXIS Charge ID 4 0 100 /end AXIS_DESCR\n/end CHARACTERISTIC', alignement=2)
        p = a2l.lire(texte, 0x4000, bytes(mem))
        c = p["cartes"][0]
        self.assertEqual((c["cols"], c["rows"], c["adresse"], c["x"]["adresse"], c["y"]["adresse"], c["par_colonnes"]), (3, 2, 0x10E, 0x104, 0x10A, True))
        v = damos.valeurs_carte(p, c)
        self.assertEqual((v["x"], v["y"]), ([1000.0, 2000.0, 3000.0], [10.0, 20.0]))
        self.assertEqual(v["z"], [[11 * 0.5 - 10, 12 * 0.5 - 10, 13 * 0.5 - 10], [21 * 0.5 - 10, 22 * 0.5 - 10, 23 * 0.5 - 10]])
        self.assertEqual([damos.cellule(c, 0, 0), damos.cellule(c, 1, 0), damos.cellule(c, 0, 1), damos.cellule(c, 1, 2)], [0, 1, 2, 5])
        mem[o] = 9                                                    # plus de points que le maximum : enregistrement illisible
        with self.assertRaises(a2l.ErreurA2l):
            a2l.lire(texte, 0x4000, bytes(mem))

    def test_masque_virgule_axe_fixe_et_bloc_de_valeurs(self):
        mem = bytearray(b"\xff" * 0x100)
        mem[0x10] = 0b10110100
        struct.pack_into("<f", mem, 0x20, 12.5)
        struct.pack_into("<4h", mem, 0x30, -5, 0, 5, 10)
        mem[0x40:0x46] = bytes([1, 2, 3, 4, 5, 6])
        texte = self._a2l('/begin RECORD_LAYOUT U8 FNC_VALUES 1 UBYTE ROW_DIR DIRECT /end RECORD_LAYOUT\n'
                          '/begin RECORD_LAYOUT F32 FNC_VALUES 1 FLOAT32_IEEE ROW_DIR DIRECT /end RECORD_LAYOUT\n'
                          '/begin RECORD_LAYOUT S16 FNC_VALUES 1 SWORD ROW_DIR DIRECT /end RECORD_LAYOUT\n'
                          '/begin CHARACTERISTIC Drapeau "bits 4-5" VALUE 0x10 U8 0 TXT 0 3 BIT_MASK 0x30 /end CHARACTERISTIC\n'
                          '/begin CHARACTERISTIC Pression "à virgule" VALUE 0x20 F32 0 ID 0 100 PHYS_UNIT "kPa" /end CHARACTERISTIC\n'
                          '/begin CHARACTERISTIC Courbe "axe calculé" CURVE 0x30 S16 0 ID -100 100\n'
                          ' /begin AXIS_DESCR FIX_AXIS NO_INPUT_QUANTITY LIN 4 0 100 FIX_AXIS_PAR_DIST 20 40 4 /end AXIS_DESCR\n/end CHARACTERISTIC\n'
                          '/begin CHARACTERISTIC Bloc "six octets" VAL_BLK 0x40 U8 0 ID 0 255 NUMBER 6 /end CHARACTERISTIC\n'
                          '/begin CHARACTERISTIC Matrice "2 x 3" VAL_BLK 0x40 U8 0 ID 0 255 MATRIX_DIM 3 2 1 /end CHARACTERISTIC',
                          octets="MSB_LAST")
        p = a2l.lire(texte, 0, bytes(mem))
        c = {x["nom"]: x for x in p["cartes"]}
        self.assertFalse(p["gros_boutiste"])
        self.assertEqual((c["Drapeau"]["masque"], damos.valeurs_carte(p, c["Drapeau"])["z"]), (0x30, [[3.0]]))        # bits 4 et 5 de 0xB4
        self.assertEqual((c["Pression"].get("flottant"), c["Pression"]["unite"], damos.valeurs_carte(p, c["Pression"])["z"]), (True, "kPa", [[12.5]]))
        v = damos.valeurs_carte(p, c["Courbe"])
        self.assertEqual((v["z"], v["x"]), ([[-5.0, 0.0, 5.0, 10.0]], [0.0, 20.0, 40.0, 60.0]))                       # 20, 60, 100, 140 × 0,5 − 10
        self.assertEqual((c["Bloc"]["type"], c["Bloc"]["cols"], damos.valeurs_carte(p, c["Bloc"])["z"]), ("courbe", 6, [[1.0, 2.0, 3.0, 4.0, 5.0, 6.0]]))
        self.assertEqual((c["Matrice"]["type"], damos.valeurs_carte(p, c["Matrice"])["z"]), ("carte", [[1.0, 2.0, 3.0], [4.0, 5.0, 6.0]]))

    def test_ce_qui_n_est_pas_repris_est_compte(self):
        mem = bytes(0x100)
        texte = self._a2l('/begin RECORD_LAYOUT U8 FNC_VALUES 1 UBYTE ROW_DIR DIRECT /end RECORD_LAYOUT\n'
                          '/begin RECORD_LAYOUT PTR FNC_VALUES 1 UBYTE ROW_DIR PBYTE /end RECORD_LAYOUT\n'
                          '/begin RECORD_LAYOUT U64 FNC_VALUES 1 A_UINT64 ROW_DIR DIRECT /end RECORD_LAYOUT\n'
                          '/begin RECORD_LAYOUT DIST DIST_OP_X 1 UBYTE FNC_VALUES 2 UBYTE ROW_DIR DIRECT /end RECORD_LAYOUT\n'
                          '/begin CHARACTERISTIC Bonne "" VALUE 0x10 U8 0 ID 0 255 /end CHARACTERISTIC\n'
                          '/begin CHARACTERISTIC Texte "" ASCII 0x20 U8 0 ID 0 255 NUMBER 8 /end CHARACTERISTIC\n'
                          '/begin CHARACTERISTIC Pointeur "" VALUE 0x30 PTR 0 ID 0 255 /end CHARACTERISTIC\n'
                          '/begin CHARACTERISTIC Longue "" VALUE 0x40 U64 0 ID 0 255 /end CHARACTERISTIC\n'
                          '/begin CHARACTERISTIC Courbee "" VALUE 0x50 U8 0 CARRE 0 255 /end CHARACTERISTIC\n'
                          '/begin CHARACTERISTIC Calculee "" VALUE 0x60 DIST 0 ID 0 255 /end CHARACTERISTIC\n'
                          '/begin CHARACTERISTIC Inconnu "" VALUE 0x70 PAS_DECRIT 0 ID 0 255 /end CHARACTERISTIC\n'
                          '/begin CHARACTERISTIC EnRam "" VALUE 0xFFF80010 U8 0 ID 0 255 /end CHARACTERISTIC\n'
                          '/begin CHARACTERISTIC /* un commentaire */ Commentee /* Name */ "avec // et /* dans le texte */" VALUE 0x80 U8 0 ID 0 255 // fin\n/end CHARACTERISTIC')
        p = a2l.lire(texte, 0, mem)
        self.assertEqual([c["nom"] for c in p["cartes"]], ["Bonne", "Commentee"])
        self.assertEqual(p["cartes"][1]["desc"], "avec // et /* dans le texte */")
        self.assertEqual((p["annoncees"], p["ignorees"], p["hors_binaire"]), (9, 6, 1))
        self.assertEqual(p["raisons"], {"type ASCII": 1, "rangement non pris en charge": 2, "cellules A_UINT64": 1,
                                        "conversion non linéaire": 1, "rangement inconnu": 1})

    def test_refus(self):
        binaire, cartes, _ = fab.calibration()
        texte = fa.a2l(cartes, BASE)
        for contenu, mem, attendu in ((b"bonjour", binaire, "pas une description A2L"), (self._a2l(""), binaire, "aucune calibration"),
                                      (texte, bytes(0x100), "ne tombe dans le fichier de mémoire")):
            with self.assertRaises(a2l.ErreurA2l) as e:
                a2l.lire(contenu, BASE, mem)
            self.assertIn(attendu, str(e.exception))
        self.assertEqual(a2l.zones(texte), [BASE, 0x1000])                                  # les données d'abord


class BibliothequeA2lTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.d = self.tmp.name
        self.binaire, self.cartes, self.blocs = fab.calibration()
        self.texte = fa.a2l(self.cartes, BASE)
        damos_bib._projets.clear()
        damos_bib._cibles.clear()

    def tearDown(self):
        self.tmp.cleanup()

    def test_import_avec_hex_srec_ou_bin(self):
        ids = set()
        for nom, mem, forme, base in (("m.hex", fa.hexa(BASE, self.binaire), "hex", BASE), ("m.s19", fa.srec(BASE, self.binaire), "srec", BASE),
                                      ("donnees.bin", self.binaire, "bin", BASE),                     # commence à la zone de données
                                      ("complet.bin", b"\xff" * BASE + self.binaire, "bin", 0)):       # lecture depuis l'adresse 0
            m = damos_bib.importer(self.d, "essai.a2l", self.texte, mem, "C:\\x\\" + nom)
            self.assertEqual((m["source"], m["forme_memoire"], m["base"], sum(m["cartes"].values()), m["titre"]),
                             ("a2l", forme, base, len(self.cartes), "Atelier — Fabrique SH7058 — LOGICIEL_ESSAI_1"), nom)
            self.assertEqual(m["axes_lus"][0], m["axes_lus"][1])
            p = damos_bib.charger(self.d, m["id"])
            self.assertEqual((p["source"], p["base"], p["binaire"][BASE - base:][:64]), ("a2l", base, self.binaire[:64]))
            ids.add(m["id"])
        self.assertEqual(len(ids), 4)
        self.assertFalse(any(f.endswith((".a2l", ".hex")) for f in os.listdir(os.path.join(self.d, "damos"))))

    def test_refus_lisibles(self):
        autre, _, _ = fab.calibration(9)
        for mem, attendu in ((None, "choisis en même temps le fichier de mémoire"), (fa.hexa(BASE, bytes(reversed(autre))), "ne va pas avec cette description"),
                             (bytes(reversed(autre)), "ne va pas avec cette description"), (fa.hexa(0x10, bytes(64)), "ne tombe dans le fichier")):
            with self.assertRaises(damos_bib.ErreurDamos) as e:
                damos_bib.importer(self.d, "essai.a2l", self.texte, mem, "m")
            self.assertIn(attendu, str(e.exception))
        with self.assertRaises(damos_bib.ErreurDamos) as e:
            damos_bib.importer(self.d, "a.bin", self.binaire, self.binaire, "b.bin")
        self.assertIn("ni un projet WinOLS", str(e.exception))
        self.assertEqual(damos_bib.lister(self.d), [])

    def test_fichier_a_modifier_en_hex(self):
        m = damos_bib.importer(self.d, "essai.a2l", self.texte, fa.hexa(BASE, self.binaire), "m.hex")
        p = damos_bib.charger(self.d, m["id"])
        cible, dec = fab.deplacer(self.binaire, self.blocs, [2, 0, 1, 5, 3, 4])
        vrai = lambda a: a + fab.decalage_de(self.blocs, dec, a)
        for depose, base_attendue, forme in ((fa.hexa(0x30000, cible), 0x30000, "hex"), (fa.srec(BASE, cible), BASE, "srec"), (cible, 0, None)):
            sha = damos_bib.deposer_cible(self.d, depose)
            self.assertEqual(damos_bib.lire_cible(self.d, sha), cible)                      # c'est l'image à plat qui est gardée
            self.assertEqual((damos_bib.info_cible(self.d, sha).get("forme"), damos_bib.base_cible(self.d, p, sha)), (forme, base_attendue))
            _, _, r = damos_bib.analyser(self.d, m["id"], sha)
            for c, x in zip(p["cartes"], r):
                self.assertEqual(x["adresse"], vrai(c["adresse"]), c["nom"])
        with self.assertRaises(damos_bib.ErreurDamos):
            damos_bib.deposer_cible(self.d, fa.hexa(0, bytes(64)).replace(b":20000000", b":20000100", 1))
        # avec un projet WinOLS, un binaire déposé garde la base du projet
        o = damos_bib.importer(self.d, "p.ols", fab.projet(self.cartes, self.binaire, base=0x800000))
        self.assertEqual(damos_bib.base_cible(self.d, damos_bib.charger(self.d, o["id"]), damos_bib.deposer_cible(self.d, cible)), 0x800000)

    def test_carte_par_colonnes_et_masque_dans_la_fiche(self):
        carte = next(c for c in self.cartes if c["type"] == "carte" and c["cols"] != c["rows"])
        carte["par_colonnes"] = True
        valeur = next(c for c in self.cartes if c["type"] == "valeur" and c["taille"] == 1)
        valeur["masque"] = 0x0C
        m = damos_bib.importer(self.d, "essai.a2l", fa.a2l(self.cartes, BASE), fa.hexa(BASE, self.binaire), "m.hex")
        p = damos_bib.charger(self.d, m["id"])
        i = next(k for k, c in enumerate(p["cartes"]) if c["nom"] == carte["nom"])
        d = damos_bib.detail(p, i)
        brutes = struct.unpack_from(f">{carte['cols'] * carte['rows']}h", self.binaire, carte["adresse"])
        self.assertTrue(d["par_colonnes"])
        self.assertEqual(d["valeurs"]["z"][1][0], brutes[1] * carte["facteur"])              # 2e ligne, 1re colonne = 2e valeur rangée
        self.assertEqual(d["valeurs"]["z"][0][1], brutes[carte["rows"]] * carte["facteur"])
        j = next(k for k, c in enumerate(p["cartes"]) if c["nom"] == valeur["nom"])
        self.assertEqual((damos_bib.detail(p, j)["masque"], damos_bib.detail(p, j)["valeurs"]["z"]),
                         (0x0C, [[float((self.binaire[valeur["adresse"]] & 0x0C) >> 2)]]))
        json.dumps(damos_bib.detail(p, j), allow_nan=False)


class RoutesA2lTests(unittest.TestCase):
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
        self.binaire, self.cartes, self.blocs = fab.calibration()
        self.texte = fa.a2l(self.cartes, BASE)

    def tearDown(self):
        (self.o.FS_DB, self.o.FS_FILES, self.o.PORTAL_CONFIG_PATH, self.o.DATA_DIR, self.o.CONFIG_PATH, self.o.PROD) = self.saved
        self.tmp.cleanup()

    def _importer(self, *fichiers):
        return self.c.post("/damos/importer", data={"fichier": [(io.BytesIO(c), n) for n, c in fichiers]}, content_type="multipart/form-data")

    def test_import_et_analyse(self):
        hexa = fa.hexa(BASE, self.binaire)
        self.assertIn("en même temps", self._importer(("essai.a2l", self.texte)).get_json()["error"])
        self.assertEqual(self._importer(("a", self.texte), ("b", hexa), ("c", hexa)).status_code, 400)
        for ordre in ((("essai.a2l", self.texte), ("m.hex", hexa)), (("m.hex", hexa), ("essai.a2l", self.texte))):   # dans un sens ou l'autre
            r = self._importer(*ordre)
            self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
            self.assertEqual((r.get_json()["source"], r.get_json()["memoire"], r.get_json()["fichier"]), ("a2l", "m.hex", "essai.a2l"))
        ident = r.get_json()["id"]
        d = self.c.get(f"/damos/{ident}/cartes").get_json()
        self.assertEqual((d["source"], d["base"], len(d["lignes"])), ("a2l", BASE, len(self.cartes)))
        cible, dec = fab.deplacer(self.binaire, self.blocs, [1, 0, 2, 3, 5, 4])
        a = self.c.post(f"/damos/{ident}/analyser", data={"fichier": (io.BytesIO(fa.hexa(0x30000, cible)), "ori.hex")},
                        content_type="multipart/form-data").get_json()
        self.assertEqual((a["cible"]["base"], a["cible"]["forme"], a["cible"]["taille"], a["source"]), (0x30000, "hex", len(cible), "a2l"))
        self.assertEqual(a["lignes"][0][9], self.cartes[0]["adresse"] + dec[self.blocs[0][0]])
        self.assertEqual(self.c.get(f"/damos/{ident}/carte/0?cible={a['cible']['sha']}").get_json()["base_cible"], 0x30000)
        b = self.c.post(f"/damos/{ident}/analyser", data={"fichier": (io.BytesIO(cible), "ori.bin")}, content_type="multipart/form-data").get_json()
        self.assertEqual((b["cible"]["base"], b["cible"]["forme"]), (0, "bin"))                 # le même contenu, déposé en binaire

    def test_page(self):
        page = self.c.get("/").get_data(as_text=True)
        for attendu in ('id="dm_ols" multiple', ".a2l", "Importer un Damos (.ols, ou .a2l + sa mémoire)"):
            self.assertIn(attendu, page)
        with open(os.path.join(ROOT, "static", "app.js"), encoding="utf-8") as fh:
            js = fh.read()
        for attendu in ('DM.source === "a2l"', "const dmBase = cible =>", 'for (const f of fichiers) fd.append("fichier", f);'):
            self.assertIn(attendu, js)


def _projet(src, elements):
    """Un Damos minimal : elements = [(nom, adresse, cellules, octets par cellule)]."""
    return {"binaire": bytes(src), "gros_boutiste": True,
            "cartes": [{"nom": nom, "type": "valeur" if n == 1 else "courbe", "cols": n, "rows": 1, "taille": t, "signe": False, "adresse": a,
                        "facteur": 1.0, "decalage": 0.0, **({"x": {"taille": 1}} if n > 1 else {})} for nom, a, n, t in elements]}


class RechercheDurcieTests(unittest.TestCase):
    def setUp(self):
        rnd = random.Random(42)
        self.alea = lambda n: bytes(rnd.randrange(1, 255) for _ in range(n))
        self.A, self.B, self.C, self.remplissage = self.alea(64), self.alea(64), self.alea(64), self.alea(4096)

    def test_valeur_au_bord_d_un_bloc_deplace(self):
        """Dans le Damos : [A][v][B]. Dans la cible, A est parti ailleurs et l'octet qui le suit ressemble à v par
        hasard ; v, lui, est resté devant B. On ne doit pas affirmer que v suit A."""
        src = bytearray(self.remplissage)
        src[1000:1064], src[1064], src[1065:1129] = self.A, 0x01, self.B
        p = _projet(src, [("A", 1040, 12, 2), ("v", 1064, 1, 1), ("B", 1065, 12, 2)])
        dst = bytearray(self.alea(4096))
        dst[300:364], dst[364] = self.A, 0x01                         # A, puis un octet qui vaut 01 comme v
        dst[2000], dst[2001:2065] = 0x01, self.B                      # v et B, ailleurs
        r = damos.retrouver(p, bytes(dst))
        self.assertEqual((r[0]["adresse"], r[2]["adresse"]), (340, 2001))
        self.assertFalse(r[1]["adresse"] == 364 and r[1]["statut"] != damos.DEDUITE, r[1])
        self.assertIn(r[1]["adresse"], (None, 2000, 364))
        if r[1]["adresse"] is not None:
            self.assertEqual((r[1]["statut"], r[1]["confiance"]), (damos.DEDUITE, 60))

    def test_valeur_au_bord_quand_l_autre_place_est_prise(self):
        """Même piège, mais l'octet qui suit A dans la cible appartient à une autre carte du Damos, retrouvée : il ne
        reste qu'une place possible pour v, donnée « à vérifier »."""
        src = bytearray(self.remplissage)
        src[1000:1064], src[1064], src[1065:1129] = self.A, self.C[0], self.B
        src[3000:3064] = self.C
        p = _projet(src, [("A", 1040, 12, 2), ("v", 1064, 1, 1), ("B", 1065, 12, 2), ("C", 3000, 16, 2)])
        dst = bytearray(self.alea(4096))
        dst[300:364], dst[364:428] = self.A, self.C                   # A suivi de C, dont le premier octet vaut v
        dst[2000], dst[2001:2065] = self.C[0], self.B
        r = damos.retrouver(p, bytes(dst))
        self.assertEqual([x["adresse"] for x in r], [340, 2000, 2001, 364])
        self.assertEqual((r[1]["statut"], r[3]["statut"]), (damos.DEDUITE, damos.IDENTIQUE))

    def test_tableau_de_structures_coupe_en_deux(self):
        """Huit structures identiques à la suite, coupées en deux blocs partis chacun de son côté : chaque valeur a
        des sosies 24 octets plus loin. Ce qui est affirmé doit être à la bonne place."""
        structure = bytes([7, 0, 0, 0, 0x30, 0x75, 0, 0, 1, 0, 0, 0, 0, 0, 0, 0, 9, 9, 9, 9, 0, 0, 0, 0])
        src = bytearray(self.remplissage)
        src[1000:1064], src[1064:1256], src[1256:1320] = self.A, structure * 8, self.B
        elements = [("A", 1040, 12, 2)] + [(f"s{k}", 1064 + 24 * k + 4, 1, 2) for k in range(8)] + [("B", 1256, 12, 2)]
        p = _projet(src, elements)
        for coupe in (2, 4, 7):                                       # nombre de structures restées avec A
            dst = bytearray(self.alea(4096))
            dst[500:500 + 64 + 24 * coupe] = src[1000:1064 + 24 * coupe]
            dst[3000:3000 + 24 * (8 - coupe) + 64] = src[1064 + 24 * coupe:1320]
            vrai = lambda a: a - 1000 + 500 if a < 1064 + 24 * coupe else a - (1064 + 24 * coupe) + 3000
            r = damos.retrouver(p, bytes(dst))
            self.assertEqual((r[0]["adresse"], r[-1]["adresse"]), (vrai(1040), vrai(1256)), coupe)
            for (nom, a, _, _), x in zip(elements, r):
                if x["adresse"] is not None and x["statut"] != damos.DEDUITE:
                    self.assertEqual(x["adresse"], vrai(a), (nom, coupe, x))

    def test_valeur_dans_une_zone_vide_d_un_bloc_identique(self):
        """Un octet nul au milieu de 100 zéros : rien ne le distingue, mais le bloc qui l'entoure est identique dans
        la cible jusqu'à du contenu reconnaissable des deux côtés. Il est retrouvé, pas « à vérifier »."""
        src = bytearray(self.remplissage)
        src[1000:1064], src[1064:1164], src[1164:1228] = self.A, bytes(100), self.B
        p = _projet(src, [("A", 1040, 12, 2), ("v", 1110, 1, 1), ("w", 1111, 1, 2), ("B", 1164, 12, 2)])
        dst = bytearray(self.alea(4096))
        dst[2500:2728] = src[1000:1228]
        r = damos.retrouver(p, bytes(dst))
        self.assertEqual([(x["adresse"], x["statut"]) for x in r], [(2540, damos.IDENTIQUE), (2610, damos.IDENTIQUE), (2611, damos.IDENTIQUE), (2664, damos.IDENTIQUE)])
        # … mais si la zone vide de la cible est plus longue d'un côté, on ne sait plus où il est dedans
        dst[2564:2700] = bytes(136)
        dst[2700:2764] = self.B
        r = damos.retrouver(p, bytes(dst))
        self.assertNotEqual(r[1]["statut"], damos.IDENTIQUE)

    def test_aucune_adresse_fausse_affirmee(self):
        """Calibrations fabriquées, blocs mélangés, valeurs retouchées : tout ce qui est affirmé est à la bonne adresse."""
        affirmes = verifier = 0
        for graine in range(12):
            binaire, cartes, blocs = fab.calibration(graine + 20, graine % 2 == 0)
            p = ols.lire(fab.projet(cartes, binaire, gros_boutiste=graine % 2 == 0))
            rnd = random.Random(graine)
            ordre = list(range(len(blocs)))
            rnd.shuffle(ordre)
            cible, dec = fab.deplacer(binaire, blocs, ordre)
            vrai = lambda a: a + fab.decalage_de(blocs, dec, a)
            cible = bytearray(cible)
            for c in rnd.sample(p["cartes"], 25):
                n = c["cols"] * c["rows"]
                for i in rnd.sample(range(n), max(1, n // 3)):
                    cible[vrai(c["adresse"]) + i * c["taille"]] ^= rnd.choice((1, 2, 3))
            for c, x in zip(p["cartes"], damos.retrouver(p, bytes(cible))):
                if x["adresse"] is None:
                    continue
                if x["statut"] == damos.DEDUITE:
                    verifier += 1
                else:
                    affirmes += 1
                    self.assertEqual(x["adresse"], vrai(c["adresse"]), (graine, c["nom"], x))
        self.assertGreater(affirmes, 12 * 75)
        self.assertLess(verifier, affirmes / 4)


if __name__ == "__main__":
    unittest.main()
