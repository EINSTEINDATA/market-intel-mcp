"""Construit une version de l'app par client, avec seulement les marchés de son forfait.

Usage : python3 -I deploiement/construire_site_clients.py [dossier_sortie] [--clients fichier.json]
  Lit _app/ et _dashboard/ (dans un clone : MI_BASE=$PWD/), écrit <sortie>/site/<code du client>/ (dist-clients/ par défaut).
  Mettre en ligne seulement site/ ; <sortie>/contenu.json est le rapport à relire.
  Le fichier des clients est deploiement/clients.json (ignoré par git) ; à défaut, clients.exemple.json (fictif).
  Forfaits : essentiel = 1 marché ; pro et entreprise = tous les marchés.

Le fichier des clients ne contient aucun courriel : l'accès (quel courriel ouvre quel code) se règle dans Cloudflare Access.

Ce que la version client n'a pas, et le script s'arrête si un contrôle échoue :
  - les fichiers privés : rien dont le nom contient « prive », aucun .xlsx, aucune donnée ERP ;
  - les chiffres non revendables (EFC, HRAI, éditeurs d'études de marché) : voir agent/version_client.py et agent/non-revendables.json ;
  - les prix de détaillants (Home Depot, Rona) ;
  - les mots internes (GitHub, Airtable, dossiers) : dans index.html, /*interne*/ … /*client … client*/ ;
  - les marchés que le client n'a pas achetés.
"""
import json
import os
import re
import shutil
import sys

ICI = os.path.dirname(os.path.abspath(__file__))
BASE = os.environ.get('MI_BASE', os.path.dirname(ICI) + '/')
sys.path.insert(0, os.path.join(os.path.dirname(ICI), 'agent'))
from version_client import cite, ligne_client, lignes_client  # noqa: E402

# Fichiers servis aux clients. Un nouveau fichier de _dashboard/ n'y va jamais tout seul : il faut l'ajouter ici.
PAR_MARCHE = ['acteurs', 'articles', 'confiance', 'formation', 'historique', 'indicateurs', 'indices_prix', 'modeles', 'pistes',
              'precision', 'prevision', 'radar', 'segments', 'signaux', 'statcan', 'statcan_points']
TELS_QUELS = ['scian.json', 'ventes-exemple.csv']
FORFAITS = {'essentiel': 1, 'pro': None, 'entreprise': None}  # nombre de marchés ; None = tous
INTERDIT = re.compile(r'prive|private|\.xlsx?$|ventes-articles', re.I)
INTERNE = re.compile(r'github|airtable|suivi_prix|config\.json|articles-prive|ventes-articles|/\*interne|<!--interne|homedepot\.ca|rona\.ca|googleapis', re.I)


def arreter(msg):
    sys.exit('ARRÊT : ' + msg)


def lire(nom):
    return json.load(open(os.path.join(BASE, '_dashboard', nom + '.json'), encoding='utf-8'))


def page_client(html):
    html = re.sub(r'/\*interne\*/.*?/\*client (.*?) client\*/', lambda m: m.group(1), html, flags=re.S)
    return re.sub(r'<!--interne-->.*?<!--client (.*?) client-->', lambda m: m.group(1), html, flags=re.S)


def marches_du_client(c, connus):
    if not re.fullmatch(r'[a-z0-9][a-z0-9-]{3,39}', c.get('code', '')):
        arreter(f"code de client invalide : {c.get('code')!r} (minuscules, chiffres et tirets, 4 caractères ou plus)")
    if c.get('forfait') not in FORFAITS:
        arreter(f"{c['code']} : forfait inconnu {c.get('forfait')!r}")
    permis, voulus = FORFAITS[c['forfait']], c.get('marches') or []
    inconnus = [m for m in voulus if m not in connus]
    if inconnus:
        arreter(f"{c['code']} : marché inconnu {', '.join(inconnus)}")
    if permis is None:
        return list(connus)
    if len(set(voulus)) != permis:
        arreter(f"{c['code']} : le forfait {c['forfait']} donne {permis} marché, {len(set(voulus))} demandé(s)")
    return voulus


def construire(c, sortie, html, donnees, marches):
    codes = marches_du_client(c, [m['code'] for m in marches])
    d = os.path.join(sortie, 'site', c['code'])
    os.makedirs(os.path.join(d, 'data'))
    ecrire = lambda f, x: json.dump(x, open(os.path.join(d, 'data', f + '.json'), 'w', encoding='utf-8'), ensure_ascii=False)
    ecrire('marches', [m for m in marches if m['code'] in codes])
    for f, rs in donnees.items():
        ecrire(f, [r for r in rs if r['marche'] in codes])
    for f in TELS_QUELS:
        shutil.copy(os.path.join(BASE, '_dashboard', f), os.path.join(d, 'data', f))
    shutil.copytree(os.path.join(BASE, '_app', 'polices'), os.path.join(d, 'polices'))
    open(os.path.join(d, 'index.html'), 'w', encoding='utf-8').write(html)
    controler(d, codes)
    return codes


def controler(d, codes):
    """Relit le dossier final, fichier par fichier."""
    for racine, _, fichiers in os.walk(d):
        for f in fichiers:
            p = os.path.join(racine, f)
            if INTERDIT.search(f):
                arreter('fichier privé dans la sortie : ' + p)
            if f.endswith('.woff2'):
                continue
            t = open(p, encoding='utf-8').read()
            if cite(t):
                arreter('organisme non revendable cité dans ' + p)
            if INTERNE.search(t):
                arreter(f'mot interne « {INTERNE.search(t).group(0)} » dans ' + p)
            if f.endswith('.json') and f != 'scian.json':
                for r in json.loads(t):
                    m = r.get('marche') or r.get('code')
                    if m not in codes:
                        arreter(f'marché {m} non acheté dans ' + p)
                    if cite(r, m):
                        arreter(f'chiffre non revendable dans {p} : ' + json.dumps(r, ensure_ascii=False)[:200])


def main():
    args = sys.argv[1:]
    fc = os.path.join(ICI, 'clients.json')
    if '--clients' in args:
        i = args.index('--clients')
        fc = args[i + 1]
        del args[i:i + 2]
    elif not os.path.exists(fc):
        fc = os.path.join(ICI, 'clients.exemple.json')
    sortie = args[0] if args else os.path.join(BASE, 'dist-clients')
    clients = json.load(open(fc, encoding='utf-8'))
    if len({c.get('code') for c in clients}) != len(clients):
        arreter('deux clients ont le même code')
    if os.path.exists(sortie):
        if os.listdir(sortie) and not os.path.exists(os.path.join(sortie, 'contenu.json')):
            arreter(sortie + " existe et n'a pas été fait par ce script : choisir un autre dossier")
        shutil.rmtree(sortie)

    html = page_client(open(os.path.join(BASE, '_app', 'index.html'), encoding='utf-8').read())
    marches = [ligne_client(m) for m in lire('marches')]
    if None in marches:
        arreter("le résumé d'un marché cite un chiffre non revendable : ajouter client › resume dans son marche.json")
    for m in marches:
        m.pop('dossier', None)
    donnees, retires = {}, []
    for f in PAR_MARCHE:
        rs = lire(f)
        donnees[f] = lignes_client(rs)
        if len(rs) != len(donnees[f]):
            retires.append(f'{f} : {len(rs) - len(donnees[f])} ligne(s) non revendable(s) retirée(s)')
    for a in donnees['articles']:
        a.pop('format', None)  # chemins de dossiers internes
    faits = [{'code': c['code'], 'forfait': c['forfait'], 'marches': construire(c, sortie, html, donnees, marches)} for c in clients]
    json.dump({'clients': faits, 'retires': retires}, open(os.path.join(sortie, 'contenu.json'), 'w', encoding='utf-8'),
              ensure_ascii=False, indent=1)
    print('Versions clients prêtes dans', sortie, '(depuis', os.path.basename(fc) + ')')
    for x in faits:
        print(f"  {x['code']} : {x['forfait']}, {', '.join(x['marches'])}")
    for r in retires:
        print('  ' + r)


if __name__ == '__main__':
    main()
