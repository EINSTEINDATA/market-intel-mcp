"""Pistes inter-piliers (noyau) : substitution, attachement, portefeuille.

Lit fiche-marche.json › inter_piliers › regles et produit, à chaque assemblage, une piste par règle avec les
données publiques du moment (indicateurs, tendances de segments) comme preuves. Les pistes générées portent
gabarit = <type> et statut « Analyse Claude à valider ». Le champ par_client dit quoi chercher une fois des
ventes branchées. Appelé par assembler.py.
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from version_client import cite, lignes_client  # noqa: E402

ETIQ = {'substitution': 'Inter-piliers : substitution', 'attachement': 'Inter-piliers : attachement',
        'portefeuille': 'Inter-piliers : portefeuille'}


def fr(x):
    s = f'{x:,.1f}'.replace(',', ' ').replace('.', ',')
    return s[:-2] if s.endswith(',0') else s


def preuve_ind(r, nom=True):
    v = f"{fr(r['valeur'])} {r.get('unite_aff') or r.get('unite', '')}".strip()
    if nom:
        v = f"{r.get('indicateur')} : " + v
    if r.get('variation') is not None:
        v += f" ({'+' if r['variation'] > 0 else ''}{fr(r['variation'])} % {r.get('comparaison', '')})".rstrip()
    return v + f", {r.get('periode')}"


def _generer(base, marches, merged):
    out = []
    for m in marches:
        fiche = json.load(open(os.path.join(base, m['dossier'], 'fiche-marche.json')))
        regles = fiche.get('inter_piliers', {}).get('regles', [])
        if not regles:
            continue
        noms = fiche.get('segments', {})
        nom = lambda c: noms.get(c, c)
        ind = {r['id']: r for r in merged['indicateurs'] if r['marche'] == m['code']}
        seg = [r for r in merged['segments'] if r['marche'] == m['code']]
        tend = {}
        for s in seg:
            c = s.get('code', '').split('.')
            if len(c) == 4:
                tend.setdefault(c[3], []).append((s['tendance'], s['segment'], s.get('detail', '')))
        for g in regles:
            facteurs, preuves = [], []
            for i in g.get('indicateurs', []):
                if i in ind:
                    preuves.append(preuve_ind(ind[i]))
                    facteurs.append({'facteur': ind[i]['indicateur'], 'poids': 'principal' if not facteurs else 'secondaire',
                                     'preuve': preuve_ind(ind[i], nom=False)})
            for s in seg:
                if any(s.get('code', '').endswith(x) for x in g.get('segments', [])):
                    preuves.append(f"{s['segment']} : {s['tendance'].lower()} ({s['detail']})")
                    facteurs.insert(0, {'facteur': s['segment'] + ' ' + s['tendance'].lower(), 'poids': 'principal', 'preuve': s['detail']})
            if g['type'] == 'substitution':
                pourquoi = g['mecanisme'] + f" Segments touchés : {', '.join(map(nom, g['vers']))}."
            elif g['type'] == 'attachement':
                pourquoi = g['mecanisme'] + f" À proposer avec {', '.join(map(nom, g['de']))} : {', '.join(map(nom, g['vers']))}."
            else:
                o, lignes, sans = g['orientation'], [], []
                for sens, lab in (('croissance', 'croissance attendue'), ('declin', 'déclin attendu'), ('stable', 'stable')):
                    for c in o.get(sens, []):
                        obs = tend.get(c)
                        if obs:
                            attendu = {'croissance': 'En hausse', 'declin': 'En baisse', 'stable': 'Stable'}[sens]
                            ecart = '' if all(t[0] == attendu for t in obs) else ' : écart avec l’attendu, à expliquer'
                            lignes.append(f"{nom(c)} : {lab} ; observé {', '.join(t[0].lower() + ' (' + t[1] + ')' for t in obs)}{ecart}")
                        else:
                            sans.append(nom(c))
                preuves += lignes
                facteurs = [{'facteur': l.split(' : ')[0], 'poids': 'principal' if 'observé' in l else 'secondaire',
                             'preuve': l.split(' : ', 1)[1]} for l in lignes]
                pourquoi = (f"En croissance structurelle : {', '.join(map(nom, o['croissance']))}. En déclin : {', '.join(map(nom, o['declin']))}. "
                            f"Données publiques par segment manquantes pour : {', '.join(sans) or 'aucun'}.")
            out.append({'priorite': g.get('priorite', 2), 'type': ETIQ[g['type']], 'piste': g['titre'], 'pourquoi': pourquoi,
                        'facteurs': facteurs, 'preuves': ' ; '.join(preuves) or 'Règle structurelle, sans indicateur public pour l’instant',
                        'action': g['action'], 'suivi': g['suivi'], 'par_client': g.get('par_client'), 'code': g.get('code'),
                        'geo': m.get('geo', 'CA'),
                        'horizon': g.get('horizon'), 'marche': m['code'], 'statut': 'Analyse Claude à valider',
                        'gabarit': g['type'], 'regle': g['id']})
    return out


def generer(base, marches, merged):
    """Les pistes, avec un champ « client » quand leurs preuves contiennent des chiffres non revendables : la même règle,
    recalculée sans ces chiffres."""
    out = _generer(base, marches, merged)
    propre = {**merged, **{t: lignes_client(merged[t]) for t in ('indicateurs', 'segments')}}
    clients = {(p['marche'], p['regle']): p for p in _generer(base, marches, propre)}
    for p in out:
        c = clients[(p['marche'], p['regle'])]
        diff = {k: v for k, v in c.items() if p.get(k) != v}
        if diff and cite(p, p['marche']):
            p['client'] = diff
    return out
