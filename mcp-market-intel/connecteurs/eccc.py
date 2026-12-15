"""Environnement et Changement climatique Canada (ECCC), API OGC de MSC GeoMet (gratuite, sans clé).
Degrés-jours de chauffage (DJC, base 18 °C) : somme mensuelle des valeurs quotidiennes d'une station climatologique.
code_geo = identifiant climatologique de la station (ex. 702S006 Montréal-Trudeau)."""
import datetime as dt
import time
import urllib.parse
from ._http import appel
ID, NOM, HOTE = "eccc", "Environnement Canada", "api.weather.gc.ca"
API = "https://api.weather.gc.ca/collections/"
MIN_JOURS = 25  # un mois avec moins de jours valides est jugé incomplet et écarté


def chercher(mots, n=15):
    q = urllib.parse.urlencode({"f": "json", "limit": 200, "STATION_NAME": mots.upper(), "HAS_NORMALS_DATA": "Y"})
    r = appel(API + "climate-stations/items?" + q)
    return [{"ref": f["properties"]["CLIMATE_IDENTIFIER"], "titre": f["properties"]["STATION_NAME"] + ", " + f["properties"]["PROV_STATE_TERR_CODE"],
             "fin": (f["properties"].get("DLY_LAST_DATE") or "")[:10]} for f in r.get("features", [])][:n]


def metadonnees(ref):
    return {"titre": f"Station climatologique {ref}", "dimensions": [{"position": 1, "nom": "Mesure", "membres": [
        {"id": "HEATING_DEGREE_DAYS", "nom": "Degrés-jours de chauffage (somme mensuelle)"}]}]}


def serie(spec, code_geo, n):
    fin = dt.date.today().replace(day=1)
    debut = fin
    for _ in range(int(n) + 1):
        debut = (debut - dt.timedelta(days=1)).replace(day=1)
    q = urllib.parse.urlencode({"f": "json", "limit": 10000, "CLIMATE_IDENTIFIER": code_geo,
                                "datetime": f"{debut.isoformat()}/{fin.isoformat()}",
                                "properties": "LOCAL_DATE," + spec.get("champ", "HEATING_DEGREE_DAYS"), "sortby": "LOCAL_DATE"})
    for essai in range(4):  # l'API de MSC GeoMet coupe parfois la connexion : on réessaie plus longtemps
        try:
            r = appel(API + "climate-daily/items?" + q)
            break
        except Exception:
            if essai == 3:
                raise
            time.sleep(10 * (essai + 1))
    mois = {}
    for f in r.get("features", []):
        p = f["properties"]
        v = p.get(spec.get("champ", "HEATING_DEGREE_DAYS"))
        if v is not None:
            m = mois.setdefault(p["LOCAL_DATE"][:7], [0.0, 0])
            m[0] += v
            m[1] += 1
    pts = [{"periode": k, "valeur": round(s, 1)} for k, (s, j) in sorted(mois.items()) if j >= MIN_JOURS and k < fin.isoformat()[:7]]
    return {"points": pts[-int(n):], "ref": f"climate-daily:{code_geo}",
            "url": f"https://climat.meteo.gc.ca/climate_data/daily_data_f.html?StationID=&climateID={code_geo}"} if pts else None
