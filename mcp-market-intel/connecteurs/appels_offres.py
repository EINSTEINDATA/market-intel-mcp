"""Appels d'offres publics : CanadaBuys (gouvernement fédéral, OGL-Canada) et SEAO (Québec, CC BY 4.0).
Gratuits, sans clé, revente permise avec mention de la source. Ce sont des pistes de ventes concrètes :
qui achète quoi, où et pour quand.
  CanadaBuys : fichiers CSV de canadabuys.canada.ca, avis ouverts mis à jour chaque matin.
  SEAO       : fichiers JSON hebdomadaires et mensuels (format inspiré de l'Open Contracting Data Standard),
               trouvés par l'API du catalogue Données Québec.
spec (pour une série) = {"source": "canadabuys" | "seao", "mots": ["transformateur", "transformer"]}
La série compte, par mois, les avis publiés dont le titre ou la description contient un des mots."""
import csv, io, re, unicodedata
from ._http import appel
ID, NOM, HOTE = "appels_offres", "CanadaBuys et SEAO (appels d'offres publics)", "canadabuys.canada.ca, www.donneesquebec.ca"
CB = "https://canadabuys.canada.ca/opendata/pub/"
CB_OUVERTS = CB + "openTenderNotice-ouvertAvisAppelOffres.csv"
SEAO_CKAN = "https://www.donneesquebec.ca/recherche/api/3/action/package_show?id=systeme-electronique-dappel-doffres-seao"


def _plat(t):
    return unicodedata.normalize("NFKD", t or "").encode("ascii", "ignore").decode().lower()


def _col(ligne, *prefixes):
    """Les en-têtes CanadaBuys sont bilingues (ex. title-titre-eng) : on prend la première colonne qui commence par un préfixe."""
    for p in prefixes:
        for k, v in ligne.items():
            if k and k.lower().startswith(p.lower()) and v:
                return v
    return ""


def _canadabuys(url=CB_OUVERTS):
    for l in csv.DictReader(io.StringIO(appel(url, texte=True).lstrip("\ufeff"))):
        yield {"source": "CanadaBuys", "titre": _col(l, "title-titre-fra", "title-titre-eng"),
               "description": _col(l, "tenderDescription-descriptionAppelOffres-fra", "tenderDescription"),
               "acheteur": _col(l, "contractingEntityName-nomEntitContractante-fra", "contractingEntityName"),
               "region": _col(l, "regionsOfDelivery-regionsLivraison-fra", "regionsOfDelivery"),
               "publication": _col(l, "publicationDate")[:10], "cloture": _col(l, "tenderClosingDate")[:10],
               "unspsc": _col(l, "unspsc"), "categorie": _col(l, "procurementCategory"),
               "url": _col(l, "noticeURL-URLavis-fra", "noticeURL"),
               "_texte": " ".join(v for k, v in l.items() if k and v and k.lower().startswith(("title", "tenderdescription")))}


def _seao_fichiers(type_fichier="hebdo"):
    res = appel(SEAO_CKAN)["result"]["resources"]
    f = [r for r in res if type_fichier in (r.get("url", "") + r.get("name", "")).lower() and r.get("url", "").endswith(".json")]
    return sorted(f, key=lambda r: r.get("last_modified") or r.get("created") or "", reverse=True)


def _seao(url):
    for r in appel(url).get("releases", []):
        t = r.get("tender", {})
        items = t.get("items") or []
        yield {"source": "SEAO", "titre": t.get("title", ""), "description": t.get("description", ""),
               "acheteur": (r.get("buyer") or {}).get("name", ""), "region": "Québec",
               "publication": (r.get("date") or "")[:10], "cloture": ((t.get("tenderPeriod") or {}).get("endDate") or "")[:10],
               "unspsc": ", ".join(str((i.get("classification") or {}).get("id", "")) for i in items[:3]),
               "categorie": t.get("mainProcurementCategory", ""), "url": r.get("ocid", "")}


def _filtre(avis, mots):
    """Un mot compte s'il commence un mot du texte (« thermopompe » trouve « thermopompes », pas « retransformer »)."""
    m = [re.compile(r"\b" + re.escape(_plat(x).strip())) for x in (mots if isinstance(mots, list) else mots.split(",")) if x.strip()]
    return [a for a in avis if any(r.search(_plat(a.get("_texte") or a["titre"] + " " + a["description"])) for r in m)]


def avis(mots, source="canadabuys", n=20):
    """Avis d'appel d'offres récents qui contiennent un des mots (séparés par des virgules), du plus récent au plus ancien."""
    if source == "seao":
        lignes = list(_seao(_seao_fichiers("hebdo")[0]["url"]))
    else:
        lignes = list(_canadabuys())
    out = sorted(_filtre(lignes, mots), key=lambda a: a["publication"], reverse=True)[:int(n)]
    for a in out:
        a["description"] = a["description"][:300]
        a.pop("_texte", None)
    return out


def chercher(mots, n=15):
    return [{"ref": a["url"], "titre": f'{a["titre"]} ({a["acheteur"]})', "fin": a["cloture"]} for a in avis(mots, "canadabuys", n)]


def metadonnees(ref):
    return {"titre": "Appels d'offres publics", "dimensions": [
        {"position": 1, "nom": "source", "membres": ["canadabuys", "seao"]},
        {"position": 2, "nom": "mots (titre ou description)", "membres": []}]}


def serie(spec, code_geo, n):
    """Nombre d'avis publiés par mois qui contiennent un des mots. code_geo : CA (CanadaBuys) ou CA-QC (SEAO)."""
    if spec.get("source") == "seao":
        lignes = []
        for f in _seao_fichiers("mensuel")[:int(n)]:
            lignes += list(_seao(f["url"]))
        url = "https://www.donneesquebec.ca/recherche/dataset/systeme-electronique-dappel-doffres-seao"
    else:
        import datetime
        an = datetime.date.today().year if datetime.date.today().month >= 4 else datetime.date.today().year - 1
        lignes = []
        for a in (an - 1, an):      # exercices financiers fédéraux (avril à mars)
            try:
                lignes += list(_canadabuys(CB + f"{a}-{a + 1}-TenderNotice-AvisAppelOffres.csv"))
            except Exception:
                pass
        url = "https://open.canada.ca/data/fr/dataset/6abd20d4-7a1c-4b38-baa2-9525d0bb2fd2"
    mois = {}
    for a in _filtre(lignes, spec["mots"]):
        if a["publication"]:
            mois[a["publication"][:7]] = mois.get(a["publication"][:7], 0) + 1
    if mois:                             # un mois sans avis compte zéro, pour ne pas fausser la tendance
        a, m = map(int, min(mois).split("-"))
        while f"{a}-{m:02d}" < max(mois):
            mois.setdefault(f"{a}-{m:02d}", 0)
            a, m = (a + 1, 1) if m == 12 else (a, m + 1)
    pts = [{"periode": k, "valeur": v} for k, v in sorted(mois.items())][-int(n):]
    return {"points": pts, "ref": f'{spec.get("source", "canadabuys")}:{"|".join(spec["mots"])}', "url": url} if pts else None
