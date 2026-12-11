"""Tests v1.83 — confort de l'éditeur : ce que l'annulation attend du serveur, et la présence des outils dans la page.

Les outils eux-mêmes (annuler / refaire, coller un bloc, interpoler, lisser, graphique) tournent dans le navigateur."""
import os
import sys
import tempfile
import unittest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(__file__))

import damos_bib
import fabrique_ols as fab


class AnnulationTests(unittest.TestCase):
    """Annuler renvoie à chaque cellule sa valeur d'avant : la valeur retouchée précédente, ou « rien » (l'origine)."""
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.d = self.tmp.name
        damos_bib._projets.clear()
        damos_bib._cibles.clear()
        ori, cartes, blocs = fab.calibration()
        self.id = damos_bib.importer(self.d, "p.ols", fab.projet(cartes, ori))["id"]
        self.sha = damos_bib.deposer_cible(self.d, ori)
        p, _, r = damos_bib.analyser(self.d, self.id, self.sha)
        self.i = next(k for k, c in enumerate(p["cartes"]) if c["type"] == "carte")
        self.z = damos_bib.detail(p, self.i, ori, r)["valeurs"]["z_cible"]

    def tearDown(self):
        self.tmp.cleanup()

    def ecrire(self, *cellules):
        return damos_bib.modifier(self.d, self.id, self.sha, self.i, [list(c) for c in cellules])[0]

    def test_revenir_pas_a_pas(self):
        a, b = self.z[0][0], self.z[0][1]
        f = self.ecrire((0, 0, a + 1), (0, 1, b + 2))                     # première retouche
        self.assertEqual((f["retouches"], f["valeurs"]["z_cible"][0][:2], f["valeurs"]["z_origine"][0][:2]), (2, [a + 1, b + 2], [a, b]))
        f = self.ecrire((0, 0, a + 5))                                    # seconde, sur une cellule déjà retouchée
        self.assertEqual(f["valeurs"]["z_cible"][0][0], a + 5)
        f = self.ecrire((0, 0, a + 1))                                    # annuler la seconde : la valeur retouchée d'avant
        self.assertEqual((f["retouches"], f["valeurs"]["z_cible"][0][:2]), (2, [a + 1, b + 2]))
        f = self.ecrire((0, 0, None), (0, 1, None))                       # annuler la première : rien, donc l'origine
        self.assertEqual((f["retouches"], f["valeurs"]["z_cible"][0][:2], damos_bib.lire_modifs(self.d, self.id, self.sha)), (0, [a, b], {}))
        f = self.ecrire((0, 0, a + 1), (0, 1, b + 2))                     # refaire
        self.assertEqual(f["retouches"], 2)
        f = self.ecrire((0, 0, a), (0, 1, b))                             # récrire la valeur d'origine vaut « rétablir »
        self.assertEqual((f["retouches"], damos_bib.lire_modifs(self.d, self.id, self.sha)), (0, {}))


class PageTests(unittest.TestCase):
    def test_outils_de_l_editeur(self):
        with open(os.path.join(ROOT, "static", "app.js"), encoding="utf-8") as fh:
            js = fh.read()
        for attendu in ("async function dmEcrire(cellules, message, sens)", "async function dmRevenir(sens)", "function dmBlocColle(texte)", "async function dmColler(texte)",
                        "async function dmInterpoler()", "async function dmLisser()", "function dmGraphe(c, z, zo, x, y)", 'id="dm_ed_annuler"', 'id="dm_ed_refaire"',
                        'id="dm_ed_interpoler"', 'id="dm_ed_lisser"', 'id="dm_graphe"', 'addEventListener("paste"'):
            self.assertIn(attendu, js)
        self.assertNotIn("modifs/annuler?cible=${DM.cible.sha}`, { i: DM.detail.i }", js)      # « Rétablir la carte » passe par l'historique


if __name__ == "__main__":
    unittest.main()
