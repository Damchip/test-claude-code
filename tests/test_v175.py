"""Tests v1.75 — trouver le Damos d'un fichier, et comparer deux fichiers avec les noms du Damos."""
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
import fabrique_a2l as fa
import fabrique_ols as fab


class _Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.d = self.tmp.name
        damos_bib._projets.clear()
        damos_bib._cibles.clear()
        self.binaire, self.cartes, self.blocs = fab.calibration(1)
        self.autre_binaire, self.autres_cartes, _ = fab.calibration(7)
        self.a = damos_bib.importer(self.d, "a.ols", fab.projet(self.cartes, self.binaire, {"marque": "Alfa", "logiciel": "A1"}))
        self.b = damos_bib.importer(self.d, "b.ols", fab.projet(self.autres_cartes, self.autre_binaire, {"marque": "Autre", "logiciel": "B1"}))

    def tearDown(self):
        self.tmp.cleanup()


class ReconnaitreTests(_Base):
    def test_empreinte(self):
        blocs = damos_bib.empreinte(self.d, self.a["id"])
        self.assertTrue(20 <= len(blocs) <= damos_bib.EMPREINTE_BLOCS)
        self.assertTrue(all(len(b) == damos_bib.EMPREINTE_OCTETS and b in self.binaire and len(set(b)) >= 8 for b in blocs))
        self.assertEqual(len(set(blocs)), len(blocs))
        os.remove(os.path.join(self.d, "damos", self.a["id"] + ".empreinte.json"))       # Damos importé avant la 1.75
        damos_bib._projets.clear()
        self.assertEqual(damos_bib.empreinte(self.d, self.a["id"]), blocs)
        self.assertTrue(os.path.exists(os.path.join(self.d, "damos", self.a["id"] + ".empreinte.json")))
        damos_bib.supprimer(self.d, self.a["id"])
        self.assertFalse(os.path.exists(os.path.join(self.d, "damos", self.a["id"] + ".empreinte.json")))

    def test_classement(self):
        deplace, _ = fab.deplacer(self.binaire, self.blocs, [3, 0, 5, 1, 4, 2])
        retouche = bytearray(deplace)
        for o in range(0x20000, 0x20000 + 3000, 131):                                     # autre version du logiciel : des valeurs changées
            retouche[o] ^= 0x11
        for nom, fichier, premier, mini, maxi in (("le binaire du Damos", self.binaire, self.a, 100, 100), ("blocs déplacés", deplace, self.a, 100, 100),
                                                  ("autre version", bytes(retouche), self.a, 30, 99), ("en HEX", fa.hexa(0x80000, self.binaire), self.a, 100, 100),
                                                  ("l'autre Damos", self.autre_binaire, self.b, 100, 100)):
            r = damos_bib.reconnaitre(self.d, damos_bib.deposer_cible(self.d, fichier))
            self.assertEqual((r[0]["id"], [x["id"] for x in r] == [premier["id"], (self.b if premier is self.a else self.a)["id"]]), (premier["id"], True), nom)
            self.assertTrue(mini <= r[0]["score"] <= maxi and r[1]["score"] <= 5, (nom, r))
            self.assertEqual((r[0]["trouves"] <= r[0]["blocs"], r[0]["titre"]), (True, premier["titre"]))
        r = damos_bib.reconnaitre(self.d, damos_bib.deposer_cible(self.d, bytes(range(256)) * 400))
        self.assertEqual([x["score"] for x in r], [0, 0])
        with self.assertRaises(damos_bib.ErreurDamos):
            damos_bib.reconnaitre(self.d, "a" * 64)
        damos_bib.supprimer(self.d, self.a["id"])
        damos_bib.supprimer(self.d, self.b["id"])
        self.assertEqual(damos_bib.reconnaitre(self.d, damos_bib.deposer_cible(self.d, self.binaire)), [])


class ComparerTests(_Base):
    def setUp(self):
        super().setUp()
        self.cible, self.dec = fab.deplacer(self.binaire, self.blocs, [2, 0, 1, 5, 3, 4])
        self.sha = damos_bib.deposer_cible(self.d, self.cible)
        self.p, _, self.r = damos_bib.analyser(self.d, self.a["id"], self.sha)
        self.i = next(k for k, c in enumerate(self.p["cartes"]) if c["nom"] == "CARTE_3_1")
        self.j = next(k for k, c in enumerate(self.p["cartes"]) if c["type"] == "valeur" and c["taille"] == 1)

    def _modifie(self):
        mod = bytearray(self.cible)
        a = self.r[self.i]["adresse"]
        struct.pack_into(">h", mod, a, struct.unpack_from(">h", mod, a)[0] + 32)           # + 1,0 (facteur 0,03125)
        struct.pack_into(">h", mod, a + 6, struct.unpack_from(">h", mod, a + 6)[0] - 64)   # − 2,0
        mod[self.r[self.j]["adresse"]] ^= 0x01
        return mod

    def test_fichier_retouche_memes_adresses(self):
        mod = self._modifie()
        mod[0x100:0x104] = b"\x12\x34\x56\x78"                                              # hors de toute carte
        mod[0x3F000] ^= 0xFF
        _, autre, res, b = damos_bib.comparer(self.d, self.a["id"], self.sha, damos_bib.deposer_cible(self.d, bytes(mod)))
        self.assertEqual((b["mode"], b["comparees"], b["non_comparees"], res is self.r or res == self.r), ("memes_adresses", len(self.p["cartes"]), 0, True))
        d = {x["i"]: x for x in b["differentes"]}
        self.assertEqual(sorted(d), sorted([self.i, self.j]))
        self.assertEqual((d[self.i]["cellules"], d[self.i]["total"], d[self.i]["ecart_min"], d[self.i]["ecart_max"]),
                         (2, self.p["cartes"][self.i]["cols"] * self.p["cartes"][self.i]["rows"], -2.0, 1.0))
        self.assertEqual(d[self.j]["cellules"], 1)
        self.assertEqual((b["hors_cartes"], b["plages_hors"], b["plages_hors_total"]), (5, [[0x100, 0x104], [0x3F000, 0x3F001]], 2))
        self.assertEqual(b["octets_differents"], 5 + sum(1 for x, y in zip(self.cible[0x20000:0x3F000], mod[0x20000:0x3F000]) if x != y))
        fiche = damos_bib.detail(self.p, self.i, self.cible, self.r, None, autre, res)
        self.assertEqual(fiche["valeurs"]["z_autre"][0][0] - fiche["valeurs"]["z_cible"][0][0], 1.0)
        self.assertEqual(fiche["valeurs"]["z_autre"][1], fiche["valeurs"]["z_cible"][1])
        self.assertIsNone(damos_bib.detail(self.p, self.i, self.cible, self.r)["valeurs"]["z_autre"])
        json.dumps(b, allow_nan=False)

    def test_fichiers_identiques(self):
        _, _, _, b = damos_bib.comparer(self.d, self.a["id"], self.sha, self.sha)
        self.assertEqual((b["mode"], b["differentes"], b["octets_differents"], b["hors_cartes"]), ("memes_adresses", [], 0, 0))

    def test_autre_decoupage_cartes_cherchees_dans_chacun(self):
        """Le second fichier range les blocs autrement (autre version du logiciel) : mêmes adresses impossibles."""
        autre, dec2 = fab.deplacer(self.binaire, self.blocs, [5, 4, 3, 2, 1, 0])
        autre = bytearray(autre)
        a2 = self.p["cartes"][self.i]["adresse"] + fab.decalage_de(self.blocs, dec2, self.p["cartes"][self.i]["adresse"])
        struct.pack_into(">h", autre, a2, struct.unpack_from(">h", autre, a2)[0] + 160)    # + 5,0 sur la première cellule
        _, _, res, b = damos_bib.comparer(self.d, self.a["id"], self.sha, damos_bib.deposer_cible(self.d, bytes(autre)))
        self.assertEqual((b["mode"], "octets_differents" in b, res[self.i]["adresse"]), ("recherche", False, a2))
        d = {x["i"]: x for x in b["differentes"]}
        self.assertEqual((sorted(d), d[self.i]["cellules"], d[self.i]["ecart_max"]), ([self.i], 1, 5.0))

    def test_cartes_non_retrouvees_non_comparees(self):
        a, b_ = self.blocs[4]
        casse = bytearray(self.binaire)
        casse[a:b_] = bytes((x * 7 + 3) & 0xFF for x in range(b_ - a))                      # ce bloc n'existe pas dans ce fichier
        sha = damos_bib.deposer_cible(self.d, bytes(casse))
        mod = bytearray(casse)
        mod[a + 10] ^= 0xFF
        _, _, _, b = damos_bib.comparer(self.d, self.a["id"], sha, damos_bib.deposer_cible(self.d, bytes(mod)))
        self.assertGreater(b["non_comparees"], 0)
        self.assertEqual((b["differentes"], b["octets_differents"], b["hors_cartes"]), ([], 1, 1))   # signalé « hors des cartes »


class RoutesTests(_Base):
    def setUp(self):
        import app as outil
        self.o = outil
        self.saved = (outil.FS_DB, outil.FS_FILES, outil.PORTAL_CONFIG_PATH, outil.DATA_DIR, outil.CONFIG_PATH, outil.PROD)
        self.tmp2 = tempfile.TemporaryDirectory()
        t = self.tmp2.name
        from test_demandes import _base
        outil.FS_DB, outil.FS_FILES = _base(t), os.path.join(t, "fichiers")
        outil.PORTAL_CONFIG_PATH, outil.CONFIG_PATH = os.path.join(t, "c.json"), os.path.join(t, "config.json")
        with open(outil.CONFIG_PATH, "w", encoding="utf-8") as fh:
            json.dump({"secret_key": "x"}, fh)
        outil.PROD = False
        super().setUp()
        outil.DATA_DIR = self.d
        outil._fs_init()
        self.c = outil.app.test_client()

    def tearDown(self):
        (self.o.FS_DB, self.o.FS_FILES, self.o.PORTAL_CONFIG_PATH, self.o.DATA_DIR, self.o.CONFIG_PATH, self.o.PROD) = self.saved
        self.tmp2.cleanup()
        super().tearDown()

    def _envoyer(self, url, contenu, nom="ori.bin", **champs):
        return self.c.post(url, data={"fichier": (io.BytesIO(contenu), nom)} | champs, content_type="multipart/form-data")

    def test_trouver_puis_analyser_sans_renvoyer_le_fichier(self):
        cible, _ = fab.deplacer(self.binaire, self.blocs, [1, 0, 2, 3, 5, 4])
        r = self._envoyer("/damos/reconnaitre", cible, "giulia.bin").get_json()
        self.assertEqual((r["cible"]["nom"], r["damos"][0]["id"], r["damos"][0]["score"], r["damos"][1]["score"] <= 5), ("giulia.bin", self.a["id"], 100, True))
        a = self.c.post(f"/damos/{self.a['id']}/analyser", data={"sha": r["cible"]["sha"], "nom": "giulia.bin"}, content_type="multipart/form-data")
        self.assertEqual(a.status_code, 200, a.get_data(as_text=True))
        self.assertEqual((a.get_json()["cible"]["sha"], a.get_json()["cible"]["nom"], a.get_json()["bilan"]["introuvable"]), (r["cible"]["sha"], "giulia.bin", 0))
        self.assertEqual(self.c.post(f"/damos/{self.a['id']}/analyser", data={"sha": "f" * 64}, content_type="multipart/form-data").status_code, 400)
        self.assertEqual(self.c.post(f"/damos/{self.a['id']}/analyser", data={}, content_type="multipart/form-data").status_code, 400)
        self.assertEqual(self.c.post("/damos/reconnaitre", data={}, content_type="multipart/form-data").status_code, 400)

    def test_comparer(self):
        sha = self._envoyer(f"/damos/{self.a['id']}/analyser", self.binaire).get_json()["cible"]["sha"]
        mod = bytearray(self.binaire)
        adresse = self.cartes[0]["adresse"]
        struct.pack_into(">h", mod, adresse, struct.unpack_from(">h", mod, adresse)[0] + 32)
        r = self._envoyer(f"/damos/{self.a['id']}/comparer?cible={sha}", bytes(mod), "stage1.bin")
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        d = r.get_json()
        self.assertEqual((d["autre"]["nom"], d["mode"], [x["i"] for x in d["differentes"]], d["hors_cartes"]), ("stage1.bin", "memes_adresses", [0], 0))
        fiche = self.c.get(f"/damos/{self.a['id']}/carte/0?cible={sha}&autre={d['autre']['sha']}").get_json()
        self.assertEqual(fiche["valeurs"]["z_autre"][0][0] - fiche["valeurs"]["z_cible"][0][0], 32 * self.cartes[0]["facteur"])
        self.assertIsNone(self.c.get(f"/damos/{self.a['id']}/carte/0?cible={sha}").get_json()["valeurs"]["z_autre"])
        self.assertEqual(self.c.get(f"/damos/{self.a['id']}/carte/0?cible={sha}&autre={'e' * 64}").status_code, 404)
        self.assertEqual(self._envoyer(f"/damos/{self.a['id']}/comparer", bytes(mod)).status_code, 400)             # sans fichier à modifier
        self.assertEqual(self.c.post(f"/damos/{self.a['id']}/comparer?cible={sha}", data={}, content_type="multipart/form-data").status_code, 400)

    def test_site_en_ligne_non_autorise(self):
        self.o.PROD = True
        self.o.equipe.init_db(self.o.FS_DB)
        with self.c.session_transaction() as s:
            s["tech_id"] = self.o.equipe.creer(self.o.FS_DB, "victor", "Victor", "technicien", "tech-solide-12")
        self.assertEqual(self._envoyer("/damos/reconnaitre", self.binaire).status_code, 403)
        self.assertEqual(self._envoyer(f"/damos/{self.a['id']}/comparer?cible={'a' * 64}", self.binaire).status_code, 403)

    def test_page(self):
        page = self.c.get("/").get_data(as_text=True)
        for attendu in ('id="dm_trouver"', 'id="dm_trouves"', 'id="dm_comparer_row"', 'id="dm_autre"', "Différentes de l'autre fichier"):
            self.assertIn(attendu, page)
        with open(os.path.join(ROOT, "static", "app.js"), encoding="utf-8") as fh:
            js = fh.read()
        for attendu in ("async function dmAnalyser(fd)", "function dmComparaison()", '"/damos/reconnaitre"', 'data-vue="ecart_autre"', 'fd.append("sha", b.dataset.sha)'):
            self.assertIn(attendu, js)


if __name__ == "__main__":
    unittest.main()
