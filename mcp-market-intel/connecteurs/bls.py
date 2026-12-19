"""U.S. Bureau of Labor Statistics (BLS), API v2 (gratuite ; sans clé : 25 appels par jour et 10 ans ;
avec une clé gratuite dans BLS_API_KEY : 500 appels et 20 ans, https://data.bls.gov/registrationEngine/).
Domaine public : revente permise avec mention « Source : U.S. BLS ».
Sert surtout aux indices des prix à la production (PPI) : ex. PCU335311335311 transformateurs,
PCU333415333415 équipement CVAC, PCU322211322211 boîtes en carton ondulé. Géo : US.
spec = {"serie": "PCU335311335311"}"""
import datetime, os
from ._http import appel
ID, NOM, HOTE = "bls", "U.S. Bureau of Labor Statistics", "api.bls.gov"
API = "https://api.bls.gov/publicAPI/v2/timeseries/data/"


def chercher(mots, n=15):
    """Le BLS n'a pas de recherche par API : renvoie les séries PPI connues du catalogue qui contiennent ces mots."""
    from pathlib import Path
    import json
    cat = json.loads((Path(__file__).resolve().parent.parent / "sources-catalogue.json").read_text(encoding="utf-8"))
    m = [x.lower() for x in mots.split()]
    return [{"ref": s, "titre": t, "fin": ""} for s, t in cat["sources"]["bls"].get("series_connues", {}).items()
            if all(x in t.lower() for x in m)][:n]


def metadonnees(ref):
    return {"titre": ref, "dimensions": [{"position": 1, "nom": "Identifiant de série BLS", "membres": []}]}


def serie(spec, code_geo, n):
    fin = datetime.date.today().year
    ans = max(2, int(n) // 12 + 2)
    corps = {"seriesid": [spec["serie"]], "startyear": str(fin - min(ans, 19)), "endyear": str(fin)}
    if os.environ.get("BLS_API_KEY"):
        corps["registrationkey"] = os.environ["BLS_API_KEY"]
    rep = appel(API, "POST", corps)
    if rep.get("status") != "REQUEST_SUCCEEDED":
        raise RuntimeError("BLS : " + " ".join(rep.get("message", []))[:150])
    s = rep["Results"]["series"]
    if not s:
        return None
    pts = sorted(({"periode": f'{d["year"]}-{d["period"][1:]}', "valeur": float(d["value"])} for d in s[0]["data"]
                  if d["period"].startswith("M") and d["period"] != "M13" and d["value"] not in ("-", "")),
                 key=lambda p: p["periode"])[-int(n):]
    return {"points": pts, "ref": spec["serie"], "url": f'https://data.bls.gov/timeseries/{spec["serie"]}'} if pts else None
