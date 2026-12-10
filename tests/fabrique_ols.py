"""Fabrique de projets WinOLS (.ols) pour les tests : écrit un fichier dans la structure que matcher.ols sait lire.

Aucun vrai projet n'est dans le dépôt (ils appartiennent à leurs auteurs) ; la lecture a été validée à la main sur un
vrai projet « OLS 5.0 » de 35 000 enregistrements, et ces fichiers fabriqués en reproduisent chaque champ.
"""
import random
import struct

PREFIXE = bytes.fromhex("02000000020000000000000000")
TYPES = {"hexdump": 1, "valeur": 2, "courbe": 3, "carte": 4}


def _texte(t):
    """Texte précédé de sa longueur ; un entier négatif s'écrit tel quel (marqueur « pas de texte » de WinOLS)."""
    if isinstance(t, int):
        return struct.pack("<i", t)
    b = t.encode("cp1252")
    return struct.pack("<i", len(b)) + b


def _axe(axe):
    """axe : None, {"adresse", "taille", "unite", "facteur"} (dans le binaire) ou {"valeurs": [...]} (fixes)."""
    axe = axe or {}
    fixes = struct.pack(f"<{len(axe['valeurs'])}f", *axe["valeurs"]) if "valeurs" in axe else b""
    source = 1 if "adresse" in axe else 4 if fixes else 0
    taille = axe.get("taille", 4 if fixes else 1)
    return (_texte(axe.get("desc", -1 if not axe else "Conversion method")) + struct.pack("<3i", 2, 2, 0)
            + _texte(axe.get("unite", -1 if not axe else ""))
            + struct.pack("<2d", axe.get("facteur", 1.0), axe.get("decalage", 0.0))
            + struct.pack("<5i", source, axe.get("adresse", 0), 7 if fixes else 2, taille, 10)
            + bytes(14) + struct.pack("<i", axe.get("decimales", 0)) + b"\0"
            + struct.pack("<2i", len(fixes), 0) + fixes + struct.pack("<i", -1)
            + _texte(axe.get("nom", "")) + bytes(8))


def enregistrement(c, taille_binaire, base=None):
    """Un enregistrement de carte. c : {nom, desc, type, cols, rows, taille, signe, unite, facteur, decalage,
    decimales, adresse, dossier, x, y, hors_binaire}."""
    cols, rows, taille = c.get("cols", 1), c.get("rows", 1), c.get("taille", 1)
    adresse = c.get("adresse", 0)
    fin = adresse + cols * rows * taille
    hors = c.get("hors_binaire", False)
    return (PREFIXE + _texte(c.get("desc", ""))
            + struct.pack("<9i", 2, 2, 0, TYPES[c["type"]], 2, taille, taille, 10, c.get("dossier", 0))
            + _texte(c.get("nom", "")) + _texte("") + struct.pack("<iiBi", 16, 0, 0, 0)
            + struct.pack("<6d", 0, 255, 0, 65535, 0, 4294967295) + struct.pack("<6q", 0, 255, 0, 65535, 0, 4294967295)
            + bytes([0, 1 if c.get("signe") else 0, 0, 0]) + struct.pack("<2i", cols, rows)
            + struct.pack("<3i", 0, 0, c.get("decimales", 0))
            + _texte("Conversion method") + _texte(c.get("unite", ""))
            + struct.pack("<2d", c.get("facteur", 1.0), c.get("decalage", 0.0))
            + (struct.pack("<10i", adresse, fin, 1 << 24, 0, 0, adresse, 1, 1 << 24, 1 << 19, 1 << 30) if hors else
               struct.pack("<9iI", adresse, fin, taille_binaire, 0, 0, adresse, 0, 0, taille_binaire,
                           taille_binaire if base is None else base))
            + _axe(c.get("x")) + _axe(c.get("y")) + bytes(141))


def projet(cartes, binaire, infos=None, dossiers=None, versions=1, version_format=479, base=None):
    """Le fichier .ols complet. versions > 1 : plusieurs binaires empilés à la fin (le bon est le dernier).
    base : adresse de base que WinOLS ajoute à l'affichage (par défaut la taille du binaire, comme sur un vrai projet)."""
    infos = infos or {}
    champs = ("marque", "modele", "moteur", "annee", "carburant", "cylindree", "puissance", "boite", "memoire",
              "fabricant", "calculateur", "materiel", "", "logiciel")
    tete = b"\x0b\x00\x00\x00WinOLS File\x00" + struct.pack("<2i", version_format, 0x01F38CC9)
    tete += b"".join(_texte(infos.get(c, "") if c else "") for c in champs)
    tete += bytes(8) + _texte("projet.ols") + _texte("OLS 5.0 (Windows)") + bytes(4) + _texte("0 (Original)") + bytes(64)
    hexdump = {"type": "hexdump", "desc": "Hexdump", "cols": 16, "rows": len(binaire) // 16, "taille": 1, "dossier": 1}
    corps = b"".join(enregistrement(c, len(binaire), base) for c in [hexdump] + list(cartes))
    liste = bytes.fromhex("8863984f010000")
    for ident, nom in ({1: "Hexdump", 0: "My maps"} | (dossiers or {})).items():
        liste += struct.pack("<2i", ident, 0) + _texte(nom) + bytes(35) + b"\xff\xff\xff\xff" + bytes(4)
    autres = b"".join(bytes(reversed(binaire)) for _ in range(versions - 1))      # d'anciennes versions, sans rapport
    return tete + corps + liste + bytes(300) + autres + binaire


# --- un binaire de calibration crédible, avec ses cartes ---------------------------------------------

def calibration(graine=1, gros_boutiste=True, taille=0x40000, debut=0x20000, n_blocs=6):
    """Un binaire (0xFF partout, une zone de calibration à `debut`) et les cartes qui le décrivent.

    La zone est faite de blocs ; chaque bloc contient des axes, des cartes, des courbes et des valeurs seules, sans
    trou entre eux. Renvoie (binaire, cartes, blocs) — blocs : [(adresse de début, adresse de fin)]."""
    rnd = random.Random(graine)
    ordre = ">" if gros_boutiste else "<"
    data = bytearray(b"\xff" * taille)
    cartes, blocs = [], []
    o = debut

    def ecrire(valeurs, t, signe=False):
        nonlocal o
        code = {1: "B", 2: "H", 4: "I"}[t]
        b = struct.pack(ordre + str(len(valeurs)) + (code.lower() if signe else code), *valeurs)
        data[o:o + len(b)] = b
        adresse, o = o, o + len(b)
        return adresse

    def axe(n, pas):
        v, x = [], rnd.randrange(200, 900)
        for _ in range(n):
            v.append(x)
            x += rnd.randrange(pas, 3 * pas)
        return v

    for b in range(n_blocs):
        depart = o
        for k in range(3):
            cols, rows = rnd.choice((8, 12, 16)), rnd.choice((6, 8, 10))
            ax, ay = ecrire(axe(cols, 100), 2), ecrire(axe(rows, 20), 2)
            base = rnd.randrange(-400, 400)
            z = [base + 13 * r + 7 * c + rnd.randrange(-3, 4) for r in range(rows) for c in range(cols)]
            cartes.append({"nom": f"CARTE_{b}_{k}", "desc": f"Carte {k} du bloc {b}", "type": "carte", "cols": cols, "rows": rows,
                           "taille": 2, "signe": True, "unite": "deg", "facteur": 0.03125, "decimales": 2, "dossier": 10 + b,
                           "adresse": ecrire(z, 2, True),
                           "x": {"adresse": ax, "taille": 2, "unite": "rpm"},
                           "y": {"adresse": ay, "taille": 2, "unite": "mbar", "facteur": 0.5, "decimales": 1}})
            n = rnd.choice((6, 9, 14))
            cartes.append({"nom": f"COURBE_{b}_{k}", "desc": f"Courbe {k} du bloc {b}", "type": "courbe", "cols": n, "taille": 1,
                           "unite": "%", "facteur": 0.5, "decimales": 1, "dossier": 10 + b,
                           "x": {"valeurs": [float(i * 10) for i in range(n)], "unite": "degC"},
                           "adresse": ecrire([min(255, 20 + 9 * i + rnd.randrange(0, 5)) for i in range(n)], 1)})
            for s in range(5):
                t = rnd.choice((1, 1, 2))
                cartes.append({"nom": f"VAL_{b}_{k}_{s}", "desc": f"Valeur {s}", "type": "valeur", "taille": t, "dossier": 10 + b,
                               "adresse": ecrire([rnd.randrange(1, 250 if t == 1 else 60000)], t)})
        blocs.append((depart, o))
    return bytes(data), cartes, blocs


def deplacer(binaire, blocs, ordre, debut=None):
    """Le même binaire avec ses blocs de calibration rangés dans un autre ordre. Renvoie (cible, {ancien début: décalage})."""
    cible = bytearray(binaire)
    o = debut if debut is not None else blocs[0][0]
    decalages = {}
    for k in ordre:
        a, b = blocs[k]
        cible[o:o + (b - a)] = binaire[a:b]
        decalages[a] = o - a
        o += b - a
    return bytes(cible), decalages


def decalage_de(blocs, decalages, adresse):
    for a, b in blocs:
        if a <= adresse < b:
            return decalages[a]
    raise KeyError(adresse)
