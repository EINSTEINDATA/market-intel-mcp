"""Prépare le dépôt public : retire des dossiers de marché ce qu'on n'a pas le droit de rediffuser.

Usage : MI_BASE=$PWD/ python3 -I agent/version_publique.py [--verifier]
  À lancer dans un clone du dépôt, avant l'assembleur et avant tout envoi vers GitHub. --verifier contrôle sans rien changer.
  Même règle que la version client (agent/version_client.py) : chaque ligne qui cite un organisme de
  agent/non-revendables.json est remplacée par sa version « client » ou retirée. Retire aussi les prix de détaillants (prix.json, fiche › suivi_prix).

Les données complètes restent dans le dossier privé du projet : le script refuse d'y travailler. Un nom d'organisme peut
rester dans une fiche (mots-clés, sources à surveiller) : ce sont les chiffres qui sont retirés.
"""
import json
import os
import re
import subprocess
import sys

BASE = os.environ.get('MI_BASE', '')
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from version_client import LISTE_COMPLETE, cite, ligne_client, lignes_client  # noqa: E402

LIGNES = ['indicateurs', 'confiance', 'segments', 'acteurs', 'signaux', 'historique', 'statcan', 'formation', 'pistes']
MAGASIN = re.compile(r'homedepot\.ca|rona\.ca|"detaillant"', re.I)


def lire(p):
    return json.load(open(p, encoding='utf-8'))


def ecrire(p, x):
    json.dump(x, open(p, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)


def bruts(d):
    """Relevés bruts des collecteurs (<marché>/_brut/*.json) : chemin, contenu, listes de lignes qu'il contient."""
    rep = os.path.join(d, '_brut')
    for f in sorted(os.listdir(rep)) if os.path.isdir(rep) else []:
        if f.endswith('.json'):
            x = lire(os.path.join(rep, f))
            yield os.path.join(rep, f), x, [x] if isinstance(x, list) else [v for v in x.values() if isinstance(v, list)]


def nettoyer(d):
    """Nettoie un dossier de marché ; rend la liste de ce qui a changé."""
    faits, p = [], os.path.join(d, 'prix.json')
    if os.path.exists(p):
        os.remove(p)
        faits.append('prix.json retiré')
    p = os.path.join(d, 'fiche-marche.json')
    fiche = lire(p)
    marche = lire(os.path.join(d, 'marche.json'))
    change = bool(fiche.pop('suivi_prix', None))
    # les verdicts par segment reprennent des chiffres : même règle que les lignes, mais un segment ne disparaît jamais
    for s, x in fiche.get('segments_porteurs', {}).items():
        if not isinstance(x, dict):  # « _lisez_moi »
            continue
        propre = ligne_client({**x, 'marche': marche['code']})
        if propre is None:
            sys.exit(f'ARRÊT : {p}, segment {s} : cite un chiffre non rediffusable et n\'a pas de version « client »')
        propre.pop('marche')
        change = change or propre != x
        fiche['segments_porteurs'][s] = propre
    if change:
        ecrire(p, fiche)
        faits.append('fiche-marche.json')
    p = os.path.join(d, 'marche.json')
    propre = ligne_client(marche)
    if propre is None:
        sys.exit(f'ARRÊT : {p} cite un chiffre non rediffusable et n\'a pas de version « client »')
    if propre != marche:
        ecrire(p, propre)
        faits.append('marche.json')
    for t in LIGNES:
        p = os.path.join(d, t + '.json')
        if not os.path.exists(p):
            continue
        avant = lire(p)
        # le code du marché est ajouté le temps du tri : il choisit les chiffres à repérer
        apres = lignes_client([{**r, 'marche': r.get('marche', marche['code'])} for r in avant])
        for r in apres:
            if not any('marche' in x for x in avant):
                r.pop('marche')
        if apres != avant:
            ecrire(p, apres)
            faits.append(f'{t}.json : {len(avant)} → {len(apres)} lignes')
    for p, x, listes in bruts(d):
        n = 0
        for rs in listes:
            gardes = [r for r in rs if not cite(r, marche['code'])]
            n += len(rs) - len(gardes)
            rs[:] = gardes
        if n:
            ecrire(p, x)
            faits.append(f'_brut/{os.path.basename(p)} : {n} ligne(s) retirée(s)')
    return faits


def controler():
    """Relit les dossiers de marché et _dashboard/ : rend ce qui ne devrait pas être public."""
    fautes = []
    for d in sorted(os.listdir(BASE)):
        rep = os.path.join(BASE, d)
        if not (d == '_dashboard' or os.path.exists(os.path.join(rep, 'marche.json'))):
            continue
        code = None if d == '_dashboard' else lire(os.path.join(rep, 'marche.json'))['code']
        fautes += [f'{p} : {json.dumps(r, ensure_ascii=False)[:120]}' for p, _, listes in bruts(rep) for rs in listes for r in rs if cite(r, code)]
        for f in sorted(os.listdir(rep)):
            if not f.endswith('.json') or f.endswith('-prive.json'):
                continue
            x = lire(os.path.join(rep, f))
            if MAGASIN.search(json.dumps(x, ensure_ascii=False)):
                fautes.append(f'{d}/{f} : prix ou page de détaillant')
            if f == 'fiche-marche.json':  # le reste de la fiche nomme des sources à surveiller, sans chiffre
                x = list(x.get('segments_porteurs', {}).values())
            for r in x if isinstance(x, list) else [x]:
                if isinstance(r, dict) and ('client' in r or 'revente' in r or cite(r, code or r.get('marche') or r.get('code'))):
                    fautes.append(f'{d}/{f} : {json.dumps(r, ensure_ascii=False)[:120]}')
    return fautes


def main():
    if not BASE or not os.path.exists(os.path.join(BASE, '.git')):
        sys.exit('ARRÊT : à lancer dans un clone du dépôt (MI_BASE=$PWD/), jamais dans le dossier privé du projet')
    if '--verifier' not in sys.argv:
        if not LISTE_COMPLETE:
            sys.exit('ARRÊT : copier agent/non-revendables-prive.json depuis le dossier privé du projet (ne pas le commiter)')
        for d in sorted(os.listdir(BASE)):
            if os.path.exists(os.path.join(BASE, d, 'marche.json')):
                for x in nettoyer(os.path.join(BASE, d)):
                    print(f'{d} › {x}')
        subprocess.run([sys.executable, '-I', os.path.join(BASE, 'agent', 'assembler.py')], check=True, env={**os.environ, 'MI_BASE': BASE})
    fautes = controler()
    if fautes:
        sys.exit('ARRÊT, encore présent :\n  ' + '\n  '.join(fautes))
    if not LISTE_COMPLETE:
        print('Contrôle partiel : sans agent/non-revendables-prive.json, un chiffre repris sans sa source passerait inaperçu')
    print('Dépôt public : aucun chiffre des organismes de non-revendables.json, aucun prix de détaillant')


if __name__ == '__main__':
    main()
