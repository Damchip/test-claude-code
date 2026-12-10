"""Fabrique d'une description A2L et de sa mémoire (HEX ou S-Record) pour les tests, à partir de la même calibration
fabriquée que tests/fabrique_ols.py. Aucun vrai fichier A2L n'est dans le dépôt."""
import struct

DONNEES = {(1, False): "UBYTE", (1, True): "SBYTE", (2, False): "UWORD", (2, True): "SWORD", (4, False): "ULONG", (4, True): "SLONG"}


def hexa(base, donnees, largeur=32):
    """Fichier Intel HEX (adresses étendues sur 32 bits)."""
    lignes, haut = [], None
    for o in range(0, len(donnees), largeur):
        adresse = base + o
        if adresse >> 16 != haut:
            haut = adresse >> 16
            b = bytes([2, 0, 0, 4, haut >> 8, haut & 255])
            lignes.append(":" + b.hex().upper() + f"{-sum(b) & 255:02X}")
        morceau = donnees[o:o + largeur]
        b = bytes([len(morceau), (adresse >> 8) & 255, adresse & 255, 0]) + morceau
        lignes.append(":" + b.hex().upper() + f"{-sum(b) & 255:02X}")
    return ("\r\n".join(lignes + [":00000001FF"]) + "\r\n").encode("ascii")


def srec(base, donnees, largeur=32):
    """Fichier Motorola S-Record (S3 : adresses sur 32 bits)."""
    lignes = ["S00600004844521B"]
    for o in range(0, len(donnees), largeur):
        morceau = donnees[o:o + largeur]
        b = bytes([len(morceau) + 5]) + struct.pack(">I", base + o) + morceau
        lignes.append("S3" + b.hex().upper() + f"{~sum(b) & 255:02X}")
    return ("\n".join(lignes + ["S70500000000FA"]) + "\n").encode("ascii")


def a2l(cartes, base, gros_boutiste=True, extras="", commentaires=True):
    """La description A2L des cartes de fabrique_ols.calibration(), dont la mémoire commence à l'adresse « base ».

    Chaque carte peut porter : "par_colonnes" (COLUMN_DIR), "masque" (BIT_MASK), "flottant", "fonction"."""
    agencements, conversions, axes, caracs, fonctions = {}, {}, [], [], {}

    def agencement(taille, signe, flottant, role, sens):
        donnee = "FLOAT32_IEEE" if flottant else DONNEES[(taille, signe)]
        nom = f"RL_{role}_{donnee}_{sens}"
        agencements[nom] = f"/begin RECORD_LAYOUT {nom} {role} 1 {donnee} {sens} DIRECT /end RECORD_LAYOUT"
        return nom

    def conversion(facteur, decalage, unite, decimales):
        nom = f"CM_{len(conversions)}"
        cle = (facteur, decalage, unite, decimales)
        if cle not in conversions:
            # brut = (b·réel + c) / f  →  réel = brut·f/b − c/b ; on écrit b = 1/facteur, c = −décalage/facteur, f = 1
            conversions[cle] = (nom, f'/begin COMPU_METHOD {nom} "" RAT_FUNC "%8.{decimales}" "{unite or "-"}" '
                                     f"COEFFS 0 {1 / facteur!r} {-decalage / facteur!r} 0 0 1 /end COMPU_METHOD")
        return conversions[cle][0]

    for c in cartes:
        cols, rows = c.get("cols", 1), c.get("rows", 1)
        genre = {"valeur": "VALUE", "courbe": "CURVE", "carte": "MAP"}[c["type"]]
        sens = "COLUMN_DIR" if c.get("par_colonnes") else "ROW_DIR"
        descrs = ""
        for k, n in (("x", cols), ("y", rows)):
            axe = c.get(k)
            if axe is None or (k == "y" and genre != "MAP") or (k == "x" and genre == "VALUE"):
                continue
            cm = conversion(axe.get("facteur", 1.0), axe.get("decalage", 0.0), axe.get("unite", ""), axe.get("decimales", 0))
            if "valeurs" in axe:
                pas = axe["valeurs"][1] - axe["valeurs"][0] if n > 1 else 1
                descrs += f"\n /begin AXIS_DESCR FIX_AXIS NO_INPUT_QUANTITY {cm} {n} 0 65535 FIX_AXIS_PAR_DIST {axe['valeurs'][0]!r} {pas!r} {n} /end AXIS_DESCR"
            else:
                nom_axe = f"{c['nom']}_{k.upper()}"
                axes.append(f'/begin AXIS_PTS {nom_axe} "axe {k} de {c["nom"]}" 0x{base + axe["adresse"]:08X} Regime '
                            f'{agencement(axe["taille"], False, False, "AXIS_PTS_X", "INDEX_INCR")} 0 {cm} {n} 0 65535 /end AXIS_PTS')
                descrs += f"\n /begin AXIS_DESCR COM_AXIS Regime {cm} {n} 0 65535 AXIS_PTS_REF {nom_axe} /end AXIS_DESCR"
        cm = conversion(c.get("facteur", 1.0), c.get("decalage", 0.0), c.get("unite", ""), c.get("decimales", 0))
        nom = ("\n  " + c["nom"] + "  /* Name */\n") if commentaires else c["nom"]
        caracs.append(f'/begin CHARACTERISTIC {nom} "{c.get("desc", "")}" {genre} 0x{base + c["adresse"]:08X} '
                      f'{agencement(c["taille"], bool(c.get("signe")), bool(c.get("flottant")), "FNC_VALUES", sens)} 0 {cm} 0 65535'
                      + (f" BIT_MASK 0x{c['masque']:X}" if c.get("masque") else "") + descrs + "\n/end CHARACTERISTIC")
        fonctions.setdefault(c.get("fonction", f"F_{c.get('dossier', 0)}"), []).append(c["nom"])
    corps = "\n".join(list(agencements.values()) + [v[1] for v in conversions.values()] + axes + caracs + [
        f'/begin FUNCTION {f} "fonction {f}" /begin DEF_CHARACTERISTIC {" ".join(noms)} /end DEF_CHARACTERISTIC /end FUNCTION'
        for f, noms in fonctions.items()])
    return (f'''ASAP2_VERSION 1 60
/begin PROJECT PROJET_ESSAI ""
 /begin MODULE M ""
  /begin MOD_PAR "" CUSTOMER "Atelier" SUPPLIER "Fabrique" CPU_TYPE "SH7058" EPK "LOGICIEL_ESSAI_1"
   /begin MEMORY_SEGMENT code "" CODE FLASH INTERN 0x00001000 0x1000 -1 -1 -1 -1 -1 /end MEMORY_SEGMENT
   /begin MEMORY_SEGMENT donnees "" DATA FLASH INTERN 0x{base:08X} 0x40000 -1 -1 -1 -1 -1 /end MEMORY_SEGMENT
  /end MOD_PAR
  /begin MOD_COMMON "" BYTE_ORDER {"MSB_FIRST" if gros_boutiste else "MSB_LAST"} ALIGNMENT_BYTE 1 ALIGNMENT_WORD 1 ALIGNMENT_LONG 1 /end MOD_COMMON
{corps}
{extras}
 /end MODULE
/end PROJECT
''').encode("latin-1")
