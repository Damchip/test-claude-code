"""Tests v1.81 — Damos et fileservice : ouvrir le fichier d'une demande dans l'éditeur, livrer le fichier retouché."""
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
import demandes
import fabrique_ols as fab
import passerelle
from test_demandes import _base, _client, _creer

PRET = {"status": "ok", "note": "Checksums justes.", "data": None, "ready": True}
INCONNU = {"status": "inconnu", "note": "Schéma de checksum non reconnu.", "data": None, "ready": False}


class Socle(unittest.TestCase):
    def setUp(self):
        import app as outil
        self.o = outil
        self.tmp = tempfile.TemporaryDirectory()
        t = self.d = self.tmp.name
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
        self.B, _ = fab.deplacer(self.ori, self.blocs, [1, 0, 2, 3, 5, 4])                 # le fichier du client : autre version du logiciel
        self.cid = _client(outil.FS_DB)
        self.did = _creer(outil.FS_DB, outil.FS_FILES, self.cid, fichier_nom="Clio IV.bin", contenu=self.B)
        self.numero = demandes.get(outil.FS_DB, self.did)["numero"]

    def tearDown(self):
        (self.o.FS_DB, self.o.FS_FILES, self.o.PORTAL_CONFIG_PATH, self.o.DATA_DIR, self.o.CONFIG_PATH, self.o.PROD) = self.saved
        self.tmp.cleanup()

    def ouvrir(self):
        d = self.c.post(f"/fs/demandes/{self.did}/damos", json={})
        self.assertEqual(d.status_code, 200, d.get_data(as_text=True)[:300])
        d = d.get_json()
        self.sha = d["cible"]["sha"]
        return d

    def retoucher(self, checksum=PRET):
        a = self.c.post(f"/damos/{self.id}/analyser", data={"sha": self.sha, "nom": "Clio IV.bin"}, content_type="multipart/form-data").get_json()
        i = next(l[0] for l in a["lignes"] if l[3] == "carte" and l[10] == "identique")
        r = self.c.post(f"/damos/{self.id}/carte/{i}/modifier?cible={self.sha}", json={"cellules": [[0, 0, 1.0]]})
        self.assertEqual(r.status_code, 200)
        with mock.patch("matcher.checksum.apply", return_value=checksum):
            self.assertEqual(self.c.post(f"/damos/{self.id}/modifs/preparer?cible={self.sha}", json={}).status_code, 200)
        return a, i

    def livrer(self, **corps):
        with mock.patch.object(self.o, "_fs_prevenir", return_value="Client prévenu par e-mail.") as prevenir:
            r = self.c.post(f"/damos/{self.id}/modifs/livrer?cible={self.sha}", json=corps)
        return r, prevenir


class DemandeVersEditeurTests(Socle):
    def test_ouvrir_la_demande_dans_l_editeur(self):
        d = self.ouvrir()
        self.assertEqual((d["cible"]["nom"], d["demande"]["origine"], d["demande"]["did"], d["demande"]["numero"], d["demande"]["societe"], d["demande"]["fichier_nom"]),
                         ("Clio IV.bin", "fs", self.did, self.numero, "Garage Test", "Clio IV.bin"))
        self.assertTrue(d["demande"]["prestations"])
        self.assertEqual((d["damos"][0]["id"], d["damos"][0]["score"] >= 50), (self.id, True))      # le Damos du calculateur est désigné
        self.assertEqual(damos_bib.lire_cible(self.d, self.sha), self.B)
        a = self.c.post(f"/damos/{self.id}/analyser", data={"sha": self.sha, "nom": "Clio IV.bin"}, content_type="multipart/form-data").get_json()
        self.assertEqual(a["cible"]["demande"]["numero"], self.numero)                     # le fichier analysé rappelle sa demande
        autre = self.c.post(f"/damos/{self.id}/analyser", data={"fichier": (io.BytesIO(self.ori), "ori.bin")}, content_type="multipart/form-data").get_json()
        self.assertIsNone(autre["cible"]["demande"])                                       # un fichier déposé à la main n'en a pas

    def test_erreurs(self):
        self.assertEqual(self.c.post("/fs/demandes/99999/damos", json={}).status_code, 404)
        os.remove(demandes.chemin(self.o.FS_FILES, self.did, "original_Clio IV.bin"))
        self.assertEqual(self.c.post(f"/fs/demandes/{self.did}/damos", json={}).status_code, 404)
        self.o.PROD = True
        self.o.equipe.init_db(self.o.FS_DB)
        with self.c.session_transaction() as s:
            s["tech_id"] = self.o.equipe.creer(self.o.FS_DB, "victor", "Victor", "technicien", "tech-solide-12")
        self.assertEqual(self.c.post(f"/fs/demandes/{self.did}/damos", json={}).status_code, 403)     # Damos non autorisés en ligne
        self.assertEqual(self.c.post(f"/damos/{self.id}/modifs/livrer?cible={'e' * 64}", json={}).status_code, 403)

    def test_lien_garde_avec_le_fichier(self):
        self.ouvrir()
        self.assertEqual(damos_bib.demande_liee(self.d, self.sha)["did"], self.did)
        self.assertIsNone(damos_bib.demande_liee(self.d, "e" * 64))
        self.assertIsNone(damos_bib.demande_liee(self.d, "pas un sha"))
        chemin = os.path.join(self.d, "damos", "cibles", self.sha + ".demande.json")
        with open(chemin, "w", encoding="utf-8") as fh:
            json.dump({"origine": "ailleurs", "did": 3}, fh)
        self.assertIsNone(damos_bib.demande_liee(self.d, self.sha))
        with self.assertRaises(damos_bib.ErreurDamos):
            damos_bib.lier_demande(self.d, "../x", {})
        os.utime(chemin, (1, 1))
        damos_bib.purger_cibles(self.d)                                                    # le lien ne dure pas plus que le fichier : 48 h
        self.assertFalse(os.path.exists(chemin))


class LivrerTests(Socle):
    def test_livrer_dans_la_demande(self):
        self.o.equipe.init_db(self.o.FS_DB)
        self.o.equipe.creer(self.o.FS_DB, "damien", "Damien", "admin", "admin-solide-1")
        with self.c.session_transaction() as s:
            s["tech_id"] = self.o.equipe.creer(self.o.FS_DB, "victor", "Victor", "technicien", "tech-solide-12")
        self.ouvrir()
        _, i = self.retoucher()
        r, prevenir = self.livrer(note="Stage 1 doux")
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True)[:300])
        d = r.get_json()
        self.assertEqual((d["version"], d["nom"], d["mail"], d["demande"], d["checksum"]), (1, "Clio IV_modifie.bin", "Client prévenu par e-mail.", f"{self.numero} · Garage Test", "ok"))
        self.assertEqual((prevenir.call_count, prevenir.call_args.args[1]), (1, "fichier_pret"))
        liv = demandes.livrables(self.o.FS_DB, self.did)
        self.assertEqual([(l["version"], l["nom"], l["note"]) for l in liv], [(1, "Clio IV_modifie.bin", "Stage 1 doux")])
        with open(demandes.chemin(self.o.FS_FILES, self.did, liv[0]["fichier"]), "rb") as fh:
            livre = fh.read()
        differents = [k for k, (u, v) in enumerate(zip(self.B, livre)) if u != v]
        self.assertEqual((len(livre), len(differents) <= 2, len(differents) >= 1), (len(self.B), True, True))     # le fichier du client, la cellule retouchée en plus
        self.assertEqual(demandes.get(self.o.FS_DB, self.did)["statut"], "pret")
        j = next(x for x in self.o.equipe.journal(self.o.FS_DB) if x["action"] == "Livraison (éditeur Damos)")
        self.assertEqual((j["technicien"], j["cible"], j["detail"]), ("Victor", f"{self.numero} · Garage Test", "v1 · 1 cellule(s) · 1 carte(s) · checksum ok"))
        r, _ = self.livrer()                                                               # une seconde livraison : version 2
        self.assertEqual(r.get_json()["version"], 2)

    def test_checksums_non_corriges_confirmation_et_note(self):
        self.ouvrir()
        self.retoucher(INCONNU)
        r, prevenir = self.livrer(note="E85")
        self.assertEqual((r.status_code, prevenir.call_count, demandes.livrables(self.o.FS_DB, self.did)), (409, 0, []))
        self.assertEqual(len(r.get_json()["a_confirmer"]), 1)
        self.assertIn("checksums ne sont pas corrigés", r.get_json()["a_confirmer"][0])
        r, prevenir = self.livrer(note="E85", confirme=True)
        self.assertEqual((r.status_code, prevenir.call_count), (200, 1))
        self.assertEqual([l["note"] for l in demandes.livrables(self.o.FS_DB, self.did)], ["E85 — Checksums à corriger à l'écriture."])
        r, _ = self.livrer(confirme=True)
        self.assertEqual(max(demandes.livrables(self.o.FS_DB, self.did), key=lambda l: l["version"])["note"], "Checksums à corriger à l'écriture.")

    def test_alerte_du_controle_a_confirmer(self):
        self.ouvrir()
        self.retoucher()
        alerte = {"alertes": 1, "attentions": 0, "points": [{"niveau": "alerte", "titre": "Axes", "detail": "Axe qui n'est plus croissant : X de CARTE."}]}
        with mock.patch.object(damos_bib, "controler", return_value=alerte):
            r, prevenir = self.livrer()
            self.assertEqual((r.status_code, prevenir.call_count, r.get_json()["a_confirmer"]), (409, 0, ["Le contrôle avant envoi relève Axes : Axe qui n'est plus croissant : X de CARTE."]))
            r, prevenir = self.livrer(confirme=True)
            self.assertEqual((r.status_code, prevenir.call_count, r.get_json()["alertes"]), (200, 1, 1))

    def test_refus(self):
        self.ouvrir()
        r, _ = self.livrer()
        self.assertEqual((r.status_code, "Prépare d'abord" in r.get_json()["error"]), (400, True))          # rien de préparé
        _, i = self.retoucher()
        self.c.post(f"/damos/{self.id}/carte/{i}/modifier?cible={self.sha}", json={"cellules": [[0, 1, 2.0]]})
        r, _ = self.livrer()
        self.assertEqual(r.status_code, 400)                                               # une retouche depuis la préparation
        # un fichier déposé à la main n'a pas de demande
        sha = self.c.post(f"/damos/{self.id}/analyser", data={"fichier": (io.BytesIO(self.ori), "ori.bin")}, content_type="multipart/form-data").get_json()["cible"]["sha"]
        r = self.c.post(f"/damos/{self.id}/modifs/livrer?cible={sha}", json={})
        self.assertEqual((r.status_code, "ne vient pas d'une demande" in r.get_json()["error"]), (400, True))
        # demande refusée entre-temps
        with mock.patch("matcher.checksum.apply", return_value=PRET):
            self.c.post(f"/damos/{self.id}/modifs/preparer?cible={self.sha}", json={})
        demandes.refuser(self.o.FS_DB, self.did, "Fichier illisible")
        r, prevenir = self.livrer()
        self.assertEqual((r.status_code, prevenir.call_count, demandes.livrables(self.o.FS_DB, self.did)), (400, 0, []))

    def test_nom_du_fichier_rendu(self):
        self.assertEqual([self.o._nom_modifie(n) for n in ("client.bin", "C:\\dossier\\Clio IV.ori", "sans_extension", "", "a.b.hex", "x.tropdelettres")],
                         ["client_modifie.bin", "Clio IV_modifie.ori", "sans_extension_modifie.bin", "fichier_modifie.bin", "a.b_modifie.hex", "x_modifie.bin"])


class DemandeEnLigneTests(Socle):
    """Sur le PC de l'atelier : la demande est sur l'outil en ligne, vue par la passerelle."""
    def setUp(self):
        super().setUp()
        d = demandes.get(self.o.FS_DB, self.did)
        self.client = mock.Mock()
        self.client.demande.return_value = passerelle.demande_publique(d)
        self.client.original.return_value = self.B
        self.client.livrer.return_value = {"ok": True, "version": 3, "mail": "Client prévenu."}
        self.patch = mock.patch.object(self.o, "_enligne_client", return_value=self.client)
        self.patch.start()

    def tearDown(self):
        self.patch.stop()
        super().tearDown()

    def test_parcours(self):
        d = self.c.post(f"/enligne/demandes/{self.did}/damos", json={}).get_json()
        self.sha = d["cible"]["sha"]
        self.assertEqual((d["demande"]["origine"], d["demande"]["numero"], d["damos"][0]["id"]), ("enligne", self.numero, self.id))
        self.retoucher(INCONNU)
        r = self.c.post(f"/damos/{self.id}/modifs/livrer?cible={self.sha}", json={"note": "E85", "confirme": True})
        self.assertEqual((r.status_code, r.get_json()["version"], r.get_json()["mail"]), (200, 3, "Client prévenu."))
        args = self.client.livrer.call_args.args
        self.assertEqual((args[0], args[1], len(args[2]), args[3]), (self.did, "Clio IV_modifie.bin", len(self.B), "E85 — Checksums à corriger à l'écriture."))
        self.assertEqual(demandes.livrables(self.o.FS_DB, self.did), [])                   # rien n'est écrit dans les demandes de ce poste

    def test_passerelle_en_panne(self):
        self.client.original.side_effect = passerelle.ErreurPasserelle("Outil en ligne injoignable.")
        r = self.c.post(f"/enligne/demandes/{self.did}/damos", json={})
        self.assertEqual((r.status_code, r.get_json()["error"]), (400, "Outil en ligne injoignable."))
        self.client.original.side_effect = None
        self.sha = self.c.post(f"/enligne/demandes/{self.did}/damos", json={}).get_json()["cible"]["sha"]
        self.retoucher()
        self.client.livrer.side_effect = passerelle.ErreurPasserelle("Envoi refusé.")
        r = self.c.post(f"/damos/{self.id}/modifs/livrer?cible={self.sha}", json={})
        self.assertEqual((r.status_code, r.get_json()["error"]), (400, "Envoi refusé."))


class PageTests(Socle):
    def test_page(self):
        with open(os.path.join(ROOT, "static", "app.js"), encoding="utf-8") as fh:
            js = fh.read()
        for attendu in ("async function dmDepuisDemande(d)", "async function dmLivrer(confirme)", 'data-fsact="damos"', 'data-elact="damos"', "/modifs/livrer?cible=",
                        'id="dm_livrer"', "if (jeton !== DM.jeton) return;"):
            self.assertIn(attendu, js)


if __name__ == "__main__":
    unittest.main()
