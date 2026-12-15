"""Noyau de fiabilité : les principes de confiance appliqués à tous les marchés.

Appelé par assembler.py après la fusion des dossiers. Ajoute :
  - qualite     : score de qualité des données (0 à 100) avec ses raisons, sur chaque indicateur et chaque série officielle
  - fourchette  : intervalle à 80 % sur les estimations, les prévisions et la valeur attendue de chaque série
  - precision   : historique de précision (test rétrospectif du modèle naïf + suivi réel des prévisions passées)
L'explication par facteur vit dans pistes.json (champ facteurs), écrite à la main avec ses preuves.

Règles volontairement simples et lisibles : elles servent de base honnête en attendant le moteur de prévision
(étape 8), qui remplacera la règle de fourchette par une fourchette statistique et s'ajoutera au tableau de précision.
"""
import datetime as dt
import json
import os
import re

AUJ = dt.date.today()
NIVEAU_FOURCHETTE = 80  # % : une fourchette à 80 % doit contenir le réel environ 8 fois sur 10

# --- 1. Type de source -------------------------------------------------------------------------
SOURCES = [
    ('officielle', 40, 'source officielle (agence statistique, gouvernement ou régulateur)',
     ['statcan.gc.ca', 'canada.ca', '.gc.ca', 'gov.bc.ca', 'gouv.qc.ca', 'regie-energie.qc.ca', 'census.gov',
      'ec.europa.eu', 'worldbank.org', 'un.org', 'federalregister.gov', 'eia.gov', 'ibge.gov.br']),
    ('association', 30, "association ou comité sectoriel (données de l'industrie)",
     ['hrai.ca', 'electrofed.com', 'renewablesassociation.ca', 'fpac.ca', 'formabois.ca', 'nema.org']),
    ('entreprise ou analyste', 22, "rapport d'entreprise ou firme d'analyse (méthode non publique)",
     ['ibisworld.com', 'globenewswire.com', 'newswire.ca', 'businesswire.com', 'fastmarkets.com']),
]
AGENCES_OFFICIELLES = ('Statistique Canada', 'Eurostat', 'US Census', 'Banque mondiale', 'IBGE', 'ONU')


def type_source(url, agence=None):
    if agence and agence.startswith(AGENCES_OFFICIELLES):
        return SOURCES[0]
    u = (url or '').lower()
    if not u.startswith('http'):
        return ('aucune', 0, 'aucune source vérifiable', [])
    for s in SOURCES:
        if any(h in u for h in s[3]):
            return s
    return ('presse', 12, 'presse spécialisée ou site secondaire', [])


# --- 2. Fraîcheur -------------------------------------------------------------------------------
MOIS = {'janv': 1, 'jan': 1, 'févr': 2, 'fevr': 2, 'fév': 2, 'mars': 3, 'avr': 4, 'mai': 5, 'juin': 6, 'juil': 7,
        'août': 8, 'aout': 8, 'sept': 9, 'oct': 10, 'nov': 11, 'déc': 12, 'dec': 12}


def date_periode(p):
    """Fin approximative de la période décrite (texte libre : « Oct. 2026 », « T3 2026 », « 2025 », « 2026-09 »…)."""
    s = str(p or '').lower()
    m = re.findall(r'(\d{4})-(\d{2})(?!\d)', s)
    if m:
        a, mo = map(int, m[-1])
        return dt.date(a, mo, 1)
    ans = [int(a) for a in re.findall(r'(19\d{2}|20\d{2})', s)]
    if not ans:
        return None
    a = ans[-1]
    t = re.findall(r't([1-4])', s)
    if t:
        return dt.date(a, int(t[-1]) * 3, 1)
    mo = None
    for nom, n in MOIS.items():
        if re.search(r'\b' + nom, s):
            mo = n
    return dt.date(a, mo or 12, 1)


def age_mois(d):
    if d is None:
        return None
    return max(0, (AUJ.year - d.year) * 12 + AUJ.month - d.month)


def pts_fraicheur(age):
    if age is None:
        return 0, 'période inconnue'
    for lim, pts in ((3, 30), (6, 25), (12, 18), (24, 10)):
        if age <= lim:
            return pts, f'donnée de moins de {lim} mois' if lim > 3 else 'donnée récente (3 mois ou moins)'
    return 3, f'donnée ancienne ({age // 12} ans)'


# --- 3. Profondeur et nature --------------------------------------------------------------------
def pts_profondeur(n, serie):
    if serie:
        if n >= 12: return 20, f'{n} périodes d’historique'
        if n >= 6: return 12, f'{n} périodes d’historique seulement'
        return 5, f'historique court ({n} périodes)'
    if n >= 4: return 15, f'{n} relevés distincts dans l’historique'
    if n >= 2: return 10, f'{n} relevés distincts dans l’historique'
    return 5, 'un seul relevé, pas encore de tendance'


NATURES = {'mesure': (10, 'valeur mesurée'), 'sondage': (7, 'sondage (opinion déclarée)'),
           'estimation': (4, 'estimation (modèle ou compilation)'), 'prevision': (2, 'prévision')}


def niveau(score):
    return 'élevée' if score >= 75 else 'moyenne' if score >= 55 else 'faible'


def qualite(url, periode, n_hist, nature, serie=False, agence=None):
    s = type_source(url, agence)
    f, fr = pts_fraicheur(age_mois(date_periode(periode)) if nature != 'prevision' else 0)
    p, pr = pts_profondeur(n_hist, serie)
    n, nr = NATURES.get(nature, NATURES['mesure'])
    score = s[1] + f + p + n
    return {'score': score, 'niveau': niveau(score), 'raisons': [s[2], fr, pr, nr]}


def arrondi(x, ref):
    dec = 0 if float(ref).is_integer() else len(str(ref).split('.')[1])
    return round(x, dec)


# --- 4. Modèle naïf, test rétrospectif et suivi ------------------------------------------------
def ecarts(vals, absolu):
    return [(b - a) if absolu else (b / a - 1) * 100 for a, b in zip(vals, vals[1:]) if absolu or a]


def quantile(xs, q):
    xs = sorted(xs)
    if not xs:
        return None
    i = (len(xs) - 1) * q
    lo = int(i)
    return xs[lo] + (xs[min(lo + 1, len(xs) - 1)] - xs[lo]) * (i - lo)


def periode_suivante(p):
    if re.fullmatch(r'\d{4}-\d{2}', p):
        a, m = map(int, p.split('-'))
        return f'{a + (m == 12)}-{m % 12 + 1:02d}'
    if re.fullmatch(r'\d{4}', p):
        return str(int(p) + 1)
    return None


def naif(points, unite):
    """Prévision naïve (« la prochaine période = la dernière ») et son test à origine glissante."""
    vals = [p['valeur'] for p in points if p['valeur'] is not None]
    absolu = unite == '%'
    e = ecarts(vals, absolu)
    if len(e) < 7:  # au moins 4 tests à origine glissante
        return None, None
    tests, dedans = 0, 0
    for i in range(3, len(e)):  # on n'utilise que les écarts passés pour bâtir la fourchette
        q = quantile([abs(x) for x in e[:i]], NIVEAU_FOURCHETTE / 100)
        tests += 1
        dedans += abs(e[i]) <= q
    q = quantile([abs(x) for x in e], NIVEAU_FOURCHETTE / 100)
    der = vals[-1]
    bas, haut = (der - q, der + q) if absolu else (der * (1 - q / 100), der * (1 + q / 100))
    prev = {'periode': periode_suivante(points[-1]['periode']), 'valeur': der,
            'bas': arrondi(bas, der), 'haut': arrondi(haut, der), 'niveau': NIVEAU_FOURCHETTE,
            'methode': 'Modèle naïf (dernière valeur) ; fourchette = écarts passés de la série'}
    test = {'modele': 'naïf (dernière valeur)', 'tests': tests,
            'erreur_moy': round(sum(abs(x) for x in e) / len(e), 1), 'erreur_unite': 'pts' if absolu else '%',
            'couverture': round(dedans / tests * 100) if tests else None}
    return prev, test


def suivre(base, dossier, code, statcan, points, moteur=None):
    """Journalise chaque prévision (naïve, et celle du moteur à 1 mois s'il existe), puis la compare au réel
    quand la période est publiée. Clé : série, géo, période, modèle (on ne réécrit jamais une ligne)."""
    f = os.path.join(base, dossier, 'previsions.json')
    journal = json.load(open(f)) if os.path.exists(f) else []
    reel = {(p['id'], p['geo'], p['periode']): p['valeur'] for p in points if p['marche'] == code}
    for j in journal:
        v = reel.get((j['id'], j['geo'], j['periode']))
        if j.get('valeur_reelle') is None and v is not None:
            j['valeur_reelle'] = v
            j['dans_fourchette'] = j['bas'] <= v <= j['haut']
            j['erreur_pct'] = round((v / j['valeur_prevue'] - 1) * 100, 1) if j['valeur_prevue'] else None
            j['verifie_le'] = AUJ.isoformat()
    connus = {(j['id'], j['geo'], j['periode'], j.get('modele', 'naïf')) for j in journal}
    nouvelles = []
    for r in statcan:
        pr = r.get('prevision')
        if r['marche'] == code and pr and pr['periode']:
            nouvelles.append({'id': r['id'], 'geo': r['geo'], 'periode': pr['periode'], 'modele': 'naïf',
                              'valeur_prevue': pr['valeur'], 'bas': pr['bas'], 'haut': pr['haut'], 'niveau': pr['niveau']})
    for c in (moteur or {}).get('cibles', []):
        p1 = next((p for p in c.get('previsions', []) if p['horizon'] == 1), None)
        if p1:
            nouvelles.append({'id': c['concept'], 'geo': c['geo'], 'periode': p1['periode'],
                              'modele': 'moteur : ' + c['modele_retenu'], 'valeur_prevue': p1['valeur'],
                              'bas': p1['bas'], 'haut': p1['haut'], 'niveau': c['niveau']})
    for n in nouvelles:
        if (n['id'], n['geo'], n['periode'], n['modele']) not in connus:
            journal.append({'cree_le': AUJ.isoformat(), **n, 'valeur_reelle': None})
    json.dump(journal, open(f, 'w'), ensure_ascii=False, indent=1)
    return journal


# --- 5. Point d'entrée ---------------------------------------------------------------------------
def enrichir(merged, points, marches, base):
    # Indicateurs : qualité, et fourchette si c'est une estimation ou une prévision
    hist = {}
    for h in merged['historique']:
        hist.setdefault((h['marche'], h['id']), set()).add((h.get('periode'), h.get('valeur')))
    for r in merged['indicateurs']:
        nature = r.get('nature', 'mesure')
        r['qualite'] = qualite(r.get('source'), r.get('periode'), len(hist.get((r['marche'], r['id']), ())), nature)
        if nature in ('estimation', 'prevision') and isinstance(r.get('valeur'), (int, float)):
            demi = {'élevée': 10, 'moyenne': 20, 'faible': 30}[r['qualite']['niveau']]
            v = r['valeur']
            r['fourchette'] = {'bas': arrondi(v * (1 - demi / 100), v), 'haut': arrondi(v * (1 + demi / 100), v),
                               'niveau': NIVEAU_FOURCHETTE, 'methode': f'Règle du noyau : ±{demi} % selon la qualité '
                               f'({r["qualite"]["niveau"]}). Indicative, pas statistique.'}
    # Séries officielles : qualité, prévision naïve et test rétrospectif
    par_serie = {}
    for p in points:
        par_serie.setdefault((p['marche'], p['id'], p['geo']), []).append(p)
    precision = []
    for r in merged['statcan']:
        pts = sorted(par_serie.get((r['marche'], r['id'], r['geo']), []), key=lambda p: str(p['periode']))
        r['qualite'] = qualite(r.get('source'), r.get('periode'), len(pts), 'mesure', serie=True, agence=r.get('agence'))
        prev, test = naif(pts, r.get('unite'))
        if prev:
            r['prevision'] = prev
            precision.append({'type': 'test', 'marche': r['marche'], 'id': r['id'], 'geo': r['geo'],
                              'libelle': r.get('libelle'), **test})
    # Suivi réel des prévisions passées, par marché
    merged['prevision'] = []
    for m in marches:
        fm = os.path.join(base, m['dossier'], 'prevision.json')
        moteur = json.load(open(fm)) if os.path.exists(fm) else None
        if moteur:
            merged['prevision'].append(moteur)
            for c in moteur['cibles']:
                if 'erreur' not in c:  # test rétrospectif du moteur, sur les mois jamais vus au moment du choix
                    precision.append({'type': 'moteur', 'marche': m['code'], 'id': c['concept'], 'geo': c['geo'],
                                      'libelle': c['libelle'], 'modele': c['modele_retenu_libelle'],
                                      'erreur_moy': c['erreur_validation'], 'erreur_naif': c['erreur_naif'],
                                      'gain_vs_naif_pct': c['gain_vs_naif_pct'], 'bat_le_naif': c['bat_le_naif'],
                                      'couverture': c['couverture_fourchette'], 'tests': c['tests_couverture'],
                                      'erreur_unite': '%'})
        j = suivre(base, m['dossier'], m['code'], merged['statcan'], points, moteur)
        for modele in sorted({x.get('modele', 'naïf') for x in j}):
            jm = [x for x in j if x.get('modele', 'naïf') == modele]
            res = [x for x in jm if x.get('valeur_reelle') is not None]
            precision.append({'type': 'suivi', 'marche': m['code'], 'modele': modele, 'previsions': len(jm),
                              'verifiees': len(res),
                              'couverture': round(sum(x['dans_fourchette'] for x in res) / len(res) * 100) if res else None,
                              'erreur_moy': round(sum(abs(x['erreur_pct']) for x in res if x['erreur_pct'] is not None)
                                                  / len(res), 1) if res else None})
    merged['precision'] = precision
    return merged
