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
| 5c. Prix | Prix en tablette des détaillants, $/W, écart à la médiane de la catégorie, alerte à -5 % (CVC) | `agent/prix.py`, `chauffage-cvac-canada/prix.json` |
| 5e. Prévision | Moteur de prévision à 6 mois sur séries publiques : 5 modèles testés à origine glissante, retenu seulement s'il bat le naïf, fourchette à 80 % vérifiée (CVC : 38 % plus précis que le naïf au Canada, 39 % au Québec) | `agent/prevision.py` → `<marché>/prevision.json` |
| 5f. Modèle par segment | Pour chaque série d'un segment : diagnostic (saison, tendance, volatilité, longueur, zéros), seuls les modèles adaptés concourent (naïf saisonnier, dérive, lissage simple, Holt amorti, Holt-Winters, thêta, AR, Croston, combinaison), retenu seulement s'il bat le naïf en test. 9 séries mensuelles sur 10 battent le naïf (thermostats : Holt-Winters, 53 % plus précis) | `agent/modele_segment.py` → `<marché>/modeles-segments.json` → onglet Modèles par segment |
| 5g. Tes données en direct | Dans l'onglet Modèles par segment, une entreprise de tout secteur glisse son export de ventes (Excel .xlsx lu directement, CSV ou cellules collées ; colonnes détectées puis modifiables) : le même moteur, porté en JavaScript, diagnostique chaque segment, fait concourir les modèles admis et prévoit 6 mois, dans le navigateur (rien n'est envoyé). La trajectoire montre le modèle qui aurait été retenu tous les 6 mois à mesure que les données arrivent | `_app/index.html` (objet `ME`), exemple `_dashboard/ventes-exemple.csv` |
| 5h. Ventes par projets | Si l'export contient le statut des soumissions (gagnée, perdue, en cours / potentielle) et leur numéro : seules les gagnées comptent comme ventes ; les grosses commandes (5 % les plus grosses, seuil modifiable) sont séparées des ventes courantes et chaque part a son propre modèle, avec l'erreur d'un bloc vs en deux parts sur les mêmes mois de test ; taux de gain par segment et par taille ; carnet des soumissions récentes × taux de transformation final mesuré sur les cohortes mûres (y compris celles jamais fermées), moins ce qui est déjà gagné | `_app/index.html` (`upProj`, `upProjRun`) |
| 5i. Manufacturier ou distributeur | Au dépôt, le type d'entreprise est deviné (statut de soumission → manufacturier ; plus de 60 segments ou articles → distributeur) et modifiable. Manufacturier : horizon 6 mois, modèles jugés sur le total de l'horizon (planifier la production), grosses commandes séparées (5 %), indicateurs publics avancés de 1 à 9 mois. Distributeur : horizon 3 mois, jugés mois par mois (réapprovisionner), Croston dès 20 % de mois sans vente, grosses commandes au-delà de 1 % et seulement avec un statut, indicateurs coïncidents de 0 à 3 mois | `_app/index.html` (`UPTY`, `upDevine`, `upLead`) |
| 5f. Prévision à l'article | Prévision de chaque article (SKU) sur 6 mois à partir d'un export ERP (CSV) : 6 modèles par article dont la saisonnalité de la famille et la tendance du marché public, ABC, profil de demande, point de commande selon stock et délai. Démo sur données fictives ; les vraies ventes vont dans `ventes-articles/prive/`, ignoré par git | `agent/prevision_articles.py` → `<marché>/ventes-articles/<exemple\|prive>/prevision-articles.json` |
| 5d. Inter-piliers | Pistes générées à partir de règles de substitution, d'attachement et de portefeuille (CVC) | `agent/inter_piliers.py` |
| 6. Usages | Formation (modules, glossaire, quiz), pistes d'action avec preuves, comparaisons entre pays (base 100) | dashboard |

Mise à jour **à la demande** (procédure : `agent/procedure-maj-hebdo.md`). Feuille de route en 7 phases et
journal de construction : `feuille-de-route/index.html`.

## Essayer

```bash
pip install mcp
python mcp-market-intel/server.py --test                       # teste les sources en direct
python mcp-market-intel/server.py --segment PAP "boîtes" 322211 # ajoute un segment relié au SCIAN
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

## English

A market-intelligence app that runs **upstream to downstream**: it pulls data from official statistics
agencies (Statistics Canada, Eurostat, US Census, IBGE Brazil, UN Comtrade, World Bank) through an MCP server, structures it by market
(sector › market › vertical › segment, ISO 3166 geography), and turns it into a **training** dashboard for new
hires and **prescriptive action items** backed by evidence. Segments can be added on demand and are linked to
NAICS/SCIAN (North America), NACE (EU) and ISIC (UN, the pivot for emerging markets in Asia and Latin America)
codes, so comparisons work across countries.

Built by Jérôme Potvin ([Sigma Analytics](https://einsteindata.github.io/jeromepotvin/sigma.html)) with Claude.
