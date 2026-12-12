# Installer « market-intel-data » sur ton poste (10 minutes)

Ce que ça donne : dans Claude Desktop, tu poses tes questions en français sur tes marchés
(« Quels sont les signaux forts en pâtes et papier ? », « Compare les ventes SCIAN 322 du Québec et de l'Ontario »)
et Claude répond avec les données officielles (StatCan, Eurostat, US Census, Banque mondiale), sources citées.

## 1. Python
- Windows : installer Python 3.12 depuis python.org (cocher « Add Python to PATH »).
- Mac : `brew install python` ou l'installeur de python.org.
- Vérifier dans un terminal : `python --version` (3.10 ou plus).

## 2. La librairie MCP
`pip install mcp`

## 3. Le dossier
Dézipper market-intel.zip dans Documents. Tu obtiens Documents/market-intel/ (garder tout le dossier :
le serveur lit les dossiers de marché qui sont à côté de lui).

Test : `python Documents/market-intel/mcp-market-intel/server.py --test`

## 4. Brancher dans Claude Desktop
Réglages › Développeur › Modifier la config, puis ajouter (adapter le chemin) :

```json
{
  "mcpServers": {
    "market-intel-data": {
      "command": "python",
      "args": ["C:/Users/TON_NOM/Documents/market-intel/mcp-market-intel/server.py"],
      "env": { "CENSUS_API_KEY": "colle-ta-cle-ici" }
    }
  }
}
```
La clé Census reste sur ton poste seulement (ne la colle jamais dans un fil ou un fichier partagé).
Sans clé, tout fonctionne sauf les données américaines.

## 5. Redémarrer Claude Desktop et tester
« Avec market-intel-data, quels marchés sont disponibles ? »

Coût : aucun. Les API sont gratuites et le serveur tourne sur ton poste.
