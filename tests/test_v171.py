"""Tests v1.71 — catalogue réglé par l'atelier : noms et descriptions modifiables, prestations ajoutées."""
import itertools
import json
import os
import random
import re
import sys
import tempfile
import time
import unittest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(__file__))

import catalogue
import demandes
import livraison_auto
from test_demandes import _base, _client


def _appliquer(brut):
    t = catalogue.normaliser_tarifs(brut, creer_codes=True)
    catalogue.appliquer_tarifs({"tarifs": t})
    return t


def _presta(cat, code):
    return next(p for p in catalogue.prestations_de(cat) if p["code"] == code)


def _devis_reference(categorie, codes, siege=False):
    """L'algorithme d'avant la v1.71 (recherche sur toute la sélection), pour vérifier que le nouveau donne
    exactement les mêmes lignes dans le même ordre."""
    cat = {p["code"]: p for p in catalogue.prestations_de(categorie)}
    choix = list(dict.fromkeys(codes))
    siege = siege and any(cat[c].get("prix_siege") is not None for c in choix)
    prix = lambda item: item["prix_siege"] if siege and item.get("prix_siege") is not None else item["prix"]
    bit = {c: 1 << i for i, c in enumerate(choix)}
    packs = [(sum(bit[c] for c in pk["codes"]), prix(pk), pk["nom"]) for pk in catalogue.PACKS.get(categorie, [])
             if pk["codes"] <= set(choix)]
    full = (1 << len(choix)) - 1
    best = {0: (0, [])}
    for mask in range(1, full + 1):
        low = mask & -mask
        i = low.bit_length() - 1
        options = []
        prev = best.get(mask ^ low)
        if prev is not None:
            options.append((prev[0] + prix(cat[choix[i]]), [(cat[choix[i]]["nom"], prix(cat[choix[i]]))] + prev[1]))
        for pmask, pprix, pnom in packs:
            if pmask & low and pmask & mask == pmask:
                prev = best.get(mask ^ pmask)
                if prev is not None:
                    options.append((prev[0] + pprix, [(pnom, pprix)] + prev[1]))
        if options:
            best[mask] = min(options, key=lambda o: o[0])
    return best[full]


class RenommerTests(unittest.TestCase):
    def tearDown(self):
        catalogue.appliquer_tarifs({})

    def test_catalogue_d_origine_valide(self):
        self.assertEqual(catalogue.normaliser_tarifs({}), {})                       # aucun nom en double au départ

    def test_nom_et_description(self):
        t = _appliquer({"prestations": {"vl.stage1": {"nom": "  Stage 1   sur mesure ", "desc": "Reprogrammation complète"},
                                        "vl.e85": {"nom": "Adaptation E85", "desc": "Fichier sur mesure bioéthanol"}}})
        self.assertEqual(t, {"prestations": {"vl.stage1": {"nom": "Stage 1 sur mesure", "desc": "Reprogrammation complète"}}})
        p = _presta("vl", "stage1")
        self.assertEqual((p["nom"], p["desc"], p["prix"], p["type"]), ("Stage 1 sur mesure", "Reprogrammation complète", 59, "Stage 1"))
        self.assertEqual(catalogue.devis("vl", ["stage1"])["lignes"], [{"nom": "Stage 1 sur mesure", "credits": 59}])
        self.assertEqual(_presta("pl", "stage1")["nom"], "Stage 1 – PL")              # un seul type de véhicule touché
        catalogue.appliquer_tarifs({})
        self.assertEqual(_presta("vl", "stage1")["nom"], "Stage 1")

    def test_nom_vide_garde_l_origine_description_vide_acceptee(self):
        t = _appliquer({"prestations": {"vl.stage1": {"nom": "   ", "desc": ""}}})
        self.assertEqual(t, {"prestations": {"vl.stage1": {"desc": ""}}})
        self.assertEqual((_presta("vl", "stage1")["nom"], _presta("vl", "stage1")["desc"]), ("Stage 1", ""))

    def test_services_packs_garanties_retours(self):
        _appliquer({"services": {"clonage": {"nom": "Clonage ECU"}}, "packs": {"vl.0": {"nom": "Pack Éthanol + Stage 1"}},
                    "garanties": {"g1": {"nom": "Sérénité 12 mois"}}, "retours": {"colissimo": {"nom": "Colissimo suivi"}},
                    "packs_credits": {"50": {"nom": "x"}}})
        self.assertEqual(_presta("moto", "clonage")["nom"], "Clonage ECU")
        d = catalogue.devis("vl", ["e85", "stage1"], garantie="g1")
        self.assertEqual([l["nom"] for l in d["lignes"]], ["Pack Éthanol + Stage 1", "Sérénité 12 mois"])
        self.assertEqual(catalogue.RETOURS[0]["nom"], "Colissimo suivi")
        self.assertNotIn("nom", catalogue.PACKS_CREDITS[0])                           # pas de nom sur un pack de crédits

    def test_textes_refuses_ou_nettoyes(self):
        with self.assertRaises(ValueError):
            catalogue.normaliser_tarifs({"prestations": {"vl.stage1": {"nom": "x" * (catalogue.NOM_MAX + 1)}}})
        with self.assertRaises(ValueError):
            catalogue.normaliser_tarifs({"prestations": {"vl.stage1": {"desc": "x" * (catalogue.DESC_MAX + 1)}}})
        t = catalogue.normaliser_tarifs({"prestations": {"vl.stage1": {"nom": "Stage\t1\nplus\x00"}}})
        self.assertEqual(t["prestations"]["vl.stage1"]["nom"], "Stage 1 plus")

    def test_deux_prestations_de_meme_nom(self):
        with self.assertRaises(ValueError) as e:
            catalogue.normaliser_tarifs({"prestations": {"vl.stage2": {"nom": "stage 1"}}})
        self.assertIn("même nom", str(e.exception))
        with self.assertRaises(ValueError):                                           # un service se mêle à chaque liste
            catalogue.normaliser_tarifs({"prestations": {"moto.speed": {"nom": "Clonage calculateur"}}})
        # même nom sur deux types de véhicule différents : aucun doute pour le client
        catalogue.normaliser_tarifs({"prestations": {"pl.stage1": {"nom": "Stage 1"}}})
        # celle qui est retirée de l'offre ne gêne pas
        catalogue.normaliser_tarifs({"prestations": {"vl.stage2": {"nom": "Stage 1"}}, "masques": ["vl.stage1"]})


class AjouterTests(unittest.TestCase):
    def tearDown(self):
        catalogue.appliquer_tarifs({})

    def test_ajout_code_definitif_et_devis(self):
        t = _appliquer({"ajouts": [{"categorie": "vl", "nom": "Cartographie sur banc", "desc": "Passage au banc inclus",
                                    "prix": "49", "prix_siege": "79", "type": "Stage 1"},
                                   {"categorie": "tous", "nom": "Lecture à distance", "prix": 15}]})
        banc, lecture = t["ajouts"]
        self.assertRegex(banc["code"], r"^perso_[0-9a-f]{6}$")
        self.assertNotEqual(banc["code"], lecture["code"])
        self.assertEqual(banc, {"code": banc["code"], "categorie": "vl", "nom": "Cartographie sur banc",
                                "desc": "Passage au banc inclus", "prix": 49, "prix_siege": 79, "type": "Stage 1"})
        self.assertEqual(catalogue.normaliser_tarifs(t), t)                           # relu tel quel : les codes ne bougent plus
        self.assertEqual(catalogue.PRESTATIONS["vl"][-1]["code"], banc["code"])       # à la suite de celles d'origine
        self.assertNotIn(banc["code"], {p["code"] for p in catalogue.prestations_de("moto")})
        for cat in ("vl", "pl", "moto"):                                              # « tous » : un service
            self.assertEqual(_presta(cat, lecture["code"])["nom"], "Lecture à distance")
        d = catalogue.devis("vl", ["stage1", banc["code"], lecture["code"]])
        self.assertEqual((d["total"], d["erreur"]), (59 + 49 + 15, ""))
        self.assertEqual([l["nom"] for l in d["lignes"]], ["Stage 1", "Cartographie sur banc", "Lecture à distance"])
        self.assertEqual(catalogue.devis("vl", [banc["code"]], siege=True)["total"], 79)
        self.assertTrue(catalogue.devis("vl", [banc["code"]])["siege_possible"])
        self.assertFalse(catalogue.devis("vl", [lecture["code"]])["siege_possible"])
        self.assertIn("indisponible", catalogue.devis("moto", [banc["code"]])["erreur"])
        # la remise du niveau s'applique comme aux autres
        self.assertEqual(catalogue.devis("vl", [banc["code"]], remise=10, niveau="Partenaire")["total"], 44)

    def test_modifier_retirer_supprimer(self):
        t = _appliquer({"ajouts": [{"categorie": "vl", "nom": "Banc", "prix": 49}]})
        code = t["ajouts"][0]["code"]
        t2 = _appliquer({"ajouts": [{"code": code, "categorie": "vl", "nom": "Banc de puissance", "prix": 55}],
                         "prestations": {f"vl.{code}": {"prix": 1, "nom": "détourné"}}})   # se règle dans « ajouts », pas ailleurs
        self.assertEqual(t2, {"ajouts": [{"code": code, "categorie": "vl", "nom": "Banc de puissance", "desc": "", "prix": 55}]})
        self.assertEqual((_presta("vl", code)["nom"], _presta("vl", code)["prix"]), ("Banc de puissance", 55))
        _appliquer({"ajouts": t2["ajouts"], "masques": [f"vl.{code}"]})               # retirée de l'offre
        self.assertIn("indisponible", catalogue.devis("vl", [code])["erreur"])
        _appliquer({})                                                                # supprimée
        self.assertIn("indisponible", catalogue.devis("vl", [code])["erreur"])
        self.assertEqual(len(catalogue.PRESTATIONS["vl"]), len(catalogue._DEFAUTS["PRESTATIONS"]["vl"]))

    def test_ajouts_refuses(self):
        ok = {"categorie": "vl", "nom": "Banc", "prix": 49}
        for mauvais in ({**ok, "nom": ""}, {**ok, "nom": "x"}, {**ok, "categorie": "avion"}, {**ok, "prix": ""},
                        {**ok, "prix": -1}, {**ok, "prix": "abc"}, {**ok, "prix_siege": "abc"},
                        {**ok, "type": "Type inventé"}, {**ok, "type": "DPF/FAP off"},   # seuls les types du catalogue d'origine
                        {**ok, "nom": "Stage 1"}, "pas un objet"):
            with self.assertRaises(ValueError, msg=mauvais):
                catalogue.normaliser_tarifs({"ajouts": [mauvais]}, creer_codes=True)
        with self.assertRaises(ValueError):
            catalogue.normaliser_tarifs({"ajouts": [ok]})                             # sans code, hors enregistrement
        with self.assertRaises(ValueError):
            catalogue.normaliser_tarifs({"ajouts": [{**ok, "code": "stage1"}]})       # jamais le code d'une prestation d'origine
        with self.assertRaises(ValueError):
            catalogue.normaliser_tarifs({"ajouts": [{**ok, "code": "perso_aaaa"}, {**ok, "nom": "Autre", "code": "perso_aaaa"}]})
        with self.assertRaises(ValueError):
            catalogue.normaliser_tarifs({"ajouts": [{**ok, "nom": f"Banc {i}"} for i in range(catalogue.AJOUTS_MAX + 1)]},
                                        creer_codes=True)
        with self.assertRaises(ValueError):
            catalogue.normaliser_tarifs({"ajouts": {"0": ok}}, creer_codes=True)
        self.assertEqual(catalogue.TYPES_AUTO, ["DTC off", "E85 / Flexfuel", "Stage 1", "Vmax off"])

    def test_reglages_illisibles_catalogue_d_origine(self):
        catalogue.appliquer_tarifs({"tarifs": {"ajouts": [{"categorie": "vl", "nom": "Sans code", "prix": 1}]}})
        self.assertEqual(len(catalogue.PRESTATIONS["vl"]), len(catalogue._DEFAUTS["PRESTATIONS"]["vl"]))
        self.assertEqual(catalogue.devis("vl", ["stage1"])["total"], 59)

    def test_livraison_en_un_clic(self):
        t = _appliquer({"ajouts": [{"categorie": "vl", "nom": "Banc", "prix": 49, "type": "Stage 1"},
                                   {"categorie": "vl", "nom": "Étude", "prix": 10}]})
        avec, sans = (a["code"] for a in t["ajouts"])
        self.assertEqual(livraison_auto.types_voulus({"categorie": "vl", "prestations": [avec, "e85"]}),
                         (["Stage 1", "E85 / Flexfuel"], ""))
        types, raison = livraison_auto.types_voulus({"categorie": "vl", "prestations": [sans]})
        self.assertIsNone(types)
        self.assertIn("Étude", raison)
        _appliquer({})                                                                # supprimée depuis : traitée à la main
        self.assertIsNone(livraison_auto.types_voulus({"categorie": "vl", "prestations": [avec]})[0])

    def test_tableau(self):
        t = _appliquer({"prestations": {"vl.stage1": {"nom": "Stage 1 sur mesure", "prix": 69}},
                        "ajouts": [{"categorie": "tous", "nom": "Lecture à distance", "prix": 15, "type": "DTC off"}]})
        lignes = {l["cle"]: l for l in catalogue.tableau_tarifs({"tarifs": t})}
        s1 = lignes["vl.stage1"]
        self.assertEqual((s1["nom"], s1["nom_origine"], s1["desc"], s1["desc_origine"], s1["perso"]),
                         ("Stage 1 sur mesure", "Stage 1", "Fichier sur mesure", "Fichier sur mesure", False))
        self.assertEqual(s1["champs"]["prix"], {"origine": 59, "valeur": 69})
        p = lignes[t["ajouts"][0]["code"]]
        self.assertEqual((p["section"], p["perso"], p["cible"], p["type"], p["code"], p["masquable"]),
                         ("services", True, "tous", "DTC off", t["ajouts"][0]["code"], True))
        self.assertEqual(p["champs"], {"prix": {"origine": 15, "valeur": 15}, "prix_siege": {"origine": None, "valeur": None}})
        self.assertEqual(lignes["50"]["textes"], [])
        self.assertEqual(lignes["vl.0"]["textes"], ["nom"])
        o = catalogue.options_ajout()
        self.assertEqual([c["code"] for c in o["cibles"]], ["vl", "pl", "moto", "tous"])
        self.assertEqual(o["types"], catalogue.TYPES_AUTO)


class DevisTests(unittest.TestCase):
    """Le calcul du tarif a été réécrit (recherche limitée aux prestations qui entrent dans un pack)."""

    def tearDown(self):
        catalogue.appliquer_tarifs({})

    def test_identique_a_l_ancien_calcul(self):
        _appliquer({"ajouts": [{"categorie": "vl", "nom": f"Ajout {i}", "prix": 10 + i, **({"prix_siege": 30 + i} if i % 2 else {})}
                               for i in range(4)],
                    "packs": {"vl.3": {"prix": 100}}})                              # un pack plus cher que ses prestations seules
        rnd = random.Random(171)
        for cat in ("vl", "pl", "moto"):
            codes = [p["code"] for p in catalogue.prestations_de(cat)]
            essais = [list(c) for n in (1, 2) for c in itertools.combinations(codes, n)]
            essais += [rnd.sample(codes, rnd.randint(3, min(11, len(codes)))) for _ in range(120)]
            for choix in essais:
                for siege in (False, True):
                    d = catalogue.devis(cat, choix, siege=siege)
                    total, lignes = _devis_reference(cat, choix, siege)
                    self.assertEqual((d["total"], [(l["nom"], l["credits"]) for l in d["lignes"]]), (total, lignes),
                                     (cat, choix, siege))
                    seules = sum((p["prix_siege"] if siege and d["siege_possible"] and p.get("prix_siege") is not None else p["prix"])
                                 for p in catalogue.prestations_de(cat) if p["code"] in choix)
                    self.assertEqual(d["economie"], seules - total)

    def test_long_catalogue_calcul_immediat(self):
        t = _appliquer({"ajouts": [{"categorie": "vl", "nom": f"Ajout {i}", "prix": 5} for i in range(catalogue.AJOUTS_MAX)]})
        tout = [p["code"] for p in catalogue.prestations_de("vl")]
        self.assertEqual(len(tout), 16 + catalogue.AJOUTS_MAX)
        debut = time.perf_counter()
        d = catalogue.devis("vl", tout)
        self.assertLess(time.perf_counter() - debut, 0.5)                             # avant : 2^56 combinaisons
        self.assertEqual(d["erreur"], "")
        self.assertEqual(len(t["ajouts"]), catalogue.AJOUTS_MAX)
        self.assertGreater(d["economie"], 0)                                          # les packs s'appliquent toujours


class OutilEtPortailTests(unittest.TestCase):
    def setUp(self):
        import app as outil
        import portal
        self.o, self.portal = outil, portal
        self.tmp = tempfile.TemporaryDirectory()
        t = self.tmp.name
        self.cfg = os.path.join(t, "c.json")
        with open(self.cfg, "w", encoding="utf-8") as fh:
            json.dump({}, fh)
        self.saved_o = (outil.PORTAL_CONFIG_PATH, outil.FS_DB)
        outil.PORTAL_CONFIG_PATH = self.cfg
        outil.FS_DB = _base(t)
        outil._fs_init()
        app = portal.app
        self.saved = {k: app.config.get(k) for k in ("FS_DB", "FS_FILES", "FS_DATA_DIR", "FS_CONFIG", "FS_DETECT")}
        app.config.update(FS_DB=outil.FS_DB, FS_FILES=os.path.join(t, "f"), FS_DATA_DIR=t, FS_CONFIG=self.cfg, FS_DETECT=None)
        self.cid = _client(outil.FS_DB)
        portal.fileservice.LIMITEUR._echecs.clear()
        self.c = outil.app.test_client()

    def tearDown(self):
        self.o.PORTAL_CONFIG_PATH, self.o.FS_DB = self.saved_o
        self.portal.app.config.update(self.saved)
        catalogue.appliquer_tarifs({})
        self.tmp.cleanup()

    def _client_connecte(self):
        p = self.portal.app.test_client()
        tok = re.search(r'name="csrf" value="([^"]+)"', p.get("/connexion").get_data(as_text=True)).group(1)
        p.post("/connexion", data={"csrf": tok, "email": "jean@garage.fr", "password": "motdepasse-solide"})
        return p

    def test_renommer_ajouter_supprimer_de_bout_en_bout(self):
        d = self.c.get("/fs/tarifs").get_json()
        self.assertEqual(d["ajout"]["types"], catalogue.TYPES_AUTO)
        r = self.c.post("/fs/tarifs", json={"tarifs": {
            "prestations": {"vl.stage1": {"nom": "Stage 1 sur mesure", "desc": "Reprogrammation <b>complète</b>"}},
            "ajouts": [{"categorie": "vl", "nom": "Cartographie sur banc", "desc": "Passage au banc inclus", "prix": 49}]}})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        perso = next(l for l in r.get_json()["lignes"] if l["perso"])
        code = perso["code"]
        self.assertEqual((perso["cle"], perso["nom"]), (f"vl.{code}", "Cartographie sur banc"))
        with open(self.cfg, encoding="utf-8") as fh:
            self.assertEqual(json.load(fh)["tarifs"]["ajouts"][0]["code"], code)      # code écrit une fois pour toutes
        # un second enregistrement (l'interface renvoie tout l'écran) garde le même code
        r = self.c.post("/fs/tarifs", json={"tarifs": {
            "prestations": {"vl.stage1": {"nom": "Stage 1 sur mesure", "desc": "Reprogrammation <b>complète</b>"}},
            "ajouts": [{"code": code, "categorie": "vl", "nom": "Cartographie sur banc", "desc": "Passage au banc inclus", "prix": 55}]}})
        self.assertEqual([l["code"] for l in r.get_json()["lignes"] if l["perso"]], [code])

        catalogue.appliquer_tarifs({})                                                # le portail est un autre processus
        p = self._client_connecte()
        page = p.get("/nouveau").get_data(as_text=True)
        self.assertIn("Stage 1 sur mesure", page)
        self.assertIn("Cartographie sur banc", page)
        self.assertIn(f'value="{code}"', page)
        self.assertIn("Reprogrammation &lt;b&gt;complète&lt;/b&gt;", page)             # texte de l'atelier : jamais du HTML
        self.assertNotIn("<b>complète</b>", page)
        tok = re.search(r'name="csrf" value="([^"]+)"', page).group(1)
        d = p.post("/tarif", json={"categorie": "vl", "prestations": ["stage1", code]}, headers={"X-CSRF-Token": tok}).get_json()
        self.assertEqual((d["total"], [l["nom"] for l in d["lignes"]]), (59 + 55, ["Stage 1 sur mesure", "Cartographie sur banc"]))

        # une demande passée avec la prestation ajoutée garde son nom et son prix après la suppression
        did = demandes.creer(self.o.FS_DB, self.portal.app.config["FS_FILES"], self.cid, categorie="vl",
                             prestations=["stage1", code], vehicule={"marque": "Audi"}, fichier_nom="ori.bin", contenu=b"\x01" * 2048)
        r = self.c.post("/fs/tarifs", json={"tarifs": {}})
        self.assertFalse(any(l["perso"] for l in r.get_json()["lignes"]))
        catalogue.appliquer_tarifs({})
        dem = demandes.get(self.o.FS_DB, did)
        self.assertEqual([(l["nom"], l["credits"]) for l in dem["lignes"]], [("Stage 1 sur mesure", 59), ("Cartographie sur banc", 55)])
        self.assertEqual(p.get(f"/fichiers/{dem['numero']}").status_code, 200)
        self.assertIn("Cartographie sur banc", p.get(f"/fichiers/{dem['numero']}").get_data(as_text=True))
        self.assertEqual(self.c.get(f"/fs/demandes/{did}").status_code, 200)
        self.assertNotIn("Cartographie sur banc", p.get("/nouveau").get_data(as_text=True))
        self.assertEqual(p.post("/tarif", json={"categorie": "vl", "prestations": [code]},
                                headers={"X-CSRF-Token": tok}).get_json()["total"], 0)

    def test_erreurs_lisibles(self):
        r = self.c.post("/fs/tarifs", json={"tarifs": {"prestations": {"vl.stage2": {"nom": "Stage 1"}}}})
        self.assertEqual(r.status_code, 400)
        self.assertIn("même nom", r.get_json()["error"])
        r = self.c.post("/fs/tarifs", json={"tarifs": {"ajouts": [{"categorie": "vl", "nom": "Banc", "prix": ""}]}})
        self.assertEqual(r.status_code, 400)
        self.assertIn("Banc", r.get_json()["error"])
        with open(self.cfg, encoding="utf-8") as fh:
            self.assertNotIn("tarifs", json.load(fh))                                 # rien d'enregistré

    def test_interface(self):
        with open(os.path.join(ROOT, "static", "app.js"), encoding="utf-8") as fh:
            js = fh.read()
        with open(os.path.join(ROOT, "templates", "index.html"), encoding="utf-8") as fh:
            html = fh.read()
        for attendu in ('class="tarifs-nom', 'class="tarifs-desc', "tarifs.ajouts.push", "tarifs-suppr"):
            self.assertIn(attendu, js)
        for attendu in ('id="taNom"', 'id="taCible"', 'id="taType"', 'id="taAjouter"'):
            self.assertIn(attendu, html)
        self.assertNotIn("demande une mise à jour du catalogue", html)


if __name__ == "__main__":
    unittest.main()
