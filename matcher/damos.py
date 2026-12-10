"""Retrouver les cartes d'un Damos (projet WinOLS lu par matcher.ols) dans un autre fichier du même calculateur.

D'une version de logiciel à l'autre, la calibration est réorganisée par blocs : une carte garde ses voisines
mais le bloc entier change d'adresse. On retrouve donc chaque élément (données d'une carte, axe, valeur seule) :

  1. au décalage des éléments voisins déjà retrouvés, en comparant l'élément ET les octets qui l'entourent ;
  2. sinon en cherchant ses octets (avec leur entourage) dans le fichier cible — une seule occurrence fait foi ;
  3. sinon par son entourage seul (avant / après) : la carte est là, ses valeurs ont changé ;
  4. sinon, si ses valeurs ressemblent nettement à celles du Damos au décalage d'un voisin, il est retrouvé ;
     s'il est serré entre deux éléments retrouvés au même décalage, sa position est déduite.

Rien n'est inventé : un élément qui ne remplit aucune de ces conditions est « introuvable ».
"""
import math
import time
from operator import eq

from . import ols

CONTEXTE = 16            # octets comparés de chaque côté d'un élément
MARGE_ZONE = 0x80000     # la recherche se fait autour de la zone des cartes du Damos
VOISINAGE = 4096         # distance maximale d'un voisin dont on essaie le décalage (la ressemblance tranche)
SERRE = 64               # distance maximale des DEUX voisins pour déduire une position sans autre preuve
DELTAS_RECENTS = 6
OCCURRENCES_MAX = 6
CELLULES_COMPAREES = 2048
BUDGET_S = 45            # au-delà, on arrête de chercher dans tout le fichier (les comparaisons locales continuent)
SONDAGE = 200            # éléments essayés avant de chercher dans un fichier entier qui n'a peut-être aucun rapport

IDENTIQUE, MODIFIEE, DEDUITE, INTROUVABLE = "identique", "modifiee", "deduite", "introuvable"
LIBELLES = {IDENTIQUE: "identique", MODIFIEE: "valeurs différentes", DEDUITE: "position déduite", INTROUVABLE: "introuvable"}


def _plat(b):
    """Trop peu varié pour prouver quoi que ce soit (remplissage, zéros, plateau) : moins de 3 changements de valeur."""
    return len(b) - 1 - sum(map(eq, b, b[1:])) < 3


def _croissant(v):
    return all(a < b for a, b in zip(v, v[1:]))


def _correlation(a, b):
    n = len(a)
    ma, mb = sum(a) / n, sum(b) / n
    va = sum((x - ma) ** 2 for x in a)
    vb = sum((y - mb) ** 2 for y in b)
    if not va or not vb:
        return 0.0
    return sum((x - ma) * (y - mb) for x, y in zip(a, b)) / (va * vb) ** 0.5


class _Recherche:
    def __init__(self, src, dst, zone_src, zone_dst, gros_boutiste, fin=None):
        self.src, self.dst, self.gros = src, dst, gros_boutiste
        self.slo, self.shi = max(0, zone_src[0]), min(len(src), zone_src[1])
        self.lo, self.hi = max(0, zone_dst[0]), min(len(dst), zone_dst[1])
        self.fin = fin if fin is not None else time.monotonic() + BUDGET_S
        self.recents = [0]
        self.blocs = {}                  # (adresse, longueur) -> (décalage, statut, confiance) | None
        self.tailles = {}                # (adresse, longueur) -> taille d'une cellule

    # -- les valeurs à cet endroit ressemblent-elles à celles du Damos ? --------------------------
    def ressemblance(self, a, n, taille, delta):
        """(part de cellules égales, corrélation, plausible) entre le Damos et la cible décalée de delta.

        Plausible : assez de cellules égales, ou des valeurs qui évoluent ensemble ; un axe (valeurs croissantes
        dans le Damos) doit rester croissant. Une valeur seule ne se juge pas : plausible par défaut."""
        t = a + delta
        if t < 0 or t + n > len(self.dst):
            return 0.0, 0.0, False
        cellules = min(n // taille, CELLULES_COMPAREES)
        if cellules < 3:
            return (1.0 if self.src[a:a + n] == self.dst[t:t + n] else 0.0), 0.0, True
        u = ols.valeurs(self.src, a, cellules, taille, self.gros)
        v = ols.valeurs(self.dst, t, cellules, taille, self.gros)
        egales = sum(1 for x, y in zip(u, v) if x == y) / cellules
        if _croissant(u) or _croissant(ols.valeurs(self.src, a, cellules, taille, self.gros, True)):
            ok = _croissant(v) or _croissant(ols.valeurs(self.dst, t, cellules, taille, self.gros, True))
            return egales, 1.0 if ok else 0.0, ok
        c = _correlation(u, v)
        return egales, c, egales >= 0.3 or c >= 0.6

    # -- comparaison à un décalage donné ---------------------------------------------------------
    def _compare(self, a, n, delta):
        """(élément égal, octets égaux à la suite juste avant, juste après, fenêtre égale assez variée)."""
        src, dst = self.src, self.dst
        t = a + delta
        if t < 0 or t + n > len(dst):
            return None
        g = 0
        while g < CONTEXTE and a - g > 0 and t - g > 0 and src[a - g - 1] == dst[t - g - 1]:
            g += 1
        d = 0
        fa, ft = a + n, t + n
        while d < CONTEXTE and fa + d < len(src) and ft + d < len(dst) and src[fa + d] == dst[ft + d]:
            d += 1
        egal = src[a:a + n] == dst[t:t + n]
        fenetre = src[a - g:a] + (src[a:a + n] if egal else b"") + src[fa:fa + d]
        return egal, g, d, not _plat(fenetre)

    def _au_decalage(self, a, n, taille, delta):
        r = self._compare(a, n, delta)
        if r is None:
            return None
        egal, g, d, varie = r
        if egal:
            if g + n + d >= 8 and varie:
                return delta, IDENTIQUE, 100 if g + d >= CONTEXTE or (n >= 8 and g + d >= 8) else 90
            return None
        if g >= 6 and d >= 6 and varie and self.ressemblance(a, n, taille, delta)[2]:
            return delta, MODIFIEE, 85 if g + d >= 2 * CONTEXTE else 75
        return None

    # -- recherche dans le fichier cible ---------------------------------------------------------
    def _unique(self, motif, attendu=None):
        """Position de la seule occurrence ; s'il y en a plusieurs, celle qui tombe à un décalage déjà vu."""
        if len(motif) < 8 or _plat(motif) or time.monotonic() > self.fin:
            return None
        pos, i = [], self.dst.find(motif, self.lo, self.hi)
        while i >= 0 and len(pos) <= OCCURRENCES_MAX:
            pos.append(i)
            i = self.dst.find(motif, i + 1, self.hi)
        if len(pos) > 1 and attendu is not None and len(pos) <= OCCURRENCES_MAX:
            pos = [p for p in pos if p - attendu in self.recents]
        if len(pos) != 1:
            return None
        # un motif présent deux fois dans le Damos (tables jumelles) ne désigne personne : si l'une des deux a
        # changé dans la cible, l'autre passerait pour elle
        i = self.src.find(motif, self.slo, self.shi)
        if i < 0 or self.src.find(motif, i + 1, self.shi) >= 0:
            return None
        return pos[0]

    def _par_recherche(self, a, n, taille):
        src = self.src
        g, d = min(CONTEXTE, a), min(CONTEXTE, len(src) - a - n)
        p = self._unique(src[a - g:a + n + d], a - g)          # l'élément dans son entourage
        if p is not None:
            return p + g - a, IDENTIQUE, 100
        p = self._unique(src[a:a + n], a)                        # l'élément seul (assez long pour être unique)
        if p is not None:
            return p - a, IDENTIQUE, 95
        g, d = min(2 * CONTEXTE, a), min(2 * CONTEXTE, len(src) - a - n)
        pg = self._unique(src[a - g:a], a - g)                   # ce qui précède
        pd = self._unique(src[a + n:a + n + d], a + n)           # ce qui suit
        tg = pg + g if pg is not None else None
        td = pd - n if pd is not None else None
        if tg is not None and td is not None and tg != td:
            return None                                          # avant et après ne s'accordent pas : taille changée
        t = tg if tg is not None else td
        if t is None or t < 0 or t + n > len(self.dst):
            return None
        deux = tg is not None and td is not None
        egal = src[a:a + n] == self.dst[t:t + n]
        if not deux:
            # un seul côté reconnu : l'élément est peut-être au bord d'un bloc déplacé sans lui. Il faut que ses
            # propres valeurs le confirment — ni une valeur seule, ni un plateau ne le peuvent.
            if n // taille < 3 or _plat(src[a:a + n]):
                return None
            if egal:
                return t - a, IDENTIQUE, 80
        elif egal:
            return t - a, IDENTIQUE, 90
        if not self.ressemblance(a, n, taille, t - a)[2]:
            return None
        return t - a, MODIFIEE, 85 if deux else 60

    def bloc(self, a, n, taille):
        cle = (a, n)
        if cle in self.blocs:
            return self.blocs[cle]
        self.tailles[cle] = taille
        r = None
        if n > 0 and 0 <= a and a + n <= len(self.src):
            for delta in self.recents if 0 in self.recents else self.recents + [0]:
                r = self._au_decalage(a, n, taille, delta)
                if r:
                    break
            if not r:
                r = self._par_recherche(a, n, taille)
        if r:
            delta = r[0]
            if delta in self.recents:
                self.recents.remove(delta)
            self.recents.insert(0, delta)
            del self.recents[DELTAS_RECENTS:]
        self.blocs[cle] = r
        return r

    def conflits(self):
        """Deux éléments distincts du Damos ne peuvent pas occuper le même endroit de la cible : on garde le plus sûr,
        et aucun des deux à confiance égale. Renvoie le nombre d'éléments écartés."""
        situes = sorted((a + r[0], a + r[0] + n, a, n, r[2]) for (a, n), r in self.blocs.items() if r)
        perdants = set()
        fin_max = None                    # l'élément qui s'étend le plus loin parmi ceux déjà vus
        for t0, t1, a, n, conf in situes:
            if fin_max and t0 < fin_max[1]:
                _, _, pa, pn, pconf = fin_max
                if not (pa < a + n and a < pa + pn):          # ils ne se recouvraient pas dans le Damos
                    if conf <= pconf:
                        perdants.add((a, n))
                    if pconf <= conf:
                        perdants.add((pa, pn))
            if fin_max is None or t1 > fin_max[1]:
                fin_max = (t0, t1, a, n, conf)
        for cle in perdants:
            self.blocs[cle] = None
        return len(perdants)

    def _encadrement(self):
        """Pour chaque élément non retrouvé : (adresse, longueur, voisin retrouvé avant, après) — (adresse, longueur, décalage)."""
        import bisect
        ordre = sorted(self.blocs)
        surs = [(a, n, self.blocs[(a, n)][0]) for a, n in ordre if self.blocs[(a, n)]]
        debuts = [s[0] for s in surs]
        for a, n in ordre:
            if not self.blocs[(a, n)]:
                k = bisect.bisect_left(debuts, a)
                yield a, n, (surs[k - 1] if k > 0 else None), (surs[k] if k < len(surs) else None)

    def voisins(self):
        """Deuxième passe, pour ce qui n'a pas été retrouvé : on essaie les décalages des deux voisins retrouvés les plus
        proches (le premier passage ne connaissait que ceux d'avant).

        1. même preuve qu'au premier passage (l'élément et son entourage immédiat), répétée tant qu'elle avance ;
        2. une carte ou une courbe dont les valeurs ressemblent nettement à celles du Damos à l'un de ces décalages
           est retrouvée (valeurs différentes) ;
        3. sinon, si l'élément est serré entre deux voisins au même décalage, la position est déduite."""
        for _ in range(4):
            trouves = 0
            for a, n, avant, apres in list(self._encadrement()):
                for v in (avant, apres):
                    if v and abs(v[0] - a) <= VOISINAGE:
                        r = self._au_decalage(a, n, self.tailles[(a, n)], v[2])
                        if r:
                            self.blocs[(a, n)] = r
                            trouves += 1
                            break
            if not trouves:
                break
        for a, n, avant, apres in list(self._encadrement()):
            taille = self.tailles[(a, n)]
            ecart_avant = a - (avant[0] + avant[1]) if avant else VOISINAGE + 1
            ecart_apres = apres[0] - (a + n) if apres else VOISINAGE + 1
            pres_avant, pres_apres = ecart_avant <= VOISINAGE, ecart_apres <= VOISINAGE
            candidats = []
            if pres_avant:
                candidats.append(avant[2])
            if pres_apres and apres[2] not in candidats:
                candidats.append(apres[2])
            meilleur = None
            if n // taille >= 6 and not _plat(self.src[a:a + n]):      # un plateau ressemble à tous les plateaux
                for delta in candidats:
                    egales, corr, plausible = self.ressemblance(a, n, taille, delta)
                    if plausible and (egales >= 0.5 or corr >= 0.9) and (meilleur is None or (egales, corr) > meilleur[1]):
                        meilleur = (delta, (egales, corr))
            if meilleur:
                egal = self.src[a:a + n] == self.dst[a + meilleur[0]:a + meilleur[0] + n]
                self.blocs[(a, n)] = (meilleur[0], IDENTIQUE if egal else MODIFIEE, 80 if egal else 60)
            elif pres_avant and pres_apres and avant[2] == apres[2]:
                delta = avant[2]
                t = a + delta
                if not (0 <= t and t + n <= len(self.dst)):
                    continue
                egal = self.src[a:a + n] == self.dst[t:t + n]
                if egal and n >= 8:
                    # même contenu (un plateau, le plus souvent) entre deux voisins au même décalage
                    self.blocs[(a, n)] = (delta, IDENTIQUE, 80)
                elif ecart_avant <= SERRE and ecart_apres <= SERRE:
                    plausible = self.ressemblance(a, n, taille, delta)[2]
                    self.blocs[(a, n)] = (delta, DEDUITE, 70 if egal else 50 if plausible else 30)


def _octets(carte):
    return carte["cols"] * carte["rows"] * carte["taille"]


def _axes(carte):
    for cle, n in (("x", carte["cols"]), ("y", carte["rows"])):
        a = carte.get(cle)
        if a and "adresse" in a:
            yield cle, a["adresse"], n * a["taille"]


def retrouver(projet, cible):
    """Cherche chaque carte du projet dans `cible` (octets). Renvoie une liste parallèle à projet['cartes'] :

        {adresse, statut, confiance, modifiee, x: {adresse, statut}, y: {…}}

    adresse : position dans la cible (None si introuvable) ; modifiee : les valeurs diffèrent de celles du Damos."""
    src, cartes = projet["binaire"], projet["cartes"]
    if not cartes:
        return []
    if cible == src:                         # le fichier du Damos lui-même : tout est à sa place
        resultats = []
        for c in cartes:
            r = {"adresse": c["adresse"], "statut": IDENTIQUE, "confiance": 100, "modifiee": False}
            for cle, a, _ in _axes(c):
                r[cle] = {"adresse": a, "statut": IDENTIQUE}
            resultats.append(r)
        return resultats
    debut = min(c["adresse"] for c in cartes)
    fin = max(c["adresse"] + _octets(c) for c in cartes)
    blocs = {}
    for c in cartes:
        blocs.setdefault((c["adresse"], _octets(c)), c["taille"])
        for cle, a, n in _axes(c):
            blocs.setdefault((a, n), c[cle]["taille"])
    ordre = sorted(blocs)                    # par adresse : les voisins partagent le même décalage
    zone = (debut - MARGE_ZONE, fin + MARGE_ZONE)
    limite = time.monotonic() + BUDGET_S

    def passe(zone_cible):
        r = _Recherche(src, cible, zone, zone_cible, projet["gros_boutiste"], limite)
        for a, n in ordre:
            r.bloc(a, n, blocs[(a, n)])
        return r

    rech = passe(zone)                       # autour de la zone des cartes d'abord
    if sum(1 for r in rech.blocs.values() if r) < 0.05 * len(ordre) and (rech.lo, rech.hi) != (0, len(cible)):
        # presque rien : fichier partiel ou autre découpage. Avant de tout chercher dans le fichier entier, un
        # sondage sur quelques éléments longs dit s'il a un rapport avec ce Damos.
        sonde = _Recherche(src, cible, zone, (0, len(cible)), projet["gros_boutiste"], limite)
        longs = [(a, n) for a, n in ordre if n >= 16 and not _plat(src[a:a + n])]
        pas = max(1, len(longs) // SONDAGE)
        if any(sonde._par_recherche(a, n, blocs[(a, n)]) for a, n in longs[::pas]):
            rech = passe((0, len(cible)))
    rech.conflits()
    rech.voisins()
    rech.conflits()

    def situer(a, n):
        r = rech.blocs.get((a, n))
        if not r:
            return {"adresse": None, "statut": INTROUVABLE, "confiance": 0}
        return {"adresse": a + r[0], "statut": r[1], "confiance": r[2]}

    resultats = []
    for c in cartes:
        n = _octets(c)
        r = situer(c["adresse"], n)
        r["modifiee"] = r["adresse"] is not None and src[c["adresse"]:c["adresse"] + n] != cible[r["adresse"]:r["adresse"] + n]
        for cle, a, na in _axes(c):
            r[cle] = situer(a, na)
            r[cle].pop("confiance")
        resultats.append(r)
    return resultats


def bilan(resultats):
    b = {s: 0 for s in (IDENTIQUE, MODIFIEE, DEDUITE, INTROUVABLE)}
    for r in resultats:
        b[r["statut"]] += 1
    return b


def _physique(brutes, facteur, decalage):
    """Valeurs réelles. None reste None (nombre à virgule illisible), un résultat infini devient None."""
    out = []
    for v in brutes:
        v = None if v is None else v * facteur + decalage + 0.0     # + 0.0 : jamais de « -0 » à l'écran
        out.append(v if v is None or math.isfinite(v) else None)
    return out


def _axe_valeurs(axe, n, binaire, adresse, gros_boutiste):
    if axe is None:
        return None
    if "valeurs" in axe:
        v = list(axe["valeurs"][:n])
        return v + [None] * (n - len(v))
    if adresse is None:
        return None
    brutes = ols.valeurs(binaire, adresse, n, axe["taille"], gros_boutiste, axe.get("signe", False),
                         axe.get("flottant", False))
    return _physique(brutes, axe["facteur"], axe["decalage"]) if brutes else None


def valeurs_carte(projet, carte, cible=None, resultat=None):
    """Valeurs physiques d'une carte : celles du Damos et, si elle a été retrouvée, celles du fichier cible.

    Renvoie {x, y, z, x_cible, y_cible, z_cible} — z en lignes ; les entrées cible valent None si non retrouvées."""
    gros = projet["gros_boutiste"]
    n = carte["cols"] * carte["rows"]

    def lire(binaire, adresse, ax, ay):
        z = (ols.valeurs(binaire, adresse, n, carte["taille"], gros, carte["signe"], carte.get("flottant", False))
             if adresse is not None else None)
        z = _physique(z, carte["facteur"], carte["decalage"]) if z else None
        lignes = [z[i * carte["cols"]:(i + 1) * carte["cols"]] for i in range(carte["rows"])] if z else None
        return (_axe_valeurs(carte.get("x"), carte["cols"], binaire, ax, gros),
                _axe_valeurs(carte.get("y"), carte["rows"], binaire, ay, gros), lignes)

    x, y, z = lire(projet["binaire"], carte["adresse"], carte.get("x", {}).get("adresse"), carte.get("y", {}).get("adresse"))
    out = {"x": x, "y": y, "z": z, "x_cible": None, "y_cible": None, "z_cible": None}
    if cible is not None and resultat and resultat.get("adresse") is not None:
        out["x_cible"], out["y_cible"], out["z_cible"] = lire(
            cible, resultat["adresse"], (resultat.get("x") or {}).get("adresse"), (resultat.get("y") or {}).get("adresse"))
    return out
