"""Tests v1.69.1 — remise en état de l'installation en ligne : fichiers temporaires de la passerelle,
tâches planifiées arrêtées, PC atelier silencieux, adresse publique qui n'affiche pas l'espace client."""
import datetime as dt
import io
import json
import os
import sqlite3
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
from unittest import mock

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(__file__))

import outils_prod
import passerelle
import sante
import taches
from matcher import db as mdb
from test_demandes import _base, _client
from test_v155 import bibliotheque


def _journaux(dossier):
    return sorted(f for f in os.listdir(dossier) if f.endswith(("-wal", "-shm")))


class JournauxSqliteTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()

    def tearDown(self):
        self.tmp.cleanup()

    def _base_wal(self, nom):
        """Une base telle que le PC l'envoie : copie d'une base en mode WAL (l'en-tête garde ce mode)."""
        src = os.path.join(self.tmp.name, "pc.db")
        mdb.init_db(src)
        mdb.add_solution(src, vehicle_label="Clio", solution_type="E85")
        dest = os.path.join(self.tmp.name, nom)
        passerelle.instantane_base(src, dest)
        for s in ("-wal", "-shm"):          # ceux de la base du PC ne nous intéressent pas
            if os.path.exists(src + s):
                os.remove(src + s)
        return dest

    def test_controle_d_une_base_sans_laisser_de_journal(self):
        recue = self._base_wal("recue.db")
        self.assertEqual(mdb._looks_like_carto_db(recue), (True, 1))
        self.assertEqual(_journaux(self.tmp.name), [])                    # ≤ 1.69.0 : recue.db-wal et recue.db-shm restaient
        with open(os.path.join(self.tmp.name, "pas-une-base.db"), "wb") as fh:
            fh.write(b"x" * 4096)
        self.assertFalse(mdb._looks_like_carto_db(os.path.join(self.tmp.name, "pas-une-base.db"))[0])
        self.assertEqual(_journaux(self.tmp.name), [])

    def test_base_en_cours_d_usage_garde_ses_journaux(self):
        vivante = os.path.join(self.tmp.name, "vivante.db")
        mdb.init_db(vivante)
        con = sqlite3.connect(vivante)
        con.execute("PRAGMA journal_mode=WAL")
        con.execute("CREATE TABLE t (x)")
        con.commit()
        try:
            self.assertTrue(os.path.exists(vivante + "-wal"))
            self.assertTrue(mdb._looks_like_carto_db(vivante)[0])
            self.assertTrue(os.path.exists(vivante + "-wal"))             # le journal d'une base ouverte n'est jamais retiré
        finally:
            con.close()

    def test_purge_des_restes(self):
        d = self.tmp.name
        vieux, recent = time.time() - 2 * 3600, time.time() - 60
        for nom, date in (("solutions-passerelle-aaaaaaaaaaaa.db-wal", vieux), ("solutions-passerelle-aaaaaaaaaaaa.db-shm", vieux),
                          ("solutions-passerelle-bbbbbbbbbbbb.db", vieux), ("solutions-passerelle-cccccccccccc.db", recent),
                          ("solutions.db", vieux), ("solutions.db-wal", vieux), ("solutions-passerelle-notes.txt", vieux)):
            p = os.path.join(d, nom)
            with open(p, "wb") as fh:
                fh.write(b"x")
            os.utime(p, (date, date))
        os.makedirs(os.path.join(d, "backups"))
        self.assertEqual(passerelle.purger_bases_temporaires(d), 3)
        self.assertEqual(sorted(os.listdir(d)), ["backups", "solutions-passerelle-cccccccccccc.db",   # envoi en cours : gardé
                                                 "solutions-passerelle-notes.txt", "solutions.db", "solutions.db-wal"])
        self.assertEqual(passerelle.purger_bases_temporaires(os.path.join(d, "absent")), 0)


class SynchroSansResteTests(unittest.TestCase):
    """Un vrai serveur : le PC envoie sa base, il ne reste rien de temporaire dans data/ du serveur."""

    def setUp(self):
        import app as outil
        from werkzeug.serving import make_server
        self.o = outil
        self.tmp = tempfile.TemporaryDirectory()
        t = self.tmp.name
        self.saved = (outil.FS_DB, outil.FS_FILES, outil.PORTAL_CONFIG_PATH, outil.DATA_DIR, outil.CONFIG_PATH, outil.DB_PATH)
        pc = os.path.join(t, "pc")
        os.makedirs(pc)
        self.pc_db, _, _ = bibliotheque(pc)
        self.serveur = os.path.join(t, "serveur")
        os.makedirs(self.serveur)
        outil.DB_PATH = os.path.join(self.serveur, "solutions.db")
        mdb.init_db(outil.DB_PATH)
        outil.FS_DB, outil.FS_FILES = _base(self.serveur), os.path.join(self.serveur, "fichiers")
        outil.PORTAL_CONFIG_PATH, outil.DATA_DIR = os.path.join(self.serveur, "c.json"), self.serveur
        outil.CONFIG_PATH = os.path.join(t, "config_pc.json")
        outil._fs_init()
        outil.LIMITEUR_PASSERELLE._echecs.clear()
        self.srv = make_server("127.0.0.1", 0, outil.app, threaded=True)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.c = outil.app.test_client()
        cle = self.c.post("/fs/passerelle/creer", json={"nom": "PC atelier"}).get_json()["cle"]
        reglages = {"url": f"http://127.0.0.1:{self.srv.server_port}", "cle": cle}
        self.a = passerelle.Automate(lambda: dict(reglages), self.pc_db, pc, None, None, None)

    def tearDown(self):
        self.srv.shutdown()
        (self.o.FS_DB, self.o.FS_FILES, self.o.PORTAL_CONFIG_PATH, self.o.DATA_DIR, self.o.CONFIG_PATH,
         self.o.DB_PATH) = self.saved
        self.tmp.cleanup()

    def _restes(self):
        return sorted(f for f in os.listdir(self.serveur) if f.startswith(passerelle.PREFIXE_BASE_TMP))

    def test_rien_ne_reste_apres_une_synchronisation(self):
        # restes d'une version ≤ 1.69.0, vieux de deux mois
        for s in ("-wal", "-shm"):
            p = os.path.join(self.serveur, "solutions-passerelle-0f92cc2ebb95.db" + s)
            with open(p, "wb") as fh:
                fh.write(b"\0" * 32)
            os.utime(p, (time.time() - 60 * 86400,) * 2)
        self.assertEqual(self.a.synchroniser_base(), 1)
        self.assertEqual(self._restes(), [])                              # ni ceux de cet envoi, ni les anciens
        self.assertEqual(self.c.get("/solutions").get_json()["db_size"], 1)
        mdb.add_solution(self.pc_db, vehicle_label="Golf", solution_type="Stage 1")
        self.assertEqual(self.a.synchroniser_base(), 2)
        self.assertEqual(self._restes(), [])


class _Reponse:
    def __init__(self, code, corps):
        self.status, self._corps = code, corps

    def read(self, n=-1):
        return self._corps

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class AdressePubliqueTests(unittest.TestCase):
    def _controle(self, code, corps, erreur_http=False):
        def ouvrir(req, timeout=0):
            self.url = req.full_url
            if erreur_http:
                raise urllib.error.HTTPError(req.full_url, code, "x", {}, io.BytesIO(corps))
            return _Reponse(code, corps)
        return sante.controler_adresse_publique("https://fichiers.exemple.fr/", ouvrir=ouvrir)

    def test_espace_client(self):
        r = self._controle(200, b'{"ok":true,"version":"1.69.1"}')
        self.assertEqual(r["etat"], "ok")
        self.assertEqual(self.url, "https://fichiers.exemple.fr/sante")
        self.assertEqual(self._controle(503, b'{"ok":false,"version":"1.69.1"}', erreur_http=True)["etat"], "ok")  # base en panne : autre alerte

    def test_outil_atelier_a_la_place(self):
        r = self._controle(401, '{"error":"Session expirée, reconnecte-toi."}'.encode(), erreur_http=True)
        self.assertEqual(r["etat"], "autre")
        self.assertIn("outil atelier", r["detail"])

    def test_reponses_non_reconnues_ne_sont_pas_des_problemes(self):
        self.assertEqual(self._controle(403, b"<html>Forbidden</html>", erreur_http=True)["etat"], "inconnu")   # pare-feu
        self.assertEqual(self._controle(200, b"<html>It works!</html>")["etat"], "inconnu")
        self.assertEqual(sante.controler_adresse_publique("ftp://x")["etat"], "inconnu")

        def coupe(req, timeout=0):
            raise urllib.error.URLError("timed out")
        self.assertEqual(sante.controler_adresse_publique("https://fichiers.exemple.fr", ouvrir=coupe)["etat"], "injoignable")

    def test_le_vrai_outil_atelier_est_reconnu(self):
        """La signature repose sur la réponse réelle de l'outil atelier à /sante : on la vérifie sur l'application."""
        import app as outil
        saved = (outil.FS_DB, outil.DATA_DIR, outil.PORTAL_CONFIG_PATH, outil.CONFIG_PATH, outil.PROD)
        with tempfile.TemporaryDirectory() as t:
            outil.FS_DB, outil.DATA_DIR = _base(t), t
            outil.PORTAL_CONFIG_PATH, outil.CONFIG_PATH = os.path.join(t, "c.json"), os.path.join(t, "config.json")
            with open(outil.CONFIG_PATH, "w", encoding="utf-8") as fh:
                json.dump({"secret_key": "x"}, fh)
            outil.PROD = True
            try:
                outil.equipe.init_db(outil.FS_DB)
                outil.equipe.creer(outil.FS_DB, "damien", "Damien", "admin", "admin-solide-1")
                r = outil.app.test_client().get("/sante", headers={"Accept": "application/json"})
                self.assertEqual(sante.controler_adresse_publique(
                    "https://fichiers.exemple.fr", ouvrir=lambda req, timeout=0: _Reponse(r.status_code, r.data))["etat"],
                    "inconnu" if r.status_code != 401 else "autre")
                self.assertEqual(r.status_code, 401)
            finally:
                outil.FS_DB, outil.DATA_DIR, outil.PORTAL_CONFIG_PATH, outil.CONFIG_PATH, outil.PROD = saved

    def test_le_vrai_espace_client_est_reconnu(self):
        import portal
        r = portal.app.test_client().get("/sante")
        etat = sante.controler_adresse_publique("https://fichiers.exemple.fr",
                                                ouvrir=lambda req, timeout=0: _Reponse(r.status_code, r.data))["etat"]
        self.assertEqual(etat, "ok")


class SanteEnLigneTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.d = self.tmp.name
        self.db = _base(self.d)
        passerelle.init_db(self.db)
        self.now = dt.datetime(2026, 11, 30, 12, 0, 0)

    def tearDown(self):
        self.tmp.cleanup()

    def _taches(self, **etat):
        with open(os.path.join(self.d, "taches.json"), "w", encoding="utf-8") as fh:
            json.dump(etat, fh)

    def _verifier(self, cfg=None, **k):
        return sante.verifier(self.db, self.d, cfg or {}, maintenant=self.now, **k)

    def test_taches_jamais_executees(self):
        s = self._verifier(prod=True)
        self.assertTrue(any("jamais exécutées" in p and "outils_prod.py cron" in p for p in s["problemes"]), s)
        self.assertFalse(any("Tâches planifiées" in p for p in self._verifier(prod=False)["problemes"]))   # PC : rien d'obligatoire
        self.assertFalse(any("Tâches planifiées" in p for p in self._verifier(prod=True, taches_en_cours=True)["problemes"]))

    def test_taches_arretees(self):
        self._taches(derniere_execution="2026-11-30 11:10:00")
        self.assertFalse(any("Tâches planifiées" in p for p in self._verifier(prod=True)["problemes"]))
        self._taches(derniere_execution="2026-11-30 07:00:00")
        self.assertTrue(any("arrêtées depuis 5 h" in p for p in self._verifier(prod=True)["problemes"]))
        self._taches(derniere_execution="2026-10-07 10:53:40")
        p = [p for p in self._verifier(prod=True)["problemes"] if "Tâches planifiées" in p][0]
        self.assertIn("54 jours", p)
        self.assertIn("2026-10-07 10:53:40", p)

    def test_prod_d_apres_l_environnement(self):
        with mock.patch.dict(os.environ, {"CARTO_PROD": "1"}):
            self.assertTrue(any("Tâches planifiées" in p for p in self._verifier()["problemes"]))
        with mock.patch.dict(os.environ, {"CARTO_PROD": ""}):
            self.assertFalse(any("Tâches planifiées" in p for p in self._verifier()["problemes"]))

    def test_pc_atelier_silencieux(self):
        self.assertFalse(any("PC atelier" in a for a in self._verifier()["avertissements"]))            # aucune clé
        cle = passerelle.creer_cle(self.db, "atelier")
        with sqlite3.connect(self.db) as con:
            con.execute("UPDATE passerelle_cles SET cree_le = '2026-09-29 15:12:09', derniere_utilisation = '2026-09-30 14:40:33'")
        passerelle.noter_base(self.d, "abc", 1057, "atelier")
        with open(os.path.join(self.d, "passerelle_base.json"), encoding="utf-8") as fh:
            e = json.load(fh)
        e["date"] = "2026-09-30 11:40:48"
        with open(os.path.join(self.d, "passerelle_base.json"), "w", encoding="utf-8") as fh:
            json.dump(e, fh)
        a = [a for a in self._verifier()["avertissements"] if "PC atelier" in a]
        self.assertEqual(len(a), 1, a)
        self.assertIn("« atelier » pas connecté depuis 61 jours", a[0])
        self.assertIn("2026-09-30 (1057 fiches)", a[0])
        self.assertFalse(any("PC atelier" in p for p in self._verifier()["problemes"]))              # avertissement, pas problème
        # vu il y a deux jours (week-end) : rien ; clé révoquée : rien
        with sqlite3.connect(self.db) as con:
            con.execute("UPDATE passerelle_cles SET derniere_utilisation = '2026-11-28 18:00:00'")
        self.assertFalse(any("PC atelier" in a for a in self._verifier()["avertissements"]))
        with sqlite3.connect(self.db) as con:
            con.execute("UPDATE passerelle_cles SET derniere_utilisation = '2026-09-30 14:40:33'")
        passerelle.revoquer_cle(self.db, passerelle.lister_cles(self.db)[0]["id"])
        self.assertFalse(any("PC atelier" in a for a in self._verifier()["avertissements"]))
        self.assertTrue(cle)

    def test_pc_jamais_connecte_et_base_sans_table(self):
        passerelle.creer_cle(self.db, "poste 2")
        with sqlite3.connect(self.db) as con:
            con.execute("UPDATE passerelle_cles SET cree_le = '2026-11-01 09:00:00'")
        self.assertTrue(any("« poste 2 » jamais connecté" in a for a in self._verifier()["avertissements"]))
        with sqlite3.connect(self.db) as con:
            con.execute("DROP TABLE passerelle_cles")
        self.assertFalse(any("PC atelier" in a for a in self._verifier()["avertissements"]))            # pas d'erreur non plus

    def test_adresse_publique(self):
        cfg = {"public_url": "https://fichiers.exemple.fr/"}
        self._taches(adresse_publique={"etat": "autre", "detail": "elle répond comme l'outil atelier",
                                       "url": "https://fichiers.exemple.fr"})
        s = self._verifier(cfg)
        self.assertTrue(any("n'affiche pas l'espace client" in p and "outil atelier" in p for p in s["problemes"]), s)
        self._taches(adresse_publique={"etat": "ok", "detail": "", "url": "https://fichiers.exemple.fr"})
        s = self._verifier(cfg)
        self.assertFalse(any("adresse publique" in x.lower() for x in s["problemes"] + s["avertissements"]), s)
        self._taches(adresse_publique={"etat": "injoignable", "detail": "timed out", "url": "https://fichiers.exemple.fr"})
        s = self._verifier(cfg)
        self.assertFalse(any("publique" in p for p in s["problemes"]))
        self.assertTrue(any("non contrôlée" in a for a in s["avertissements"]))
        # résultat d'une ancienne adresse : ignoré
        self._taches(adresse_publique={"etat": "autre", "detail": "x", "url": "https://ancienne.exemple.fr"})
        self.assertFalse(any("publique" in p for p in self._verifier(cfg)["problemes"]))
        # en ligne sans adresse renseignée : on le dit
        self.assertTrue(any("non renseignée" in a for a in self._verifier(prod=True)["avertissements"]))
        self.assertFalse(any("non renseignée" in a for a in self._verifier(prod=False)["avertissements"]))


class TachesTests(unittest.TestCase):
    def setUp(self):
        maj = mock.patch("mise_a_jour.automatique", return_value=None)   # pas d'appel à GitHub pendant les tests
        maj.start()
        self.addCleanup(maj.stop)
        import portal
        self.portal = portal
        self.tmp = tempfile.TemporaryDirectory()
        t = self.tmp.name
        self.cfg = os.path.join(t, "portal_config.json")
        app = portal.app
        self.saved = {k: app.config.get(k) for k in ("FS_DB", "FS_FILES", "FS_DATA_DIR", "FS_CONFIG", "FS_PUBLIC_URL")}
        app.config.update(FS_DB=_base(t), FS_FILES=os.path.join(t, "fichiers"), FS_DATA_DIR=t, FS_CONFIG=self.cfg,
                          FS_PUBLIC_URL="")

    def tearDown(self):
        self.portal.app.config.update(self.saved)
        self.tmp.cleanup()

    def _cfg(self, **cfg):
        with open(self.cfg, "w", encoding="utf-8") as fh:
            json.dump(cfg, fh)

    def test_controle_de_l_adresse_et_alerte(self):
        self._cfg(smtp={"atelier": "atelier@exemple.fr"}, public_url="https://fichiers.exemple.fr")
        appels, envois = [], []

        def controleur(url):
            appels.append(url)
            return {"etat": "autre", "detail": "elle répond comme l'outil atelier"}
        with mock.patch("mailer.envoyer", lambda cfg, a, sujet, texte, **k: envois.append((sujet, texte)) or (True, "")):
            r = taches.executer(self.portal.app, controleur=controleur)
        self.assertEqual(appels, ["https://fichiers.exemple.fr"])
        self.assertTrue(any("n'affiche pas l'espace client" in p for p in r["sante"]["problemes"]), r)
        self.assertFalse(any("Tâches planifiées" in p for p in r["sante"]["problemes"]))      # première exécution : pas d'auto-alerte
        self.assertEqual(len(envois), 1)
        self.assertIn("n'affiche pas l'espace client", envois[0][1])
        # réglé : le problème disparaît au passage suivant
        r = taches.executer(self.portal.app, controleur=lambda url: {"etat": "ok", "detail": "espace client v1.69.1"})
        self.assertFalse(any("publique" in p for p in r["sante"]["problemes"]))
        # ensuite, vue depuis l'outil atelier en ligne : tâches à jour, rien à signaler de ce côté
        s = sante.verifier(self.portal.app.config["FS_DB"], self.tmp.name, {"public_url": "https://fichiers.exemple.fr"}, prod=True)
        self.assertFalse(any("Tâches planifiées" in p or "publique" in p for p in s["problemes"]), s)

    def test_sans_adresse_pas_de_requete(self):
        self._cfg(smtp={"atelier": "atelier@exemple.fr"})
        with mock.patch("mailer.envoyer", lambda *a, **k: (True, "")):
            taches.executer(self.portal.app, controleur=lambda url: self.fail("aucune requête sans adresse publique"))
        with open(os.path.join(self.tmp.name, "taches.json"), encoding="utf-8") as fh:
            self.assertNotIn("adresse_publique", json.load(fh))

    def test_purge_des_restes_de_la_passerelle(self):
        self._cfg()
        p = os.path.join(self.tmp.name, "solutions-passerelle-0f92cc2ebb95.db-wal")
        with open(p, "wb") as fh:
            fh.write(b"")
        os.utime(p, (time.time() - 86400,) * 2)
        r = taches.executer(self.portal.app)
        self.assertIn("1 fichier(s) temporaire(s) effacé(s)", r["fait"])
        self.assertFalse(os.path.exists(p))


class RelancesTests(unittest.TestCase):
    """Sous cron, pas de requête pour deviner l'adresse du portail : sans adresse publique ou sans e-mail réglé,
    les relances ne partent pas ET ne sont pas notées comme faites."""

    def setUp(self):
        import portal
        import fileservice
        self.portal, self.fs = portal, fileservice
        self.tmp = tempfile.TemporaryDirectory()
        t = self.tmp.name
        self.cfg = os.path.join(t, "portal_config.json")
        app = portal.app
        self.saved = {k: app.config.get(k) for k in ("FS_DB", "FS_FILES", "FS_DATA_DIR", "FS_CONFIG", "FS_PUBLIC_URL")}
        app.config.update(FS_DB=_base(t), FS_FILES=os.path.join(t, "fichiers"), FS_DATA_DIR=t, FS_CONFIG=self.cfg,
                          FS_PUBLIC_URL="")
        _client(app.config["FS_DB"], credits=0)

    def tearDown(self):
        self.portal.app.config.update(self.saved)
        self.tmp.cleanup()

    def _relancer(self, base_url="", **cfg):
        with open(self.cfg, "w", encoding="utf-8") as fh:
            json.dump(cfg, fh)
        envois = []
        with mock.patch("mailer.envoyer", lambda smtp, a, sujet, texte, **k: envois.append(texte) or (True, "")):
            n = self.fs.executer_relances(self.portal.app, base_url)
        return n, envois

    def _notees(self):
        with sqlite3.connect(self.portal.app.config["FS_DB"]) as con:
            try:
                return con.execute("SELECT COUNT(*) FROM relances").fetchone()[0]
            except sqlite3.OperationalError:
                return 0

    def test_rien_ne_part_ni_ne_se_perd_sans_reglages(self):
        smtp = {"host": "mail.exemple.fr", "user": "u", "password": "p"}
        self.assertEqual(self._relancer(smtp=smtp), ([], []))                                  # pas d'adresse publique
        self.assertEqual(self._relancer(public_url="https://fichiers.exemple.fr"), ([], []))  # pas d'e-mail réglé
        self.assertEqual(self._notees(), 0)
        n, envois = self._relancer(smtp=smtp, public_url="https://fichiers.exemple.fr/")
        self.assertEqual(len(n), 1)
        self.assertIn("https://fichiers.exemple.fr/credits", envois[0])
        self.assertEqual(self._notees(), 1)
        self.assertEqual(self._relancer(smtp=smtp, public_url="https://fichiers.exemple.fr")[0], [])   # une seule fois

    def test_en_local_l_adresse_du_portail_suffit(self):
        smtp = {"host": "mail.exemple.fr", "user": "u", "password": "p"}
        n, envois = self._relancer("http://127.0.0.1:5001", smtp=smtp)
        self.assertEqual(len(n), 1)
        self.assertIn("http://127.0.0.1:5001/credits", envois[0])


class OutilsProdTests(unittest.TestCase):
    def test_ligne_cron(self):
        with tempfile.TemporaryDirectory() as t:
            venv = os.path.join(t, "virtualenv", "carto_matcher", "3.11")
            os.makedirs(os.path.join(venv, "bin"))
            with open(os.path.join(venv, "bin", "python"), "w") as fh:
                fh.write("")
            ligne = outils_prod.ligne_cron(racine="/home/compte/carto_matcher", prefixe=venv)
            self.assertEqual(ligne, f"cd /home/compte/carto_matcher && {venv}/bin/python outils_prod.py taches"
                                    " >> data/taches.log 2>&1")
            # hors environnement : l'interpréteur courant
            self.assertIn(" /usr/bin/python3 outils_prod.py taches", outils_prod.ligne_cron(
                racine="/x", prefixe=os.path.join(t, "absent"), executable="/usr/bin/python3"))
        self.assertIn("cron", outils_prod.COMMANDES)


class BandeauTests(unittest.TestCase):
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
        self.c = outil.app.test_client()

    def tearDown(self):
        (self.o.FS_DB, self.o.FS_FILES, self.o.PORTAL_CONFIG_PATH, self.o.DATA_DIR, self.o.CONFIG_PATH, self.o.PROD) = self.saved
        self.tmp.cleanup()

    def test_alertes_en_local_sans_bandeau(self):
        self.o.PROD = False
        self.assertEqual(self.c.get("/fs/alertes").get_json()["sante_problemes"], [])
        self.assertIn('id="santeBandeau"', self.c.get("/").get_data(as_text=True))

    def test_alertes_en_ligne(self):
        self.o.PROD = True
        self.o.equipe.init_db(self.o.FS_DB)
        self.o.equipe.creer(self.o.FS_DB, "damien", "Damien", "admin", "admin-solide-1")
        self.assertEqual(self.c.get("/fs/alertes").status_code, 401)                  # jamais sans session
        with self.c.session_transaction() as s:
            s["tech_id"] = 1
        with mock.patch.dict(os.environ, {"CARTO_PROD": "1"}):
            p = self.c.get("/fs/alertes").get_json()["sante_problemes"]
        self.assertTrue(any("Tâches planifiées jamais exécutées" in x for x in p), p)


if __name__ == "__main__":
    unittest.main()
