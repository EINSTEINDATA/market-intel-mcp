"""Indices de prix (noyau) : est-ce que les prix montent ou baissent dans ce marché ?

Lancé à part, avant l'assembleur : python3 -I agent/indices_prix.py [CODE …]   (dans un clone : MI_BASE=$PWD/)
Lit fiche-marche.json › indices_prix › produits ; écrit <marché>/indices-prix.json (37 mois par indice).

Sources officielles et revendables, avec mention : Statistique Canada (indice des prix des produits industriels)
et U.S. Bureau of Labor Statistics (indice des prix à la production). Ce sont des prix à la sortie de l'usine,
pas des prix en magasin. Un produit de la fiche : {id, segment, libelle, libelle_en, statcan: {pid, membre}, bls: "PCU…"}.
Tous les indices du BLS partent en un seul appel : la limite sans clé est de 25 appels par jour.
"""
import datetime
import json
import os
import sys

BASE = os.environ.get('MI_BASE', os.path.dirname(os.path.dirname(os.path.abspath(__file__))) + '/')
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'mcp-market-intel'))
from connecteurs._http import appel  # noqa: E402

N = 37  # 3 ans et un mois : la variation sur un an et une courbe lisible
STATCAN = 'https://www150.statcan.gc.ca/t1/wds/rest/getDataFromCubePidCoordAndLatestNPeriods'
BLS = 'https://api.bls.gov/publicAPI/v2/timeseries/data/'


def lire_statcan(cles):
    """{(pid, membre): points}. Une réponse par demande, repérée par sa coordonnée."""
    out = {}
    if not cles:
        return out
    corps = [{'productId': p, 'coordinate': f'1.{m}' + '.0' * 8, 'latestN': N} for p, m in cles]
    for r in appel(STATCAN, 'POST', corps):
        if r.get('status') != 'SUCCESS':
            continue
        o = r['object']
        pts = [{'periode': x['refPer'][:7], 'valeur': float(x['value'])} for x in o['vectorDataPoint'] if x.get('value') is not None]
        out[(o['productId'], int(o['coordinate'].split('.')[1]))] = pts
    return out


def lire_bls(ids):
    out, an = {}, datetime.date.today().year
    for i in range(0, len(ids), 25):
        corps = {'seriesid': ids[i:i + 25], 'startyear': str(an - 4), 'endyear': str(an)}
        if os.environ.get('BLS_API_KEY'):
            corps['registrationkey'] = os.environ['BLS_API_KEY']
        rep = appel(BLS, 'POST', corps)
        if rep.get('status') != 'REQUEST_SUCCEEDED':
            raise RuntimeError('BLS : ' + ' '.join(rep.get('message', []))[:200])
        for s in rep['Results']['series']:
            out[s['seriesID']] = sorted(({'periode': f"{d['year']}-{d['period'][1:]}", 'valeur': float(d['value'])}
                                         for d in s['data'] if d['period'].startswith('M') and d['period'] != 'M13'
                                         and d['value'] not in ('-', '')), key=lambda p: p['periode'])[-N:]
    return out


def recul(periode, mois):
    a, m = map(int, periode.split('-'))
    k = a * 12 + m - 1 - mois
    return f'{k // 12}-{k % 12 + 1:02d}'


def variation(pts, mois):
    """Variation en % avec le même indice « mois » plus tôt ; None si ce mois-là manque."""
    v = {p['periode']: p['valeur'] for p in pts}
    avant = v.get(recul(pts[-1]['periode'], mois))
    return round((pts[-1]['valeur'] / avant - 1) * 100, 1) if avant else None


def ligne(code, p, geo, agence, ref, source, pts):
    return {'marche': code, 'id': p['id'], 'segment': p.get('segment'), 'libelle': p['libelle'], 'libelle_en': p['libelle_en'],
            'geo': geo, 'agence': agence, 'ref': ref, 'source': source, 'periode': pts[-1]['periode'], 'valeur': pts[-1]['valeur'],
            'var_1_mois_pct': variation(pts, 1), 'var_12_mois_pct': variation(pts, 12), 'points': pts}


def main():
    voulus, marches = set(sys.argv[1:]), []
    for d in sorted(os.listdir(BASE)):
        f, m = os.path.join(BASE, d, 'fiche-marche.json'), os.path.join(BASE, d, 'marche.json')
        if d.startswith(('_', '.')) or not os.path.exists(f) or not os.path.exists(m):
            continue
        code = json.load(open(m, encoding='utf-8'))['code']
        prod = json.load(open(f, encoding='utf-8')).get('indices_prix', {}).get('produits', [])
        if prod and (not voulus or code in voulus):
            marches.append((d, code, prod))
    tous = [p for _, _, ps in marches for p in ps]
    sc = lire_statcan(sorted({(p['statcan']['pid'], p['statcan']['membre']) for p in tous if p.get('statcan')}))
    try:
        bl, panne = lire_bls(sorted({p['bls'] for p in tous if p.get('bls')})), False
    except Exception as e:  # limite quotidienne atteinte ou site en panne : on garde les indices américains déjà relevés
        bl, panne = {}, True
        print('BLS indisponible, indices américains déjà relevés gardés :', e)
    for d, code, prod in marches:
        out, absents, f = [], [], os.path.join(BASE, d, 'indices-prix.json')
        anciens = {r['ref']: r for r in json.load(open(f, encoding='utf-8'))} if panne and os.path.exists(f) else {}
        for p in prod:
            if p.get('statcan'):
                pid, mb = p['statcan']['pid'], p['statcan']['membre']
                pts = sc.get((pid, mb))
                if pts:
                    out.append(ligne(code, p, 'CA', 'Statistique Canada', f'{pid}:1.{mb}',
                                     f'https://www150.statcan.gc.ca/t1/tbl1/fr/tv.action?pid={pid}01', pts))
                else:
                    absents.append(f'{pid}:1.{mb}')
            if p.get('bls'):
                pts = bl.get(p['bls'])
                if pts:
                    out.append(ligne(code, p, 'US', 'U.S. BLS', p['bls'], 'https://data.bls.gov/timeseries/' + p['bls'], pts))
                elif p['bls'] in anciens:
                    out.append(anciens[p['bls']])
                else:
                    absents.append(p['bls'])
        json.dump(out, open(f, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
        print(code, len(out), 'indices', ('; ABSENTS : ' + ', '.join(absents)) if absents else '')


if __name__ == '__main__':
    main()
