"""Tests v1.79 — recaler une carte à la main : l'essayer à une adresse, proposer des places, fixer, retenir par logiciel."""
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
from matcher import a2l, damos


class Socle(unittest.TestCase):
    """Version B du logiciel (blocs rangés autrement). La recherche « rate » la carte CARTE_3_1 : on la lui retire."""
    NOM = "CARTE_3_1"

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.d = self.tmp.name
        damos_bib._projets.clear()
        damos_bib._cibles.clear()
        self.ori, self.cartes, self.blocs = fab.calibration()
        self.id = damos_bib.importer(self.d, "p.ols", fab.projet(self.cartes, self.ori))["id"]
        self.p = damos_bib.charger(self.d, self.id)
        B, self.dec = fab.deplacer(self.ori, self.blocs, [2, 0, 1, 5, 3, 4])
        self.B = bytearray(B)
        self.vrai = lambda a: a + fab.decalage_de(self.blocs, self.dec, a)
        self.i = next(k for k, c in enumerate(self.p["cartes"]) if c["nom"] == self.NOM)
        self.c = self.p["cartes"][self.i]
        self.place = self.vrai(self.c["adresse"])
        self.n = self.c["cols"] * self.c["rows"] * 2
        vraie_recherche = damos_bib._rechercher

        def ratee(data_dir, ident, sha):
            p, cible, r = vraie_recherche(data_dir, ident, sha)
            r = list(r)
            r[self.i] = {"adresse": None, "statut": damos.INTROUVABLE, "confiance": 0, "modifiee": False,
                         "x": r[self.i]["x"], "y": {"adresse": None, "statut": damos.INTROUVABLE}}
            return p, cible, r
        self.patch = mock.patch.object(damos_bib, "_rechercher", side_effect=ratee)
        self.patch.start()
        self.sha = damos_bib.deposer_cible(self.d, bytes(self.B))

    def tearDown(self):
        self.patch.stop()
        self.tmp.cleanup()

    def resultat(self, sha=None):
        return damos_bib.analyser(self.d, self.id, sha or self.sha)[2][self.i]


class RecalerTests(Socle):
    def test_fixer_puis_retirer(self):
        self.assertEqual((self.resultat()["statut"], damos_bib.lignes(*self._contexte())[self.i][-1]), (damos.INTROUVABLE, 0))
        p, cible, r = damos_bib.recaler(self.d, self.id, self.sha, self.i, self.place)
        self.assertEqual((r[self.i]["adresse"], r[self.i]["statut"], r[self.i]["confiance"], r[self.i]["manuel"], r[self.i]["repris"]),
                         (self.place, damos.IDENTIQUE, 100, True, False))
        self.assertEqual(r[self.i]["x"]["statut"], damos.IDENTIQUE)                        # l'axe X retrouvé par la recherche est gardé
        self.assertEqual(r[self.i]["y"]["adresse"], None)                                 # l'axe Y ne l'était pas : il reste à placer
        ligne = damos_bib.lignes(p, r, {}, cible)[self.i]
        self.assertEqual((ligne[damos_bib.COLONNES.index("manuel")], ligne[damos_bib.COLONNES.index("statut")]), (1, damos.IDENTIQUE))
        d = damos_bib.detail(p, self.i, cible, r)
        self.assertEqual((d["manuel"], d["valeurs"]["z_cible"]), (1, d["valeurs"]["z"]))
        fiche, _ = damos_bib.modifier(self.d, self.id, self.sha, self.i, [[0, 0, 1.0]])    # elle peut maintenant être retouchée
        self.assertEqual(fiche["retouches"], 1)
        with self.assertRaises(damos_bib.ErreurDamos) as e:                                # … et ne se déplace plus tant qu'elle l'est
            damos_bib.recaler(self.d, self.id, self.sha, self.i, self.place + 2)
        self.assertIn("retouches", str(e.exception))
        damos_bib.annuler_modifs(self.d, self.id, self.sha)
        _, _, r = damos_bib.recaler(self.d, self.id, self.sha, self.i, None)
        self.assertEqual((r[self.i]["statut"], r[self.i].get("manuel"), damos_bib.lire_recalages(self.d, self.id)), (damos.INTROUVABLE, None, []))

    def _contexte(self):
        p, cible, r = damos_bib.analyser(self.d, self.id, self.sha)
        return p, r, {}, cible

    def test_axes_fixes_a_la_main(self):
        ax, ay = self.vrai(self.c["x"]["adresse"]), self.vrai(self.c["y"]["adresse"])
        _, _, r = damos_bib.recaler(self.d, self.id, self.sha, self.i, self.place, ax + 2, ay)
        self.assertEqual((r[self.i]["x"], r[self.i]["y"]), ({"adresse": ax + 2, "statut": damos.MODIFIEE, "manuel": True},
                                                            {"adresse": ay, "statut": damos.IDENTIQUE, "manuel": True}))
        _, _, r = damos_bib.recaler(self.d, self.id, self.sha, self.i, self.place + 4)      # une place à côté : les valeurs diffèrent
        self.assertEqual((r[self.i]["statut"], r[self.i]["modifiee"], len(damos_bib.lire_recalages(self.d, self.id))), (damos.MODIFIEE, True, 1))

    def test_refus(self):
        for adresse, texte in ((-1, "sort du fichier"), (len(self.B) - 3, "sort du fichier"), (True, "sort du fichier"), ("12", "sort du fichier")):
            with self.assertRaises(damos_bib.ErreurDamos) as e:
                damos_bib.recaler(self.d, self.id, self.sha, self.i, adresse)
            self.assertIn(texte, str(e.exception))
        with self.assertRaises(damos_bib.ErreurDamos) as e:
            damos_bib.recaler(self.d, self.id, self.sha, self.i, self.place, x=len(self.B))
        self.assertIn("axe X", str(e.exception))
        for i in (-1, 10 ** 6, None, True):
            with self.assertRaises(damos_bib.ErreurDamos):
                damos_bib.recaler(self.d, self.id, self.sha, i, self.place)
        with self.assertRaises(damos_bib.ErreurDamos):
            damos_bib.recaler(self.d, self.id, "e" * 64, self.i, self.place)
        self.assertEqual(damos_bib.lire_recalages(self.d, self.id), [])

    def test_retenu_pour_le_meme_logiciel(self):
        damos_bib.recaler(self.d, self.id, self.sha, self.i, self.place)
        # un autre véhicule, même logiciel : une zone lointaine diffère (numéro de série)
        autre = bytearray(self.B)
        autre[0x100:0x110] = b"VF1ABCDEFGH12345"
        sha = damos_bib.deposer_cible(self.d, bytes(autre))
        r = self.resultat(sha)
        self.assertEqual((r["adresse"], r["statut"], r["manuel"], r["repris"]), (self.place, damos.IDENTIQUE, True, True))
        p, cible, res = damos_bib.analyser(self.d, self.id, sha)
        self.assertEqual(damos_bib.lignes(p, res, {}, cible)[self.i][-1], 2)
        # le même logiciel, carte déjà retouchée : ses voisins sont les mêmes
        retouche = bytearray(self.B)
        struct.pack_into(f">{self.n // 2}h", retouche, self.place, *[v + 7 for v in struct.unpack_from(f">{self.n // 2}h", self.B, self.place)])
        r = self.resultat(damos_bib.deposer_cible(self.d, bytes(retouche)))
        self.assertEqual((r["adresse"], r["statut"], r["repris"]), (self.place, damos.MODIFIEE, True))
        # un autre logiciel (blocs rangés autrement) : rien n'est repris
        C, _ = fab.deplacer(self.ori, self.blocs, [5, 4, 3, 2, 1, 0])
        self.assertEqual(self.resultat(damos_bib.deposer_cible(self.d, C))["statut"], damos.INTROUVABLE)
        # même taille, mêmes voisins mais plats : pas une preuve
        e = damos_bib.lire_recalages(self.d, self.id)[0]
        plat = bytearray(b"\xff" * len(self.B))
        self.assertFalse(damos_bib._meme_logiciel(dict(e, avant="ff" * 16, apres="ff" * 16), self.c, bytes(plat)))
        # retirer le recalage repris, depuis le second fichier
        _, _, res = damos_bib.recaler(self.d, self.id, sha, self.i, None)
        self.assertEqual((res[self.i]["statut"], damos_bib.lire_recalages(self.d, self.id)), (damos.INTROUVABLE, []))

    def test_la_recherche_gardee_n_est_pas_touchee(self):
        damos_bib.recaler(self.d, self.id, self.sha, self.i, self.place)
        self.assertEqual(damos_bib._rechercher(self.d, self.id, self.sha)[2][self.i]["statut"], damos.INTROUVABLE)
        self.assertTrue(os.path.exists(os.path.join(self.d, "damos", self.id + ".recalages.json")))
        contenu, bilan = damos_bib.export_a2l(*damos_bib.analyser(self.d, self.id, self.sha)[::2], 0, "p")       # la carte recalée s'exporte
        self.assertTrue(any(c["nom"] == self.NOM and c["adresse"] == self.place for c in a2l.lire(contenu, 0, bytes(self.B))["cartes"]))
        damos_bib.supprimer(self.d, self.id)
        self.assertFalse(os.path.exists(os.path.join(self.d, "damos", self.id + ".recalages.json")))

    def test_carte_renommee_ou_fichier_abime(self):
        damos_bib.recaler(self.d, self.id, self.sha, self.i, self.place)
        chemin = os.path.join(self.d, "damos", self.id + ".recalages.json")
        with open(chemin, encoding="utf-8") as fh:
            e = json.load(fh)
        with open(chemin, "w", encoding="utf-8") as fh:
            json.dump([dict(e[0], nom="AUTRE"), {"i": "x"}, "n'importe quoi", dict(e[0], i=10 ** 6)], fh)
        self.assertEqual(self.resultat()["statut"], damos.INTROUVABLE)
        with open(chemin, "w", encoding="utf-8") as fh:
            fh.write("{pas du json")
        self.assertEqual(self.resultat()["statut"], damos.INTROUVABLE)


class PlacesTests(Socle):
    def test_place_supposee_et_propositions(self):
        p, cible, r = damos_bib.analyser(self.d, self.id, self.sha)
        supposee, debut, fin = damos_bib.place_supposee(p, r, self.i)
        self.assertEqual(supposee, self.place)                                            # ses voisines ont le même décalage
        self.assertTrue(debut <= self.place and self.place + self.n <= fin)
        d = damos_bib.proposer_places(p, cible, r, self.i)
        self.assertEqual((d["supposee"], d["places"][0]), (self.place, {"adresse": self.place, "egales": self.n // 2, "total": self.n // 2, "correlation": 1.0}))
        json.dumps(d, allow_nan=False)

    def test_carte_decalee_et_en_partie_changee(self):
        """La carte n'est pas où ses voisines le laissent croire (6 octets plus loin), et un tiers de ses cellules a changé."""
        B = bytearray(self.B)
        valeurs = list(struct.unpack_from(f">{self.n // 2}h", B, self.place))
        for k in range(0, len(valeurs), 3):
            valeurs[k] += 5
        fin_bloc = max(b for a, b in self.blocs) + 0x400
        B[self.place + 6 + self.n:fin_bloc] = B[self.place + self.n:fin_bloc - 6]          # tout ce qui suit glisse de 6 octets
        struct.pack_into(f">{len(valeurs)}h", B, self.place + 6, *valeurs)
        sha = damos_bib.deposer_cible(self.d, bytes(B))
        p, cible, r = damos_bib.analyser(self.d, self.id, sha)
        d = damos_bib.proposer_places(p, cible, r, self.i)
        self.assertEqual(d["places"][0]["adresse"], self.place + 6)
        self.assertTrue(0.6 <= d["places"][0]["egales"] / d["places"][0]["total"] <= 0.7 and d["places"][0]["correlation"] > 0.99)

    def test_rien_a_proposer(self):
        p, cible, r = damos_bib.analyser(self.d, self.id, self.sha)
        v = next(k for k, c in enumerate(p["cartes"]) if c["type"] == "valeur")
        self.assertEqual(damos_bib.proposer_places(p, cible, r, v)["places"], [])           # une valeur seule
        plat = {**p, "cartes": [dict(c) for c in p["cartes"]], "binaire": bytes(len(p["binaire"]))}
        self.assertEqual(damos_bib.proposer_places(plat, cible, r, self.i)["places"], [])    # une carte plate
        seul = [dict(x, adresse=None, statut=damos.INTROUVABLE) for x in r]
        self.assertEqual(damos_bib.proposer_places(p, cible, seul, self.i), {"supposee": None, "debut": 0, "fin": 0, "places": []})
        with self.assertRaises(damos_bib.ErreurDamos):
            damos_bib.proposer_places(p, cible, r, 10 ** 6)

    def test_essai(self):
        p, cible, r = damos_bib.analyser(self.d, self.id, self.sha)
        e = damos_bib.essai_place(p, cible, r, self.i, self.place)
        v = damos.valeurs_carte(p, self.c)
        self.assertEqual((e["hors"], e["egales"], e["total"], e["correlation"], e["z"], e["chevauche"]), (False, self.n // 2, self.n // 2, 1.0, v["z"], []))
        self.assertEqual((e["adresse_x"], e["x"], e["adresse_y"], e["y"]), (self.vrai(self.c["x"]["adresse"]), v["x"], None, None))
        e = damos_bib.essai_place(p, cible, r, self.i, self.place, y=self.vrai(self.c["y"]["adresse"]))
        self.assertEqual(e["y"], v["y"])
        e = damos_bib.essai_place(p, cible, r, self.i, self.place + self.n - 4)             # à cheval sur la carte suivante
        self.assertTrue(e["egales"] < e["total"] // 4 and e["chevauche"] and e["chevauche"][0]["nom"] != self.NOM)
        self.assertEqual(damos_bib.essai_place(p, cible, r, self.i, len(cible) - 2), {"adresse": len(cible) - 2, "hors": True, "total": self.n // 2})
        self.assertTrue(damos_bib.essai_place(p, cible, r, self.i, -5)["hors"])
        for mauvais in (None, "12", True, 1.5):
            with self.assertRaises(damos_bib.ErreurDamos):
                damos_bib.essai_place(p, cible, r, self.i, mauvais)
        self.assertEqual(damos_bib._ressemblance([1, 2, 3, 4], [2, 4, 6, 8]), (0, 1.0))
        self.assertEqual(damos_bib._ressemblance([1, 1, 1], [1, 2, 3]), (1, None))
        self.assertEqual(damos_bib._ressemblance([1, None], [1, 5]), (1, None))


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
        self.u = f"/damos/{self.id}/carte/{self.i}"

    def tearDown(self):
        (self.o.FS_DB, self.o.FS_FILES, self.o.PORTAL_CONFIG_PATH, self.o.DATA_DIR, self.o.CONFIG_PATH, self.o.PROD) = self.saved
        super().tearDown()

    def test_parcours_et_journal(self):
        self.o.equipe.init_db(self.o.FS_DB)
        self.o.equipe.creer(self.o.FS_DB, "damien", "Damien", "admin", "admin-solide-1")
        with self.cl.session_transaction() as s:
            s["tech_id"] = self.o.equipe.creer(self.o.FS_DB, "victor", "Victor", "technicien", "tech-solide-12")
        d = self.cl.get(f"{self.u}/places?cible={self.sha}").get_json()
        self.assertEqual((d["supposee"], d["places"][0]["adresse"]), (self.place, self.place))
        for ecriture in (f"0x{self.place:X}", f"{self.place:x}h", f"{self.place:X}" if any(ch in f"{self.place:X}" for ch in "ABCDEF") else str(self.place)):
            e = self.cl.get(f"{self.u}/essai?cible={self.sha}&adresse={ecriture}").get_json()
            self.assertEqual((e["adresse"], e["egales"]), (self.place, e["total"]), ecriture)
        r = self.cl.post(f"{self.u}/recaler?cible={self.sha}", json={"adresse": f"0x{self.place:X}"})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        d = r.get_json()
        col = damos_bib.COLONNES.index
        self.assertEqual((d["fixee"], d["adresse"], d["ligne"][col("manuel")], d["ligne"][col("statut")], d["detail"]["manuel"], d["bilan"]["introuvable"]),
                         (True, self.place, 1, "identique", 1, 0))
        lignes = self.cl.post(f"/damos/{self.id}/analyser", data={"sha": self.sha, "nom": "client.bin"}, content_type="multipart/form-data").get_json()["lignes"]
        self.assertEqual(lignes[self.i][col("manuel")], 1)                                 # le fichier redéposé retrouve sa carte recalée
        d = self.cl.post(f"{self.u}/recaler?cible={self.sha}", json={}).get_json()
        self.assertEqual((d["fixee"], d["adresse"], d["ligne"][col("manuel")], d["bilan"]["introuvable"]), (False, None, 0, 1))
        j = [x["detail"] for x in self.o.equipe.journal(self.o.FS_DB) if x["action"] == "Damos : carte recalée à la main"]
        self.assertEqual(sorted(j), sorted([f"{self.NOM} · fixée à 0x{self.place:X}", f"{self.NOM} · recalage retiré"]))

    def test_erreurs(self):
        for url in (f"{self.u}/essai?cible={self.sha}", f"{self.u}/essai?cible={self.sha}&adresse=zz", f"{self.u}/essai?adresse=10", f"{self.u}/places",
                    f"/damos/{self.id}/carte/999999/essai?cible={self.sha}&adresse=10", f"/damos/{self.id}/carte/999999/places?cible={self.sha}"):
            self.assertEqual(self.cl.get(url).status_code, 400, url)
        for corps in ({"adresse": "zz"}, {"adresse": len(self.B)}, {"adresse": self.place, "x": "g"}, {"adresse": True}):
            self.assertEqual(self.cl.post(f"{self.u}/recaler?cible={self.sha}", json=corps).status_code, 400, corps)
        self.assertEqual(self.cl.post(f"{self.u}/recaler", json={"adresse": self.place}).status_code, 400)
        self.assertEqual([self.o._adresse_dite(v) for v in ("0x10", "10h", "1F", " 7 362 F0 ", "16", 16, "", None)], [16, 16, 31, 0x7362F0, 16, 16, None, None])
        self.o.PROD = True
        self.o.equipe.init_db(self.o.FS_DB)
        with self.cl.session_transaction() as s:
            s["tech_id"] = self.o.equipe.creer(self.o.FS_DB, "victor", "Victor", "technicien", "tech-solide-12")
        self.assertEqual(self.cl.post(f"{self.u}/recaler?cible={self.sha}", json={"adresse": self.place}).status_code, 403)
        self.assertEqual(self.cl.get(f"{self.u}/places?cible={self.sha}").status_code, 400)

    def test_page(self):
        page = self.cl.get("/").get_data(as_text=True)
        self.assertIn('<option value="manuel">Recalées à la main</option>', page)
        with open(os.path.join(ROOT, "static", "app.js"), encoding="utf-8") as fh:
            js = fh.read()
        for attendu in ("function dmRecalBloc()", "async function dmRecalFixer(retirer)", "/recaler?cible=", "/essai?", "/places?cible=", "manuel: 16", 'id="dm_rc_adr"'):
            self.assertIn(attendu, js)


if __name__ == "__main__":
    unittest.main()
