# Market Intel MCP : de la source officielle à la décision

*English below.*

Une app de market intelligence qui va **de l'amont à l'aval** : elle tire les données de sources
statistiques officielles, les structure par marché, puis les transforme en tableau de bord de
**formation** (un nouvel employé apprend son marché) et en **pistes d'action** prescriptives.

Projet réalisé par Jérôme Potvin ([Sigma Analytique](https://einsteindata.github.io/jeromepotvin/sigma.html))
avec Claude (agents + MCP).

## Le flux

| Étape | Amont → aval | Où |
|---|---|---|
| 1. Sources | StatCan (WDS), Eurostat (JSON-stat), US Census (EITS), IBGE Brésil, ONU Comtrade, Banque mondiale, Environnement Canada (degrés-jours) | `mcp-market-intel/connecteurs/` |
| 2. Accès | Serveur MCP « market-intel-data » : 12 outils (séries, historique long, concordance SCIAN/NAICS/NACE/CITI, ajout de segment, commerce mondial par produit, questions en français) | `mcp-market-intel/server.py` |
| 3. Structure | Taxonomie secteur › marché › vertical › segment ; géographie ISO 3166 pays › province › ville | `*/fiche-marche.json`, `mcp-market-intel/pays.json` |
| 4. Fiches de marché | Un dossier par marché : indicateurs, segments, acteurs, signaux, historique, formation, pistes | `distribution-electrique-canada/`, `solaire-stockage-canada/`, `pates-papier-canada/`, `chauffage-cvac-canada/`, `centres-donnees-canada/` |
| 5. Assemblage | Fusion des fiches en jeux de données du dashboard | `agent/assembler.py` → `_dashboard/` |
| 5b. Fiabilité | Score de qualité (0 à 100) sur chaque chiffre, fourchettes à 80 %, explication des pistes par facteur, historique de précision (modèle naïf testé, prévisions suivies) | `agent/fiabilite.py` → `_dashboard/precision.json` |
| 5c. Indices de prix | Indices officiels des prix à la sortie de l'usine (StatCan, U.S. BLS), variation sur un mois et un an, courbe de 3 ans | `agent/indices_prix.py`, `<marché>/indices-prix.json` |
| 5e. Prévision | Moteur de prévision à 6 mois sur séries publiques : 5 modèles testés à origine glissante, retenu seulement s'il bat le naïf, fourchette à 80 % vérifiée (CVC : 38 % plus précis que le naïf au Canada, 39 % au Québec) | `agent/prevision.py` → `<marché>/prevision.json` |
| 5f. Modèle par segment | Pour chaque série d'un segment : diagnostic (saison, tendance, volatilité, longueur, zéros), seuls les modèles adaptés concourent (naïf saisonnier, dérive, lissage simple, Holt amorti, Holt-Winters, thêta, AR, Croston, combinaison), retenu seulement s'il bat le naïf en test. 9 séries mensuelles sur 10 battent le naïf (thermostats : Holt-Winters, 53 % plus précis) | `agent/modele_segment.py` → `<marché>/modeles-segments.json` → page Prévoir tes ventes |
| 5g. Tes données en direct | Dans l'page Prévoir tes ventes, une entreprise de tout secteur glisse son export de ventes (Excel .xlsx lu directement, CSV ou cellules collées ; colonnes détectées puis modifiables) : le même moteur, porté en JavaScript, diagnostique chaque segment, fait concourir les modèles admis et prévoit 6 mois, dans le navigateur (rien n'est envoyé). La trajectoire montre le modèle qui aurait été retenu tous les 6 mois à mesure que les données arrivent | `_app/index.html` (objet `ME`), exemple `_dashboard/ventes-exemple.csv` |
| 5h. Ventes par projets | Si l'export contient le statut des soumissions (gagnée, perdue, en cours / potentielle) et leur numéro : seules les gagnées comptent comme ventes ; les grosses commandes (5 % les plus grosses, seuil modifiable) sont séparées des ventes courantes et chaque part a son propre modèle, avec l'erreur d'un bloc vs en deux parts sur les mêmes mois de test ; taux de gain par segment et par taille ; carnet des soumissions récentes × taux de transformation final mesuré sur les cohortes mûres (y compris celles jamais fermées), moins ce qui est déjà gagné | `_app/index.html` (`upProj`, `upProjRun`) |
| 5i. Manufacturier ou distributeur | Au dépôt, le type d'entreprise est deviné (statut de soumission → manufacturier ; plus de 60 segments ou articles → distributeur) et modifiable. Manufacturier : horizon 6 mois, modèles jugés sur le total de l'horizon (planifier la production), grosses commandes séparées (5 %), indicateurs publics avancés de 1 à 9 mois. Distributeur : horizon 3 mois, jugés mois par mois (réapprovisionner), Croston dès 20 % de mois sans vente, grosses commandes au-delà de 1 % et seulement avec un statut, indicateurs coïncidents de 0 à 3 mois | `_app/index.html` (`UPTY`, `upDevine`, `upLead`) |
| 5j. Autodidacte (journal des prévisions) | À chaque mise à jour, le concours est refait avec le dernier mois : le choix du modèle se réapprend seul. En plus, chaque prévision faite est gardée et notée quand le réel sort : erreur réelle de chaque modèle, part des réels dans la fourchette, trajectoire du modèle retenu, alerte si l'erreur réelle dépasse de 50 % celle du test ou si moins de 60 % des réels tombent dans la fourchette. Sans journal, l'app rejoue les 12 derniers mois pour démarrer. Séries publiques : `<marché>/memoire-modeles.json`. Ventes déposées : journal dans le navigateur (localStorage), comparé au dépôt suivant, bouton « Oublier ». Testé sur 31 séries et 36 mois rejoués : changer de modèle ou élargir la fourchette d'après l'erreur réelle empirait la prévision (13,2 % contre 13,0 % ; couverture 75 % contre 81 %), donc le journal mesure et alerte sans modifier la prévision | `agent/modele_segment.py` (`apprendre`, `noter`, `bilan`, `autodidacte`), `_app/index.html` (`ME.autodidacte`, `upAppHTML`) |
| 5f. Prévision à l'article | Prévision de chaque article (SKU) sur 6 mois à partir d'un export ERP (CSV) : 6 modèles par article dont la saisonnalité de la famille et la tendance du marché public, ABC, profil de demande, point de commande selon stock et délai. Démo sur données fictives ; les vraies ventes vont dans `ventes-articles/prive/`, ignoré par git | `agent/prevision_articles.py` → `<marché>/ventes-articles/<exemple\|prive>/prevision-articles.json` |
| 5d. Inter-piliers | Pistes générées à partir de règles de substitution, d'attachement et de portefeuille (CVC) | `agent/inter_piliers.py` |
| 5k. Marché demandé par un client | Formulaire « Demander un marché » (recherche de codes SCIAN en mots simples, chiffres disponibles affichés tout de suite), puis une commande qui crée le marché et ses segments, après approbation | `_app/index.html` (`demande`), `mcp-market-intel/marches.py` |
| 5l. Visite guidée et aide | Bulles pas à pas à la première visite, « Explique-moi cette page » sur chaque page, mots techniques expliqués d'un clic (FR/EN). Nouvel onglet : ajouter ses étapes dans `PAGES` | `_app/index.html` (`VISITE`, `PAGES`, `LEX`) |
| 6. Usages | Formation (modules, glossaire, quiz), pistes d'action avec preuves, comparaisons entre pays (base 100) | dashboard |

Mise à jour **à la demande** (procédure : `agent/procedure-maj-hebdo.md`). Feuille de route en 7 phases et
journal de construction : `feuille-de-route/index.html`.

## Essayer

```bash
pip install mcp
python mcp-market-intel/server.py --test                       # teste les sources en direct
python mcp-market-intel/server.py --segment PAP "boîtes" 322211 # ajoute un segment relié au SCIAN
python mcp-market-intel/server.py --demande demande.txt         # aperçu d'un marché demandé (ajouter « BOI ecrire » pour le créer)
python mcp-market-intel/test_marches.py                         # tests, sans réseau
```
Les données américaines exigent une clé gratuite US Census dans la variable `CENSUS_API_KEY`
(jamais dans le dépôt). Installation dans Claude Desktop : `_installation/INSTALLER.md`.

## Marchés inclus

- **DME** : grossistes en matériel électrique, Canada (SCIAN 4161)
- **SOL** : solaire et stockage, Canada
- **CVC** : chauffage électrique et CVAC, Canada (SCIAN 3334 et 41612 ; 10 segments de produits, les « piliers » de MARKET_APP, et 5 verticaux clients)
- **PAP** : pâtes et papier, Canada vs Finlande, Suède, Allemagne, France (SCIAN 322, 3222)

**Marchés émergents** : la CITI (ONU) sert de pivot. Le Brésil a sa production par industrie (IBGE) ; tous les pays
(Chine, Inde, Indonésie, Chili, Mexique...) ont le commerce par produit (ONU Comtrade, codes SH) et le macro (Banque mondiale).
Ex. : `commerce_mondial(4703, BR, X)` montre que la Chine achète 45 % de la pâte kraft brésilienne.

Les pistes d'action sont des analyses générées par IA à valider ; les chiffres viennent des sources citées.

---

## Où est l'original

Le 21 décembre 2026, les chiffres d'Électro-Fédération Canada (EFC) et de HRAI et les anciens prix de Home Depot et
de Rona ont été retirés de ce dépôt public, parce qu'on n'a pas le droit de les rediffuser. Les chiffres d'IBISWorld, de NEMA, de Mordor Intelligence, de
Wood Mackenzie et de DC Market Insights l'ont été ensuite, pour la même raison, et remplacés par des séries officielles
ou des annonces publiques. Le reste n'a pas changé.

- **Original complet** : dépôt privé `EINSTEINDATA/market-intel-mcp-original` (réservé à JAY). La version d'avant le
  nettoyage y est la branche `original-avant-nettoyage-2026-12-21`.
- **Copie de secours** : dossier privé du projet, `market-intel-original/2026-12-21/`.
- **Données complètes à jour** : dossier privé du projet, `market-intel/`. Avant d'envoyer des données ici, lancer
  `agent/version_publique.py` (voir `agent/procedure-maj-hebdo.md`).

## English

A market-intelligence app that runs **upstream to downstream**: it pulls data from official statistics
agencies (Statistics Canada, Eurostat, US Census, IBGE Brazil, UN Comtrade, World Bank) through an MCP server, structures it by market
(sector › market › vertical › segment, ISO 3166 geography), and turns it into a **training** dashboard for new
hires and **prescriptive action items** backed by evidence. Segments can be added on demand and are linked to
NAICS/SCIAN (North America), NACE (EU) and ISIC (UN, the pivot for emerging markets in Asia and Latin America)
codes, so comparisons work across countries.

Built by Jérôme Potvin ([Sigma Analytics](https://einsteindata.github.io/jeromepotvin/sigma.html)) with Claude.
