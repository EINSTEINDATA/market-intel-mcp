"""Choix automatique du modèle de prévision, segment par segment.

Chaque segment porteur d'une fiche (fiche-marche.json › segments_porteurs) est mesuré par une ou plusieurs
séries publiques. Elles ne se ressemblent pas : une vente mensuelle de transformateurs a une saison et une
tendance, une importation annuelle n'a que 15 points, une série avec des mois à zéro est intermittente.
Un seul modèle pour tout serait faux. Pour chaque série, le moteur :

  1. DIAGNOSTIQUE la série (profil) : fréquence, longueur, force de la saison et de la tendance (mesures de
     Hyndman tirées d'une décomposition classique), volatilité, part de mois à zéro, croissance récente ;
  2. ADMET les modèles qui conviennent à ce profil et écarte les autres en disant pourquoi (ex. pas de modèle
     saisonnier sans saison mesurable, pas de Croston sans zéros, rien de complexe sur 15 points annuels) ;
  3. FAIT CONCOURIR les modèles admis à origine glissante : on se place à une date passée, on prévoit, on compare
     au réel, on avance d'une période. Choix sur les premières origines, jugement sur les dernières (jamais vues
     au moment du choix). Le gagnant n'est retenu que s'il bat le naïf en test ; sinon on garde le naïf ;
  4. bâtit une fourchette à 80 % à partir des erreurs passées du modèle retenu ;
  5. écrit <marché>/modeles-segments.json : profil, modèles admis et écartés, score de chacun, modèle retenu
     et sa raison en clair, prévision et fourchette.

Bibliothèque (Python de base, aucun module externe) : naïf, naïf saisonnier, dérive, moyenne mobile, lissage
exponentiel simple, Holt amorti, Holt-Winters amorti, thêta désaisonnalisé, autorégressif AR(p), Croston (SBA),
et la combinaison des trois meilleurs.

  python3 -I agent/modele_segment.py               tous les marchés (historique déjà collecté)
  python3 -I agent/modele_segment.py DME --collecter  recharge d'abord les séries auprès des agences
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
    'naif': 'Naïf (la prochaine période = la dernière)',
    'saisonnier': 'Naïf saisonnier (= même mois l\'an dernier)',
    'derive': 'Dérive (prolonge la pente moyenne de tout l\'historique)',
    'moy': 'Moyenne mobile des dernières périodes',
    'ses': 'Lissage exponentiel simple',
    'holt': 'Holt amorti (niveau + tendance qui s\'essouffle)',
    'hw': 'Holt-Winters amorti (niveau + tendance + saison)',
    'theta': 'Thêta sur série désaisonnalisée',
    'ar': 'Autorégressif AR(p) sur les variations',
    'croston': 'Croston SBA (demande intermittente)',
    'combinaison': 'Combinaison des trois meilleurs modèles',
}
POURQUOI_MODELE = {
    'naif': 'référence : tout modèle doit faire mieux que lui pour être retenu',
    'saisonnier': 'la saison domine : le même mois de l\'an dernier est déjà une bonne prévision',
    'derive': 'la série suit une pente régulière depuis longtemps',
    'moy': 'série bruitée sans saison ni tendance nette : faire la moyenne enlève le bruit',
    'ses': 'le niveau bouge lentement, sans tendance ni saison exploitables',
    'holt': 'une tendance existe mais ralentit : on la prolonge en l\'amortissant',
    'hw': 'saison et tendance sont toutes deux présentes',
    'theta': 'saison retirée, la série a un niveau lissé et une légère pente : méthode robuste (gagnante du concours M3)',
    'ar': 'les variations d\'un mois se répètent le mois suivant (inertie)',
    'croston': 'beaucoup de périodes à zéro : on prévoit séparément la taille et la fréquence des commandes',
    'combinaison': 'aucun modèle ne domine : leur moyenne réduit le risque de se tromper',
}


# --- Outils ---------------------------------------------------------------------------------------
def moy(xs):
    return sum(xs) / len(xs) if xs else 0.0


def var(xs):
    m = moy(xs)
    return sum((x - m) ** 2 for x in xs) / len(xs) if xs else 0.0


def quantile(xs, q):
    s = sorted(xs)
    if not s:
        return None
    k = (len(s) - 1) * q
    i = int(k)
    return s[i] if i + 1 >= len(s) else s[i] + (s[i + 1] - s[i]) * (k - i)


def pente(y):
    """Pente des moindres carrés de y contre le temps."""
    n = len(y)
    tm = (n - 1) / 2
    d = sum((t - tm) ** 2 for t in range(n))
    return sum((t - tm) * (v - moy(y)) for t, v in enumerate(y)) / d if d else 0.0


def resoudre(a, b):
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


def periode_plus(p, h, freq):
    if freq == 'A':
        return str(int(p) + h)
    a, m = map(int, p.split('-'))
    m += h
    return f'{a + (m - 1) // 12}-{(m - 1) % 12 + 1:02d}'


def fr(x, d=1):
    return f'{x:.{d}f}'.replace('.', ',')


# --- 1. Profil -------------------------------------------------------------------------------------
def decomposer(y, m=12):
    """Décomposition classique additive (sur les logs) : tendance par moyenne mobile 2×m, indices saisonniers
    moyens par mois, reste. Renvoie (tendance, saison, reste) avec None aux bords."""
    n = len(y)
    T = [None] * n
    for t in range(m // 2, n - m // 2):
        w = y[t - m // 2:t + m // 2 + 1]
        T[t] = (sum(w[1:-1]) + (w[0] + w[-1]) / 2) / m
    ecarts = [[] for _ in range(m)]
    for t in range(n):
        if T[t] is not None:
            ecarts[t % m].append(y[t] - T[t])
    idx = [moy(e) for e in ecarts]
    c = moy(idx)
    idx = [i - c for i in idx]
    S = [idx[t % m] for t in range(n)]
    R = [y[t] - T[t] - S[t] if T[t] is not None else None for t in range(n)]
    return T, S, R, idx


def profil(y, freq, zeros):
    """Diagnostic de la série (y en logs, sauf série intermittente)."""
    n = len(y)
    p = {'frequence': 'mensuelle' if freq == 'M' else 'annuelle', 'n': n, 'part_zeros_pct': round(zeros * 100)}
    if freq == 'M' and n >= 36:
        T, S, R, _ = decomposer(y)
        ok = [t for t in range(n) if T[t] is not None]
        r = [R[t] for t in ok]
        vr = var(r)
        p['force_saison'] = round(max(0.0, 1 - vr / var([S[t] + R[t] for t in ok])), 2) if var([S[t] + R[t] for t in ok]) else 0.0
        p['force_tendance'] = round(max(0.0, 1 - vr / var([T[t] + R[t] for t in ok])), 2) if var([T[t] + R[t] for t in ok]) else 0.0
    else:
        p['force_saison'] = None
        # tendance d'une série courte : part de la variance expliquée par une droite (R²)
        b = pente(y)
        ajust = [moy(y) + b * (t - (n - 1) / 2) for t in range(n)]
        vt = var(y)
        p['force_tendance'] = round(max(0.0, 1 - var([a - v for a, v in zip(ajust, y)]) / vt), 2) if vt else 0.0
    d = [y[t] - y[t - 1] for t in range(1, n)]
    p['volatilite_pct'] = round((math.exp(math.sqrt(var(d))) - 1) * 100, 1) if d and zeros == 0 else None
    k = 12 if freq == 'M' else 1
    if zeros == 0 and n > k:
        p['croissance_recente_pct'] = round((math.exp(y[-1] - y[-1 - k]) - 1) * 100, 1)
    # Lecture en clair : le « régime » de la série
    if zeros >= 0.3:
        regime = 'intermittente'
    elif freq == 'A' or n < 36:
        regime = 'courte'
    elif (p['force_saison'] or 0) >= 0.5 and p['force_tendance'] >= 0.5:
        regime = 'saisonnière avec tendance'
    elif (p['force_saison'] or 0) >= 0.5:
        regime = 'saisonnière'
    elif p['force_tendance'] >= 0.5:
        regime = 'tendancielle'
    else:
        regime = 'bruitée'
    p['regime'] = regime
    return p


def admissibles(p, freq):
    """Modèles admis pour ce profil, et ceux écartés avec leur raison."""
    n, fs, ft = p['n'], p['force_saison'] or 0, p['force_tendance']
    admis, ecartes = ['naif'], []

    def regle(m, ok, raison):
        (admis.append(m) if ok else ecartes.append({'modele': m, 'libelle': LIBELLES[m], 'raison': raison}))
    if p['regime'] == 'intermittente':
        regle('croston', True, '')
        regle('moy', True, '')
        for m in ('saisonnier', 'derive', 'ses', 'holt', 'hw', 'theta', 'ar'):
            ecartes.append({'modele': m, 'libelle': LIBELLES[m], 'raison': f"{p['part_zeros_pct']} % des périodes à zéro : "
                            "les modèles de niveau ou de tendance prévoient des fractions de commande qui n'arrivent jamais"})
        return admis, ecartes
    mens = freq == 'M'
    regle('saisonnier', mens and n >= 24 and fs >= 0.3,
          'série annuelle : pas de saison' if not mens else f'saison trop faible (force {fr(fs, 2)} < 0,30)')
    regle('derive', ft >= 0.3, f'pas de pente régulière (force de tendance {fr(ft, 2)} < 0,30)')
    regle('moy', True, '')
    regle('ses', n >= 8, 'moins de 8 points')
    regle('holt', n >= 8 and ft >= 0.2, 'moins de 8 points' if n < 8 else f'tendance trop faible (force {fr(ft, 2)} < 0,20)')
    # un modèle n'est admis que s'il reste au moins 18 origines de test après sa période d'estimation
    regle('hw', mens and n >= 66 and fs >= 0.3,
          'série annuelle : pas de saison' if not mens else ('il faut 5 ans et demi d\'historique (4 ans pour l\'estimer + 18 mois de test)' if n < 66 else f'saison trop faible (force {fr(fs, 2)} < 0,30)'))
    regle('theta', mens and n >= 54, 'série annuelle trop courte pour désaisonnaliser et lisser' if not mens else 'il faut 4 ans et demi d\'historique (3 ans + 18 mois de test)')
    regle('ar', mens and n >= 60, 'trop peu de points pour estimer une inertie fiable (60 mois au moins)')
    ecartes.append({'modele': 'croston', 'libelle': LIBELLES['croston'], 'raison': 'aucune période à zéro : la demande n\'est pas intermittente'})
    return admis, ecartes


# --- 2. Modèles (prévoient h = 1..H à partir de l'historique x seulement) ---------------------------
def _ses(x, a):
    l, sse = x[0], 0.0
    for v in x[1:]:
        sse += (v - l) ** 2
        l += a * (v - l)
    return l, sse


def f_ses(x, H):
    a = min((0.1, 0.2, 0.3, 0.5, 0.7, 0.9), key=lambda a: _ses(x, a)[1])
    return [_ses(x, a)[0]] * H


def _holt(x, a, b, phi):
    l, tr, sse = x[0], x[1] - x[0], 0.0
    for v in x[1:]:
        f = l + phi * tr
        sse += (v - f) ** 2
        ln = a * v + (1 - a) * f
        tr = b * (ln - l) + (1 - b) * phi * tr
        l = ln
    return l, tr, sse


def f_holt(x, H):
    best = min(((a, b, p) for a in (0.2, 0.4, 0.7, 0.9) for b in (0.05, 0.15, 0.3) for p in (0.8, 0.9, 0.98)),
               key=lambda g: _holt(x, *g)[2])
    l, tr, _ = _holt(x, *best)
    a, b, phi = best
    return [l + tr * sum(phi ** i for i in range(1, h + 1)) for h in range(1, H + 1)]


def _hw(x, a, b, g, phi, m=12):
    l = moy(x[:m])
    tr = (moy(x[m:2 * m]) - l) / m
    s = [x[i] - l for i in range(m)]
    sse = 0.0
    for t in range(m, len(x)):
        f = l + phi * tr + s[t % m]
        sse += (x[t] - f) ** 2
        ln = a * (x[t] - s[t % m]) + (1 - a) * (l + phi * tr)
        tr = b * (ln - l) + (1 - b) * phi * tr
        s[t % m] = g * (x[t] - ln) + (1 - g) * s[t % m]
        l = ln
    return l, tr, s, sse


def f_hw(x, H):
    best = min(((a, b, g, p) for a in (0.2, 0.5, 0.8) for b in (0.02, 0.1) for g in (0.05, 0.2) for p in (0.9, 0.98)),
               key=lambda q: _hw(x, *q)[3])
    l, tr, s, _ = _hw(x, *best)
    phi, n = best[3], len(x)
    return [l + tr * sum(phi ** i for i in range(1, h + 1)) + s[(n - 1 + h) % 12] for h in range(1, H + 1)]


def f_theta(x, H):
    """Thêta (Assimakopoulos et Nikolopoulos) : désaisonnaliser, lissage simple + demi-pente, resaisonnaliser."""
    _, _, _, idx = decomposer(x)
    n = len(x)
    sa = [x[t] - idx[t % 12] for t in range(n)]
    base = f_ses(sa, 1)[0]
    b = pente(sa)
    return [base + 0.5 * b * h + idx[(n - 1 + h) % 12] for h in range(1, H + 1)]


def f_ar(x, H):
    """AR(p) sur les variations mensuelles d'une série désaisonnalisée, p choisi par AIC (1 à 3)."""
    _, _, _, idx = decomposer(x)
    n = len(x)
    sa = [x[t] - idx[t % 12] for t in range(n)]
    d = [sa[t] - sa[t - 1] for t in range(1, n)]
    meilleur = None
    for p in (1, 2, 3):
        X = [[1.0] + [d[t - k] for k in range(1, p + 1)] for t in range(p, len(d))]
        Y = d[p:]
        k = p + 1
        A = [[sum(r[i] * r[j] for r in X) for j in range(k)] for i in range(k)]
        for i in range(1, k):
            A[i][i] += 1e-6 * len(Y)
        coef = resoudre(A, [sum(r[i] * yv for r, yv in zip(X, Y)) for i in range(k)])
        rss = sum((yv - sum(c * v for c, v in zip(coef, r))) ** 2 for r, yv in zip(X, Y))
        aic = len(Y) * math.log(rss / len(Y) + 1e-12) + 2 * k
        if meilleur is None or aic < meilleur[0]:
            meilleur = (aic, p, coef)
    _, p, coef = meilleur
    hist, niv, out = d[:], sa[-1], []
    for h in range(1, H + 1):
        v = coef[0] + sum(coef[k] * hist[-k] for k in range(1, p + 1))
        hist.append(v)
        niv += v
        out.append(niv + idx[(n - 1 + h) % 12])
    return out


def f_croston(x, H):
    """Croston avec la correction SBA : taille moyenne des commandes / intervalle moyen entre deux commandes."""
    a, z, q, k = 0.1, None, None, 1
    for v in x:
        if v > 0:
            z = v if z is None else z + a * (v - z)
            q = k if q is None else q + a * (k - q)
            k = 1
        else:
            k += 1
    return [(1 - a / 2) * z / q if z is not None else 0.0] * H


def prevoir(nom, x, H, freq):
    if nom == 'naif':
        return [x[-1]] * H
    if nom == 'saisonnier':
        return [x[len(x) - 12 + (h - 1) % 12] for h in range(1, H + 1)]
    if nom == 'derive':
        b = (x[-1] - x[0]) / (len(x) - 1)
        return [x[-1] + b * h for h in range(1, H + 1)]
    if nom == 'moy':
        k = 6 if freq == 'M' else 3
        return [moy(x[-k:])] * H
    if nom == 'ses':
        return f_ses(x, H)
    if nom == 'holt':
        return f_holt(x, H)
    if nom == 'hw':
        return f_hw(x, H)
    if nom == 'theta':
        return f_theta(x, H)
    if nom == 'ar':
        return f_ar(x, H)
    if nom == 'croston':
        return f_croston(x, H)
    raise ValueError(nom)


# --- 3. Concours à origine glissante -----------------------------------------------------------------
def concours(y, freq, admis, H, conf):
    """Erreurs de chaque modèle à chaque origine. Les erreurs sont gardées sur le niveau réel (pas les logs)
    pour un score comparable entre séries : erreur pondérée = somme |réel − prévu| / somme réel."""
    n = len(y)
    if freq == 'M':
        O, S = conf.get('origines_test', 42), conf.get('origines_selection', 24)
        mini = 48 if 'hw' in admis else 36 if 'theta' in admis else 24
    else:
        mini = 6
        O = n - 1 - mini
        S = max(2, round(O * 0.6))
    debut = max(mini, n - 1 - O)
    origines = list(range(debut, n - 1))
    if freq == 'M':
        S = min(S, round(len(origines) * 0.6))
    S = min(S, max(1, len(origines) - 2))
    prev = {m: {} for m in admis}
    for t in origines:
        x = y[:t + 1]
        for m in admis:
            f = prevoir(m, x, H, freq)
            for h in range(1, H + 1):
                if t + h < n:
                    prev[m][(t, h)] = f[h - 1]
    return origines, set(origines[:S]), set(origines[S:]), prev


def score(y, prev, origines, niveau):
    """Erreur pondérée en % (WAPE) sur les origines données, sur le niveau réel."""
    num = den = 0.0
    for (t, h), f in prev.items():
        if t in origines:
            num += abs(niveau(y[t + h]) - niveau(f))
            den += abs(niveau(y[t + h]))
    return round(num / den * 100, 1) if den else None


# --- 4. Une série -----------------------------------------------------------------------------------
def analyser_serie(s, conf, etat=None):
    pts = [p for p in s['points'] if p.get('valeur') is not None]
    freq = 'A' if len(pts[0]['periode']) == 4 else 'M'
    vals = [float(p['valeur']) for p in pts]
    periodes = [p['periode'] for p in pts]
    zeros = sum(v <= 0 for v in vals) / len(vals)
    inter = zeros >= 0.3
    y = vals if inter or zeros > 0 else [math.log(v) for v in vals]
    enlog = not (inter or zeros > 0)
    niveau = math.exp if enlog else (lambda v: v)
    pr = profil(y, freq, zeros)
    if len(y) < 6:
        return {'periodes': f'{periodes[0]} à {periodes[-1]}', 'profil': pr, 'erreur':
                f'{len(y)} points seulement : trop court pour tester un modèle. On attend plus d\'historique.'}
    admis, ecartes = admissibles(pr, freq)
    H = conf.get('horizon_mois', 6) if freq == 'M' else conf.get('horizon_ans', 2)
    origines, sel, val, prev = concours(y, freq, admis, H, conf)

    # Combinaison : moyenne des trois meilleurs à la sélection (hors naïf) ; ses scores sont calculés comme les autres
    sc_sel = {m: score(y, prev[m], sel, niveau) for m in admis}
    tops = sorted((m for m in admis if m != 'naif'), key=lambda m: sc_sel[m])[:3]
    if len(tops) >= 2:
        prev['combinaison'] = {k: moy([prev[m][k] for m in tops]) for k in prev['naif']}
        admis = admis + ['combinaison']
        sc_sel['combinaison'] = score(y, prev['combinaison'], sel, niveau)

    tableau = []
    for m in admis:
        tableau.append({'modele': m, 'libelle': LIBELLES[m], 'erreur_selection': sc_sel[m],
                        'erreur_validation': score(y, prev[m], val, niveau),
                        'par_horizon': [score(y, {k: v for k, v in prev[m].items() if k[1] == h}, val, niveau) for h in range(1, H + 1)]})
    tab = {r['modele']: r for r in tableau}
    # Autodidacte : erreur réelle de chaque modèle, tirée du journal des prévisions passées (info, sans effet sur le choix)
    for r in tableau:
        L = etat['live'].get(r['modele']) if etat else None
        r['erreur_reelle'] = round(L['u'] / L['d'] * 100, 1) if L and L['d'] else None
    gagnant = min(admis, key=lambda m: (tab[m]['erreur_selection'], m != 'naif'))
    bat = gagnant != 'naif' and tab[gagnant]['erreur_validation'] is not None and tab[gagnant]['erreur_validation'] < tab['naif']['erreur_validation']
    retenu = gagnant if bat else ('croston' if pr['regime'] == 'intermittente' and 'croston' in admis else 'naif')
    naif_val = tab['naif']['erreur_validation']
    gain = round((1 - tab[retenu]['erreur_validation'] / naif_val) * 100) if naif_val else None

    # Prévision depuis la dernière période, avec fourchette à 80 % tirée des erreurs passées (par horizon)
    niv = conf.get('niveau_fourchette', 80) / 100
    if retenu == 'combinaison':
        f = [moy(c) for c in zip(*(prevoir(m, y, H, freq) for m in tops))]
    else:
        f = prevoir(retenu, y, H, freq)
    out = []
    for h in range(1, H + 1):
        e = [abs(y[t + hh] - v) for (t, hh), v in prev[retenu].items() if hh == h]
        q = quantile(e, niv) or 0.0
        v = niveau(f[h - 1])
        bas, haut = (niveau(f[h - 1] - q), niveau(f[h - 1] + q)) if enlog else (max(0.0, v - q), v + q)
        out.append({'periode': periode_plus(periodes[-1], h, freq), 'horizon': h,
                    'valeur': round(v, 2), 'bas': round(bas, 2), 'haut': round(haut, 2)})
    tendance = round((sum(p['valeur'] for p in out) / sum(vals[-H:]) - 1) * 100, 1) if sum(vals[-H:]) else None
    toutes = {m: [niveau(v) for v in ([moy(c) for c in zip(*(prevoir(k, y, H, freq) for k in tops))] if m == 'combinaison'
                                         else prevoir(m, y, H, freq))] for m in admis}

    return {
        'frequence': freq, 'periodes': f'{periodes[0]} à {periodes[-1]}', 'derniere_periode': periodes[-1],
        'derniere_valeur': vals[-1], 'profil': pr, 'admis': [m for m in admis if m != 'combinaison'], 'ecartes': ecartes,
        'combinaison_de': tops if 'combinaison' in admis else [], 'modeles': tableau,
        'gagnant_selection': gagnant, 'modele_retenu': retenu, 'modele_retenu_libelle': LIBELLES[retenu],
        'pourquoi_modele': POURQUOI_MODELE[retenu], 'bat_le_naif': bat, 'gain_vs_naif_pct': gain,
        'erreur_validation': tab[retenu]['erreur_validation'], 'erreur_naif': naif_val,
        'origines': {'selection': len(sel), 'validation': len(val)}, 'horizon': H,
        'fiabilite': ('faible' if freq == 'A' or len(val) < 8 else 'moyenne' if len(val) < 15 else 'bonne'),
        'previsions': out, 'vs_dernieres_periodes_pct': tendance,
        'recent': [{'periode': p, 'valeur': v} for p, v in zip(periodes[-36:], vals[-36:])],
        '_toutes': toutes,
    }


# --- Autodidacte : journal des prévisions, comparées au réel quand il arrive ---------------------------
# Chaque mise à jour refait le concours avec le dernier mois publié : le choix du modèle se réapprend tout seul.
# Le journal garde en plus chaque prévision faite et la note quand le réel sort : erreur réelle, part des réels
# dans la fourchette, alerte si le modèle dérape. Testé sur 31 séries et 36 mois rejoués : changer de modèle ou
# élargir la fourchette d'après l'erreur réelle rendait les prévisions un peu moins bonnes (13,2 % contre 13,0 %,
# couverture 75 % contre 81 %), parce que le concours inclut déjà les mois récents. Le journal informe et alerte ;
# il ne modifie pas la prévision.
def etat_vide():
    return {'live': {}, 'attente': [], 'verifiees': []}


def apprendre(etat, reel, lam=0.9):
    """Note les prévisions en attente dont le réel est sorti : erreur réelle de chaque modèle (les mois récents
    comptent plus) et journal des vérifications du modèle retenu."""
    reste = []
    for e in etat['attente']:
        a = reel.get(e['p'])
        if a is None:
            reste.append(e)
            continue
        for m, v in e['f'].items():
            L = etat['live'].setdefault(m, {'u': 0.0, 'd': 0.0})
            L['u'], L['d'] = lam * L['u'] + abs(a - v), lam * L['d'] + abs(a)
        v = e['f'].get(e['m'])
        if v is not None:
            etat['verifiees'].append({'periode': e['p'], 'fait_le': e['fait'], 'horizon': e['h'], 'modele': e['m'],
                                      'prevu': round(v, 2), 'reel': a, 'bas': e['b'], 'haut': e['hh'],
                                      'dans_fourchette': e['b'] <= a <= e['hh']})
    etat['verifiees'] = etat['verifiees'][-120:]
    etat['attente'] = reste
    return etat


def noter(etat, r):
    attente = [e for e in etat['attente'] if e['fait'] != r['derniere_periode']]   # une prévision par mois de départ
    for i, x in enumerate(r['previsions']):
        attente.append({'p': x['periode'], 'fait': r['derniere_periode'], 'h': i + 1, 'm': r['modele_retenu'],
                        'f': {m: round(z[i], 4) for m, z in r['_toutes'].items()}, 'b': x['bas'], 'hh': x['haut']})
    etat['attente'] = attente
    traj = etat.setdefault('trajectoire', [])
    if not traj or traj[-1]['periode'] != r['derniere_periode']:
        traj.append({'periode': r['derniere_periode'], 'modele': r['modele_retenu']})
    etat['trajectoire'] = traj[-24:]


def bilan(etat, r):
    v = etat['verifiees'][-60:]
    d = sum(abs(x['reel']) for x in v)
    err = round(sum(abs(x['reel'] - x['prevu']) for x in v) / d * 100, 1) if d else None
    cov = round(sum(x['dans_fourchette'] for x in v) / len(v) * 100) if v else None
    reelles = {x['modele']: x['erreur_reelle'] for x in r['modeles'] if x.get('erreur_reelle') is not None}
    alerte = None
    if len(v) >= 24 and err is not None and r['erreur_validation']:
        if err > 1.5 * r['erreur_validation']:
            alerte = (f"L'erreur réelle ({err} %) dépasse de plus de 50 % l'erreur du test ({r['erreur_validation']} %) : "
                      "le marché a peut-être changé de régime. Vérifier un événement (tarif, prix, grosse commande).")
        elif cov is not None and cov < 60:
            alerte = f"Seulement {cov} % des réels sont tombés dans la fourchette (visé : 80 %) : la prudence s'impose."
    return {'previsions_verifiees': len(etat['verifiees']), 'erreur_reelle_pct': err, 'erreur_test_pct': r['erreur_validation'],
            'couverture_reelle_pct': cov, 'meilleur_en_reel': min(reelles, key=reelles.get) if reelles else None,
            'alerte': alerte, 'en_attente': len(etat['attente']), 'trajectoire': etat.get('trajectoire', [])[-12:],
            'dernieres': [x for x in etat['verifiees'] if x['horizon'] == 1][-6:]}


def autodidacte(s, conf, etat0=None, rejouer=12):
    """Sans journal, rejoue les derniers mois comme si le moteur avait tourné chaque mois (démarrage à chaud) ;
    avec journal, note d'abord les prévisions passées contre les réels publiés depuis."""
    pts = [p for p in s['points'] if p.get('valeur') is not None]
    reel = {p['periode']: float(p['valeur']) for p in pts}
    etat = json.loads(json.dumps(etat0)) if etat0 else etat_vide()
    if not etat0:
        mini = 24 if len(pts[0]['periode']) > 4 else 8
        for c in range(max(mini, len(pts) - rejouer), len(pts)):
            apprendre(etat, {p['periode']: float(p['valeur']) for p in pts[:c]})
            r = analyser_serie({**s, 'points': pts[:c]}, conf, etat)
            if 'erreur' not in r:
                noter(etat, r)
    apprendre(etat, reel)
    r = analyser_serie(s, conf, etat)
    if 'erreur' not in r:
        noter(etat, r)
        r['apprentissage'] = {**bilan(etat, r), 'demarrage': 'mémoire' if etat0 else 'rejoué'}
        r.pop('_toutes', None)
    return r, etat


def minus(t):
    return t[0].lower() + t[1:]


def lecture(r):
    """La raison du choix, en clair."""
    if 'erreur' in r:
        return r['erreur']
    p = r['profil']
    unite = 'mois' if r['frequence'] == 'M' else 'ans'
    t = f"Série {p['frequence']} de {p['n']} {unite}, {p['regime']}"
    bits = []
    if p.get('force_saison') is not None:
        bits.append(f"saison {fr(p['force_saison'], 2)}")
    bits.append(f"tendance {fr(p['force_tendance'], 2)}")
    t += ' (' + ', '.join(bits) + '). '
    na, ne = len(r['admis']), len(r['ecartes'])
    t += f"{na} modèle{'s' * (na > 1)} admis, {ne} écarté{'s' * (ne > 1)}. "
    if r['bat_le_naif']:
        lib = minus(r['modele_retenu_libelle'])
        if r['modele_retenu'] == 'combinaison':
            lib += ' (' + ', '.join(minus(LIBELLES[m]).split(' (')[0] for m in r['combinaison_de']) + ')'
        t += (f"Retenu : {lib}, car {r['pourquoi_modele']}. "
              f"Erreur en test {fr(r['erreur_validation'])} % contre {fr(r['erreur_naif'])} % pour le naïf "
              f"({r['gain_vs_naif_pct']} % plus précis, {r['origines']['validation']} origines de test).")
        if r['gain_vs_naif_pct'] is not None and r['gain_vs_naif_pct'] < 5:
            t += ' Gain marginal : le naïf ferait presque aussi bien.'
    else:
        g = r['gagnant_selection']
        t += ("Aucun modèle ne bat le naïf en test : on garde le naïf" +
              (f" ({minus(LIBELLES[g])} gagnait la sélection mais n'a pas tenu sur les périodes de test)." if g != 'naif' else '.'))
    if r['fiabilite'] == 'faible':
        t += ' Fiabilité faible : peu de points de test, à lire comme une tendance, pas comme un chiffre.'
    a = r.get('apprentissage')
    if a and a['erreur_reelle_pct'] is not None:
        t += (f" Journal : {a['previsions_verifiees']} prévisions déjà vérifiées contre le réel, erreur réelle "
              f"{fr(a['erreur_reelle_pct'])} %, {a['couverture_reelle_pct']} % des réels dans la fourchette.")
        if a['alerte']:
            t += ' Alerte : ' + a['alerte']
    return t


# --- 5. Marchés -------------------------------------------------------------------------------------
def _serveur():
    spec = importlib.util.spec_from_file_location('server', os.path.join(ICI, '..', 'mcp-market-intel', 'server.py'))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def collecter(base, dossier, segs, geo, cache):
    """Recharge l'historique long de chaque série des segments (12 ans mensuels, 15 ans annuels)."""
    srv = None
    f = os.path.join(base, dossier, 'historique-segments.json')
    out = json.load(open(f))['series'] if os.path.exists(f) else {}
    for v in segs.values():
        for c in v.get('series', []):
            k = f'{c}|{geo}'
            if k not in cache:
                srv = srv or _serveur()
                try:
                    r = srv.historique(c, geo, 144)
                except Exception as e:                     # une agence qui refuse ne bloque pas les autres
                    print('  échec', c, e)
                    r = {'erreur': str(e)}
                if 'erreur' not in r:
                    cache[k] = {x: r[x] for x in ('unite', 'agence', 'source', 'points')}
                    print('  ', c, geo, len(r['points']), 'points, dernier', r['points'][-1]['periode'])
            if k in cache:
                out[k] = cache[k]
    json.dump({'collecte_le': AUJ.isoformat(), 'series': out}, open(f, 'w'), ensure_ascii=False, indent=1)
    return out


def analyser(base, code=None, collecte=False):
    res_tous, cache, concepts = [], {}, {}
    sj = os.path.join(ICI, '..', 'mcp-market-intel', 'series.json')
    if os.path.exists(sj):
        concepts = json.load(open(sj)).get('concepts', {})
    for d in sorted(os.listdir(base)):
        ff, mj = os.path.join(base, d, 'fiche-marche.json'), os.path.join(base, d, 'marche.json')
        if not (os.path.exists(ff) and os.path.exists(mj)):
            continue
        m = json.load(open(mj))['code']
        fiche = json.load(open(ff))
        segs = {k: v for k, v in fiche.get('segments_porteurs', {}).items() if not k.startswith('_')}
        if not segs or (code and m != code):
            continue
        conf = fiche.get('modelisation', {})
        geo = conf.get('geo', 'CA')
        fh = os.path.join(base, d, 'historique-segments.json')
        series = (collecter(base, d, segs, geo, cache) if collecte or not os.path.exists(fh)
                  else json.load(open(fh))['series'])
        noms = {s['code']: s.get('nom') for s in fiche.get('segments', []) if isinstance(s, dict) and 'code' in s}
        fm = os.path.join(base, d, 'memoire-modeles.json')
        memoire = json.load(open(fm))['series'] if os.path.exists(fm) else {}
        segments = []
        for sc, v in segs.items():
            lignes = []
            for c in v.get('series', []):
                s = series.get(f'{c}|{geo}')
                if not s:
                    lignes.append({'concept': c, 'geo': geo, 'erreur': 'série absente : lancer avec --collecter'})
                    continue
                k = f'{c}|{geo}'
                r, memoire[k] = autodidacte(s, conf, memoire.get(k))
                r.update({'concept': c, 'geo': geo, 'libelle': concepts.get(c, {}).get('libelle', c),
                          'unite': s['unite'], 'agence': s['agence'], 'source': s['source']})
                r['lecture'] = lecture(r)
                lignes.append(r)
            # Série pilote du segment : la mieux mesurée (mensuelle, puis la plus précise en test)
            ok = [r for r in lignes if 'erreur' not in r]
            pilote = min(ok, key=lambda r: (r['frequence'] != 'M', r['erreur_validation'] or 999))['concept'] if ok else None
            segments.append({'segment': sc, 'nom': noms.get(sc) or v.get('nom') or sc, 'verdict': v.get('verdict'),
                             'serie_pilote': pilote, 'series': lignes})
        res = {'marche': m, 'genere_le': AUJ.isoformat(),
               'methode': ("Pour chaque série : diagnostic (fréquence, saison, tendance, volatilité, zéros), modèles admis "
                           "selon ce profil, concours à origine glissante (mensuel : choix sur 24 origines, test sur 18 ; "
                           "annuel : choix sur 60 % des origines, test sur le reste). Retenu seulement s'il bat le naïf en "
                           "test. Erreur pondérée sur le niveau (somme des écarts / somme du réel). Fourchette à 80 % tirée "
                           "des erreurs passées du modèle retenu."),
               'segments': segments}
        json.dump(res, open(os.path.join(base, d, 'modeles-segments.json'), 'w'), ensure_ascii=False, indent=1)
        json.dump({'_lisez_moi': "Mémoire du moteur autodidacte : prévisions en attente du réel, erreur réelle de chaque "
                                 "modèle, facteur de fourchette. Ne pas éditer à la main ; l'effacer fait repartir d'un rejeu.",
                   'mis_a_jour_le': AUJ.isoformat(), 'series': memoire}, open(fm, 'w'), ensure_ascii=False)
        res_tous.append(res)
    return res_tous


if __name__ == '__main__':
    args = [a for a in sys.argv[1:] if not a.startswith('--')]
    for res in analyser(BASE, args[0].upper() if args else None, '--collecter' in sys.argv):
        print(res['marche'])
        for sg in res['segments']:
            for r in sg['series']:
                print(f"  {sg['segment']:<4} {r['concept']:<44} {r.get('modele_retenu', '-'):<12}", r['lecture'][:160])
