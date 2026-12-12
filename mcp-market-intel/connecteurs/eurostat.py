"""Eurostat, API de diffusion JSON-stat (gratuite, sans clé). 27 pays de l'UE + AELE.
Classification NACE. Géo : pays (FR, DE...) puis régions NUTS (FR1, FR10...) selon le jeu de données."""
from urllib.parse import urlencode
from ._http import appel
ID, NOM, HOTE = "eurostat", "Eurostat", "ec.europa.eu"
API = "https://ec.europa.eu/eurostat/api/dissemination/"
_toc = None

def chercher(mots, n=15):
    global _toc
    if _toc is None:
        _toc = appel(API + "catalogue/toc/txt?lang=fr", texte=True).splitlines()
    m = [x.lower() for x in mots.split()]
    out = []
    for ligne in _toc[1:]:
        c = [x.strip().strip('"') for x in ligne.split("\t")]
        if len(c) > 2 and c[2] in ("dataset", "table") and all(x in c[0].lower() for x in m):
            out.append({"ref": c[1], "titre": c[0], "fin": c[6] if len(c) > 6 else ""})
    return out[:n]

def metadonnees(ref):
    o = appel(API + f"statistics/1.0/data/{ref}?lastTimePeriod=1")
    return {"titre": o.get("label"), "dimensions": [
        {"position": i + 1, "nom": o["dimension"][d]["label"],
         "membres": [{"id": k, "nom": v} for k, v in list(o["dimension"][d]["category"]["label"].items())[:80]]}
        for i, d in enumerate(o["id"])]}

def serie(spec, code_geo, n):
    q = dict(spec.get("filtres", {}), geo=code_geo, lastTimePeriod=int(n))
    o = appel(API + f'statistics/1.0/data/{spec["dataset"]}?' + urlencode(q))
    temps = o["dimension"]["time"]["category"]["index"]       # {periode: position}
    tailles = dict(zip(o["id"], o["size"]))
    if any(t != 1 for d, t in tailles.items() if d != "time"):
        return None  # filtres incomplets : plus d'une série correspond
    vals = o.get("value", {})
    pts = [{"periode": p, "valeur": vals.get(str(i))} for p, i in sorted(temps.items(), key=lambda x: x[1])]
    pts = [p for p in pts if p["valeur"] is not None]
    if not pts:
        return None
    return {"points": pts, "ref": f'{spec["dataset"]}:{code_geo}',
            "url": f'https://ec.europa.eu/eurostat/databrowser/view/{spec["dataset"]}/default/table?lang=fr'}
