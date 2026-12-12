"""Tests v1.91 — outil en ligne : les fichiers d'une fiche ouverte dans Cartes 2D viennent du PC par la passerelle."""
import json
import os
import sys
import tempfile
import unittest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(__file__))

import passerelle
from matcher import db
from test_demandes import _base


class FichiersDuPcTests(unittest.TestCase):
    def setUp(self):
        import app as outil
        self.o = outil
        self.tmp = tempfile.TemporaryDirectory()
        t = self.d = self.tmp.name
        self.saved = (outil.FS_DB, outil.FS_FILES, outil.PORTAL_CONFIG_PATH, outil.DATA_DIR, outil.CONFIG_PATH, outil.PROD, outil.DB_PATH)
        outil.FS_DB, outil.FS_FILES = _base(t), os.path.join(t, "fichiers")
        outil.PORTAL_CONFIG_PATH, outil.DATA_DIR, outil.CONFIG_PATH, outil.DB_PATH = os.path.join(t, "c.json"), t, os.path.join(t, "config.json"), os.path.join(t, "solutions.db")
        with open(outil.CONFIG_PATH, "w", encoding="utf-8") as fh:
            json.dump({"secret_key": "x"}, fh)
        outil.PROD = False
        outil._fs_init()
        db.init_db(outil.DB_PATH)
        self.c = outil.app.test_client()
        present = os.path.join(t, "ici.mod")
        with open(present, "wb") as fh:
            fh.write(b"\x01\x02\x03")
        # comme la liste envoyée par le PC : des chemins du PC, qui n'existent pas sur ce serveur
        self.pc = db.add_solution(outil.DB_PATH, vehicle_label="Fiche du PC", solution_type="Stage 1", original_file=r"C:\\base\\f1.ori", solution_file=r"C:\\base\\f1.mod")
        self.ici = db.add_solution(outil.DB_PATH, vehicle_label="Fiche d'ici", solution_type="Stage 1", original_file="", solution_file=present)

    def tearDown(self):
        (self.o.FS_DB, self.o.FS_FILES, self.o.PORTAL_CONFIG_PATH, self.o.DATA_DIR, self.o.CONFIG_PATH, self.o.PROD, self.o.DB_PATH) = self.saved
        self.tmp.cleanup()

    def test_le_serveur_dit_que_le_fichier_est_sur_le_pc(self):
        r = self.c.get(f"/viz/bytes?id={self.pc}&which=solution")                         # outil local, sans passerelle : un lien cassé
        self.assertEqual((r.status_code, r.get_json()["sur_pc"]), (404, False))
        passerelle.creer_cle(self.o.FS_DB, "PC atelier")                                  # outil relié à un PC
        for quoi in ("solution", "original"):
            r = self.c.get(f"/viz/bytes?id={self.pc}&which={quoi}")
            self.assertEqual((r.status_code, r.get_json()["sur_pc"]), (404, True), quoi)
        r = self.c.get(f"/viz/bytes?id={self.ici}&which=original")                        # pas d'ORI enregistré : rien à demander au PC
        self.assertEqual((r.status_code, r.get_json()["sur_pc"]), (404, False))
        self.assertEqual(self.c.get(f"/viz/bytes?id={self.ici}&which=solution").data, b"\x01\x02\x03")
        self.assertEqual(self.c.get("/viz/bytes?id=99999").status_code, 404)

    def test_la_page_demande_au_pc_puis_passe_les_fichiers(self):
        with open(os.path.join(ROOT, "static", "app.js"), encoding="utf-8") as fh:
            js = fh.read()
        for attendu in ("if (e.sur_pc) return octetsDuPC(id,", 'postJSON("/fs/passerelle/fichiers", { id: +id, quoi })', "/telecharger`", 'fd.append("file", new Blob([lu])',
                        'vue === "original" ? [ori, null] : vue === "diff" ? [ori, mod] : [mod, ori]', "ERREUR_PC ||"):
            self.assertIn(attendu, js)


if __name__ == "__main__":
    unittest.main()
