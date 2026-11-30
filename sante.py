"""
État de santé du fileservice : ce qui doit alerter l'atelier.

  - /sante (portail, public)   : 200 si le portail et sa base répondent, 503 sinon —
                                 à surveiller par un service externe (UptimeRobot…) ;
  - /fs/sante (outil atelier)  : le détail des problèmes ;
  - taches.py                  : envoie un e-mail à l'atelier quand un problème apparaît.
"""
import datetime as dt
import json
import os
import shutil
import sqlite3
import urllib.error
import urllib.parse
import urllib.request

import mailer
import passerelle
import sauvegarde_externe
from comptes import connect, dernieres_sauvegardes

DISQUE_MIN = 500 * 1024 * 1024
SAUVEGARDE_MAX_H = 26
TACHES_MAX_H = 3          # la tâche cron tourne toutes les heures : au-delà, elle est arrêtée
PASSERELLE_MAX_J = 4      # un week-end PC éteint n'alerte pas
ETAT_TACHES = "taches.json"   # écrit par taches.py (lu ici sans l'importer : taches importe sante)


def base_ok(db_path):
    try:
        with connect(db_path) as con:
            con.execute("SELECT COUNT(*) FROM clients").fetchone()
        return True
    except Exception:
        return False


def _age_h(date_txt, maintenant):
    try:
        return (maintenant - dt.datetime.strptime(date_txt[:19], "%Y-%m-%d %H:%M:%S")).total_seconds() / 3600
    except (TypeError, ValueError):
        return None


def _duree(heures):
    return f"{round(heures)} h" if heures < 48 else f"{round(heures / 24)} jours"


def _etat_taches(data_dir):
    try:
        with open(os.path.join(data_dir, ETAT_TACHES), encoding="utf-8") as fh:
            e = json.load(fh)
        return e if isinstance(e, dict) else {}
    except (OSError, ValueError):
        return {}


def controler_adresse_publique(url, timeout=8, ouvrir=None):
    """L'adresse publique affiche-t-elle bien l'espace client ? Interroge <url>/sante.
    Renvoie {etat, detail} — etat : « ok », « autre » (une autre application répond à cette adresse),
    « inconnu » (réponse qu'on ne sait pas interpréter : pare-feu…) ou « injoignable »."""
    url = (url or "").strip().rstrip("/")
    u = urllib.parse.urlsplit(url)
    if u.scheme not in ("http", "https") or not u.netloc:
        return {"etat": "inconnu", "detail": "adresse invalide"}
    req = urllib.request.Request(url + "/sante", headers={"User-Agent": "carto-matcher-sante", "Accept": "application/json"})
    try:
        with (ouvrir or urllib.request.urlopen)(req, timeout=timeout) as r:
            code, corps = r.status, r.read(4096)
    except urllib.error.HTTPError as e:
        code, corps = e.code, e.read(4096)
    except (urllib.error.URLError, OSError, ValueError) as e:
        return {"etat": "injoignable", "detail": str(getattr(e, "reason", e))[:120]}
    try:
        d = json.loads(corps)
    except ValueError:
        d = None
    if isinstance(d, dict) and "ok" in d and "version" in d and code in (200, 503):
        return {"etat": "ok", "detail": f"espace client v{d['version']}"}
    if isinstance(d, dict) and "error" in d and code == 401:
        # l'outil atelier n'a pas de page /sante : il répond « session expirée » en JSON
        return {"etat": "autre", "detail": "elle répond comme l'outil atelier"}
    return {"etat": "inconnu", "detail": f"réponse {code}"}


def _passerelle(db_path, data_dir, maintenant):
    """Avertissements sur les PC atelier reliés par une clé de passerelle et restés silencieux."""
    try:
        cles = passerelle.lister_cles(db_path)
    except sqlite3.Error:      # table pas encore créée : aucune passerelle
        return []
    if not cles:
        return []
    ages = [_age_h(c["derniere_utilisation"] or c["cree_le"], maintenant) for c in cles]
    ages = [a for a in ages if a is not None]
    if not ages or min(ages) <= PASSERELLE_MAX_J * 24:
        return []              # au moins un poste vu récemment
    recent = min(cles, key=lambda c: _age_h(c["derniere_utilisation"] or c["cree_le"], maintenant) or 1e9)
    texte = (f"PC atelier « {recent['nom']} » pas connecté depuis {_duree(min(ages))}"
             if recent["derniere_utilisation"] else f"PC atelier « {recent['nom']} » jamais connecté")
    base = passerelle.etat_base(data_dir)
    if base.get("date"):
        texte += f" : la bibliothèque en ligne date du {base['date'][:10]} ({base.get('fiches', '?')} fiches)"
    return [texte + " — ouvrez Carto Matcher sur le PC, onglet En ligne."]


def verifier(db_path, data_dir, cfg, maintenant=None, prod=None, taches_en_cours=False):
    """Renvoie {ok, problemes: [texte], avertissements: [texte]}.
    `prod` : installation en ligne (par défaut d'après CARTO_PROD) — les tâches planifiées y sont obligatoires.
    `taches_en_cours` : appel fait PAR les tâches planifiées (elles ne se signalent pas elles-mêmes absentes)."""
    maintenant = maintenant or dt.datetime.now()
    if prod is None:
        prod = os.environ.get("CARTO_PROD") == "1"
    problemes, avert = [], []
    etat = _etat_taches(data_dir)
    if prod and not taches_en_cours:
        age = _age_h(etat.get("derniere_execution"), maintenant)
        if age is None:
            problemes.append("Tâches planifiées jamais exécutées : sauvegardes, relances et alertes sont à l'arrêt. "
                             "Créez la tâche cron chez l'hébergeur (commande donnée par « python outils_prod.py cron »).")
        elif age > TACHES_MAX_H:
            problemes.append(f"Tâches planifiées arrêtées depuis {_duree(age)} (dernière exécution le "
                             f"{etat['derniere_execution']}) : vérifiez la tâche cron chez l'hébergeur.")
    if not base_ok(db_path):
        problemes.append("La base du fileservice ne répond pas.")
    try:
        libre = shutil.disk_usage(data_dir).free
        if libre < DISQUE_MIN:
            problemes.append(f"Espace disque faible : {libre // (1024 * 1024)} Mo libres.")
    except OSError:
        pass
    sauv = dernieres_sauvegardes(db_path, 1)
    if os.path.isfile(db_path):
        if not sauv:
            problemes.append("Aucune sauvegarde de la base.")
        else:
            n = sauv[0]["nom"]   # fileservice-AAAAMMJJ-HHMMSS-…
            age = _age_h(f"{n[12:16]}-{n[16:18]}-{n[18:20]} {n[21:23]}:{n[23:25]}:{n[25:27]}", maintenant)
            if age is not None and age > SAUVEGARDE_MAX_H:
                problemes.append(f"Dernière sauvegarde il y a {round(age)} h (tâche planifiée arrêtée ?).")
    ext = sauvegarde_externe.reglages(cfg)
    if ext["mode"]:
        der = sauvegarde_externe.derniere(data_dir)
        if not der:
            avert.append("Sauvegarde externe configurée mais jamais exécutée.")
        elif not der.get("ok"):
            problemes.append(f"Sauvegarde externe en échec : {der.get('message')}")
        elif (_age_h(der.get("date"), maintenant) or 0) > SAUVEGARDE_MAX_H:
            problemes.append("Sauvegarde externe pas faite depuis plus d'un jour.")
    else:
        avert.append("Pas de sauvegarde externe : une panne du serveur ferait tout perdre.")
    ech = mailer.echecs(data_dir)
    if ech:
        problemes.append(f"{len(ech)} e-mail(s) non envoyé(s) — dernier : {ech[0]['erreur']}")
    if not mailer.configure(cfg.get("smtp") or {}):
        avert.append("Envoi d'e-mails non configuré (onglet Clients → E-mails).")
    # adresse publique de l'espace client : contrôlée par les tâches planifiées (résultat gardé dans taches.json)
    public = (cfg.get("public_url") or "").strip().rstrip("/")
    ctrl = etat.get("adresse_publique") or {}
    if public and ctrl.get("url") == public:
        if ctrl.get("etat") == "autre":
            problemes.append(f"L'adresse publique {public} n'affiche pas l'espace client ({ctrl.get('detail')}) : "
                             "vos clients ne peuvent pas se connecter. Vérifiez l'application Python de ce "
                             "sous-domaine chez l'hébergeur (guide de mise en ligne, Dépannage).")
        elif ctrl.get("etat") in ("inconnu", "injoignable"):
            avert.append(f"Adresse publique {public} non contrôlée depuis le serveur ({ctrl.get('detail')}) : "
                         "surveillez-la de l'extérieur (UptimeRobot sur /sante).")
    elif prod and not public:
        avert.append("Adresse publique de l'espace client non renseignée (onglet Clients → E-mails) : "
                     "les liens des e-mails et le contrôle du sous-domaine en dépendent.")
    avert += _passerelle(db_path, data_dir, maintenant)
    return {"ok": not problemes, "problemes": problemes, "avertissements": avert}
