"""Radar d'approvisionnement : d'où viennent les importations (ou à qui l'on vend), concentration,
prix implicite au kilo et pénétration des importations, segment par segment.

Sources croisées : ONU Comtrade (commerce par code SH et par pays partenaire, annuel, $US),
Banque mondiale (taux de change officiel $CA par $US) et Statistique Canada (ventes des fabricants
canadiens du segment, via le concept seg_* de series.json).

Réglages : section « radar » de chaque fiche-marche.json, par exemple
  "radar": {"pays": "CA", "annees": [2019, 2022, 2023, 2024, 2025],
            "produits": [{"segment": "TRF", "libelle": "Transformateurs", "sh": "8504", "flux": "M",
                          "concept_fabrication": "seg_transformateurs"}]}

Usage (lancé à part, comme prevision.py, avant l'assembleur) :
  python3 -I agent/radar.py            # tous les marchés qui ont une section radar
  python3 -I agent/radar.py DME CDD    # seulement ces marchés
Écrit <dossier du marché>/radar.json ; l'assembleur le fusionne dans _dashboard/radar.json.
Appels Comtrade mis en cache par (pays, SH, flux, année) : un même produit sert plusieurs marchés."""
import datetime, json, os, sys, time

BASE = os.environ.get('MI_BASE', '/mnt/project-files/market-intel/')
sys.path.insert(0, os.path.join(BASE, 'mcp-market-intel'))
from connecteurs import comtrade, banque_mondiale  # noqa: E402

SEUIL_DEPENDANCE = 50    # % : un seul pays fournit plus de la moitié
SEUIL_CHINE = 20         # % : exposition notable à la Chine
SEUIL_HHI = 2500         # indice : marché très concentré (règle des autorités de la concurrence)
SEUIL_PRIX = 10          # % : hausse du prix implicite au kilo sur un an
_cache = {}
MIN_ALERTE_MUSD = 10     # pas d'alerte sur un flux trop petit pour peser
NOMS = {'US': 'États-Unis', 'CN': 'Chine', 'MX': 'Mexique', 'JP': 'Japon', 'DE': 'Allemagne', 'IT': 'Italie', 'FR': 'France',
        'VN': 'Vietnam', 'KR': 'Corée du Sud', 'TW': 'Taïwan', 'TH': 'Thaïlande', 'MY': 'Malaisie', 'PH': 'Philippines',
        'IN': 'Inde', 'ID': 'Indonésie', 'GB': 'Royaume-Uni', 'ES': 'Espagne', 'SE': 'Suède', 'FI': 'Finlande', 'AT': 'Autriche',
        'CH': 'Suisse', 'NL': 'Pays-Bas', 'BE': 'Belgique', 'PL': 'Pologne', 'CZ': 'Tchéquie', 'HU': 'Hongrie', 'TR': 'Turquie',
        'BR': 'Brésil', 'CL': 'Chili', 'IL': 'Israël', 'SG': 'Singapour', 'HK': 'Hong Kong', 'DK': 'Danemark', 'NO': 'Norvège',
        'IE': 'Irlande', 'PT': 'Portugal', 'RO': 'Roumanie', 'SK': 'Slovaquie', 'SI': 'Slovénie', 'AU': 'Australie',
        'NZ': 'Nouvelle-Zélande', 'ZA': 'Afrique du Sud', 'EG': 'Égypte', 'SA': 'Arabie saoudite', 'AE': 'Émirats arabes unis',
        'KH': 'Cambodge', 'BD': 'Bangladesh', 'PK': 'Pakistan', 'LK': 'Sri Lanka', 'CO': 'Colombie', 'AR': 'Argentine',
        'PE': 'Pérou', 'UY': 'Uruguay', 'CR': 'Costa Rica', 'DO': 'Rép. dominicaine', 'TN': 'Tunisie', 'MA': 'Maroc'}


def _lignes(pays, sh, flux, an):
    k = (pays, sh, flux, an)
    if k not in _cache:
        d = comtrade._annee(comtrade.code_m49(pays), sh, flux, an, partenaire=None)
        _cache[k] = [r for r in d if r.get('motCode') in (0, None) and r.get('customsCode') in ('C00', None)
                     and r.get('partner2Code') in (0, None)]
        time.sleep(1.2)                       # l'API publique limite le débit
    return _cache[k]


def _annee(pays, sh, flux, an):
    d = _lignes(pays, sh, flux, an)
    if not d:
        return None
    par = comtrade._pays()[1]
    tot = next((r['primaryValue'] for r in d if r['partnerCode'] == 0), None)
    rows = [r for r in d if r['partnerCode'] != 0 and r.get('primaryValue')]
    if not tot or not rows:
        return None
    parts = sorted(({'iso2': par.get(r['partnerCode'], (None,))[0] or str(r['partnerCode']),
                     'pays': NOMS.get(par.get(r['partnerCode'], (None,))[0], par.get(r['partnerCode'], (None, str(r['partnerCode'])))[1]),
                     'part_pct': round(100 * r['primaryValue'] / tot, 1), 'valeur_musd': round(r['primaryValue'] / 1e6, 1)}
                    for r in rows), key=lambda x: -x['part_pct'])
    hhi = round(sum((r['primaryValue'] / tot) ** 2 for r in rows) * 10000)
    pese = [r for r in rows if r.get('netWgt')]          # prix au kilo : seulement les lignes qui donnent un poids
    v_pese = sum(r['primaryValue'] for r in pese)
    usd_kg = round(v_pese / sum(r['netWgt'] for r in pese), 2) if pese and v_pese / tot >= 0.5 else None
    return {'annee': an, 'total_musd': round(tot / 1e6, 1), 'hhi': hhi, 'usd_kg': usd_kg,
            'couverture_poids_pct': round(100 * v_pese / tot) if pese else 0,
            'chine_pct': next((p['part_pct'] for p in parts if p['iso2'] == 'CN'), 0.0),
            'top': parts[:8]}


def _taux(pays):
    """$ local par $US, annuel (Banque mondiale PA.NUS.FCRF). Dernière valeur connue reportée aux années suivantes."""
    if pays == 'US':
        return {}, None
    r = banque_mondiale.serie({'indicateur': 'PA.NUS.FCRF'}, pays, 15)
    return ({int(p['periode']): p['valeur'] for p in r['points']}, r['url']) if r else ({}, None)


def _fabrication(concept, pays):
    """Ventes annuelles des fabricants du pays (k$ locaux), années complètes seulement."""
    if not concept:
        return {}, None
    import server                                       # le serveur MCP sait lire chaque concept
    h = server.historique(concept, pays, 144)
    if 'erreur' in h:
        return {}, None
    an = {}
    for p in h['points']:
        if p['valeur'] is not None:
            an.setdefault(int(p['periode'][:4]), []).append(p['valeur'])
    return {a: sum(v) for a, v in an.items() if len(v) == 12}, h.get('source')


def produit(cfg, pays, annees):
    sh, flux = str(cfg['sh']), cfg.get('flux', 'M')
    serie = [x for x in (_annee(pays, sh, flux, a) for a in annees) if x]
    if not serie:
        return {**cfg, 'erreur': 'aucune donnée Comtrade pour ce produit'}
    der, pre = serie[-1], (serie[-2] if len(serie) > 1 else None)
    base = next((x for x in serie if x['annee'] == 2022), serie[0])
    out = {**cfg, 'flux': flux, 'pays_declarant': pays, 'annees': serie, 'derniere_annee': der['annee'],
           'source': f'https://comtradeplus.un.org/TradeFlow?Frequency=A&Flows={flux}&CommodityCodes={sh}'
                     f'&Reporters={comtrade.code_m49(pays)}',
           'variation_chine_pts': round(der['chine_pct'] - base['chine_pct'], 1), 'annee_reference': base['annee']}
    # prix implicite : variation sur un an et depuis la première année qui a un poids
    kg = [x for x in serie if x['usd_kg']]
    if len(kg) >= 2:
        out['prix_kg_depuis'] = {'annee': kg[0]['annee'], 'variation_pct': round(100 * (kg[-1]['usd_kg'] / kg[0]['usd_kg'] - 1), 1)}
        if kg[-2]['annee'] == kg[-1]['annee'] - 1:
            out['prix_kg_1an_pct'] = round(100 * (kg[-1]['usd_kg'] / kg[-2]['usd_kg'] - 1), 1)
    # pénétration : importations converties en $ locaux ÷ ventes des fabricants du pays
    if flux == 'M' and cfg.get('concept_fabrication'):
        fab, src_fab = _fabrication(cfg['concept_fabrication'], pays)
        tx, src_tx = _taux(pays)
        pen = []
        for x in serie:
            t = tx.get(x['annee']) or (tx[max(tx)] if tx and x['annee'] > max(tx) else None)
            if pays == 'US':
                t = 1.0
            if t and x['annee'] in fab:
                pen.append({'annee': x['annee'], 'importations_m': round(x['total_musd'] * t, 1),
                            'fabrication_m': round(fab[x['annee']] / 1000, 1), 'taux': round(t, 4),
                            'taux_estime': x['annee'] not in tx and pays != 'US',
                            'ratio': round(x['total_musd'] * t / (fab[x['annee']] / 1000), 2)})
        if pen:
            out['penetration'] = pen
            out['sources_penetration'] = [s for s in (src_fab, src_tx) if s]
    out['alertes'] = alertes(out, der, pre)
    return out


def _n(v, d=1):
    return f"{v:.{d}f}".replace('.', ',')


def alertes(p, der, pre):
    a, lib, vend = [], p['libelle'], p['flux'] == 'X'
    t1 = der['top'][0]
    if der['total_musd'] < MIN_ALERTE_MUSD:
        return a
    dep = t1['part_pct'] >= SEUIL_DEPENDANCE
    if dep:
        a.append({'niveau': 'fort', 'texte': f"{lib} : {_n(t1['part_pct'])} % {'de nos exportations vont' if vend else 'des importations viennent'} "
                  f"d'un seul pays ({t1['pays']}, {der['annee']})."
                  + (f" Part de la Chine depuis {p['annee_reference']} : {'+' if p['variation_chine_pts'] >= 0 else ''}{_n(p['variation_chine_pts'])} pts." if t1['iso2'] == 'CN' else '')})
    if not vend and der['chine_pct'] >= SEUIL_CHINE and not (dep and t1['iso2'] == 'CN'):
        a.append({'niveau': 'moyen', 'texte': f"{lib} : la Chine fournit {_n(der['chine_pct'])} % des importations ({der['annee']}), "
                  f"{'+' if p['variation_chine_pts'] >= 0 else ''}{_n(p['variation_chine_pts'])} pts depuis {p['annee_reference']}. Exposition aux surtaxes."})
    if der['hhi'] >= SEUIL_HHI:
        a.append({'niveau': 'moyen', 'texte': f"{lib} : {'clients' if vend else 'fournisseurs'} très concentrés (HHI {der['hhi']}, très concentré au-delà de 2 500)."})
    if p.get('prix_kg_1an_pct') is not None and p['prix_kg_1an_pct'] >= SEUIL_PRIX:
        a.append({'niveau': 'fort', 'texte': f"{lib} : prix implicite à l'importation +{_n(p['prix_kg_1an_pct'])} % sur un an ({_n(der['usd_kg'], 2)} $US/kg)."})
    if pre and pre['top'] and der['top'][0]['iso2'] != pre['top'][0]['iso2']:
        a.append({'niveau': 'moyen', 'texte': f"{lib} : {der['top'][0]['pays']} passe premier {'client' if vend else 'fournisseur'} devant {pre['top'][0]['pays']}."})
    return a


def main(codes):
    faits = []
    for d in sorted(os.listdir(BASE)):
        f = os.path.join(BASE, d, 'fiche-marche.json')
        m = os.path.join(BASE, d, 'marche.json')
        if not (os.path.exists(f) and os.path.exists(m)):
            continue
        cfg = json.load(open(f)).get('radar')
        code = json.load(open(m))['code']
        if not cfg or (codes and code not in codes):
            continue
        pays = cfg.get('pays', 'CA')
        annees = cfg.get('annees') or list(range(datetime.date.today().year - 6, datetime.date.today().year))
        prods = [produit(p, pays, annees) for p in cfg['produits']]
        out = {'marche': code, 'pays': pays, 'genere_le': datetime.date.today().isoformat(),
               'methode': "Parts par pays et HHI : ONU Comtrade (valeurs $US). Prix implicite = valeur ÷ poids net des lignes "
                          "qui déclarent un poids (au moins 50 % de la valeur). Pénétration = importations converties au taux "
                          "annuel de la Banque mondiale ÷ ventes des fabricants canadiens (StatCan). Les codes SH sont plus larges "
                          "que les segments : lire les ratios comme des tendances.",
               'produits': prods}
        json.dump(out, open(os.path.join(BASE, d, 'radar.json'), 'w'), ensure_ascii=False, indent=1)
        faits.append((code, len(prods), sum(len(p.get('alertes', [])) for p in prods)))
        print(code, 'produits', len(prods), 'alertes', faits[-1][2], flush=True)
    return faits


if __name__ == '__main__':
    main(set(sys.argv[1:]))
