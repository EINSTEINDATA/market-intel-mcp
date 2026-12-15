"""Fabrique un export ERP FICTIF de ventes par article pour le marché CVAC (Québec), pour montrer et tester
le moteur de prévision à l'article (agent/prevision_articles.py) sans aucune donnée réelle d'entreprise.

Ce qui est fictif : les codes d'article, les quantités, les prix, les stocks. Rien ne vient d'un distributeur réel.
Ce qui est réel : le rythme du marché. La demande de chaque article suit, avec 2 à 3 mois de retard, une série
publique de Statistique Canada (mises en chantier au Québec pour le chauffage électrique, ventes des fabricants
CVAC au Québec pour les thermopompes et la ventilation). C'est l'hypothèse que le moteur cherche à exploiter :
les ventes d'un distributeur suivent le marché avec un décalage. Sur ces données d'exemple, le lien est donc
construit ; seul un export réel dira s'il tient chez toi.

  python3 -I agent/exemple_ventes_articles.py     écrit chauffage-cvac-canada/ventes-articles/exemple/
"""
import csv
import json
import math
import os
import random

ICI = os.path.dirname(os.path.abspath(__file__))
BASE = os.environ.get('MI_BASE', os.path.join(ICI, '..'))
DOSSIER = os.path.join(BASE, 'chauffage-cvac-canada')
SORTIE = os.path.join(DOSSIER, 'ventes-articles', 'exemple')
MOIS_HISTO = 60

# Profils saisonniers (indice par mois, janvier à décembre)
SAISON = {
    'chauffage': [1.35, 1.05, .80, .55, .45, .40, .40, .55, .95, 1.55, 1.75, 1.60],
    'thermopompe': [.55, .55, .70, .90, 1.25, 1.55, 1.50, 1.25, 1.05, 1.10, .95, .65],
    'controle': [1.15, .95, .85, .75, .70, .70, .75, .85, 1.05, 1.30, 1.40, 1.30],
    'ventilation': [.90, .85, .95, 1.00, 1.05, 1.05, 1.00, 1.05, 1.10, 1.10, 1.00, .95],
    'cable': [1.10, .80, .70, .70, .80, .85, .85, .95, 1.15, 1.40, 1.35, 1.10],
}

# article, description, famille, profil, ventes moyennes/mois, prix unitaire, moteur public, élasticité,
# tendance annuelle propre, particularité, délai fournisseur (semaines)
ARTICLES = [
    ('EX-PL0500', 'Plinthe électrique 500 W 240 V', 'RSI', 'chauffage', 140, 62, 'mises_en_chantier', .45, -.02, None, 3),
    ('EX-PL1000', 'Plinthe électrique 1000 W 240 V', 'RSI', 'chauffage', 260, 74, 'mises_en_chantier', .45, -.01, None, 3),
    ('EX-PL1500', 'Plinthe électrique 1500 W 240 V', 'RSI', 'chauffage', 190, 86, 'mises_en_chantier', .45, -.01, None, 3),
    ('EX-CV1500', 'Convecteur mural 1500 W 240 V', 'RSI', 'chauffage', 120, 249, 'mises_en_chantier', .55, .03, None, 6),
    ('EX-CV2000', 'Convecteur mural 2000 W 240 V', 'RSI', 'chauffage', 70, 279, 'mises_en_chantier', .55, .02, None, 6),
    ('EX-VC4000', 'Ventilo-convecteur commercial 4000 W 347 V', 'RSI', 'chauffage', 4, 689, 'mises_en_chantier', .30, .00, 'intermittent', 8),
    ('EX-TH3000', 'Thermostat électronique 3000 W', 'CTL', 'controle', 420, 39, 'mises_en_chantier', .35, .00, None, 4),
    ('EX-THWIFI', 'Thermostat connecté Wi-Fi', 'CTL', 'controle', 160, 129, 'mises_en_chantier', .30, .14, None, 5),
    ('EX-THPROG', 'Thermostat programmable 4000 W', 'CTL', 'controle', 110, 69, 'mises_en_chantier', .30, -.09, None, 4),
    ('EX-PASSE', 'Passerelle maison connectée', 'CON', 'controle', 45, 159, 'mises_en_chantier', .20, .00, 'lancement', 5),
    ('EX-MS12', 'Thermopompe murale 12 000 BTU', 'MSP', 'thermopompe', 85, 1590, 'seg_fabrication_cvac', .60, .08, None, 10),
    ('EX-MS18', 'Thermopompe murale 18 000 BTU', 'MSP', 'thermopompe', 55, 1990, 'seg_fabrication_cvac', .60, .06, None, 10),
    ('EX-MS24', 'Thermopompe murale 24 000 BTU', 'MSP', 'thermopompe', 30, 2490, 'seg_fabrication_cvac', .60, .05, None, 10),
    ('EX-TPC3T', 'Thermopompe centrale 3 tonnes', 'TPC', 'thermopompe', 22, 4890, 'seg_fabrication_cvac', .70, .07, None, 12),
    ('EX-UTA36', 'Unité de traitement d\'air 36 000 BTU', 'TPC', 'thermopompe', 18, 2190, 'seg_fabrication_cvac', .70, .06, None, 12),
    ('EX-VRC150', 'VRC 150 pi³/min', 'VRC', 'ventilation', 40, 1190, 'seg_fabrication_cvac', .50, .03, None, 8),
    ('EX-VRE200', 'VRE 200 pi³/min', 'VRC', 'ventilation', 16, 1690, 'seg_fabrication_cvac', .50, .05, None, 8),
    ('EX-CBPL120', 'Câble chauffant de plancher 120 V (rouleau)', 'CAB', 'cable', 75, 229, 'mises_en_chantier', .40, .02, None, 4),
    ('EX-CBDG', 'Câble de déglaçage de toiture 240 V', 'CAB', 'cable', 9, 389, 'mises_en_chantier', .20, .00, 'intermittent', 6),
    ('EX-FE20', 'Fournaise électrique 20 kW', 'FRN', 'chauffage', 28, 1390, 'mises_en_chantier', .40, -.15, None, 8),
    ('EX-CHEL', 'Chaudière électrique 24 kW', 'FRN', 'chauffage', 3, 3290, 'mises_en_chantier', .30, .00, 'intermittent', 10),
    ('EX-CD5', 'Chauffage de conduit 5 kW', 'CND', 'chauffage', 24, 419, 'seg_fabrication_cvac', .40, .02, None, 6),
    ('EX-AT10', 'Aérotherme commercial 10 kW 600 V', 'APP', 'chauffage', 6, 1290, 'mises_en_chantier', .30, .00, 'intermittent', 8),
]

# Stock au moment de l'export (en mois de ventes moyennes), pour montrer les trois actions possibles
STOCK_MOIS = {'EX-MS12': .6, 'EX-THWIFI': .5, 'EX-PL1000': 2.2, 'EX-FE20': 14.0, 'EX-THPROG': 7.5, 'EX-CV1500': 1.0}


def periode_plus(p, h):
    a, m = map(int, p.split('-'))
    m += h
    return f'{a + (m - 1) // 12}-{(m - 1) % 12 + 1:02d}'


def poisson(rnd, lam):
    l, k, p = math.exp(-lam), 0, 1.0
    while True:
        p *= rnd.random()
        if p <= l:
            return k
        k += 1


def main():
    rnd = random.Random(20261215)
    hist = json.load(open(os.path.join(DOSSIER, 'historique-long.json')))['series']
    pub = {}
    for concept in ('mises_en_chantier', 'seg_fabrication_cvac'):
        pts = {p['periode']: p['valeur'] for p in hist[f'{concept}|CA-QC']['points'] if p['valeur']}
        pub[concept] = pts
    fin = min(max(v) for v in pub.values())
    periodes = [periode_plus(fin, -k) for k in range(MOIS_HISTO - 1, -1, -1)]

    def marche(concept, p, lag):
        """Niveau du marché public, lissé sur 3 mois et décalé de `lag` mois, rapporté à sa moyenne."""
        d = pub[concept]
        vals = [d.get(periode_plus(p, -lag - k)) for k in range(3)]
        vals = [v for v in vals if v]
        return sum(vals) / len(vals)

    lignes, catalogue = [], []
    for (art, desc, fam, prof, base, prix, concept, elas, tend, part, delai) in ARTICLES:
        lag = 2 if concept == 'seg_fabrication_cvac' else 3
        ref = sum(marche(concept, p, lag) for p in periodes) / len(periodes)
        debut = MOIS_HISTO - 14 if part == 'lancement' else 0
        niveau_bruit = 0.0
        qtes = []
        for i, p in enumerate(periodes):
            if i < debut:
                qtes.append(0)
                continue
            m = int(p[5:]) - 1
            ans = (i - MOIS_HISTO + 1) / 12
            mu = base * SAISON[prof][m] * (marche(concept, p, lag) / ref) ** (elas * 2.2) * math.exp(tend * ans)
            if part == 'lancement':
                mu *= min(1.0, (i - debut + 1) / 6)
            niveau_bruit = .5 * niveau_bruit + rnd.gauss(0, .06)  # écarts qui persistent (promos, chantiers)
            mu *= math.exp(niveau_bruit)
            if part == 'intermittent':
                q = poisson(rnd, mu / .5) if rnd.random() < .5 else 0  # une commande un mois sur deux
            else:
                q = max(0, round(rnd.gauss(mu, math.sqrt(mu) * 1.15)))
            qtes.append(q)
        for p, q in zip(periodes, qtes):
            if q or periodes.index(p) >= debut:
                remise = 1 - rnd.uniform(0, .06)
                lignes.append({'periode': p, 'article': art, 'region': 'CA-QC', 'quantite': q,
                               'ventes_cad': round(q * prix * remise, 2)})
        moy = sum(qtes[-12:]) / 12
        catalogue.append({'article': art, 'description': desc, 'famille': fam, 'prix_liste_cad': prix,
                          'stock_actuel': round(moy * STOCK_MOIS.get(art, 3.6 + rnd.uniform(-1, 1))),
                          'delai_semaines': delai})

    os.makedirs(SORTIE, exist_ok=True)
    with open(os.path.join(SORTIE, 'ventes.csv'), 'w', newline='') as f:
        w = csv.DictWriter(f, fieldnames=['periode', 'article', 'region', 'quantite', 'ventes_cad'])
        w.writeheader()
        w.writerows(lignes)
    with open(os.path.join(SORTIE, 'catalogue.csv'), 'w', newline='') as f:
        w = csv.DictWriter(f, fieldnames=['article', 'description', 'famille', 'prix_liste_cad', 'stock_actuel', 'delai_semaines'])
        w.writeheader()
        w.writerows(catalogue)
    print(len(ARTICLES), 'articles,', len(lignes), 'lignes de ventes,', periodes[0], 'à', periodes[-1])


if __name__ == '__main__':
    main()
