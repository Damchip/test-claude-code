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
SERRE = 64
LARGE = 48               # octets regardés de chaque côté d'une valeur seule pour savoir si elle est bien dans son bloc
PORTEE = 256             # jusqu'où l'on s'éloigne d'une valeur seule pour trouver du contenu qui prouve son bloc
RECHERCHES_MAX = 6000    # recherches de valeurs seules dans tout le fichier avant de les espacer (voir bloc)
PROCHE = 4096            # distance à laquelle on cherche un jumeau dans le Damos (tableaux de structures identiques)               # distance maximale des DEUX voisins pour déduire une position sans autre preuve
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
        self.suivi = False               # le dernier élément traité a-t-il été retrouvé ?
        self.reprise = 0                 # adresse à partir de laquelle une valeur seule sera de nouveau cherchée partout
        self.echecs = 0
        self.recherches = 0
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

    def _cote(self, a, t, sens, suite=0):
        """Ce côté de l'élément est-il du même bloc dans la cible ? +1 oui, -1 non, 0 on ne peut pas dire.

        Oui si, en s'éloignant de l'élément, les octets restent identiques jusqu'à rencontrer du contenu « parlant »
        (les 00 et les FF se trouvent partout et ne prouvent rien). Si une différence arrive avant, on regarde les
        48 octets de ce côté : quelques valeurs changées dans un même bloc laissent la plupart des octets parlants
        identiques ; en majorité différents, c'est un autre bloc."""
        src, dst = self.src, self.dst
        if sens < 0:
            n = min(PORTEE, a, t)
            u, v = src[a - n:a], dst[t - n:t]
        else:
            n = min(PORTEE, len(src) - a, len(dst) - t)
            u, v = src[a:a + n], dst[t:t + n]
        if not n:
            return 0
        x = int.from_bytes(u, "big") ^ int.from_bytes(v, "big")
        if not x:
            egal = u
        elif sens < 0:
            egal = u[n - ((x & -x).bit_length() - 1) // 8:]            # octets identiques juste avant l'élément
        else:
            egal = u[:n - (x.bit_length() + 7) // 8]                   # octets identiques juste après
        if len(egal) - egal.count(0) - egal.count(255) >= 4:
            return 1
        if not x:
            return 0                                                   # tout est identique, mais rien ne parle
        u, v = (u[-LARGE:], v[-LARGE:]) if sens < 0 else (u[:LARGE], v[:LARGE])
        parlants = egaux = 0
        for p, q in zip(u, v):
            if p not in (0, 255) or q not in (0, 255):
                parlants += 1
                egaux += p == q
        if parlants < 4:
            return 0
        return 1 if egaux >= 0.7 * parlants else -1 if egaux < 0.5 * parlants else 0

    def _discriminant(self, a, n, t, g, d):
        """L'entourage de l'élément désigne-t-il CET endroit, et pas un jumeau ? Dans un tableau de structures
        identiques, 16 octets de part et d'autre se retrouvent à l'identique un peu plus loin : on élargit alors la
        fenêtre (48 puis 128 octets) tant qu'elle reste égale dans la cible, jusqu'à ce qu'elle soit seule de son
        espèce dans le voisinage du Damos. Renvoie la largeur retenue (0 = rien de probant)."""
        src, dst = self.src, self.dst
        lo, hi = max(0, a - PROCHE), min(len(src), a + n + PROCHE)
        for k, ctx in enumerate((None, LARGE, 128)):
            if ctx is None:
                gg, dd = g, d
            else:
                gg, dd = min(ctx, a, t), min(ctx, len(src) - a - n, len(dst) - t - n)
                if gg <= g and dd <= d:
                    continue
            u = src[a - gg:a + n + dd]
            if k and dst[t - gg:t + n + dd] != u:
                return 0
            if len(u) < 8 or len(set(u)) < 4:        # trop court, ou trop pauvre (des 01 et des 03) pour désigner un endroit
                continue
            i = src.find(u, lo, hi)
            if i >= 0 and src.find(u, i + 1, hi) < 0:
                return len(u)
        return 0

    def _au_decalage(self, a, n, taille, delta):
        r = self._compare(a, n, delta)
        if r is None:
            return None
        egal, g, d, varie = r
        t = a + delta
        # Une valeur seule (ou un plateau) ne prouve rien par elle-même : au bord d'un bloc déplacé, l'octet qui suit
        # le bloc voisin lui ressemble une fois sur deux, et dans un tableau de structures elle a des jumelles.
        seule = n // taille < 3 or _plat(self.src[a:a + n])
        if egal:
            if not seule:
                if g + n + d >= 8 and varie:
                    return delta, IDENTIQUE, 100 if g + d >= CONTEXTE or (n >= 8 and g + d >= 8) else 90
                return None
            largeur = self._discriminant(a, n, t, g, d)
            if largeur and self._cote(a, t, -1) > 0 and self._cote(a + n, t + n, 1) > 0:
                return delta, IDENTIQUE, 100 if g + d >= CONTEXTE or largeur >= 2 * LARGE else 90
            if g + n + d >= 8 and varie:
                return delta, DEDUITE, 60       # plausible, pas prouvé : à vérifier
            return None
        if g >= (8 if seule else 6) and d >= (8 if seule else 6) and varie and self.ressemblance(a, n, taille, delta)[2]:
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
                if r and r[1] != DEDUITE:        # « à vérifier » : on verra au second passage, quand la place sera connue
                    break
                r = None
            # Un très gros Damos passerait sa minute à chercher partout des valeurs seules introuvables : passé
            # RECHERCHES_MAX recherches, là où l'on a perdu le fil (huit recherches vaines de suite), on ne retente
            # plus qu'une valeur seule tous les 256 octets.
            seule = n // taille < 3 or _plat(self.src[a:a + n])
            if not r and not (seule and a < self.reprise):
                r = self._par_recherche(a, n, taille)
                if seule:
                    self.recherches += 1
                    if not r:
                        self.echecs += 1
                        if self.echecs >= 8 and self.recherches > RECHERCHES_MAX:
                            self.reprise = a + 256
        self.suivi = bool(r)
        if r:
            self.echecs = 0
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

    def isoles(self):
        """Une valeur seule située à un décalage qu'aucun de ses deux voisins retrouvés ne partage n'est pas crédible :
        les blocs déplacés contiennent des suites d'éléments. Renvoie le nombre d'éléments écartés."""
        situes = [cle for cle in sorted(self.blocs) if self.blocs[cle]]
        ecartes = []
        for k, (a, n) in enumerate(situes):
            taille = self.tailles.get((a, n), 1)
            if n // taille >= 3 and not _plat(self.src[a:a + n]):
                continue
            voisins = [situes[j] for j in (k - 1, k + 1) if 0 <= j < len(situes) and abs(situes[j][0] - a) <= VOISINAGE]
            if voisins and all(self.blocs[v][0] != self.blocs[(a, n)][0] for v in voisins):
                ecartes.append((a, n))
        for cle in ecartes:
            self.blocs[cle] = None
        return len(ecartes)

    def _occupation(self):
        """Les endroits de la cible déjà attribués, triés : [(début, fin)]."""
        return sorted((a + r[0], a + r[0] + n) for (a, n), r in self.blocs.items() if r)

    @staticmethod
    def _libre(occupes, t, n):
        import bisect
        k = bisect.bisect_left(occupes, (t + n, -1))
        return not any(fin > t for _, fin in occupes[max(0, k - 4):k])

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
        import bisect
        for _ in range(4):
            trouves = 0
            occupes = self._occupation()
            for a, n, avant, apres in list(self._encadrement()):
                prouve, plausibles = None, []
                for v in (avant, apres):
                    if v and abs(v[0] - a) <= VOISINAGE and v[2] not in [p[0] for p in plausibles]:
                        r = self._au_decalage(a, n, self.tailles[(a, n)], v[2])
                        if r and r[1] != DEDUITE:
                            prouve = r
                            break
                        if r:
                            plausibles.append(r)
                # Plausible sans preuve (bord de bloc) : seulement si la place est libre dans la cible, et s'il n'y a pas
                # deux places possibles — sinon on ne dit rien.
                libres = [r for r in plausibles if self._libre(occupes, a + r[0], n)]
                r = prouve or (libres[0] if len(libres) == 1 else None)
                if r:
                    self.blocs[(a, n)] = r
                    bisect.insort(occupes, (a + r[0], a + r[0] + n))
                    trouves += 1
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
                debut, fin = avant[0] + avant[1], apres[0]
                if egal and debut <= a and a + n <= fin and self.src[debut:fin] == self.dst[debut + delta:fin + delta]:
                    # tout ce qui sépare ses deux voisins, retrouvés au même décalage, est identique dans la cible
                    self.blocs[(a, n)] = (delta, IDENTIQUE, 90)
                elif egal and (n >= 8 or (debut <= a and a + n <= fin and 0 < fin - debut <= VOISINAGE and
                                          sum(map(eq, self.src[debut:fin], self.dst[debut + delta:fin + delta])) >= 0.9 * (fin - debut))):
                    # même contenu entre deux voisins au même décalage, dans une étendue presque toute identique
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
    rech.isoles()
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


def cellule(carte, ligne, colonne):
    """Rang, dans la suite des cellules rangées en mémoire, de la cellule affichée à (ligne, colonne).

    Une carte est rangée ligne par ligne (pour chaque point de Y, tous ceux de X), sauf si sa description dit
    « par colonnes » (A2L : COLUMN_DIR — pour chaque point de X, tous ceux de Y)."""
    return colonne * carte["rows"] + ligne if carte.get("par_colonnes") else ligne * carte["cols"] + colonne


def _brutes(carte, binaire, adresse, gros):
    """Les valeurs brutes de la carte, dans l'ordre de la mémoire ; avec un masque de bits, seuls ces bits comptent."""
    masque = carte.get("masque")
    v = ols.valeurs(binaire, adresse, carte["cols"] * carte["rows"], carte["taille"], gros,
                    carte["signe"] and not masque, carte.get("flottant", False))
    if v and masque:
        decale = (masque & -masque).bit_length() - 1
        v = [(x & masque) >> decale for x in v]
    return v


def valeurs_carte(projet, carte, cible=None, resultat=None):
    """Valeurs physiques d'une carte : celles du Damos et, si elle a été retrouvée, celles du fichier cible.

    Renvoie {x, y, z, x_cible, y_cible, z_cible} — z en lignes ; les entrées cible valent None si non retrouvées."""
    gros = projet["gros_boutiste"]
    cols, rows = carte["cols"], carte["rows"]

    def lire(binaire, adresse, ax, ay):
        z = _brutes(carte, binaire, adresse, gros) if adresse is not None else None
        z = _physique(z, carte["facteur"], carte["decalage"]) if z else None
        lignes = [[z[cellule(carte, r, k)] for k in range(cols)] for r in range(rows)] if z else None
        return (_axe_valeurs(carte.get("x"), cols, binaire, ax, gros),
                _axe_valeurs(carte.get("y"), rows, binaire, ay, gros), lignes)

    x, y, z = lire(projet["binaire"], carte["adresse"], carte.get("x", {}).get("adresse"), carte.get("y", {}).get("adresse"))
    out = {"x": x, "y": y, "z": z, "x_cible": None, "y_cible": None, "z_cible": None}
    if cible is not None and resultat and resultat.get("adresse") is not None:
        out["x_cible"], out["y_cible"], out["z_cible"] = lire(
            cible, resultat["adresse"], (resultat.get("x") or {}).get("adresse"), (resultat.get("y") or {}).get("adresse"))
    return out
