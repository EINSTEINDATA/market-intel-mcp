"""U.S. Energy Information Administration (EIA), API v2 (gratuite ; clé gratuite exigée :
https://www.eia.gov/opendata/register.php, à mettre dans la variable EIA_API_KEY).
Domaine public : revente permise avec mention « Source : U.S. EIA ».
Électricité (ventes, prix, clients par État et par secteur), inventaire mensuel des centrales (EIA-860M),
gaz naturel, pétrole. Géo : US (national) ou US-XX (État, ex. US-TX).
spec = {"route": "electricity/retail-sales", "donnee": "sales", "facettes": {"sectorid": "COM"}, "geo_facette": "stateid"}"""
import os
from urllib.parse import urlencode
from ._http import appel
ID, NOM, HOTE = "eia", "U.S. Energy Information Administration", "api.eia.gov"
API = "https://api.eia.gov/v2/"


def _cle():
    cle = os.environ.get("EIA_API_KEY")
    if not cle:
        raise RuntimeError("clé EIA_API_KEY manquante (gratuite sur eia.gov/opendata/register.php)")
    return cle


def chercher(mots, n=15):
    """Parcourt les routes de l'API (ex. « electricity ») : chaque route est un jeu de données."""
    route = mots.strip().strip("/").replace(" ", "/")
    rep = appel(API + route + "?" + urlencode({"api_key": _cle()}))["response"]
    return [{"ref": f'{route}/{r["id"]}', "titre": r.get("name", r["id"]), "fin": ""} for r in rep.get("routes", [])][:n]


def metadonnees(ref):
    rep = appel(API + ref.strip("/") + "?" + urlencode({"api_key": _cle()}))["response"]
    return {"titre": rep.get("name"), "note": rep.get("description"), "frequences": [f["id"] for f in rep.get("frequency", [])],
            "dimensions": [{"position": i + 1, "nom": f["id"], "membres": []} for i, f in enumerate(rep.get("facets", []))]
            + [{"position": 0, "nom": "donnees", "membres": list(rep.get("data", {}))}]}


def serie(spec, code_geo, n):
    q = [("api_key", _cle()), ("frequency", spec.get("frequence", "monthly")), ("data[0]", spec["donnee"]),
         ("sort[0][column]", "period"), ("sort[0][direction]", "desc"), ("length", int(n))]
    for k, v in spec.get("facettes", {}).items():
        q.append((f"facets[{k}][]", v))
    if spec.get("geo_facette"):
        q.append((f'facets[{spec["geo_facette"]}][]', code_geo))
    rep = appel(API + spec["route"].strip("/") + "/data/?" + urlencode(q))["response"]
    pts = sorted(({"periode": r["period"], "valeur": float(r[spec["donnee"]])} for r in rep.get("data", [])
                  if r.get(spec["donnee"]) not in (None, "")), key=lambda p: p["periode"])
    return {"points": pts, "ref": f'{spec["route"]}:{spec["donnee"]}:{code_geo}',
            "url": f'https://www.eia.gov/opendata/browser/{spec["route"].strip("/")}'} if pts else None
