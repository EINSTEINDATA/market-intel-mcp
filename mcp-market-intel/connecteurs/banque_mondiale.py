"""Banque mondiale, API Indicators v2 (gratuite, sans clé). Couvre presque tous les pays,
surtout en annuel : c'est le connecteur « pivot » quand aucune agence nationale n'est branchée."""
from ._http import appel
ID, NOM, HOTE = "banque_mondiale", "Banque mondiale", "api.worldbank.org"
API = "https://api.worldbank.org/v2/"
_ind = None

def chercher(mots, n=15):
    global _ind
    if _ind is None:
        _ind = appel(API + "indicator?format=json&per_page=30000&source=2")[1]
    m = [x.lower() for x in mots.split()]
    return [{"ref": i["id"], "titre": i["name"], "fin": ""} for i in _ind
            if all(x in i["name"].lower() for x in m)][:n]

def metadonnees(ref):
    i = appel(API + f"indicator/{ref}?format=json")[1][0]
    return {"titre": i["name"], "note": i.get("sourceNote"), "dimensions": [
        {"position": 1, "nom": "Pays (ISO 3166 alpha-2)", "membres": []}]}

def serie(spec, code_geo, n):
    rep = appel(API + f'country/{code_geo}/indicator/{spec["indicateur"]}?format=json&mrv={int(n)}')
    if len(rep) < 2 or not rep[1]:
        return None
    pts = sorted(({"periode": r["date"], "valeur": r["value"]} for r in rep[1] if r["value"] is not None),
                 key=lambda p: p["periode"])
    return {"points": pts, "ref": f'{spec["indicateur"]}:{code_geo}',
            "url": f'https://donnees.banquemondiale.org/indicateur/{spec["indicateur"]}?locations={code_geo}'} if pts else None
