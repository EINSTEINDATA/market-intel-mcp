"""Serveur MCP « market-intel-data » (v2, multi-pays) : donne à Claude un accès direct aux
agences statistiques officielles, avec un connecteur par source (connecteurs/).

  python server.py              mode MCP (transport stdio)
  python server.py --test       appelle les outils et affiche les résultats
  python server.py --export DIR écrit DIR/<dossier marché>/statcan.json pour le dashboard
"""
import json, re, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from connecteurs import CONNECTEURS
import catalogue as CAT

ICI = Path(__file__).resolve().parent
CONF = json.loads((ICI / "series.json").read_text(encoding="utf-8"))
PAYS = json.loads((ICI / "pays.json").read_text(encoding="utf-8"))

def _pays_de(geo):            # "CA-QC-MTL" -> "CA"
    return geo.split("-")[0].upper()

def _code_source(s, geo):     # code géo de l'app -> code attendu par la source
    if s["geo"] == "ISO2":
        return geo if re.fullmatch(r"[A-Z]{2}", geo) else None
    return s["geo"].get(geo)

def _an_avant(pts):
    """Le point de la même période un an plus tôt (mois, trimestre ou année), ou None."""
    if not pts:
        return None
    p = pts[-1]["periode"]
    cible = str(int(p[:4]) - 1) + p[4:]
    return next((x for x in pts if x["periode"] == cible), None)

def _variation(pts):
    """Variation sur un an, en %, quelle que soit la fréquence."""
    a = _an_avant(pts)
    if not a or not a["valeur"]:
        return None
    return round((pts[-1]["valeur"] / a["valeur"] - 1) * 100, 1)

def _ecart(pts, unite):
    """Pour un taux (unité %), l'écart se lit en points, pas en pourcentage du taux."""
    if unite != "%":
        return _variation(pts)
    a = _an_avant(pts)
    return round(pts[-1]["valeur"] - a["valeur"], 1) if a else None

def _connecteur(nom):
    if nom not in CONNECTEURS:
        raise ValueError(f"connecteur inconnu : {nom}. Choix : {', '.join(CONNECTEURS)}")
    if not CAT.connecteur_autorise(nom):   # garde-fou : seules les sources revendables sont servies
        raise PermissionError(f"{nom} : la licence de cette source ne permet pas la revente (voir sources-catalogue.json)")
    return CONNECTEURS[nom]

def _agence(s):
    """Nom à citer : l'organisme qui produit la donnée (ex. SCHL), même quand elle passe par StatCan."""
    return s.get("agence_origine") or _connecteur(s["connecteur"]).NOM

# ---------------- outils ----------------
def sources_disponibles() -> dict:
    """Connecteurs (agences statistiques) et fiches pays : qui publie quoi, avec quelle classification."""
    return {"connecteurs": {k: {"nom": m.NOM, "hote": m.HOTE} for k, m in CONNECTEURS.items()},
            "pays": {k: v for k, v in PAYS.items() if not k.startswith("_")}}

def marches_disponibles() -> dict:
    """Pour chaque marché : ses concepts, et les pays/géographies où chaque concept est branché."""
    out = {}
    for cid, c in CONF["concepts"].items():
        cov = [{"pays": s["pays"], "connecteur": s["connecteur"], "statut": s.get("statut"),
                "geo": s["geo"] if s["geo"] == "ISO2" else list(s["geo"])}
               for s in CONF["series"] if s["concept"] == cid]
        for m in c["marches"]:
            out.setdefault(m, []).append({"concept": cid, "libelle": c["libelle"], "couverture": cov})
    return out

def chercher_tableaux(mots: str, source: str = "statcan", max_resultats: int = 15) -> list:
    """Cherche un tableau par mots du titre dans une source (statcan, eurostat, banque_mondiale, census_us, comtrade = codes SH, ibge,
    eia = routes de l'API, bls = séries de prix connues, ember = jeux, appels_offres = avis CanadaBuys)."""
    return _connecteur(source).chercher(mots, max_resultats)

def metadonnees_tableau(ref: str, source: str = "statcan") -> dict:
    """Dimensions et membres d'un tableau, pour écrire une nouvelle série dans series.json."""
    return _connecteur(source).metadonnees(ref)

def serie(source: str, spec: dict, code_geo: str, n: int = 13) -> dict:
    """Série brute : spec = paramètres du connecteur (ex. {"pid":..,"coord_modele":..} ou {"dataset":..,"filtres":..})."""
    r = _connecteur(source).serie(spec, code_geo, n)
    return {**r, "variation_an_pct": _variation(r["points"])} if r else {"erreur": "aucune donnée pour ces paramètres"}

def indicateurs_marche(marche: str, geo: str = "CA", n: int = 13) -> list:
    """Séries officielles d'un marché (DME, SOL...) pour une géographie de n'importe quel pays
    (CA, CA-QC-MTL, FR, DE, US...). Prend la source nationale si elle existe, sinon le repli Banque mondiale."""
    out = []
    for cid, c in CONF["concepts"].items():
        if marche.upper() not in c["marches"]:
            continue
        for s in CONF["series"]:          # l'ordre du fichier = la priorité
            if s["concept"] != cid:
                continue
            code = _code_source(s, geo)
            if code is None:
                continue
            ligne = {"marche": marche.upper(), "geo": geo, "pays": _pays_de(geo), "id": cid,
                     "libelle": s.get("libelle_local", c["libelle"]), "unite": s["unite"], "connecteur": s["connecteur"],
                     "agence": _agence(s), "classification": c.get("classification")}
            try:
                r = _connecteur(s["connecteur"]).serie(s, code, n)
            except Exception as e:
                out.append({**ligne, "erreur": f"{type(e).__name__}: {e}"[:200]})
                continue
            if r:
                pts = r["points"]
                out.append({**ligne, "periode": pts[-1]["periode"], "valeur": pts[-1]["valeur"],
                            "var_12_mois_pct": _ecart(pts, s["unite"]), "var_unite": "pts" if s["unite"] == "%" else "%", "ref": r["ref"], "source": r["url"], "points": pts})
                break                     # concept servi : on ne prend pas le repli
    return out

def historique(concept: str, geo: str = "CA", n: int = 144) -> dict:
    """Historique long d'un concept (ex. seg_fabrication_cvac) pour une géo : sert au moteur de prévision."""
    for s in CONF["series"]:
        if s["concept"] != concept:
            continue
        code = _code_source(s, geo)
        if code is None:
            continue
        r = _connecteur(s["connecteur"]).serie(s, code, n)
        if r:
            return {"concept": concept, "geo": geo, "unite": s["unite"], "agence": _agence(s),
                    "source": r["url"], "ref": r["ref"], "points": r["points"]}
    return {"concept": concept, "geo": geo, "erreur": "aucune série pour ce concept et cette géo"}

# ---------------- segments au besoin (SCIAN > NAICS > NACE) ----------------
import unicodedata
CLASS = json.loads((ICI / "classifications.json").read_text(encoding="utf-8"))
_meta_sc = {}

def concordance(scian: str) -> dict:
    """Traduit un code SCIAN (Canada) en NAICS (États-Unis) et NACE (Europe), avec la qualité du lien."""
    scian = str(scian).strip()
    pref = max((p for p in CLASS["prefixes"] if scian.startswith(p)), key=len, default=None)
    if not pref:
        return {"scian": scian, "erreur": "préfixe SCIAN absent de classifications.json : ajoute-le"}
    e = CLASS["prefixes"][pref]
    if scian[:2] in ("41", "44", "45"):
        naics, q_us = e["naics"], "proche (commerce : codes différents au Canada et aux États-Unis)"
    else:
        naics, q_us = scian[:5], "exacte jusqu'à 5 chiffres"
    q_eu = e["qualite"] if len(scian) <= len(pref) else "large (le code européen regroupe plus d'activités)"
    return {"scian": scian, "naics": naics, "nace": e["nace"], "citi": e.get("citi"), "secteur": e["nom"], "prefixe_utilise": pref,
            "qualite_us": q_us, "qualite_europe": q_eu}

def _membre_scian(pid, pos, scian):
    if pid not in _meta_sc:
        o = CONNECTEURS["statcan"].appel(CONNECTEURS["statcan"].API + "getCubeMetadata", "POST", [{"productId": int(pid)}])[0]["object"]
        _meta_sc[pid] = {d["dimensionPositionId"]: d["member"] for d in o["dimension"]}
    membres = {str(m.get("classificationCode") or ""): m for m in _meta_sc[pid][pos]}
    for k in range(len(scian), 2, -1):          # code exact, sinon le parent le plus proche
        if scian[:k] in membres:
            m = membres[scian[:k]]
            return m["memberId"], scian[:k], m["memberNameFr"]
    return None

def _slug(t):
    t = unicodedata.normalize("NFKD", t).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "_", t).strip("_")[:40]

def ajouter_segment(marche: str, nom: str, scian: str, pays_europe: list = None, ecrire: bool = False) -> dict:
    """Ajoute un segment à un marché à partir de son code SCIAN : trouve tout seul le code NAICS et NACE,
    les séries StatCan (Canada et provinces) et Eurostat (pays européens), les teste, puis (si ecrire=True)
    les enregistre dans series.json et la fiche du marché. Sans ecrire, montre seulement ce qui serait ajouté."""
    marche, pays_europe = marche.upper(), pays_europe or ["FR", "DE"]
    cc = concordance(scian)
    if "erreur" in cc:
        return cc
    cid = "seg_" + _slug(nom)
    series, rapport = [], []
    secteur = "31" if scian[:2] in ("31", "32", "33") else scian[:2]
    for t in CLASS["statcan"].get(secteur, []):
        trouve = _membre_scian(t["pid"], t["pos_scian"], scian)
        if not trouve:
            rapport.append(f'StatCan {t["pid"]} : aucun membre pour {scian}'); continue
        mid, code, nom_sc = trouve
        spec = {"concept": cid, "pays": "CA", "connecteur": "statcan", "pid": t["pid"],
                "coord_modele": t["coord"].replace("{s}", str(mid)), "unite": t["unite"], "geo": {}, "statut": "testé"}
        for g, gid in t["geo"].items():
            if CONNECTEURS["statcan"].serie(spec, gid, 2):
                spec["geo"][g] = gid
        if spec["geo"]:
            series.append(spec)
        rapport.append(f'StatCan {t["pid"]} : « {nom_sc} » (SCIAN {code}) pour {", ".join(spec["geo"]) or "aucune géo"}')
    e = CLASS["eurostat"].get(cc["nace"][0])
    if e:
        nace = cc["nace"]
        while nace:
            spec = {"concept": cid, "pays": "UE", "connecteur": "eurostat", "dataset": e["dataset"],
                    "filtres": dict(e["filtres"], nace_r2=nace), "unite": e["unite"], "geo": {}, "statut": "testé"}
            for p in pays_europe:
                try:
                    if CONNECTEURS["eurostat"].serie(spec, p, 2):
                        spec["geo"][p] = p
                except Exception:
                    pass
            if spec["geo"]:
                series.append(spec)
                rapport.append(f'Eurostat {e["dataset"]} NACE {nace} : {", ".join(spec["geo"])}')
                break
            nace = nace[:-1] if len(nace) > 3 else (nace[:1] if len(nace) > 1 and nace[:1] != nace else "")
    us = {"42": ("mwts", cc["naics"][:4]), "44": ("marts", cc["naics"][:3]), "45": ("marts", cc["naics"][:3])}.get(cc["naics"][:2])
    if us:
        spec = {"concept": cid, "pays": "US", "connecteur": "census_us", "dataset": us[0], "unite": "M$US", "geo": {"US": "US"},
                "filtres": {"category_code": us[1], "data_type_code": "SM", "seasonally_adj": "no", "time_slot_id": "0"}, "statut": "testé"}
        try:
            ok = CONNECTEURS["census_us"].serie(spec, "US", 2)
        except Exception as ex:
            ok, rapport_us = None, str(ex)[:80]
        if ok:
            series.append(spec)
            rapport.append(f'US Census {us[0]} NAICS {us[1]} : US')
        else:
            rapport.append(f'US Census : pas de série pour NAICS {us[1]} ou clé absente')
    else:
        rapport.append(f'États-Unis : NAICS {cc["naics"]} enregistré ; l\'US Census ne publie pas de série mensuelle à ce niveau pour ce secteur')
    res = {"concept": cid, "concordance": cc, "series": len(series), "rapport": rapport}
    if ecrire and series:
        CONF["concepts"][cid] = {"libelle": nom, "marches": [marche],
                                 "classification": {k: cc[k] for k in ("scian", "naics", "nace")}}
        CONF["series"] = [s for s in CONF["series"] if s["concept"] != cid]
        i = next((k for k, s in enumerate(CONF["series"]) if s["connecteur"] == "banque_mondiale"), len(CONF["series"]))
        CONF["series"][i:i] = series
        geos = CONF["export"].setdefault(marche, [])
        for s in series:
            geos += [g for g in s["geo"] if g not in geos]
        (ICI / "series.json").write_text(json.dumps(CONF, ensure_ascii=False, indent=1), encoding="utf-8")
        for p in ICI.parent.iterdir():
            mj = p / "marche.json"
            if mj.exists() and json.loads(mj.read_text())["code"] == marche and (p / "fiche-marche.json").exists():
                f = json.loads((p / "fiche-marche.json").read_text(encoding="utf-8"))
                f.setdefault("segments_classes", {})[cid] = {"nom": nom, **{k: cc[k] for k in ("scian", "naics", "nace")},
                                                            "qualite_europe": cc["qualite_europe"]}
                (p / "fiche-marche.json").write_text(json.dumps(f, ensure_ascii=False, indent=1), encoding="utf-8")
        res["ecrit"] = True
    return res

# ---------------- questions en langage naturel ----------------
TYPES_DONNEES = ("marche", "indicateurs", "segments", "acteurs", "signaux", "historique", "statcan", "formation", "pistes", "fiche-marche", "prevision")

def lire_donnees(marche: str, type_donnees: str = "indicateurs", filtre: str = "") -> list:
    """Lit les données de l'app pour un marché (DME, SOL, PAP...) : marche, indicateurs, segments, acteurs,
    signaux, historique, statcan (séries officielles, sans l'historique détaillé), formation, pistes, fiche-marche ou prevision (moteur de prévision).
    filtre : mot à chercher dans les lignes (ex. « Québec », « fort », « Domtar »). Sert à répondre aux questions en langage naturel."""
    if type_donnees not in TYPES_DONNEES:
        raise ValueError("type_donnees parmi : " + ", ".join(TYPES_DONNEES))
    for p in ICI.parent.iterdir():
        mj = p / "marche.json"
        if mj.exists() and json.loads(mj.read_text())["code"] == marche.upper():
            nom = "marche.json" if type_donnees == "marche" else type_donnees + ".json"
            f = p / nom
            if not f.exists():
                return []
            d = json.loads(f.read_text(encoding="utf-8"))
            lignes = d if isinstance(d, list) else [d]
            if type_donnees == "statcan":
                lignes = [{k: v for k, v in r.items() if k != "points"} for r in lignes]
            if filtre:
                lignes = [r for r in lignes if filtre.lower() in json.dumps(r, ensure_ascii=False).lower()]
            return lignes[:60]
    raise ValueError(f"marché inconnu : {marche}")

def commerce_mondial(sh: str, pays: str, flux: str = "X", annee: int = None, n: int = 10) -> dict:
    """Commerce international d'un produit (code SH, ex. 4703 pâte kraft, 8544 câbles, 854143 modules solaires)
    pour n'importe quel pays (ISO2 : BR, CN, IN, CL, ID...) : total et principaux partenaires.
    flux X = à qui le pays vend, M = de qui il achète. Source ONU Comtrade, valeurs en $US. Sert au développement de marché."""
    return CONNECTEURS["comtrade"].partenaires(str(sh), pays, flux.upper(), annee, n)

def appels_offres(mots: str, source: str = "canadabuys", n: int = 20) -> list:
    """Appels d'offres publics récents qui contiennent un des mots (séparés par des virgules, ex. « thermopompe, heat pump »).
    source = canadabuys (fédéral) ou seao (Québec). Sert aux pistes d'action : qui achète quoi, où et pour quand."""
    return _connecteur("appels_offres").avis(mots, source, n)

def catalogue_sources(marche: str = "", segment: str = "", revente: str = "") -> list:
    """Veille mondiale des bases gratuites : licence, droit de revente, API, fraîcheur et état (branchée, candidate, interdite).
    Filtre par marché (CVC, DME, SOL, PAP, CDD), par segment (ex. ENR.DME.*.TRF) ou par droit de revente (oui, non, a_confirmer)."""
    return CAT.catalogue_sources(marche, segment, revente)

def couverture_segments(marche: str = "") -> list:
    """Pour chaque segment de l'app : codes SH, séries de prix, sources revendables branchées, candidates, et trou qui reste."""
    return CAT.couverture_segments(marche)

def brancher_segment(segment: str, ecrire: bool = False) -> dict:
    """Branche toutes les sources revendables d'un segment qui ont un connecteur générique (commerce mondial par code SH,
    prix BLS). Sans ecrire, montre seulement ce qui serait ajouté. Les sources non revendables ne sont jamais branchées."""
    r = CAT.brancher_segment(segment, ecrire)
    if r.get("ecrit"):
        CONF.update(json.loads((ICI / "series.json").read_text(encoding="utf-8")))
    return r

def veille_sources(ecrire: bool = False) -> dict:
    """La veille : pages de licence qui ont changé, licences à revérifier, et nouveaux jeux ouverts trouvés pour les segments
    (Gouvernement ouvert Canada, Données Québec), classés selon que leur licence permet la revente ou non."""
    return CAT.veille(ecrire)

def questions_types() -> list:
    """Exemples de questions auxquelles l'app sait répondre, avec les outils à utiliser."""
    return [
     {"question": "Quels sont les signaux forts de la semaine en pâtes et papier ?", "outils": "lire_donnees(PAP, signaux, fort)"},
     {"question": "Où la demande de matériel électrique accélère-t-elle le plus ?", "outils": "lire_donnees(DME, statcan) puis comparer var_12_mois_pct par geo"},
     {"question": "Compare la production de papier du Canada et de la Finlande.", "outils": "indicateurs_marche(PAP, CA) et indicateurs_marche(PAP, FI)"},
     {"question": "Qui sont les principaux joueurs au Québec et qu'ont-ils fait récemment ?", "outils": "lire_donnees(<marché>, acteurs, Québec)"},
     {"question": "Quelles pistes d'action ont la priorité haute ?", "outils": "lire_donnees(<marché>, pistes) puis priorite = 1"},
     {"question": "Explique-moi ce marché comme à un nouvel employé.", "outils": "lire_donnees(<marché>, formation)"},
     {"question": "Quel est le code NAICS et NACE des boîtes en carton ondulé ?", "outils": "concordance(322211)"},
     {"question": "Ajoute le segment « papiers tissu » au marché PAP.", "outils": "ajouter_segment(PAP, Papiers tissu, 322291, ecrire=True)"},
     {"question": "À qui le Brésil vend-il sa pâte kraft ?", "outils": "commerce_mondial(4703, BR, X)"},
     {"question": "Compare la production de papier du Brésil et du Canada.", "outils": "indicateurs_marche(PAP, BR) et indicateurs_marche(PAP, CA)"},
     {"question": "Qu'est-ce qui a changé depuis la dernière mise à jour ?", "outils": "lire_donnees(<marché>, historique)"},
     {"question": "Quel indicateur suivre pour savoir si la piste X se confirme ?", "outils": "lire_donnees(<marché>, pistes, X) champ suivi, puis indicateurs_marche"},
     {"question": "Quels appels d'offres pour des thermopompes sont ouverts au Québec ?", "outils": "appels_offres(thermopompe, seao)"},
     {"question": "Quelles bases gratuites couvrent les transformateurs, et peut-on les revendre ?", "outils": "catalogue_sources(segment=ENR.DME.*.TRF)"},
     {"question": "Quels segments n'ont encore aucune source publique ?", "outils": "couverture_segments() puis champ trou"},
     {"question": "Y a-t-il de nouvelles bases ou des licences qui ont changé ?", "outils": "veille_sources()"}]

OUTILS = (sources_disponibles, marches_disponibles, chercher_tableaux, metadonnees_tableau, serie, indicateurs_marche, concordance, ajouter_segment, lire_donnees, commerce_mondial, historique,
          appels_offres, catalogue_sources, couverture_segments, brancher_segment, veille_sources, questions_types)

def _serveur():
    try:
        from mcp.server.mcpserver import MCPServer as S   # SDK mcp 2.x
    except ImportError:
        from mcp.server.fastmcp import FastMCP as S       # SDK mcp 1.x
    app = S("market-intel-data", instructions=(
        "Données officielles (Statistique Canada, SCHL, Eurostat, US Census, EIA, BLS, Ember, IBGE Brésil, ONU Comtrade, Banque mondiale) "
        "et appels d'offres publics (CanadaBuys, SEAO) pour l'app market intel. Seules les sources dont la licence permet la revente sont servies. "
        "Commence par sources_disponibles ou marches_disponibles, puis indicateurs_marche(marche, geo). "
        "Pour répondre à une question en langage naturel sur un marché, lis les données avec lire_donnees "
        "et cite toujours la source (URL) de chaque chiffre. Les pistes sont des analyses à valider, pas des faits."))
    for f in OUTILS:
        app.tool()(f)
    return app

def _export(dossier, seulement=None):
    racine = Path(dossier)
    for m, geos in CONF["export"].items():
        if m.startswith("_") or (seulement and m != seulement):
            continue
        lignes = [r for g in geos for r in indicateurs_marche(m, g)]
        ok = [r for r in lignes if "erreur" not in r]
        for r in lignes:
            if "erreur" in r:
                print("  ignoré", m, r["id"], r["geo"], "->", r["erreur"][:90])
        cible = next((p for p in racine.iterdir() if (p / "marche.json").exists()
                      and json.loads((p / "marche.json").read_text())["code"] == m), None)
        if cible:
            (cible / "statcan.json").write_text(json.dumps(ok, ensure_ascii=False, indent=1), encoding="utf-8")
            print(m, "->", cible.name + "/statcan.json", len(ok), "séries")

if __name__ == "__main__":
    if "--test" in sys.argv:
        print(list(sources_disponibles()["connecteurs"]))
        for geo in ("CA-QC-MTL", "FR", "US"):
            for r in indicateurs_marche("DME" if geo != "FR" else "SOL", geo):
                print(" ", r["geo"], r["id"], r.get("periode"), r.get("valeur"), r["unite"], r.get("var_12_mois_pct"), r.get("erreur", "")[:70])
    elif "--segment" in sys.argv:   # python server.py --segment PAP "Boîtes en carton ondulé" 322211 [ecrire]
        i = sys.argv.index("--segment")
        print(json.dumps(ajouter_segment(sys.argv[i+1], sys.argv[i+2], sys.argv[i+3], ecrire="ecrire" in sys.argv), ensure_ascii=False, indent=1))
    elif "--export" in sys.argv:
        i = sys.argv.index("--export")   # python server.py --export . [MARCHÉ]
        _export(sys.argv[i + 1], sys.argv[i + 2] if len(sys.argv) > i + 2 else None)
    else:
        _serveur().run()
