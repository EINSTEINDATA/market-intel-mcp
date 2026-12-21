"""Assembleur : fusionne les dossiers de chaque marché en fichiers communs pour le dashboard.
Usage : python3 -I assembler.py   (écrit dans /mnt/project-files/market-intel/_dashboard/)"""
import json, os, shutil, importlib.util
BASE = os.environ.get('MI_BASE', '/mnt/project-files/market-intel/')  # dans un clone du dépôt : MI_BASE=$PWD/
OUT = BASE + '_dashboard/'
TYPES = ['indicateurs', 'confiance', 'segments', 'acteurs', 'signaux', 'historique', 'statcan', 'formation', 'pistes']
os.makedirs(OUT, exist_ok=True)
merged = {t: [] for t in TYPES}
marches = []
for d in sorted(os.listdir(BASE)):
    p = os.path.join(BASE, d)
    if d.startswith(('_', '.')) or d == 'agent' or d == 'feuille-de-route' or not os.path.isdir(p):
        continue
    if not os.path.exists(os.path.join(p, 'marche.json')):
        continue
    m = json.load(open(os.path.join(p, 'marche.json')))
    m['dossier'] = d
    marches.append(m)
    for t in TYPES:
        f = os.path.join(p, t + '.json')
        if os.path.exists(f):
            for r in json.load(open(f)):
                r.setdefault('marche', m['code'])
                merged[t].append(r)
# Séries StatCan (phase 4) : on sépare la dernière valeur (tableau) et l'historique (graphique)
points = []
for r in merged['statcan']:
    for p in r.pop('points', []):
        points.append({'marche': r['marche'], 'id': r['id'], 'geo': r['geo'], 'periode': p['periode'], 'valeur': p['valeur']})
# Noyau de fiabilité (principes de confiance) : qualité, fourchettes, précision, suivi du moteur de prévision
# (le moteur lui-même tourne à part : python3 -I agent/prevision.py, il écrit <marché>/prevision.json)
_spec = importlib.util.spec_from_file_location('fiabilite', os.path.join(os.path.dirname(os.path.abspath(__file__)), 'fiabilite.py'))
fiabilite = importlib.util.module_from_spec(_spec); _spec.loader.exec_module(fiabilite)
fiabilite.enrichir(merged, points, marches, BASE)
# Pistes inter-piliers (substitution, attachement, portefeuille) tirées des règles de chaque fiche
_spec = importlib.util.spec_from_file_location('inter_piliers', os.path.join(os.path.dirname(os.path.abspath(__file__)), 'inter_piliers.py'))
inter = importlib.util.module_from_spec(_spec); _spec.loader.exec_module(inter)
merged['pistes'] += inter.generer(BASE, marches, merged)
# Sous-agent prix : $/W, position dans la catégorie, alertes de baisse
_spec = importlib.util.spec_from_file_location('prix', os.path.join(os.path.dirname(os.path.abspath(__file__)), 'prix.py'))
prix = importlib.util.module_from_spec(_spec); _spec.loader.exec_module(prix)
_lignes, _alertes = prix.analyser(BASE, marches)
merged['signaux'] += _alertes
json.dump(_lignes, open(OUT + 'prix.json', 'w'), ensure_ascii=False, indent=1)
# Prévision à l'article (lancée à part : python3 -I agent/prevision_articles.py). Les données d'exemple vont dans
# articles.json ; celles d'un vrai export ERP (dossier prive/) dans articles-prive.json, ignoré par git.
_art = {'exemple': [], 'prive': []}
for m in marches:
    for o in ('prive', 'exemple'):
        f = os.path.join(BASE, m['dossier'], 'ventes-articles', o, 'prevision-articles.json')
        if os.path.exists(f):
            _art[o].append(json.load(open(f)))
            break
json.dump(_art['exemple'], open(OUT + 'articles.json', 'w'), ensure_ascii=False, indent=1)
if _art['prive']:
    json.dump(_art['prive'], open(OUT + 'articles-prive.json', 'w'), ensure_ascii=False, indent=1)
# Radar d'approvisionnement (lancé à part : python3 -I agent/radar.py, il écrit <marché>/radar.json)
_radar = []
for m in marches:
    f = os.path.join(BASE, m['dossier'], 'radar.json')
    if os.path.exists(f):
        _radar.append(json.load(open(f)))
json.dump(_radar, open(OUT + 'radar.json', 'w'), ensure_ascii=False, indent=1)
# Choix du modèle par segment (lancé à part : python3 -I agent/modele_segment.py, écrit <marché>/modeles-segments.json)
_mod = [json.load(open(os.path.join(BASE, m['dossier'], 'modeles-segments.json'))) for m in marches
        if os.path.exists(os.path.join(BASE, m['dossier'], 'modeles-segments.json'))]
json.dump(_mod, open(OUT + 'modeles.json', 'w'), ensure_ascii=False, indent=1)
# Catalogue des codes SCIAN, pour le formulaire « Demander un marché » de l'app
_sc = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'mcp-market-intel', 'scian-catalogue.json')
if os.path.exists(_sc):
    shutil.copyfile(_sc, OUT + 'scian.json')
json.dump(merged.pop('precision'), open(OUT + 'precision.json', 'w'), ensure_ascii=False, indent=1)
json.dump(merged.pop('prevision'), open(OUT + 'prevision.json', 'w'), ensure_ascii=False, indent=1)
json.dump(points, open(OUT + 'statcan_points.json', 'w'), ensure_ascii=False, indent=1)
json.dump(marches, open(OUT + 'marches.json', 'w'), ensure_ascii=False, indent=1)
for t in TYPES:
    json.dump(merged[t], open(OUT + t + '.json', 'w'), ensure_ascii=False, indent=1)
print({'marches': [m['code'] for m in marches], **{t: len(v) for t, v in merged.items()}})
