"""Moteur de prévision d'un marché, à partir de séries publiques seulement.

Pour chaque cible de la fiche (fiche-marche.json › prevision), le moteur :
  1. lit l'historique long (12 ans) des séries publiques, gardé dans <marché>/historique-long.json ;
  2. fait concourir cinq modèles simples : naïf, naïf saisonnier, moyenne 3 mois, moyenne 6 mois,
     et un modèle à facteurs (moyenne 6 mois corrigée par les facteurs de la fiche) ;
  3. les teste à origine glissante : on se place à une date passée, on prévoit 1 à 6 mois, on compare
     au réel, et on recommence en avançant d'un mois (42 dates d'origine) ;
  4. choisit le gagnant sur les 24 premières origines, puis le juge sur les 18 suivantes, qu'il n'a pas
     vues pour être choisi. Il n'est retenu que s'il y bat le modèle naïf ; sinon on garde le naïf ;
  5. bâtit une fourchette à 80 % à partir de ses erreurs passées, et vérifie qu'elle contient bien le réel
     environ 8 fois sur 10 ;
  6. écrit <marché>/prevision.json : prévision 6 mois, fourchettes, score de chaque modèle, effet des facteurs.

Aucun module externe : tourne avec le Python de base (le Mac de JAY n'a que mcp et certifi).

  python3 -I agent/prevision.py                 tous les marchés qui ont une section prevision
  python3 -I agent/prevision.py CVC --collecter  recharge d'abord l'historique long auprès des agences
"""
import datetime as dt
import importlib.util
import json
import math
import os
import sys

ICI = os.path.dirname(os.path.abspath(__file__))
BASE = os.environ.get('MI_BASE', '/mnt/project-files/market-intel/')
AUJ = dt.date.today()

LIBELLES = {
    'naif': 'Naïf (le prochain mois = le dernier)',
    'saisonnier': 'Naïf saisonnier (= même mois l\'an dernier)',
    'moy3': 'Moyenne des 3 derniers mois',
    'moy6': 'Moyenne des 6 derniers mois',
    'facteurs': 'Moyenne 6 mois corrigée par les facteurs',
}


# --- 1. Historique long --------------------------------------------------------------------------
def _serveur():
    spec = importlib.util.spec_from_file_location('server', os.path.join(ICI, '..', 'mcp-market-intel', 'server.py'))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def geos_facteur(conf, geo):
    """Un facteur est pris dans la géo de la cible si elle existe, sinon au Canada."""
    return [geo, 'CA'] if geo != 'CA' else ['CA']


def collecter(dossier, conf):
    srv = _serveur()
    n = conf.get('historique_mois', 144)
    out, voulues = {}, []
    for c in conf['cibles']:
        voulues.append((c['concept'], c['geo']))
        for f in conf.get('facteurs', []):
            for concept in f['concepts']:
                for g in geos_facteur(conf, c['geo']):
                    voulues.append((concept, g))
    for concept, geo in dict.fromkeys(voulues):
        r = srv.historique(concept, geo, n)
        if 'erreur' in r:
            print('  pas de série', concept, geo)
            continue
        out[f'{concept}|{geo}'] = {k: r[k] for k in ('unite', 'agence', 'source', 'points')}
        print('  ', concept, geo, len(r['points']), 'mois, dernier', r['points'][-1]['periode'])
    f = os.path.join(BASE, dossier, 'historique-long.json')
    json.dump({'collecte_le': AUJ.isoformat(), 'series': out}, open(f, 'w'), ensure_ascii=False, indent=1)
    return out


# --- 2. Calculs de base ---------------------------------------------------------------------------
def moy(xs):
    return sum(xs) / len(xs)


def quantile(xs, q):
    s = sorted(xs)
    if not s:
        return None
    k = (len(s) - 1) * q
    i = int(k)
    return s[i] if i + 1 >= len(s) else s[i] + (s[i + 1] - s[i]) * (k - i)


def resoudre(a, b):
    """Résout a·x = b (petit système) par élimination de Gauss."""
    n = len(b)
    m = [row[:] + [b[i]] for i, row in enumerate(a)]
    for c in range(n):
        p = max(range(c, n), key=lambda r: abs(m[r][c]))
        m[c], m[p] = m[p], m[c]
        if abs(m[c][c]) < 1e-12:
            return [0.0] * n
        for r in range(n):
            if r != c:
                k = m[r][c] / m[c][c]
                m[r] = [x - k * y for x, y in zip(m[r], m[c])]
    return [m[i][n] / m[i][i] for i in range(n)]


def ridge(X, Y):
    """Moindres carrés avec une légère pénalité sur les facteurs (pas sur la constante) : évite qu'un
    facteur bruité prenne un poids exagéré quand il y a peu d'observations."""
    k = len(X[0])
    a = [[sum(x[i] * x[j] for x in X) for j in range(k)] for i in range(k)]
    lam = 0.005 * len(Y)
    for i in range(1, k):
        a[i][i] += lam
    b = [sum(x[i] * y for x, y in zip(X, Y)) for i in range(k)]
    return resoudre(a, b)


def periode_plus(p, h):
    a, m = map(int, p.split('-'))
    m += h
    return f'{a + (m - 1) // 12}-{(m - 1) % 12 + 1:02d}'


# --- 3. Facteurs -----------------------------------------------------------------------------------
def serie_facteur(series, f, geo, periodes):
    """Valeur du facteur pour chaque mois de la cible (None si incalculable)."""
    def log_serie(concept):
        for g in geos_facteur(None, geo):
            s = series.get(f'{concept}|{g}')
            if s:
                d = {p['periode']: p['valeur'] for p in s['points'] if p['valeur']}
                return [math.log(d[p]) if p in d else None for p in periodes], g
        return None, None
    out = [None] * len(periodes)
    if f['calcul'] == 'elan':
        s, g = log_serie(f['concepts'][0])
        if s is None:
            return out, None
        for t in range(11, len(s)):
            w3, w12 = s[t - 2:t + 1], s[t - 11:t + 1]
            if None not in w12:
                out[t] = moy(w3) - moy(w12)
        return out, g
    if f['calcul'] == 'ecart_12m':
        a, g = log_serie(f['concepts'][0])
        b, _ = log_serie(f['concepts'][1])
        if a is None or b is None:
            return out, None
        for t in range(12, len(a)):
            if None not in (a[t], a[t - 12], b[t], b[t - 12]):
                out[t] = (a[t] - a[t - 12]) - (b[t] - b[t - 12])
        return out, g
    raise ValueError('calcul de facteur inconnu : ' + f['calcul'])


# --- 4. Modèles --------------------------------------------------------------------------------------
def prevoir(nom, y, fx, t, h, coefs=None):
    """Prévision (en log) du mois t+h faite au mois t. fx = facteurs alignés sur y."""
    if nom == 'naif':
        return y[t]
    if nom == 'saisonnier':
        return y[t + h - 12]
    if nom == 'moy3':
        return moy(y[t - 2:t + 1])
    if nom == 'moy6':
        return moy(y[t - 5:t + 1])
    if nom == 'facteurs':
        b = coefs if coefs is not None else ajuster(y, fx, t, h)
        x = [1.0] + [f[t] if f[t] is not None else 0.0 for f in fx]
        return moy(y[t - 5:t + 1]) + sum(bi * xi for bi, xi in zip(b, x))
    raise ValueError(nom)


def ajuster(y, fx, t, h):
    """Coefficients du modèle à facteurs, estimés seulement avec ce qu'on savait au mois t."""
    X, Y = [], []
    for s in range(11, t - h + 1):
        if all(f[s] is not None for f in fx):
            X.append([1.0] + [f[s] for f in fx])
            Y.append(y[s + h] - moy(y[s - 5:s + 1]))
    if len(Y) < 24:
        return [0.0] * (len(fx) + 1)
    return ridge(X, Y)


def tester(y, fx, origines, horizon, modeles):
    """Erreurs (log réel - log prévu) de chaque modèle, pour chaque origine et horizon."""
    err = {m: {} for m in modeles}
    for t in origines:
        for h in range(1, horizon + 1):
            if t + h >= len(y):
                continue
            for m in modeles:
                err[m][(t, h)] = y[t + h] - prevoir(m, y, fx, t, h)
    return err


def mape(errs):
    v = [abs(math.exp(e) - 1) * 100 for e in errs]
    return round(moy(v), 1) if v else None


# --- 5. Une cible --------------------------------------------------------------------------------------
def analyser_cible(series, conf, c):
    s = series.get(f"{c['concept']}|{c['geo']}")
    if not s:
        return {**c, 'erreur': 'historique long absent : lancer avec --collecter'}
    pts = [p for p in s['points'] if p['valeur']]
    periodes = [p['periode'] for p in pts]
    y = [math.log(p['valeur']) for p in pts]
    n, H = len(y), conf.get('horizon_mois', 6)
    facteurs = conf.get('facteurs', [])
    fx, geos_fx = [], []
    for f in facteurs:
        v, g = serie_facteur(series, f, c['geo'], periodes)
        fx.append(v)
        geos_fx.append(g)
    modeles = ['naif', 'saisonnier', 'moy3', 'moy6'] + (['facteurs'] if facteurs and all(geos_fx) else [])
    O, S = conf.get('origines_test', 42), conf.get('origines_selection', 24)
    origines = list(range(n - 1 - O, n - 1))
    sel, val = set(origines[:S]), set(origines[S:])
    err = tester(y, fx, origines, H, modeles)

    tableau = []
    for m in modeles:
        e = err[m]
        tableau.append({'modele': m, 'libelle': LIBELLES[m],
                        'erreur_selection': mape([v for (t, h), v in e.items() if t in sel]),
                        'erreur_validation': mape([v for (t, h), v in e.items() if t in val]),
                        'par_horizon': [mape([v for (t, hh), v in e.items() if t in val and hh == h]) for h in range(1, H + 1)]})
    score = {r['modele']: r for r in tableau}
    gagnant = min(modeles, key=lambda m: score[m]['erreur_selection'])
    naif_val = score['naif']['erreur_validation']
    bat = score[gagnant]['erreur_validation'] < naif_val
    retenu = gagnant if bat else 'naif'
    gain = round((1 - score[retenu]['erreur_validation'] / naif_val) * 100) if naif_val else None

    # Fourchette à 80 % : quantile des erreurs passées du modèle retenu, par horizon
    niv = conf.get('niveau_fourchette', 80) / 100
    e = err[retenu]
    q = {h: quantile([abs(v) for (t, hh), v in e.items() if hh == h], niv) for h in range(1, H + 1)}
    tests = dedans = 0  # couverture honnête : à chaque date, seules les erreurs déjà connues servent
    for (t, h), v in e.items():
        if t not in val:
            continue
        connues = [abs(w) for (tt, hh), w in e.items() if hh == h and tt + hh <= t]
        if len(connues) >= 8:
            tests += 1
            dedans += abs(v) <= quantile(connues, niv)
    couverture = round(dedans / tests * 100) if tests else None

    # Prévision depuis le dernier mois connu
    t0 = n - 1
    coefs = {h: ajuster(y, fx, t0, h) if 'facteurs' in modeles else None for h in range(1, H + 1)}
    prev = []
    for h in range(1, H + 1):
        lp = prevoir(retenu, y, fx, t0, h, coefs[h] if retenu == 'facteurs' else None)
        v = math.exp(lp)
        prev.append({'periode': periode_plus(periodes[-1], h), 'horizon': h, 'valeur': round(v),
                     'bas': round(v * math.exp(-q[h])), 'haut': round(v * math.exp(q[h]))})

    # Cumul des 6 mois prévus vs les mêmes mois un an plus tôt et vs les 6 derniers mois
    dval = dict(zip(periodes, (p['valeur'] for p in pts)))
    an_avant = [dval.get(periode_plus(p['periode'], -12)) for p in prev]
    tot = sum(p['valeur'] for p in prev)
    cumul = {'periodes': f"{prev[0]['periode']} à {prev[-1]['periode']}", 'total_prevu': tot,
             'total_bas': sum(p['bas'] for p in prev), 'total_haut': sum(p['haut'] for p in prev),
             'vs_an_avant_pct': round((tot / sum(an_avant) - 1) * 100, 1) if None not in an_avant else None,
             'vs_6_derniers_mois_pct': round((tot / sum(dval[p] for p in periodes[-6:]) - 1) * 100, 1)}

    # Lecture des facteurs : ce que chacun ajoute (ou retire) à la prévision, en moyenne sur 6 mois
    lecture = []
    if 'facteurs' in modeles:
        lecture.append({'id': 'tendance', 'libelle': 'Tendance de fond (rattrape le retard de la moyenne 6 mois)',
                        'pourquoi': "Une moyenne de 6 mois est centrée trois mois en arrière : si le marché croît, elle sous-estime. "
                                    "La constante du modèle corrige ce retard.", 'geo': c['geo'], 'valeur_actuelle_pct': None,
                        'effet_pct': round((math.exp(moy([coefs[h][0] for h in range(1, H + 1)])) - 1) * 100, 1),
                        'dans_la_prevision': retenu == 'facteurs'})
        for i, f in enumerate(facteurs):
            effets = [coefs[h][i + 1] * fx[i][t0] for h in range(1, H + 1) if fx[i][t0] is not None]
            lecture.append({'id': f['id'], 'libelle': f['libelle'], 'pourquoi': f['pourquoi'], 'geo': geos_fx[i],
                            'valeur_actuelle_pct': round(fx[i][t0] * 100, 1) if fx[i][t0] is not None else None,
                            'effet_pct': round((math.exp(moy(effets)) - 1) * 100, 1) if effets else None,
                            'dans_la_prevision': retenu == 'facteurs'})

    return {
        'concept': c['concept'], 'geo': c['geo'], 'libelle': c['libelle'], 'pourquoi': c.get('pourquoi'),
        'unite': s['unite'], 'agence': s['agence'], 'source': s['source'],
        'historique_debut': periodes[0], 'derniere_periode': periodes[-1], 'derniere_valeur': pts[-1]['valeur'],
        'modele_retenu': retenu, 'modele_retenu_libelle': LIBELLES[retenu], 'gagnant_selection': gagnant,
        'bat_le_naif': bat, 'gain_vs_naif_pct': gain,
        'erreur_validation': score[retenu]['erreur_validation'], 'erreur_naif': naif_val,
        'couverture_fourchette': couverture, 'tests_couverture': tests, 'niveau': round(niv * 100),
        'modeles': tableau, 'previsions': prev, 'cumul': cumul, 'facteurs': lecture,
        'recent': [{'periode': p['periode'], 'valeur': p['valeur']} for p in pts[-24:]],
    }


MOIS = ['janv.', 'févr.', 'mars', 'avr.', 'mai', 'juin', 'juil.', 'août', 'sept.', 'oct.', 'nov.', 'déc.']


def fr(x):
    return str(x).replace('.', ',')


def mois(p):
    a, m = p.split('-')
    return f'{MOIS[int(m) - 1]} {a}'


def phrase(r):
    if 'erreur' in r:
        return r['erreur']
    c, p = r['cumul'], r['previsions']
    sens = 'au-dessus' if (c['vs_an_avant_pct'] or 0) >= 0 else 'au-dessous'
    total = (f"{c['total_prevu'] / 1e6:.2f} G$".replace('.', ',') if r['unite'] == 'k$'
             else f"{c['total_prevu']:,} {r['unite']}".replace(',', ' '))
    t = (f"{r['libelle']} : {total} prévus de {mois(p[0]['periode'])} à {mois(p[-1]['periode'])}, "
         f"{fr(abs(c['vs_an_avant_pct']))} % {sens} des mêmes mois l'an dernier. ")
    if r['bat_le_naif']:
        t += (f"Modèle retenu : {r['modele_retenu_libelle'].lower()}, erreur moyenne de {fr(r['erreur_validation'])} % "
              f"contre {fr(r['erreur_naif'])} % pour le naïf sur 18 mois de test ({r['gain_vs_naif_pct']} % plus précis).")
    else:
        t += 'Aucun modèle ne bat le naïf sur les mois de test : on garde le naïf.'
    return t


def analyser(base, code=None, collecte=False):
    out = []
    for d in sorted(os.listdir(base)):
        ff = os.path.join(base, d, 'fiche-marche.json')
        mj = os.path.join(base, d, 'marche.json')
        if not (os.path.exists(ff) and os.path.exists(mj)):
            continue
        m = json.load(open(mj))['code']
        conf = json.load(open(ff)).get('prevision')
        if not conf or (code and m != code):
            continue
        fh = os.path.join(base, d, 'historique-long.json')
        series = collecter(d, conf) if collecte or not os.path.exists(fh) else json.load(open(fh))['series']
        cibles = [analyser_cible(series, conf, c) for c in conf['cibles']]
        for r in cibles:
            r['lecture'] = phrase(r)
        res = {'marche': m, 'genere_le': AUJ.isoformat(), 'horizon_mois': conf.get('horizon_mois', 6),
               'methode': ("Test à origine glissante sur 42 mois : choix du modèle sur les 24 premiers, jugement sur les "
                           "18 derniers (jamais vus au moment du choix). Retenu seulement s'il bat le naïf. Fourchette "
                           "à 80 % tirée des erreurs passées du modèle retenu."),
               'cibles': cibles, 'non_retenus': conf.get('non_retenus', [])}
        json.dump(res, open(os.path.join(base, d, 'prevision.json'), 'w'), ensure_ascii=False, indent=1)
        out.append(res)
    return out


if __name__ == '__main__':
    args = [a for a in sys.argv[1:] if not a.startswith('--')]
    for res in analyser(BASE, args[0].upper() if args else None, '--collecter' in sys.argv):
        print(res['marche'])
        for r in res['cibles']:
            print(' ', r['lecture'])
            for m in r.get('modeles', []):
                print('    ', f"{m['modele']:<11}", 'choix', m['erreur_selection'], '| test', m['erreur_validation'], m['par_horizon'])
