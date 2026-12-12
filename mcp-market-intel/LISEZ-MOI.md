# Serveur MCP « market-intel-data » (v2, multi-pays)

Ce que c'est : un petit programme Python qui « branche » Claude sur les agences statistiques
officielles. Un **connecteur** par agence, un **même format** de séries pour tous les pays et tous les marchés.

## Architecture (3 couches)
| Couche | Fichier | Rôle | Pour l'étendre |
|---|---|---|---|
| Connecteurs | connecteurs/*.py | Parler à une agence (URL, format de réponse) | Nouveau pays sans agence branchée = un fichier de ~40 lignes |
| Fiches pays | pays.json | Agence, connecteur, classification (SCIAN, NAICS, NACE), découpage géo, devise | Une ligne par pays |
| Concepts et séries | series.json | Concept générique (ex. production_solaire) → comment l'obtenir dans chaque pays | Nouveau marché ou nouvel indicateur = éditer ce fichier, aucun code |

Repli : un concept sans source nationale pour un pays est servi par la Banque mondiale (pays « * »), qui couvre presque tous les pays en annuel.

## Sources branchées
| Connecteur | Agence | Couverture | Clé | État |
|---|---|---|---|---|
| statcan | Statistique Canada | Canada, provinces, RMR | non | testé en direct |
| eurostat | Eurostat | UE 27 + AELE, régions NUTS | non | testé en direct (France, Allemagne, Espagne) |
| census_us | US Census Bureau | États-Unis (commerce de gros et de détail mensuels) | oui, gratuite (variable CENSUS_API_KEY) | testé en direct |
| banque_mondiale | Banque mondiale | ~200 pays (annuel) | non | testé en direct (certaines séries s'arrêtent en 2021) |

## Les 10 outils exposés à Claude
| Outil | Ce qu'il fait |
|---|---|
| sources_disponibles | Agences branchées et fiches pays |
| marches_disponibles | Marchés, concepts et couverture géographique |
| chercher_tableaux(mots, source) | Trouver un tableau chez StatCan, Eurostat, Banque mondiale ou Census |
| metadonnees_tableau(ref, source) | Dimensions et membres d'un tableau |
| serie(source, spec, code_geo) | Une série brute |
| indicateurs_marche(marche, geo) | Séries officielles d'un marché pour une géo de n'importe quel pays |
| concordance(scian) | Code SCIAN (Canada) → NAICS (États-Unis) et NACE (Europe), avec la qualité du lien |
| ajouter_segment(marche, nom, scian, pays_europe, ecrire) | Ajoute un segment : trouve et teste seul les séries StatCan (Canada, provinces) et Eurostat |
| lire_donnees(marche, type, filtre) | Lit les données de l'app (signaux, acteurs, pistes...) pour répondre aux questions |
| questions_types() | 10 exemples de questions et les outils à utiliser |

## Ajouter un segment au besoin
Donne un nom et un code SCIAN. Exemple : `python3 server.py --segment PAP "Papiers tissu" 322291` montre ce qui serait ajouté ; ajoute `ecrire` pour l'enregistrer. Le lien SCIAN → NAICS → NACE vient de classifications.json (préfixe le plus long). Pour le commerce de gros et de détail, la série américaine est ajoutée aussi (US Census) ; pour la fabrication, le code NAICS est enregistré mais l'US Census ne publie pas de série mensuelle détaillée.

## Poser des questions en langage naturel
Une fois le serveur installé dans Claude Desktop, pose ta question en français (« Quels sont les signaux forts en pâtes et papier ? »). Claude choisit lui-même les outils (lire_donnees, indicateurs_marche, concordance...) et cite ses sources. Le dashboard ne peut pas appeler Claude lui-même (son type ne le permet pas) : c'est donc le serveur MCP qui sert de « moteur de questions ».

## Ajouter un pays ou un marché
1. Pays : ajouter sa fiche dans pays.json. Si son agence n'a pas de connecteur, copier connecteurs/eurostat.py comme modèle.
2. Marché : ajouter ses concepts dans series.json (`"marches": ["XYZ"]`), puis une série par pays.
3. Trouver la série : `chercher_tableaux("mots", "eurostat")`, puis `metadonnees_tableau(ref, "eurostat")` pour les filtres.
4. `python3 server.py --test`, puis `--export ..` et l'assembleur.

## Installation sur ton poste (optionnelle, seulement si tu le veux)
1. Python 3.10 ou plus, puis `pip install mcp`
2. Copier tout le dossier market-intel (le serveur lit les dossiers de marché qui sont à côté de lui), par exemple dans Documents.
3. Claude Desktop › Réglages › Développeur › Modifier la config :
```json
{ "mcpServers": { "market-intel-data": { "command": "python3", "args": ["/chemin/vers/mcp-market-intel/server.py"] } } }
```
   Claude Code : `claude mcp add market-intel-data -- python3 /chemin/vers/mcp-market-intel/server.py`
4. Redémarrer Claude et demander : « avec market-intel-data, compare la production solaire du Canada et de la France ».

Coût : aucun. Toutes ces API sont gratuites ; le serveur tourne sur ton poste.
