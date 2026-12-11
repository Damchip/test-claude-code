"""Traduction en français des descriptions des cartes d'un Damos, par le service d'IA de l'outil.

Rien ne part sans l'accord d'un administrateur (réglage « damos_traduction », désactivé de base) : alors seulement, et
sur demande, le TEXTE des descriptions est envoyé — ni fichier, ni valeurs, ni nom de carte, ni client. Une traduction
est gardée sous son texte d'origine (data/damos/traductions.json.gz) : la même description, dans un autre Damos, n'est
ni renvoyée ni payée deux fois."""
import gzip
import json
import os
import re
import threading

import damos_bib

LOT = 60                      # cartes par demande
CARACTERES_LOT = 4000         # texte envoyé par demande, au plus
TEXTE_MAX = 300               # une description plus longue est coupée
_MOT = re.compile(r"[^\W\d_]{3,}")          # sans un mot d'au moins trois lettres, il n'y a rien à traduire
_verrou = threading.Lock()
_cache = {"cle": None, "d": {}}


def _chemin(data_dir):
    return os.path.join(damos_bib._dossier(data_dir), "traductions.json.gz")


def lire(data_dir):
    """{texte d'origine: traduction}."""
    chemin = _chemin(data_dir)
    try:
        st = os.stat(chemin)
    except OSError:
        return {}
    cle = (chemin, st.st_mtime_ns, st.st_size)
    if _cache["cle"] != cle:
        try:
            with gzip.open(chemin, "rt", encoding="utf-8") as fh:
                d = json.load(fh)
        except (OSError, ValueError, EOFError):
            d = {}
        _cache["cle"], _cache["d"] = cle, {k: v for k, v in d.items() if isinstance(v, str) and v} if isinstance(d, dict) else {}
    return _cache["d"]


def source(desc):
    """Le texte d'une description tel qu'il est envoyé et retenu (espaces resserrés, coupé), ou "" s'il n'y a rien à traduire."""
    s = " ".join(str(desc or "").split())[:TEXTE_MAX]
    return s if _MOT.search(s) else ""


def etat(data_dir, projet):
    """{traductions: {indice de carte: texte}, restantes, caracteres} — ce qui reste à traduire, sans doublon."""
    d = lire(data_dir)
    faites, restantes = {}, set()
    for i, c in enumerate(projet["cartes"]):
        s = source(c.get("desc"))
        if s in d:
            faites[str(i)] = d[s]
        elif s:
            restantes.add(s)
    return {"traductions": faites, "restantes": len(restantes), "caracteres": sum(len(s) for s in restantes)}


def traduire(data_dir, projet, indices, traducteur):
    """Traduit les descriptions de ces cartes qui ne le sont pas encore. traducteur(textes) → traductions, dans l'ordre.

    Renvoie {traductions: celles qui viennent d'être faites, restantes, caracteres, nouvelles, envoyees, reportees
    (indices des cartes laissées pour la demande suivante : trop de texte d'un coup)}."""
    if not isinstance(indices, list) or not indices or len(indices) > LOT:
        raise damos_bib.ErreurDamos(f"Indique de 1 à {LOT} cartes.")
    if any(type(i) is not int or not 0 <= i < len(projet["cartes"]) for i in indices):
        raise damos_bib.ErreurDamos("Carte inconnue dans ce Damos.")
    d = lire(data_dir)
    textes, reportees, pris = [], [], 0
    for i in dict.fromkeys(indices):
        s = source(projet["cartes"][i].get("desc"))
        if not s or s in d or s in textes:
            continue
        if textes and pris + len(s) > CARACTERES_LOT:
            reportees.append(i)
            continue
        textes.append(s)
        pris += len(s)
    nouvelles = 0
    if textes:
        rendus = traducteur(textes)
        if not isinstance(rendus, list) or len(rendus) != len(textes) or any(not isinstance(t, str) for t in rendus):
            raise damos_bib.ErreurDamos("Le service d'IA n'a pas rendu une traduction par description : rien n'a été gardé, réessaie.")
        with _verrou:
            d = dict(lire(data_dir))
            for s, t in zip(textes, rendus):
                t = " ".join(t.split())[:2 * TEXTE_MAX]
                if t:
                    d[s] = t
                    nouvelles += 1
            tmp = _chemin(data_dir) + ".tmp"
            with gzip.open(tmp, "wt", encoding="utf-8") as fh:
                json.dump(d, fh, ensure_ascii=False)
            os.replace(tmp, _chemin(data_dir))
    e, faits = etat(data_dir, projet), set(textes)
    # seulement ce qui vient d'être traduit (toutes les cartes qui portent ces descriptions) : la page a déjà le reste
    e["traductions"] = {i: t for i, t in e["traductions"].items() if source(projet["cartes"][int(i)].get("desc")) in faits}
    return e | {"nouvelles": nouvelles, "reportees": reportees, "envoyees": len(textes)}
