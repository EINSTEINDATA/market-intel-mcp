"""IBGE (Brésil), API Agregados v3 de servicodados.ibge.gov.br (gratuite, sans clé). Les mêmes tableaux que SIDRA.
Classification CNAE 2.0 (dérivée de la CITI rév. 4). Géo : Brésil (N1) et États (N3, ex. BR-SP).
Ex. agrégat 8888 = Production physique industrielle (PIM-PF), mensuel, indice 2022 = 100."""
from urllib.parse import quote
from ._http import appel
ID, NOM, HOTE = "ibge", "IBGE (Brésil)", "servicodados.ibge.gov.br"
API = "https://servicodados.ibge.gov.br/api/v3/agregados"
UF = {"SP": 35, "RJ": 33, "MG": 31, "PR": 41, "SC": 42, "RS": 43, "BA": 29, "PE": 26, "CE": 23, "ES": 32,
      "GO": 52, "MT": 51, "MS": 50, "PA": 15, "AM": 13}
_agr = None

def _localite(code_geo):
    if code_geo.upper() == "BR":
        return "N1[all]"
    uf = code_geo.upper().split("-")[1]
    return f"N3[{UF[uf]}]"

def chercher(mots, n=15):
    """Cherche un agrégat (tableau) par mots portugais du titre (ex. « produção industrial »)."""
    global _agr
    if _agr is None:
        _agr = [a for p in appel(API) for a in p["agregados"]]
    m = [x.lower() for x in mots.split()]
    return [{"ref": a["id"], "titre": a["nome"], "fin": ""} for a in _agr if all(x in a["nome"].lower() for x in m)][:n]

def metadonnees(ref):
    d = appel(f"{API}/{ref}/metadados")
    return {"titre": d["nome"], "periodicite": d["periodicidade"],
            "variables": [{"id": v["id"], "nom": v["nome"]} for v in d["variaveis"]],
            "dimensions": [{"position": i + 1, "nom": f'{c["id"]} {c["nome"]}',
                            "membres": [{"id": x["id"], "nom": x["nome"]} for x in c["categorias"]][:200]}
                           for i, c in enumerate(d["classificacoes"])]}

def serie(spec, code_geo, n):
    """spec = {"agregat": 8888, "variable": 12606, "classification": "544[129324]"}."""
    q = f'{API}/{spec["agregat"]}/periodos/-{int(n)}/variaveis/{spec["variable"]}?localidades={quote(_localite(code_geo))}'
    if spec.get("classification"):
        q += "&classificacao=" + quote(spec["classification"])
    rep = appel(q)
    s = rep[0]["resultados"][0]["series"]
    if not s:
        return None
    pts = [{"periode": f"{k[:4]}-{k[4:]}" if len(k) == 6 else k, "valeur": float(v)}
           for k, v in sorted(s[0]["serie"].items()) if v not in ("-", "...", "X", None, "")]
    return {"points": pts, "ref": f'{spec["agregat"]}:{spec["variable"]}:{code_geo}',
            "url": f'https://sidra.ibge.gov.br/tabela/{spec["agregat"]}'} if pts else None
