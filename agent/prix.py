"""Sous-agent prix (noyau) : calcule le $/W, compare chaque produit à sa catégorie et lève une alerte
quand un prix baisse d'au moins le seuil de la fiche (par défaut -5 %).

Entrées par marché : fiche-marche.json › suivi_prix (produits, détaillants, seuil) et prix.json (relevés datés).
Sorties : _dashboard/prix.json (dernier prix par produit et détaillant, avec historique) et des signaux « Prix ».
Appelé par assembler.py.
"""
import json
import os
from statistics import median

def fr(x, d, signe=False):
    return (f'{x:+.{d}f}' if signe else f'{x:.{d}f}').replace('.', ',')


FACTEUR_208 = (208 / 240) ** 2  # un appareil 240 V ne donne qu'environ 75 % de sa puissance à 208 V


def analyser(base, marches):
    lignes, alertes = [], []
    for m in marches:
        d = os.path.join(base, m['dossier'])
        fp = os.path.join(d, 'prix.json')
        if not os.path.exists(fp):
            continue
        fiche = json.load(open(os.path.join(d, 'fiche-marche.json'))).get('suivi_prix', {})
        seuil = fiche.get('seuil_alerte_pct', -5)
        prod = {p['id']: p for p in fiche.get('produits', [])}
        hist = {}
        for r in sorted(json.load(open(fp)), key=lambda r: r['date']):
            if r['produit'] in prod:
                hist.setdefault((r['produit'], r['detaillant']), []).append(r)
        courant = []
        for (pid, det), rs in hist.items():
            p, der = prod[pid], rs[-1]
            ligne = {'marche': m['code'], 'produit': pid, 'marque': p['marque'], 'gamme': p.get('gamme'),
                     'modele': p.get('modele'), 'categorie': p['categorie'], 'w': p['w'], 'tension': p.get('tension'),
                     'detaillant': det, 'date': der['date'], 'prix': der['prix'], 'devise': der.get('devise', 'CAD'),
                     'prix_w': round(der['prix'] / p['w'], 3),
                     'prix_w_208': round(der['prix'] / (p['w'] * FACTEUR_208), 3) if p.get('tension') == 240 else None,
                     'url': der.get('url'), 'code': p.get('code'), 'historique': [{'date': r['date'], 'prix': r['prix']} for r in rs]}
            if len(rs) > 1 and rs[-2]['prix']:
                ligne['prix_precedent'] = rs[-2]['prix']
                ligne['variation_pct'] = round((der['prix'] / rs[-2]['prix'] - 1) * 100, 1)
                if ligne['variation_pct'] <= seuil:
                    alertes.append({'date': der['date'], 'type': 'Prix', 'marche': m['code'], 'code': p.get('code'), 'geo': 'CA',
                                    'signal': f"{p['marque']} {p.get('gamme', '')} ({p.get('modele')}) : {fr(ligne['variation_pct'], 1, True)} % chez {det}, "
                                              f"{fr(rs[-2]['prix'], 2)} $ → {fr(der['prix'], 2)} $ ({fr(ligne['prix_w'], 3)} $/W)",
                                    'impact': f"Baisse sous le seuil d'alerte ({seuil} %) dans la catégorie « {p['categorie']} » : vérifier si c'est une promotion ou un repositionnement.",
                                    'source': der.get('url'), 'force': 'fort', 'ajoute_le': der['date']})
            courant.append(ligne)
        # Position de chaque produit dans sa catégorie (médiane des $/W, tous détaillants)
        cats = {}
        for l in courant:
            cats.setdefault(l['categorie'], []).append(l['prix_w'])
        for l in courant:
            med = median(cats[l['categorie']])
            l['mediane_categorie_w'] = round(med, 3)
            l['ecart_categorie_pct'] = round((l['prix_w'] / med - 1) * 100, 1) if len(cats[l['categorie']]) > 1 else None
        lignes += sorted(courant, key=lambda l: (l['categorie'], l['prix_w']))
    return lignes, alertes
