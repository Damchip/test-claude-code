"""
Catalogue du fileservice : prestations, packs, options et packs de crédits.

Repris de la boutique WooCommerce (hors « LA BOUTIQUE », brouillons et produits
privés). Les prix de prestation sont en CRÉDITS ; 1 crédit = 2,50 €.

Le client coche des prestations ; `devis()` choisit la combinaison la moins
chère de packs et de prestations seules qui couvre exactement la sélection :
le tarif pack s'applique tout seul.
"""

import copy
import json
import re
import secrets

PRIX_CREDIT_EUR = 2.50   # HT
TVA = 0.20               # prix affichés HT et TTC

CATEGORIES = [
    {"code": "vl", "nom": "Véhicule léger"},
    {"code": "pl", "nom": "Agricole / PL"},
    {"code": "moto", "nom": "Moto / Quad"},
]

# prix_siege : prix quand le calculateur est envoyé au siège pour ouverture du boîtier
# type       : type de solution correspondant dans la bibliothèque (livraison en un clic) ;
#              sans type, la prestation se traite toujours à la main
PRESTATIONS = {
    "vl": [
        {"code": "stage1", "nom": "Stage 1", "desc": "Fichier sur mesure", "prix": 59, "type": "Stage 1"},
        {"code": "e85", "nom": "Adaptation E85", "desc": "Fichier sur mesure bioéthanol", "prix": 59, "prix_siege": 89,
         "type": "E85 / Flexfuel"},
        {"code": "speed", "nom": "Speed limit", "desc": "Réglage du limiteur de vitesse", "prix": 29, "type": "Vmax off"},
        {"code": "startstop", "nom": "Start & Stop", "desc": "Réglage du Start & Stop", "prix": 29},
        {"code": "dtc", "nom": "Suppression DTC", "desc": "Codes défaut à préciser en commentaire", "prix": 29,
         "type": "DTC off"},
        {"code": "immo", "nom": "Réglage IMMO", "desc": "Antidémarrage", "prix": 59},
        {"code": "volet_adm", "nom": "Volet collecteur d'admission", "desc": "Réglage du volet d'admission", "prix": 39},
        {"code": "volet_ech", "nom": "Volet d'échappement", "desc": "Réglage du volet d'échappement", "prix": 39},
        {"code": "torque", "nom": "Torque OFF", "desc": "Limitation de couple", "prix": 19},
        {"code": "stage2", "nom": "Stage 2", "desc": "Pièces modifiées · FAP, catalyseur et EGR conservés", "prix": 89},
        {"code": "boite", "nom": "Boîte automatique (TCU)", "desc": "Passages de rapports et couple de la boîte", "prix": 59},
        {"code": "popbang", "nom": "Pop & Bang", "desc": "Détonations à la décélération (moteurs essence)", "prix": 39},
        {"code": "launch", "nom": "Launch control", "desc": "Aide au départ arrêté", "prix": 39},
        {"code": "rupteur", "nom": "Rupteur (hardcut)", "desc": "Coupure franche au régime maximal", "prix": 29},
    ],
    "pl": [
        {"code": "stage1", "nom": "Stage 1 – PL", "desc": "Fichier sur mesure", "prix": 79, "type": "Stage 1"},
        {"code": "dtc", "nom": "Suppression DTC – PL", "desc": "Codes défaut à préciser en commentaire", "prix": 59,
         "type": "DTC off"},
        {"code": "immo", "nom": "Réglage IMMO – PL", "desc": "Antidémarrage", "prix": 59},
    ],
    "moto": [
        {"code": "stage1", "nom": "Stage 1 – Moto", "desc": "Fichier sur mesure", "prix": 59, "type": "Stage 1"},
        {"code": "speed", "nom": "Speed limit – Moto/Quad", "desc": "Réglage du limiteur de vitesse", "prix": 20,
         "type": "Vmax off"},
        {"code": "popbang", "nom": "Pop & Bang – Moto", "desc": "Détonations à la décélération", "prix": 29},
    ],
}

# Proposés quel que soit le type de véhicule
SERVICES = [
    {"code": "clonage", "nom": "Clonage calculateur", "desc": "Copie vers un calculateur de remplacement", "prix": 40},
    {"code": "injecteurs", "nom": "Nettoyage injecteurs", "desc": "Nettoyage et test d'équilibrage · envoi des injecteurs", "prix": 25},
]

PACKS = {
    "vl": [
        {"nom": "Pack E85 + débridage moteur", "codes": {"e85", "stage1"}, "prix": 99, "prix_siege": 129},
        {"nom": "Pack E85 + Start & Stop", "codes": {"e85", "startstop"}, "prix": 79, "prix_siege": 109},
        {"nom": "Pack E85 + Speed limit", "codes": {"e85", "speed"}, "prix": 79, "prix_siege": 109},
        {"nom": "Pack Stage 1 + Pop & Bang", "codes": {"stage1", "popbang"}, "prix": 89},
    ],
}

GARANTIES = [
    {"code": "g1", "nom": "Garantie Sérénité 1 an", "prix": 20},
    {"code": "g2", "nom": "Garantie Sérénité 2 ans", "prix": 30},
]

# Retour du boîtier envoyé au siège — facturé en euros, hors crédits
RETOURS = [
    {"code": "colissimo", "nom": "Colissimo", "prix_eur": 10},
    {"code": "chronopost", "nom": "Chronopost", "prix_eur": 21},
]

# Packs de crédits (1 crédit = 2,50 €) ; bonus = crédits offerts en plus
PACKS_CREDITS = [
    {"credits": 50, "bonus": 0, "prix_eur": 125},
    {"credits": 100, "bonus": 0, "prix_eur": 250},
    {"credits": 200, "bonus": 10, "prix_eur": 500},
    {"credits": 400, "bonus": 40, "prix_eur": 1000, "vedette": True},
    {"credits": 1000, "bonus": 150, "prix_eur": 2500},
    {"credits": 2000, "bonus": 400, "prix_eur": 5000},
    {"credits": 4000, "bonus": 1000, "prix_eur": 10000},
]


def prestations_de(categorie):
    """Prestations proposées pour un type de véhicule (services inclus)."""
    return PRESTATIONS.get(categorie, []) + SERVICES


def _prix(item, siege):
    return item["prix_siege"] if siege and item.get("prix_siege") is not None else item["prix"]


EXPRESS_NOM = "Traitement express (prioritaire)"


def devis(categorie, codes, siege=False, garantie=None, remise=0, niveau="", express=0):
    """Tarif le plus avantageux pour la sélection.

    remise  : pourcentage accordé au niveau du client (sur les prestations, pas sur la garantie).
    express : supplément en crédits de l'option express (0 = non demandée), hors remise.
    Retourne {"lignes": [{"nom", "credits"}], "total", "economie", "remise", "siege_possible", "erreur"}.
    """
    if categorie not in PRESTATIONS:
        return {"lignes": [], "total": 0, "economie": 0, "siege_possible": False,
                "erreur": "Type de véhicule inconnu."}
    catalogue = {p["code"]: p for p in prestations_de(categorie)}
    choix = list(dict.fromkeys(c for c in codes if c))
    inconnus = [c for c in choix if c not in catalogue]
    if inconnus:
        return {"lignes": [], "total": 0, "economie": 0, "siege_possible": False,
                "erreur": "Prestation indisponible pour ce véhicule : " + ", ".join(inconnus)}

    siege_possible = any(catalogue[c].get("prix_siege") is not None for c in choix)
    siege = siege and siege_possible
    # Seules les prestations qui entrent dans un pack applicable demandent une recherche de combinaison ;
    # les autres se facturent à l'unité (le calcul reste immédiat même avec un long catalogue).
    rang = {c: i for i, c in enumerate(choix)}
    applicables = [pk for pk in PACKS.get(categorie, []) if pk["codes"] <= set(choix)]
    en_pack = sorted({rang[c] for pk in applicables for c in pk["codes"]})
    bit = {i: 1 << k for k, i in enumerate(en_pack)}
    packs = [(sum(bit[rang[c]] for c in pk["codes"]), _prix(pk, siege), pk["nom"]) for pk in applicables]

    # Couverture exacte au moindre coût (programmation dynamique sur les sous-ensembles).
    # Chaque ligne garde le rang de sa première prestation : l'ordre affiché suit celui de la sélection.
    full = (1 << len(en_pack)) - 1
    best = {0: (0, [])}
    for mask in range(1, full + 1):
        low = mask & -mask
        i = en_pack[low.bit_length() - 1]
        options = []
        prev = best.get(mask ^ low)
        if prev is not None:
            item = catalogue[choix[i]]
            options.append((prev[0] + _prix(item, siege), [(i, item["nom"], _prix(item, siege))] + prev[1]))
        for pmask, pprix, pnom in packs:
            if pmask & low and pmask & mask == pmask:
                prev = best.get(mask ^ pmask)
                if prev is not None:
                    options.append((prev[0] + pprix, [(i, pnom, pprix)] + prev[1]))
        if options:
            best[mask] = min(options, key=lambda o: o[0])

    seules = [(i, catalogue[c]["nom"], _prix(catalogue[c], siege)) for i, c in enumerate(choix) if i not in bit]
    lignes = [(nom, prix) for _, nom, prix in sorted(best[full][1] + seules, key=lambda l: l[0])]
    total = sum(prix for _, prix in lignes)
    cout_sans_remise = total
    somme_seules = sum(_prix(catalogue[c], siege) for c in choix)
    lignes = [{"nom": nom, "credits": prix} for nom, prix in lignes]
    try:
        remise = max(0.0, min(float(remise or 0), 90.0))
    except (TypeError, ValueError):
        remise = 0.0
    montant_remise = int(round(total * remise / 100)) if total else 0
    if montant_remise:
        lignes.append({"nom": f"Remise {niveau or 'client'} −{remise:g} %", "credits": -montant_remise})
        total -= montant_remise
    g = next((g for g in GARANTIES if g["code"] == garantie), None)
    if g and choix:
        lignes.append({"nom": g["nom"], "credits": g["prix"]})
        total += g["prix"]
    if express and choix:
        lignes.append({"nom": EXPRESS_NOM, "credits": int(express), "code": "express"})
        total += int(express)
    return {"lignes": lignes, "total": total, "economie": somme_seules - cout_sans_remise,
            "remise": montant_remise, "siege_possible": siege_possible, "erreur": ""}


NIVEAUX_DEFAUT = {"Standard": 0, "Partenaire": 10, "VIP": 20}
EXPRESS_DEFAUT = {"actif": False, "credits": 20}


def express(cfg):
    """Réglages de l'option express : {"actif", "credits"} (supplément en crédits, réglé par l'atelier)."""
    r = dict(EXPRESS_DEFAUT)
    brut = cfg.get("express") if isinstance(cfg.get("express"), dict) else {}
    r["actif"] = bool(brut.get("actif", r["actif"]))
    try:
        r["credits"] = max(1, min(int(brut.get("credits", r["credits"])), 1000))
    except (TypeError, ValueError):
        pass
    return r


def supplement_express(cfg, demande):
    """Crédits à ajouter si le client demande l'express et que l'option est active, sinon 0."""
    r = express(cfg)
    return r["credits"] if demande and r["actif"] else 0


def remises(cfg):
    """Pourcentage de remise par niveau (réglages atelier, sinon valeurs par défaut)."""
    raw = cfg.get("remises") if isinstance(cfg.get("remises"), dict) else None
    out = {}
    for k, v in (raw or NIVEAUX_DEFAUT).items():
        try:
            out[str(k)[:30]] = max(0.0, min(float(v), 90.0))
        except (TypeError, ValueError):
            continue
    return out or dict(NIVEAUX_DEFAUT)


# --- Catalogue réglé par l'atelier (outil atelier → Fileservice → Tarifs des prestations) -------------
# L'atelier règle les PRIX, retire une prestation de l'offre, RENOMME une prestation (nom, description)
# et AJOUTE ses propres prestations. Les prestations d'origine restent définies ici ; elles ne se
# suppriment pas (elles se retirent de l'offre), et leur code ne change jamais (les demandes le gardent).
# Réglages gardés dans portal_config.json, clé « tarifs » :
#   {"prestations": {"vl.stage1": {"prix": 69, "prix_siege": 99, "nom": "Stage 1 sur mesure", "desc": "…"}},
#    "services": {"clonage": {"prix": 45}}, "packs": {"vl.0": {"prix": 99, "nom": "…"}},
#    "garanties": {"g1": {"prix": 20}}, "retours": {"colissimo": {"prix_eur": 10}},
#    "packs_credits": {"50": {"prix_eur": 125, "bonus": 0}}, "masques": ["vl.torque", "clonage"],
#    "ajouts": [{"code": "perso_3f9a1c", "categorie": "vl", "nom": "Cartographie banc", "desc": "…",
#                "prix": 49, "prix_siege": 79, "type": "Stage 1"}]}
#   ajouts[].categorie : un type de véhicule, ou « tous » (service proposé quel que soit le véhicule)
#   ajouts[].type      : type de solution de la bibliothèque (livraison en un clic) — facultatif

PRIX_MAX = 10000       # crédits
EUR_MAX = 100000       # euros
NOM_MAX, DESC_MAX = 60, 120
AJOUTS_MAX = 40
TOUS = "tous"          # catégorie d'une prestation ajoutée proposée pour tous les véhicules
CODE_PERSO = re.compile(r"perso_[a-z0-9]{4,16}")
# textes réglables par section (les packs de crédits n'ont pas de nom : « 400 crédits »)
TEXTES = {"prestations": ("nom", "desc"), "services": ("nom", "desc"), "packs": ("nom",), "garanties": ("nom",),
          "retours": ("nom",)}
# types de bibliothèque qu'une prestation ajoutée peut reprendre : ceux du catalogue d'origine
TYPES_AUTO = sorted({p["type"] for _items in PRESTATIONS.values() for p in _items if p.get("type")})
_DEFAUTS = copy.deepcopy({"PRESTATIONS": PRESTATIONS, "SERVICES": SERVICES, "PACKS": PACKS, "GARANTIES": GARANTIES,
                          "RETOURS": RETOURS, "PACKS_CREDITS": PACKS_CREDITS})
_APPLIQUE = json.dumps({})


def types_de(categorie, codes):
    """Les types de solution (« Stage 1 », « E85 / Flexfuel »…) des prestations choisies, sans doublon, dans leur ordre."""
    parcode = {p["code"]: p.get("type") for p in PRESTATIONS.get(categorie, [])}
    return list(dict.fromkeys(parcode[c] for c in codes or [] if isinstance(c, str) and parcode.get(c)))


def _lignes_tarifs(d):
    """(section, clé, élément, champs réglables, masquable) pour chaque élément du catalogue `d`."""
    for cat, items in d["PRESTATIONS"].items():
        for p in items:
            yield "prestations", f"{cat}.{p['code']}", p, ("prix", "prix_siege") if p.get("prix_siege") is not None else ("prix",), True
    for p in d["SERVICES"]:
        yield "services", p["code"], p, ("prix",), True
    for cat, items in d["PACKS"].items():
        for i, p in enumerate(items):
            yield "packs", f"{cat}.{i}", p, ("prix", "prix_siege") if p.get("prix_siege") is not None else ("prix",), False
    for p in d["GARANTIES"]:
        yield "garanties", p["code"], p, ("prix",), False
    for p in d["RETOURS"]:
        yield "retours", p["code"], p, ("prix_eur",), False
    for p in d["PACKS_CREDITS"]:
        yield "packs_credits", str(p["credits"]), p, ("prix_eur", "bonus"), False


def _nombre(v, maxi):
    try:
        n = float(str(v).replace(",", ".").strip())
    except (TypeError, ValueError):
        raise ValueError("nombre attendu")
    if n != n or not 0 <= n <= maxi:
        raise ValueError(f"entre 0 et {maxi}")
    return int(n) if n == int(n) else round(n, 2)


def _texte(v, maxi, quoi, obligatoire=False):
    """Nom ou description saisi par l'atelier : une ligne, sans caractère de contrôle, de longueur bornée."""
    t = " ".join("".join(ch if ch.isprintable() else " " for ch in str(v if v is not None else "")).split())
    if len(t) > maxi:
        raise ValueError(f"{quoi} trop long ({maxi} caractères au plus) : « {t[:30]}… ».")
    if obligatoire and len(t) < 2:
        raise ValueError(f"{quoi} manquant.")
    return t


def _ajouts(brut, creer_codes=False):
    """Prestations ajoutées par l'atelier, vérifiées. `creer_codes` : à l'enregistrement, une prestation sans code
    en reçoit un (définitif : les demandes le gardent) ; ailleurs, un code absent ou invalide est une erreur."""
    if not brut:
        return []
    if not isinstance(brut, list) or len(brut) > AJOUTS_MAX:
        raise ValueError(f"{AJOUTS_MAX} prestations ajoutées au maximum.")
    cibles = {c["code"] for c in CATEGORIES} | {TOUS}
    out, codes = [], set()
    for a in brut:
        if not isinstance(a, dict):
            raise ValueError("Prestation ajoutée illisible.")
        nom = _texte(a.get("nom"), NOM_MAX, "Nom de la prestation", obligatoire=True)
        if a.get("categorie") not in cibles:
            raise ValueError(f"{nom} : type de véhicule inconnu.")
        item = {"categorie": a["categorie"], "nom": nom, "desc": _texte(a.get("desc"), DESC_MAX, f"{nom} : description")}
        try:
            item["prix"] = int(round(_nombre(a.get("prix"), PRIX_MAX)))
            if a.get("prix_siege") not in (None, ""):
                item["prix_siege"] = int(round(_nombre(a["prix_siege"], PRIX_MAX)))
        except ValueError as e:
            raise ValueError(f"{nom} : prix invalide ({e}).")
        if a.get("type"):
            if a["type"] not in TYPES_AUTO:
                raise ValueError(f"{nom} : type de bibliothèque inconnu.")
            item["type"] = a["type"]
        code = a.get("code")
        if not (isinstance(code, str) and CODE_PERSO.fullmatch(code)) or code in codes:
            if not creer_codes or (code and code in codes):
                raise ValueError(f"{nom} : code de prestation invalide.")
            code = "perso_" + secrets.token_hex(3)
            while code in codes:
                code = "perso_" + secrets.token_hex(3)
        codes.add(code)
        out.append({"code": code, **item})
    return out


def _catalogue(ajouts):
    """Le catalogue d'origine plus les prestations ajoutées par l'atelier (marquées « perso »)."""
    d = copy.deepcopy(_DEFAUTS)
    for a in ajouts:
        item = {k: a[k] for k in ("code", "nom", "desc", "prix", "prix_siege", "type") if k in a}
        item["perso"] = True
        (d["SERVICES"] if a["categorie"] == TOUS else d["PRESTATIONS"][a["categorie"]]).append(item)
    return d


def _noms_en_double(d, textes, masques):
    """Deux prestations de même nom dans une même liste présentée au client : on ne saurait plus laquelle il coche."""
    services = [(p, "services", p["code"]) for p in d["SERVICES"]]
    for cat in CATEGORIES:
        vus = {}
        for p, section, cle in [(p, "prestations", f"{cat['code']}.{p['code']}") for p in d["PRESTATIONS"][cat["code"]]] + services:
            if cle in masques:
                continue
            nom = ((textes.get(section) or {}).get(cle) or {}).get("nom") or p["nom"]
            if nom.casefold() in vus:
                raise ValueError(f"Deux prestations portent le même nom : « {nom} » ({cat['nom']}).")
            vus[nom.casefold()] = cle


def normaliser_tarifs(brut, creer_codes=False):
    """Vérifie les réglages saisis : prix, retraits, noms et descriptions des éléments existants, prestations ajoutées.
    Lève ValueError (message lisible) si une valeur est invalide. Les valeurs égales à l'origine ne sont pas gardées."""
    brut = brut if isinstance(brut, dict) else {}
    out, masques = {}, []
    demandes_masques = set(str(x) for x in (brut.get("masques") or []) if isinstance(x, str))
    ajouts = _ajouts(brut.get("ajouts"), creer_codes)
    d = _catalogue(ajouts)
    for section, cle, item, champs, masquable in _lignes_tarifs(d):
        saisie = (brut.get(section) or {}).get(cle) if isinstance(brut.get(section), dict) else None
        if isinstance(saisie, dict) and not item.get("perso"):     # une prestation ajoutée se règle dans « ajouts »
            for champ in champs:
                if saisie.get(champ) in (None, ""):
                    continue
                maxi = EUR_MAX if champ == "prix_eur" else PRIX_MAX
                try:
                    v = _nombre(saisie[champ], maxi)
                except ValueError as e:
                    raise ValueError(f"{item.get('nom') or cle} : prix invalide ({e}).")
                if champ != "prix_eur":
                    v = int(round(v))
                if v != item.get(champ):
                    out.setdefault(section, {}).setdefault(cle, {})[champ] = v
            for champ in TEXTES.get(section, ()):
                if saisie.get(champ) is None:
                    continue
                v = _texte(saisie[champ], NOM_MAX if champ == "nom" else DESC_MAX,
                           f"{item['nom']} : " + ("nom" if champ == "nom" else "description"))
                if champ == "nom" and not v:
                    continue                                        # nom vidé : on garde celui d'origine
                if v != item.get(champ, ""):
                    out.setdefault(section, {}).setdefault(cle, {})[champ] = v
        if masquable and cle in demandes_masques:
            masques.append(cle)
    _noms_en_double(d, out, set(masques))
    if masques:
        out["masques"] = masques
    if ajouts:
        out["ajouts"] = ajouts
    return out


def appliquer_tarifs(cfg):
    """Applique les réglages de l'atelier au catalogue (à chaque requête ; ne refait rien si rien n'a changé)."""
    global _APPLIQUE
    t = cfg.get("tarifs") if isinstance(cfg, dict) and isinstance(cfg.get("tarifs"), dict) else {}
    cle = json.dumps(t, sort_keys=True)
    if cle == _APPLIQUE:
        return
    try:
        t = normaliser_tarifs(t)
    except ValueError:
        t = {}
    d = _catalogue(t.get("ajouts") or [])
    masques = set(t.get("masques") or [])
    for section, c, item, champs, _ in _lignes_tarifs(d):
        for champ, v in ((t.get(section) or {}).get(c) or {}).items():
            if champ in champs or champ in TEXTES.get(section, ()):
                item[champ] = v
    prestations = {cat: [p for p in items if f"{cat}.{p['code']}" not in masques] for cat, items in d["PRESTATIONS"].items()}
    PRESTATIONS.clear()
    PRESTATIONS.update(prestations)
    SERVICES[:] = [p for p in d["SERVICES"] if p["code"] not in masques]
    PACKS.clear()
    PACKS.update(d["PACKS"])
    GARANTIES[:] = d["GARANTIES"]
    RETOURS[:] = d["RETOURS"]
    PACKS_CREDITS[:] = d["PACKS_CREDITS"]      # jamais retirés : l'ordre sert au paiement Stripe
    _APPLIQUE = cle


def tableau_tarifs(cfg):
    """Pour l'écran des tarifs : chaque élément avec ses valeurs d'origine et actuelles (prix, nom, description)."""
    t = cfg.get("tarifs") if isinstance(cfg.get("tarifs"), dict) else {}
    try:
        t = normaliser_tarifs(t)
    except ValueError:
        t = {}
    masques = set(t.get("masques") or [])
    noms_cat = {c["code"]: c["nom"] for c in CATEGORIES}
    lignes = []
    for section, cle, item, champs, masquable in _lignes_tarifs(_catalogue(t.get("ajouts") or [])):
        reg = (t.get(section) or {}).get(cle) or {}
        cat = cle.split(".")[0] if section in ("prestations", "packs") else ""
        nom = item.get("nom") or (f"{item['credits']} crédits" + (f" (+{item['bonus']} offerts)" if item.get("bonus") else "")
                                   if section == "packs_credits" else cle)
        perso = bool(item.get("perso"))
        ligne = {"section": section, "cle": cle, "nom": reg.get("nom", nom), "nom_origine": nom,
                 "categorie": noms_cat.get(cat, ""), "masquable": masquable, "masque": cle in masques, "perso": perso,
                 "textes": [c for c in TEXTES.get(section, ())],
                 "champs": {c: {"origine": item.get(c), "valeur": reg.get(c, item.get(c))} for c in champs}}
        if "desc" in ligne["textes"]:
            ligne["desc"], ligne["desc_origine"] = reg.get("desc", item.get("desc", "")), item.get("desc", "")
        if perso:
            ligne.update(code=item["code"], cible=cat or TOUS, type=item.get("type", ""))
            ligne["champs"] = {c: {"origine": item.get(c), "valeur": item.get(c)} for c in ("prix", "prix_siege")}
        lignes.append(ligne)
    return lignes


def options_ajout():
    """Pour le formulaire « Ajouter une prestation » : types de véhicule et types de bibliothèque proposés."""
    return {"cibles": [{"code": c["code"], "nom": c["nom"]} for c in CATEGORIES] + [{"code": TOUS, "nom": "Tous les véhicules"}],
            "types": TYPES_AUTO, "nom_max": NOM_MAX, "desc_max": DESC_MAX}
