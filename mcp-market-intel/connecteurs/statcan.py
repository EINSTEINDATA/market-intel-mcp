"""Statistique Canada, API WDS (gratuite, sans clé). Classification SCIAN. Géo : Canada, provinces, RMR."""
from ._http import appel
ID, NOM, HOTE = "statcan", "Statistique Canada", "www150.statcan.gc.ca"
API = "https://www150.statcan.gc.ca/t1/wds/rest/"
_cubes = None

def chercher(mots, n=15):
    global _cubes
    if _cubes is None:
        _cubes = appel(API + "getAllCubesListLite")
    m = [x.lower() for x in mots.split()]
    out = []
    for c in _cubes:
        t = f'{c.get("cubeTitleFr","")} | {c.get("cubeTitleEn","")}'
        if all(x in t.lower() for x in m) and c.get("archived") != "1":
            out.append({"ref": str(c["productId"]), "titre": c.get("cubeTitleFr"), "fin": (c.get("cubeEndDate") or "")[:10]})
    return out[:n]

def metadonnees(ref):
    o = appel(API + "getCubeMetadata", "POST", [{"productId": int(ref)}])[0]["object"]
    return {"titre": o.get("cubeTitleFr"), "dimensions": [
        {"position": d["dimensionPositionId"], "nom": d["dimensionNameFr"],
         "membres": [{"id": mb["memberId"], "nom": mb["memberNameFr"]} for mb in d["member"]][:80]}
        for d in o["dimension"]]}

def serie(spec, code_geo, n):
    coord = spec["coord_modele"].replace("{g}", str(code_geo))
    rep = appel(API + "getDataFromCubePidCoordAndLatestNPeriods", "POST",
                [{"productId": int(spec["pid"]), "coordinate": coord, "latestN": int(n)}])[0]
    if rep.get("status") != "SUCCESS":
        return None
    o = rep["object"]
    pts = [{"periode": p["refPer"][:7], "valeur": p["value"]} for p in o["vectorDataPoint"] if p.get("value") is not None]
    if not pts:
        return None  # série confidentielle ou supprimée
    return {"points": pts,
            "ref": f'{spec["pid"]}:{coord}',
            "url": f'https://www150.statcan.gc.ca/t1/tbl1/fr/tv.action?pid={spec["pid"]}01'}
