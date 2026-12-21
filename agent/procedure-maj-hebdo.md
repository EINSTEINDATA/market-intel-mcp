# Procédure de mise à jour hebdomadaire (phase 2)

Mode actuel : **à la demande**. JAY déclenche la mise à jour en écrivant « mise à jour » (ou « mets le dashboard à jour ») dans le fil du dashboard ou le chat du projet. La tâche planifiée hebdo (trig_01Cc9Vy1oMby6muj9TxSEJKM) existe mais est désactivée ; la réactiver seulement si JAY le demande. Répondre en français.

## Où sont les choses
- Données d'un marché : `/mnt/project-files/market-intel/<dossier>/` avec `marche.json` (titre, résumé), `fiche-marche.json` et les fichiers standard. Marchés actuels : `distribution-electrique-canada/` (DME), `solaire-stockage-canada/` (SOL).
- Assembleur : `agent/assembler.py` fusionne tous les dossiers dans `_dashboard/` (un fichier par type + `marches.json` + `statcan.json` et `statcan_points.json`). Le dashboard lit seulement `_dashboard/`.
- Fiche du marché (verticaux, segments, géo, sources, mots-clés, règles de signal fort) : `fiche-marche.json` dans ce dossier.
- Dashboard : artifact de type Data, slug `a434b154-1cf6-4500-a8ab-c13fca888bee` (https://claude.ai/artifact/MH4H2uEzh42Pwjcdmx2iof). Datasets `datasets/<id>` pointant vers des fichiers `/_blob/...`.
- App interactive « Market intel » (thème sombre néon) : artifact publié à partir de fichiers, slug `17e609ac-f5af-4652-813d-edfae2d9a00b` (https://claude.ai/artifact/3xAVs3XiEfpwQzC9JXGNbC). Son code est dans `_app/index.html` ; elle lit `data/<fichier>.json`, soit les mêmes 11 fichiers que `_dashboard/`, avec les mêmes noms. Un nouveau marché y apparaît tout seul (couleur attribuée automatiquement).
- Document de structure : https://claude.ai/artifact/Nku5axUyEjzicEd7msVbm5

## Étapes
0. Si JAY nomme un marché, ne traiter que celui-là ; sinon tous. Pour chaque marché, lancer 3 sous-agents en parallèle (chiffres, concurrents, actualité) avec la fiche du marché, puis fusionner leurs résultats (étapes 2 à 5).
1. Lire `fiche-marche.json` et les fichiers JSON actuels.
2. **Indicateurs** : pour chaque ligne de `indicateurs.json`, chercher la publication la plus récente à la source listée (Firecrawl ou recherche web). Si une nouvelle valeur existe, mettre à jour `valeur`, `variation`, `comparaison`, `periode`, `source`. Ne jamais inventer : sans nouvelle donnée, laisser tel quel. Ajouter une ligne par indicateur à `historique.json` avec `date_maj` = date du jour (même si la valeur n'a pas changé).
3. **Confiance EFC** : si un nouveau sondage trimestriel est publié, ajouter le trimestre à `confiance.json`.
4. **Signaux** : chercher les nouvelles des 7 derniers jours avec les mots-clés et les sources de la fiche. Pour chaque nouvelle pertinente et vérifiée, ajouter une ligne à `signaux.json` avec `date`, `type`, `signal`, `impact`, `source` (URL), `code` (taxonomie, ex. ENR.DME.CDD), `geo` (ISO, ex. CA-QC ou CA-QC-MTL), `ajoute_le` (date du jour) et `force` (`fort` si une règle `signal_fort` s'applique, sinon `normal`). Dédoublonner par URL et par sujet. Garder au plus 40 signaux (retirer les plus anciens).
5. **Segments et acteurs** : mettre à jour seulement si un signal le justifie (ex. acquisition = nouveau fait récent pour l'acteur).
5b. **Séries officielles StatCan (phase 4)** : lancer `cd /mnt/project-files/market-intel && python3 -I mcp-market-intel/server.py --export .` (écrit `statcan.json` dans chaque dossier marché ; gratuit, pas de recherche web). Pour un seul marché : `--export . CVC`. Hôte à autoriser pour les degrés-jours : api.weather.gc.ca (il coupe parfois la connexion : relancer si une ville manque). Les séries sont définies dans `mcp-market-intel/series.json`. Nouveau mois publié = le signaler dans le compte rendu.
6. Mettre à jour `resume` dans `marche.json` si les chiffres ont changé. Lancer `python3 -I agent/assembler.py`, puis téléverser les fichiers de `_dashboard/` (`upload_asset`) et mettre à jour chaque dataset concerné (`db_write` op `update`, avec `ifVersion` lu juste avant) : nouveau `source.url` et `updated: {at: <heure UTC actuelle>, by: "Agent hebdo"}`.
6a. **Republier l'app interactive** (après l'assembleur, et après 6b si 6b a changé des fichiers) : lire la version actuelle avec `get_artifact` (slug `17e609ac-f5af-4652-813d-edfae2d9a00b`), puis `publish_files` avec ce slug, `base_version` = cette version, `mode: "patch"` et une entrée par fichier de `_dashboard/` : `as: "data/<nom>.json"`, `path:` le chemin absolu du fichier. Ne pas renvoyer `index.html` sauf si `_app/index.html` a changé. Si la publication est refusée pour conflit, relire la version et réessayer une fois.
6b. **Formation et pistes (usages 1 et 2)** : si un chiffre cité dans `formation.json` a changé, le corriger. Relire `pistes.json` : retirer une piste que les nouvelles données contredisent, en ajouter une si un signal fort l'appelle, toujours avec ses preuves. Signaler ces changements dans le compte rendu.
7. Lire `data/users/<id>/check` et `runs` du dashboard s'ils existent et corriger une erreur évidente.
8. **Compte rendu dans le fil** (court, moins de 80 mots) : ce qui a changé (ancienne et nouvelle valeur), nombre de nouveaux signaux, et en tête tout signal `fort` (c'est l'alerte). Si rien n'a changé, le dire en une phrase.

## Indices de prix (onglet « Indices de prix »)
Après l'étape 5b et avant l'assembleur : `MI_BASE=$PWD/ python3 -I agent/indices_prix.py` (quelques secondes). Il lit `fiche-marche.json › indices_prix › produits` et écrit `<dossier>/indices-prix.json` : indice des prix des produits industriels de StatCan (Canada) et indice des prix à la production du BLS (États-Unis). La revente est permise avec mention de la source. Le BLS limite les appels par jour sans clé (`BLS_API_KEY`, gratuite) : si la limite est atteinte, le script garde les derniers indices américains relevés et le dit ; relancer le lendemain.

Les prix de magasin (Home Depot, Rona) restent **arrêtés** (décision de JAY, 21 déc. 2026) : leurs conditions interdisent l'extraction automatique et la reproduction. Ne pas relancer sans une entente écrite. Les anciens relevés sont seulement dans l'original privé.

## Chiffres non revendables
Règle (décision de JAY, 21 déc. 2026) : un chiffre reste chez le client seulement si sa source permet la revente (StatCan, ONU Comtrade, BLS, Banque mondiale, Eurostat) ou si l'organisme ou l'entreprise qui l'a produit l'annonce publiquement (communiqué, résultats, appel d'offres). Un fait d'actualité redit dans nos mots, avec le lien, reste permis ; les données, études et prévisions d'un éditeur, d'une association ou d'une firme de recherche, non. **En cas de doute, on retire.** Un nouvel organisme s'ajoute à `agent/non-revendables.json` (`organismes` et `motifs`).
L'app de JAY les montre ; les versions clients les sautent toutes seules. `agent/non-revendables.json` nomme les organismes, `agent/version_client.py` retire toute ligne qui les cite. À faire quand on écrit un texte qui s'appuie sur eux :
- ajouter à la ligne un champ `client` avec les champs à remplacer (ex. `"client": {"resume": "…"}`) et des chiffres officiels ; sans ce champ, la ligne disparaît chez le client. Un segment de `fiche-marche.json › segments_porteurs` suit la même règle, mais il doit toujours avoir sa version `client` ;
- mettre `"revente": false` si le chiffre est repris sans nommer sa source, et l'ajouter à `chiffres_repris` dans `agent/non-revendables-prive.json` (hors de GitHub).
Le `resume` de `marche.json` doit toujours avoir sa version client s'il les cite, avec sa traduction dans `client › traductions` : sinon la construction s'arrête. **Mettre à jour les champs `client` en même temps que les autres chiffres.**

## Envoyer des données vers le GitHub public
Le dossier privé du projet (`/mnt/project-files/market-intel/`) garde les données **complètes**, avec les organismes de `non-revendables.json`. Le dépôt public n'a que les données nettoyées (décision de JAY, 21 déc. 2026).
- **Du dossier privé vers GitHub** : copier les dossiers de marché et `agent/non-revendables-prive.json` dans un clone, puis `MI_BASE=$PWD/ python3 -I agent/version_publique.py`. Il retire les lignes non rediffusables, relance l'assembleur et s'arrête s'il en reste. Ensuite seulement, commiter.
- **De GitHub vers le dossier privé** : copier le code (`agent/`, `_app/`, `deploiement/`, `mcp-market-intel/`, `feuille-de-route/`), **jamais** les dossiers de marché ni `_dashboard/`, sinon l'app de JAY perd ces chiffres.
- L'original d'avant le nettoyage : dépôt privé `EINSTEINDATA/market-intel-mcp-original`, branche `original-avant-nettoyage-2026-12-21`.

## Pistes inter-piliers (gabarits)
Les règles vivent dans `fiche-marche.json › inter_piliers › regles` (types `substitution`, `attachement`, `portefeuille`). `agent/inter_piliers.py` (appelé par l'assembleur) en tire une piste par règle à chaque mise à jour, avec les indicateurs et les tendances de segments du moment comme preuves. Ne pas les recopier dans `pistes.json`. Ajouter une règle : `id`, `type`, `de`/`vers` (codes de segments) ou `orientation` (portefeuille), `titre`, `mecanisme`, `indicateurs` (ids), `segments` (ex. `COM.TPC`), `action`, `suivi`, `par_client` (ce qu'on chercherait avec des ventes), `code`, `horizon`, `priorite`.

## Noyau de fiabilité (principes de confiance)
`assembler.py` appelle `agent/fiabilite.py`, qui ajoute sans intervention : un score `qualite` (0 à 100, avec ses raisons) à chaque indicateur et série officielle, une `fourchette` à 80 % aux estimations et prévisions, une `prevision` naïve (période suivante) à chaque série, et `_dashboard/precision.json` (test rétrospectif du modèle naïf + suivi des prévisions passées, journalisées dans `<dossier>/previsions.json`). Ce qu'il faut fournir à la main :
- chaque ligne d'`indicateurs.json` a un champ `nature` : `mesure`, `sondage`, `estimation` ou `prevision` ;
- chaque piste de `pistes.json` a un champ `facteurs` : liste de `{facteur, poids (principal ou secondaire), preuve}`.
Ne jamais modifier `previsions.json` à la main : c'est l'historique qui prouve la précision.

## Moteur de prévision (marchés qui ont `prevision` dans leur fiche, aujourd'hui CVC)
Après l'étape 5b (séries publiées) et avant l'assembleur : `python3 -I agent/prevision.py CVC --collecter` (recharge 12 ans d'historique public dans `<dossier>/historique-long.json`, puis écrit `<dossier>/prevision.json`). Sans `--collecter`, il réutilise l'historique déjà gardé. Le moteur fait concourir 5 modèles (naïf, naïf saisonnier, moyennes 3 et 6 mois, moyenne 6 mois corrigée par les facteurs de la fiche), choisit sur 24 mois de test et juge sur les 18 suivants ; il ne garde un modèle que s'il bat le naïf. L'assembleur journalise ensuite sa prévision à 1 mois dans `previsions.json` (modèle `moteur : …`) pour la comparer au réel. Dans le compte rendu : le cumul prévu sur 6 mois et la variation vs l'an dernier, et dire si le modèle retenu a changé. Ajouter un facteur : une entrée dans `prevision › facteurs` (`calcul` : `elan` ou `ecart_12m`), relancer, et ne le garder que si l'erreur de test baisse.

## Prévision à l'article (marchés qui ont `ventes-articles/config.json`, aujourd'hui CVC)
Après `prevision.py` et avant l'assembleur : `python3 -I agent/prevision_articles.py CVC`. Il lit `ventes-articles/prive/` (export ERP réel : `ventes.csv` + `catalogue.csv`, ignoré par git) ou, à défaut, `exemple/` (fictif, régénéré par `agent/exemple_ventes_articles.py`). Il utilise `historique-long.json` pour la tendance publique de chaque famille (`moteurs_familles` dans config.json). Avec des données réelles, l'assembleur écrit `_dashboard/articles-prive.json` (ignoré par git) : ne jamais copier ces chiffres dans un fichier publié. Si les en-têtes de l'ERP diffèrent, les indiquer dans `colonnes` de config.json. Dans le compte rendu : articles à commander, surstocks, et les familles dont la prévision s'écarte de la tendance publique.

Après `prevision.py` et avant l'assembleur : `MI_BASE=$PWD/ python3 -I agent/modele_segment.py --collecter` (recharge les séries de chaque segment de `segments_porteurs` dans `<dossier>/historique-segments.json` : 12 ans mensuels, 15 ans annuels pour Comtrade ; ~6 min à cause du débit de Comtrade, qui peut renvoyer 429 : relancer, il complète). Sans `--collecter`, il réutilise l'historique gardé (~40 s pour tous les marchés). Réglages facultatifs dans la fiche : `modelisation` (`horizon_mois`, `horizon_ans`, `origines_test`, `origines_selection`, `niveau_fourchette`, `geo`). Le script tient aussi le journal des prévisions (`<dossier>/memoire-modeles.json`, à commiter, ne pas éditer à la main ; l'effacer fait repartir d'un rejeu des 12 derniers mois) : chaque prévision est notée quand le réel sort. Dans le compte rendu : les segments dont le modèle retenu a changé, ceux où plus aucun modèle ne bat le naïf, et les alertes du journal (erreur réelle 50 % au-dessus du test, ou moins de 60 % des réels dans la fourchette).

## Règles
- Chaque chiffre a une URL source. Aucune estimation présentée comme un fait.
- Ne pas modifier la structure (niveaux, codes) sans l'accord de JAY.
- Si une source est inaccessible, le noter dans le compte rendu et continuer.

## Ajouter un nouveau marché
Un client le demande avec le bouton « Demander un marché » de l'app ; JAY reçoit un texte avec une ligne `SIGMA-MARCHE:`.
1. Coller le texte dans `demandes/<date>.txt` (dossier ignoré par git : ne jamais commiter une demande de client).
2. Aperçu, rien n'est écrit : `python3 -I mcp-market-intel/server.py --demande demandes/<date>.txt`. Chercher un code manquant avec l'outil `chercher_scian`. Sans demande écrite : outil `creer_marche`.
3. **Faire approuver par JAY** le code du marché (3 lettres), les segments et les types de clients.
4. Créer : la même commande suivie de `BOI ecrire`. Elle fait le dossier, les segments (SCIAN, NAICS, NACE), les séries testées, les cartes et une formation de base. En cas d'échec, rien n'est gardé. Codes SH (importations) : champ `sh` d'un segment dans `creer_marche`.
5. Lancer l'assembleur, puis republier l'app (étape 6a). Le marché apparaît « En préparation ». Tant que ce statut est là, `--export` refait seul segments, cartes et résumé.
6. Rechercher acteurs, signaux et pistes (étapes 2 à 5), écrire les verdicts de `segments_porteurs`, faire valider par JAY, puis retirer `statut` de `marche.json`.
Refaire le catalogue des codes une fois par an : `python3 -I mcp-market-intel/server.py --scian`.
