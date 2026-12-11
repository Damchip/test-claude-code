"""Projets de travail de l'onglet Damos : le fichier à modifier, ses retouches et des notes, gardés tant qu'on ne les
supprime pas — alors qu'un fichier simplement déposé est effacé au bout de 48 h.

Un projet tient dans data/damos/projets/<id>/ : projet.json (sa fiche), fichier.bin.gz (l'image du fichier déposé),
modifs.json (les retouches). Il peut être rattaché à un dossier de l'atelier, et retient la demande du fileservice
d'où vient le fichier. Un seul projet par fichier et par Damos : l'enregistrer de nouveau le met à jour, et chaque
retouche faite ensuite y est recopiée d'elle-même.
"""
import gzip
import json
import os
import re
import secrets
import shutil
import time

import damos_bib

PID = re.compile(r"[0-9a-f]{12}")
PROJETS_MAX = 500
NOM_MAX, NOTES_MAX = 120, 5000


def _racine(data_dir):
    return damos_bib._dossier(data_dir, "projets")


def _dossier(data_dir, pid):
    if not PID.fullmatch(pid or ""):
        raise damos_bib.ErreurDamos("Projet introuvable.")
    return os.path.join(_racine(data_dir), pid)


def _lien(data_dir, ident, sha):
    """Le fichier qui dit, à côté du fichier déposé, à quel projet il appartient."""
    return damos_bib._chemin_modifs(data_dir, ident, sha, ".projet.json")


def pour_cible(data_dir, ident, sha):
    """L'identifiant du projet de ce fichier déposé pour ce Damos, ou None."""
    try:
        with open(_lien(data_dir, ident, sha), encoding="utf-8") as fh:
            pid = json.load(fh).get("id")
        return pid if PID.fullmatch(pid or "") and os.path.isfile(os.path.join(_racine(data_dir), pid, "projet.json")) else None
    except (OSError, ValueError, AttributeError, damos_bib.ErreurDamos):
        return None


def fiche(data_dir, pid):
    try:
        with open(os.path.join(_dossier(data_dir, pid), "projet.json"), encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        raise damos_bib.ErreurDamos("Projet introuvable.")


def _ecrire_fiche(data_dir, f):
    damos_bib._ecrire(os.path.join(_dossier(data_dir, f["id"]), "projet.json"), json.dumps(f, ensure_ascii=False).encode("utf-8"))


def _texte(v, maxi):
    return str(v or "").replace("\r\n", "\n").strip()[:maxi]


def _dossier_dit(dossier):
    """{id, libelle} d'un dossier de l'atelier, ou None."""
    if not isinstance(dossier, dict) or isinstance(dossier.get("id"), bool) or not isinstance(dossier.get("id"), int):
        return None
    return {"id": dossier["id"], "libelle": _texte(dossier.get("libelle"), 200)}


def _retouches(data_dir, ident, sha, modifs=None):
    """(retouches rangées pour le projet, cellules, cartes)."""
    modifs = damos_bib.lire_modifs(data_dir, ident, sha) if modifs is None else modifs
    cartes = 0
    if modifs:
        try:
            projet, cible, resultats = damos_bib.analyser(data_dir, ident, sha)
            cartes = len(damos_bib.resume_modifs(projet, resultats, modifs, cible)["cartes"])
        except damos_bib.ErreurDamos:
            pass
    return {str(a): o.hex() for a, o in sorted(modifs.items())}, len(modifs), cartes


def lister(data_dir, dossier_id=None):
    """Les projets, le plus récemment modifié d'abord ; damos_present : son Damos est encore dans la bibliothèque."""
    presents = {m["id"] for m in damos_bib.lister(data_dir)}
    out = []
    for pid in os.listdir(_racine(data_dir)):
        if not PID.fullmatch(pid):
            continue
        try:
            f = fiche(data_dir, pid)
        except damos_bib.ErreurDamos:
            continue
        if dossier_id is not None and (f.get("dossier") or {}).get("id") != dossier_id:
            continue
        out.append(f | {"damos_present": f.get("damos") in presents})
    return sorted(out, key=lambda f: (-f.get("maj_le", 0), f.get("nom", "")))


def enregistrer(data_dir, ident, sha, nom_fichier="", nom="", notes="", dossier=None, auteur=""):
    """Garde le fichier déposé et ses retouches comme projet de travail, ou met à jour le projet de ce fichier.

    Renvoie sa fiche : {id, nom, notes, damos, damos_titre, sha, fichier, taille, cellules, cartes, demande, dossier,
    cree_le, maj_le, cree_par}. Lève ErreurDamos (message lisible)."""
    titre = damos_bib.fiche(data_dir, ident)["titre"]
    image = damos_bib.lire_cible(data_dir, sha)
    modifs, cellules, cartes = _retouches(data_dir, ident, sha)
    pid = pour_cible(data_dir, ident, sha)
    now = int(time.time())
    if pid:
        f = fiche(data_dir, pid)
    else:
        if sum(1 for x in os.listdir(_racine(data_dir)) if PID.fullmatch(x)) >= PROJETS_MAX:
            raise damos_bib.ErreurDamos("Trop de projets de travail : supprimes-en avant d'en enregistrer un autre.")
        pid = secrets.token_hex(6)
        os.makedirs(_dossier(data_dir, pid))
        damos_bib._ecrire(os.path.join(_dossier(data_dir, pid), "fichier.bin.gz"), gzip.compress(image, 6))
        info = damos_bib.info_cible(data_dir, sha)
        if info:
            damos_bib._ecrire(os.path.join(_dossier(data_dir, pid), "info.json"), json.dumps(info).encode("utf-8"))
        f = {"id": pid, "damos": ident, "sha": sha, "taille": len(image), "cree_le": now, "cree_par": _texte(auteur, 60),
             "fichier": _texte(re.split(r"[\\/]", nom_fichier or "")[-1], 200) or "fichier.bin", "demande": damos_bib.demande_liee(data_dir, sha)}
        damos_bib._ecrire(_lien(data_dir, ident, sha), json.dumps({"id": pid}).encode("utf-8"))
    f |= {"nom": _texte(nom, NOM_MAX) or f.get("nom") or f["fichier"], "notes": _texte(notes, NOTES_MAX), "damos_titre": titre,
          "dossier": _dossier_dit(dossier), "cellules": cellules, "cartes": cartes, "maj_le": now}
    damos_bib._ecrire(os.path.join(_dossier(data_dir, pid), "modifs.json"), json.dumps(modifs).encode("utf-8"))
    _ecrire_fiche(data_dir, f)
    return f


def modifier_fiche(data_dir, pid, nom=None, notes=None, dossier=False):
    """Change le nom, les notes ou le dossier d'un projet (None / False : inchangé)."""
    f = fiche(data_dir, pid)
    if nom is not None:
        f["nom"] = _texte(nom, NOM_MAX) or f["nom"]
    if notes is not None:
        f["notes"] = _texte(notes, NOTES_MAX)
    if dossier is not False:
        f["dossier"] = _dossier_dit(dossier)
    f["maj_le"] = int(time.time())
    _ecrire_fiche(data_dir, f)
    return f


def _suivre(data_dir, ident, sha, modifs):
    """Après chaque retouche : si le fichier appartient à un projet, le projet la reçoit."""
    pid = pour_cible(data_dir, ident, sha)
    if not pid:
        return
    rangees, cellules, cartes = _retouches(data_dir, ident, sha, modifs)
    damos_bib._ecrire(os.path.join(_dossier(data_dir, pid), "modifs.json"), json.dumps(rangees).encode("utf-8"))
    f = fiche(data_dir, pid)
    _ecrire_fiche(data_dir, f | {"cellules": cellules, "cartes": cartes, "maj_le": int(time.time())})


if _suivre not in damos_bib.APRES_RETOUCHES:
    damos_bib.APRES_RETOUCHES.append(_suivre)


def ouvrir(data_dir, pid):
    """Redépose le fichier d'un projet avec ses retouches, comme si on venait de le déposer. Renvoie sa fiche.

    Les retouches du projet remplacent celles qui traîneraient encore pour ce fichier : le projet fait foi."""
    f = fiche(data_dir, pid)
    damos_bib.fiche(data_dir, f["damos"])            # « Damos introuvable » si son Damos a été supprimé
    d = _dossier(data_dir, pid)
    try:
        with gzip.open(os.path.join(d, "fichier.bin.gz"), "rb") as fh:
            image = fh.read()
        with open(os.path.join(d, "modifs.json"), encoding="utf-8") as fh:
            modifs = {int(a): bytes.fromhex(o) for a, o in json.load(fh).items()}
    except (OSError, ValueError, EOFError):
        raise damos_bib.ErreurDamos("Le fichier de ce projet est illisible.")
    info = None
    try:
        with open(os.path.join(d, "info.json"), encoding="utf-8") as fh:
            info = json.load(fh)
    except (OSError, ValueError):
        pass
    sha = damos_bib.restaurer_cible(data_dir, image, info)
    if sha != f["sha"]:
        raise damos_bib.ErreurDamos("Le fichier de ce projet a été abîmé : il ne correspond plus à son empreinte.")
    if f.get("demande"):
        damos_bib.lier_demande(data_dir, sha, f["demande"])
    damos_bib._ecrire(_lien(data_dir, f["damos"], sha), json.dumps({"id": pid}).encode("utf-8"))
    damos_bib._ecrire_modifs_seules(data_dir, f["damos"], sha, modifs)
    return f


def supprimer(data_dir, pid):
    f = fiche(data_dir, pid)
    shutil.rmtree(_dossier(data_dir, pid), ignore_errors=True)
    try:
        os.remove(_lien(data_dir, f["damos"], f["sha"]))
    except (OSError, damos_bib.ErreurDamos):
        pass
    return f


def supprimer_pour_demandes(data_dir, origine, dids):
    """Supprime les projets dont le fichier vient de ces demandes (effacement des données d'un client). Renvoie leur nombre."""
    dids, n = set(dids), 0
    for f in lister(data_dir):
        l = f.get("demande") or {}
        if l.get("origine") == origine and l.get("did") in dids:
            supprimer(data_dir, f["id"])
            n += 1
    return n
