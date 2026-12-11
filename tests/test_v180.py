"""Tests v1.80 — contrôle avant envoi : axes, butées, écarts forts, octets hors des cartes, checksums, résumé."""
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

INCONNU = {"status": "inconnu", "note": "Schéma de checksum non reconnu.", "data": None, "ready": False}


class Socle(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.d = self.tmp.name
        damos_bib._projets.clear()
        damos_bib._cibles.clear()
        self.ori, cartes, self.blocs = fab.calibration()
        self.cartes = [dict(c) for c in cartes]
        k = next(i for i, c in enumerate(self.cartes) if c["nom"] == "CARTE_1_0")
        c = self.cartes[k]
        # la même table sous un autre nom, et une carte qui n'en couvre que la première ligne
        self.cartes.append(dict(c, nom="CARTE_1_0_BIS", desc="La même table, autre nom"))
        self.cartes.append({"nom": "LIGNE_1_0", "desc": "Première ligne de CARTE_1_0", "type": "courbe", "cols": c["cols"], "taille": 2,
                            "signe": True, "unite": "deg", "facteur": 0.03125, "decimales": 2, "dossier": 11, "adresse": c["adresse"]})
        self.id = damos_bib.importer(self.d, "p.ols", fab.projet(self.cartes, self.ori))["id"]
        self.p = damos_bib.charger(self.d, self.id)
        B, self.dec = fab.deplacer(self.ori, self.blocs, [2, 0, 1, 5, 3, 4])
        self.B = bytes(B)
        self.vrai = lambda a: a + fab.decalage_de(self.blocs, self.dec, a)
        self.sha = damos_bib.deposer_cible(self.d, self.B)
        self.r = damos_bib.analyser(self.d, self.id, self.sha)[2]
        self.ix = lambda nom: next(k for k, c in enumerate(self.p["cartes"]) if c["nom"] == nom)
        # une carte aux valeurs nettement positives, loin de CARTE_1_0
        self.i = next(k for k, c in enumerate(self.p["cartes"]) if c["type"] == "carte" and "1_0" not in c["nom"]
                      and min(struct.unpack_from(f">{c['cols'] * c['rows']}h", self.ori, c["adresse"])) > 200)
        self.nom = self.p["cartes"][self.i]["nom"]
        self.z = damos_bib.detail(self.p, self.i, self.B, self.r)["valeurs"]["z_cible"]

    def tearDown(self):
        self.tmp.cleanup()

    def controle(self, *args):
        return damos_bib.controler(self.d, self.id, self.sha, *args)

    @staticmethod
    def points(d):
        return {x["titre"]: x for x in d["points"]}


class RetouchesTests(Socle):
    def test_rien_a_envoyer(self):
        d = self.controle()
        self.assertEqual(([x["titre"] for x in d["points"]], d["points"][0]["niveau"], d["alertes"], d["attentions"], d["cartes"], d["source"]),
                         (["Retouches"], "attention", 0, 1, [], "retouches"))

    def test_retouches_sages(self):
        damos_bib.modifier(self.d, self.id, self.sha, self.i, [[0, 0, self.z[0][0] + 1.0], [0, 1, self.z[0][1] * 1.1]])
        d = self.controle(None, "client.bin")
        pts = self.points(d)
        self.assertEqual({t: x["niveau"] for t, x in pts.items()},
                         {"Retouches": "ok", "Axes": "ok", "Valeurs à la limite": "ok", "Écarts forts": "ok", "Octets hors des cartes": "ok", "Checksums": "attention"})
        self.assertIn("pas encore préparé", pts["Checksums"]["detail"])
        self.assertEqual((pts["Retouches"]["detail"][:24], d["alertes"], d["attentions"], d["checksum"], d["prepare"]), ("2 cellules dans 1 carte ", 0, 1, None, False))
        c = d["cartes"][0]
        self.assertEqual((c["i"], c["nom"], c["cellules"], c["a_la_limite"], c["signe"], c["forts"], c["position"], c["partage"]), (self.i, self.nom, 2, 0, 0, 0, "", []))
        attendus = sorted([1.0, self.z[0][1] * 0.1])
        self.assertAlmostEqual(c["ecart_min"], attendus[0], delta=0.02)
        self.assertAlmostEqual(c["ecart_max"], attendus[1], delta=0.02)
        pct = sorted([100 / self.z[0][0], 10.0])
        self.assertAlmostEqual(c["pct_min"], pct[0], delta=0.5)
        self.assertAlmostEqual(c["pct_max"], pct[1], delta=0.5)
        self.assertEqual(c["apres_max"], max(v for ligne in damos_bib.detail(self.p, self.i, self.B, self.r, damos_bib.lire_modifs(self.d, self.id, self.sha))["valeurs"]["z_cible"] for v in ligne))
        for attendu in ("retouches de « client.bin »", "Damos : ", "1 point à regarder.", "[À regarder] Checksums", "[Sans remarque] Axes", "Cartes retouchées :", f"  {self.nom} — 2/"):
            self.assertIn(attendu, d["resume"])
        json.dumps(d, allow_nan=False)

    def test_butee_ecart_fort_et_signe(self):
        damos_bib.modifier(self.d, self.id, self.sha, self.i, [[0, 0, 5000.0], [0, 1, self.z[0][1] * 2.5], [0, 2, -self.z[0][2]], [1, 0, self.z[1][0] * 1.4]])
        d = self.controle()
        pts, c = self.points(d), d["cartes"][0]
        self.assertEqual((c["a_la_limite"], c["forts"], c["signe"], c["cellules"]), (1, 3, 1, 4))      # butée haute, ×2,5, changement de signe (deux « forts » de plus)
        self.assertEqual([pts[t]["niveau"] for t in ("Valeurs à la limite", "Écarts forts", "Changement de signe")], ["attention"] * 3)
        self.assertIn(self.nom, pts["Valeurs à la limite"]["detail"])
        self.assertEqual((d["alertes"], d["attentions"]), (0, 4))
        self.assertIn("4 points à regarder.", d["resume"])

    def test_meme_table_sous_un_autre_nom_et_carte_qui_chevauche(self):
        i = self.ix("CARTE_1_0")
        z = damos_bib.detail(self.p, i, self.B, self.r)["valeurs"]["z_cible"]
        damos_bib.modifier(self.d, self.id, self.sha, i, [[1, 0, z[1][0] + 1.0]])           # deuxième ligne : hors de LIGNE_1_0
        d = self.controle()
        self.assertEqual(sorted((c["nom"], c["partage"]) for c in d["cartes"]), [("CARTE_1_0", []), ("CARTE_1_0_BIS", [])])
        self.assertNotIn("Cartes qui se chevauchent", self.points(d))
        damos_bib.modifier(self.d, self.id, self.sha, i, [[0, 0, z[0][0] + 1.0]])           # première ligne : LIGNE_1_0 change aussi
        d = self.controle()
        partage = {c["nom"]: c["partage"] for c in d["cartes"]}
        self.assertEqual((partage["CARTE_1_0"], partage["LIGNE_1_0"]), (["LIGNE_1_0"], ["CARTE_1_0", "CARTE_1_0_BIS"]))
        self.assertEqual(self.points(d)["Cartes qui se chevauchent"]["niveau"], "attention")

    def test_position_non_prouvee(self):
        r = [dict(x) for x in self.r]
        r[self.i] = dict(r[self.i], statut=damos.DEDUITE)
        with mock.patch.object(damos_bib, "_rechercher", return_value=(self.p, self.B, r)):
            damos_bib.modifier(self.d, self.id, self.sha, self.i, [[0, 0, self.z[0][0] + 1.0]], confirme=True)
            d = self.controle()
        self.assertEqual((d["cartes"][0]["position"], self.points(d)["Positions non prouvées"]["niveau"]), ("deduite", "attention"))
        self.assertIn(f"{self.nom} (position déduite)", self.points(d)["Positions non prouvées"]["detail"])

    def test_checksums_apres_preparation(self):
        damos_bib.modifier(self.d, self.id, self.sha, self.i, [[0, 0, self.z[0][0] + 1.0]])

        def corrige(data, plateforme=""):
            b = bytearray(data)
            b[-2], b[-1] = b[-2] ^ 0x55, b[-1] ^ 0xAA
            return {"status": "corrige", "note": "Somme additive recalculée.", "data": bytes(b), "ready": True, "blocks_corrected": 1}
        with mock.patch("matcher.checksum.apply", side_effect=corrige):
            damos_bib.preparer_fichier(self.d, self.id, self.sha)
        self.assertEqual((damos_bib.preparation(self.d, self.id, self.sha)["octets_checksum"], damos_bib.preparation(self.d, self.id, self.sha)["checksum"]["pret"]), (2, True))
        d = self.controle()
        p = self.points(d)["Checksums"]
        self.assertEqual((p["niveau"], p["detail"], d["octets"]["checksum"], d["prepare"], d["alertes"], d["attentions"]),
                         ("ok", "2 octets de checksum corrigés à la préparation. Somme additive recalculée.", 2, True, 0, 0))
        self.assertIn("Rien à signaler.", d["resume"])
        damos_bib.modifier(self.d, self.id, self.sha, self.i, [[0, 1, self.z[0][1] + 1.0]])    # une retouche de plus : la préparation n'est plus à jour
        self.assertIsNone(damos_bib.preparation(self.d, self.id, self.sha))
        self.assertEqual(self.points(self.controle())["Checksums"]["niveau"], "attention")
        with mock.patch("matcher.checksum.apply", return_value=INCONNU):
            damos_bib.preparer_fichier(self.d, self.id, self.sha)
        p = self.points(self.controle())["Checksums"]
        self.assertEqual((p["niveau"], p["detail"]), ("attention", "Schéma de checksum non reconnu."))
        damos_bib.supprimer(self.d, self.id)
        self.assertEqual([f for f in os.listdir(os.path.join(self.d, "damos", "cibles")) if self.id in f], [])


class FichierVenuDAilleursTests(Socle):
    def setUp(self):
        super().setUp()
        self.c = self.p["cartes"][self.i]
        self.a = self.r[self.i]["adresse"]

    def mod(self, *changements):
        m = bytearray(self.B)
        for adresse, valeur in changements:
            struct.pack_into(">h" if valeur < 0 else ">H", m, adresse, valeur)
        return damos_bib.deposer_cible(self.d, bytes(m))

    def test_axes_et_octets_hors_des_cartes(self):
        ax = self.r[self.i]["x"]["adresse"]
        x = struct.unpack_from(f">{self.c['cols']}H", self.B, ax)
        brut = struct.unpack_from(">h", self.B, self.a)[0]
        with mock.patch("matcher.checksum.apply", return_value=dict(INCONNU, status="ok", note="Checksums justes.")):
            # un point d'axe déplacé, l'axe reste croissant ; une cellule ; un octet dans une zone que le Damos ne décrit pas
            d = self.controle(self.mod((ax + 2, x[1] + 1), (self.a, brut + 16), (0x100, 0x1234)), "ori.bin", "mod.bin")
            pts = self.points(d)
            self.assertEqual((d["source"], pts["Axes"]["niveau"], pts["Axes"]["detail"]), ("autre", "attention", f"1 axe modifié, toujours dans l'ordre : X de {self.nom}."))
            self.assertEqual((pts["Octets hors des cartes"]["niveau"], d["octets"]["hors_cartes"], [0x100, 0x102] in d["octets"]["plages_hors"]), ("attention", 2, True))       # l'octet de l'axe a son propre point de contrôle
            self.assertIn("0x100", pts["Octets hors des cartes"]["detail"])
            self.assertEqual((pts["Checksums"]["niveau"], [c["nom"] for c in d["cartes"]], d["alertes"]), ("ok", [self.nom], 0))
            self.assertIn("« mod.bin » comparé à « ori.bin »", d["resume"])
            # l'axe n'est plus croissant : alerte
            d = self.controle(self.mod((ax + 2, x[2] + 5), (self.a, brut + 16)))
            pts = self.points(d)
            self.assertEqual((pts["Axes"]["niveau"], d["alertes"], d["axes"][0]["croissant_avant"], d["axes"][0]["croissant_apres"]), ("alerte", 1, True, False))
            self.assertIn("[ALERTE] Axes : Axe qui n'est plus croissant : X de " + self.nom, d["resume"])
            self.assertLess(d["resume"].index("[ALERTE]"), d["resume"].index("[Sans remarque]"))

    def test_checksums_du_fichier(self):
        brut = struct.unpack_from(">h", self.B, self.a)[0]
        sha = self.mod((self.a, brut + 16))
        for rendu, niveau, statut in ((dict(INCONNU, status="corrige", blocks_corrected=2, ready=True), "alerte", "faux"), (INCONNU, "attention", "inconnu"),
                                      (dict(INCONNU, status="non_applicable", note="Signature RSA."), "attention", "non_applicable")):
            with mock.patch("matcher.checksum.apply", return_value=rendu):
                d = self.controle(sha)
            self.assertEqual((self.points(d)["Checksums"]["niveau"], d["checksum"]["statut"], d["checksum"]["pret"]), (niveau, statut, False))
        self.assertIn("2 bloc(s)", self.points(d := self._avec(sha, dict(INCONNU, status="corrige", blocks_corrected=2)))["Checksums"]["detail"])
        with mock.patch("matcher.checksum.apply", side_effect=RuntimeError("panne")):
            d = self.controle(sha)
        self.assertEqual((self.points(d)["Checksums"]["niveau"], "panne" in d["checksum"]["note"]), ("attention", True))

    def _avec(self, sha, rendu):
        with mock.patch("matcher.checksum.apply", return_value=rendu):
            return self.controle(sha)

    def test_refus(self):
        autre, _ = fab.deplacer(self.ori, self.blocs, [5, 4, 3, 2, 1, 0])
        with mock.patch("matcher.checksum.apply", return_value=INCONNU):
            for sha in (damos_bib.deposer_cible(self.d, autre), damos_bib.deposer_cible(self.d, self.B[:-16])):
                with self.assertRaises(damos_bib.ErreurDamos) as e:
                    self.controle(sha)
                self.assertIn("découpage", str(e.exception))
            with self.assertRaises(damos_bib.ErreurDamos):
                self.controle("e" * 64)
        with self.assertRaises(damos_bib.ErreurDamos):
            damos_bib.controler(self.d, self.id, "e" * 64)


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

    def test_parcours_et_journal(self):
        self.o.equipe.init_db(self.o.FS_DB)
        self.o.equipe.creer(self.o.FS_DB, "damien", "Damien", "admin", "admin-solide-1")
        with self.cl.session_transaction() as s:
            s["tech_id"] = self.o.equipe.creer(self.o.FS_DB, "victor", "Victor", "technicien", "tech-solide-12")
        self.cl.post(f"/damos/{self.id}/carte/{self.i}/modifier?cible={self.sha}", json={"cellules": [[0, 0, 5000.0]]})
        r = self.cl.post(f"/damos/{self.id}/controle?cible={self.sha}", json={"nom": "C:\\\\clients\\\\client.bin"}, headers={"Accept-Encoding": "gzip"})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True)[:300])
        d = r.get_json()
        self.assertEqual((d["source"], d["cartes"][0]["a_la_limite"], d["alertes"], d["attentions"]), ("retouches", 1, 0, 3))
        self.assertIn("retouches de « client.bin »", d["resume"])
        m = bytearray(self.B)
        m[self.r[self.i]["adresse"] + 1] ^= 4
        autre = self.cl.post(f"/damos/{self.id}/comparer?cible={self.sha}", data={"fichier": (io.BytesIO(bytes(m)), "mod.bin")}, content_type="multipart/form-data").get_json()["autre"]["sha"]
        with mock.patch("matcher.checksum.apply", return_value=dict(INCONNU, status="corrige", blocks_corrected=1)):
            d = self.cl.post(f"/damos/{self.id}/controle?cible={self.sha}&autre={autre}", json={"nom": "client.bin", "nom_autre": "mod.bin"}).get_json()
        self.assertEqual((d["source"], d["alertes"], d["checksum"]["statut"]), ("autre", 1, "faux"))
        j = [x["detail"] for x in self.o.equipe.journal(self.o.FS_DB) if x["action"] == "Damos : contrôle avant envoi"]
        self.assertEqual(sorted(j), sorted(["1 carte(s) · 0 alerte(s) · 3 point(s) à regarder", "1 carte(s) · 1 alerte(s) · 0 point(s) à regarder · fichier comparé"]))

    def test_erreurs(self):
        self.assertEqual(self.cl.post(f"/damos/{self.id}/controle", json={}).status_code, 400)
        self.assertEqual(self.cl.post(f"/damos/{self.id}/controle?cible={self.sha}&autre={'e' * 64}", json={}).status_code, 400)
        self.assertEqual(self.cl.post(f"/damos/zzzz/controle?cible={self.sha}", json={}).status_code, 400)
        self.o.PROD = True
        self.o.equipe.init_db(self.o.FS_DB)
        with self.cl.session_transaction() as s:
            s["tech_id"] = self.o.equipe.creer(self.o.FS_DB, "victor", "Victor", "technicien", "tech-solide-12")
        self.assertEqual(self.cl.post(f"/damos/{self.id}/controle?cible={self.sha}", json={}).status_code, 403)

    def test_page(self):
        page = self.cl.get("/").get_data(as_text=True)
        for attendu in ('id="dm_controle"', 'id="dm_ctl_autre"'):
            self.assertIn(attendu, page)
        with open(os.path.join(ROOT, "static", "app.js"), encoding="utf-8") as fh:
            js = fh.read()
        for attendu in ("async function dmControler(autre)", "function dmControleAfficher()", 'id="dm_controler"', "/controle?cible=", 'id="dm_ctl_txt"'):
            self.assertIn(attendu, js)


if __name__ == "__main__":
    unittest.main()
