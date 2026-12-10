"""Tests v1.74 — éditeur : retouche des cartes du fichier à modifier, fichier retouché préparé et téléchargé."""
import io
import json
import os
import struct
import sys
import tempfile
import time
import unittest
from unittest import mock

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(__file__))

import damos_bib
import fabrique_a2l as fa
import fabrique_ols as fab
from matcher import damos, memoire

BASE = 0x80000


class EditeurTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.d = self.tmp.name
        self.binaire, self.cartes, self.blocs = fab.calibration()
        damos_bib._projets.clear()
        damos_bib._cibles.clear()
        self.m = damos_bib.importer(self.d, "p.ols", fab.projet(self.cartes, self.binaire))
        self.id = self.m["id"]
        self.cible, self.dec = fab.deplacer(self.binaire, self.blocs, [2, 0, 1, 5, 3, 4])
        self.sha = damos_bib.deposer_cible(self.d, self.cible)
        self.p, _, self.r = damos_bib.analyser(self.d, self.id, self.sha)
        self.i = next(k for k, c in enumerate(self.p["cartes"]) if c["nom"] == "CARTE_3_1")       # 16 bits signés, facteur 0,03125
        self.c, self.adr = self.p["cartes"][self.i], self.r[self.i]["adresse"]

    def tearDown(self):
        self.tmp.cleanup()

    def _brut(self, ligne, col, modifs=None):
        a = self.adr + (ligne * self.c["cols"] + col) * 2
        octets = (modifs or damos_bib.lire_modifs(self.d, self.id, self.sha)).get(a, self.cible[a:a + 2])
        return struct.unpack(">h", octets)[0]

    def test_retouche_arrondie_au_pas_de_la_carte(self):
        d, bornees = damos_bib.modifier(self.d, self.id, self.sha, self.i, [[0, 0, 3.1], [1, 2, -7.99], [2, 1, 0.015625]])
        self.assertEqual(bornees, 0)
        self.assertEqual((self._brut(0, 0), self._brut(1, 2), self._brut(2, 1)), (99, -256, 1))        # 3,1/0,03125 = 99,2 ; la moitié vers le haut
        z, o = d["valeurs"]["z_cible"], d["valeurs"]["z_origine"]
        self.assertEqual((z[0][0], z[1][2], z[2][1], d["retouches"]), (99 * 0.03125, -8.0, 0.03125, 3))
        self.assertEqual(o, damos_bib.detail(self.p, self.i, self.cible, self.r)["valeurs"]["z_cible"])   # l'origine reste visible
        self.assertEqual(z[0][1], o[0][1])
        self.assertEqual((d["mini"], d["maxi"], d["pas"]), (-1024.0, 32767 * 0.03125, 0.03125))
        self.assertEqual(damos_bib.lire_cible(self.d, self.sha), self.cible)                         # le fichier déposé n'a pas bougé
        with open(os.path.join(self.d, "damos", "cibles", self.sha + ".bin"), "rb") as fh:
            self.assertEqual(fh.read(), self.cible)

    def test_bornes_retablissement_et_valeur_d_origine(self):
        d, bornees = damos_bib.modifier(self.d, self.id, self.sha, self.i, [[0, 0, 5000], [0, 1, -5000], [0, 2, 1.0]])
        self.assertEqual((bornees, self._brut(0, 0), self._brut(0, 1)), (2, 32767, -32768))
        origine = struct.unpack_from(">h", self.cible, self.adr)[0]
        d, _ = damos_bib.modifier(self.d, self.id, self.sha, self.i, [[0, 0, origine * 0.03125]])       # retaper la valeur d'origine
        self.assertEqual((self._brut(0, 0), d["retouches"]), (origine, 2))
        d, _ = damos_bib.modifier(self.d, self.id, self.sha, self.i, [[0, 1, None], [0, 2, None]])       # rétablir
        self.assertEqual((d["retouches"], d["valeurs"]["z_origine"], damos_bib.lire_modifs(self.d, self.id, self.sha)), (0, None, {}))
        self.assertFalse(os.path.exists(os.path.join(self.d, "damos", "cibles", f"{self.sha}.{self.id}.modifs.json")))

    def test_demandes_refusees(self):
        for cellules, attendu in (([], "Aucune cellule"), (None, "Aucune cellule"), ([[0, 0]], "mal désignée"), ([["a", 0, 1]], "mal désignée"),
                                  ([[99, 0, 1]], "hors de la carte"), ([[0, -1, 1]], "hors de la carte"), ([[0, 0, "12"]], "tape un nombre"),
                                  ([[0, 0, float("nan")]], "tape un nombre"), ([[0, 0, True]], "tape un nombre"),
                                  ([[0, 0, 1]] * (self.c["cols"] * self.c["rows"] + 1), "Aucune cellule")):
            with self.assertRaises(damos_bib.ErreurDamos) as e:
                damos_bib.modifier(self.d, self.id, self.sha, self.i, cellules)
            self.assertIn(attendu, str(e.exception))
        with self.assertRaises(damos_bib.ErreurDamos):
            damos_bib.modifier(self.d, self.id, self.sha, 99999, [[0, 0, 1]])
        with self.assertRaises(damos_bib.ErreurDamos):
            damos_bib.modifier(self.d, self.id, "a" * 64, self.i, [[0, 0, 1]])
        self.assertEqual(damos_bib.lire_modifs(self.d, self.id, self.sha), {})

    def test_carte_introuvable_ou_deduite(self):
        resultats = [dict(x) for x in self.r]
        resultats[self.i] = dict(resultats[self.i], adresse=None, statut=damos.INTROUVABLE)
        with mock.patch.object(damos_bib, "analyser", return_value=(self.p, self.cible, resultats)):
            with self.assertRaises(damos_bib.ErreurDamos) as e:
                damos_bib.modifier(self.d, self.id, self.sha, self.i, [[0, 0, 1]])
            self.assertIn("pas été retrouvée", str(e.exception))
        resultats[self.i] = dict(self.r[self.i], statut=damos.DEDUITE)
        with mock.patch.object(damos_bib, "analyser", return_value=(self.p, self.cible, resultats)):
            with self.assertRaises(damos_bib.ErreurDamos) as e:
                damos_bib.modifier(self.d, self.id, self.sha, self.i, [[0, 0, 1]])
            self.assertIn("confirme", str(e.exception))
            self.assertEqual(damos_bib.modifier(self.d, self.id, self.sha, self.i, [[0, 0, 1]], confirme=True)[0]["retouches"], 1)

    def test_liste_resume_et_annulation(self):
        j = next(k for k, c in enumerate(self.p["cartes"]) if c["type"] == "valeur" and c["taille"] == 1)
        damos_bib.modifier(self.d, self.id, self.sha, self.i, [[0, 0, 1.0], [0, 1, 2.0], [3, 3, 3.0]])
        avant = self.cible[self.r[j]["adresse"]]
        damos_bib.modifier(self.d, self.id, self.sha, j, [[0, 0, (avant + 1) % 200 * self.p["cartes"][j].get("facteur", 1)]])
        modifs = damos_bib.lire_modifs(self.d, self.id, self.sha)
        resume = damos_bib.resume_modifs(self.p, self.r, modifs, self.cible)
        self.assertEqual((resume["cellules"], [(x["i"], x["cellules"]) for x in resume["cartes"]]), (4, sorted([(self.i, 3), (j, 1)])))
        L = damos_bib.lignes(self.p, self.r, modifs, self.cible)
        self.assertEqual(len(L[0]), len(damos_bib.COLONNES))
        self.assertEqual((L[self.i][15], L[j][15], sum(1 for l in L if l[15])), (3, 1, 2))
        self.assertEqual(damos_bib.lignes(self.p, self.r)[self.i][15], 0)
        damos_bib.annuler_modifs(self.d, self.id, self.sha, self.i)                                    # une carte
        self.assertEqual(list(damos_bib.lire_modifs(self.d, self.id, self.sha)), [self.r[j]["adresse"]])
        damos_bib.annuler_modifs(self.d, self.id, self.sha)                                            # tout
        self.assertEqual(damos_bib.lire_modifs(self.d, self.id, self.sha), {})

    def test_fichier_prepare(self):
        with self.assertRaises(damos_bib.ErreurDamos) as e:
            damos_bib.preparer_fichier(self.d, self.id, self.sha)
        self.assertIn("Aucune retouche", str(e.exception))
        damos_bib.modifier(self.d, self.id, self.sha, self.i, [[0, 0, 3.1], [1, 1, -2.0]])
        with self.assertRaises(damos_bib.ErreurDamos):
            damos_bib.fichier_modifie(self.d, self.id, self.sha)                                       # pas encore préparé
        info = damos_bib.preparer_fichier(self.d, self.id, self.sha)
        self.assertEqual((info["taille"], info["cellules"], info["cartes"], info["forme"], info["checksum"]["pret"]),
                         (len(self.cible), 2, 1, "bin", False))                                        # rien de prouvé : jamais « prêt »
        self.assertTrue(info["checksum"]["note"])
        sortie = damos_bib.fichier_modifie(self.d, self.id, self.sha)
        attendu = bytearray(self.cible)
        struct.pack_into(">h", attendu, self.adr, 99)
        struct.pack_into(">h", attendu, self.adr + (self.c["cols"] + 1) * 2, -64)
        self.assertEqual(sortie, bytes(attendu))
        damos_bib.modifier(self.d, self.id, self.sha, self.i, [[2, 2, 1.0]])                           # une retouche de plus :
        with self.assertRaises(damos_bib.ErreurDamos) as e:                                            # le fichier préparé est périmé
            damos_bib.fichier_modifie(self.d, self.id, self.sha)
        self.assertIn("préparer de nouveau", str(e.exception))

    def test_correcteur_de_checksum_en_panne(self):
        damos_bib.modifier(self.d, self.id, self.sha, self.i, [[0, 0, 3.1]])
        with mock.patch("matcher.checksum.apply", side_effect=RuntimeError("boum")):
            info = damos_bib.preparer_fichier(self.d, self.id, self.sha)
        self.assertEqual((info["checksum"]["pret"], info["checksum"]["statut"]), (False, "inconnu"))
        self.assertIn("boum", info["checksum"]["note"])
        self.assertEqual(len(damos_bib.fichier_modifie(self.d, self.id, self.sha)), len(self.cible))   # le travail reste récupérable

    def test_checksum_corrige_quand_le_schema_est_prouve(self):
        damos_bib.modifier(self.d, self.id, self.sha, self.i, [[0, 0, 3.1]])
        corrige = bytearray(damos_bib.appliquer(self.cible, damos_bib.lire_modifs(self.d, self.id, self.sha)))
        corrige[-2:] = b"\x12\x34"
        with mock.patch("matcher.checksum.apply", return_value={"status": "corrige", "note": "2 blocs recalculés.", "data": bytes(corrige), "ready": True}):
            info = damos_bib.preparer_fichier(self.d, self.id, self.sha)
        self.assertEqual((info["checksum"], damos_bib.fichier_modifie(self.d, self.id, self.sha)[-2:]),
                         ({"statut": "corrige", "note": "2 blocs recalculés.", "pret": True}, b"\x12\x34"))

    def test_retouches_gardees_puis_effacees(self):
        damos_bib.modifier(self.d, self.id, self.sha, self.i, [[0, 0, 3.1]])
        damos_bib._projets.clear()
        damos_bib._cibles.clear()
        self.assertEqual(damos_bib.deposer_cible(self.d, self.cible), self.sha)                        # le même fichier, redéposé
        self.assertEqual(len(damos_bib.lire_modifs(self.d, self.id, self.sha)), 1)
        cibles = os.path.join(self.d, "damos", "cibles")
        self.assertGreater(os.path.getmtime(os.path.join(cibles, self.sha + ".bin")), time.time() - 5)
        self.assertGreaterEqual(damos_bib.purger_cibles(self.d, time.time() + 49 * 3600), 3)           # 48 h après la dernière retouche
        self.assertEqual(damos_bib.lire_modifs(self.d, self.id, self.sha), {})
        sha = damos_bib.deposer_cible(self.d, self.cible)
        damos_bib.modifier(self.d, self.id, sha, self.i, [[0, 0, 3.1]])
        damos_bib.preparer_fichier(self.d, self.id, sha)
        damos_bib.supprimer(self.d, self.id)                                                           # le Damos supprimé emporte tout
        self.assertEqual([f for f in os.listdir(cibles) if self.id in f], [])


class EditeurA2lTests(unittest.TestCase):
    """Nombres à virgule, masques de bits, cartes rangées par colonnes, fichier HEX rendu en HEX."""
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.d = self.tmp.name
        binaire, cartes, self.blocs = fab.calibration()
        binaire = bytearray(binaire)
        self.carte = next(c for c in cartes if c["type"] == "carte" and c["cols"] != c["rows"])
        self.carte["par_colonnes"] = True
        libre = 0x1000
        binaire[libre:libre + 4] = struct.pack(">f", 12.5)
        binaire[libre + 8] = 0b10110100
        extra = [{"nom": "Virgule", "type": "valeur", "taille": 4, "flottant": True, "adresse": libre, "fonction": "F_X"},
                 {"nom": "Bits_2_3", "type": "valeur", "taille": 1, "adresse": libre + 8, "masque": 0x0C, "fonction": "F_X"},
                 {"nom": "Bits_4_5", "type": "valeur", "taille": 1, "adresse": libre + 8, "masque": 0x30, "fonction": "F_X"},
                 {"nom": "Bit_7", "type": "valeur", "taille": 1, "adresse": libre + 8, "masque": 0x80, "fonction": "F_X"}]
        self.binaire, self.libre = bytes(binaire), libre
        damos_bib._projets.clear()
        damos_bib._cibles.clear()
        self.hexa = fa.hexa(BASE, self.binaire)
        self.id = damos_bib.importer(self.d, "e.a2l", fa.a2l(cartes + extra, BASE), self.hexa, "m.hex")["id"]
        self.sha = damos_bib.deposer_cible(self.d, self.hexa)
        self.p, self.cible, self.r = damos_bib.analyser(self.d, self.id, self.sha)
        self.ix = lambda nom: next(k for k, c in enumerate(self.p["cartes"]) if c["nom"] == nom)

    def tearDown(self):
        self.tmp.cleanup()

    def test_nombre_a_virgule(self):
        d, bornees = damos_bib.modifier(self.d, self.id, self.sha, self.ix("Virgule"), [[0, 0, 3.3]])
        self.assertEqual((bornees, d["mini"], d["maxi"]), (0, None, None))
        self.assertEqual(damos_bib.lire_modifs(self.d, self.id, self.sha), {self.libre: struct.pack(">f", 3.3)})
        self.assertAlmostEqual(d["valeurs"]["z_cible"][0][0], 3.3, places=5)
        self.assertEqual(d["valeurs"]["z_origine"], [[12.5]])
        with self.assertRaises(damos_bib.ErreurDamos) as e:
            damos_bib.modifier(self.d, self.id, self.sha, self.ix("Virgule"), [[0, 0, 1e60]])
        self.assertIn("trop grande", str(e.exception))

    def test_masques_de_bits_du_meme_octet(self):
        a = self.libre + 8
        lire = lambda: damos_bib.lire_modifs(self.d, self.id, self.sha).get(a, self.cible[a:a + 1])[0]
        d, _ = damos_bib.modifier(self.d, self.id, self.sha, self.ix("Bits_2_3"), [[0, 0, 2]])
        self.assertEqual((lire(), d["valeurs"]["z_cible"], d["valeurs"]["z_origine"], d["maxi"]), (0b10111000, [[2.0]], [[1.0]], 3.0))
        d, bornees = damos_bib.modifier(self.d, self.id, self.sha, self.ix("Bits_4_5"), [[0, 0, 9]])      # 9 ne tient pas sur 2 bits
        self.assertEqual((lire(), bornees), (0b10111000, 1))                                           # déjà à 3 : rien ne change
        damos_bib.modifier(self.d, self.id, self.sha, self.ix("Bits_4_5"), [[0, 0, 0]])
        damos_bib.modifier(self.d, self.id, self.sha, self.ix("Bit_7"), [[0, 0, 0]])
        self.assertEqual(lire(), 0b00001000)
        modifs = damos_bib.lire_modifs(self.d, self.id, self.sha)
        compte = {x["nom"]: x["cellules"] for x in damos_bib.resume_modifs(self.p, self.r, modifs, self.cible)["cartes"]}
        self.assertEqual(compte, {"Bits_2_3": 1, "Bits_4_5": 1, "Bit_7": 1})
        damos_bib.modifier(self.d, self.id, self.sha, self.ix("Bits_4_5"), [[0, 0, None]])                # ne rend que ses bits à lui
        self.assertEqual(lire(), 0b00111000)
        damos_bib.annuler_modifs(self.d, self.id, self.sha, self.ix("Bit_7"))
        self.assertEqual(lire(), 0b10111000)
        self.assertEqual([x["nom"] for x in damos_bib.resume_modifs(self.p, self.r, damos_bib.lire_modifs(self.d, self.id, self.sha), self.cible)["cartes"]],
                         ["Bits_2_3"])
        damos_bib.annuler_modifs(self.d, self.id, self.sha, self.ix("Bits_2_3"))
        self.assertEqual(damos_bib.lire_modifs(self.d, self.id, self.sha), {})

    def test_carte_par_colonnes(self):
        i = self.ix(self.carte["nom"])
        c, adr = self.p["cartes"][i], self.r[i]["adresse"]
        d, _ = damos_bib.modifier(self.d, self.id, self.sha, i, [[1, 2, 5.0]])
        attendu = adr + (2 * c["rows"] + 1) * c["taille"]                                              # 3e colonne, 2e ligne
        self.assertEqual(list(damos_bib.lire_modifs(self.d, self.id, self.sha)), [attendu])
        self.assertEqual((d["valeurs"]["z_cible"][1][2], d["retouches"]), (5.0, 1))
        self.assertEqual(sum(1 for a, b in zip(sum(d["valeurs"]["z_cible"], []), sum(d["valeurs"]["z_origine"], [])) if a != b), 1)

    def test_fichier_hex_rendu_en_hex(self):
        i = self.ix(self.carte["nom"])
        damos_bib.modifier(self.d, self.id, self.sha, i, [[0, 0, 5.0]])
        info = damos_bib.preparer_fichier(self.d, self.id, self.sha)
        sortie = damos_bib.fichier_modifie(self.d, self.id, self.sha)
        self.assertEqual((info["forme"], info["taille"], memoire.est_texte_memoire(sortie)), ("hex", len(sortie), "hex"))
        base, image = memoire.image(sortie)
        self.assertEqual((base, image), (BASE, damos_bib.appliquer(self.cible, damos_bib.lire_modifs(self.d, self.id, self.sha))))
        self.assertEqual(sum(1 for a, b in zip(image, self.binaire) if a != b), 1 if self.binaire[self.r[i]["adresse"]] == image[self.r[i]["adresse"]] else 2)

    def test_s_record_a_trous_rendu_sur_les_memes_plages(self):
        deux = fa.srec(BASE, self.binaire[:0x2000]).replace(b"S70500000000FA\n", b"") + fa.srec(BASE + 0x20000, self.binaire[0x20000:])
        sha = damos_bib.deposer_cible(self.d, deux)
        self.assertEqual(damos_bib.info_cible(self.d, sha)["segments"], [[BASE, 0x2000], [BASE + 0x20000, len(self.binaire) - 0x20000]])
        _, cible, r = damos_bib.analyser(self.d, self.id, sha)
        i = self.ix(self.carte["nom"])
        self.assertIsNotNone(r[i]["adresse"])
        damos_bib.modifier(self.d, self.id, sha, i, [[0, 0, 5.0]])
        self.assertEqual(damos_bib.preparer_fichier(self.d, self.id, sha)["forme"], "srec")
        segs = memoire.segments(damos_bib.fichier_modifie(self.d, self.id, sha))
        self.assertEqual([(a, len(o)) for a, o in segs], [(BASE, 0x2000), (BASE + 0x20000, len(self.binaire) - 0x20000)])   # le trou n'est pas comblé
        self.assertEqual(segs[0][1], self.binaire[:0x2000])


class EcritureMemoireTests(unittest.TestCase):
    def test_aller_retour(self):
        segs = [(0x0FFF0, bytes(range(200))), (0x80012345, bytes(range(255, 0, -1)) * 3)]
        for ecrire in (memoire.ecrire_hex, memoire.ecrire_srec):
            self.assertEqual(memoire.segments(ecrire(segs)), segs, ecrire.__name__)
        self.assertNotIn(b"\n:", memoire.ecrire_hex(segs).replace(b"\r\n:", b""))                      # fins de ligne DOS partout


class RoutesEditeurTests(unittest.TestCase):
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
        self.cible, _ = fab.deplacer(self.binaire, self.blocs, [2, 0, 1, 5, 3, 4])
        self.id = self.c.post("/damos/importer", data={"fichier": (io.BytesIO(fab.projet(self.cartes, self.binaire)), "p.ols")},
                              content_type="multipart/form-data").get_json()["id"]

    def tearDown(self):
        (self.o.FS_DB, self.o.FS_FILES, self.o.PORTAL_CONFIG_PATH, self.o.DATA_DIR, self.o.CONFIG_PATH, self.o.PROD) = self.saved
        self.tmp.cleanup()

    def _deposer(self):
        return self.c.post(f"/damos/{self.id}/analyser", data={"fichier": (io.BytesIO(self.cible), "mon ORI (v2).bin")},
                           content_type="multipart/form-data").get_json()

    def test_parcours(self):
        a = self._deposer()
        sha = a["cible"]["sha"]
        self.assertEqual((a["modifs"], a["lignes"][0][15]), ({"cellules": 0, "cartes": []}, 0))
        r = self.c.post(f"/damos/{self.id}/carte/0/modifier?cible={sha}", json={"cellules": [[0, 0, 1.0], [0, 1, 99999]]})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        d = r.get_json()
        self.assertEqual((d["bornees"], d["carte"]["retouches"], d["modifs"]["cellules"], d["modifs"]["cartes"][0]["i"]), (1, 2, 2, 0))
        fiche = self.c.get(f"/damos/{self.id}/carte/0?cible={sha}").get_json()
        self.assertEqual((fiche["retouches"], fiche["valeurs"]["z_cible"][0][0]), (2, d["carte"]["valeurs"]["z_cible"][0][0]))
        self.assertIsNone(self.c.get(f"/damos/{self.id}/carte/1?cible={sha}").get_json()["valeurs"]["z_origine"])
        self.assertEqual(self._deposer()["modifs"]["cellules"], 2)                                     # redéposé : retouches retrouvées
        self.assertEqual(self.c.get(f"/damos/{self.id}/modifs/fichier?cible={sha}").status_code, 404)  # pas encore préparé
        prep = self.c.post(f"/damos/{self.id}/modifs/preparer?cible={sha}", json={}).get_json()
        self.assertEqual((prep["cellules"], prep["cartes"], prep["forme"], prep["checksum"]["pret"]), (2, 1, "bin", False))
        f = self.c.get(f"/damos/{self.id}/modifs/fichier?cible={sha}&nom=..%2F..%2Fmon%20ORI%20(v2).bin")
        self.assertEqual(f.status_code, 200)
        self.assertEqual(f.headers["Content-Disposition"], 'attachment; filename="mon_ORI_v2_modifie.bin"')
        self.assertEqual((len(f.data), sum(1 for x, y in zip(f.data, self.cible) if x != y) > 0), (len(self.cible), True))
        self.assertIn('filename="fichier_modifie.bin"', self.c.get(f"/damos/{self.id}/modifs/fichier?cible={sha}").headers["Content-Disposition"])
        r = self.c.post(f"/damos/{self.id}/modifs/annuler?cible={sha}", json={"i": 0}).get_json()
        self.assertEqual((r["modifs"]["cellules"], r["carte"]["retouches"]), (0, 0))
        self.assertEqual(self.c.post(f"/damos/{self.id}/modifs/preparer?cible={sha}", json={}).status_code, 400)

    def test_erreurs(self):
        sha = self._deposer()["cible"]["sha"]
        for corps, statut in (({"cellules": []}, 400), ({"cellules": [[0, 0, "x"]]}, 400), ({}, 400)):
            self.assertEqual(self.c.post(f"/damos/{self.id}/carte/0/modifier?cible={sha}", json=corps).status_code, statut)
        self.assertEqual(self.c.post(f"/damos/{self.id}/carte/0/modifier", json={"cellules": [[0, 0, 1]]}).status_code, 400)      # sans fichier
        self.assertEqual(self.c.post(f"/damos/{self.id}/carte/99999/modifier?cible={sha}", json={"cellules": [[0, 0, 1]]}).status_code, 400)
        self.assertEqual(self.c.post(f"/damos/{self.id}/modifs/annuler?cible={sha}", json={"i": "0"}).status_code, 400)
        self.assertEqual(self.c.post(f"/damos/{self.id}/modifs/annuler?cible={'a' * 64}", json={}).status_code, 400)

    def test_roles_journal_et_site_en_ligne(self):
        sha = self._deposer()["cible"]["sha"]
        self.o.equipe.init_db(self.o.FS_DB)
        self.o.equipe.creer(self.o.FS_DB, "damien", "Damien", "admin", "admin-solide-1")
        tech = self.o.equipe.creer(self.o.FS_DB, "victor", "Victor", "technicien", "tech-solide-12")
        with self.c.session_transaction() as s:
            s["tech_id"] = tech
        r = self.c.post(f"/damos/{self.id}/carte/0/modifier?cible={sha}", json={"cellules": [[0, 0, 1.0]]})
        self.assertEqual(r.status_code, 200)                                                           # un technicien peut retoucher
        self.assertEqual(self.c.post(f"/damos/{self.id}/modifs/preparer?cible={sha}", json={}).status_code, 200)
        j = next(j for j in self.o.equipe.journal(self.o.FS_DB) if j["action"] == "Damos : fichier retouché préparé")
        self.assertEqual((j["technicien"], j["detail"]), ("Victor", "1 cellule(s) · 1 carte(s) · checksum " + j["detail"].rsplit(" ", 1)[1]))
        with self.c.session_transaction() as s:
            s.clear()
        for methode, url in (("post", f"/damos/{self.id}/carte/0/modifier?cible={sha}"), ("post", f"/damos/{self.id}/modifs/preparer?cible={sha}"),
                             ("get", f"/damos/{self.id}/modifs/fichier?cible={sha}"), ("post", f"/damos/{self.id}/modifs/annuler?cible={sha}")):
            self.assertEqual(getattr(self.c, methode)(url, **({"json": {}} if methode == "post" else {})).status_code, 401, url)
        with self.c.session_transaction() as s:
            s["tech_id"] = tech
        self.o.PROD = True                                                                             # en ligne, Damos non autorisés
        for methode, url in (("post", f"/damos/{self.id}/carte/0/modifier?cible={sha}"), ("post", f"/damos/{self.id}/modifs/preparer?cible={sha}"),
                             ("get", f"/damos/{self.id}/modifs/fichier?cible={sha}"), ("post", f"/damos/{self.id}/modifs/annuler?cible={sha}")):
            self.assertEqual(getattr(self.c, methode)(url, **({"json": {"cellules": [[0, 0, 2.0]]}} if methode == "post" else {})).status_code, 403, url)

    def test_page(self):
        page = self.c.get("/").get_data(as_text=True)
        for attendu in ('id="dm_modifs"', '<option value="retouche">Retouchées</option>'):
            self.assertIn(attendu, page)
        with open(os.path.join(ROOT, "static", "app.js"), encoding="utf-8") as fh:
            js = fh.read()
        for attendu in ("async function dmRetoucher(", "function dmBandeau(", "retouches: 15", 'data-op="pct"', "/modifs/preparer?cible="):
            self.assertIn(attendu, js)


if __name__ == "__main__":
    unittest.main()
