"""Un connecteur par agence statistique. Chacun expose la même interface :
  NOM, HOTE           : nom lisible et hôte réseau utilisé
  chercher(mots, n)   -> [{ref, titre, fin}]          trouver un tableau
  serie(spec, code_geo_source, n) -> {points:[{periode, valeur}], url, ref} ou None
Le cœur (server.py) ne connaît que cette interface : ajouter un pays = ajouter un connecteur."""
from . import statcan, eurostat, banque_mondiale, census_us, comtrade, ibge, eccc, eia, bls, ember, appels_offres
CONNECTEURS = {m.ID: m for m in (statcan, eurostat, banque_mondiale, census_us, comtrade, ibge, eccc,
                                 eia, bls, ember, appels_offres)}
