"""Favoris par prestation : les cartes qu'on retouche d'habitude pour une prestation donnée.

Un favori est un NOM de carte rangé sous une prestation (« Stage 1 », « E85 / Flexfuel »…) : il vaut pour tous les
Damos qui nomment la carte pareil — une autre version du même logiciel retrouve donc ses favoris sans rien refaire.
Gardé dans data/damos/favoris.json. Les prestations sont celles du catalogue (catalogue.TYPES_AUTO), rien d'autre.
Rien ici ne lit la base de solutions : la fonction marche aussi sur l'outil en ligne."""
import json
import os
import threading

import catalogue
import damos_appris
import damos_bib

NOMS_MAX = 5000               # par prestation, tous Damos confondus
LOT_MAX = 500                 # cartes marquées d'un coup
_verrou = threading.Lock()


def prestations():
    """Les prestations qui peuvent porter des favoris, dans l'ordre d'écriture habituel."""
    rang = {t: k for k, t in enumerate(damos_appris.ORDRE)}
    return sorted(catalogue.TYPES_AUTO, key=lambda t: (rang.get(t, len(rang)), t))


def _chemin(data_dir):
    return os.path.join(damos_bib._dossier(data_dir), "favoris.json")


def lire(data_dir):
    """{prestation: [noms de cartes]} — seulement les prestations du catalogue."""
    try:
        with open(_chemin(data_dir), encoding="utf-8") as fh:
            d = json.load(fh)
    except (OSError, ValueError):
        return {}
    connues = set(catalogue.TYPES_AUTO)
    return {p: [n for n in noms if isinstance(n, str)] for p, noms in d.items() if p in connues and isinstance(noms, list)} if isinstance(d, dict) else {}


def pour(projet, favoris):
    """Les favoris vus d'un Damos : {prestation: [indices des cartes de ce Damos]} (toutes les prestations y sont)."""
    rangs = {}
    for i, c in enumerate(projet["cartes"]):
        rangs.setdefault(c["nom"], []).append(i)
    return {p: sorted(i for n in favoris.get(p, []) for i in rangs.get(n, [])) for p in prestations()}


def etat(data_dir, projet):
    f = lire(data_dir)
    return {"prestations": prestations(), "favoris": pour(projet, f), "noms": {p: len(f.get(p, [])) for p in prestations()}}


def marquer(data_dir, projet, prestation, indices, garder=True):
    """Met (ou retire, garder=False) des cartes de ce Damos dans les favoris d'une prestation. Renvoie etat()."""
    if prestation not in catalogue.TYPES_AUTO:
        raise damos_bib.ErreurDamos("Prestation inconnue : les favoris se rangent sous une prestation du catalogue.")
    if not isinstance(indices, list) or not indices or len(indices) > LOT_MAX:
        raise damos_bib.ErreurDamos(f"Indique de 1 à {LOT_MAX} cartes.")
    if any(type(i) is not int or not 0 <= i < len(projet["cartes"]) for i in indices):
        raise damos_bib.ErreurDamos("Carte inconnue dans ce Damos.")
    noms = [projet["cartes"][i]["nom"] for i in indices]
    with _verrou:
        f = lire(data_dir)
        la = f.get(prestation, [])
        la = list(dict.fromkeys(la + noms)) if garder else [n for n in la if n not in set(noms)]
        if len(la) > NOMS_MAX:
            raise damos_bib.ErreurDamos(f"Trop de favoris pour « {prestation} » ({NOMS_MAX} au plus) : retires-en d'abord.")
        f[prestation] = la
        damos_bib._ecrire(_chemin(data_dir), json.dumps({p: n for p, n in f.items() if n}, ensure_ascii=False, indent=1).encode("utf-8"))
    return etat(data_dir, projet)
