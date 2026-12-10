"""Bibliothèque de Damos de l'atelier : projets WinOLS (.ols) importés, fichiers à modifier déposés pour analyse.

Tout est rangé dans data/damos/ (jamais dans le dépôt du logiciel, jamais envoyé ailleurs) :

    <id>.meta.json   ce qu'il faut pour la liste (véhicule, calculateur, nombre de cartes…)
    <id>.json.gz     les cartes du projet
    <id>.bin.gz      le binaire contenu dans le projet (sert de référence pour retrouver les cartes)
    cibles/<sha>.bin               un fichier déposé pour analyse (effacé après 48 h)
    cibles/<sha>.<id>.json.gz      le résultat de sa comparaison avec un Damos

Le projet .ols lui-même n'est pas conservé.
"""
import datetime as dt
import gzip
import hashlib
import json
import os
import re
import time
from collections import OrderedDict

from matcher import a2l, damos, memoire, ols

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
    for ext in (".meta.json", ".json.gz", ".bin.gz"):
        try:
            os.remove(_chemin(data_dir, ident, ext))
        except OSError:
            pass
    cibles = _dossier(data_dir, "cibles")
    for f in os.listdir(cibles):
        if f.endswith(f".{ident}.json.gz"):
            try:
                os.remove(os.path.join(cibles, f))
            except OSError:
                pass
    _projets.pop(ident, None)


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
            base, contenu = memoire.image(contenu)
        except memoire.ErreurMemoire as e:
            raise ErreurDamos(str(e))
        info = {"base": base, "forme": forme}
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


def analyser(data_dir, ident, sha):
    """Cherche les cartes du Damos dans le fichier déposé. Renvoie (projet, cible, résultats) ; le résultat est gardé."""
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


# --- ce que l'interface affiche --------------------------------------------------------------------

COLONNES = ("i", "nom", "desc", "type", "cols", "rows", "unite", "dossiers", "adresse_damos", "adresse", "statut",
            "confiance", "modifiee", "axes", "octets")


def lignes(projet, resultats=None):
    """Une ligne par carte, dans l'ordre de COLONNES. Sans résultats : le Damos seul (pas de fichier à modifier).

    axes : « ok », « partiel » (un axe au moins non retrouvé) ou « » (pas d'axe dans le binaire).
    octets : place occupée dans le binaire (pour retrouver la carte qui contient une adresse)."""
    out = []
    for i, c in enumerate(projet["cartes"]):
        r = resultats[i] if resultats else None
        axes = ""
        if r:
            etats = [r[k]["statut"] for k in ("x", "y") if k in r]
            if etats:
                axes = "partiel" if damos.INTROUVABLE in etats else "ok"
        out.append([i, c["nom"], c["desc"], c["type"], c["cols"], c["rows"], c["unite"], c["dossiers"], c["adresse"],
                    r["adresse"] if r else None, r["statut"] if r else "", r["confiance"] if r else 0,
                    bool(r and r["modifiee"]), axes, c["cols"] * c["rows"] * c["taille"]])
    return out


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


def detail(projet, i, cible=None, resultats=None):
    """Tout ce qu'il faut pour afficher une carte : définition, valeurs du Damos et du fichier, adresses."""
    cartes = projet["cartes"]
    if not 0 <= i < len(cartes):
        raise ErreurDamos("Carte introuvable.")
    c = cartes[i]
    r = resultats[i] if resultats else None
    if c["cols"] * c["rows"] > 20000:
        raise ErreurDamos("Carte trop grande pour être affichée ici.")
    v = damos.valeurs_carte(projet, c, cible, r)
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
            "flottant": bool(c.get("flottant")), "masque": c.get("masque", 0), "par_colonnes": bool(c.get("par_colonnes"))}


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
