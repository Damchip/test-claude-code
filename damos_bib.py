"""Bibliothèque de Damos de l'atelier : projets WinOLS (.ols) importés, fichiers à modifier déposés pour analyse.

Tout est rangé dans data/damos/ (jamais dans le dépôt du logiciel, jamais envoyé ailleurs) :

    <id>.meta.json   ce qu'il faut pour la liste (véhicule, calculateur, nombre de cartes…)
    <id>.json.gz     les cartes du projet
    <id>.bin.gz      le binaire contenu dans le projet (sert de référence pour retrouver les cartes)
    <id>.empreinte.json   quelques dizaines de morceaux reconnaissables du binaire, pour dire si un fichier lui correspond
    cibles/<sha>.bin               un fichier déposé pour analyse (effacé après 48 h)
    cibles/<sha>.<id>.json.gz      le résultat de sa comparaison avec un Damos
    cibles/<sha>.<id>.modifs.json  les retouches faites dans l'éditeur (le fichier déposé, lui, n'est jamais modifié)
    cibles/<sha>.<id>.modifie.bin  le fichier retouché, préparé pour le téléchargement

Le projet .ols lui-même n'est pas conservé.
"""
import bisect
import datetime as dt
import gzip
import hashlib
import json
import math
import os
import re
import struct
import time
from collections import OrderedDict

from matcher import a2l, a2l_ecrit, damos, memoire, ols

ID = re.compile(r"[0-9a-f]{16}")
SHA = re.compile(r"[0-9a-f]{64}")
CIBLE_MAX_AGE = 48 * 3600
CIBLE_MAX = 64 * 1024 * 1024
VERSION_RESULTAT = 3           # à changer quand la recherche change : les résultats gardés sont recalculés

_projets = OrderedDict()       # id -> projet (un binaire de 8 Mo chacun : deux en mémoire au plus)
_cibles = OrderedDict()        # sha -> octets


class ErreurDamos(ValueError):
    """Message à montrer tel quel."""


def _dossier(data_dir, *suite):
    d = os.path.join(data_dir, "damos", *suite)
    os.makedirs(d, exist_ok=True)
    return d


def _chemin(data_dir, ident, ext):
    if not ID.fullmatch(ident or ""):
        raise ErreurDamos("Damos introuvable.")
    return os.path.join(_dossier(data_dir), ident + ext)


def _ecrire(chemin, contenu):
    tmp = chemin + ".tmp"
    with open(tmp, "wb") as fh:
        fh.write(contenu)
    os.replace(tmp, chemin)


def _garder(cache, cle, valeur, maxi=2):
    cache[cle] = valeur
    cache.move_to_end(cle)
    while len(cache) > maxi:
        cache.popitem(last=False)
    return valeur


def titre(infos, fichier=""):
    """« Alfa Romeo Giulia 2.0 GME — Marelli MM10JA — 52084189 », ou le nom du fichier si l'en-tête est vide."""
    vehicule = " ".join(x for x in (infos.get("marque"), infos.get("modele"), infos.get("moteur")) if x)
    ecu = " ".join(x for x in (infos.get("fabricant"), infos.get("calculateur")) if x)
    return " — ".join(x for x in (vehicule, ecu, infos.get("logiciel")) if x) or os.path.splitext(fichier)[0] or "Damos"


def _fusionner(cartes):
    """Un projet range souvent la même carte dans plusieurs dossiers : on n'en garde qu'une, avec tous ses dossiers.

    Chaque carte reçoit « dossiers » (liste) ; « dossier » reste le premier."""
    vues, out = {}, []
    for c in cartes:
        cle = json.dumps({k: v for k, v in c.items() if k not in ("dossier", "dossiers")}, sort_keys=True)
        dossiers = c.get("dossiers") or [c["dossier"]]
        if cle in vues:
            vues[cle]["dossiers"] += [d for d in dossiers if d not in vues[cle]["dossiers"]]
        else:
            vues[cle] = dict(c, dossiers=list(dossiers))
            out.append(vues[cle])
    return out


def _par_type(cartes):
    n = {"carte": 0, "courbe": 0, "valeur": 0}
    for c in cartes:
        n[c["type"]] += 1
    return n


def _qualite(projet):
    """Pour départager deux hypothèses d'adresse de début : la part d'axes croissants, puis le nombre de cartes logées."""
    lus, total = projet.get("axes_lus", (0, 0))
    return (round(lus / total, 2) if total >= 10 else 0.0, len(projet["cartes"]))


def _memoire_plausible(projet):
    """Les axes d'une calibration sont croissants. S'ils ne le sont pas dans cette mémoire, ce n'est pas la bonne."""
    lus, total = projet.get("axes_lus", (0, 0))
    if total >= 20 and lus < 0.5 * total:
        raise a2l.ErreurA2l("Ce fichier de mémoire ne va pas avec cette description A2L : les axes des cartes ne s'y lisent "
                            f"pas ({lus} sur {total}). Il faut le fichier du même logiciel (même version).")
    return projet


def _projet_a2l(contenu, mem):
    """Une description A2L avec son fichier de mémoire (HEX, S-Record ou binaire). Renvoie (projet, forme de la mémoire)."""
    if mem is None:
        raise ErreurDamos("Une description A2L ne contient pas les valeurs : choisis en même temps le fichier de mémoire "
                          "qui va avec (.hex, .s19 ou .bin).")
    try:
        forme = memoire.est_texte_memoire(mem)
        if forme:
            base, image = memoire.image(mem)
            return _memoire_plausible(a2l.lire(contenu, base, image)), forme
        # Un .bin ne dit pas à quelle adresse il commence : on essaie 0 (lecture complète), puis le début de chaque
        # zone de mémoire que l'A2L annonce, et on garde l'hypothèse qui loge le plus de calibrations.
        meilleur, derniere = None, None
        for base in [0] + a2l.zones(contenu):
            try:
                p = a2l.lire(contenu, base, mem)
            except a2l.ErreurA2l as e:
                derniere = e
                continue
            if meilleur is None or _qualite(p) > _qualite(meilleur):
                meilleur = p
        if meilleur is None:
            raise derniere or a2l.ErreurA2l("Description A2L illisible.")
        return _memoire_plausible(meilleur), "bin"
    except (a2l.ErreurA2l, memoire.ErreurMemoire) as e:
        raise ErreurDamos(str(e))


def importer(data_dir, fichier, contenu, mem=None, nom_memoire=""):
    """Lit un projet .ols, ou une description .a2l avec son fichier de mémoire (mem), et le range dans la bibliothèque.

    Renvoie sa fiche. Lève ErreurDamos (message lisible)."""
    source = {"source": "ols"}
    if a2l.est_a2l(contenu) and not contenu.startswith(ols.SIGNATURE):
        projet, forme = _projet_a2l(contenu, mem)
        ident = hashlib.sha256(contenu + b"\0" + mem).hexdigest()[:16]
        source = {"source": "a2l", "memoire": os.path.basename(nom_memoire or "")[:200], "forme_memoire": forme,
                  "raisons": projet.get("raisons", {})}
    else:
        if mem is not None and (memoire.est_texte_memoire(contenu) or not contenu.startswith(ols.SIGNATURE)):
            raise ErreurDamos("Aucun des deux fichiers n'est une description A2L ni un projet WinOLS.")
        try:
            projet = ols.lire(contenu)
        except ols.ErreurOls as e:
            raise ErreurDamos(str(e))
        ident = hashlib.sha256(contenu).hexdigest()[:16]
    projet["cartes"] = _fusionner(projet["cartes"])
    meta = {"id": ident, "fichier": os.path.basename(fichier or "")[:200], "titre": titre(projet["infos"], fichier or ""),
            "infos": projet["infos"], "cartes": _par_type(projet["cartes"]), "hors_binaire": projet["hors_binaire"],
            "base": projet.get("base", 0),
            "annoncees": projet.get("annoncees", 0), "lues": projet.get("lues", 0),
            "axes_lus": list(projet.get("axes_lus", (0, 0))),
            "ignorees": projet.get("ignorees", 0), "potentielles": projet.get("potentielles", 0),
            "taille_binaire": len(projet["binaire"]), "sha_binaire": hashlib.sha256(projet["binaire"]).hexdigest(),
            "gros_boutiste": projet["gros_boutiste"], "importe_le": f"{dt.datetime.now():%Y-%m-%d %H:%M:%S}"} | source
    corps = {"cartes": projet["cartes"], "dossiers": {str(k): v for k, v in projet["dossiers"].items()},
             "gros_boutiste": projet["gros_boutiste"], "infos": projet["infos"], "base": projet.get("base", 0),
             "source": source["source"]}
    _ecrire(_chemin(data_dir, ident, ".bin.gz"), gzip.compress(projet["binaire"], 6))
    _ecrire(_chemin(data_dir, ident, ".json.gz"), gzip.compress(json.dumps(corps, ensure_ascii=False).encode("utf-8"), 6))
    _ecrire(_chemin(data_dir, ident, ".meta.json"), json.dumps(meta, ensure_ascii=False, indent=1).encode("utf-8"))
    _ecrire(_chemin(data_dir, ident, ".empreinte.json"), json.dumps(_empreinte(projet)).encode("utf-8"))
    _projets.pop(ident, None)
    return meta


def lister(data_dir):
    out = []
    d = _dossier(data_dir)
    for f in os.listdir(d):
        if f.endswith(".meta.json") and ID.fullmatch(f[:16]):
            try:
                with open(os.path.join(d, f), encoding="utf-8") as fh:
                    out.append(json.load(fh))
            except (OSError, ValueError):
                pass
    return sorted(out, key=lambda m: m.get("titre", "").lower())


def fiche(data_dir, ident):
    try:
        with open(_chemin(data_dir, ident, ".meta.json"), encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        raise ErreurDamos("Damos introuvable.")


def charger(data_dir, ident):
    """Le projet tel que matcher.damos l'attend : {cartes, binaire, gros_boutiste, dossiers, infos}."""
    if ident in _projets:
        _projets.move_to_end(ident)
        return _projets[ident]
    try:
        with gzip.open(_chemin(data_dir, ident, ".json.gz"), "rb") as fh:
            projet = json.loads(fh.read().decode("utf-8"))
        with gzip.open(_chemin(data_dir, ident, ".bin.gz"), "rb") as fh:
            projet["binaire"] = fh.read()
    except (OSError, ValueError, EOFError):
        raise ErreurDamos("Damos introuvable.")
    projet["dossiers"] = {int(k): v for k, v in projet.get("dossiers", {}).items()}
    projet.setdefault("base", 0)                     # Damos importé avant la 1.72.1 : adresse de base inconnue
    projet.setdefault("source", "ols")
    avant = len(projet["cartes"])
    projet["cartes"] = _fusionner(projet["cartes"])
    if len(projet["cartes"]) != avant:               # importé avant la 1.72.1 : les doublons comptaient dans la fiche
        try:
            meta = fiche(data_dir, ident)
            meta["cartes"] = _par_type(projet["cartes"])
            _ecrire(_chemin(data_dir, ident, ".meta.json"), json.dumps(meta, ensure_ascii=False, indent=1).encode("utf-8"))
        except (ErreurDamos, OSError):
            pass
    return _garder(_projets, ident, projet)


def supprimer(data_dir, ident):
    fiche(data_dir, ident)
    for ext in (".meta.json", ".json.gz", ".bin.gz", ".empreinte.json", ".appris.json", ".recalages.json"):
        try:
            os.remove(_chemin(data_dir, ident, ext))
        except OSError:
            pass
    cibles = _dossier(data_dir, "cibles")
    for f in os.listdir(cibles):
        if f.endswith((f".{ident}.json.gz", f".{ident}.modifs.json", f".{ident}.modifie.bin", f".{ident}.prepare.json")):
            try:
                os.remove(os.path.join(cibles, f))
            except OSError:
                pass
    _projets.pop(ident, None)


# --- reconnaître le Damos d'un fichier -------------------------------------------------------------

EMPREINTE_BLOCS = 60
EMPREINTE_OCTETS = 24


def _empreinte(projet):
    """Des morceaux reconnaissables du binaire du Damos : le début de cartes, courbes et axes, pris tout au long de la
    calibration. Un fichier du même logiciel les contient presque tous ; un autre calculateur, aucun.

    Renvoie une liste de textes hexadécimaux."""
    binaire, vus, candidats = projet["binaire"], set(), []
    for c in projet["cartes"]:
        zones = [(c["adresse"], c["cols"] * c["rows"] * c["taille"])]
        zones += [(c[k]["adresse"], n * c[k]["taille"]) for k, n in (("x", c["cols"]), ("y", c["rows"])) if "adresse" in c.get(k, {})]
        for a, n in zones:
            if n < EMPREINTE_OCTETS or a in vus:
                continue
            vus.add(a)
            bloc = binaire[a:a + EMPREINTE_OCTETS]
            if len(set(bloc)) >= 8:                        # ni plateau ni rampe pauvre : quelque chose de propre à ce logiciel
                candidats.append((a, bloc))
    candidats.sort()
    pas = max(1, len(candidats) // EMPREINTE_BLOCS)
    return [bloc.hex() for _, bloc in candidats[::pas][:EMPREINTE_BLOCS]]


def empreinte(data_dir, ident):
    """L'empreinte d'un Damos de la bibliothèque (calculée et gardée s'il a été importé avant la 1.75)."""
    chemin = _chemin(data_dir, ident, ".empreinte.json")
    try:
        with open(chemin, encoding="utf-8") as fh:
            return [bytes.fromhex(b) for b in json.load(fh)]
    except (OSError, ValueError):
        blocs = _empreinte(charger(data_dir, ident))
        _ecrire(chemin, json.dumps(blocs).encode("utf-8"))
        return [bytes.fromhex(b) for b in blocs]


def reconnaitre(data_dir, sha):
    """Les Damos de la bibliothèque, du plus au moins ressemblant au fichier déposé.

    Renvoie [{id, titre, blocs, trouves, score}] — score : part des morceaux de l'empreinte présents dans le fichier."""
    return _ressemblances(data_dir, lire_cible(data_dir, sha))


# --- un fichier à modifier qui vient d'une demande du fileservice ----------------------------------

def lier_demande(data_dir, sha, demande):
    """Retient de quelle demande vient le fichier déposé, pour y livrer le fichier retouché. demande : {origine
    (« fs » : demandes de cet outil ; « enligne » : demandes de l'outil en ligne, vues du PC), did, numero, societe,
    fichier_nom, prestations}. Gardé avec le fichier, 48 h comme lui."""
    if not SHA.fullmatch(sha or ""):
        raise ErreurDamos("Fichier à modifier introuvable : dépose-le de nouveau.")
    _ecrire(os.path.join(_dossier(data_dir, "cibles"), sha + ".demande.json"), json.dumps(demande, ensure_ascii=False).encode("utf-8"))


def demande_liee(data_dir, sha):
    """La demande d'où vient ce fichier déposé, ou None."""
    if not SHA.fullmatch(sha or ""):
        return None
    try:
        with open(os.path.join(_dossier(data_dir, "cibles"), sha + ".demande.json"), encoding="utf-8") as fh:
            d = json.load(fh)
        return d if isinstance(d, dict) and d.get("origine") in ("fs", "enligne") and isinstance(d.get("did"), int) else None
    except (OSError, ValueError):
        return None


def _ressemblances(data_dir, cible):
    out = []
    for m in lister(data_dir):
        try:
            blocs = empreinte(data_dir, m["id"])
        except ErreurDamos:
            continue
        trouves = sum(1 for b in blocs if b in cible)
        out.append({"id": m["id"], "titre": m["titre"], "blocs": len(blocs), "trouves": trouves,
                    "score": round(100 * trouves / len(blocs)) if blocs else 0,
                    "meme_taille": m.get("taille_binaire") == len(cible)})
    return sorted(out, key=lambda x: (-x["score"], x["titre"].lower()))


# --- fichiers à modifier ---------------------------------------------------------------------------

def purger_cibles(data_dir, maintenant=None):
    """Efface les fichiers déposés depuis plus de 48 h (et leurs résultats). Renvoie le nombre de fichiers effacés."""
    now = maintenant or time.time()
    d, n = _dossier(data_dir, "cibles"), 0
    for f in os.listdir(d):
        p = os.path.join(d, f)
        try:
            if os.path.isfile(p) and os.path.getmtime(p) < now - CIBLE_MAX_AGE:
                os.remove(p)
                n += 1
        except OSError:
            pass
    return n


def deposer_cible(data_dir, contenu):
    """Garde le fichier à modifier le temps de l'analyse. Renvoie son empreinte (sha256).

    Un fichier HEX ou S-Record est mis à plat (octets rangés de la première à la dernière adresse) : c'est cette image
    qui est gardée et analysée ; l'adresse de son premier octet est notée à côté (voir info_cible)."""
    if not contenu:
        raise ErreurDamos("Fichier vide.")
    if len(contenu) > CIBLE_MAX:
        raise ErreurDamos("Fichier trop gros (64 Mo au plus).")
    purger_cibles(data_dir)
    info = {}
    forme = memoire.est_texte_memoire(contenu)
    if forme:
        try:
            plages = [[a, len(o)] for a, o in memoire.segments(contenu)]
            base, contenu = memoire.image(contenu)
        except memoire.ErreurMemoire as e:
            raise ErreurDamos(str(e))
        info = {"base": base, "forme": forme}
        if len(plages) <= 5000 and plages[0][0] == base and plages[-1][0] + plages[-1][1] == base + len(contenu):
            info["segments"] = plages          # pour rendre le fichier retouché sur les mêmes plages d'adresses
    sha = hashlib.sha256(contenu).hexdigest()
    _ecrire(os.path.join(_dossier(data_dir, "cibles"), sha + ".bin"), contenu)
    chemin_info = os.path.join(_dossier(data_dir, "cibles"), sha + ".info.json")
    if info:
        _ecrire(chemin_info, json.dumps(info).encode("utf-8"))
    else:
        try:
            os.remove(chemin_info)             # le même contenu avait été déposé en HEX : ce dépôt-ci est un binaire
        except OSError:
            pass
    _garder(_cibles, sha, contenu)
    return sha


def restaurer_cible(data_dir, image, info=None):
    """Redépose une image déjà mise à plat (un projet de travail qu'on rouvre), avec ce qu'on savait de sa forme
    (info : {base, forme, segments} pour un fichier venu en HEX ou S-Record). Renvoie son empreinte."""
    if not image or len(image) > CIBLE_MAX:
        raise ErreurDamos("Fichier du projet illisible.")
    sha = hashlib.sha256(image).hexdigest()
    _ecrire(os.path.join(_dossier(data_dir, "cibles"), sha + ".bin"), image)
    chemin_info = os.path.join(_dossier(data_dir, "cibles"), sha + ".info.json")
    if info:
        _ecrire(chemin_info, json.dumps(info).encode("utf-8"))
    else:
        try:
            os.remove(chemin_info)
        except OSError:
            pass
    _garder(_cibles, sha, image)
    return sha


def info_cible(data_dir, sha):
    """{base, forme} d'un fichier déposé en HEX ou S-Record ; {} pour un binaire."""
    if not SHA.fullmatch(sha or ""):
        return {}
    try:
        with open(os.path.join(_dossier(data_dir, "cibles"), sha + ".info.json"), encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return {}


def base_cible(data_dir, projet, sha):
    """Ce qu'il faut ajouter à une position dans le fichier déposé pour avoir une adresse du calculateur.

    Un HEX ou un S-Record le dit lui-même. Pour un binaire : la même base que le projet WinOLS (même découpage de la
    mémoire) ; avec un Damos A2L, un binaire est une lecture de la mémoire à partir de 0."""
    info = info_cible(data_dir, sha)
    if "base" in info:
        return info["base"]
    return projet.get("base", 0) if projet.get("source", "ols") == "ols" else 0


def lire_cible(data_dir, sha):
    if not SHA.fullmatch(sha or ""):
        raise ErreurDamos("Fichier à modifier introuvable : dépose-le de nouveau.")
    if sha in _cibles:
        _cibles.move_to_end(sha)
        return _cibles[sha]
    try:
        with open(os.path.join(_dossier(data_dir, "cibles"), sha + ".bin"), "rb") as fh:
            return _garder(_cibles, sha, fh.read())
    except OSError:
        raise ErreurDamos("Fichier à modifier introuvable (gardé 48 h) : dépose-le de nouveau.")


def _rechercher(data_dir, ident, sha):
    """La recherche seule, sans les recalages à la main. Renvoie (projet, cible, résultats) ; le résultat est gardé."""
    projet, cible = charger(data_dir, ident), lire_cible(data_dir, sha)
    chemin = os.path.join(_dossier(data_dir, "cibles"), f"{sha}.{ident}.json.gz")
    try:
        with gzip.open(chemin, "rb") as fh:
            garde = json.loads(fh.read().decode("utf-8"))
        if garde.get("version") == VERSION_RESULTAT and len(garde["resultats"]) == len(projet["cartes"]):
            return projet, cible, garde["resultats"]
    except (OSError, ValueError, EOFError, KeyError):
        pass
    resultats = damos.retrouver(projet, cible)
    _ecrire(chemin, gzip.compress(json.dumps({"version": VERSION_RESULTAT, "resultats": resultats}).encode("utf-8"), 6))
    return projet, cible, resultats


def analyser(data_dir, ident, sha):
    """Cherche les cartes du Damos dans le fichier déposé. Renvoie (projet, cible, résultats) ; le résultat est gardé.

    Les cartes recalées à la main (voir recaler) prennent l'adresse fixée : leur résultat porte « manuel »."""
    projet, cible, resultats = _rechercher(data_dir, ident, sha)
    return projet, cible, _avec_recalages(data_dir, ident, projet, sha, cible, resultats)


# --- recaler une carte à la main ---------------------------------------------------------------------
# Une carte introuvable, ou dont la position n'est que déduite, peut être placée à la main. L'adresse est retenue pour
# ce fichier, et pour tout fichier du même logiciel : même taille, et au même endroit soit les mêmes octets, soit les
# mêmes voisins (une carte déjà retouchée garde ses voisins).

RECALAGES_MAX = 5000
VOISINS = 16                  # octets retenus avant et après la carte, pour reconnaître le même logiciel
FENETRE_PLACES = 16384        # on propose des places jusqu'à cette distance de la place supposée
ECHANTILLON_PLACES = 24       # cellules comparées par place essayée


def lire_recalages(data_dir, ident):
    try:
        with open(_chemin(data_dir, ident, ".recalages.json"), encoding="utf-8") as fh:
            liste = json.load(fh)
        return [e for e in liste if isinstance(e, dict) and isinstance(e.get("i"), int) and isinstance(e.get("adresse"), int)]
    except (OSError, ValueError):
        return []


def _octets_carte(c):
    return c["cols"] * c["rows"] * c["taille"]


def _signature_place(c, cible, adresse):
    n = _octets_carte(c)
    return {"octets": hashlib.sha1(cible[adresse:adresse + n]).hexdigest(),
            "avant": cible[max(0, adresse - VOISINS):adresse].hex(), "apres": cible[adresse + n:adresse + n + VOISINS].hex()}


def _meme_logiciel(e, c, cible):
    """Le recalage e, fixé sur un autre fichier, vaut-il pour celui-ci ?"""
    a = e["adresse"]
    if len(cible) != e.get("taille") or a + _octets_carte(c) > len(cible):
        return False
    s = _signature_place(c, cible, a)
    if s["octets"] == e.get("octets"):
        return True
    voisins = bytes.fromhex(s["avant"] + s["apres"])
    return (s["avant"], s["apres"]) == (e.get("avant"), e.get("apres")) and len(voisins) == 2 * VOISINS and len(set(voisins)) >= 4


def _avec_recalages(data_dir, ident, projet, sha, cible, resultats):
    liste = lire_recalages(data_dir, ident)
    if not liste:
        return resultats
    choisis = {}
    for e in liste:                                                    # ceux de ce fichier d'abord, puis ceux du même logiciel
        i = e["i"]
        if not (0 <= i < len(projet["cartes"])) or projet["cartes"][i]["nom"] != e.get("nom"):
            continue
        c = projet["cartes"][i]
        if e.get("sha") == sha and e["adresse"] + _octets_carte(c) <= len(cible):
            choisis[i] = e
        elif i not in choisis and _meme_logiciel(e, c, cible):
            choisis[i] = dict(e, repris=True)
    if not choisis:
        return resultats
    source, out = projet["binaire"], list(resultats)
    for i, e in choisis.items():
        c, n = projet["cartes"][i], _octets_carte(projet["cartes"][i])
        differe = source[c["adresse"]:c["adresse"] + n] != cible[e["adresse"]:e["adresse"] + n]
        r = {"adresse": e["adresse"], "statut": damos.MODIFIEE if differe else damos.IDENTIQUE, "confiance": 100,
             "modifiee": differe, "manuel": True, "repris": bool(e.get("repris"))}
        for cle, points in (("x", c["cols"]), ("y", c["rows"])):
            axe = c.get(cle)
            if not axe or "adresse" not in axe:
                continue
            a, m = e.get(cle), points * axe["taille"]
            if isinstance(a, int) and 0 <= a and a + m <= len(cible):
                pareil = source[axe["adresse"]:axe["adresse"] + m] == cible[a:a + m]
                r[cle] = {"adresse": a, "statut": damos.IDENTIQUE if pareil else damos.MODIFIEE, "manuel": True}
            elif cle in resultats[i]:
                r[cle] = resultats[i][cle]
        out[i] = r
    return out


def place_supposee(projet, resultats, i):
    """Où la carte i devrait se trouver d'après ses voisines retrouvées : (adresse supposée ou None, début et fin de
    la zone où la chercher). Une position déduite est sa propre place supposée."""
    c, n = projet["cartes"][i], _octets_carte(projet["cartes"][i])
    surs = sorted((x["adresse"], k) for k, x in enumerate(projet["cartes"])
                  if k != i and resultats[k].get("adresse") is not None and resultats[k]["statut"] != damos.DEDUITE)
    rang = bisect.bisect_left(surs, (c["adresse"], -1))
    avant = surs[rang - 1][1] if rang else None
    apres = surs[rang][1] if rang < len(surs) else None
    decalage = lambda k: resultats[k]["adresse"] - projet["cartes"][k]["adresse"]
    if resultats[i].get("adresse") is not None:
        supposee = resultats[i]["adresse"]
    elif avant is not None or apres is not None:
        supposee = c["adresse"] + decalage(avant if avant is not None else apres)
    else:
        return None, 0, 0
    debut = resultats[avant]["adresse"] + _octets_carte(projet["cartes"][avant]) if avant is not None else supposee - FENETRE_PLACES
    fin = resultats[apres]["adresse"] if apres is not None else supposee + n + FENETRE_PLACES
    if debut > supposee or fin < supposee + n:                         # les voisines ne l'encadrent pas : on cherche autour
        debut, fin = supposee - FENETRE_PLACES, supposee + n + FENETRE_PLACES
    return supposee, max(debut, supposee - FENETRE_PLACES, 0), min(fin, supposee + n + FENETRE_PLACES)


def _ressemblance(u, v):
    """(cellules égales, coefficient de corrélation ou None) entre deux suites de valeurs brutes."""
    paires = [(p, q) for p, q in zip(u, v) if p is not None and q is not None]
    egales = sum(1 for p, q in paires if p == q)
    if len(paires) < 3:
        return egales, None
    mu, mv = sum(p for p, _ in paires) / len(paires), sum(q for _, q in paires) / len(paires)
    su, sv = sum((p - mu) ** 2 for p, _ in paires), sum((q - mv) ** 2 for _, q in paires)
    if not su or not sv:
        return egales, None
    return egales, sum((p - mu) * (q - mv) for p, q in paires) / math.sqrt(su * sv)


def essai_place(projet, cible, resultats, i, adresse, x=None, y=None):
    """La carte i lue à cette adresse du fichier, sans rien fixer : ses valeurs, et à quel point elles ressemblent à
    celles du Damos. x, y : adresses à essayer pour ses axes (sinon celles déjà retrouvées).

    Renvoie {adresse, hors (elle déborde du fichier), z, x, y, egales, total, correlation, chevauche: [{i, nom}]}."""
    if not 0 <= i < len(projet["cartes"]):
        raise ErreurDamos("Carte introuvable.")
    c = projet["cartes"][i]
    n, gros = _octets_carte(c), projet["gros_boutiste"]
    if not isinstance(adresse, int) or isinstance(adresse, bool):
        raise ErreurDamos("Adresse illisible.")
    if adresse < 0 or adresse + n > len(cible):
        return {"adresse": adresse, "hors": True, "total": c["cols"] * c["rows"]}
    r = {"adresse": adresse}
    for cle, a, points in (("x", x, c["cols"]), ("y", y, c["rows"])):
        axe = c.get(cle)
        if axe and "adresse" in axe:
            a = a if isinstance(a, int) and not isinstance(a, bool) else (resultats[i].get(cle) or {}).get("adresse")
            if a is not None and 0 <= a and a + points * axe["taille"] <= len(cible):
                r[cle] = {"adresse": a}
    v = damos.valeurs_carte(projet, c, cible, r)
    egales, correlation = _ressemblance(damos._brutes(c, projet["binaire"], c["adresse"], gros) or [],
                                        damos._brutes(c, cible, adresse, gros) or [])
    chevauche = []
    for k, (autre, ra) in enumerate(zip(projet["cartes"], resultats)):
        a = ra.get("adresse")
        if k != i and a is not None and ra["statut"] != damos.DEDUITE and a < adresse + n and adresse < a + _octets_carte(autre):
            chevauche.append({"i": k, "nom": autre["nom"]})
            if len(chevauche) == 5:
                break
    return {"adresse": adresse, "hors": False, "z": v["z_cible"], "x": v["x_cible"], "y": v["y_cible"],
            "adresse_x": (r.get("x") or {}).get("adresse"), "adresse_y": (r.get("y") or {}).get("adresse"),
            "egales": egales, "total": c["cols"] * c["rows"], "correlation": _fini(correlation), "chevauche": chevauche}


def proposer_places(projet, cible, resultats, i):
    """Des places possibles pour la carte i autour de sa place supposée : celles où le fichier ressemble le plus aux
    valeurs du Damos. Renvoie {supposee, debut, fin, places: [{adresse, egales, total, correlation}]} — cinq au plus,
    la plus ressemblante d'abord ; aucune pour une valeur seule, un masque de bits ou des nombres à virgule."""
    if not 0 <= i < len(projet["cartes"]):
        raise ErreurDamos("Carte introuvable.")
    c = projet["cartes"][i]
    supposee, debut, fin = place_supposee(projet, resultats, i)
    out = {"supposee": supposee, "debut": debut, "fin": fin, "places": []}
    cellules, t = c["cols"] * c["rows"], c["taille"]
    if supposee is None or cellules < 4 or c.get("masque") or c.get("flottant") or t not in (1, 2, 4):
        return out
    gros, ordre = projet["gros_boutiste"], "big" if projet["gros_boutiste"] else "little"
    reference = damos._brutes(c, projet["binaire"], c["adresse"], gros) or []
    rangs = sorted({round(k * (cellules - 1) / (min(cellules, ECHANTILLON_PLACES) - 1)) for k in range(min(cellules, ECHANTILLON_PLACES))})
    ref = [reference[k] for k in rangs]
    if len(set(ref)) < 2:
        return out                                                     # carte plate : rien ne la distingue d'une autre
    signe, n = c["signe"], cellules * t
    meilleures = []
    for a in range(debut, min(fin, len(cible)) - n + 1):
        lues = [int.from_bytes(cible[a + k * t:a + k * t + t], ordre, signed=signe) for k in rangs]
        egales, corr = _ressemblance(ref, lues)
        note = egales / len(rangs) + (max(corr, 0) if corr is not None else 0)
        if egales * 3 >= len(rangs) or (corr is not None and corr >= 0.9):
            meilleures.append((note, a))
    meilleures.sort(key=lambda m: (-m[0], abs(m[1] - supposee)))
    for _, a in meilleures:
        if all(abs(a - p["adresse"]) >= n for p in out["places"]):     # pas deux fois la même place à un octet près
            e = essai_place(projet, cible, resultats, i, a)
            out["places"].append({k: e[k] for k in ("adresse", "egales", "total", "correlation")})
            if len(out["places"]) == 5:
                break
    return out


def recaler(data_dir, ident, sha, i, adresse, x=None, y=None):
    """Fixe à la main l'adresse de la carte i dans le fichier déposé (et, si on les donne, celles de ses axes).
    adresse None : retire le recalage, la carte reprend le résultat de la recherche.

    Refusé si la carte porte des retouches : elles sont rangées par adresse et resteraient à l'ancienne place.
    Renvoie (projet, cible, résultats) à jour. Lève ErreurDamos (message lisible)."""
    projet, cible, resultats = analyser(data_dir, ident, sha)
    if isinstance(i, bool) or not isinstance(i, int) or not 0 <= i < len(projet["cartes"]):
        raise ErreurDamos("Carte introuvable.")
    c = projet["cartes"][i]
    if retouches_par_carte(projet, resultats, lire_modifs(data_dir, ident, sha), cible).get(i):
        raise ErreurDamos("Cette carte porte des retouches : annule-les avant de changer sa place.")
    liste = lire_recalages(data_dir, ident)
    actuel = resultats[i] if resultats[i].get("manuel") else None
    # on retire le recalage qui vaut pour ce fichier : le sien, ou celui repris d'un fichier du même logiciel
    liste = [e for e in liste if not (e["i"] == i and (e.get("sha") == sha or (actuel and actuel.get("repris") and e["adresse"] == actuel["adresse"])))]
    if adresse is not None:
        if isinstance(adresse, bool) or not isinstance(adresse, int) or adresse < 0 or adresse + _octets_carte(c) > len(cible):
            raise ErreurDamos("Cette adresse sort du fichier.")
        e = {"i": i, "nom": c["nom"], "adresse": adresse, "sha": sha, "taille": len(cible), "le": int(time.time())} | _signature_place(c, cible, adresse)
        for cle, a, points in (("x", x, c["cols"]), ("y", y, c["rows"])):
            axe = c.get(cle)
            if a is None or not axe or "adresse" not in axe:
                continue
            if isinstance(a, bool) or not isinstance(a, int) or a < 0 or a + points * axe["taille"] > len(cible):
                raise ErreurDamos(f"L'adresse de l'axe {cle.upper()} sort du fichier.")
            e[cle] = a
        liste.append(e)
        if len(liste) > RECALAGES_MAX:
            raise ErreurDamos("Trop de cartes recalées à la main pour ce Damos.")
    _ecrire(_chemin(data_dir, ident, ".recalages.json"), json.dumps(liste).encode("utf-8"))
    return analyser(data_dir, ident, sha)


# --- comparer deux fichiers avec les noms du Damos --------------------------------------------------

def _meme_decoupage(a, b, debut=0, fin=None):
    """Deux fichiers de même taille dont la calibration (de « debut » à « fin ») est presque partout identique : l'un
    est la version retouchée de l'autre, les cartes y sont aux mêmes adresses. Les zones vides (FF, 00), identiques
    dans n'importe quels fichiers, ne comptent pas."""
    if len(a) != len(b) or not a:
        return False
    if a == b:
        return True
    fin = len(a) if fin is None else min(fin, len(a))
    pas = max(64, (fin - debut) // 4096)
    egaux = total = 0
    for o in range(debut, fin - 64, pas):
        u = a[o:o + 64]
        if u.count(u[0]) == 64:
            continue
        total += 1
        egaux += u == b[o:o + 64]
    return total >= 8 and egaux >= 0.9 * total


def comparer(data_dir, ident, sha, sha_autre):
    """Les cartes du Damos dont les valeurs diffèrent entre le fichier déposé et un autre fichier (son fichier modifié,
    par exemple).

    Renvoie (projet, autre fichier, résultats de l'autre, bilan) — bilan : {mode, comparees, non_comparees,
    differentes: [{i, cellules, total, ecart_min, ecart_max}]}. mode « memes_adresses » quand l'autre fichier est une
    version retouchée du premier (les cartes sont lues aux mêmes adresses), « recherche » sinon."""
    projet, cible, resultats = analyser(data_dir, ident, sha)
    autre = lire_cible(data_dir, sha_autre)
    situees = [(r["adresse"], r["adresse"] + c["cols"] * c["rows"] * c["taille"]) for c, r in zip(projet["cartes"], resultats)
               if r.get("adresse") is not None]
    if situees and _meme_decoupage(cible, autre, min(x[0] for x in situees), max(x[1] for x in situees)):
        mode, res_autre = "memes_adresses", resultats
    else:
        mode = "recherche"
        _, _, res_autre = analyser(data_dir, ident, sha_autre)
    differentes, comparees, non = [], 0, 0
    for i, (c, r, r2) in enumerate(zip(projet["cartes"], resultats, res_autre)):
        a, b = r.get("adresse"), r2.get("adresse")
        if a is None or b is None:
            non += 1
            continue
        comparees += 1
        n = c["cols"] * c["rows"] * c["taille"]
        if cible[a:a + n] == autre[b:b + n] and not c.get("masque"):
            continue
        u = damos._physique(damos._brutes(c, cible, a, projet["gros_boutiste"]) or [], c["facteur"], c["decalage"])
        v = damos._physique(damos._brutes(c, autre, b, projet["gros_boutiste"]) or [], c["facteur"], c["decalage"])
        ecarts = [q - p for p, q in zip(u, v) if p is not None and q is not None and p != q]
        cellules = sum(1 for p, q in zip(u, v) if p != q)
        if cellules:
            differentes.append({"i": i, "cellules": cellules, "total": c["cols"] * c["rows"],
                                "ecart_min": _fini(min(ecarts)) if ecarts else None, "ecart_max": _fini(max(ecarts)) if ecarts else None})
    bilan = {"mode": mode, "comparees": comparees, "non_comparees": non, "differentes": differentes}
    if mode == "memes_adresses":
        bilan |= _octets_differents(projet, cible, autre, resultats)
    return projet, autre, res_autre, bilan


def _octets_differents(projet, a, b, resultats):
    """Entre deux fichiers de même découpage : combien d'octets diffèrent, et combien hors des cartes retrouvées
    (checksums, zones que le Damos ne décrit pas, cartes non retrouvées). Renvoie {octets_differents, hors_cartes,
    plages_hors: [[début, fin]]} — plages regroupées, vingt au plus."""
    positions = []
    for o in range(0, len(a), 65536):
        u, v = a[o:o + 65536], b[o:o + 65536]
        if u != v:
            positions += [o + k for k, (p, q) in enumerate(zip(u, v)) if p != q]
            if len(positions) > 500000:
                break
    plages = []
    for c, r in zip(projet["cartes"], resultats):
        if r.get("adresse") is not None:
            plages.append((r["adresse"], r["adresse"] + c["cols"] * c["rows"] * c["taille"]))
    plages.sort()
    debuts = [p[0] for p in plages]
    fins_max, m = [], 0
    for _, fin in plages:
        m = max(m, fin)
        fins_max.append(m)
    hors = []
    for pos in positions:
        k = bisect.bisect_right(debuts, pos) - 1
        if k < 0 or fins_max[k] <= pos:
            hors.append(pos)
    groupes = []
    for pos in hors:
        if groupes and pos - groupes[-1][1] <= 16:
            groupes[-1][1] = pos + 1
        else:
            groupes.append([pos, pos + 1])
    return {"octets_differents": len(positions), "hors_cartes": len(hors), "plages_hors": groupes[:20], "plages_hors_total": len(groupes)}


# --- reporter un travail (ORI + MOD d'un autre fichier) sur le fichier à modifier -------------------

MODES_REPORT = ("ecart", "pct", "valeur")
PRES_DE_ZERO = 0.05          # part de la plus grande valeur d'une carte en dessous de laquelle un pourcentage ne dit plus rien
MODE_PROPOSE = "auto"        # la façon proposée par le plan pour chaque carte : le pourcentage, ou l'écart autour de zéro


def _coordonnees(c, rang):
    """(ligne, colonne) de la cellule de rang donné dans la mémoire — l'inverse de matcher.damos.cellule."""
    return (rang % c["rows"], rang // c["rows"]) if c.get("par_colonnes") else (rang // c["cols"], rang % c["cols"])


def _reelles(projet, c, fichier, adresse):
    return damos._physique(damos._brutes(c, fichier, adresse, projet["gros_boutiste"]) or [], c["facteur"], c["decalage"])


def _axes_reels(projet, c, fichier, r):
    """Les valeurs des axes rangés dans le fichier, pour savoir si deux versions ont les mêmes points d'appui."""
    v = damos.valeurs_carte(projet, c, fichier, r)
    return v["x_cible"], v["y_cible"]


def _nouvelle(mode, b, o, m):
    """La valeur à écrire dans le fichier à modifier (b), connaissant celle de l'ORI source (o) et du MOD source (m).

    Même valeur de départ : la cellule prend la valeur du MOD, quelle que soit la façon (le report est exact).
    En pourcentage, une valeur de départ nulle dans la source ne donne pas de pourcentage : on reporte l'écart."""
    if mode == "valeur" or b == o:
        return m
    if mode == "pct" and o:
        return b * (m / o)
    return b + (m - o)


def _croissant(axe):
    return bool(axe) and all(x is not None for x in axe) and all(p < q for p, q in zip(axe, axe[1:]))


def _poids(source, cible, n):
    """Pour chaque point de l'axe du fichier à modifier : (rang, part) — il se lit entre source[rang] et
    source[rang + 1], à `part` du chemin ; au-delà de l'axe source on reste à son bord. Mêmes axes (ou pas d'axe sur
    cette dimension) : chaque point se lit sur lui-même. None si les axes diffèrent et ne permettent pas de relire."""
    if n < 2 or source == cible:
        return [(k, 0.0) for k in range(n)]
    if not (_croissant(source) and _croissant(cible)) or len(source) != n or len(cible) != n:
        return None
    out = []
    for x in cible:
        if x <= source[0]:
            out.append((0, 0.0))
        elif x >= source[-1]:
            out.append((n - 1, 0.0))
        else:
            k = bisect.bisect_right(source, x) - 1
            out.append((k, (x - source[k]) / (source[k + 1] - source[k])))
    return out


def _relu(grille, px, py, ligne, col):
    """La grille de la source (lignes × colonnes) relue au point (ligne, col) du fichier à modifier : interpolation
    linéaire entre les points voisins de la source."""
    (k, u), (r, v) = px[col], py[ligne]

    def sur_la_ligne(rr):
        g = grille[rr]
        return g[k] + (g[k + 1] - g[k]) * u if u else g[k]
    bas = sur_la_ligne(r)
    return bas + (sur_la_ligne(r + 1) - bas) * v if v else bas


def _pourcentages(o, m):
    """Les pourcentages de changement (m par rapport à o) des cellules changées dont le départ n'est pas nul."""
    return [(q / p - 1) * 100 for p, q in zip(o, m) if p is not None and q is not None and p != q and p]


def _facon_proposee(o, m, b=None, partout=False):
    """« pct », ou « ecart » quand un pourcentage n'a pas de sens pour ce travail : une cellule changée part de zéro
    ou de tout près (moins de PRES_DE_ZERO de la plus grande valeur de la carte : +1,5 sur 0,3 ferait « +500 % »),
    les cellules changées ne sont pas toutes du même côté de zéro (cartes de correction), ou les cellules du fichier à
    modifier (b — celles que le MOD change, ou toutes si `partout`) ne sont pas de ce côté-là."""
    change = [p is not None and q is not None and p != q for p, q in zip(o, m)]
    cotes = {(p > 0) - (p < 0) for p, ch in zip(o, change) if ch}
    if len(cotes) != 1 or 0 in cotes:
        return "ecart"
    plus_grande = max(abs(p) for p in o if p is not None)
    if any(abs(p) < PRES_DE_ZERO * plus_grande for p, ch in zip(o, change) if ch):
        return "ecart"
    if b is not None:
        cote = cotes.pop()
        if any(x is not None and (x > 0) - (x < 0) != cote for x, ch in zip(b, change) if ch or partout):
            return "ecart"
    return "pct"


def _lecture_report(projet, i, ori, res_ori, mod, res_mod, cible, resultats):
    """Ce qu'il faut pour reporter la carte i : valeurs de la source (ORI, MOD), du fichier à modifier, et la façon de
    relire d'un jeu d'axes à l'autre. Renvoie {o, m, b, axes_travail, axes, px, py} — axes_travail : le MOD change
    aussi les axes de la carte ; axes : ceux du fichier à modifier n'ont pas les mêmes points que ceux de la source ;
    px, py : _poids pour chaque dimension, ou None si les axes ne permettent pas de relire."""
    c, r, ro, rm = projet["cartes"][i], resultats[i], res_ori[i], res_mod[i]
    xo, yo = _axes_reels(projet, c, ori, ro)
    xb, yb = _axes_reels(projet, c, cible, r)
    return {"o": _reelles(projet, c, ori, ro["adresse"]), "m": _reelles(projet, c, mod, rm["adresse"]),
            "b": _reelles(projet, c, cible, r["adresse"]),
            "axes_travail": _axes_reels(projet, c, mod, rm) != (xo, yo), "axes": (xo, yo) != (xb, yb),
            "px": _poids(xo, xb, c["cols"]), "py": _poids(yo, yb, c["rows"])}


def _relisible(v):
    """Les axes du fichier à modifier diffèrent de ceux de la source, et le changement peut être relu de l'un à l'autre."""
    return bool(v["axes"] and not v["axes_travail"] and v["px"] and v["py"])


def plan_report(data_dir, ident, sha, sha_ori, sha_mod):
    """Ce que le MOD source change par rapport à son ORI, carte par carte, et ce qui peut en être reporté sur le
    fichier à modifier (qui peut être d'une autre version du logiciel).

    Renvoie {cartes: [{i, cellules, total, etat, coche, ecart_min, ecart_max, pct_min, pct_max (None si un
    pourcentage n'a pas de sens : départ nul, valeurs de part et d'autre de zéro), facon (« pct » ou « ecart » : celle
    qui est proposée pour la carte), differentes_de_la_source, touchees_differentes (parmi les cellules que le MOD
    change), relu (les axes diffèrent et le report en pourcentage ou en écart sera relu aux points des axes du
    fichier à modifier)}], non_comparees, hors_cartes, octets_differents, mode_source}. etat :
      « identique »     la carte du fichier à modifier est la même que dans l'ORI source : report exact ;
      « differente »    elle en diffère déjà (autre version) : report en pourcentage, à relire ;
      « axes »          ses axes n'ont pas les mêmes points que ceux de la source ;
      « axes_travail »  le MOD source change aussi les axes de la carte : le report cellule à cellule est risqué ;
      « deduite »       sa position dans le fichier à modifier n'est pas prouvée ;
      « introuvable »   elle n'a pas été retrouvée dans le fichier à modifier : pas de report."""
    projet, cible, resultats = analyser(data_dir, ident, sha)
    _, mod, res_mod, bilan = comparer(data_dir, ident, sha_ori, sha_mod)
    _, ori, res_ori = analyser(data_dir, ident, sha_ori)
    cartes = []
    for d in bilan["differentes"]:
        i = d["i"]
        r = resultats[i]
        ligne = dict(d, differentes_de_la_source=0, touchees_differentes=0, relu=False, pct_min=None, pct_max=None)
        o = _reelles(projet, projet["cartes"][i], ori, res_ori[i]["adresse"])
        m = _reelles(projet, projet["cartes"][i], mod, res_mod[i]["adresse"])
        ligne["facon"] = _facon_proposee(o, m)
        if ligne["facon"] == "pct":
            pct = _pourcentages(o, m)
            ligne["pct_min"], ligne["pct_max"] = _fini(min(pct)), _fini(max(pct))
        if r.get("adresse") is None:
            etat = "introuvable"
        else:
            v = _lecture_report(projet, i, ori, res_ori, mod, res_mod, cible, resultats)
            ligne["differentes_de_la_source"] = sum(1 for p, q in zip(v["o"], v["b"]) if p != q)
            ligne["touchees_differentes"] = sum(1 for p, q, m in zip(v["o"], v["b"], v["m"]) if p != m and p != q)
            ligne["relu"] = _relisible(v)
            ligne["facon"] = _facon_proposee(v["o"], v["m"], v["b"], ligne["relu"])
            if r["statut"] == damos.DEDUITE:
                etat = "deduite"
            elif v["axes_travail"]:
                etat = "axes_travail"
            elif v["axes"]:
                etat = "axes"
            else:
                etat = "differente" if ligne["differentes_de_la_source"] else "identique"
        cartes.append(ligne | {"etat": etat, "coche": etat == "identique"})
    return {"cartes": cartes, "non_comparees": bilan["non_comparees"], "mode_source": bilan["mode"],
            "hors_cartes": bilan.get("hors_cartes"), "octets_differents": bilan.get("octets_differents"),
            "plages_hors": bilan.get("plages_hors", []), "plages_hors_total": bilan.get("plages_hors_total", 0)}


def _cellules_report(c, v, mode):
    """Les cellules à écrire pour reporter une carte : ([[ligne, colonne, valeur]], relu, cellules passées en écart).

    Mêmes axes : cellule à cellule, sur les cellules que le MOD change. Axes différents (et lisibles) : le
    pourcentage — ou l'écart — du travail est relu aux points des axes du fichier à modifier, si bien qu'une cellule
    reçoit le changement du point de fonctionnement qu'elle représente ; « valeur » reste cellule à cellule."""
    o, m, b = v["o"], v["m"], v["b"]
    change = [p is not None and q is not None and p != q for p, q in zip(o, m)]
    relu = _relisible(v) and mode != "valeur"
    if not relu:
        liste, en_ecart = [], 0
        for rang, (vb, vo, vm) in enumerate(zip(b, o, m)):
            if not change[rang] or vb is None:
                continue
            en_ecart += mode == "pct" and vb != vo and not vo
            liste.append([*_coordonnees(c, rang), _nouvelle(mode, vb, vo, vm)])
        return liste, False, en_ecart
    # un départ nul parmi les cellules changées : pas de pourcentage à relire, toute la carte passe en écart
    en_pct = mode == "pct" and all(vo for vo, ch in zip(o, change) if ch)
    neutre = 1.0 if en_pct else 0.0
    rang_de = lambda ligne, col: damos.cellule(c, ligne, col)
    grille = [[(m[k] / o[k] if en_pct else m[k] - o[k]) if change[k] else neutre
               for k in (rang_de(ligne, col) for col in range(c["cols"]))] for ligne in range(c["rows"])]
    liste = []
    for ligne in range(c["rows"]):
        for col in range(c["cols"]):
            vb, g = b[rang_de(ligne, col)], _relu(grille, v["px"], v["py"], ligne, col)
            if vb is None or abs(g - neutre) < 1e-12:
                continue
            liste.append([ligne, col, vb * g if en_pct else vb + g])
    return liste, True, 0 if en_pct or mode != "pct" else len(liste)


def reporter(data_dir, ident, sha, sha_ori, sha_mod, indices, mode=MODE_PROPOSE, modes=None):
    """Écrit, comme des retouches de l'éditeur, ce que le MOD source change dans les cartes choisies.

    mode : « pct » (même pourcentage que dans la source), « ecart » (même écart), « valeur » (la valeur du MOD) ou
    « auto » (la façon que le plan propose pour chaque carte : le pourcentage, ou l'écart quand les valeurs sont
    nulles ou de part et d'autre de zéro) ; modes : {indice de carte: mode} pour les cartes à reporter autrement.
    Là où la cellule part de la même valeur que dans l'ORI source, toutes les façons donnent la valeur du MOD. Rien
    n'est écrit dans le fichier déposé : les retouches s'ajoutent à celles de l'éditeur, où elles se relisent et
    s'annulent. Renvoie {cartes, cellules, bornees, relues, en_ecart, facons: {mode: cartes}, refusees: [{i, raison}]}."""
    modes = modes if isinstance(modes, dict) else {}
    if any(x not in MODES_REPORT + (MODE_PROPOSE,) for x in (mode, *modes.values())):
        raise ErreurDamos("Façon de reporter inconnue.")
    modes = {str(k): x for k, x in modes.items()}
    projet, cible, resultats = analyser(data_dir, ident, sha)
    _, mod, res_mod, bilan = comparer(data_dir, ident, sha_ori, sha_mod)
    _, ori, res_ori = analyser(data_dir, ident, sha_ori)
    differentes = {d["i"] for d in bilan["differentes"]}
    faites = cellules = bornees = relues = en_ecart = 0
    refusees, facons = [], {}
    for i in dict.fromkeys(indices if isinstance(indices, list) else []):
        if isinstance(i, bool) or not isinstance(i, int) or i not in differentes:
            refusees.append({"i": i, "raison": "le MOD source ne change pas cette carte"})
            continue
        c, r = projet["cartes"][i], resultats[i]
        if r.get("adresse") is None:
            refusees.append({"i": i, "raison": "carte non retrouvée dans le fichier à modifier"})
            continue
        v = _lecture_report(projet, i, ori, res_ori, mod, res_mod, cible, resultats)
        facon = modes.get(str(i), mode)
        if facon == MODE_PROPOSE:
            facon = _facon_proposee(v["o"], v["m"], v["b"], _relisible(v))
        # on part des valeurs du fichier déposé, pas de ses retouches : reporter deux fois donne le même résultat
        # (une cellule déjà retouchée à la main dans ces cartes prend la valeur du report)
        liste, relu, n_ecart = _cellules_report(c, v, facon)
        if not liste:
            continue
        try:
            _, n = modifier(data_dir, ident, sha, i, liste, confirme=True)
        except ErreurDamos as e:
            refusees.append({"i": i, "raison": str(e)})
            continue
        faites, cellules, bornees = faites + 1, cellules + len(liste), bornees + n
        relues, en_ecart = relues + relu, en_ecart + n_ecart
        facons[facon] = facons.get(facon, 0) + 1
    return {"cartes": faites, "cellules": cellules, "bornees": bornees, "relues": relues, "en_ecart": en_ecart,
            "facons": facons, "refusees": refusees}


# --- ce que l'interface affiche --------------------------------------------------------------------

COLONNES = ("i", "nom", "desc", "type", "cols", "rows", "unite", "dossiers", "adresse_damos", "adresse", "statut",
            "confiance", "modifiee", "axes", "octets", "retouches", "manuel")


def lignes(projet, resultats=None, modifs=None, cible=None):
    """Une ligne par carte, dans l'ordre de COLONNES. Sans résultats : le Damos seul (pas de fichier à modifier).

    retouches : nombre de cellules de la carte retouchées dans l'éditeur (modifs : ce que rend lire_modifs).
    manuel : voir _manuel (place fixée à la main).

    axes : « ok », « partiel » (un axe au moins non retrouvé) ou « » (pas d'axe dans le binaire).
    octets : place occupée dans le binaire (pour retrouver la carte qui contient une adresse)."""
    out = []
    retouches = retouches_par_carte(projet, resultats, modifs, cible) if resultats and modifs else {}
    for i, c in enumerate(projet["cartes"]):
        r = resultats[i] if resultats else None
        axes = ""
        if r:
            etats = [r[k]["statut"] for k in ("x", "y") if k in r]
            if etats:
                axes = "partiel" if damos.INTROUVABLE in etats else "ok"
        out.append([i, c["nom"], c["desc"], c["type"], c["cols"], c["rows"], c["unite"], c["dossiers"], c["adresse"],
                    r["adresse"] if r else None, r["statut"] if r else "", r["confiance"] if r else 0,
                    bool(r and r["modifiee"]), axes, c["cols"] * c["rows"] * c["taille"], retouches.get(i, 0),
                    _manuel(r)])
    return out


def _manuel(r):
    """0 : place trouvée par la recherche ; 1 : fixée à la main sur ce fichier ; 2 : reprise d'un fichier du même logiciel."""
    return 0 if not r or not r.get("manuel") else 2 if r.get("repris") else 1


def _nom_dossier(projet, d):
    """« SBKP: "System Breakpoint Tables" » tel quel ; « EPMI: "<void>" » (dossier sans description) → « EPMI »."""
    return projet.get("dossiers", {}).get(d, "").replace(': "<void>"', "")


def dossiers_utilises(projet):
    """Dossiers du projet qui contiennent au moins une carte : [(identifiant, nom, nombre)], par nom."""
    n = {}
    for c in projet["cartes"]:
        for d in c["dossiers"]:
            n[d] = n.get(d, 0) + 1
    return sorted(((k, _nom_dossier(projet, k) or f"dossier {k}", v) for k, v in n.items()), key=lambda x: x[1].lower())


def detail(projet, i, cible=None, resultats=None, modifs=None, autre=None, resultats_autre=None):
    """Tout ce qu'il faut pour afficher une carte : définition, valeurs du Damos et du fichier, adresses.

    autre / resultats_autre : un second fichier à comparer ; ses valeurs sont rendues dans « z_autre ».

    Avec des retouches (modifs), « z_cible » donne les valeurs retouchées et « z_origine » celles du fichier déposé
    (None si la carte n'a pas été retouchée)."""
    cartes = projet["cartes"]
    if not 0 <= i < len(cartes):
        raise ErreurDamos("Carte introuvable.")
    c = cartes[i]
    r = resultats[i] if resultats else None
    if c["cols"] * c["rows"] > 20000:
        raise ErreurDamos("Carte trop grande pour être affichée ici.")
    v = damos.valeurs_carte(projet, c, cible, r)
    v["z_origine"], retouches = None, 0
    v["x_origine"] = v["y_origine"] = None
    if modifs and r and r.get("adresse") is not None and v["z_cible"]:
        debut, n = r["adresse"], c["cols"] * c["rows"] * c["taille"]
        plages = [(debut - 3, debut + n)] + [(r[k]["adresse"], r[k]["adresse"] + points * c[k]["taille"]) for k, points in (("x", c["cols"]), ("y", c["rows"]))
                                             if "adresse" in c.get(k, {}) and (r.get(k) or {}).get("adresse") is not None]
        if any(g <= a < d for a in modifs for g, d in plages):
            apres = damos.valeurs_carte(projet, c, appliquer(cible, modifs), r)
            retouche = apres["z_cible"]
            retouches = sum(1 for avant, apres_ in zip(v["z_cible"], retouche) for p, q in zip(avant, apres_) if p != q)
            if retouches:
                v["z_origine"], v["z_cible"] = v["z_cible"], retouche
            for k in ("x", "y"):                                             # un axe retouché : ses points d'avant sont gardés à côté
                if apres[k + "_cible"] != v[k + "_cible"]:
                    v[k + "_origine"], v[k + "_cible"] = v[k + "_cible"], apres[k + "_cible"]
    mini, maxi = _etendue(c)
    v["z_autre"] = None
    if autre is not None and resultats_autre and resultats_autre[i].get("adresse") is not None:
        v["z_autre"] = damos.valeurs_carte(projet, c, autre, resultats_autre[i])["z_cible"]
    axes = {}
    for k in ("x", "y"):
        if k in c:
            a = c[k]
            axes[k] = {"unite": a["unite"], "nom": a["nom"], "decimales": a["decimales"], "facteur": a["facteur"],
                       "decalage": a["decalage"], "fixe": "valeurs" in a, "adresse_damos": a.get("adresse"),
                       "adresse": (r.get(k) or {}).get("adresse") if r else None,
                       "statut": (r.get(k) or {}).get("statut", "") if r else ""}
    return {"i": i, "nom": c["nom"], "desc": c["desc"], "type": c["type"], "cols": c["cols"], "rows": c["rows"],
            "taille": c["taille"], "signe": c["signe"], "unite": c["unite"], "facteur": c["facteur"],
            "decalage": c["decalage"], "decimales": c["decimales"], "adresse_damos": c["adresse"],
            "dossier": " · ".join(x for x in (_nom_dossier(projet, d) for d in c["dossiers"]) if x),
            "base": projet.get("base", 0),
            "adresse": r["adresse"] if r else None, "statut": r["statut"] if r else "",
            "confiance": r["confiance"] if r else 0, "modifiee": bool(r and r["modifiee"]),
            "axes": axes, "valeurs": v, "gros_boutiste": projet["gros_boutiste"],
            "flottant": bool(c.get("flottant")), "masque": c.get("masque", 0), "par_colonnes": bool(c.get("par_colonnes")),
            "retouches": retouches, "mini": mini, "maxi": maxi, "pas": _fini(abs(c["facteur"])), "manuel": _manuel(r)}


# --- éditeur : retouches du fichier à modifier -----------------------------------------------------

RETOUCHES_MAX = 200000          # cellules retouchées par fichier : très au-delà d'un travail réel


def _fini(v):
    return v if isinstance(v, (int, float)) and math.isfinite(v) else None


def _bornes(c):
    """Plus petite et plus grande valeur brute qu'une cellule de la carte peut contenir (None, None pour une virgule)."""
    if c.get("flottant"):
        return None, None
    if c.get("masque"):
        return 0, c["masque"] >> _decale(c["masque"])
    bits = 8 * c["taille"]
    return (-(1 << (bits - 1)), (1 << (bits - 1)) - 1) if c["signe"] else (0, (1 << bits) - 1)


def _decale(masque):
    """Rang du premier bit du masque."""
    return (masque & -masque).bit_length() - 1


def _etendue(c):
    """Plus petite et plus grande valeur réelle qu'une cellule peut afficher, ou (None, None)."""
    mini, maxi = _bornes(c)
    if mini is None:
        return None, None
    a, b = mini * c["facteur"] + c["decalage"], maxi * c["facteur"] + c["decalage"]
    return _fini(min(a, b)), _fini(max(a, b))


def _chemin_modifs(data_dir, ident, sha, ext=".modifs.json"):
    if not ID.fullmatch(ident or "") or not SHA.fullmatch(sha or ""):
        raise ErreurDamos("Fichier à modifier introuvable : dépose-le de nouveau.")
    return os.path.join(_dossier(data_dir, "cibles"), f"{sha}.{ident}{ext}")


def lire_modifs(data_dir, ident, sha):
    """Les retouches en cours : {adresse dans le fichier: octets de la cellule}."""
    try:
        with open(_chemin_modifs(data_dir, ident, sha), encoding="utf-8") as fh:
            return {int(a): bytes.fromhex(o) for a, o in json.load(fh).get("cellules", {}).items()}
    except (OSError, ValueError):
        return {}


APRES_RETOUCHES = []          # fonctions (data_dir, ident, sha, modifs) appelées après chaque écriture des retouches


def _ecrire_modifs(data_dir, ident, sha, modifs):
    _ecrire_modifs_seules(data_dir, ident, sha, modifs)
    for suite in APRES_RETOUCHES:
        try:
            suite(data_dir, ident, sha, modifs)
        except Exception:         # ce qui suit les retouches (projet de travail) ne doit jamais empêcher de retoucher
            pass


def _ecrire_modifs_seules(data_dir, ident, sha, modifs):
    chemin = _chemin_modifs(data_dir, ident, sha)
    for ext in (".modifie.bin", ".prepare.json"):                               # le fichier préparé n'est plus à jour
        try:
            os.remove(_chemin_modifs(data_dir, ident, sha, ext))
        except OSError:
            pass
    if not modifs:
        try:
            os.remove(chemin)
        except OSError:
            pass
        return
    _ecrire(chemin, json.dumps({"cellules": {str(a): o.hex() for a, o in sorted(modifs.items())}}).encode("utf-8"))
    for f in (f"{sha}.bin", f"{sha}.{ident}.json.gz"):       # on y travaille : les 48 h repartent de la dernière retouche
        try:
            os.utime(os.path.join(_dossier(data_dir, "cibles"), f))
        except OSError:
            pass


def appliquer(cible, modifs):
    """Le fichier déposé avec les retouches. Le fichier d'origine n'est pas touché."""
    out = bytearray(cible)
    for a, o in modifs.items():
        if 0 <= a and a + len(o) <= len(out):
            out[a:a + len(o)] = o
    return bytes(out)


def retouches_par_carte(projet, resultats, modifs, cible=None):
    """{indice de carte: nombre de cellules retouchées}. Une cellule compte pour chaque carte qui la contient ; avec
    un masque de bits (plusieurs calibrations dans le même octet), seulement si ses bits à elle ont changé."""
    adresses = sorted(modifs)
    out = {}
    if not adresses:
        return out
    for i, (c, r) in enumerate(zip(projet["cartes"], resultats)):
        a = r.get("adresse")
        if a is None:
            continue
        for cle, points in (("x", c["cols"]), ("y", c["rows"])):                # ses points d'axe retouchés comptent aussi
            axe, aa = c.get(cle), (r.get(cle) or {}).get("adresse")
            if axe and "adresse" in axe and aa is not None:
                n_axe = bisect.bisect_left(adresses, aa + points * axe["taille"]) - bisect.bisect_left(adresses, aa)
                if n_axe:
                    out[i] = out.get(i, 0) + n_axe
        g = bisect.bisect_left(adresses, a)
        d = bisect.bisect_left(adresses, a + c["cols"] * c["rows"] * c["taille"])
        if g == d:
            continue
        masque = c.get("masque")
        n = 0
        for k in range(g, d):
            adresse = adresses[k]
            if (adresse - a) % c["taille"]:
                continue
            if masque and cible is not None:
                ordre = "big" if projet["gros_boutiste"] else "little"
                avant = int.from_bytes(cible[adresse:adresse + c["taille"]], ordre)
                if not (avant ^ int.from_bytes(modifs[adresse], ordre)) & masque:
                    continue
            n += 1
        if n:
            out[i] = out.get(i, 0) + n
    return out


def resume_modifs(projet, resultats, modifs, cible=None):
    """Ce qui a été retouché : {cellules, cartes: [{i, nom, cellules}]}."""
    par_carte = retouches_par_carte(projet, resultats, modifs, cible)
    return {"cellules": len(modifs),
            "cartes": [{"i": i, "nom": projet["cartes"][i]["nom"], "cellules": n} for i, n in sorted(par_carte.items())]}


def modifier(data_dir, ident, sha, i, cellules, confirme=False):
    """Retouche des cellules d'une carte du fichier à modifier.

    cellules : [[ligne, colonne, valeur]] — valeur réelle (celle affichée, facteur et décalage compris), ou None pour
    rendre à la cellule sa valeur d'origine. La valeur est arrondie au pas de la carte et bornée à ce que la cellule
    peut contenir. Renvoie (fiche de la carte, nombre de valeurs bornées). Lève ErreurDamos (message lisible)."""
    projet, cible, resultats = analyser(data_dir, ident, sha)
    if not 0 <= i < len(projet["cartes"]):
        raise ErreurDamos("Carte introuvable.")
    c, r = projet["cartes"][i], resultats[i]
    if r.get("adresse") is None:
        raise ErreurDamos("Cette carte n'a pas été retrouvée dans le fichier : elle ne peut pas être modifiée.")
    if r["statut"] == damos.DEDUITE and not confirme:
        raise ErreurDamos("La position de cette carte n'est pas prouvée : vérifie-la, puis confirme pour la modifier.")
    if not isinstance(cellules, list) or not cellules or len(cellules) > c["cols"] * c["rows"]:
        raise ErreurDamos("Aucune cellule à modifier.")
    if not c["facteur"]:
        raise ErreurDamos("Le Damos donne un facteur nul à cette carte : ses valeurs ne peuvent pas être converties.")
    mini, maxi = _bornes(c)
    gros = projet["gros_boutiste"]
    ordre, taille, masque = "big" if gros else "little", c["taille"], c.get("masque", 0)
    modifs = lire_modifs(data_dir, ident, sha)
    bornees = 0
    for element in cellules:
        try:
            ligne, col, valeur = element
            ligne, col = int(ligne), int(col)
        except (TypeError, ValueError):
            raise ErreurDamos("Cellule mal désignée.")
        if not (0 <= ligne < c["rows"] and 0 <= col < c["cols"]):
            raise ErreurDamos("Cellule hors de la carte.")
        adresse = r["adresse"] + damos.cellule(c, ligne, col) * taille
        if adresse + taille > len(cible):
            raise ErreurDamos("Cellule hors du fichier.")
        origine = cible[adresse:adresse + taille]
        actuel = modifs.get(adresse, origine)          # un autre réglage du même octet a pu être retouché
        if valeur is None:
            if masque:                                 # on ne rend que ses bits à elle
                octets = ((int.from_bytes(actuel, ordre) & ~masque) | (int.from_bytes(origine, ordre) & masque)).to_bytes(taille, ordre)
            else:
                octets = origine
        else:
            if isinstance(valeur, bool) or not isinstance(valeur, (int, float)) or not math.isfinite(valeur):
                raise ErreurDamos("Valeur illisible : tape un nombre.")
            brut = (valeur - c["decalage"]) / c["facteur"]
            if c.get("flottant"):
                try:
                    octets = struct.pack((">" if gros else "<") + "f", brut)
                except (OverflowError, struct.error):
                    raise ErreurDamos("Valeur trop grande pour cette cellule.")
            else:
                brut = math.floor(brut + 0.5)          # au plus proche, la moitié vers le haut
                if brut < mini or brut > maxi:
                    brut, bornees = max(mini, min(maxi, brut)), bornees + 1
                if masque:
                    brut = (int.from_bytes(actuel, ordre) & ~masque) | ((brut << _decale(masque)) & masque)
                    octets = brut.to_bytes(taille, ordre)
                else:
                    octets = brut.to_bytes(taille, ordre, signed=c["signe"])
        if octets == origine:
            modifs.pop(adresse, None)
        else:
            modifs[adresse] = octets
    if len(modifs) > RETOUCHES_MAX:
        raise ErreurDamos("Trop de cellules retouchées sur ce fichier.")
    _ecrire_modifs(data_dir, ident, sha, modifs)
    return detail(projet, i, cible, resultats, modifs), bornees


class AxePartage(ErreurDamos):
    """L'axe à retoucher sert aussi à d'autres cartes : il faut le confirmer. `cartes` : leurs noms."""
    def __init__(self, cartes):
        super().__init__("Cet axe sert aussi à d'autres cartes : " + _cites(cartes) + ".")
        self.cartes = cartes


def modifier_axe(data_dir, ident, sha, i, cle, points, confirme=False, partage=False):
    """Retouche des points d'un axe (« x » ou « y ») de la carte i, quand il est rangé dans le fichier.

    points : [[rang, valeur]] — valeur réelle, ou None pour rendre au point sa valeur d'origine. Refusé si l'axe,
    croissant avant, ne le serait plus après. Un axe partagé avec d'autres cartes retrouvées demande `partage`
    (AxePartage sinon) : le changer les déplace toutes. Renvoie (fiche de la carte, nombre de valeurs bornées)."""
    projet, cible, resultats = analyser(data_dir, ident, sha)
    if isinstance(i, bool) or not isinstance(i, int) or not 0 <= i < len(projet["cartes"]):
        raise ErreurDamos("Carte introuvable.")
    c, r = projet["cartes"][i], resultats[i]
    if cle not in ("x", "y"):
        raise ErreurDamos("Axe inconnu.")
    axe, aa = c.get(cle), (r.get(cle) or {}).get("adresse")
    n = c["cols"] if cle == "x" else c["rows"]
    if r.get("adresse") is None or not axe or "adresse" not in axe or aa is None:
        raise ErreurDamos("Cet axe n'est pas rangé dans le fichier, ou n'y a pas été retrouvé : il ne peut pas être modifié.")
    if r["statut"] == damos.DEDUITE and not confirme:
        raise ErreurDamos("La position de cette carte n'est pas prouvée : vérifie-la, puis confirme pour la modifier.")
    if not isinstance(points, list) or not points or len(points) > n:
        raise ErreurDamos("Aucun point à modifier.")
    facteur, decalage, taille = axe.get("facteur") or 0, axe.get("decalage") or 0.0, axe["taille"]
    if not facteur:
        raise ErreurDamos("Le Damos donne un facteur nul à cet axe : ses valeurs ne peuvent pas être converties.")
    if aa + n * taille > len(cible):
        raise ErreurDamos("Axe hors du fichier.")
    gros, signe, flottant = projet["gros_boutiste"], bool(axe.get("signe")), bool(axe.get("flottant"))
    ordre = "big" if gros else "little"
    mini, maxi = (-(1 << (8 * taille - 1)), (1 << (8 * taille - 1)) - 1) if signe else (0, (1 << (8 * taille)) - 1)
    modifs = lire_modifs(data_dir, ident, sha)
    avant = damos._axe_valeurs(axe, n, appliquer(cible, modifs), aa, gros)
    nouvelles, bornees = dict(modifs), 0
    for element in points:
        try:
            rang, valeur = element
            rang = int(rang)
        except (TypeError, ValueError):
            raise ErreurDamos("Point mal désigné.")
        if not 0 <= rang < n:
            raise ErreurDamos("Point hors de l'axe.")
        adresse = aa + rang * taille
        origine = cible[adresse:adresse + taille]
        if valeur is None:
            octets = origine
        else:
            if isinstance(valeur, bool) or not isinstance(valeur, (int, float)) or not math.isfinite(valeur):
                raise ErreurDamos("Valeur illisible : tape un nombre.")
            brut = (valeur - decalage) / facteur
            if flottant:
                try:
                    octets = struct.pack((">" if gros else "<") + "f", brut)
                except (OverflowError, struct.error):
                    raise ErreurDamos("Valeur trop grande pour ce point.")
            else:
                brut = math.floor(brut + 0.5)
                if brut < mini or brut > maxi:
                    brut, bornees = max(mini, min(maxi, brut)), bornees + 1
                octets = brut.to_bytes(taille, ordre, signed=signe)
        if octets == origine:
            nouvelles.pop(adresse, None)
        else:
            nouvelles[adresse] = octets
    apres = damos._axe_valeurs(axe, n, appliquer(cible, nouvelles), aa, gros)
    if _croissant(avant) and not _croissant(apres):
        raise ErreurDamos("L'axe ne serait plus croissant : chaque point doit rester entre ses deux voisins.")
    if nouvelles != modifs and not partage:
        autres = [x["nom"] for k, (x, rx) in enumerate(zip(projet["cartes"], resultats)) if k != i and rx.get("adresse") is not None
                  and any((rx.get(q) or {}).get("adresse") == aa and "adresse" in x.get(q, {}) for q in ("x", "y"))]
        if autres:
            raise AxePartage(list(dict.fromkeys(autres)))
    if len(nouvelles) > RETOUCHES_MAX:
        raise ErreurDamos("Trop de cellules retouchées sur ce fichier.")
    _ecrire_modifs(data_dir, ident, sha, nouvelles)
    return detail(projet, i, cible, resultats, nouvelles), bornees


def annuler_modifs(data_dir, ident, sha, i=None):
    """Rend leur valeur d'origine à toutes les cellules retouchées, ou à celles d'une seule carte."""
    if i is None:
        _ecrire_modifs(data_dir, ident, sha, {})
        return
    projet, cible, resultats = analyser(data_dir, ident, sha)
    if not 0 <= i < len(projet["cartes"]):
        raise ErreurDamos("Carte introuvable.")
    c, a = projet["cartes"][i], resultats[i].get("adresse")
    if a is None:
        return
    fin, masque, ordre = a + c["cols"] * c["rows"] * c["taille"], c.get("masque", 0), "big" if projet["gros_boutiste"] else "little"
    modifs = {}
    for k, o in lire_modifs(data_dir, ident, sha).items():
        if not a <= k < fin:
            modifs[k] = o
        elif masque:
            origine = cible[k:k + len(o)]
            rendu = ((int.from_bytes(o, ordre) & ~masque) | (int.from_bytes(origine, ordre) & masque)).to_bytes(len(o), ordre)
            if rendu != origine:
                modifs[k] = rendu
    _ecrire_modifs(data_dir, ident, sha, modifs)


def preparer_fichier(data_dir, ident, sha):
    """Fabrique le fichier retouché (checksums corrigés seulement si leur schéma est prouvé) et le garde pour le
    téléchargement, dans la forme du fichier déposé : binaire, HEX ou S-Record.

    Renvoie {taille, cellules, cartes, forme, checksum: {statut, note, pret}}."""
    from matcher import checksum
    projet, cible, resultats = analyser(data_dir, ident, sha)
    modifs = lire_modifs(data_dir, ident, sha)
    if not modifs:
        raise ErreurDamos("Aucune retouche à enregistrer : le fichier est identique à celui que tu as déposé.")
    retouche = appliquer(cible, modifs)
    try:
        res = checksum.apply(retouche, projet.get("infos", {}).get("calculateur") or "")
    except Exception as e:                       # le correcteur ne doit jamais empêcher de récupérer son travail
        res = {"status": "inconnu", "note": f"Contrôle des checksums impossible ({e}). Vérifie-les avant flash.",
               "data": retouche, "ready": False}
    final = bytes(res.get("data") or retouche)
    if len(final) != len(retouche):
        final = retouche
    info = info_cible(data_dir, sha)
    forme = info.get("forme", "bin")
    if forme in ("hex", "srec"):                 # mêmes plages d'adresses que le fichier déposé, rien de plus
        base = info["base"]
        plages = info.get("segments") or [[base, len(final)]]
        final = (memoire.ecrire_hex if forme == "hex" else memoire.ecrire_srec)([(a, final[a - base:a - base + n]) for a, n in plages])
    _ecrire(_chemin_modifs(data_dir, ident, sha, ".modifie.bin"), final)
    resume = resume_modifs(projet, resultats, modifs, cible)
    compte_rendu = {"taille": len(final), "cellules": resume["cellules"], "cartes": len(resume["cartes"]), "forme": forme,
                    "checksum": {"statut": res.get("status", "inconnu"), "note": res.get("note", ""), "pret": bool(res.get("ready"))}}
    corrige = bytes(res.get("data") or retouche)
    _ecrire(_chemin_modifs(data_dir, ident, sha, ".prepare.json"), json.dumps(compte_rendu | {
        "octets_checksum": sum(1 for u, v in zip(retouche, corrige) if u != v) if len(corrige) == len(retouche) and corrige != retouche else 0,
        "sha_image": hashlib.sha256(corrige if len(corrige) == len(retouche) else retouche).hexdigest()}).encode("utf-8"))
    return compte_rendu


def fichier_modifie(data_dir, ident, sha):
    """Le fichier préparé par preparer_fichier."""
    try:
        with open(_chemin_modifs(data_dir, ident, sha, ".modifie.bin"), "rb") as fh:
            return fh.read()
    except OSError:
        raise ErreurDamos("Fichier modifié à préparer de nouveau (une retouche a été faite depuis).")


# --- contrôle avant envoi ---------------------------------------------------------------------------

SEUIL_ECART_PCT = 50.0        # une cellule qui change de plus que cela est signalée
CARTES_CITEES = 6             # noms de cartes cités dans une remarque


def preparation(data_dir, ident, sha):
    """Le compte rendu de la dernière préparation du fichier retouché, s'il est encore à jour ; sinon None."""
    try:
        with open(_chemin_modifs(data_dir, ident, sha, ".prepare.json"), encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError, ErreurDamos):
        return None


def _cites(noms):
    noms = list(dict.fromkeys(noms))
    return ", ".join(noms[:CARTES_CITEES]) + (f" et {len(noms) - CARTES_CITEES} autres" if len(noms) > CARTES_CITEES else "")


def _pluriel(n, mot, pluriel=None):
    return f"{n} {mot if n < 2 else pluriel or mot + 's'}"


def _controle(projet, resultats, ori, mod):
    """Ce qui distingue deux images de même découpage (l'ORI et sa version retouchée), carte par carte.

    Renvoie {cartes, axes, octets} — voir controler."""
    gros = projet["gros_boutiste"]
    plages = sorted((r["adresse"], r["adresse"] + _octets_carte(c), k) for k, (c, r) in enumerate(zip(projet["cartes"], resultats))
                    if r.get("adresse") is not None)
    debuts = [p[0] for p in plages]
    plus_longue = max((b - a for a, b, _ in plages), default=0)
    cartes, axes, axes_vus = [], [], set()
    for i, (c, r) in enumerate(zip(projet["cartes"], resultats)):
        a = r.get("adresse")
        if a is None:
            continue
        n = _octets_carte(c)
        for cle, points in (("x", c["cols"]), ("y", c["rows"])):                # un axe rangé dont les octets ont changé
            axe, ra = c.get(cle), r.get(cle) or {}
            if not axe or "adresse" not in axe or ra.get("adresse") is None or points < 2:
                continue
            aa, m = ra["adresse"], points * axe["taille"]
            if ori[aa:aa + m] == mod[aa:aa + m] or (aa, m) in axes_vus:
                continue
            axes_vus.add((aa, m))
            avant = damos._axe_valeurs(axe, points, ori, aa, gros)
            apres = damos._axe_valeurs(axe, points, mod, aa, gros)
            axes.append({"i": i, "nom": c["nom"], "axe": cle.upper(), "adresse": aa, "fin": aa + m,
                         "croissant_avant": _croissant(avant), "croissant_apres": _croissant(apres)})
        if ori[a:a + n] == mod[a:a + n]:
            continue
        o, m = _reelles(projet, c, ori, a), _reelles(projet, c, mod, a)
        change = [(p, q) for p, q in zip(o, m) if p != q]
        if not change:
            continue                                                            # un masque de bits : d'autres bits de l'octet ont changé
        ecarts = [q - p for p, q in change if p is not None and q is not None]
        avec_pct = _facon_proposee(o, m) == "pct"
        pct = _pourcentages(o, m) if avec_pct else []
        grande = max((abs(p) for p in o if p is not None), default=0)
        mini, maxi = _bornes(c)
        limites = 0
        if mini is not None and c["facteur"]:
            bas, haut = sorted((mini * c["facteur"] + c["decalage"], maxi * c["facteur"] + c["decalage"]))
            limites = sum(1 for _, q in change if q is not None and (q <= bas or q >= haut))
        # autres cartes qui occupent les mêmes octets : la même table sous un autre nom (même place, même taille) ne compte pas
        partage, k = [], bisect.bisect_left(debuts, a - plus_longue)
        while k < len(plages) and plages[k][0] < a + n:
            da, db, autre = plages[k]
            if autre != i and db > a and (da, db) != (a, a + n) and mod[max(a, da):min(a + n, db)] != ori[max(a, da):min(a + n, db)]:
                partage.append(projet["cartes"][autre]["nom"])
            k += 1
        apres = [q for q in m if q is not None]
        cartes.append({
            "i": i, "nom": c["nom"], "desc": c["desc"], "unite": c["unite"], "cellules": len(change), "total": c["cols"] * c["rows"],
            "ecart_min": _fini(min(ecarts)) if ecarts else None, "ecart_max": _fini(max(ecarts)) if ecarts else None,
            "pct_min": _fini(min(pct)) if pct else None, "pct_max": _fini(max(pct)) if pct else None,
            "apres_min": _fini(min(apres)) if apres else None, "apres_max": _fini(max(apres)) if apres else None,
            "a_la_limite": limites,
            "signe": sum(1 for p, q in change if p is not None and q is not None and p * q < 0),
            "forts": sum(1 for p, q in change if p is not None and q is not None and abs(p) >= PRES_DE_ZERO * grande and p
                         and abs(q / p - 1) * 100 > SEUIL_ECART_PCT),
            "position": "deduite" if r["statut"] == damos.DEDUITE else "manuel" if r.get("manuel") else "",
            "partage": partage[:CARTES_CITEES]})
    return {"cartes": cartes, "axes": axes, "octets": _octets_differents(projet, ori, mod, resultats)}


def controler(data_dir, ident, sha, sha_autre=None, nom="", nom_autre=""):
    """Contrôle avant envoi. Sans second fichier : les retouches de l'éditeur (le fichier déposé avec ses retouches).
    Avec : un fichier retouché ailleurs (sha_autre), comparé au fichier déposé — ils doivent avoir le même découpage.

    Renvoie {source: « retouches » | « autre », cartes: [{i, nom, cellules, total, ecart_min, ecart_max, pct_min,
    pct_max, apres_min, apres_max, a_la_limite, signe, forts, position, partage}], axes: [{i, nom, axe,
    croissant_avant, croissant_apres}], octets: {octets_differents, hors_cartes, plages_hors…, checksum},
    checksum: {statut, note, pret} ou None, points: [{niveau: ok | attention | alerte, titre, detail}],
    alertes, attentions, resume (texte pour le dossier)}. Lève ErreurDamos (message lisible)."""
    projet, cible, resultats = analyser(data_dir, ident, sha)
    titre = fiche(data_dir, ident)["titre"]
    checksum, octets_checksum, prepare = None, 0, None
    if sha_autre:
        mod = lire_cible(data_dir, sha_autre)
        situees = [(r["adresse"], r["adresse"] + _octets_carte(c)) for c, r in zip(projet["cartes"], resultats) if r.get("adresse") is not None]
        if len(mod) != len(cible) or not situees or not _meme_decoupage(cible, mod, min(x[0] for x in situees), max(x[1] for x in situees)):
            raise ErreurDamos("Les deux fichiers n'ont pas le même découpage : le second n'est pas la version retouchée du premier.")
        from matcher import checksum as correcteur
        try:
            res = correcteur.apply(mod, projet.get("infos", {}).get("calculateur") or "")
            statut = res.get("status", "inconnu")
            if statut == "corrige":                  # l'outil aurait eu des sommes à corriger : celles du fichier ne tombent pas juste
                checksum = {"statut": "faux", "pret": False, "note": "Les checksums de ce fichier ne tombent pas juste : "
                            f"{res.get('blocks_corrected') or 'des'} bloc(s) seraient à corriger."}
            else:
                checksum = {"statut": statut, "note": res.get("note", ""), "pret": bool(res.get("ready"))}
        except Exception as e:
            checksum = {"statut": "inconnu", "note": f"Contrôle des checksums impossible ({e}).", "pret": False}
    else:
        modifs = lire_modifs(data_dir, ident, sha)
        mod = appliquer(cible, modifs)
        prepare = preparation(data_dir, ident, sha)
        if prepare:
            checksum, octets_checksum = prepare["checksum"], prepare.get("octets_checksum", 0)
    d = _controle(projet, resultats, cible, mod)
    cartes, axes, octets = d["cartes"], d["axes"], d["octets"]
    octets["checksum"] = octets_checksum
    if axes:                                   # un axe retouché a son propre point de contrôle : ses octets ne sont pas « hors des cartes »
        dans_un_axe = {k for x in axes for k in range(x["adresse"], x["fin"]) if cible[k] != mod[k]}
        hors_des_corps = {k for k in dans_un_axe if not any(r.get("adresse") is not None and r["adresse"] <= k < r["adresse"] + _octets_carte(c)
                                                            for c, r in ((projet["cartes"][y["i"]], resultats[y["i"]]) for y in cartes))}
        gardees = [p for p in octets["plages_hors"] if not all(k in dans_un_axe for k in range(p[0], p[1]))]
        octets["plages_hors_total"] = max(0, octets["plages_hors_total"] - (len(octets["plages_hors"]) - len(gardees)))
        octets["plages_hors"], octets["hors_cartes"] = gardees, max(0, octets["hors_cartes"] - len(hors_des_corps))
    points = []

    def point(niveau, titre_, detail):
        points.append({"niveau": niveau, "titre": titre_, "detail": detail})

    cellules = sum(c["cellules"] for c in cartes)
    if not octets["octets_differents"]:
        point("attention", "Retouches", "Aucune différence avec le fichier déposé : il n'y a rien à envoyer.")
    else:
        point("ok", "Retouches", f"{_pluriel(cellules, 'cellule')} dans {_pluriel(len(cartes), 'carte')} "
                                 f"({_pluriel(octets['octets_differents'], 'octet')} différent{'s' if octets['octets_differents'] > 1 else ''}).")
        casses = [x for x in axes if x["croissant_avant"] and not x["croissant_apres"]]
        if casses:
            point("alerte", "Axes", "Axe qui n'est plus croissant : " + _cites(f"{x['axe']} de {x['nom']}" for x in casses) + ".")
        elif axes:
            point("attention", "Axes", f"{_pluriel(len(axes), 'axe modifié', 'axes modifiés')}, toujours dans l'ordre : "
                                       + _cites(f"{x['axe']} de {x['nom']}" for x in axes) + ".")
        else:
            point("ok", "Axes", "Aucun axe n'a changé.")
        limite = [c for c in cartes if c["a_la_limite"]]
        if limite:
            point("attention", "Valeurs à la limite", f"{_pluriel(sum(c['a_la_limite'] for c in limite), 'cellule')} à la plus petite ou "
                  "la plus grande valeur que la cellule peut contenir : " + _cites(c["nom"] for c in limite) + ".")
        else:
            point("ok", "Valeurs à la limite", "Aucune cellule retouchée n'est en butée.")
        forts = [c for c in cartes if c["forts"]]
        if forts:
            point("attention", "Écarts forts", f"{_pluriel(sum(c['forts'] for c in forts), 'cellule')} change{'nt' if sum(c['forts'] for c in forts) > 1 else ''} "
                  f"de plus de {SEUIL_ECART_PCT:g} % : " + _cites(c["nom"] for c in forts) + ".")
        else:
            point("ok", "Écarts forts", f"Aucune cellule ne change de plus de {SEUIL_ECART_PCT:g} %.")
        signes = [c for c in cartes if c["signe"]]
        if signes:
            point("attention", "Changement de signe", f"{_pluriel(sum(c['signe'] for c in signes), 'cellule')} passe{'nt' if sum(c['signe'] for c in signes) > 1 else ''} "
                  "de l'autre côté de zéro : " + _cites(c["nom"] for c in signes) + ".")
        partagees = [c for c in cartes if c["partage"]]
        if partagees:
            point("attention", "Cartes qui se chevauchent", "Des cellules retouchées appartiennent aussi à une autre carte : "
                  + _cites(f"{c['nom']} (avec {c['partage'][0]})" for c in partagees) + ".")
        incertaines = [c for c in cartes if c["position"]]
        if incertaines:
            point("attention", "Positions non prouvées", "Cartes retouchées dont la place n'a pas été trouvée par la recherche : "
                  + _cites(f"{c['nom']} ({'position déduite' if c['position'] == 'deduite' else 'placée à la main'})" for c in incertaines) + ".")
        hors = octets["hors_cartes"]
        if not hors:
            point("ok", "Octets hors des cartes", "Tous les octets changés sont dans des cartes retrouvées.")
        else:
            ou = ", ".join(f"0x{a:X}" for a, _ in octets["plages_hors"][:6]) + ("…" if octets["plages_hors_total"] > 6 else "")
            point("attention", "Octets hors des cartes", f"{_pluriel(hors, 'octet')} change{'nt' if hors > 1 else ''} hors des cartes "
                  f"retrouvées (checksums, zones que le Damos ne décrit pas, cartes non retrouvées) : {ou}.")
        if checksum is None:
            point("attention", "Checksums", "Le fichier retouché n'est pas encore préparé : les checksums ne sont pas contrôlés.")
        elif checksum["statut"] == "faux":
            point("alerte", "Checksums", checksum["note"])
        elif checksum["pret"] or checksum["statut"] == "ok":
            point("ok", "Checksums", (f"{_pluriel(octets_checksum, 'octet')} de checksum corrigé{'s' if octets_checksum > 1 else ''} à la préparation. " if octets_checksum else "")
                  + (checksum["note"] or "Checksums justes."))
        else:
            point("attention", "Checksums", checksum["note"] or "Schéma de checksum non reconnu : à corriger avec ton outil habituel avant flash.")
    alertes = sum(1 for x in points if x["niveau"] == "alerte")
    attentions = sum(1 for x in points if x["niveau"] == "attention")

    # le résumé pour le dossier
    def nombre(v):
        return "—" if v is None else f"{v:+.4g}"
    quoi = f"« {nom_autre or 'second fichier'} » comparé à « {nom or 'fichier déposé'} »" if sha_autre else f"retouches de « {nom or 'fichier déposé'} »"
    lignes = [f"Contrôle avant envoi — {quoi}", f"Damos : {titre}", time.strftime("Le %d/%m/%Y à %H:%M"), ""]
    lignes.append("Rien à signaler." if not alertes and not attentions else
                  " · ".join(x for x in (_pluriel(alertes, "alerte") if alertes else "", _pluriel(attentions, "point à regarder", "points à regarder") if attentions else "") if x) + ".")
    for niveau, tete in (("alerte", "ALERTE"), ("attention", "À regarder"), ("ok", "Sans remarque")):
        for x in points:
            if x["niveau"] == niveau:
                lignes.append(f"[{tete}] {x['titre']} : {x['detail']}")
    if cartes:
        lignes += ["", "Cartes retouchées :"]
        for c in cartes:
            ecart = nombre(c["ecart_min"]) if c["ecart_min"] == c["ecart_max"] else f"de {nombre(c['ecart_min'])} à {nombre(c['ecart_max'])}"
            pct = "" if c["pct_min"] is None else (f" ({c['pct_min']:+.1f} %)" if abs(c["pct_min"] - c["pct_max"]) < 0.05 else f" ({c['pct_min']:+.1f} % à {c['pct_max']:+.1f} %)")
            lignes.append(f"  {c['nom']} — {c['cellules']}/{c['total']} cellules, {ecart} {c['unite']}".rstrip() + pct + (f" — {c['desc']}" if c["desc"] else ""))
    return {"source": "autre" if sha_autre else "retouches", "cartes": cartes, "axes": axes, "octets": octets, "checksum": checksum,
            "prepare": bool(prepare), "points": points, "alertes": alertes, "attentions": attentions, "resume": "\n".join(lignes) + "\n"}


# --- rapport des retouches ----------------------------------------------------------------------------

RAPPORT_CELLULES = 80         # au-delà, une carte n'est que résumée dans le rapport à imprimer (le CSV garde tout)


def rapport(data_dir, ident, sha, nom=""):
    """Tout ce que les retouches de l'éditeur changent, carte par carte et cellule par cellule.

    Renvoie {titre, fichier, taille, date, controle (voir controler), cellules, cartes: [{i, nom, desc, unite, type,
    cols, rows, adresse, decimales, unite_x, unite_y, cellules: [{ligne, col, x, y, avant, apres, ecart, pct}],
    axes: [{axe, rang, avant, apres}], ecart_min, ecart_max}]}. pct : None quand la cellule part de zéro."""
    projet, cible, resultats = analyser(data_dir, ident, sha)
    modifs = lire_modifs(data_dir, ident, sha)
    cartes = []
    for i in sorted(retouches_par_carte(projet, resultats, modifs, cible)):
        c = projet["cartes"][i]
        d = detail(projet, i, cible, resultats, modifs)
        v = d["valeurs"]
        x, y = v["x_cible"] or v["x"], v["y_cible"] or v["y"]
        cellules = []
        if v["z_origine"]:
            for ligne, (avant, apres) in enumerate(zip(v["z_origine"], v["z_cible"])):
                for col, (p, q) in enumerate(zip(avant, apres)):
                    if p != q:
                        cellules.append({"ligne": ligne, "col": col, "x": x[col] if x and c["cols"] > 1 else None,
                                         "y": y[ligne] if y and c["type"] == "carte" else None, "avant": p, "apres": q,
                                         "ecart": _fini(q - p) if p is not None and q is not None else None,
                                         "pct": _fini((q / p - 1) * 100) if p and q is not None else None})
        axes = [{"axe": k.upper(), "rang": rang, "avant": p, "apres": q}
                for k in ("x", "y") if v[k + "_origine"] for rang, (p, q) in enumerate(zip(v[k + "_origine"], v[k + "_cible"])) if p != q]
        if not cellules and not axes:
            continue                                                         # même table sous un autre nom, bits d'un autre réglage…
        ecarts = [x_["ecart"] for x_ in cellules if x_["ecart"] is not None]
        cartes.append({"i": i, "nom": c["nom"], "desc": c["desc"], "unite": c["unite"], "type": c["type"], "cols": c["cols"], "rows": c["rows"],
                       "adresse": resultats[i]["adresse"], "decimales": c.get("decimales", 0),
                       "unite_x": (c.get("x") or {}).get("unite", ""), "unite_y": (c.get("y") or {}).get("unite", ""),
                       "cellules": cellules, "axes": axes, "ecart_min": min(ecarts) if ecarts else None, "ecart_max": max(ecarts) if ecarts else None,
                       "position": "deduite" if resultats[i]["statut"] == damos.DEDUITE else "manuel" if resultats[i].get("manuel") else ""})
    return {"titre": fiche(data_dir, ident)["titre"], "fichier": nom or "fichier déposé", "taille": len(cible), "date": time.strftime("%d/%m/%Y à %H:%M"),
            "controle": controler(data_dir, ident, sha, None, nom), "cellules": sum(len(c["cellules"]) for c in cartes),
            "points_axes": sum(len(c["axes"]) for c in cartes), "cartes": cartes,
            # les adresses comme l'onglet les affiche : position dans le fichier pour un projet .ols, adresse du calculateur pour un A2L
            "base": base_cible(data_dir, projet, sha) if projet.get("source") == "a2l" else 0}


def rapport_csv(r, sep=";"):
    """Le rapport cellule par cellule, pour un tableur (UTF-8 avec BOM, séparateur « ; », virgule décimale)."""
    def n(v):
        return "" if v is None else f"{v:.6f}".rstrip("0").rstrip(".").replace(".", ",")

    def propre(t):
        t = str(t).replace("\r", " ").replace("\n", " ")
        if t[:1] in ("=", "+", "-", "@") and not re.fullmatch(r"[+-]?[0-9][0-9,]*", t):      # jamais de formule dans un tableur
            t = "'" + t
        return '"' + t.replace('"', '""') + '"' if sep in t or '"' in t else t

    out = [sep.join(["carte", "description", "unité", "adresse", "élément", "ligne", "colonne", "axe X", "axe Y", "avant", "après", "écart", "pour cent"])]
    for c in r["cartes"]:
        tete = [c["nom"], c["desc"], c["unite"], f"0x{c['adresse'] + r['base']:X}"]
        for a in c["axes"]:
            out.append(sep.join(propre(x) for x in tete + [f"axe {a['axe']}", "", a["rang"] + 1, "", "", n(a["avant"]), n(a["apres"]),
                                                             n(a["apres"] - a["avant"]) if a["avant"] is not None and a["apres"] is not None else "", ""]))
        for x in c["cellules"]:
            out.append(sep.join(propre(t) for t in tete + ["cellule", x["ligne"] + 1, x["col"] + 1, n(x["x"]), n(x["y"]), n(x["avant"]), n(x["apres"]),
                                                             n(x["ecart"]), n(x["pct"])]))
    return "\ufeff" + "\r\n".join(out) + "\r\n"


def export_a2l(projet, resultats=None, base=0, titre="", deduites=False, taille=0):
    """Le Damos en description A2L. Sans résultats : à ses propres adresses. Avec : « recalé », chaque carte à
    l'adresse où elle a été retrouvée dans le fichier à modifier — les introuvables sont laissées de côté, les
    positions déduites aussi sauf si on les demande (elles sont alors marquées « position à vérifier »).

    base : ce qui s'ajoute à une position dans le fichier pour donner l'adresse écrite (0 : positions dans le fichier).
    Renvoie (octets, {cartes, axes, axes_sans_points, dossiers, introuvables, deduites, deduites_incluses})."""
    adresses, a_verifier, n = [], [], {"introuvables": 0, "deduites": 0, "deduites_incluses": bool(deduites)}
    for i, c in enumerate(projet["cartes"]):
        if resultats is None:
            adresses.append({"adresse": c["adresse"], "x": (c.get("x") or {}).get("adresse"), "y": (c.get("y") or {}).get("adresse")})
            continue
        r = resultats[i]
        if r.get("adresse") is None:
            n["introuvables"] += 1
            adresses.append(None)
            continue
        if r["statut"] == damos.DEDUITE:
            n["deduites"] += 1
            if not deduites:
                adresses.append(None)
                continue
            a_verifier.append(i)
        adresses.append({"adresse": r["adresse"], "x": (r.get("x") or {}).get("adresse"), "y": (r.get("y") or {}).get("adresse")})
    contenu, bilan = a2l_ecrit.ecrire(projet, adresses, base, titre, a_verifier, lambda d: _nom_dossier(projet, d), taille)
    return contenu, bilan | n


def export_csv(projet, resultats=None, sep=";"):
    """La liste des cartes avec leurs adresses, pour un tableur (UTF-8 avec BOM, séparateur « ; »)."""
    def hexa(v):
        return "" if v is None else f"0x{v:X}"

    def propre(t):
        t = str(t).replace("\r", " ").replace("\n", " ")
        if t[:1] in ("=", "+", "-", "@"):         # jamais de formule dans un tableur
            t = "'" + t
        return '"' + t.replace('"', '""') + '"' if sep in t or '"' in t else t

    tete = ["nom", "description", "type", "colonnes", "lignes", "octets par cellule", "signé", "unité", "facteur",
            "décalage", "adresse Damos", "adresse fichier", "statut", "confiance", "valeurs différentes",
            "axe X Damos", "axe X fichier", "axe Y Damos", "axe Y fichier"]
    base = projet.get("base", 0)
    if base:                                     # les mêmes adresses telles que WinOLS les affiche
        tete += ["adresse Damos (WinOLS)", "adresse fichier (WinOLS)"]
    out = [sep.join(tete)]
    for i, c in enumerate(projet["cartes"]):
        r = resultats[i] if resultats else {}
        ligne = [c["nom"], c["desc"], c["type"], c["cols"], c["rows"], c["taille"],
                 "à virgule" if c.get("flottant") else "oui" if c["signe"] else "non",
                 c["unite"], f"{c['facteur']:g}", f"{c['decalage']:g}", hexa(c["adresse"]), hexa(r.get("adresse")),
                 damos.LIBELLES.get(r.get("statut"), ""), r.get("confiance", "") if r else "",
                 ("oui" if r.get("modifiee") else "non") if r and r.get("adresse") is not None else ""]
        for k in ("x", "y"):
            a = c.get(k) or {}
            ligne += [hexa(a.get("adresse")), hexa((r.get(k) or {}).get("adresse"))]
        if base:
            ligne += [f"{c['adresse'] + base:X}", "" if r.get("adresse") is None else f"{r['adresse'] + base:X}"]
        out.append(sep.join(propre(x) for x in ligne))
    return "﻿" + "\r\n".join(out) + "\r\n"
