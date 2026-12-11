"""Travaux gardés de l'onglet Damos : un travail déjà fait (son ORI, son MOD), les cartes à reporter et la façon de le
faire, gardés pour être reportés d'un clic sur les fichiers suivants du même calculateur.

Un travail tient dans data/damos/travaux/<id>/ : travail.json (sa fiche), ori.bin.gz et mod.bin.gz (les deux images,
mises à plat). Les cartes cochées et leurs façons sont retenues par NOM de carte : elles se retrouvent sur un fichier
d'une autre version du logiciel. Un seul travail par couple ORI / MOD et par Damos : le garder de nouveau le met à jour.
"""
import gzip
import json
import os
import re
import secrets
import shutil
import time

import damos_bib

TID = re.compile(r"[0-9a-f]{12}")
TRAVAUX_MAX = 300
NOM_MAX = 120


def _racine(data_dir):
    return damos_bib._dossier(data_dir, "travaux")


def _dossier(data_dir, tid):
    if not TID.fullmatch(tid or ""):
        raise damos_bib.ErreurDamos("Travail introuvable.")
    return os.path.join(_racine(data_dir), tid)


def fiche(data_dir, tid):
    try:
        with open(os.path.join(_dossier(data_dir, tid), "travail.json"), encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        raise damos_bib.ErreurDamos("Travail introuvable.")


def _ecrire_fiche(data_dir, f):
    damos_bib._ecrire(os.path.join(_dossier(data_dir, f["id"]), "travail.json"), json.dumps(f, ensure_ascii=False).encode("utf-8"))


def _texte(v, maxi):
    return str(v or "").replace("\r", " ").replace("\n", " ").strip()[:maxi]


def lister(data_dir, ident=None):
    """Les travaux gardés (ceux d'un Damos si on le donne), le plus récemment utilisé d'abord."""
    out = []
    for tid in os.listdir(_racine(data_dir)):
        if not TID.fullmatch(tid):
            continue
        try:
            f = fiche(data_dir, tid)
        except damos_bib.ErreurDamos:
            continue
        if ident is None or f.get("damos") == ident:
            out.append(f)
    return sorted(out, key=lambda f: (-f.get("maj_le", 0), f.get("nom", "")))


def _choix(projet, cartes, mode, modes):
    """Les cartes cochées et leurs façons, rangées par nom de carte."""
    n = len(projet["cartes"])
    indices = [i for i in dict.fromkeys(cartes if isinstance(cartes, list) else []) if isinstance(i, int) and not isinstance(i, bool) and 0 <= i < n]
    modes = modes if isinstance(modes, dict) else {}
    return {"cartes": [projet["cartes"][i]["nom"] for i in indices],
            "modes": {projet["cartes"][int(k)]["nom"]: v for k, v in modes.items()
                      if str(k).isdigit() and int(k) in indices and v in damos_bib.MODES_REPORT},
            "mode": mode if mode in damos_bib.MODES_REPORT + (damos_bib.MODE_PROPOSE,) else damos_bib.MODE_PROPOSE}


def garder(data_dir, ident, sha_ori, sha_mod, nom="", nom_ori="", nom_mod="", cartes=None, mode=None, modes=None, auteur=""):
    """Garde un travail (l'ORI et le MOD déjà déposés) avec les cartes cochées et la façon de les reporter ; le même
    couple ORI / MOD gardé de nouveau est mis à jour. Renvoie sa fiche : {id, nom, damos, damos_titre, sha_ori, sha_mod,
    nom_ori, nom_mod, taille, cartes: [noms], modes: {nom: façon}, mode, demande, cree_le, maj_le, cree_par, reports}."""
    projet = damos_bib.charger(data_dir, ident)
    titre = damos_bib.fiche(data_dir, ident)["titre"]
    ori, mod = damos_bib.lire_cible(data_dir, sha_ori), damos_bib.lire_cible(data_dir, sha_mod)
    if sha_ori == sha_mod:
        raise damos_bib.ErreurDamos("L'ORI et le MOD sont le même fichier : il n'y a pas de travail à garder.")
    if len(ori) != len(mod):
        raise damos_bib.ErreurDamos("L'ORI et le MOD n'ont pas la même taille : ce n'est pas un travail à reporter.")
    now = int(time.time())
    f = next((x for x in lister(data_dir, ident) if (x["sha_ori"], x["sha_mod"]) == (sha_ori, sha_mod)), None)
    if not f:
        if sum(1 for x in os.listdir(_racine(data_dir)) if TID.fullmatch(x)) >= TRAVAUX_MAX:
            raise damos_bib.ErreurDamos("Trop de travaux gardés : supprimes-en avant d'en garder un autre.")
        tid = secrets.token_hex(6)
        os.makedirs(_dossier(data_dir, tid))
        damos_bib._ecrire(os.path.join(_dossier(data_dir, tid), "ori.bin.gz"), gzip.compress(ori, 6))
        damos_bib._ecrire(os.path.join(_dossier(data_dir, tid), "mod.bin.gz"), gzip.compress(mod, 6))
        base = lambda n, defaut: _texte(re.split(r"[\\/]", n or "")[-1], 200) or defaut
        f = {"id": tid, "damos": ident, "sha_ori": sha_ori, "sha_mod": sha_mod, "taille": len(ori), "cree_le": now, "reports": 0,
             "cree_par": _texte(auteur, 60), "nom_ori": base(nom_ori, "ori.bin"), "nom_mod": base(nom_mod, "mod.bin"),
             "demande": damos_bib.demande_liee(data_dir, sha_ori) or damos_bib.demande_liee(data_dir, sha_mod)}
    f |= {"nom": _texte(nom, NOM_MAX) or f.get("nom") or re.sub(r"\.[A-Za-z0-9]{1,8}$", "", f["nom_mod"]), "damos_titre": titre, "maj_le": now}
    if cartes is not None:
        f |= _choix(projet, cartes, mode, modes)
    else:
        f.setdefault("cartes", [])
        f.setdefault("modes", {})
        f.setdefault("mode", damos_bib.MODE_PROPOSE)
    _ecrire_fiche(data_dir, f)
    return f


def garder_retouches(data_dir, ident, sha, nom="", nom_fichier="", auteur=""):
    """Garde comme travail les retouches en cours d'un fichier : son ORI est le fichier déposé, son MOD le même avec
    ses retouches. Toutes les cartes retouchées y sont cochées."""
    projet, cible, resultats = damos_bib.analyser(data_dir, ident, sha)
    modifs = damos_bib.lire_modifs(data_dir, ident, sha)
    if not modifs:
        raise damos_bib.ErreurDamos("Aucune retouche à garder sur ce fichier.")
    sha_mod = damos_bib.deposer_cible(data_dir, damos_bib.appliquer(cible, modifs))
    cartes = [m["i"] for m in damos_bib.resume_modifs(projet, resultats, modifs, cible)["cartes"]]
    base = re.sub(r"\.[A-Za-z0-9]{1,8}$", "", re.split(r"[\\/]", nom_fichier or "")[-1]) or "fichier"
    return garder(data_dir, ident, sha, sha_mod, nom or base, nom_fichier or "fichier.bin", base + "_retouches.bin", cartes,
                  damos_bib.MODE_PROPOSE, {}, auteur)


def deposer(data_dir, tid):
    """Redépose l'ORI et le MOD d'un travail gardé, pour le reporter. Renvoie sa fiche."""
    f = fiche(data_dir, tid)
    for cle in ("ori", "mod"):
        try:
            with gzip.open(os.path.join(_dossier(data_dir, tid), cle + ".bin.gz"), "rb") as fh:
                image = fh.read()
        except (OSError, EOFError):
            raise damos_bib.ErreurDamos("Les fichiers de ce travail sont illisibles.")
        if damos_bib.restaurer_cible(data_dir, image, damos_bib.info_cible(data_dir, f["sha_" + cle]) or None) != f["sha_" + cle]:
            raise damos_bib.ErreurDamos("Les fichiers de ce travail ont été abîmés : ils ne correspondent plus à leur empreinte.")
    return f


def choix_pour(projet, f):
    """Les choix d'un travail traduits pour ce Damos : {cartes: [indices cochés], modes: {indice: façon}, mode}."""
    par_nom = {}
    for i, c in enumerate(projet["cartes"]):
        par_nom.setdefault(c["nom"], i)
    return {"cartes": [par_nom[n] for n in f.get("cartes", []) if n in par_nom],
            "modes": {str(par_nom[n]): m for n, m in (f.get("modes") or {}).items() if n in par_nom}, "mode": f.get("mode") or damos_bib.MODE_PROPOSE}


def reporte(data_dir, tid):
    """Note qu'un travail vient d'être reporté sur un fichier."""
    f = fiche(data_dir, tid)
    f["reports"], f["maj_le"] = f.get("reports", 0) + 1, int(time.time())
    _ecrire_fiche(data_dir, f)
    return f


def renommer(data_dir, tid, nom):
    f = fiche(data_dir, tid)
    f["nom"] = _texte(nom, NOM_MAX) or f["nom"]
    _ecrire_fiche(data_dir, f)
    return f


def supprimer(data_dir, tid):
    f = fiche(data_dir, tid)
    shutil.rmtree(_dossier(data_dir, tid), ignore_errors=True)
    return f


def supprimer_pour_demandes(data_dir, origine, dids):
    """Supprime les travaux dont un fichier vient de ces demandes (effacement des données d'un client)."""
    dids, n = set(dids), 0
    for f in lister(data_dir):
        l = f.get("demande") or {}
        if l.get("origine") == origine and l.get("did") in dids:
            supprimer(data_dir, f["id"])
            n += 1
    return n
