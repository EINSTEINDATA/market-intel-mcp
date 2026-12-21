"""Ember, API v1 (gratuite ; clé gratuite exigée : https://ember-energy.org/data/api, variable EMBER_API_KEY).
Licence CC BY 4.0 : revente permise avec mention « Source : Ember ».
Production et demande d'électricité par source (solaire, éolien, gaz...) : mensuel pour 88 pays et régions,
annuel pour plus de 200. C'est la porte d'entrée mondiale (Asie, Amérique latine, Afrique, Moyen-Orient).
Géo : code pays ISO2 de l'app, converti en ISO3 pour Ember.
spec = {"jeu": "electricity-generation", "frequence": "monthly", "serie": "Solar", "champ": "generation_twh"}"""
import datetime, os
from urllib.parse import urlencode
from ._http import appel
ID, NOM, HOTE = "ember", "Ember", "api.ember-energy.org"
API = "https://api.ember-energy.org/v1/"
ISO3 = {"CA": "CAN", "US": "USA", "MX": "MEX", "BR": "BRA", "CL": "CHL", "AR": "ARG", "CO": "COL", "PE": "PER",
        "FR": "FRA", "DE": "DEU", "ES": "ESP", "IT": "ITA", "GB": "GBR", "SE": "SWE", "FI": "FIN", "NO": "NOR", "PL": "POL",
        "NL": "NLD", "CN": "CHN", "IN": "IND", "JP": "JPN", "KR": "KOR", "ID": "IDN", "VN": "VNM", "TH": "THA", "PH": "PHL",
        "MY": "MYS", "AU": "AUS", "NZ": "NZL", "ZA": "ZAF", "EG": "EGY", "MA": "MAR", "NG": "NGA", "KE": "KEN",
        "SA": "SAU", "AE": "ARE", "TR": "TUR", "IL": "ISR", "IE": "IRL", "SG": "SGP", "DK": "DNK", "BE": "BEL"}


def _cle():
    cle = os.environ.get("EMBER_API_KEY")
    if not cle:
        raise RuntimeError("clé EMBER_API_KEY manquante (gratuite sur ember-energy.org/data/api)")
    return cle


def chercher(mots, n=15):
    jeux = ["electricity-generation", "electricity-demand", "power-sector-emissions", "carbon-intensity", "installed-capacity"]
    return [{"ref": j, "titre": j, "fin": ""} for j in jeux if all(x in j for x in mots.lower().split())][:n]


def metadonnees(ref):
    return {"titre": ref, "dimensions": [{"position": 1, "nom": "Pays (ISO2 de l'app)", "membres": sorted(ISO3)},
                                         {"position": 2, "nom": "Série (Solar, Wind, Hydro, Gas, Coal, Total...)", "membres": []}]}


def serie(spec, code_geo, n):
    iso3 = ISO3.get(code_geo.upper(), code_geo.upper() if len(code_geo) == 3 else None)
    if not iso3:
        raise ValueError(f"pays sans code ISO3 connu pour Ember : {code_geo}")
    freq = spec.get("frequence", "monthly")
    debut = datetime.date.today().year - (int(n) // 12 + 2 if freq == "monthly" else int(n) + 1)
    q = {"entity_code": iso3, "start_date": f"{debut}-01" if freq == "monthly" else str(debut), "api_key": _cle()}
    if spec.get("serie"):
        q["series"] = spec["serie"]
    rep = appel(API + f'{spec["jeu"]}/{freq}?' + urlencode(q))
    champ = spec.get("champ", "generation_twh")
    pts = sorted(({"periode": str(r["date"])[:7 if freq == "monthly" else 4], "valeur": float(r[champ])}
                  for r in rep.get("data", []) if r.get(champ) is not None
                  and (not spec.get("serie") or r.get("series") == spec["serie"])), key=lambda p: p["periode"])[-int(n):]
    return {"points": pts, "ref": f'{spec["jeu"]}:{spec.get("serie", "")}:{iso3}',
            "url": f"https://ember-energy.org/data/electricity-data-explorer/?entity={iso3}"} if pts else None
