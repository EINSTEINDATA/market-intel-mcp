# Mettre l'app privée en ligne sur clients.sigmaanalytique.ca

But : chaque client se connecte avec son courriel et un code à usage unique. Personne d'autre ne voit l'app.
Coût visé : 0 $ par mois tant qu'on reste dans les forfaits gratuits de Cloudflare (Pages et Zero Trust ; à vérifier le jour de l'ouverture).

**Rien de ceci n'est fait sans l'accord de JAY** : la création du compte Cloudflare, le changement des serveurs de noms
et l'ajout de l'adresse clients.sigmaanalytique.ca sont à lui (board d'actions, lignes 15 à 17).

## 1. Construire le dossier à mettre en ligne

```
MI_BASE=$PWD/ python3 -I deploiement/construire_site_clients.py
```

Le script copie l'app (`_app/index.html`) et les données publiques (`_dashboard/`) dans `dist-clients/`, et s'arrête si un fichier
privé s'y trouve. Il écarte toujours :

- `articles-prive.json` et tout fichier dont le nom contient « prive » (résultats tirés de données d'entreprise) ;
- les relevés de prix de Home Depot et de Rona (`prix.json` remplacé par une liste vide) : leurs conditions d'utilisation
  interdisent l'extraction automatisée et la reproduction des prix.

Les polices (`_app/polices/`) sont copiées avec l'app : la page n'appelle pas Google. Le script s'arrête si elle le fait encore.

`dist-clients/contenu.json` liste ce qui a été copié et écarté : le relire avant chaque mise en ligne.

## 2. Héberger (Cloudflare Pages)

1. Dans Cloudflare : Workers et Pages, Créer, Pages, « Téléverser des fichiers ».
2. Nom du projet : `sigma-clients`. Glisser le dossier `dist-clients/`.
3. Domaines personnalisés : ajouter `clients.sigmaanalytique.ca` (Cloudflare crée l'enregistrement DNS lui-même si le domaine est chez lui).

## 3. Fermer l'accès (Cloudflare Zero Trust, Access)

1. Zero Trust, Access, Applications, Ajouter, « Self-hosted ».
2. Domaine de l'application : `clients.sigmaanalytique.ca`, et aussi l'adresse `sigma-clients.pages.dev`
   (sinon l'app resterait visible par cette adresse).
3. Méthode de connexion : « One-time PIN » (code reçu par courriel, aucun mot de passe).
4. Politique « Clients » : action Allow, règle « Emails » avec l'adresse de chaque client payant.
5. Durée de session : 24 heures.

Ajouter un client = ajouter son courriel à la politique. Un client qui résilie = retirer son courriel à la fin du mois payé.

## 4. Vérifier avant d'annoncer

- Ouvrir `https://clients.sigmaanalytique.ca` dans une fenêtre privée : la page de connexion Cloudflare doit apparaître.
- Même test avec `https://sigma-clients.pages.dev`.
- Avec un courriel qui n'est pas dans la liste : l'accès doit être refusé.
- Dans l'app : l'onglet Articles affiche l'exemple fictif, jamais des ventes réelles.

## 5. Loi 25

Cloudflare reçoit le courriel de connexion et l'adresse IP de chaque client : c'est noté dans l'évaluation des transferts
hors Québec et dans la page Sécurité.
