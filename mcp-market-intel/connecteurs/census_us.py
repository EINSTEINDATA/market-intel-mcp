"""US Census Bureau, séries économiques EITS (gratuit, mais une clé API gratuite est exigée :
https://api.census.gov/data/key_signup.html, à mettre dans la variable CENSUS_API_KEY).
Classification NAICS. Géo : États-Unis (national). Ex. mwts = commerce de gros mensuel, bps = permis."""
import os
from urllib.parse import urlencode
from ._http import appel
ID, NOM, HOTE = "census_us", "US Census Bureau", "api.census.gov"
API = "https://api.census.gov/data/timeseries/eits/"

def chercher(mots, n=15):
    rep = appel("https://api.census.gov/data/timeseries/eits.json")
    m = [x.lower() for x in mots.split()]
    return [{"ref": d["c_dataset"][-1], "titre": d.get("title", ""), "fin": ""} for d in rep.get("dataset", [])
            if all(x in (d.get("title", "") + " " + d.get("description", "")).lower() for x in m)][:n]

def metadonnees(ref):
    v = appel(API + f"{ref}/variables.json")
    return {"titre": ref, "dimensions": [{"position": i + 1, "nom": k, "membres": []}
                                         for i, k in enumerate(v.get("variables", {}))]}

def serie(spec, code_geo, n):
    cle = os.environ.get("CENSUS_API_KEY")
    if not cle:
        raise RuntimeError("clé CENSUS_API_KEY manquante (gratuite sur api.census.gov/data/key_signup.html)")
    import datetime
    an = datetime.date.today().year - 2      # assez d'historique pour la comparaison sur un an
    q = dict(spec.get("filtres", {}), get="cell_value", time=spec.get("depuis", f"from {an}-01"), key=cle)
    q["for"] = "us:*"
    rep = appel(API + f'{spec["dataset"]}?' + urlencode(q))
    entete, lignes = rep[0], rep[1:]
    iv, it = entete.index("cell_value"), entete.index("time")
    pts = sorted(({"periode": l[it], "valeur": float(l[iv])} for l in lignes if l[iv] not in (None, "")),
                 key=lambda p: p["periode"])[-int(n):]
    return {"points": pts, "ref": f'{spec["dataset"]}:{code_geo}',
            "url": "https://www.census.gov/wholesale/index.html"} if pts else None
