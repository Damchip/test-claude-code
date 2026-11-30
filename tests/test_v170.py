"""Tests v1.70 — mot de passe d'un client fixé par un administrateur depuis l'outil atelier."""
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(__file__))

import comptes
import demandes
import equipe
import traductions
from test_demandes import _base, _client

ANCIEN = "motdepasse-solide"          # celui posé par _client
NOUVEAU = "Nouveau-Passe-2026"


class DefinirMdpTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = _base(self.tmp.name)
        self.cid = _client(self.db)

    def tearDown(self):
        self.tmp.cleanup()

    def test_titulaire(self):
        qui = comptes.definir_mdp(self.db, self.cid, NOUVEAU)
        self.assertEqual(qui["email"], "jean@garage.fr")
        self.assertIsNone(comptes.authentifier_compte(self.db, "jean@garage.fr", ANCIEN))
        c, u = comptes.authentifier_compte(self.db, "jean@garage.fr", NOUVEAU)
        self.assertEqual((c["id"], u), (self.cid, None))
        self.assertNotIn(NOUVEAU, comptes.get_client(self.db, self.cid)["mdp_hash"])       # jamais en clair
        # le client peut ensuite le changer lui-même
        comptes.changer_mdp(self.db, self.cid, NOUVEAU, "encore-un-autre-passe")

    def test_regles_et_comptes_inconnus(self):
        with self.assertRaises(comptes.ErreurCompte):
            comptes.definir_mdp(self.db, self.cid, "court")
        with self.assertRaises(comptes.ErreurCompte):
            comptes.definir_mdp(self.db, self.cid, "x" * 201)
        with self.assertRaises(comptes.ErreurCompte):
            comptes.definir_mdp(self.db, 999, NOUVEAU)
        self.assertIsNotNone(comptes.authentifier_compte(self.db, "jean@garage.fr", ANCIEN))  # rien n'a changé

    def test_liens_de_reinitialisation_annules(self):
        jeton = comptes.creer_jeton(self.db, self.cid)
        self.assertTrue(comptes.jeton_valide(self.db, jeton))
        comptes.definir_mdp(self.db, self.cid, NOUVEAU)
        self.assertFalse(comptes.jeton_valide(self.db, jeton))
        with self.assertRaises(comptes.ErreurCompte):
            comptes.reinitialiser_mdp(self.db, jeton, "passe-du-lien-oublie")
        self.assertIsNotNone(comptes.authentifier_compte(self.db, "jean@garage.fr", NOUVEAU))

    def test_utilisateur_rattache(self):
        uid = comptes.creer_utilisateur(self.db, self.cid, nom="Léa", email="lea@garage.fr", mdp="passe-de-lea-123")
        jeton_titulaire = comptes.creer_jeton(self.db, self.cid)
        qui = comptes.definir_mdp(self.db, self.cid, NOUVEAU, utilisateur_id=uid)
        self.assertEqual((qui["email"], qui["nom"]), ("lea@garage.fr", "Léa"))
        self.assertIsNone(comptes.authentifier_compte(self.db, "lea@garage.fr", "passe-de-lea-123"))
        c, u = comptes.authentifier_compte(self.db, "lea@garage.fr", NOUVEAU)
        self.assertEqual((c["id"], u["id"]), (self.cid, uid))
        self.assertIsNotNone(comptes.authentifier_compte(self.db, "jean@garage.fr", ANCIEN))  # le titulaire garde le sien
        self.assertTrue(comptes.jeton_valide(self.db, jeton_titulaire))                         # et son lien en cours
        # un utilisateur d'un autre compte ne se modifie pas par ce compte-ci
        autre = _client(self.db, email="paul@autre.fr")
        with self.assertRaises(comptes.ErreurCompte):
            comptes.definir_mdp(self.db, autre, NOUVEAU, utilisateur_id=uid)

    def test_compte_supprime(self):
        files = os.path.join(self.tmp.name, "fichiers")
        demandes.anonymiser_client(self.db, files, self.cid)
        with self.assertRaises(comptes.ErreurCompte):
            comptes.definir_mdp(self.db, self.cid, NOUVEAU)


class RouteTests(unittest.TestCase):
    def setUp(self):
        import app as outil
        self.o = outil
        self.tmp = tempfile.TemporaryDirectory()
        t = self.tmp.name
        self.saved = (outil.FS_DB, outil.FS_FILES, outil.PORTAL_CONFIG_PATH, outil.DATA_DIR, outil.CONFIG_PATH, outil.PROD)
        outil.FS_DB, outil.FS_FILES = _base(t), os.path.join(t, "fichiers")
        outil.PORTAL_CONFIG_PATH, outil.DATA_DIR = os.path.join(t, "c.json"), t
        outil.CONFIG_PATH = os.path.join(t, "config.json")
        with open(outil.CONFIG_PATH, "w", encoding="utf-8") as fh:
            json.dump({"secret_key": "x"}, fh)
        outil.PROD = False
        outil._fs_init()
        equipe.init_db(outil.FS_DB)
        self.admin = equipe.creer(outil.FS_DB, "damien", "Damien", "admin", "admin-solide-1")
        self.tech = equipe.creer(outil.FS_DB, "victor", "Victor", "technicien", "tech-solide-12")
        self.cid = _client(outil.FS_DB)
        self.c = outil.app.test_client()

    def tearDown(self):
        (self.o.FS_DB, self.o.FS_FILES, self.o.PORTAL_CONFIG_PATH, self.o.DATA_DIR, self.o.CONFIG_PATH, self.o.PROD) = self.saved
        self.tmp.cleanup()

    def _session(self, tech_id):
        with self.c.session_transaction() as s:
            s["tech_id"] = tech_id

    def _smtp(self):
        with open(self.o.PORTAL_CONFIG_PATH, "w", encoding="utf-8") as fh:
            json.dump({"smtp": {"host": "mail.exemple.fr", "user": "u", "password": "p"}, "shop_name": "E85-FRANCE"}, fh)

    def test_administrateur(self):
        self._session(self.admin)
        envois = []
        with mock.patch("mailer.envoyer", lambda *a, **k: envois.append(a) or (True, "")):
            r = self.c.post("/clients/mdp", json={"id": self.cid, "mdp": NOUVEAU})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        d = r.get_json()
        self.assertEqual((d["email"], d["prevenu"]), ("jean@garage.fr", False))        # e-mails non réglés : personne n'est prévenu
        self.assertEqual(envois, [])
        self.assertNotIn(NOUVEAU, r.get_data(as_text=True))                             # la réponse ne renvoie pas le mot de passe
        self.assertIsNotNone(comptes.authentifier_compte(self.o.FS_DB, "jean@garage.fr", NOUVEAU))
        j = equipe.journal(self.o.FS_DB)[0]
        self.assertEqual((j["technicien"], j["action"], j["cible"], j["detail"]),
                         ("Damien", "Mot de passe client modifié", "Garage Test", "jean@garage.fr"))
        self.assertNotIn(NOUVEAU, json.dumps(equipe.journal(self.o.FS_DB), ensure_ascii=False))

    def test_la_personne_est_prevenue_sans_le_mot_de_passe(self):
        self._session(self.admin)
        self._smtp()
        envois = []
        with mock.patch("mailer.envoyer", lambda smtp, a, sujet, texte, **k: envois.append((a, sujet, texte)) or (True, "")):
            d = self.c.post("/clients/mdp", json={"id": self.cid, "mdp": NOUVEAU}).get_json()
        self.assertTrue(d["prevenu"])
        self.assertEqual(len(envois), 1)
        a, sujet, texte = envois[0]
        self.assertEqual(a, "jean@garage.fr")
        self.assertIn("mot de passe a été modifié", sujet)
        self.assertIn("jean@garage.fr", texte)
        self.assertNotIn(NOUVEAU, sujet + texte)
        self.assertNotIn("{", sujet + texte)                                           # aucun champ oublié dans le gabarit
        for langue in traductions.LANGUES:
            self.assertNotIn("{", "".join(traductions.mail("mdp_modifie", langue, atelier="A", email="e@x.fr")))

    def test_utilisateur_rattache_et_liste(self):
        self._session(self.admin)
        uid = comptes.creer_utilisateur(self.o.FS_DB, self.cid, nom="Léa", email="lea@garage.fr", mdp="passe-de-lea-123")
        lst = self.c.get("/clients").get_json()["clients"]
        self.assertEqual([u["id"] for u in lst[0]["utilisateurs"]], [uid])              # l'interface en a besoin pour choisir
        d = self.c.post("/clients/mdp", json={"id": self.cid, "mdp": NOUVEAU, "utilisateur_id": uid}).get_json()
        self.assertEqual(d["email"], "lea@garage.fr")
        self.assertIsNotNone(comptes.authentifier_compte(self.o.FS_DB, "lea@garage.fr", NOUVEAU))
        self.assertIsNotNone(comptes.authentifier_compte(self.o.FS_DB, "jean@garage.fr", ANCIEN))
        self.assertEqual(equipe.journal(self.o.FS_DB)[0]["detail"], "lea@garage.fr")

    def test_refus(self):
        self._session(self.admin)
        self.assertEqual(self.c.post("/clients/mdp", json={"id": self.cid, "mdp": "court"}).status_code, 400)
        self.assertEqual(self.c.post("/clients/mdp", json={"id": 999, "mdp": NOUVEAU}).status_code, 404)
        self.assertEqual(self.c.post("/clients/mdp", json={"id": "abc", "mdp": NOUVEAU}).status_code, 404)
        self.assertEqual(self.c.post("/clients/mdp", json={"id": self.cid, "mdp": NOUVEAU, "utilisateur_id": 42}).status_code, 404)
        self.assertEqual(self.c.post("/clients/mdp", json={"id": self.cid}).status_code, 400)
        self.assertIsNotNone(comptes.authentifier_compte(self.o.FS_DB, "jean@garage.fr", ANCIEN))
        self.assertFalse(any(j["action"] == "Mot de passe client modifié" for j in equipe.journal(self.o.FS_DB)))

    def test_reserve_aux_administrateurs(self):
        self._session(self.tech)
        r = self.c.post("/clients/mdp", json={"id": self.cid, "mdp": NOUVEAU})
        self.assertEqual(r.status_code, 403)
        self.assertIsNotNone(comptes.authentifier_compte(self.o.FS_DB, "jean@garage.fr", ANCIEN))
        with self.c.session_transaction() as s:
            s.clear()
        self.assertIn(self.c.post("/clients/mdp", json={"id": self.cid, "mdp": NOUVEAU}).status_code, (401, 403))
        self.assertIsNotNone(comptes.authentifier_compte(self.o.FS_DB, "jean@garage.fr", ANCIEN))

    def test_interface(self):
        with open(os.path.join(ROOT, "static", "app.js"), encoding="utf-8") as fh:
            js = fh.read()
        self.assertIn('postJSON("/clients/mdp"', js)
        self.assertIn("data-cmdp=", js)
        self.assertIn("crypto.getRandomValues", js)                                    # pas de Math.random pour un mot de passe


if __name__ == "__main__":
    unittest.main()
