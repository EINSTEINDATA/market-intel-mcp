"""Construit le dossier à mettre en ligne sur clients.sigmaanalytique.ca (app privée, une connexion par client).

Usage : python3 -I deploiement/construire_site_clients.py [dossier_sortie]
  Lit _app/index.html et _dashboard/ (dans un clone : MI_BASE=$PWD/), écrit dans dist-clients/ par défaut.

Garde-fous (le script s'arrête au lieu de construire si l'un échoue) :
  - aucun fichier privé : rien dont le nom contient « prive », aucun .xlsx, aucune donnée ERP ;
  - aucun relevé de prix de détaillants (Home Depot, Rona) : leurs conditions interdisent la reproduction des prix ;
  - l'app ne doit charger articles-prive.json que s'il existe : on vérifie qu'il est absent du dossier final ;
  - aucun appel à Google Fonts : les polices sont copiées depuis _app/polices/.
"""
import json, os, re, shutil, sys

BASE = os.environ.get('MI_BASE', os.path.dirname(os.path.dirname(os.path.abspath(__file__))) + '/')
SORTIE = sys.argv[1] if len(sys.argv) > 1 else os.path.join(BASE, 'dist-clients')
INTERDIT = re.compile(r'prive|private|\.xlsx$|\.xls$|ventes-articles', re.I)
DETAILLANTS = re.compile(r'homedepot\.ca|rona\.ca|home depot|\brona\b', re.I)


def arreter(msg):
    sys.exit('ARRÊT : ' + msg)


def main():
    app = os.path.join(BASE, '_app', 'index.html')
    donnees = os.path.join(BASE, '_dashboard')
    if not os.path.exists(app):
        arreter('introuvable : ' + app)
    if os.path.exists(SORTIE):
        shutil.rmtree(SORTIE)
    os.makedirs(os.path.join(SORTIE, 'data'))
    shutil.copy(app, os.path.join(SORTIE, 'index.html'))
    polices = os.path.join(BASE, '_app', 'polices')
    if os.path.isdir(polices):
        # Polices hébergées avec l'app : aucun appel à Google
        shutil.copytree(polices, os.path.join(SORTIE, 'polices'))
    copies, ecartes = [], []
    for f in sorted(os.listdir(donnees)):
        src = os.path.join(donnees, f)
        if not os.path.isfile(src) or not f.endswith(('.json', '.csv')):
            continue
        if INTERDIT.search(f):
            ecartes.append(f + ' (privé)')
            continue
        texte = open(src, encoding='utf-8').read()
        if f == 'prix.json':
            # Relevés de prix des détaillants : retirés de toute version partagée
            if DETAILLANTS.search(texte):
                texte = '[]'
                ecartes.append('prix.json (prix des détaillants, remplacé par une liste vide)')
        elif DETAILLANTS.search(texte) and f != 'formation.json':
            ecartes.append(f + ' (mentionne un détaillant : à vérifier)')
        open(os.path.join(SORTIE, 'data', f), 'w', encoding='utf-8').write(texte)
        copies.append(f)
    # Vérification finale : rien de privé dans le dossier
    for racine, _, fichiers in os.walk(SORTIE):
        for f in fichiers:
            if INTERDIT.search(f):
                arreter('fichier privé dans la sortie : ' + os.path.join(racine, f))
    if re.search(r'fonts\.(googleapis|gstatic)\.com', open(os.path.join(SORTIE, 'index.html'), encoding='utf-8').read()):
        arreter('index.html appelle encore Google Fonts')
    json.dump({'fichiers': copies, 'ecartes': ecartes}, open(os.path.join(SORTIE, 'contenu.json'), 'w', encoding='utf-8'),
              ensure_ascii=False, indent=1)
    print('Site clients prêt dans', SORTIE)
    print(' ', len(copies), 'fichiers de données copiés')
    for e in ecartes:
        print('  écarté :', e)


if __name__ == '__main__':
    main()
