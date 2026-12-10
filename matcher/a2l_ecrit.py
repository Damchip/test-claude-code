"""Écrit une description A2L (ASAP2) à partir d'un projet de la bibliothèque Damos, aux adresses qu'on lui donne.

Sert à emporter un Damos « recalé » : les cartes d'un projet, placées là où elles ont été retrouvées dans le fichier à
modifier. Le fichier produit se relit avec matcher.a2l (c'est ainsi qu'il est vérifié) et suit la norme pour ce qu'il
emploie : CHARACTERISTIC VALUE / CURVE / MAP, axes communs (AXIS_PTS) ou fixes (FIX_AXIS_PAR_LIST), conversions
linéaires (RAT_FUNC), masques de bits, rangement par colonnes, dossiers en FUNCTION.
"""
import re

_IDENT = re.compile(r"[^A-Za-z0-9_.\[\]]")


def _type(taille, signe, flottant):
    if flottant:
        return "FLOAT32_IEEE"
    return {1: ("UBYTE", "SBYTE"), 2: ("UWORD", "SWORD"), 4: ("ULONG", "SLONG")}[taille][bool(signe)]


def _bornes(taille, signe, flottant, facteur, decalage, masque=0):
    """Plus petite et plus grande valeur réelle que la donnée peut prendre."""
    if flottant:
        return -3.4e38, 3.4e38
    if masque:
        bas, haut = 0, masque >> ((masque & -masque).bit_length() - 1)
    elif signe:
        bas, haut = -(1 << (8 * taille - 1)), (1 << (8 * taille - 1)) - 1
    else:
        bas, haut = 0, (1 << (8 * taille)) - 1
    a, b = bas * facteur + decalage, haut * facteur + decalage
    return min(a, b), max(a, b)


def _n(v):
    """Un nombre comme la norme l'attend : entier sans virgule, sinon l'écriture la plus courte qui se relit à l'identique."""
    if isinstance(v, bool) or v is None:
        return "0"
    if isinstance(v, int) or (isinstance(v, float) and v.is_integer() and abs(v) < 1e15):
        return str(int(v))
    return repr(float(v))


def _texte(t):
    return '"' + str(t or "").replace("\\", "/").replace('"', "'").replace("\r", " ").replace("\n", " ").strip()[:255] + '"'


class _Noms:
    """Des identifiants valables et uniques (lettres, chiffres, « _ », « . », « [ ] » ; pas de chiffre en tête)."""
    def __init__(self):
        self.pris = set()

    def __call__(self, voulu, secours):
        nom = _IDENT.sub("_", str(voulu or "").strip()) or secours
        if nom[0].isdigit() or nom[0] in ".[]":
            nom = "_" + nom
        nom, k, base = nom[:200], 2, nom[:200]
        while nom.lower() in self.pris:
            nom, k = f"{base}_{k}", k + 1
        self.pris.add(nom.lower())
        return nom


def ecrire(projet, adresses, base=0, titre="", a_verifier=(), nom_dossier=None, taille_fichier=0):
    """Le texte A2L (octets, cp1252) des cartes du projet dont l'adresse est connue.

    adresses : pour chaque carte, None (carte laissée de côté) ou {adresse, x, y} — positions dans le fichier de la
    carte et de ses axes rangés (x ou y à None : axe non retrouvé, écrit comme une suite d'indices). base : ce qu'il
    faut ajouter à une position pour avoir l'adresse écrite. a_verifier : indices des cartes dont la position n'est pas
    prouvée (c'est dit dans leur description). nom_dossier : identifiant de dossier -> nom.

    Renvoie (octets, {cartes, axes, axes_sans_points, dossiers})."""
    noms = _Noms()
    conversions, agencements, axes_ecrits = {}, {}, {}
    corps, par_dossier = [], {}
    bilan = {"cartes": 0, "axes": 0, "axes_sans_points": 0, "dossiers": 0}

    def conversion(facteur, decalage, unite, decimales):
        cle = (float(facteur or 1.0), float(decalage or 0.0), str(unite or ""), int(decimales or 0))
        if cle not in conversions:
            conversions[cle] = f"CM_{len(conversions) + 1}"
        return conversions[cle]

    def agencement(donnee, role, par_colonnes=False):
        cle = (donnee, role, par_colonnes)
        if cle not in agencements:
            agencements[cle] = ("RLA_" if role == "x" else "RL_") + donnee + ("_COL" if par_colonnes else "")
        return agencements[cle]

    def axe(carte, cle, n, place):
        """Les lignes de l'AXIS_DESCR d'une dimension de la carte."""
        a = carte.get(cle)
        if a and "valeurs" in a and len(a["valeurs"]) >= n and all(v is not None for v in a["valeurs"][:n]):
            cm = conversion(1.0, 0.0, a.get("unite"), a.get("decimales"))
            v = a["valeurs"][:n]
            return [f"      /begin AXIS_DESCR FIX_AXIS NO_INPUT_QUANTITY {cm} {n} {_n(min(v))} {_n(max(v))}",
                    "        /begin FIX_AXIS_PAR_LIST " + " ".join(_n(x) for x in v) + " /end FIX_AXIS_PAR_LIST",
                    "      /end AXIS_DESCR"]
        if not a or "adresse" not in a or place is None:
            bilan["axes_sans_points"] += 1          # pas d'axe, ou axe non retrouvé dans le fichier : des indices
            cm = conversion(1.0, 0.0, "", 0)
            return [f"      /begin AXIS_DESCR FIX_AXIS NO_INPUT_QUANTITY {cm} {n} 0 {n - 1}",
                    f"        FIX_AXIS_PAR_DIST 0 1 {n}", "      /end AXIS_DESCR"]
        donnee = _type(a["taille"], a.get("signe"), a.get("flottant"))
        cm = conversion(a.get("facteur", 1.0), a.get("decalage", 0.0), a.get("unite"), a.get("decimales"))
        bas, haut = _bornes(a["taille"], a.get("signe"), a.get("flottant"), a.get("facteur", 1.0) or 1.0, a.get("decalage", 0.0) or 0.0)
        ident = (place, donnee, n, cm)
        if ident not in axes_ecrits:
            nom = noms(a.get("nom") or f"{carte['nom']}_{cle.upper()}", f"AXE_{place + base:X}")
            axes_ecrits[ident] = nom
            bilan["axes"] += 1
            corps.append(f"    /begin AXIS_PTS {nom} {_texte(a.get('desc'))} 0x{place + base:X} NO_INPUT_QUANTITY "
                         f"{agencement(donnee, 'x')} 0 {cm} {n} {_n(bas)} {_n(haut)}\n    /end AXIS_PTS")
        return [f"      /begin AXIS_DESCR COM_AXIS NO_INPUT_QUANTITY {cm} {n} {_n(bas)} {_n(haut)}",
                f"        AXIS_PTS_REF {axes_ecrits[ident]}", "      /end AXIS_DESCR"]

    a_verifier = set(a_verifier)
    for i, (c, p) in enumerate(zip(projet["cartes"], adresses)):
        if not p or p.get("adresse") is None or c["taille"] not in (1, 2, 4):
            continue
        masque = c.get("masque", 0)
        donnee = _type(c["taille"], c["signe"] and not masque, c.get("flottant"))
        facteur = c["facteur"] or 1.0
        cm = conversion(facteur, c["decalage"], c["unite"], c.get("decimales"))
        bas, haut = _bornes(c["taille"], c["signe"], c.get("flottant"), facteur, c["decalage"], masque)
        genre = "VALUE" if c["type"] == "valeur" or c["cols"] * c["rows"] == 1 else "MAP" if c["rows"] > 1 and c["cols"] > 1 else "CURVE"
        lignes = []
        if genre != "VALUE":                         # d'abord les axes : un AXIS_PTS doit précéder la carte qui le cite
            if genre == "MAP":
                lignes = axe(c, "x", c["cols"], p.get("x")) + axe(c, "y", c["rows"], p.get("y"))
            elif c["cols"] > 1:
                lignes = axe(c, "x", c["cols"], p.get("x"))
            else:                                    # une courbe rangée en hauteur : son seul axe est l'axe Y
                lignes = axe(c, "y", c["rows"], p.get("y"))
        nom = noms(c["nom"], f"CARTE_{p['adresse'] + base:X}")
        desc = c["desc"] + (" [position à vérifier]" if i in a_verifier else "")
        corps.append(f"    /begin CHARACTERISTIC {nom} {_texte(desc)} {genre} 0x{p['adresse'] + base:X} "
                     f"{agencement(donnee, 'z', bool(c.get('par_colonnes')) and genre == 'MAP')} 0 {cm} {_n(bas)} {_n(haut)}")
        if masque:
            corps.append(f"      BIT_MASK 0x{masque:X}")
        corps.extend(lignes)
        corps.append("    /end CHARACTERISTIC")
        bilan["cartes"] += 1
        for d in c.get("dossiers", []):
            par_dossier.setdefault(d, []).append(nom)

    gros = projet["gros_boutiste"]
    tete = ["ASAP2_VERSION 1 60", f"/begin PROJECT CARTO_MATCHER {_texte(titre)}",
            f"  /begin HEADER {_texte('Damos recalé par Carto Matcher')}", "  /end HEADER",
            f"  /begin MODULE DAMOS {_texte(titre)}",
            '    /begin MOD_COMMON ""', f"      BYTE_ORDER {'MSB_FIRST' if gros else 'MSB_LAST'}",
            "      ALIGNMENT_BYTE 1", "      ALIGNMENT_WORD 1", "      ALIGNMENT_LONG 1", "      ALIGNMENT_FLOAT32_IEEE 1",
            "    /end MOD_COMMON"]
    if taille_fichier:
        tete += ['    /begin MOD_PAR ""',
                 f'      /begin MEMORY_SEGMENT FICHIER "" DATA FLASH INTERN 0x{base:X} 0x{taille_fichier:X} -1 -1 -1 -1 -1',
                 "      /end MEMORY_SEGMENT", "    /end MOD_PAR"]
    for (donnee, role, par_colonnes), nom in agencements.items():
        tete.append(f"    /begin RECORD_LAYOUT {nom}\n      " + (f"AXIS_PTS_X 1 {donnee} INDEX_INCR DIRECT" if role == "x"
                    else f"FNC_VALUES 1 {donnee} {'COLUMN_DIR' if par_colonnes else 'ROW_DIR'} DIRECT") + "\n    /end RECORD_LAYOUT")
    for (facteur, decalage, unite, decimales), nom in conversions.items():
        tete.append(f'    /begin COMPU_METHOD {nom} "" RAT_FUNC "%{12 if decimales else 10}.{min(decimales, 6)}" {_texte(unite)}\n'
                    f"      COEFFS 0 1 {_n(-decalage)} 0 0 {_n(facteur)}\n    /end COMPU_METHOD")
    queue = []
    for d, liste in par_dossier.items():
        brut = (nom_dossier(d) if nom_dossier else "") or f"dossier {d}"
        court, _, long_ = brut.partition(":")
        queue.append(f"    /begin FUNCTION {noms('F_' + court.strip(), f'F_{d}')} {_texte(long_.strip().strip(chr(34)) or court)}\n"
                     "      /begin DEF_CHARACTERISTIC\n        " + "\n        ".join(" ".join(liste[k:k + 8]) for k in range(0, len(liste), 8))
                     + "\n      /end DEF_CHARACTERISTIC\n    /end FUNCTION")
        bilan["dossiers"] += 1
    texte = "\n".join(tete + corps + queue + ["  /end MODULE", "/end PROJECT", ""])
    return texte.encode("cp1252", "replace"), bilan
