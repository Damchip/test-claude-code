"""Lecture d'une description A2L (ASAP2, ASAM MCD-2 MC) avec la mémoire qu'elle décrit.

Un fichier .a2l est le « Damos » au format ouvert : pour chaque calibration, son nom, sa description, son adresse dans
le calculateur, la forme de ses données et la conversion en valeur réelle. Il ne contient pas les octets : ceux-ci
viennent d'un fichier de mémoire (HEX, S-Record ou binaire) donné avec lui.

On en tire le même « projet » que matcher.ols : {infos, cartes, dossiers, binaire, gros_boutiste, base, …}, où
« adresse » est une position dans l'image de la mémoire et « base » l'adresse du calculateur de son premier octet.

Ce qui est repris : VALUE, CURVE, MAP et VAL_BLK ; axes communs (COM_AXIS, AXIS_PTS), axes rangés avec la carte
(STD_AXIS) et axes calculés (FIX_AXIS) ; conversions linéaires (RAT_FUNC, LINEAR, IDENTICAL) et tables de textes
(TAB_VERB, valeur brute) ; masques de bits ; nombres à virgule sur 32 bits. Le reste (ASCII, CUBOID, pointeurs,
entiers sur 64 bits, conversions non linéaires…) est compté et laissé de côté, jamais lu de travers.
"""
import re
import struct

TYPES_DONNEES = {  # nom : (octets, signé, à virgule)
    "UBYTE": (1, False, False), "SBYTE": (1, True, False), "UWORD": (2, False, False), "SWORD": (2, True, False),
    "ULONG": (4, False, False), "SLONG": (4, True, False), "FLOAT32_IEEE": (4, False, True),
    "A_UINT64": (8, False, False), "A_INT64": (8, True, False), "FLOAT64_IEEE": (8, False, True),
    "FLOAT16_IEEE": (2, False, True),
}
ALIGNEMENTS = {"ALIGNMENT_BYTE": 1, "ALIGNMENT_WORD": 2, "ALIGNMENT_LONG": 4, "ALIGNMENT_FLOAT32_IEEE": 4,
               "ALIGNMENT_FLOAT64_IEEE": 8, "ALIGNMENT_INT64": 8, "ALIGNMENT_FLOAT16_IEEE": 2}
# composants d'un RECORD_LAYOUT qui occupent une donnée : mot-clé -> rôle
COMPOSANTS = {"FNC_VALUES": "z", "AXIS_PTS_X": "x", "AXIS_PTS_Y": "y", "NO_AXIS_PTS_X": "nx", "NO_AXIS_PTS_Y": "ny"}
CELLULES_MAX = 1 << 20

_BLOC = {}
_JETON = re.compile(r'"(?:[^"\\]|\\.|"")*"|\S+')
_COMMENTAIRE = re.compile(r'("(?:[^"\\]|\\.|"")*")|/\*.*?\*/|//[^\n]*', re.S)


class ErreurA2l(ValueError):
    """Message à montrer tel quel."""


def est_a2l(contenu):
    debut = contenu[:65536]
    return b"ASAP2_VERSION" in debut or (b"/begin" in debut and b"PROJECT" in debut)


def _blocs(texte, nom):
    """Le contenu de chaque bloc /begin nom … /end nom, découpé en jetons (commentaires retirés)."""
    motif = _BLOC.get(nom) or _BLOC.setdefault(nom, re.compile(r"/begin\s+%s\b(.*?)/end\s+%s\b" % (nom, nom), re.S))
    for m in motif.finditer(texte):
        corps = m.group(1)
        if "/*" in corps or "//" in corps:
            corps = _COMMENTAIRE.sub(lambda c: c.group(1) or " ", corps)
        yield _JETON.findall(corps)


def _texte(jeton):
    return jeton[1:-1].replace('""', '"').replace('\\"', '"') if jeton[:1] == '"' else jeton


def _entier(jeton):
    return int(jeton, 0)


def _nombre(jeton):
    try:
        return float(jeton)
    except ValueError:
        return float(int(jeton, 0))


def _apres(jetons, mot, n=1, defaut=None):
    """Les n jetons qui suivent le mot-clé, ou defaut."""
    try:
        i = jetons.index(mot)
    except ValueError:
        return defaut
    v = jetons[i + 1:i + 1 + n]
    return (v[0] if n == 1 else v) if len(v) == n else defaut


def _sous_blocs(jetons, nom):
    """Les sous-blocs /begin nom … /end nom d'une liste de jetons."""
    out, i = [], 0
    while i < len(jetons) - 1:
        if jetons[i] == "/begin" and jetons[i + 1] == nom:
            j = i + 2
            while j < len(jetons) - 1 and not (jetons[j] == "/end" and jetons[j + 1] == nom):
                j += 1
            out.append(jetons[i + 2:j])
            i = j + 2
        else:
            i += 1
    return out


def _sans_sous_blocs(jetons):
    """Les jetons du niveau courant, sans ceux des sous-blocs (IF_DATA, ANNOTATION, AXIS_DESCR…)."""
    out, niveau, i = [], 0, 0
    while i < len(jetons):
        if jetons[i] == "/begin":
            niveau += 1
            i += 2
            continue
        if jetons[i] == "/end":
            niveau = max(0, niveau - 1)
            i += 2
            continue
        if not niveau:
            out.append(jetons[i])
        i += 1
    return out


def _conversions(texte):
    """COMPU_METHOD : nom -> (facteur, décalage, unité, décimales, exploitable).

    La norme écrit brut = f(réel) avec f(x) = (a·x² + b·x + c) / (d·x² + e·x + f) ; quand c'est une droite
    (a = d = e = 0), réel = brut·f/b − c/b."""
    out = {}
    for j in _blocs(texte, "COMPU_METHOD"):
        if len(j) < 5:
            continue
        nom, genre, forme, unite = j[0], j[2], _texte(j[3]), _texte(j[4])
        m = re.search(r"\.(\d+)", forme)
        decimales = min(int(m.group(1)), 6) if m else 0
        facteur, decalage, ok = 1.0, 0.0, True
        try:
            if genre == "RAT_FUNC":
                a, b, c, d, e, f = (_nombre(x) for x in _apres(j, "COEFFS", 6))
                if a or d or e or not b or not f:
                    ok = False
                else:
                    facteur, decalage = f / b, -c / b
            elif genre == "LINEAR":
                facteur, decalage = (_nombre(x) for x in _apres(j, "COEFFS_LINEAR", 2))
            elif genre not in ("IDENTICAL", "TAB_VERB", "NO_COMPU_METHOD"):
                ok = False                      # TAB_INTP, TAB_NOINTP, FORM : pas une droite
        except (TypeError, ValueError):
            ok = False
        out[nom] = (facteur + 0.0, decalage + 0.0, unite if unite not in ("-", "") else "", decimales, ok)
    return out


def _agencements(texte):
    """RECORD_LAYOUT : nom -> liste triée de (position, rôle, type de donnée, sens) ou None si inexploitable."""
    out = {}
    for j in _blocs(texte, "RECORD_LAYOUT"):
        if not j:
            continue
        nom, composants, ok, fixes, i = j[0], [], True, {}, 1
        while i < len(j):
            mot = j[i]
            if mot in COMPOSANTS:
                role = COMPOSANTS[mot]
                try:
                    position, donnee = _entier(j[i + 1]), j[i + 2]
                except (IndexError, ValueError):
                    ok = False
                    break
                if role in ("nx", "ny"):
                    composants.append((position, role, donnee, ""))
                    i += 3
                else:
                    sens, acces = (j[i + 3], j[i + 4]) if i + 4 < len(j) else ("", "")
                    if acces != "DIRECT" or (role != "z" and sens != "INDEX_INCR"):
                        ok = False              # pointeur, ou axe rangé à rebours
                    composants.append((position, role, donnee, sens))
                    i += 5
            elif mot in ("FIX_NO_AXIS_PTS_X", "FIX_NO_AXIS_PTS_Y"):
                try:
                    fixes["x" if mot.endswith("X") else "y"] = _entier(j[i + 1])
                except (IndexError, ValueError):
                    ok = False
                i += 2
            elif mot in ALIGNEMENTS:
                i += 2
            elif mot == "STATIC_RECORD_LAYOUT":
                fixes["statique"] = True
                i += 1
            elif mot == "RESERVED":
                try:
                    composants.append((_entier(j[i + 1]), "reserve", {"BYTE": "UBYTE", "WORD": "UWORD", "LONG": "ULONG"}[j[i + 2]], ""))
                except (IndexError, ValueError, KeyError):
                    ok = False
                i += 3
            else:
                ok = False                      # décalages, adresses indirectes, axes à pas calculé… : non pris en charge
                break
        if ok and all(c[2] in TYPES_DONNEES for c in composants) and any(c[1] in ("z", "x") for c in composants):
            out[nom] = (sorted(composants), fixes)
        else:
            out[nom] = None
    return out


def zones(contenu):
    """Adresses de début des zones de mémoire annoncées (MEMORY_SEGMENT), les données de calibration d'abord."""
    texte = contenu.decode("latin-1")
    out = []
    for j in _blocs(texte, "MEMORY_SEGMENT"):
        try:
            i = next(k for k, x in enumerate(j) if x in ("DATA", "CODE", "RESERVED", "OFFLINE_DATA", "CALIBRATION_VARIABLES", "VARIABLES", "SERAM", "EXCLUDE_FROM_FLASH"))
            out.append((0 if j[i] == "DATA" else 1 if j[i] == "CODE" else 2, _entier(j[i + 3])))
        except (StopIteration, IndexError, ValueError):
            continue
    return [a for _, a in sorted(set(out)) if a]


class _Lecture:
    def __init__(self, texte, base, memoire):
        self.base, self.memoire = base, memoire
        commun = next(_blocs(texte, "MOD_COMMON"), [])
        self.gros = _apres(commun, "BYTE_ORDER", 1, "MSB_FIRST") in ("MSB_FIRST", "BIG_ENDIAN")
        # « MSB_LAST » chez certains éditeurs veut dire Intel, chez d'autres Motorola : la norme dit LITTLE pour MSB_LAST
        self.alignements = {"UBYTE": 1, "SBYTE": 1}
        for mot, defaut in ALIGNEMENTS.items():
            try:
                v = max(1, _entier(_apres(commun, mot, 1, str(defaut))))
            except ValueError:
                v = defaut
            for donnee, (octets, _, virgule) in TYPES_DONNEES.items():
                if (mot, octets, virgule) in (("ALIGNMENT_BYTE", 1, False), ("ALIGNMENT_WORD", 2, False), ("ALIGNMENT_LONG", 4, False),
                                              ("ALIGNMENT_FLOAT32_IEEE", 4, True), ("ALIGNMENT_FLOAT64_IEEE", 8, True),
                                              ("ALIGNMENT_INT64", 8, False), ("ALIGNMENT_FLOAT16_IEEE", 2, True)):
                    self.alignements[donnee] = v
        self.conversions = _conversions(texte)
        self.agencements = _agencements(texte)
        self.raisons = {}

    def refus(self, raison):
        self.raisons[raison] = self.raisons.get(raison, 0) + 1

    def lire(self, adresse, donnee):
        """La valeur entière rangée à cette adresse du calculateur, ou None."""
        octets, signe, virgule = TYPES_DONNEES[donnee]
        o = adresse - self.base
        if virgule or o < 0 or o + octets > len(self.memoire):
            return None
        return int.from_bytes(self.memoire[o:o + octets], "big" if self.gros else "little", signed=signe)

    def placer(self, nom_agencement, adresse, nx_max, ny_max, cellules):
        """Positions des composants d'un enregistrement posé à « adresse ».

        Renvoie {rôle: (adresse, type de donnée, sens)} plus « nx » / « ny » réels, ou None si inexploitable."""
        agencement = self.agencements.get(nom_agencement)
        if not agencement:
            return None
        composants, fixes = agencement
        nx, ny = fixes.get("x", nx_max), fixes.get("y", ny_max)
        out, a = {}, adresse
        for _, role, donnee, sens in composants:
            pas = self.alignements.get(donnee, 1)
            a += -a % pas
            octets = TYPES_DONNEES[donnee][0]
            if role in ("nx", "ny"):
                n = self.lire(a, donnee)
                maxi = nx_max if role == "nx" else ny_max
                if n is not None and 1 <= n <= max(maxi, 1):
                    if role == "nx":
                        nx = n
                    else:
                        ny = n
                elif "statique" not in fixes:
                    return None                 # nombre de points illisible : la suite de l'enregistrement est inconnue
                a += octets
                continue
            if role == "reserve":
                a += octets
                continue
            compte = {"x": nx_max if "statique" in fixes else nx, "y": ny_max if "statique" in fixes else ny}.get(role)
            if role == "z":
                compte = cellules(nx_max, ny_max) if "statique" in fixes else cellules(nx, ny)
            out[role] = (a, donnee, sens)
            a += octets * compte
        out["nx"], out["ny"] = nx, ny
        return out

    def conversion(self, nom):
        return self.conversions.get(nom) or (1.0, 0.0, "", 0, nom in ("NO_COMPU_METHOD", ""))


def _axe_commun(L, texte):
    """AXIS_PTS : nom -> {adresse, type de donnée, conversion, points, desc} (ou None si inexploitable)."""
    out = {}
    for j in _blocs(texte, "AXIS_PTS"):
        if len(j) < 9:
            continue
        try:
            nom, desc, adresse, agencement, conversion, maxi = j[0], _texte(j[1]), _entier(j[2]), j[4], j[6], _entier(j[7])
        except ValueError:
            continue
        plat = _sans_sous_blocs(j)
        if _apres(plat, "DEPOSIT", 1, "ABSOLUTE") != "ABSOLUTE" or "BYTE_ORDER" in plat:
            out[nom] = None                     # écarts entre points, ou ordre d'octets propre : non pris en charge
            continue
        place = L.placer(agencement, adresse, maxi, 1, lambda nx, ny: 0)
        if not place or "x" not in place:
            out[nom] = None
            continue
        a, donnee, _ = place["x"]
        out[nom] = {"adresse": a, "donnee": donnee, "conversion": conversion, "points": place["nx"], "desc": desc}
    return out


def _axe(L, descr, communs, n, adresse_rangee=None):
    """Un axe au format de matcher.ols à partir d'un AXIS_DESCR. Renvoie (axe, nombre de points) ; axe None = sans valeurs."""
    genre, grandeur, conversion = descr[0], descr[1], descr[2]
    facteur, decalage, unite, decimales, ok = L.conversion(conversion)
    base = {"desc": grandeur if grandeur != "NO_INPUT_QUANTITY" else "", "unite": unite, "facteur": facteur if ok else 1.0,
            "decalage": decalage if ok else 0.0, "decimales": decimales, "nom": ""}
    if genre == "COM_AXIS":
        ref = communs.get(_apres(descr, "AXIS_PTS_REF", 1, ""))
        if not ref:
            return None, n
        f2, d2, u2, dec2, ok2 = L.conversion(ref["conversion"])
        octets, signe, virgule = TYPES_DONNEES[ref["donnee"]]
        if octets not in (1, 2, 4) or (virgule and octets != 4):
            return None, ref["points"]
        axe = dict(base, adresse=ref["adresse"] - L.base, taille=octets, signe=signe, nom=_apres(descr, "AXIS_PTS_REF", 1, ""),
                   facteur=f2 if ok2 else 1.0, decalage=d2 if ok2 else 0.0, unite=u2 or unite, decimales=dec2,
                   desc=ref["desc"] or base["desc"])
        if virgule:
            axe["flottant"], axe["signe"] = True, False
        return axe, ref["points"]
    if genre == "STD_AXIS" and adresse_rangee:
        a, donnee = adresse_rangee
        octets, signe, virgule = TYPES_DONNEES[donnee]
        if octets not in (1, 2, 4) or (virgule and octets != 4):
            return None, n
        axe = dict(base, adresse=a - L.base, taille=octets, signe=signe)
        if virgule:
            axe["flottant"], axe["signe"] = True, False
        return axe, n
    if genre == "FIX_AXIS":
        try:
            if "FIX_AXIS_PAR_DIST" in descr:
                debut, pas, points = (_nombre(x) for x in _apres(descr, "FIX_AXIS_PAR_DIST", 3))
                brutes = [debut + i * pas for i in range(int(points))]
            elif "FIX_AXIS_PAR_LIST" in descr:
                brutes = [_nombre(x) for x in _sous_blocs(descr, "FIX_AXIS_PAR_LIST")[0]] if _sous_blocs(descr, "FIX_AXIS_PAR_LIST") else []
            elif "FIX_AXIS_PAR" in descr:
                debut, decale, points = (_nombre(x) for x in _apres(descr, "FIX_AXIS_PAR", 3))
                brutes = [debut + i * 2 ** decale for i in range(int(points))]
            else:
                return None, n
        except (TypeError, ValueError, OverflowError):
            return None, n
        if not brutes or len(brutes) > 4096:
            return None, n
        axe = dict(base, taille=4, valeurs=[v * base["facteur"] + base["decalage"] for v in brutes], facteur=1.0, decalage=0.0)
        return axe, len(brutes)
    return None, n                              # CURVE_AXIS, RES_AXIS : axe sans valeurs


def lire(contenu, base, memoire):
    """Lit une description A2L et la mémoire qu'elle décrit (image à plat dont le premier octet est à l'adresse « base »).

    Renvoie le projet. Lève ErreurA2l (message lisible)."""
    if not est_a2l(contenu):
        raise ErreurA2l("Ce fichier n'est pas une description A2L.")
    texte = contenu.decode("utf-8-sig") if contenu[:3] == b"\xef\xbb\xbf" else contenu.decode("latin-1")
    L = _Lecture(texte, base, memoire)
    communs = _axe_commun(L, texte)

    # dossiers : les fonctions du logiciel (FUNCTION), chacune avec les calibrations qu'elle définit
    dossiers, de_la_fonction, numero = {}, {}, {}
    for j in _blocs(texte, "FUNCTION"):
        if not j:
            continue
        ident = numero.setdefault(j[0], len(numero) + 10)
        desc = _texte(j[1]) if len(j) > 1 and j[1][:1] == '"' else ""
        dossiers[ident] = f'{j[0]}: "{desc}"' if desc else j[0]
        for liste in _sous_blocs(j, "DEF_CHARACTERISTIC"):
            for nom in liste:
                de_la_fonction.setdefault(nom, []).append(ident)

    cartes, annoncees, hors = [], 0, 0
    for j in _blocs(texte, "CHARACTERISTIC"):
        annoncees += 1
        if len(j) < 9:
            L.refus("description incomplète")
            continue
        try:
            nom, desc, genre, adresse, agencement, conversion = j[0], _texte(j[1]), j[2], _entier(j[3]), j[4], j[6]
        except ValueError:
            L.refus("description incomplète")
            continue
        if genre not in ("VALUE", "CURVE", "MAP", "VAL_BLK"):
            L.refus(f"type {genre}")
            continue
        plat = _sans_sous_blocs(j)
        if "BYTE_ORDER" in plat:
            L.refus("ordre des octets propre à la calibration")
            continue
        descrs = _sous_blocs(j, "AXIS_DESCR")
        if (genre == "CURVE" and len(descrs) != 1) or (genre == "MAP" and len(descrs) != 2):
            L.refus("axes manquants")
            continue
        try:
            maxis = [_entier(d[3]) for d in descrs] if genre in ("CURVE", "MAP") else []
            if genre == "VAL_BLK":
                dims = _apres(plat, "MATRIX_DIM", 3)
                if dims:
                    dims = [_entier(x) for x in dims]
                    maxis = [dims[0], dims[1]] if dims[1] > 1 and dims[2] <= 1 else [dims[0] * max(dims[1], 1) * max(dims[2], 1)]
                else:
                    maxis = [_entier(_apres(plat, "NUMBER", 1, "1"))]
        except (ValueError, IndexError, TypeError):
            L.refus("dimensions illisibles")
            continue
        nx_max = maxis[0] if maxis else 1
        ny_max = maxis[1] if len(maxis) > 1 else 1
        if not (1 <= nx_max <= 65536 and 1 <= ny_max <= 65536 and nx_max * ny_max <= CELLULES_MAX):
            L.refus("dimensions illisibles")
            continue
        place = L.placer(agencement, adresse, nx_max, ny_max, lambda nx, ny: nx * ny)
        if not place or "z" not in place:
            L.refus("rangement non pris en charge" if agencement in L.agencements else "rangement inconnu")
            continue
        a, donnee, sens = place["z"]
        octets, signe, virgule = TYPES_DONNEES[donnee]
        if octets not in (1, 2, 4) or (virgule and octets != 4):
            L.refus(f"cellules {donnee}")
            continue
        facteur, decalage, unite, decimales, ok = L.conversion(conversion)
        if not ok:
            L.refus("conversion non linéaire")
            continue
        nx, ny = place["nx"], place["ny"]
        # les axes communs peuvent avoir moins de points que le maximum annoncé
        axes = []
        for k, d in enumerate(descrs if genre in ("CURVE", "MAP") else []):
            rangee = place.get("xy"[k])
            axe, n = _axe(L, d, communs, (nx, ny)[k], rangee[:2] if rangee else None)
            axes.append(axe)
            if d[0] == "COM_AXIS" and axe and 1 <= n <= (nx_max, ny_max)[k]:
                if k == 0:
                    nx = n
                else:
                    ny = n
        position = a - base
        if position < 0 or position + nx * ny * octets > len(memoire):
            hors += 1
            continue
        carte = {"nom": nom, "desc": desc, "type": {"VALUE": "valeur", "CURVE": "courbe", "MAP": "carte"}.get(genre, "courbe"),
                 "cols": nx, "rows": ny, "taille": octets, "signe": signe and not virgule, "unite": _texte(_apres(plat, "PHYS_UNIT", 1, "")) or unite,
                 "facteur": facteur, "decalage": decalage, "decimales": decimales, "adresse": position,
                 "dossiers": de_la_fonction.get(nom) or [numero[f] for liste in _sous_blocs(j, "FUNCTION_LIST") for f in liste if f in numero] or [0]}
        carte["dossier"] = carte["dossiers"][0]
        if genre == "VAL_BLK":
            carte["type"] = "carte" if ny > 1 else "courbe" if nx > 1 else "valeur"
        if virgule:
            carte["flottant"] = True
        masque = _apres(plat, "BIT_MASK", 1)
        if masque is not None:
            try:
                masque = _entier(masque) & ((1 << (8 * octets)) - 1)
            except ValueError:
                masque = 0
            if masque and masque != (1 << (8 * octets)) - 1 and not virgule:
                carte["masque"] = masque
        if carte["type"] == "carte" and sens == "COLUMN_DIR":
            carte["par_colonnes"] = True        # rangée colonne par colonne : pour chaque point de X, tous les points de Y
        if carte["type"] in ("courbe", "carte"):
            carte["x"] = axes[0] if axes and axes[0] else {"desc": "", "unite": "", "facteur": 1.0, "decalage": 0.0, "decimales": 0, "nom": "", "taille": 1}
        if carte["type"] == "carte":
            carte["y"] = axes[1] if len(axes) > 1 and axes[1] else {"desc": "", "unite": "", "facteur": 1.0, "decalage": 0.0, "decimales": 0, "nom": "", "taille": 1}
        for k in ("x", "y"):                    # un axe hors de l'image : on garde la carte, sans les valeurs de cet axe
            axe = carte.get(k)
            if axe and "adresse" in axe and not (0 <= axe["adresse"] and axe["adresse"] + (nx, ny)[k == "y"] * axe["taille"] <= len(memoire)):
                del axe["adresse"]
        cartes.append(carte)
    if not annoncees:
        raise ErreurA2l("Cette description A2L ne contient aucune calibration (CHARACTERISTIC).")
    if not cartes:
        raise ErreurA2l("Aucune calibration de cette description A2L ne tombe dans le fichier de mémoire donné : "
                        "ce n'est sans doute pas le fichier qui va avec.")

    # Les axes d'une vraie calibration sont croissants : s'ils ne le sont pas, la mémoire donnée n'est pas la bonne
    # (ou ne commence pas à l'adresse supposée).
    croissants = total = 0
    ordre = ">" if L.gros else "<"
    for carte in cartes:
        if total >= 800:
            break
        for k, n in (("x", carte["cols"]), ("y", carte["rows"])):
            axe = carte.get(k)
            if axe and "adresse" in axe and n >= 4:
                code = "f" if axe.get("flottant") else {1: "B", 2: "H", 4: "I"}[axe["taille"]]
                v = struct.unpack_from(ordre + str(n) + (code.lower() if axe.get("signe") else code), memoire, axe["adresse"])
                total += 1
                croissants += all(a < b for a, b in zip(v, v[1:]))

    module = next(_blocs(texte, "MOD_PAR"), [])
    plat = _sans_sous_blocs(module)
    projet_a2l = re.search(r"/begin\s+PROJECT\s+(\S+)", texte)
    infos = {"format": "A2L " + ".".join(re.search(r"ASAP2_VERSION\s+(\d+)\s+(\d+)", texte).groups()) if re.search(r"ASAP2_VERSION\s+(\d+)\s+(\d+)", texte) else "A2L"}
    for cle, mot in (("marque", "CUSTOMER"), ("fabricant", "SUPPLIER"), ("calculateur", "CPU_TYPE"), ("logiciel", "EPK")):
        v = _texte(_apres(plat, mot, 1, "")).strip()
        if v:
            infos[cle] = v[:80]
    if "logiciel" not in infos and projet_a2l:
        infos["logiciel"] = projet_a2l.group(1)[:80]
    dossiers[0] = "Sans fonction"
    return {"infos": infos, "cartes": cartes, "dossiers": dossiers, "binaire": memoire, "gros_boutiste": L.gros,
            "hors_binaire": hors, "base": base, "annoncees": annoncees, "lues": annoncees, "ignorees": sum(L.raisons.values()),
            "raisons": dict(sorted(L.raisons.items(), key=lambda x: -x[1])), "potentielles": 0,
            "axes_lus": (croissants, total)}
