"""Veille des bases de données gratuites, intégrée au code.

sources-catalogue.json garde, pour chaque source mondiale connue : sa licence, le droit de revente,
l'API, la fraîcheur et le connecteur qui la branche ; et, pour chacun des segments de l'app : ses codes SH
(commerce mondial), ses séries de prix BLS, ses sources et le trou qui reste.

Règle de base : une source n'est branchée que si sa licence permet la revente (« oui » ou « conditionnelle »).
Les autres restent signalées dans le catalogue, jamais branchées.

  python catalogue.py --veille              revérifie les pages de licence et cherche de nouveaux jeux ouverts
  python catalogue.py --veille ecrire       idem, et ajoute les jeux découverts au catalogue (statut « découverte »)
  python catalogue.py --brancher SEGMENT    montre les séries qui seraient branchées pour un segment
  python catalogue.py --brancher SEGMENT ecrire   les enregistre dans series.json
  python catalogue.py --couverture [MARCHÉ] couverture segment par segment
"""
import datetime, hashlib, json, re, sys, urllib.parse, urllib.request
from pathlib import Path

ICI = Path(__file__).resolve().parent
FICHIER = ICI / "sources-catalogue.json"
ETAT = ICI / "veille-etat.json"          # empreintes des pages de licence (créé par la veille)
REVENDABLE = ("oui", "conditionnelle")
JOURS_REVERIF = 180

# Catalogues de données ouvertes interrogés pour découvrir de nouveaux jeux (API CKAN, sans clé).
CATALOGUES_OUVERTS = {
    "gouvernement_ouvert_canada": "https://open.canada.ca/data/api/action/package_search",
    "donnees_quebec": "https://www.donneesquebec.ca/recherche/api/3/action/package_search",
}
# Identifiant de licence CKAN -> droit de revente
LICENCES = {"ca-ogl-lgo": "oui", "cc-by": "oui", "cc-by-4.0": "oui", "cc-zero": "oui", "odc-pddl": "oui", "ogl-ontario": "oui",
            "cc-by-sa": "conditionnelle", "cc-by-sa-4.0": "conditionnelle", "odc-odbl": "conditionnelle",
            "cc-nc": "non", "cc-by-nc": "non", "cc-by-nc-4.0": "non", "cc-by-nc-sa": "non", "cc-by-nc-sa-4.0": "non"}


def charger():
    return json.loads(FICHIER.read_text(encoding="utf-8"))


def _ecrire(cat):
    FICHIER.write_text(json.dumps(cat, ensure_ascii=False, indent=1), encoding="utf-8")


def revente(source_id, cat=None):
    s = (cat or charger())["sources"].get(source_id)
    return s["revente"] if s else "inconnue"


def connecteur_autorise(connecteur_id, cat=None):
    """Garde-fou : un connecteur ne sert des données que si au moins une source revendable du catalogue l'utilise
    et qu'aucune source interdite ne l'utilise seule. Un connecteur absent du catalogue est refusé."""
    srcs = [s for s in (cat or charger())["sources"].values() if s.get("connecteur") == connecteur_id]
    return any(s["revente"] in REVENDABLE for s in srcs)


def catalogue_sources(marche: str = "", segment: str = "", revente_filtre: str = "") -> list:
    """Sources gratuites connues (monde entier), avec licence, droit de revente, API, fraîcheur et état du branchement.
    marche : CVC, DME, SOL, PAP, CDD. segment : code de l'app (ex. ENR.DME.*.TRF). revente_filtre : oui, non, a_confirmer..."""
    cat = charger()
    ids = cat["segments"][segment]["sources"] if segment in cat["segments"] else list(cat["sources"])
    out = []
    for i in ids:
        s = cat["sources"].get(i)
        if not s or (marche and "*" not in s["marches"] and marche.upper() not in s["marches"]):
            continue
        if revente_filtre and s["revente"] != revente_filtre:
            continue
        etat = "branchée" if s.get("connecteur") and s["revente"] in REVENDABLE else (
            "interdite à la revente : signalée, jamais branchée" if s["revente"] == "non" else "candidate")
        out.append({"id": i, **s, "etat": etat})
    return out


def couverture_segments(marche: str = "") -> list:
    """Pour chaque segment de l'app : sources revendables déjà branchées, candidates à brancher, sources interdites, et trou qui reste."""
    cat = charger()
    out = []
    for code, g in cat["segments"].items():
        if marche and g["marche"] != marche.upper():
            continue
        s = [cat["sources"][i] | {"id": i} for i in g["sources"] if i in cat["sources"]]
        out.append({"segment": code, "nom": g["nom"], "marche": g["marche"], "codes_sh": g["sh"], "series_bls": g["bls"],
                    "branchees": [x["id"] for x in s if x.get("connecteur") and x["revente"] in REVENDABLE],
                    "candidates": [x["id"] for x in s if not x.get("connecteur") and x["revente"] != "non"],
                    "trou": g["trou"]})
    return out


def _slug(t):
    import unicodedata
    t = unicodedata.normalize("NFKD", t).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "_", t).strip("_")[:40]


def brancher_segment(segment: str, ecrire: bool = False) -> dict:
    """Branche automatiquement, pour un segment, toutes les sources revendables du catalogue qui ont un connecteur
    générique : commerce mondial par code SH (Comtrade, tout pays) et prix à la production (BLS, États-Unis).
    Les sources non revendables du segment sont listées dans « refusees », jamais branchées."""
    cat = charger()
    g = cat["segments"].get(segment)
    if not g:
        return {"erreur": f"segment inconnu du catalogue : {segment}"}
    conf_f = ICI / "series.json"
    conf = json.loads(conf_f.read_text(encoding="utf-8"))
    deja = {(s["connecteur"], s.get("sh") or s.get("serie")) for s in conf["series"]}
    nouvelles, concepts = [], {}
    if connecteur_autorise("comtrade", cat):
        for sh in g["sh"]:
            if ("comtrade", sh) in deja:
                continue
            cid = f"importations_sh{sh}"
            concepts[cid] = {"libelle": f"Importations, {g['nom'].lower()} (SH {sh})", "marches": [g["marche"]], "classification": {"sh": sh}}
            nouvelles.append({"concept": cid, "pays": "*", "connecteur": "comtrade", "sh": sh, "flux": "M", "unite": "$US",
                              "geo": "ISO2", "statut": "branché par le catalogue, à tester", "segment": segment})
    if connecteur_autorise("bls", cat):
        for b in g["bls"]:
            if ("bls", b) in deja:
                continue
            cid = "prix_production_us_" + _slug(cat["sources"]["bls"]["series_connues"].get(b, b).split(" (")[0])
            concepts[cid] = {"libelle": "Prix à la production aux États-Unis : " + cat["sources"]["bls"]["series_connues"].get(b, b).split(" (")[0].lower(),
                             "marches": [g["marche"]]}
            nouvelles.append({"concept": cid, "pays": "US", "connecteur": "bls", "serie": b, "unite": "indice",
                              "geo": {"US": "US"}, "statut": "branché par le catalogue, à tester", "segment": segment})
    refusees = [i for i in g["sources"] if cat["sources"].get(i, {}).get("revente") not in REVENDABLE]
    res = {"segment": segment, "nom": g["nom"], "nouvelles_series": nouvelles, "refusees": refusees, "trou": g["trou"]}
    if ecrire and nouvelles:
        for cid, c in concepts.items():
            if cid in conf["concepts"]:
                conf["concepts"][cid]["marches"] = sorted(set(conf["concepts"][cid]["marches"]) | set(c["marches"]))
            else:
                conf["concepts"][cid] = c
        i = next((k for k, s in enumerate(conf["series"]) if s["connecteur"] == "banque_mondiale"), len(conf["series"]))
        conf["series"][i:i] = nouvelles
        conf_f.write_text(json.dumps(conf, ensure_ascii=False, indent=1), encoding="utf-8")
        res["ecrit"] = True
    return res


def _texte(url):
    req = urllib.request.Request(url, headers={"User-Agent": "market-intel-mcp/2.0"})
    with urllib.request.urlopen(req, timeout=45) as r:
        t = r.read().decode("utf-8", "ignore")
    t = re.sub(r"(?s)<(script|style).*?</\1>", " ", t)
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", t)).strip()


def _plat(t):
    import unicodedata
    return unicodedata.normalize("NFKD", t or "").encode("ascii", "ignore").decode().lower()


def _decouvrir(cat, mots_par_segment):
    """Cherche dans les catalogues ouverts des jeux qui ne sont pas encore dans le catalogue, avec leur licence.
    Un jeu n'est retenu que si un des mots de veille du segment est dans son titre (évite les faux positifs)."""
    connus = {s.get("url_licence") for s in cat["sources"].values()} | set(cat.get("decouvertes", {}))
    trouves = {}
    deja_vus = set()
    for seg, mots in mots_par_segment.items():
        requete = " OR ".join(f'"{m}"' for m in mots)
        for nom, api in CATALOGUES_OUVERTS.items():
            if (nom, requete) in deja_vus:
                continue
            deja_vus.add((nom, requete))
            try:
                rep = json.loads(_texte_brut(api + "?" + urllib.parse.urlencode({"q": requete, "rows": 20})))
            except Exception as e:
                trouves.setdefault("_erreurs", []).append(f"{nom} : {type(e).__name__}")
                continue
            for p in rep.get("result", {}).get("results", []):
                cle = f'{nom}:{p.get("name")}'
                if cle in connus or cle in trouves or not any(_plat(m) in _plat(p.get("title")) for m in mots):
                    continue
                lic = (p.get("license_id") or "").lower()
                trouves[cle] = {"titre": p.get("title"), "catalogue": nom, "licence": p.get("license_title") or lic,
                                "revente": LICENCES.get(lic, "a_confirmer"), "organisation": (p.get("organization") or {}).get("title"),
                                "segment": seg, "maj": (p.get("metadata_modified") or "")[:10], "statut": "découverte"}
    return trouves


def _texte_brut(url):
    req = urllib.request.Request(url, headers={"User-Agent": "market-intel-mcp/2.0"})
    with urllib.request.urlopen(req, timeout=45) as r:
        return r.read().decode("utf-8", "ignore")


def veille(ecrire: bool = False) -> dict:
    """La veille : 1) relit chaque page de licence et signale celles qui ont changé ou ne répondent plus ;
    2) signale les licences pas revérifiées depuis 180 jours ; 3) cherche de nouveaux jeux ouverts pour chaque segment
    dans Gouvernement ouvert Canada et Données Québec, avec leur licence. Avec ecrire=True, garde les empreintes
    et ajoute les jeux découverts au catalogue (statut « découverte », jamais branchés sans accord)."""
    cat = charger()
    etat = json.loads(ETAT.read_text(encoding="utf-8")) if ETAT.exists() else {}
    aujourd_hui = datetime.date.today()
    changees, injoignables, a_reverifier, nouvelles_empreintes = [], [], [], {}
    for i, s in cat["sources"].items():
        if s.get("licence_verifiee_le"):
            age = (aujourd_hui - datetime.date.fromisoformat(s["licence_verifiee_le"])).days
            if age > JOURS_REVERIF:
                a_reverifier.append({"id": i, "jours": age})
        if not s.get("url_licence"):
            continue
        try:
            h = hashlib.sha256(_texte(s["url_licence"]).encode()).hexdigest()[:16]
        except Exception as e:
            injoignables.append({"id": i, "url": s["url_licence"], "erreur": type(e).__name__})
            continue
        nouvelles_empreintes[i] = h
        if i in etat and etat[i] != h:
            changees.append({"id": i, "url": s["url_licence"], "revente_actuelle": s["revente"],
                             "a_faire": "relire la licence : la page a changé depuis la dernière veille"})
    mots = {code: g["mots_veille"] for code, g in cat["segments"].items() if g.get("mots_veille")}
    decouvertes = _decouvrir(cat, mots)
    erreurs = decouvertes.pop("_erreurs", [])
    res = {"date": aujourd_hui.isoformat(), "licences_changees": changees, "licences_injoignables": injoignables,
           "licences_a_reverifier": a_reverifier,
           "nouveaux_jeux_revendables": [{"id": k, **v} for k, v in decouvertes.items() if v["revente"] in REVENDABLE],
           "nouveaux_jeux_non_revendables": [{"id": k, **v} for k, v in decouvertes.items() if v["revente"] == "non"],
           "nouveaux_jeux_licence_a_lire": [{"id": k, **v} for k, v in decouvertes.items() if v["revente"] == "a_confirmer"],
           "erreurs_catalogues": sorted(set(erreurs))}
    if ecrire:
        ETAT.write_text(json.dumps({**etat, **nouvelles_empreintes}, ensure_ascii=False, indent=1), encoding="utf-8")
        if decouvertes:
            cat.setdefault("decouvertes", {}).update(decouvertes)
            _ecrire(cat)
        res["ecrit"] = True
    return res


if __name__ == "__main__":
    a = sys.argv
    if "--veille" in a:
        print(json.dumps(veille("ecrire" in a), ensure_ascii=False, indent=1))
    elif "--brancher" in a:
        print(json.dumps(brancher_segment(a[a.index("--brancher") + 1], "ecrire" in a), ensure_ascii=False, indent=1))
    elif "--couverture" in a:
        i = a.index("--couverture")
        for r in couverture_segments(a[i + 1] if len(a) > i + 1 else ""):
            print(f'{r["marche"]} {r["segment"]:<18} {r["nom"]:<45} branchées={",".join(r["branchees"]) or "-"}  trou={r["trou"] or "-"}')
    else:
        print(__doc__)
