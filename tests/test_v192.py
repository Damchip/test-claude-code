"""Tests v1.92 — détection des tables « à compteurs » (rangement Bosch) et ordre des octets trouvé tout seul."""
import os
import random
import struct
import sys
import unittest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)

from matcher import maps as mapsmod


def fabriquer(n2d, n1d, be=False, graine=7, signe_tous_les=5):
    """Un corps de calculateur fabriqué : du vide, des tables à compteurs, du bruit entre elles. Renvoie (octets, vérité)."""
    r = random.Random(graine)
    o = ">" if be else "<"
    corps = bytearray(b"\xFF" * 4096)
    verite = []

    def axe(n, signe):
        v = sorted(r.sample(range(-20000, 20000) if signe else range(0, 60000), n))
        return v

    for k in range(n2d + n1d):
        corps += bytes(r.randrange(256) for _ in range(r.randrange(8, 40) * 2))          # du code entre les tables
        debut = len(corps)
        if k < n2d:
            n1, n2 = r.randrange(3, 17), r.randrange(3, 17)
            s1, s2 = (k % signe_tous_les == 0), False
            a1, a2 = axe(n1, s1), axe(n2, s2)
            base = r.randrange(200, 3000)
            z = [[base + 120 * i + 45 * j + r.randrange(0, 6) for j in range(n2)] for i in range(n1)]      # une carte régulière
            corps += struct.pack(o + "HH", n1, n2) + struct.pack(o + f"{n1}{'h' if s1 else 'H'}", *a1) + struct.pack(o + f"{n2}H", *a2)
            donnees = len(corps)
            for ligne in z:
                corps += struct.pack(o + f"{n2}H", *ligne)
            verite.append({"kind": "2d", "offset": debut, "data_off": donnees, "rows": n1, "cols": n2, "y": a1, "x": a2, "z": z})
        else:
            n = r.randrange(4, 20)
            a = axe(n, False)
            z = [r.randrange(100, 5000) for _ in range(n)]
            z[0], z[1] = 5000, 100                                                       # jamais croissante : pas un second axe
            corps += struct.pack(o + "H", n) + struct.pack(o + f"{n}H", *a)
            donnees = len(corps)
            corps += struct.pack(o + f"{n}H", *z)
            verite.append({"kind": "1d", "offset": debut, "data_off": donnees, "rows": 1, "cols": n, "x": a, "z": [z]})
    corps += b"\x00" * 4096
    return bytes(corps), verite


class TablesAComptesTests(unittest.TestCase):
    def juger(self, be, demande):
        corps, verite = fabriquer(90, 50, be=be)
        out = mapsmod.find_maps(corps, bits=16, be=demande)
        self.assertEqual((out["layout"], out["endian"], out["endian_demande"]), ("comptee", "be" if be else "le", "be" if demande else "le"))
        par = {m["data_off"]: m for m in out["maps"]}
        for v in verite:
            m = par.get(v["data_off"])
            self.assertIsNotNone(m, v["offset"])
            self.assertEqual((m["kind"], m["rows"], m["cols"], m["offset"], m["x"], m["layout"]), (v["kind"], v["rows"], v["cols"], v["offset"], v["x"], "comptee"))
            if v["kind"] == "2d":
                self.assertEqual((m["y"], m["axis_y_off"], m["axis_x_off"]), (v["y"], v["offset"] + 4, v["offset"] + 4 + 2 * v["rows"]))
                d = mapsmod.decode_map(corps, m)
                self.assertEqual(d["z"], v["z"])
        self.assertEqual(out["deux_d"], sum(1 for m in out["maps"] if m["kind"] == "2d"))
        self.assertTrue(90 <= out["deux_d"] <= 93, out["deux_d"])                          # pas de fausses cartes en nombre
        deux = [m["offset"] for m in out["maps"] if m["kind"] == "2d" and not m.get("doute")]
        self.assertEqual(deux, sorted(deux))                                              # dans l'ordre des adresses, les 2D d'abord
        self.assertEqual(out["maps"][len(deux)]["kind"], "1d")
        self.assertTrue(out["douteuses"] <= 4, out["douteuses"])                          # des cartes régulières ne sont pas mises en doute

    def test_intel_et_motorola_trouves_tout_seuls(self):
        for be in (False, True):
            for demande in (False, True):
                self.juger(be, demande)

    def test_carte_en_dents_de_scie_douteuse(self):
        corps, verite = fabriquer(70, 5)
        r = random.Random(11)
        liste = struct.pack("<HH6H6H", 6, 6, *range(100, 106), *range(900, 906)) + struct.pack("<36H", *[r.choice((3, 60000, 12, 41000)) for _ in range(36)])
        plate = struct.pack("<HH4H4H16H", 4, 4, 1, 2, 3, 4, 10, 20, 30, 40, *([777] * 16))
        # une liste d'identifiants avec une valeur aberrante : l'étendue gonflée ne la fait pas passer pour régulière
        ids = [[r.choice((2231, 2631, 3532, 4032, 2131, 3232)) for _ in range(8)] for _ in range(8)]
        ids[0][7] = 62731
        self.assertTrue(mapsmod._smoothness(ids) >= mapsmod.LISSE_SUR and mapsmod._sauts(ids) >= mapsmod.SAUTS_DOUTE)
        self.assertEqual((mapsmod._sauts([[5, 5], [5, 5]]), mapsmod._sauts([[10 * i + j for j in range(8)] for i in range(8)]) < 0.2), (0.0, True))
        debut = len(corps) + 64
        out = mapsmod.find_maps(corps + b"\xFF" * 64 + liste + b"\xFF" * 64 + plate + b"\xFF" * 64)
        par = {m["offset"]: m for m in out["maps"]}
        self.assertEqual((par[debut].get("doute"), par[debut + len(liste) + 64].get("doute"), out["douteuses"] >= 1), (True, None, True))
        self.assertEqual(out["maps"][-1].get("doute"), True)                              # les douteuses ferment la liste, après les courbes
        self.assertTrue(all(not m.get("doute") for m in out["maps"][:60]))
        sures = [m for m in out["maps"] if m["kind"] == "2d" and not m.get("doute")]
        self.assertTrue(len(sures) >= 60)                                                 # des cartes régulières ne sont pas mises en doute en nombre

    def test_axe_signe(self):
        corps, verite = fabriquer(70, 0)
        out = mapsmod.find_maps(corps)
        signes = [v for v in verite if v["y"][0] < 0]
        self.assertTrue(len(signes) >= 10)
        par = {m["data_off"]: m for m in out["maps"]}
        for v in signes:
            self.assertEqual(par[v["data_off"]]["y"], v["y"])

    def test_pas_assez_de_tables_recherche_classique(self):
        corps, _ = fabriquer(mapsmod.SEUIL_COMPTEES - 25, 30)                             # un fichier qui n'est pas rangé ainsi
        out = mapsmod.find_maps(corps, be=False)
        self.assertEqual((out["layout"], out["endian"]), ("classique", "le"))
        self.assertNotIn("deux_d", out)
        r = random.Random(3)
        bruit = bytes(r.randrange(256) for _ in range(600000))
        self.assertIsNone(mapsmod.find_counted(bruit))
        self.assertIsNone(mapsmod.find_counted(b"\xFF" * 200000))
        self.assertIsNone(mapsmod.find_counted(b""))
        self.assertEqual(mapsmod.find_maps(fabriquer(90, 0)[0], bits=8)["layout"], "classique")   # les compteurs sont des mots de 16 bits

    def test_details_du_rangement(self):
        o = "<"
        vide = b"\xFF" * 64
        # compteurs hors bornes, axe non croissant, table coupée par la fin du fichier, courbe de 3 points, axe suivi de vide
        cas = [struct.pack(o + "HH3H3H", 1, 3, 1, 2, 3, 4, 5, 6), struct.pack(o + "HH", 41, 3) + bytes(200),
               struct.pack(o + "HH3H3H9H", 3, 3, 10, 5, 20, 7, 8, 9, *([0] * 9)), struct.pack(o + "H3H3H", 3, 1, 2, 3, 9, 8, 7),
               struct.pack(o + "H5H5H", 5, 10, 20, 30, 40, 50, 0, 0, 0, 0, 0)]
        for k, c in enumerate(cas):
            w, trouvees = mapsmod._comptees(vide + c + vide, False)
            self.assertEqual([t for t in trouvees if t[0] == "2d"], [], k)
        corps, _ = fabriquer(70, 0)
        avec = corps + struct.pack(o + "H5H5H", 5, 10, 20, 30, 40, 50, 0, 0, 0, 0, 0) + vide
        self.assertEqual([m for m in mapsmod.find_maps(avec)["maps"] if m["kind"] == "1d" and m["zmax"] == 0], [])
        coupe = vide + struct.pack(o + "HH4H4H", 4, 4, 1, 2, 3, 4, 5, 6, 7, 8)             # les 16 valeurs manquent
        self.assertEqual([t for t in mapsmod._comptees(coupe, False)[1] if t[0] == "2d"], [])
        self.assertEqual((mapsmod._croissant(mapsmod._mots(struct.pack("<4H", 1, 2, 3, 4), False), 0, 4),
                          mapsmod._croissant(mapsmod._mots(struct.pack("<4h", -5, -1, 3, 4), False), 0, 4),
                          mapsmod._croissant(mapsmod._mots(struct.pack("<4H", 1, 2, 2, 4), False), 0, 4)), (1, 2, 0))

    def test_route_et_page(self):
        import io
        import app as outil
        corps, verite = fabriquer(90, 20, be=False)
        c = outil.app.test_client()
        prod, outil.PROD = outil.PROD, False
        try:
            d = c.post("/maps/scan", data={"bits": "16", "endian": "be", "file": (io.BytesIO(corps), "f.bin")}, content_type="multipart/form-data").get_json()
        finally:
            outil.PROD = prod
        self.assertEqual((d["layout"], d["endian"], d["endian_demande"], d["deux_d"] >= 90), ("comptee", "le", "be", True))
        self.assertTrue(len(d["maps"]) > mapsmod.MAX_MAPS)                                 # la liste n'est plus coupée à 80
        self.assertEqual(d["trouvees"], len(d["maps"]))
        import unittest.mock as mock
        with mock.patch.object(mapsmod, "MAX_COMPTEES", 6000):
            be, cartes, total = mapsmod.find_counted(corps, max_maps=40)                  # liste coupée : le total reste dit, les 2D passent d'abord
        self.assertEqual((len(cartes), total > 100, {m["kind"] for m in cartes}), (40, True, {"2d"}))
        with open(os.path.join(ROOT, "static", "app.js"), encoding="utf-8") as fh:
            js = fh.read()
        with open(os.path.join(ROOT, "templates", "index.html"), encoding="utf-8") as fh:
            page = fh.read()
        for attendu in ('d.layout === "comptee"', "function curveOverviewBuild", "function curvePremierePlace", 'id="viz_autoy"'.replace('id="viz_autoy"', "viz_autoy"), "viz_survol"):
            self.assertIn(attendu, js)
        for attendu in ('id="viz_overview"', 'id="viz_autoy" checked', 'id="viz_signe"'):
            self.assertIn(attendu, page)


if __name__ == "__main__":
    unittest.main()
