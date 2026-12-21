"""Nouveau marché demandé par un client : du formulaire de l'app au dossier du marché.

  1. Le client remplit « Demander un marché » dans l'app. Elle produit un texte avec un code SIGMA-MARCHE.
  2. python server.py --demande demande.txt            montre ce qui serait créé (rien n'est écrit)
  3. python server.py --demande demande.txt BOI ecrire crée le marché BOI, une fois approuvé par JAY

La demande vient de l'extérieur : tout y est vérifié (codes, longueurs, géographies) avant de servir.
Le marché naît « en préparation » : chiffres officiels seulement. Acteurs, signaux et pistes sont recherchés ensuite.
"""
import copy, datetime, json, re, shutil, unicodedata
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ICI = Path(__file__).resolve().parent
RACINE = ICI.parent
CATALOGUE = ICI / "scian-catalogue.json"
PREPARATION = "en préparation"
GEOS = ("CA", "CA-QC", "CA-ON", "CA-BC", "CA-AB", "CA-NB", "CA-MB", "CA-SK", "CA-NS", "US", "FR", "DE", "ES", "FI", "SE")
EUROPE = ("FR", "DE", "ES", "FI", "SE")
MAX_SEGMENTS, MAX_CLIENTS = 12, 8
SEUIL = 3                      # % sur un an : au-delà, « En hausse » ; en deçà de -3, « En baisse »
MOIS = ["janv.", "févr.", "mars", "avr.", "mai", "juin", "juil.", "août", "sept.", "oct.", "nov.", "déc."]
MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


def _plat(t):
    return unicodedata.normalize("NFKD", str(t or "").replace("œ", "oe")).encode("ascii", "ignore").decode().lower()


def _propre(t, maxi):
    """Texte venu d'un client : une seule ligne, sans balises ni caractères de contrôle."""
    return re.sub(r"\s+", " ", re.sub(r"[<>\x00-\x1f\x7f]", " ", str(t or ""))).strip()[:maxi]


def _lire(p, defaut=None):
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else defaut


def _ecrire(p, d):
    p.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")


# ---------------- catalogue des codes SCIAN (recherche par mots) ----------------
def construire_catalogue(S):
    """Réunit les codes SCIAN des tables StatCan de l'app, avec noms officiels FR et EN, NAICS, NACE et chiffres disponibles."""
    noms, tables, sc = {}, {}, S.CONNECTEURS["statcan"]
    for t in {t["pid"]: t for v in S.CLASS["statcan"].values() if isinstance(v, list) for t in v if "CA" in t["geo"]}.values():
        S._membre_scian(t["pid"], t["pos_scian"], "11")            # charge les membres de la table
        membres = [m for m in S._meta_sc[t["pid"]][t["pos_scian"]] if re.search(r"(^|,)\d{2,6}(,|$)", str(m.get("classificationCode") or ""))
                   or m.get("classificationCode") in t.get("alias", {}).values()]
        # seuls les codes encore publiés pour le Canada comptent : les tables gardent d'anciens codes (SCIAN 2017)
        vivants = set()
        for i in range(0, len(membres), 100):
            lot = {t["coord"].replace("{g}", str(t["geo"]["CA"])).replace("{s}", str(m["memberId"])): m["memberId"] for m in membres[i:i + 100]}
            for r in sc.appel(sc.API + "getDataFromCubePidCoordAndLatestNPeriods", "POST",
                              [{"productId": t["pid"], "coordinate": k, "latestN": 1} for k in lot]):
                pts = r["object"].get("vectorDataPoint") if r.get("status") == "SUCCESS" else None
                if pts and S.recente(pts[-1]["refPer"][:7]):
                    vivants.add(lot.get(r["object"]["coordinate"]))
        for m in membres:
            if m["memberId"] in vivants:
                inverse = {v: k for k, v in t.get("alias", {}).items()}
                for c in inverse.get(m["classificationCode"], m["classificationCode"]).split(","):
                    if re.fullmatch(r"\d{2,6}", c.strip()) and c.strip() != "00":
                        noms.setdefault(c.strip(), (m["memberNameFr"].strip(), m["memberNameEn"].strip()))
                        tables.setdefault(t["pid"], set()).add(c.strip())
    codes = []
    for c in sorted(noms):
        cc = S.concordance(c)
        if "erreur" in cc:
            continue
        chiffres = []
        for t in S._secteur_statcan(c):
            if t["pid"] not in tables:       # table provinciale : la nationale fait foi
                continue
            code = next((c[:k] for k in range(len(c), t.get("min_chiffres", 3) - 1, -1) if c[:k] in tables[t["pid"]]), None)
            if code:
                chiffres.append([t["mesure"], code, int(len(t["geo"]) > 1 or t["pid"] == 16100047)])
        syn = " ".join(v for k, v in S.CLASS["synonymes"].items() if not k.startswith("_") and c.startswith(k))
        codes.append({"c": c, "fr": noms[c][0], "en": noms[c][1], "us": cc["naics"], "eu": cc["nace"], "v": chiffres,
                      "ue": int(cc["nace"][0] in S.CLASS["eurostat"]), "k": syn})
    CATALOGUE.write_text(json.dumps({"source": "Statistique Canada, tableaux " + ", ".join(str(p) for p in tables),
                                     "maj": datetime.date.today().isoformat(), "codes": codes},
                                    ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    return len(codes)


def _mots(t):
    return [x[:-1] if len(x) > 3 and x[-1] in "sx" else x for x in re.findall(r"[a-z0-9]+", _plat(t))]


def chercher_scian(mots, n=12):
    """Même classement que le formulaire de l'app : mot entier du nom officiel, puis synonyme, puis début de mot ; code court avant long."""
    w = [x for x in _mots(mots) if len(x) > 1]
    out = []
    for r in _lire(CATALOGUE, {"codes": []})["codes"]:
        nom, syn = _mots(r["fr"] + " " + r["en"]), _mots(r["k"])
        rang = (0 if len(w) == 1 and r["c"].startswith(w[0]) else 1 if all(x in nom for x in w) else 2 if all(x in nom + syn for x in w)
                else 3 if all(any(y.startswith(x) for y in nom + syn) for x in w) else None)
        if w and rang is not None:
            out.append((rang, len(r["c"]), r["c"], r))
    return [{"scian": r["c"], "nom": r["fr"], "name": r["en"], "naics": r["us"], "nace": r["eu"],
             "chiffres": [x[0] + ("" if x[1] == r["c"] else f" (SCIAN {x[1]}, plus large)") for x in r["v"]]}
            for *_, r in sorted(out, key=lambda x: x[:3])[:n]]


# ---------------- lecture et vérification d'une demande ----------------
def lire_demande(texte):
    """Trouve le code SIGMA-MARCHE dans un courriel collé et le vérifie. Les retours de ligne ajoutés par le courriel sont tolérés."""
    i = texte.find("SIGMA-MARCHE:")
    if i < 0:
        return {"erreur": "aucun code SIGMA-MARCHE dans ce texte"}
    brut = re.sub(r"[\r\n]+>?[ \t]*", " ", texte[i + len("SIGMA-MARCHE:"):]).replace("\u00a0", " ").strip()
    try:
        d, _ = json.JSONDecoder().raw_decode(brut)
        segs = [{"nom": s[0], "scian": s[1]} for s in d["segments"]]
    except (ValueError, KeyError, IndexError, TypeError):
        return {"erreur": "code SIGMA-MARCHE incomplet ou abîmé : demander au client de le recopier"}
    return verifier({"nom": d.get("marche"), "segments": segs, "geos": d.get("geos"), "clients": d.get("clients"), "note": d.get("note")})


def verifier(d):
    nom = _propre(d.get("nom"), 60)
    if len(_plat(nom)) < 3:
        return {"erreur": "nom de marché manquant ou trop court"}
    segs, vus = [], set()
    if not isinstance(d.get("segments") or [], list):
        return {"erreur": "segments : une liste est attendue"}
    for s in d.get("segments") or []:
        if not isinstance(s, dict):
            return {"erreur": "chaque segment doit avoir un nom et un code SCIAN"}
        n, c = _propre(s.get("nom"), 180), str(s.get("scian") or "").strip()
        if c and not re.fullmatch(r"\d{2,6}", c):
            return {"erreur": f"code SCIAN invalide pour « {n} » : {_propre(c, 20)}"}
        sh = [str(x) for x in s.get("sh") or []]
        if any(not re.fullmatch(r"\d{4}|\d{6}", x) for x in sh):
            return {"erreur": f"code SH invalide pour « {n} » (4 ou 6 chiffres)"}
        if n and _plat(n) not in vus:
            vus.add(_plat(n))
            segs.append({"nom": n, "scian": c, "sh": sh})
    if not segs:
        return {"erreur": "aucun segment"}
    if len(segs) > MAX_SEGMENTS:
        return {"erreur": f"{len(segs)} segments : {MAX_SEGMENTS} au plus par marché"}
    demandees = [g for g in d.get("geos") or [] if isinstance(g, str)]
    out = {"nom": nom, "segments": segs, "geos": ["CA"] + [g for g in GEOS if g in demandees and g != "CA"],
           "clients": [c for c in (_propre(x, 40) for x in (d.get("clients") or [])[:MAX_CLIENTS]) if c]}
    if d.get("note"):
        out["note"] = _propre(d["note"], 300)
    return out


# ---------------- création ----------------
def _sigle(nom, pris, n=3):
    """Code de n lettres tiré du nom, unique : « Bois d'œuvre » -> BOI, sinon une autre combinaison de ses lettres."""
    mots = [m for m in re.findall(r"[a-z0-9]+", _plat(nom)) if m not in ("de", "du", "des", "la", "le", "les", "et", "en", "d", "l", "au", "aux", "of", "and", "the")]
    lettres = "".join(mots) or "segment"
    essais = ["".join(m[0] for m in mots)[:n] if len(mots) >= n else "", lettres[:n]]
    essais += [lettres[0] + lettres[i] + lettres[j] for i in range(1, len(lettres)) for j in range(i + 1, len(lettres))]
    essais += [f"{lettres[0]}{i:02d}" for i in range(1, 100)]
    return next(e.upper() for e in essais if len(e) == n and e.upper() not in pris and (n != 3 or e[0].isalpha()))


def _marches():
    return {m["code"]: (p.parent, m) for p in sorted(RACINE.glob("*/marche.json")) for m in [_lire(p)]}


def _secteur(S, scian):
    t = S.CLASS["secteurs"]
    p = max((k for k in t if not k.startswith("_") and scian.startswith(k)), key=len, default=None)
    return t[p] if p else ["AUT", "Autres secteurs", "Other sectors"]


def creer(S, demande, ecrire=False):
    d = verifier(demande)
    if "erreur" in d:
        return d
    existants = _marches()
    for c, (_, m) in existants.items():
        if _plat(m["nom"]) == _plat(d["nom"]):
            return {"erreur": f"le marché « {m['nom']} » existe déjà ({c}) : utiliser ajouter_segment"}
    code = str(demande.get("code") or "").strip().upper() or _sigle(d["nom"], set(existants) | set(S.CONF["export"]))
    if not re.fullmatch(r"[A-Z][A-Z0-9]{2}", code):
        return {"erreur": f"code de marché invalide : {_propre(code, 12)} (3 lettres, ex. BOI)"}
    if code in existants or code in S.CONF["export"]:
        return {"erreur": f"le code {code} est déjà pris"}
    dossier = RACINE / (re.sub(r"[^a-z0-9]+", "-", _plat(d["nom"])).strip("-")[:50].strip("-") + "-canada")
    if dossier.exists():
        return {"erreur": f"le dossier {dossier.name} existe déjà"}
    codes = [s["scian"] for s in d["segments"] if s["scian"]]
    if not codes:
        return {"erreur": "aucun segment n'a de code SCIAN : en trouver au moins un avec chercher_scian"}
    europe = [g for g in d["geos"] if g in EUROPE]
    with ThreadPoolExecutor(4) as ex:
        prep = list(ex.map(lambda s: S._preparer_segment(code, s["nom"], s["scian"], europe) if s["scian"] else None, d["segments"]))
    conf, pris, lignes = copy.deepcopy(S.CONF), set(), []
    for s, p in zip(d["segments"], prep):
        sig = _sigle(s["nom"], pris)
        pris.add(sig)
        l = {"sigle": sig, "nom": s["nom"], "scian": s["scian"] or None}
        if p and "erreur" not in p:
            if set(p["concepts"]) & {c for x in lignes for c in x["concepts"]}:
                return {"erreur": f"« {s['nom']} » a le même identifiant qu'un autre segment : changer son nom"}
            S._enregistrer_segment(conf, code, p)
            l.update({k: p["concordance"][k] for k in ("naics", "nace", "citi", "qualite_europe")},
                     concepts=list(p["concepts"]), series=len(p["series"]), rapport=p["rapport"])
        else:
            l.update(concepts=[], series=0, rapport=["code SCIAN à trouver : segment noté dans la fiche, sans chiffres" if not p else p["erreur"]])
        for sh in s["sh"]:
            l["concepts"].append(_commerce(conf, code, s["nom"], sh))
            l["series"] += 1
            l["sh"] = s["sh"]
        lignes.append(l)
    if not any(l["series"] for l in lignes):
        return {"erreur": "aucune série officielle trouvée pour ces segments", "segments": lignes}
    conf["export"][code] = d["geos"]
    sect = _secteur(S, codes[0])
    res = {"code": code, "nom": d["nom"], "dossier": dossier.name, "secteur": sect[:2], "geos": d["geos"], "segments": lignes}
    if d.get("note"):
        res["note_du_client"] = d["note"]
    if not ecrire:
        return {**res, "ecrit": False, "a_faire": "montrer à JAY, puis relancer avec ecrire"}

    # Écriture : si la collecte échoue, le dossier est retiré et series.json n'a pas bougé
    avant = copy.deepcopy(S.CONF)
    dossier.mkdir()
    try:
        S.CONF.clear(); S.CONF.update(conf)
        cat = {r["c"]: r for r in _lire(CATALOGUE, {"codes": []})["codes"]}
        noms_en = {s["nom"]: cat[s["scian"]]["en"] for s in d["segments"] if s["scian"] in cat and cat[s["scian"]]["fr"] == s["nom"]}
        clients = {}
        for c in d["clients"]:
            clients[_sigle(c, set(clients) | pris)] = c
        _ecrire(dossier / "marche.json", {"code": code, "secteur": sect[0], "secteur_nom": sect[1], "nom": d["nom"],
                "titre": d["nom"] + " au Canada", "geo": "CA", "resume": "", "statut": PREPARATION,
                "cree_le": datetime.date.today().isoformat(), "confiance_titre": "", "confiance_note": "",
                "traductions": {**noms_en, sect[1]: sect[2], d["nom"] + " au Canada": d["nom"] + " in Canada"}})
        _ecrire(dossier / "fiche-marche.json", {
            "secteur": {"code": sect[0], "nom": sect[1]},
            "marche": {"code": code, "nom": d["nom"], "codes": {"CA": "SCIAN " + ", ".join(codes)}},
            "geo": {"pays": sorted({g[:2] for g in d["geos"]}), "regions": [g for g in d["geos"] if "-" in g], "villes": []},
            "verticaux": clients, "segments": {l["sigle"]: l["nom"] for l in lignes},
            "sources": {"indicateurs": ["statcan.gc.ca"], "actualite": []}, "mots_cles": [d["nom"]] + [l["nom"] for l in lignes],
            "signal_fort": ["fusion-acquisition", "variation de plus de 5 % d'une série officielle", "changement de politique majeur"],
            "frequence": "à la demande",
            "segments_classes": {l["concepts"][0]: {"nom": l["nom"], **{k: l[k] for k in ("scian", "naics", "nace", "qualite_europe")}}
                                 for l in lignes if l.get("naics") and l["concepts"]},
            "segments_porteurs": {"_lisez_moi": "Créé par creer_marche : verdicts à écrire après la recherche. Séries : concepts de series.json.",
                                  **{l["sigle"]: {"nom": l["nom"], "verdict": "À évaluer", "pourquoi": "Chiffres officiels seulement pour l'instant.",
                                                  "classes": {**{k: l.get(k) for k in ("scian", "naics", "nace")}, **({"sh": l["sh"][0]} if l.get("sh") else {})},
                                                  "series": [c for c in l["concepts"] if not c.endswith("_europe")], "a_suivre": "À définir"}
                                     for l in lignes if l["concepts"]}}})
        for t in ("confiance", "segments", "acteurs", "signaux", "historique", "pistes", "indicateurs"):
            _ecrire(dossier / f"{t}.json", [])
        _ecrire(dossier / "formation.json", _formation(d["nom"], code, lignes))
        # Comtrade limite le débit : une géo à la fois dès qu'il y a un code SH
        with ThreadPoolExecutor(1 if any(l.get("sh") for l in lignes) else 4) as ex:
            series = [r for x in ex.map(lambda g: S.indicateurs_marche(code, g), d["geos"]) for r in x]
        ok = [r for r in series if "erreur" not in r]
        if not ok:
            raise RuntimeError("les sources officielles n'ont rien répondu")
        _ecrire(dossier / "statcan.json", ok)
        remplir(dossier)
        # contexte macro (Banque mondiale, parfois très lente) : branché ici, collecté à la prochaine mise à jour
        if "croissance_pib" in S.CONF["concepts"]:
            S.CONF["concepts"]["croissance_pib"]["marches"].append(code)
        _ecrire(ICI / "series.json", S.CONF)
    except BaseException as e:
        S.CONF.clear(); S.CONF.update(avant)
        shutil.rmtree(dossier)
        if isinstance(e, Exception):
            return {"erreur": f"création annulée, rien n'a été gardé : {type(e).__name__}: {e}"[:300]}
        raise
    return {**res, "ecrit": True, "series_collectees": len(ok),
            "series_en_erreur": [f'{r["id"]} {r["geo"]} : {r["erreur"]}' for r in series if "erreur" in r],
            "a_faire": "lancer agent/assembler.py, puis rechercher acteurs, signaux et pistes (agent/procedure-maj-hebdo.md, « Ajouter un nouveau marché »)"}


def _commerce(conf, marche, nom, sh):
    """Importations d'un code SH : réutilise la série si un autre marché la suit déjà, sinon la crée."""
    for s in conf["series"]:
        if s["connecteur"] == "comtrade" and s.get("sh") == sh and s.get("flux") == "M" and s["geo"] == "ISO2":
            m = conf["concepts"][s["concept"]]["marches"]
            if marche not in m:
                m.append(marche)
            return s["concept"]
    cid = f"importations_sh{sh}"
    conf["concepts"][cid] = {"libelle": f"Importations, {nom[0].lower() + nom[1:]} (SH {sh})", "marches": [marche], "classification": {"sh": sh}}
    i = next((k for k, s in enumerate(conf["series"]) if s["connecteur"] == "banque_mondiale"), len(conf["series"]))
    conf["series"].insert(i, {"concept": cid, "pays": "*", "connecteur": "comtrade", "sh": sh, "flux": "M", "unite": "$US", "geo": "ISO2", "statut": "à tester"})
    return cid


# ---------------- contenu tiré des chiffres officiels ----------------
def _fr(x, d=1):
    return f"{x:,.{d}f}".replace(",", "\u00a0").replace(".", ",")


def _montant(v, u):
    """(valeur, unité FR, unité EN) lisible : 10363221 k$ -> 10,4 G$."""
    if u in ("k$", "M$", "$US"):
        x, us = v * {"k$": 1e3, "M$": 1e6, "$US": 1}[u], " US" if u == "$US" else ""
        return (round(x / 1e9, 1), "G$" + us, "B$" + us) if abs(x) >= 1e9 else (round(x / 1e6, 1), "M$" + us, "M$" + us)
    return v, u, {"personnes": "people", "indice": "index"}.get(u, u)


def _periode(p, en=False):
    m = re.fullmatch(r"(\d{4})-(\d{2})", str(p))
    return f"{(MONTHS if en else MOIS)[int(m[2]) - 1]} {m[1]}" if m else str(p)


def remplir(dossier):
    """Écrit segments, cartes, historique et résumé à partir de statcan.json, tant que le marché est « en préparation ».
    Dès que JAY retire ce statut, ces fichiers appartiennent à la recherche et ne sont plus touchés ici."""
    dossier = Path(dossier)
    m = _lire(dossier / "marche.json")
    if m.get("statut") != PREPARATION:
        return False
    fiche, stats = _lire(dossier / "fiche-marche.json"), _lire(dossier / "statcan.json", [])
    base, auj, trad = f'{m["secteur"]}.{m["code"]}', datetime.date.today().isoformat(), m.setdefault("traductions", {})
    # les phrases chiffrées d'une collecte précédente ne servent plus
    for k in m.pop("traductions_chiffrees", []):
        trad.pop(k, None)
    chiffrees = {}
    segs, cartes = [], []
    for sig, v in fiche["segments_porteurs"].items():
        if sig.startswith("_"):
            continue
        rs = [r for c in v["series"] for r in stats if r["id"] == c and r["geo"] == "CA" and r.get("var_12_mois_pct") is not None]
        if not rs:
            continue
        r = next((r for r in rs if "(plus large" not in r["libelle"]), rs[0])   # le code exact d'abord
        x, val = r["var_12_mois_pct"], _montant(r["valeur"], r["unite"])
        nom_en = trad.get(v["nom"], v["nom"])
        mesure = r["libelle"][len(v["nom"]) + 3:] if r["libelle"].startswith(v["nom"] + " : ") else ("Importations" if r["id"].startswith("importations_") else "Ventes")
        mesure_en = mesure.replace("PIB réel", "Real GDP").replace("Emploi", "Employment").replace("Importations", "Imports").replace("Ventes", "Sales").replace("plus large : SCIAN", "broader: NAICS")
        if mesure.startswith("PIB réel"):     # publié au taux annuel : à ne pas comparer à des ventes d'un mois
            mesure, mesure_en = mesure + " au taux annuel, en dollars de 2017", mesure_en + " at annual rate, in 2017 dollars"
        s = f"{x:+.1f}"
        det = f'{mesure}, Canada : {_fr(val[0], 0 if val[0] == int(val[0]) else 1)} {val[1]}, {s.replace(".", ",")} % sur un an ({_periode(r["periode"])}). Source : {r["agence"]}.'
        chiffrees[det] = f'{mesure_en}, Canada: {val[0]:,} {val[2]}, {s}% year over year ({_periode(r["periode"], True)}). Source: {r["agence"].replace("Statistique Canada", "Statistics Canada")}.'
        segs.append({"segment": v["nom"], "tendance": "En hausse" if x > SEUIL else "En baisse" if x < -SEUIL else "Stable", "detail": det,
                     "source": r["source"], "code": f"{base}.*.{sig}", "geo": "CA", "marche": m["code"], "niveau": "segment"})
        cartes.append((r["unite"] in ("k$", "M$"), r["valeur"] * (1000 / 12 if r["unite"] == "M$" else 1), {
            "id": r["id"], "indicateur": f'{v["nom"]} : {mesure[0].lower() + mesure[1:] if not mesure.startswith("PIB") else mesure}', "valeur": val[0], "unite": val[1],
            "variation": x, "comparaison": "sur un an", "periode": _periode(r["periode"]), "source": r["source"], "carte": None,
            "libelle": f'{v["nom"]} · {_periode(r["periode"])}', "unite_aff": val[1], "fmt": ",.1f" if val[0] != int(val[0]) else ",d", "unite_var": " %",
            "note": mesure + ", sur un an", "marche": m["code"], "code": f"{base}.*.{sig}", "geo": "CA", "nature": "mesure"}))
        chiffrees[f'{v["nom"]} · {_periode(r["periode"])}'] = f'{nom_en} · {_periode(r["periode"], True)}'
        chiffrees[mesure + ", sur un an"] = mesure_en + ", year over year"
    cartes = [c for *_, c in sorted(cartes, key=lambda c: (not c[0], -c[1]))]
    for i, c in enumerate(cartes[:4]):
        c["carte"] = i + 1
    hist = _lire(dossier / "historique.json", [])
    connus = {(h["id"], h["periode"], h["valeur"]) for h in hist}
    hist += [{"date_maj": auj, **{k: c[k] for k in ("id", "valeur", "variation", "periode", "source", "marche")}} for c in cartes
             if (c["id"], c["periode"], c["valeur"]) not in connus]
    n = {t: sum(s["tendance"] == t for s in segs) for t in ("En hausse", "Stable", "En baisse")}
    m["resume"] = (f'Marché en préparation. {len(segs)} segment{"s" if len(segs) > 1 else ""} mesuré{"s" if len(segs) > 1 else ""} par des chiffres officiels : '
                   f'{n["En hausse"]} en hausse, {n["Stable"]} stable{"s" if n["Stable"] > 1 else ""}, {n["En baisse"]} en baisse sur un an. '
                   "Les acteurs, les signaux et les pistes d'action seront ajoutés après recherche.")
    chiffrees[m["resume"]] = (f'Market in preparation. {len(segs)} segment{"s" if len(segs) > 1 else ""} measured with official figures: '
                              f'{n["En hausse"]} rising, {n["Stable"]} stable, {n["En baisse"]} falling year over year. '
                              "Players, signals and action items will be added after research.")
    chiffrees = {k: v for k, v in chiffrees.items() if k not in trad}
    trad.update(chiffrees)
    m["traductions_chiffrees"] = list(chiffrees)
    _ecrire(dossier / "segments.json", segs)
    _ecrire(dossier / "indicateurs.json", cartes)
    _ecrire(dossier / "historique.json", hist)
    _ecrire(dossier / "marche.json", m)
    return True


def _formation(nom, code, lignes):
    s0 = next(l for l in lignes if l["scian"])
    choix = sorted({s0["scian"], *[c for c in ("4161", "722", "236") if c != s0["scian"]][:2]})
    return [{"type": "module", "ordre": 1, "titre": "Ce que couvre ce marché", "duree_min": 3, "section": "intro", "marche": code,
             "contenu": f"{nom} se découpe en {len(lignes)} segment{'s' if len(lignes) > 1 else ''} : " + " ; ".join(
                 l["nom"] + (f' (SCIAN {l["scian"]}, NAICS {l["naics"]}, NACE {l["nace"]})' if l.get("naics") else " (code à trouver)") for l in lignes) + ".",
             "a_retenir": "Chaque segment est relié à un code d'industrie officiel : c'est ce qui permet de comparer le Canada, les États-Unis et l'Europe."},
            {"type": "module", "ordre": 2, "titre": "Lire les chiffres officiels", "duree_min": 3, "section": "kpis", "marche": code,
             "contenu": "Pour la fabrication et le commerce, on suit les ventes mensuelles. Pour les services, la construction et les ressources, on suit le PIB réel "
                        "et l'emploi. Quand un code précis n'est pas publié, la série indique le code plus large qui le remplace.",
             "a_retenir": "Compare toujours un mois au même mois de l'an dernier : la saison fausse la comparaison d'un mois à l'autre."},
            {"type": "terme", "terme": "SCIAN, NAICS et NACE", "marche": code,
             "definition": "Classifications officielles des industries au Canada, aux États-Unis et en Europe. L'app fait la correspondance entre les trois."},
            {"type": "terme", "terme": "PIB réel", "marche": code, "definition": "Valeur produite par une industrie, corrigée de la hausse des prix."},
            {"type": "quiz", "ordre": 1, "marche": code, "question": f"À quel code SCIAN correspond « {s0['nom']} » ?",
             "choix": choix,
             "bonne": choix.index(s0["scian"]), "explication": "Ce code relie le segment aux statistiques officielles."}]
