"""ONU Comtrade, API publique « preview » (gratuite, sans clé ; une période par appel, 500 lignes max).
Commerce international de marchandises par produit (Système harmonisé, SH/HS) pour environ 200 pays :
c'est le connecteur des marchés émergents (Asie, Amérique du Sud, Afrique) où aucune agence n'est branchée.
Valeurs en dollars US. Flux : X = exportations, M = importations.
Les codes SH se relient aux segments par la CITI (ISIC) : ex. SH 4703 (pâte kraft) -> CITI 1701 -> SCIAN 32211."""
import datetime, time
from ._http import appel
ID, NOM, HOTE = "comtrade", "ONU Comtrade", "comtradeapi.un.org"
API = "https://comtradeapi.un.org/public/v1/preview/C/A/HS"
REF = "https://comtradeapi.un.org/files/v1/app/reference/"
_hs, _rep, _par = None, None, None

def _pays():
    """ISO2 -> code M49 de déclarant, et code partenaire -> (ISO2, nom)."""
    global _rep, _par
    if _rep is None:
        _rep = {}
        for r in appel(REF + "Reporters.json")["results"]:
            iso = r.get("reporterCodeIsoAlpha2")
            if iso and not r.get("isGroup") and not r.get("entryExpiredDate"):
                _rep[iso] = r["reporterCode"]
        _par = {p["PartnerCode"]: (p.get("PartnerCodeIsoAlpha2"), p["PartnerDesc"])
                for p in appel(REF + "partnerAreas.json")["results"]}
    return _rep, _par

def code_m49(iso2):
    m = _pays()[0].get(iso2.upper())
    if m is None:
        raise ValueError(f"pays inconnu de Comtrade : {iso2}")
    return m

def chercher(mots, n=15):
    """Cherche un code SH (produit) par mots de son libellé anglais (ex. « wood pulp », « photovoltaic »)."""
    global _hs
    if _hs is None:
        _hs = appel(REF + "HS.json")["results"]
    m = [x.lower() for x in mots.split()]
    return [{"ref": h["id"], "titre": h["text"], "fin": ""} for h in _hs
            if h["id"].isdigit() and all(x in h["text"].lower() for x in m)][:n]

def metadonnees(ref):
    return {"titre": f"SH {ref}", "dimensions": [
        {"position": 1, "nom": "Déclarant (ISO 3166 alpha-2)", "membres": []},
        {"position": 2, "nom": "Flux : X exportations, M importations", "membres": ["X", "M"]},
        {"position": 3, "nom": "Partenaire (0 = monde)", "membres": []}]}

def _annee(m49, sh, flux, an, partenaire="0"):
    q = f"{API}?reporterCode={m49}&period={an}&cmdCode={sh}&flowCode={flux}"
    if partenaire is not None:
        q += f"&partnerCode={partenaire}"
    return appel(q).get("data") or []

def serie(spec, code_geo, n):
    """spec = {"sh": "4703", "flux": "X"} ; une valeur annuelle (USD) par année, vers le monde entier (15 ans au plus)."""
    m49, sh, flux = code_m49(code_geo), spec["sh"], spec.get("flux", "X")
    an = datetime.date.today().year - 1
    pts, vides = [], 0
    while len(pts) < min(int(n), 15) and vides < 2 and an > 2000:
        d = [r for r in _annee(m49, sh, flux, an) if r.get("motCode") in (0, None) and r.get("customsCode") in ("C00", None)]
        if d:
            pts.append({"periode": str(an), "valeur": float(d[0]["primaryValue"])})
        else:
            vides += 1 if not pts else 2      # année pas encore publiée, ou fin de l'historique
        an -= 1
        time.sleep(1.1)                      # l'API publique limite le débit
    pts.sort(key=lambda p: p["periode"])
    return {"points": pts, "ref": f"HS{sh}:{flux}:{code_geo}",
            "url": f"https://comtradeplus.un.org/TradeFlow?Frequency=A&Flows={flux}&CommodityCodes={sh}&Reporters={m49}&Partners=0"} if pts else None

def partenaires(sh, pays, flux="X", annee=None, n=10):
    """Principaux pays partenaires d'un pays pour un produit : à qui il vend (X) ou de qui il achète (M)."""
    m49, par = code_m49(pays), _pays()[1]
    for an in ([int(annee)] if annee else [datetime.date.today().year - 1, datetime.date.today().year - 2]):
        d = [r for r in _annee(m49, sh, flux, an, partenaire=None)
             if r.get("motCode") in (0, None) and r.get("customsCode") in ("C00", None) and r.get("partner2Code") in (0, None)]
        if d:
            break
        time.sleep(1.1)
    if not d:
        return {"erreur": "aucune donnée publiée pour ce pays, ce produit et cette année"}
    total = next((r["primaryValue"] for r in d if r["partnerCode"] == 0), None)
    lignes = sorted((r for r in d if r["partnerCode"] != 0), key=lambda r: -r["primaryValue"])[:int(n)]
    return {"pays": pays.upper(), "sh": sh, "flux": "exportations" if flux == "X" else "importations", "annee": an,
            "total_usd": total, "partenaires": [
                {"pays": par.get(r["partnerCode"], (None, str(r["partnerCode"])))[1],
                 "iso2": par.get(r["partnerCode"], (None,))[0], "valeur_usd": r["primaryValue"],
                 "part_pct": round(100 * r["primaryValue"] / total, 1) if total else None,
                 "tonnes": round(r["netWgt"] / 1000) if r.get("netWgt") else None} for r in lignes],
            "source": f"https://comtradeplus.un.org/TradeFlow?Frequency=A&Flows={flux}&CommodityCodes={sh}&Reporters={m49}"}
