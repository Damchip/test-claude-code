"""Les tables que chaque fiche de la base touche, nommées par les Damos de la bibliothèque — sans IA.

Pour chaque fiche (prestations du catalogue seulement), l'outil cherche dans la bibliothèque le Damos dont l'ORI de la
fiche porte le plus de repères, y passe l'ORI et le MOD, et retient les cartes que le MOD change :
  - « sûr »       : l'ORI est du calculateur du Damos (au moins la moitié des repères retrouvés) ;
  - « modèle »    : un calculateur parent seulement (entre 10 et 50 % des repères) — les cartes du Damos servent de
                    modèles, retrouvées par leur contenu ou par leurs axes ; à lire avec prudence ;
  - sans Damos    : aucun Damos de la bibliothèque ne ressemble à ce fichier. Rien n'est deviné.
Comme l'apprentissage, cela ne tourne que sur le PC de l'atelier ; le résultat (data/damos/fiches.json) ne va pas en ligne."""
import json
import os
import time

import damos_appris
import damos_bib
from matcher import db

SEUIL_MODELE = 10             # part (%) des repères d'un Damos : en dessous, ce Damos ne dit rien de ce fichier
CARTES_MAX = 400              # cartes gardées par fiche


def _chemin(data_dir):
    return os.path.join(damos_bib._dossier(data_dir), "fiches.json")


def lire(data_dir):
    try:
        with open(_chemin(data_dir), encoding="utf-8") as fh:
            d = json.load(fh)
        if isinstance(d, dict) and isinstance(d.get("fiches"), dict):
            return d
    except (OSError, ValueError):
        pass
    return {"fiches": {}}


def _ecrire(data_dir, d):
    damos_bib._ecrire(_chemin(data_dir), json.dumps(d, ensure_ascii=False, allow_nan=False).encode("utf-8"))


def _bibliotheque(data_dir):
    return sorted(m["id"] for m in damos_bib.lister(data_dir))


def _lisibles(db_path):
    """Les fiches que l'outil a le droit de lire et qui ont leurs fichiers. Renvoie (fiches, hors catalogue, sans fichiers)."""
    fiches, hors, absents = [], 0, 0
    for s in db.list_solutions(db_path):
        t = damos_appris.type_appris(s.get("solution_type"))
        if not t:
            hors += 1
        elif not (os.path.isfile(s.get("original_file") or "") and os.path.isfile(s.get("solution_file") or "")):
            absents += 1
        else:
            fiches.append((s, t))
    return fiches, hors, absents


def _signature(s):
    return [damos_appris._signature(s["original_file"]), damos_appris._signature(s["solution_file"])]


def _a_jour(e, s, biblio):
    return bool(e) and e.get("signature") == _signature(s) and e.get("bibliotheque") == biblio


def reconnaitre(db_path, data_dir, sol_id):
    """Cherche le Damos qui ressemble le plus à l'ORI de cette fiche et retient les cartes que son MOD change.

    Renvoie ce qui est retenu : {id, label, type, plateforme, version, damos, damos_titre, score, niveau (« sur »,
    « modele » ou None), cartes: [{nom, desc, cellules, total, ecart_min, ecart_max, pct_med}], octets_differents,
    hors_cartes, raison}. Lève ErreurDamos si la fiche n'est pas lisible."""
    s = db.get_solution(db_path, sol_id)
    if not s:
        raise damos_bib.ErreurDamos("Fiche introuvable dans la base.")
    t = damos_appris.type_appris(s.get("solution_type"))
    if not t:
        raise damos_bib.ErreurDamos("Cette fiche n'est pas d'une prestation du catalogue : elle n'est pas lue.")
    ori, mod = s.get("original_file") or "", s.get("solution_file") or ""
    if not (os.path.isfile(ori) and os.path.isfile(mod)):
        raise damos_bib.ErreurDamos("L'ORI ou le MOD de cette fiche n'est pas sur ce PC.")
    biblio = damos_bib.lister(data_dir)
    e = {"id": s["id"], "label": s.get("vehicle_label") or f"fiche {s['id']}", "type": t, "plateforme": s.get("ecu_platform") or "",
         "version": s.get("ecu_version") or "", "signature": _signature(s), "bibliotheque": sorted(m["id"] for m in biblio),
         "damos": None, "damos_titre": "", "score": 0, "niveau": None, "cartes": [], "octets_differents": 0, "hors_cartes": 0,
         "raison": "", "le": int(time.time())}
    scores = []
    for m in biblio:
        try:
            scores.append((damos_appris.ressemblance(data_dir, m["id"], ori), m))
        except (OSError, damos_bib.ErreurDamos, ValueError):
            continue
    scores.sort(key=lambda x: -x[0])
    if scores:
        e["score"] = scores[0][0]
    if not scores or scores[0][0] < SEUIL_MODELE:
        e["raison"] = "Aucun Damos de la bibliothèque ne ressemble à ce fichier." if biblio else "La bibliothèque de Damos est vide."
    for score, m in scores:                              # du plus au moins ressemblant : le premier Damos qui nomme des cartes est gardé
        if score < SEUIL_MODELE:
            break
        try:
            _, lu = damos_appris.lire_fiche(db_path, data_dir, m["id"], sol_id)
        except damos_bib.ErreurDamos as err:
            e["raison"] = e["raison"] or str(err)
            continue
        if not lu["cartes"]:
            e["raison"] = e["raison"] or "Le MOD ne change aucune carte retrouvée de ce Damos."
            continue
        projet = damos_bib.charger(data_dir, m["id"])
        e |= {"damos": m["id"], "damos_titre": m.get("titre") or "", "score": score, "raison": "",
              "niveau": "sur" if score >= damos_appris.SCORE_MIN else "modele",
              "octets_differents": lu["octets_differents"], "hors_cartes": lu["hors_cartes"], "deduites": lu["deduites"],
              "cartes": [{"nom": c["nom"], "desc": projet["cartes"][c["i"]].get("desc") or "", "cellules": c["cellules"], "total": c["total"],
                          "ecart_min": c["ecart_min"], "ecart_max": c["ecart_max"], "pct_med": c["pct_med"]}
                         for c in sorted(lu["cartes"], key=lambda c: -c["cellules"])[:CARTES_MAX]]}
        break
    d = lire(data_dir)
    d["fiches"][str(s["id"])] = e
    _ecrire(data_dir, d)
    return e


def etat(db_path, data_dir):
    """Où en est la reconnaissance : {total, hors_catalogue, sans_fichiers, lisibles, a_faire: [ids], reconnues: [...],
    sans_damos: [{plateforme, fiches}], tables: [{type, fiches, cartes: [{nom, desc, fiches}]}], damos (nombre)}."""
    fiches, hors, absents = _lisibles(db_path)
    biblio = _bibliotheque(data_dir)
    retenu = lire(data_dir)["fiches"]
    a_faire, reconnues, sans, tables, autres = [], [], {}, {}, []
    for s, t in fiches:
        e = retenu.get(str(s["id"]))
        if not _a_jour(e, s, biblio):
            a_faire.append(s["id"])
            continue
        if e.get("damos") and e.get("cartes"):
            reconnues.append({k: e.get(k) for k in ("id", "label", "type", "plateforme", "version", "damos", "damos_titre", "score", "niveau",
                                                    "cartes", "octets_differents", "hors_cartes")})
            g = tables.setdefault(e["type"], {"fiches": 0, "cartes": {}})
            g["fiches"] += 1
            for c in e["cartes"]:
                x = g["cartes"].setdefault(c["nom"], {"nom": c["nom"], "desc": c.get("desc") or "", "fiches": 0})
                x["fiches"] += 1
        elif e.get("score", 0) >= SEUIL_MODELE:
            autres.append({"id": e["id"], "label": e["label"], "type": e["type"], "raison": e.get("raison") or ""})
        else:
            p = e.get("plateforme") or "plateforme non renseignée"
            sans[p] = sans.get(p, 0) + 1
    reconnues.sort(key=lambda e: (e["niveau"] != "sur", str(e["label"]).lower()))
    return {"total": len(fiches) + hors + absents, "hors_catalogue": hors, "sans_fichiers": absents, "lisibles": len(fiches), "a_faire": a_faire,
            "reconnues": reconnues, "non_lues": autres, "damos": len(biblio),
            "sans_damos": sorted(({"plateforme": p, "fiches": n} for p, n in sans.items()), key=lambda x: (-x["fiches"], x["plateforme"])),
            "tables": [{"type": t, "fiches": g["fiches"], "cartes": sorted(g["cartes"].values(), key=lambda c: (-c["fiches"], c["nom"]))[:200]}
                       for t, g in sorted(tables.items(), key=lambda x: -x[1]["fiches"])]}


def oublier(data_dir):
    _ecrire(data_dir, {"fiches": {}})
