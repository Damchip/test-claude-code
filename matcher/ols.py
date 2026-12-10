"""Lecture des projets WinOLS (.ols) : informations du véhicule, liste des cartes (Damos) et binaire embarqué.

Le format n'est pas documenté. La structure ci-dessous a été établie sur des projets « OLS 5.0 » (version de
format 479) et chaque enregistrement est vérifié en le lisant : un projet d'une autre version qui ne suit pas
cette structure est refusé avec un message clair, jamais lu de travers.

    en-tête      « WinOLS File », version, puis des textes (marque, modèle, moteur, calculateur, logiciel…)
    cartes       une suite d'enregistrements : description, nom, type (valeur / courbe / carte), dimensions,
                 taille des cellules, signe, unité, facteur, décalage, adresse, puis les deux axes
                 (unité, facteur, adresse dans le binaire OU valeurs fixes écrites dans le projet)
    dossiers     identifiant → nom
    binaire      à la fin du fichier (la taille est celle de la vue « Hexdump »)

Tous les nombres du projet sont en petit-boutiste ; l'ordre des octets DU BINAIRE est déduit des axes
(un axe se lit en valeurs croissantes dans un seul des deux ordres).
"""
import math
import struct

SIGNATURE = b"\x0b\x00\x00\x00WinOLS File\x00"
PREFIXE = bytes.fromhex("02000000020000000000000000")     # début de chaque enregistrement de carte
TYPES = {1: "hexdump", 2: "valeur", 3: "courbe", 4: "carte"}
TEXTE_MAX = 4096
CELLULES_MAX = 1 << 24
AXE_FIXE_MAX = 1 << 16

_I = struct.Struct("<i")
_D = struct.Struct("<d")
_9I = struct.Struct("<9i")
_10I = struct.Struct("<10i")
_5I = struct.Struct("<5i")


def _fini(v, defaut):
    """Un nombre utilisable (ni infini ni NaN : le projet en contient parfois, et ils ne passent pas en JSON)."""
    return v + 0.0 if math.isfinite(v) else defaut


class ErreurOls(ValueError):
    """Le fichier n'est pas un projet WinOLS lisible (message à montrer tel quel)."""


class _Lecteur:
    __slots__ = ("d", "o")

    def __init__(self, d, o=0):
        self.d, self.o = d, o

    def i(self):
        v = _I.unpack_from(self.d, self.o)[0]
        self.o += 4
        return v

    def u8(self):
        v = self.d[self.o]
        self.o += 1
        return v

    def f(self):
        v = _D.unpack_from(self.d, self.o)[0]
        self.o += 8
        return v

    def saut(self, n):
        self.o += n
        if self.o > len(self.d):
            raise ErreurOls("fin de fichier inattendue")

    def brut(self, n):
        v = self.d[self.o:self.o + n]
        if len(v) != n:
            raise ErreurOls("fin de fichier inattendue")
        self.o += n
        return v

    def texte(self):
        """Texte précédé de sa longueur. Une longueur négative est un marqueur « pas de texte »."""
        n = self.i()
        if n <= 0:
            return ""
        if n > TEXTE_MAX:
            raise ErreurOls(f"texte de {n} octets")
        return self.brut(n).decode("cp1252", "replace")


def _axe(r):
    a = {"desc": r.texte()}
    r.saut(12)
    a["unite"] = r.texte()
    a["facteur"], a["decalage"] = _fini(r.f(), 1.0), _fini(r.f(), 0.0)
    source, adresse, _, taille, _ = _5I.unpack_from(r.d, r.o)
    r.saut(20 + 14)
    a["decimales"] = max(0, r.i())
    r.saut(1)
    n = r.i()
    r.saut(4)
    if not 0 <= n <= AXE_FIXE_MAX:
        raise ErreurOls(f"axe : {n} octets de valeurs")
    fixes = r.brut(n)
    r.saut(4)
    a["nom"] = r.texte()
    r.saut(8)
    a["taille"] = taille if taille in (1, 2, 4) else 1
    if source == 1:                      # valeurs lues dans le binaire
        a["adresse"] = adresse
    elif n >= 4:                         # valeurs fixes écrites dans le projet (flottants)
        a["valeurs"] = [_fini(v, None) for v in struct.unpack_from(f"<{n // 4}f", fixes)]
    return a


def _carte(d, o):
    """Lit l'enregistrement qui commence à o. Renvoie (carte, position suivante). Lève ErreurOls / struct.error."""
    if d[o:o + 13] != PREFIXE:
        raise ErreurOls("début d'enregistrement absent")
    r = _Lecteur(d, o + 13)
    desc = r.texte()
    _, _, _, genre, _, taille, taille2, _, dossier = _9I.unpack_from(d, r.o)
    r.saut(36)
    nom = r.texte()
    r.texte()
    r.saut(13)
    r.saut(48 + 48)
    signe = r.brut(4)[1]
    cols, rows = r.i(), r.i()
    r.saut(8)
    decimales = r.i()
    r.texte()
    unite = r.texte()
    facteur, decalage = _fini(r.f(), 1.0), _fini(r.f(), 0.0)
    adr = _10I.unpack_from(d, r.o)
    r.saut(40)
    x, y = _axe(r), _axe(r)
    r.saut(141)
    if genre not in TYPES or taille not in (1, 2, 4) or taille != taille2:
        raise ErreurOls(f"type {genre} / taille {taille}")
    if not (1 <= cols <= CELLULES_MAX and 1 <= rows <= CELLULES_MAX):
        raise ErreurOls(f"dimensions {cols}×{rows}")
    carte = {"nom": nom, "desc": desc, "type": TYPES[genre], "cols": cols, "rows": rows, "taille": taille,
             "signe": bool(signe), "unite": unite, "facteur": facteur, "decalage": decalage,
             "decimales": max(0, decimales), "adresse": adr[0], "dossier": dossier,
             "dans_binaire": adr[6] == 0, "base": (adr[9] - adr[7]) & 0xFFFFFFFF}
    if carte["type"] in ("courbe", "carte"):
        carte["x"] = x
    if carte["type"] == "carte":
        carte["y"] = y
    return carte, r.o


def _debut_des_cartes(d):
    """Premier enregistrement : le premier préfixe à partir duquel trois enregistrements se lisent à la suite."""
    o = len(SIGNATURE)
    for _ in range(4096):
        o = d.find(PREFIXE, o)
        if o < 0:
            break
        try:
            p = o
            for _ in range(3):
                _, p = _carte(d, p)
                if d[p:p + 13] != PREFIXE:
                    break
            return o
        except (ErreurOls, struct.error, IndexError):
            o += 1
    return -1


def _infos(d):
    """Les textes de l'en-tête, dans l'ordre où WinOLS les écrit. Au mieux : un en-tête différent donne moins de champs."""
    champs = ("marque", "modele", "moteur", "annee", "carburant", "cylindree", "puissance", "boite", "memoire",
              "fabricant", "calculateur", "materiel", "", "logiciel")
    r = _Lecteur(d, len(SIGNATURE))
    infos = {}
    try:
        infos["format"] = r.i()
        r.saut(4)
        for champ in champs:
            n = _I.unpack_from(d, r.o)[0]
            if not 0 <= n <= 255:
                break
            t = r.texte()
            if not all(c.isprintable() for c in t):
                break
            if champ and t:
                infos[champ] = t.strip()
    except (ErreurOls, struct.error, IndexError):
        pass
    return infos


def _dossiers(d, o):
    """Noms des dossiers, après les cartes : identifiant, 4 octets, nom, 43 octets. Sans importance si illisible."""
    for depart in range(o, min(o + 64, len(d) - 8)):
        r, noms = _Lecteur(d, depart), {}
        try:
            while len(noms) < 5000:
                ident = r.i()
                r.saut(4)
                n = _I.unpack_from(d, r.o)[0]
                if not (0 <= ident < 100000 and 1 <= n <= 300):
                    break
                nom = r.texte()
                if not nom.isprintable() or d[r.o + 35:r.o + 39] != b"\xff\xff\xff\xff":
                    break
                r.saut(43)
                noms[ident] = nom
        except (ErreurOls, struct.error, IndexError):
            pass
        if len(noms) >= 2:
            return noms
    return {}


def valeurs(binaire, adresse, n, taille, gros_boutiste, signe=False):
    """n valeurs brutes lues dans le binaire, ou None si la zone sort du fichier."""
    if adresse < 0 or n < 0 or adresse + n * taille > len(binaire):
        return None
    code = {1: "B", 2: "H", 4: "I"}[taille]
    if signe:
        code = code.lower()
    return list(struct.unpack_from((">" if gros_boutiste else "<") + str(n) + code, binaire, adresse))


def _croissant(v):
    return len(v) >= 3 and all(a < b for a, b in zip(v, v[1:]))


def _vote_boutisme(binaire, axes):
    """Nombre d'axes strictement croissants dans chaque ordre d'octets : (petit-boutiste, gros-boutiste)."""
    votes = [0, 0]
    for adresse, n, taille in axes:
        for k, gros in enumerate((False, True)):
            v = valeurs(binaire, adresse, n, taille, gros)
            if v and (_croissant(v) or _croissant(valeurs(binaire, adresse, n, taille, gros, True))):
                votes[k] += 1
    return votes


def lire(d):
    """Lit un projet .ols. Renvoie {infos, cartes, dossiers, binaire, gros_boutiste, hors_binaire, base, axes_lus}.

    base : ce que WinOLS ajoute aux positions dans le binaire pour afficher ses adresses (0x800000 → « F362F0 »), ou 0.

    cartes : seulement celles qui pointent dans le binaire (les variables de mesure sont comptées dans hors_binaire)."""
    if not d.startswith(SIGNATURE):
        raise ErreurOls("Ce fichier n'est pas un projet WinOLS (.ols).")
    infos = _infos(d)
    o = _debut_des_cartes(d)
    if o < 0:
        raise ErreurOls("Projet WinOLS d'un format non reconnu"
                        + (f" (version {infos['format']})" if infos.get("format") else "")
                        + " : la liste des cartes n'a pas pu être lue.")
    toutes, taille_binaire = [], 0
    while d[o:o + 13] == PREFIXE:
        try:
            carte, o = _carte(d, o)
        except (ErreurOls, struct.error, IndexError):
            break
        if carte["type"] == "hexdump":
            taille_binaire = max(taille_binaire, carte["cols"] * carte["rows"] * carte["taille"])
        else:
            toutes.append(carte)
    bases = {}
    for c in toutes:
        base = c.pop("base")
        if c["dans_binaire"]:
            bases[base] = bases.get(base, 0) + 1
    base = max(bases, key=bases.get) if bases else 0
    cartes = [c for c in toutes if c.pop("dans_binaire")]
    fin = max((c["adresse"] + c["cols"] * c["rows"] * c["taille"] for c in cartes), default=0)
    taille_binaire = taille_binaire or fin
    if not cartes or not 0 < taille_binaire <= len(d) - o or fin > taille_binaire:
        raise ErreurOls("Projet WinOLS sans carte ou sans binaire lisible.")

    axes = []
    for c in cartes:
        for cle, n in (("x", c["cols"]), ("y", c["rows"])):
            a = c.get(cle)
            if a and "adresse" in a and n >= 4 and a["taille"] > 1:
                axes.append((a["adresse"], n, a["taille"]))
    axes = axes[:800]
    # Le binaire est à la fin du fichier ; un projet à plusieurs versions les empile : on garde celle où les axes se lisent.
    meilleur = (-1, None, True)
    for k in range(1, 5):
        debut = len(d) - k * taille_binaire
        if debut < o:
            break
        binaire = d[debut:debut + taille_binaire]
        petit, gros = _vote_boutisme(binaire, axes)
        if max(petit, gros) > meilleur[0]:
            meilleur = (max(petit, gros), binaire, gros >= petit)
        if not axes or meilleur[0] >= 0.5 * len(axes):
            break
    score, binaire, gros_boutiste = meilleur
    if axes and score < max(2, 0.2 * len(axes)):
        raise ErreurOls("Le binaire contenu dans le projet n'a pas pu être situé (les axes des cartes ne s'y lisent pas).")
    for c in cartes:
        for cle, n in (("x", c["cols"]), ("y", c["rows"])):
            a = c.get(cle)
            if a and "adresse" in a:
                v = valeurs(binaire, a["adresse"], n, a["taille"], gros_boutiste)
                s = valeurs(binaire, a["adresse"], n, a["taille"], gros_boutiste, True)
                a["signe"] = bool(v and s and not _croissant(v) and _croissant(s))
    return {"infos": infos, "cartes": cartes, "dossiers": _dossiers(d, o), "binaire": binaire,
            "gros_boutiste": gros_boutiste, "hors_binaire": len(toutes) - len(cartes),
            "base": base if 0 < base <= 0xFFFFFFFF else 0,
            "axes_lus": (score, len(axes))}
