# Mettre l'app privée en ligne sur clients.sigmaanalytique.ca

But : chaque client se connecte avec son courriel et un code à usage unique. Personne d'autre ne voit l'app.
Coût visé : 0 $ par mois tant qu'on reste dans les forfaits gratuits de Cloudflare (Pages et Zero Trust ; à vérifier le jour de l'ouverture).

**Rien de ceci n'est fait sans l'accord de JAY** : la création du compte Cloudflare, le changement des serveurs de noms
et l'ajout de l'adresse clients.sigmaanalytique.ca sont à lui (board d'actions, lignes 15 à 17).

## 1. Construire une version par client

Écrire la liste des clients dans `deploiement/clients.json` (ignoré par git ; modèle : `clients.exemple.json`), puis :

```
MI_BASE=$PWD/ python3 -I deploiement/construire_site_clients.py
python3 deploiement/test_site_clients.py
```

- `code` : l'adresse du client (`clients.sigmaanalytique.ca/<code>/`). Prendre un code neutre, par exemple `c-7k2m9x`, jamais le nom du client.
- `forfait` : `essentiel` (exactement 1 marché dans `marches`), `pro` ou `entreprise` (tous les marchés).
- Aucun courriel dans ce fichier : il va seulement dans Cloudflare Access.

Chaque client reçoit `dist-clients/site/<code>/`, avec seulement les données de ses marchés : les autres ne sont pas cachées, elles sont absentes.
Le script retire aussi les fichiers privés, les chiffres des organismes nommés dans `agent/non-revendables.json` (EFC, HRAI, IBISWorld, NEMA, Mordor, Wood Mackenzie, DC Market Insights), et les mots internes. Il relit tout à la fin et s'arrête s'il en reste.
`dist-clients/contenu.json` est le rapport : le relire avant chaque mise en ligne.

## 2. Héberger (Cloudflare Pages)

1. Dans Cloudflare : Workers et Pages, Créer, Pages, « Téléverser des fichiers ».
2. Nom du projet : `sigma-clients`. Glisser le dossier `dist-clients/site/` (pas `dist-clients/`).
3. **Avant** d'ajouter le domaine, faire l'étape 3. Ensuite : domaines personnalisés, `clients.sigmaanalytique.ca`.

## 3. Fermer l'accès (Cloudflare Zero Trust, Access)

Une règle plus précise l'emporte sur une règle plus large, et un dossier sans règle à lui hérite de la règle large
(https://developers.cloudflare.com/cloudflare-one/access-controls/policies/app-paths/). On ferme donc tout, puis on ouvre un dossier par client.

1. Application « Tout fermer » : domaine `clients.sigmaanalytique.ca` sans chemin, et aussi `sigma-clients.pages.dev` et `*.sigma-clients.pages.dev`. Politique : Allow, seulement le courriel de JAY.
2. Une application par client : domaine `clients.sigmaanalytique.ca`, chemin `<code>`. Politique : Allow, règle « Emails » avec les courriels de ce client.
3. Méthode de connexion : « One-time PIN » (code reçu par courriel). Durée de session : 24 heures.

- Nouveau client : l'ajouter à `clients.json`, reconstruire, remettre en ligne, puis créer son application.
- Changement de forfait : changer `forfait` et `marches`, reconstruire, remettre en ligne.
- Résiliation : retirer son application et sa ligne à la fin du mois payé.

## 4. Vérifier avant d'annoncer

- `https://clients.sigmaanalytique.ca/<code>/` et `https://sigma-clients.pages.dev/<code>/` dans une fenêtre privée : la page de connexion doit apparaître.
- `https://clients.sigmaanalytique.ca/<code>/data/statcan.json` : même chose.
- Avec le courriel d'un client, ouvrir le dossier d'un autre client : l'accès doit être refusé.

## 5. Loi 25

Cloudflare reçoit le courriel de connexion et l'adresse IP de chaque client : c'est noté dans l'évaluation des transferts
hors Québec et dans la page Sécurité.
