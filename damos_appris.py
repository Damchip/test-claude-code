"""Ce que la base de solutions apprend à un Damos : les cartes nommées que les travaux de l'atelier touchent, par
prestation, et de combien.

Chaque fiche de la base garde l'ORI et le MOD d'un travail. Passés dans un Damos du même calculateur, ils disent quelles
cartes le travail change. Fiche après fiche, on sait quelles cartes une prestation touche d'habitude : c'est la liste
de départ pour le fichier suivant.

Deux limites voulues :
  - cela ne tourne que sur le PC de l'atelier : la base de solutions n'est jamais mise en ligne, ce qui en est appris
    non plus (gardé dans data/damos/<id>.appris.json) ;
  - seules les fiches des prestations du catalogue sont lues (catalogue.TYPES_AUTO : Stage 1, E85 / Flexfuel, Vmax off,
    DTC off). Une fiche qui en mêle une autre est laissée de côté, en entier.
"""
import json
import os
import statistics
import time

import catalogue
import damos_bib
from matcher import damos, db, memoire

ORDRE = ("Stage 1", "E85 / Flexfuel", "Vmax off", "DTC off")          # l'ordre d'écriture d'un type à plusieurs prestations
SCORE_MIN = 50          # part (%) des repères du Damos retrouvés dans l'ORI : en dessous, ce n'est pas ce calculateur
FICHES_MAX = 500        # fiches apprises gardées par Damos
SCORES_MAX = 5000       # ressemblances gardées (une par fichier ORI de la base déjà regardé)


def type_appris(solution_type):
    """Le type d'une fiche, écrit comme dans le catalogue, si toutes ses prestations en font partie ; sinon None."""
    connus = {t.casefold(): t for t in catalogue.TYPES_AUTO}
    parts = [p.strip().casefold() for p in (solution_type or "").split("+")]
    if not parts or any(p not in connus for p in parts):
        return None
    rang = {t: k for k, t in enumerate(ORDRE)}
    return " + ".join(t for t in sorted(catalogue.TYPES_AUTO, key=lambda t: (rang.get(t, len(rang)), t)) if t.casefold() in parts)


def _chemin(data_dir, ident):
    return damos_bib._chemin(data_dir, ident, ".appris.json")


def lire(data_dir, ident):
    """{fiches: {id de fiche: ce qu'elle a appris}, scores: {fichier ORI: ressemblance}}."""
    try:
        with open(_chemin(data_dir, ident), encoding="utf-8") as fh:
            d = json.load(fh)
        if isinstance(d.get("fiches"), dict) and isinstance(d.get("scores"), dict):
            return d
    except (OSError, ValueError, AttributeError):
        pass
    return {"fiches": {}, "scores": {}}


def _ecrire(data_dir, ident, d):
    if len(d["scores"]) > SCORES_MAX:
        d["scores"] = dict(list(d["scores"].items())[-SCORES_MAX:])
    damos_bib._ecrire(_chemin(data_dir, ident), json.dumps(d, ensure_ascii=False, allow_nan=False).encode("utf-8"))


def _octets(chemin):
    if os.path.getsize(chemin) > damos_bib.CIBLE_MAX:
        raise damos_bib.ErreurDamos("Fichier trop gros (64 Mo au plus).")
    with open(chemin, "rb") as fh:
        return fh.read()


def _signature(chemin):
    """De quoi reconnaître qu'un fichier de la base n'a pas changé, sans le relire."""
    st = os.stat(chemin)
    return f"{st.st_size}:{int(st.st_mtime)}"


def _a_jour(fiche, s):
    return bool(fiche) and fiche.get("signature") == [_signature(s["original_file"]), _signature(s["solution_file"])]


def candidates(db_path, data_dir, ident):
    """Les fiches de la base qui peuvent apprendre quelque chose à ce Damos : type du catalogue, ORI et MOD présents,
    et ORI du même calculateur que le Damos (assez de repères du Damos retrouvés dedans).

    Renvoie {fiches: [{id, label, type, version, score, appris}], ecartees: {type, fichiers, autre_calculateur}}."""
    blocs = damos_bib.empreinte(data_dir, ident)
    appris = lire(data_dir, ident)
    scores, change = appris["scores"], False
    fiches, ecartees = [], {"type": 0, "fichiers": 0, "autre_calculateur": 0}
    for s in db.list_solutions(db_path):
        t = type_appris(s.get("solution_type"))
        if not t:
            ecartees["type"] += 1
            continue
        ori, mod = s.get("original_file") or "", s.get("solution_file") or ""
        if not (os.path.isfile(ori) and os.path.isfile(mod)):
            ecartees["fichiers"] += 1
            continue
        try:
            cle = f"{ori}|{_signature(ori)}"
            if cle not in scores:
                contenu = _octets(ori)
                if memoire.est_texte_memoire(contenu):                         # un fichier HEX est mis à plat, comme ailleurs
                    contenu = memoire.image(contenu)[1]
                scores[cle] = round(100 * sum(1 for b in blocs if b in contenu) / len(blocs)) if blocs else 0
                change = True
        except (OSError, damos_bib.ErreurDamos, memoire.ErreurMemoire):
            ecartees["fichiers"] += 1
            continue
        if scores[cle] < SCORE_MIN:
            ecartees["autre_calculateur"] += 1
            continue
        fiches.append({"id": s["id"], "label": s.get("vehicle_label") or f"fiche {s['id']}", "type": t,
                       "version": s.get("ecu_version") or "", "score": scores[cle],
                       "appris": _a_jour(appris["fiches"].get(str(s["id"])), s)})
    if change:
        _ecrire(data_dir, ident, appris)
    return {"fiches": fiches, "ecartees": ecartees, "types": list(catalogue.TYPES_AUTO)}


def ressemblance(data_dir, ident, chemin):
    """Part (%) des repères de ce Damos retrouvés dans un fichier ORI de la base (retenue : le fichier n'est lu qu'une fois)."""
    appris = lire(data_dir, ident)
    cle = f"{chemin}|{_signature(chemin)}"
    if cle not in appris["scores"]:
        blocs = damos_bib.empreinte(data_dir, ident)
        contenu = _octets(chemin)
        if memoire.est_texte_memoire(contenu):
            contenu = memoire.image(contenu)[1]
        appris["scores"][cle] = round(100 * sum(1 for b in blocs if b in contenu) / len(blocs)) if blocs else 0
        _ecrire(data_dir, ident, appris)
    return appris["scores"][cle]


def apprendre(db_path, data_dir, ident, sol_id):
    """Passe l'ORI et le MOD d'une fiche dans le Damos et retient les cartes que le MOD change.

    Renvoie ce qui est retenu : {id, label, type, version, cartes: [{i, nom, cellules, total, ecart_min, ecart_max,
    pct_min, pct_med, pct_max}], comparees, non_comparees, deduites, hors_cartes, octets_differents}. Les cartes dont
    la position dans l'ORI n'est que déduite ne sont pas retenues. Lève ErreurDamos (message lisible)."""
    s, fiche = lire_fiche(db_path, data_dir, ident, sol_id)
    appris = lire(data_dir, ident)
    appris["fiches"].pop(str(s["id"]), None)
    if len(appris["fiches"]) >= FICHES_MAX:
        raise damos_bib.ErreurDamos("Trop de fiches apprises pour ce Damos.")
    appris["fiches"][str(s["id"])] = fiche
    _ecrire(data_dir, ident, appris)
    return fiche


def lire_fiche(db_path, data_dir, ident, sol_id):
    """Ce que l'ORI et le MOD d'une fiche disent des cartes de ce Damos, sans rien retenir. Renvoie (fiche de la base, lu)."""
    s = db.get_solution(db_path, sol_id)
    if not s:
        raise damos_bib.ErreurDamos("Fiche introuvable dans la base.")
    t = type_appris(s.get("solution_type"))
    if not t:
        raise damos_bib.ErreurDamos("Cette fiche n'est pas d'une prestation du catalogue : elle n'est pas lue.")
    ori, mod = s.get("original_file") or "", s.get("solution_file") or ""
    if not (os.path.isfile(ori) and os.path.isfile(mod)):
        raise damos_bib.ErreurDamos("L'ORI ou le MOD de cette fiche n'est pas sur ce PC.")
    try:
        sha_ori = damos_bib.deposer_cible(data_dir, _octets(ori))
        sha_mod = damos_bib.deposer_cible(data_dir, _octets(mod))
    except OSError:
        raise damos_bib.ErreurDamos("L'ORI ou le MOD de cette fiche n'a pas pu être lu.")
    if sha_ori == sha_mod:
        raise damos_bib.ErreurDamos("L'ORI et le MOD de cette fiche sont identiques.")
    projet, fichier_mod, res_mod, bilan = damos_bib.comparer(data_dir, ident, sha_ori, sha_mod)
    if bilan["mode"] != "memes_adresses":
        raise damos_bib.ErreurDamos("Le MOD de cette fiche n'a pas le même découpage que son ORI : ce n'est pas sa version retouchée.")
    _, fichier_ori, res_ori = damos_bib.analyser(data_dir, ident, sha_ori)
    cartes, deduites = [], 0
    for d in bilan["differentes"]:
        i = d["i"]
        c = projet["cartes"][i]
        if res_ori[i]["statut"] == damos.DEDUITE:
            deduites += 1
            continue
        o = damos_bib._reelles(projet, c, fichier_ori, res_ori[i]["adresse"])
        m = damos_bib._reelles(projet, c, fichier_mod, res_mod[i]["adresse"])
        pct = damos_bib._pourcentages(o, m) if damos_bib._facon_proposee(o, m) == "pct" else []
        cartes.append({"i": i, "nom": c["nom"], "cellules": d["cellules"], "total": d["total"],
                       "ecart_min": d["ecart_min"], "ecart_max": d["ecart_max"],
                       "pct_min": damos_bib._fini(min(pct)) if pct else None,
                       "pct_med": damos_bib._fini(statistics.median(pct)) if pct else None,
                       "pct_max": damos_bib._fini(max(pct)) if pct else None})
    fiche = {"id": s["id"], "label": s.get("vehicle_label") or f"fiche {s['id']}", "type": t,
             "version": s.get("ecu_version") or "", "statut": s.get("tested_status") or "",
             "signature": [_signature(ori), _signature(mod)], "cartes": cartes, "comparees": bilan["comparees"],
             "non_comparees": bilan["non_comparees"], "deduites": deduites, "hors_cartes": bilan.get("hors_cartes") or 0,
             "octets_differents": bilan.get("octets_differents") or 0, "le": int(time.time())}
    return s, fiche


def fichiers_fiche(db_path, data_dir, ident, sol_id):
    """Dépose l'ORI et le MOD d'une fiche apprise, pour reporter ce travail. Renvoie (sha ORI, sha MOD, label)."""
    if str(sol_id) not in lire(data_dir, ident)["fiches"]:
        raise damos_bib.ErreurDamos("Cette fiche n'a pas été apprise pour ce Damos.")
    s = db.get_solution(db_path, sol_id)
    if not s or not type_appris(s.get("solution_type")):
        raise damos_bib.ErreurDamos("Fiche introuvable dans la base.")
    try:
        return (damos_bib.deposer_cible(data_dir, _octets(s["original_file"])),
                damos_bib.deposer_cible(data_dir, _octets(s["solution_file"])), s.get("vehicle_label") or f"fiche {s['id']}")
    except OSError:
        raise damos_bib.ErreurDamos("L'ORI ou le MOD de cette fiche n'est pas sur ce PC.")


def oublier(data_dir, ident, sol_id=None):
    """Oublie ce qu'une fiche a appris à ce Damos, ou tout ce qu'il a appris."""
    appris = lire(data_dir, ident)
    if sol_id is None:
        appris["fiches"] = {}
    else:
        appris["fiches"].pop(str(sol_id), None)
    _ecrire(data_dir, ident, appris)


def supprimer(data_dir, ident):
    try:
        os.remove(_chemin(data_dir, ident))
    except (OSError, damos_bib.ErreurDamos):
        pass


def bilan(data_dir, ident, projet=None):
    """Par prestation : les fiches apprises et les cartes qu'elles touchent, de la plus à la moins fréquente.

    Renvoie {types: [{type, fiches: [{id, label, version, statut, cartes (nombre), hors_cartes, non_comparees}],
    cartes: [{i, fiches (nombre de fiches qui la touchent), cellules (médiane), ecart_min, ecart_max, pct_min,
    pct_med, pct_max (None si un pourcentage n'a pas de sens pour une des fiches)}]}]}. Une carte que le Damos ne
    porte plus sous ce nom (projet fourni) est laissée de côté."""
    types = {}
    for f in lire(data_dir, ident)["fiches"].values():
        t = types.setdefault(f["type"], {"type": f["type"], "fiches": [], "cartes": {}})
        t["fiches"].append({k: f.get(k) for k in ("id", "label", "version", "statut", "hors_cartes", "non_comparees", "deduites")}
                           | {"cartes": len(f["cartes"])})
        for c in f["cartes"]:
            if projet is not None and not (0 <= c["i"] < len(projet["cartes"]) and projet["cartes"][c["i"]]["nom"] == c["nom"]):
                continue
            t["cartes"].setdefault(c["i"], []).append(c)
    out = []
    for nom in sorted(types, key=lambda x: (-len(types[x]["fiches"]), x)):
        t = types[nom]
        cartes = []
        for i, vus in t["cartes"].items():
            avec_pct = all(v["pct_med"] is not None for v in vus)
            ecarts = [v[k] for v in vus for k in ("ecart_min", "ecart_max") if v[k] is not None]
            cartes.append({"i": i, "fiches": len(vus), "cellules": int(statistics.median(v["cellules"] for v in vus)),
                           "ecart_min": min(ecarts) if ecarts else None, "ecart_max": max(ecarts) if ecarts else None,
                           "pct_min": min(v["pct_min"] for v in vus) if avec_pct else None,
                           "pct_med": statistics.median(v["pct_med"] for v in vus) if avec_pct else None,
                           "pct_max": max(v["pct_max"] for v in vus) if avec_pct else None})
        cartes.sort(key=lambda c: (-c["fiches"], c["i"]))
        t["fiches"].sort(key=lambda f: str(f["label"]).lower())
        out.append({"type": nom, "fiches": t["fiches"], "cartes": cartes})
    return {"types": out}
