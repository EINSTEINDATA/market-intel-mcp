"""Prévision des ventes à l'article (SKU), à partir de l'export ERP de l'entreprise + la tendance publique de la famille.

Le moteur de famille (agent/prevision.py) prévoit le MARCHÉ à partir des séries publiques. Celui-ci prévoit TES
ARTICLES. Pour chaque article de <marché>/ventes-articles/ (prive/ si présent, sinon exemple/ fictif), il :
  1. lit les ventes mensuelles (quantités, dollars) et le catalogue (famille, stock, délai fournisseur) ;
  2. classe l'article : ABC (poids dans les ventes) et profil de demande (régulier, erratique, intermittent) ;
  3. fait concourir six modèles : naïf, naïf saisonnier, moyenne 6 mois, Croston (articles intermittents),
     saisonnalité de la famille, et saisonnalité de la famille + tendance du marché public (élan de la série
     publique qui mène la famille, avec un coefficient estimé sur tous les articles de la famille ; la série est
     prise avec son délai de publication, 2 mois par défaut, pour ne jamais utiliser un chiffre pas encore paru) ;
  4. les teste à origine glissante (18 dates : choix sur les 9 premières, jugement sur les 9 suivantes) ;
     un modèle n'est retenu que s'il bat le naïf sur les mois de jugement ;
  5. bâtit une fourchette à 80 % à partir des erreurs passées, et vérifie qu'elle tient sur les mois de jugement ;
  6. compare au stock et au délai fournisseur : point de commande, mois de couverture, action (commander,
     surstock, ok) ;
  7. résume par famille : tes ventes prévues contre la tendance du marché public (gain ou perte de part).

Aucun module externe. Les données réelles restent dans prive/ (ignoré par git) et dans
_dashboard/articles-prive.json (ignoré aussi).

  python3 -I agent/prevision_articles.py          tous les marchés qui ont un dossier ventes-articles/
  python3 -I agent/prevision_articles.py CVC
"""
import csv
import datetime as dt
import importlib.util
import json
import math
import os
import sys

ICI = os.path.dirname(os.path.abspath(__file__))
BASE = os.environ.get('MI_BASE', '/mnt/project-files/market-intel/')
AUJ = dt.date.today()

_spec = importlib.util.spec_from_file_location('prevision', os.path.join(ICI, 'prevision.py'))
pv = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(pv)
moy, quantile, ridge, periode_plus, fr, mois = pv.moy, pv.quantile, pv.ridge, pv.periode_plus, pv.fr, pv.mois

LIBELLES = {
    'naif': 'Naïf (le prochain mois = le dernier)',
    'saisonnier': 'Naïf saisonnier (= même mois l\'an dernier)',
    'moy6': 'Moyenne des 6 derniers mois',
    'croston': 'Croston (demande intermittente)',
    'saison': 'Niveau × saisonnalité de la famille',
    'saison_marche': 'Saisonnalité + tendance du marché public',
}
MODELES = list(LIBELLES)


# --- 1. Lecture de l'export ERP ----------------------------------------------------------------------------
def nombre(x):
    x = (x or '').strip().replace(' ', '').replace(' ', '').replace('$', '')
    if x.count(',') == 1 and '.' not in x:
        x = x.replace(',', '.')
    try:
        return float(x.replace(',', ''))
    except ValueError:
        return None


def lire(dossier, conf):
    va = os.path.join(dossier, 'ventes-articles')
    prive = os.path.join(va, conf.get('dossier_prive', 'prive'))
    src = prive if os.path.exists(os.path.join(prive, 'ventes.csv')) else os.path.join(va, conf.get('dossier_exemple', 'exemple'))
    sep = conf.get('separateur', ',')
    cv, cc = conf['colonnes']['ventes'], conf['colonnes']['catalogue']
    ventes = {}
    with open(os.path.join(src, 'ventes.csv'), newline='', encoding='utf-8-sig') as f:
        for r in csv.DictReader(f, delimiter=sep):
            p = (r.get(cv['periode']) or '').strip()[:7].replace('/', '-')
            a = (r.get(cv['article']) or '').strip()
            q = nombre(r.get(cv['quantite']))
            if len(p) != 7 or not a or q is None:
                continue
            v = ventes.setdefault(a, {'q': {}, 'd': {}, 'regions': {}})
            v['q'][p] = v['q'].get(p, 0) + q
            d = nombre(r.get(cv.get('ventes_cad', ''), ''))
            if d is not None:
                v['d'][p] = v['d'].get(p, 0) + d
            reg = (r.get(cv.get('region', ''), '') or conf.get('region_par_defaut', 'CA')).strip()
            v['regions'][reg] = v['regions'].get(reg, 0) + q
    cat = {}
    fc = os.path.join(src, 'catalogue.csv')
    if os.path.exists(fc):
        with open(fc, newline='', encoding='utf-8-sig') as f:
            for r in csv.DictReader(f, delimiter=sep):
                a = (r.get(cc['article']) or '').strip()
                if a:
                    cat[a] = {'description': (r.get(cc['description']) or '').strip(), 'famille': (r.get(cc['famille']) or '').strip(),
                              'prix': nombre(r.get(cc.get('prix_liste_cad', ''), '')), 'stock': nombre(r.get(cc.get('stock_actuel', ''), '')),
                              'delai': nombre(r.get(cc.get('delai_semaines', ''), ''))}
    return ventes, cat, ('prive' if src == prive else 'exemple'), src


# --- 2. Classement des articles ----------------------------------------------------------------------------
def profil(y):
    """Syntetos-Boylan : intervalle moyen entre deux ventes (ADI) et variabilité des quantités (CV²)."""
    nz = [v for v in y if v > 0]
    if len(nz) < 2:
        return 'trop peu de ventes'
    adi = len(y) / len(nz)
    m = moy(nz)
    cv2 = (sum((v - m) ** 2 for v in nz) / len(nz)) / m ** 2
    if adi < 1.32:
        return 'régulier' if cv2 < .49 else 'erratique'
    return 'intermittent' if cv2 < .49 else 'irrégulier'


def abc(poids):
    out, cum, tot = {}, 0, sum(poids.values()) or 1
    for a, v in sorted(poids.items(), key=lambda kv: -kv[1]):
        out[a] = 'A' if cum / tot < .8 else 'B' if cum / tot < .95 else 'C'
        cum += v
    return out


# --- 3. Saisonnalité de la famille (connue à la date t seulement) ------------------------------------------------
def indices_saison(series, t, debut):
    """Indice par mois de calendrier, tiré de la somme des articles de la famille (chacun ramené à sa moyenne)
    et de la moyenne mobile centrée sur 12 mois. Seuls les mois <= t servent."""
    tot = [0.0] * (t + 1)
    for y, d0 in series:
        act = y[d0:t + 1]
        m = moy(act) if len(act) >= 6 and moy(act) > 0 else None
        if m:
            for s in range(d0, t + 1):
                tot[s] += y[s] / m
    ratios = [[] for _ in range(12)]
    for s in range(debut + 6, t - 5):
        w = tot[s - 6:s + 7]
        mm = (sum(w[1:-1]) + (w[0] + w[-1]) / 2) / 12
        if mm > 0:
            ratios[(s + debut_mois[0]) % 12].append(tot[s] / mm)
    if any(not r for r in ratios):
        # Historique trop court pour une moyenne mobile centrée (moins de 3 ans) : ratio de chaque mois à la
        # moyenne des 12 derniers mois connus, moins précis mais utilisable dès 12 mois
        ratios = [[] for _ in range(12)]
        for s in range(debut + 11, t + 1):
            mm = moy(tot[s - 11:s + 1])
            if mm > 0:
                ratios[(s + debut_mois[0]) % 12].append(tot[s] / mm)
        ratios = [r if r else [1.0] for r in ratios]
        if t - debut < 11:
            return [1.0] * 12
    idx = [moy(r) for r in ratios]
    k = 12 / sum(idx)
    return [i * k for i in idx]


debut_mois = [0]  # mois de calendrier (0 = janvier) de la première période, fixé à la lecture


def cal(s):
    return (s + debut_mois[0]) % 12


# --- 4. Modèles --------------------------------------------------------------------------------------------------
def croston(y, d0, t, alpha=.1):
    z = p = None
    q = 1
    for s in range(d0, t + 1):
        if y[s] > 0:
            if z is None:
                z, p = y[s], q
            else:
                z += alpha * (y[s] - z)
                p += alpha * (q - p)
            q = 1
        else:
            q += 1
    return 0.0 if z is None else (1 - alpha / 2) * z / p


def prev_saison(y, d0, t, h, idx):
    a = max(d0, t - 11)
    w = list(range(a, t + 1))
    niv = moy([y[s] for s in w]) / (moy([idx[cal(s)] for s in w]) or 1)
    return niv * idx[cal(t + h)]


class Famille:
    """Tient les indices saisonniers et les coefficients du facteur public, partagés par les articles d'une famille."""

    def __init__(self, membres, elan):
        self.membres, self.elan = membres, elan  # membres : [(y, d0)]
        self._idx, self._b = {}, {}

    def idx(self, t):
        if t not in self._idx:
            self._idx[t] = indices_saison(self.membres, t, min(d for _, d in self.membres))
        return self._idx[t]

    def coefs(self, t, h):
        """(constante, effet de l'élan public) estimés avec ce qu'on savait au mois t, sur tous les articles."""
        if (t, h) in self._b:
            return self._b[(t, h)]
        X, Y = [], []
        for y, d0 in self.membres:
            for s in range(max(d0 + 12, 24), t - h + 1):
                if self.elan[s] is None:
                    continue
                f = prev_saison(y, d0, s, h, self.idx(s))
                X.append([1.0, self.elan[s]])
                Y.append(math.log((y[s + h] + 1) / (f + 1)))
        b = ridge(X, Y) if len(Y) >= 24 else [0.0, 0.0]
        self._b[(t, h)] = b
        return b


def prevoir(m, y, d0, t, h, fam):
    if m == 'naif':
        return y[t]
    if m == 'saisonnier':
        return y[t + h - 12] if t + h - 12 >= d0 else y[t]
    if m == 'moy6':
        return moy(y[max(d0, t - 5):t + 1])
    if m == 'croston':
        return croston(y, d0, t)
    f = prev_saison(y, d0, t, h, fam.idx(t))
    if m == 'saison':
        return f
    if m == 'saison_marche':
        b = fam.coefs(t, h)
        e = fam.elan[t] if fam.elan[t] is not None else 0.0
        return max(0.0, (f + 1) * math.exp(b[0] + b[1] * e) - 1)
    raise ValueError(m)


def wape(paires):
    """Erreur absolue cumulée en % des ventes réelles (tient compte des mois à zéro, contrairement au MAPE)."""
    a = sum(r for r, _ in paires)
    return round(sum(abs(r - p) for r, p in paires) / a * 100, 1) if a > 0 else None


# --- 5. Un marché ----------------------------------------------------------------------------------------------
def analyser_marche(dossier, code):
    conf = json.load(open(os.path.join(dossier, 'ventes-articles', 'config.json')))
    ventes, cat, origine, src = lire(dossier, conf)
    fc = os.path.join(src, 'config.json')  # réglages propres à l'export (ex. historique plus court), facultatif
    if origine == 'prive' and os.path.exists(fc):
        conf = {**conf, **json.load(open(fc))}
    toutes = sorted({p for v in ventes.values() for p in v['q']})
    periodes = [toutes[0]]
    while periodes[-1] < toutes[-1]:
        periodes.append(periode_plus(periodes[-1], 1))
    n, H = len(periodes), conf.get('horizon_mois', 6)
    debut_mois[0] = int(periodes[0][5:]) - 1
    O, S = conf.get('origines_test', 18), conf.get('origines_selection', 9)
    origines = list(range(n - 1 - O, n - 1))
    sel, val = set(origines[:S]), set(origines[S:])
    niv = conf.get('niveau_fourchette', 80) / 100

    # Séries publiques : élan (moyenne 3 mois vs 12 mois, en log) de la série qui mène chaque famille
    fh = os.path.join(dossier, 'historique-long.json')
    pub = json.load(open(fh))['series'] if os.path.exists(fh) else {}
    ext = [periode_plus(periodes[0], k) for k in range(-12, n)]

    def elan_de(concept, geo):
        v, g = pv.serie_facteur(pub, {'calcul': 'elan', 'concepts': [concept]}, geo, ext)
        return v[12:], g

    arts = {}
    for a, v in ventes.items():
        y = [v['q'].get(p, 0.0) for p in periodes]
        d0 = next((i for i, q in enumerate(y) if q > 0), None)
        if d0 is None:
            continue
        c = cat.get(a, {})
        dol = sum(v['d'].get(p, 0) for p in periodes[-12:])
        qte = sum(y[-12:])
        prix = dol / qte if dol and qte else c.get('prix') or 0
        reg = max(v['regions'], key=v['regions'].get)
        arts[a] = {'y': y, 'd0': d0, 'famille': c.get('famille') or '?', 'description': c.get('description') or a,
                   'prix': prix, 'stock': c.get('stock'), 'delai': c.get('delai'), 'region': reg, 'ventes_12m': round(dol or qte * prix)}
    classes = abc({a: r['ventes_12m'] for a, r in arts.items()})

    lag = conf.get('delai_publication_mois', 2)
    ff = os.path.join(dossier, 'fiche-marche.json')
    noms = json.load(open(ff)).get('segments', {}) if os.path.exists(ff) else {}
    fams = {}
    for f in sorted({r['famille'] for r in arts.values()}):
        mf = conf.get('moteurs_familles', {})
        concept = mf.get(f, mf.get('_defaut'))
        regs = [r['region'] for r in arts.values() if r['famille'] == f]
        geo = max(set(regs), key=regs.count)
        el, g = elan_de(concept, geo) if concept else ([None] * n, None)
        el = [None] * lag + el[:n - lag]  # au mois t, la série publique n'est connue que jusqu'à t - délai de publication
        fams[f] = {'obj': Famille([(r['y'], r['d0']) for r in arts.values() if r['famille'] == f], el),
                   'concept': concept, 'geo': g}

    sortie, port = [], {m: {'v': [], 'n': []} for m in MODELES + ['retenu']}
    for a, r in sorted(arts.items(), key=lambda kv: -kv[1]['ventes_12m']):
        y, d0, F = r['y'], r['d0'], fams[r['famille']]
        fam = F['obj']
        hist = n - d0
        dispo = [m for m in MODELES if (m != 'saison_marche' or F['concept']) and (hist >= 24 or m not in ('saisonnier', 'saison', 'saison_marche'))]
        ori = [t for t in origines if t - d0 >= max(6, min(12, hist - O))]
        err = {m: {} for m in dispo}
        for t in ori:
            for h in range(1, H + 1):
                if t + h < n:
                    for m in dispo:
                        err[m][(t, h)] = (y[t + h], prevoir(m, y, d0, t, h, fam))
        sc = {m: {'modele': m, 'libelle': LIBELLES[m],
                  'erreur_selection': wape([v for (t, h), v in err[m].items() if t in sel]),
                  'erreur_validation': wape([v for (t, h), v in err[m].items() if t in val])} for m in dispo}
        ok = [m for m in dispo if sc[m]['erreur_selection'] is not None and sc[m]['erreur_validation'] is not None]
        if 'naif' in ok:
            gagnant = min(ok, key=lambda m: sc[m]['erreur_selection'])
            bat = sc[gagnant]['erreur_validation'] < sc['naif']['erreur_validation']
            retenu = gagnant if bat else 'naif'
        else:  # article trop récent pour un test : on prend la moyenne 6 mois, sans prétendre l'avoir validée
            gagnant, bat, retenu = None, None, 'moy6'
        for m in dispo:
            for (t, h), (re, pr) in err[m].items():
                if t in val:
                    port[m]['v'].append((re * r['prix'], pr * r['prix']))
        for (t, h), (re, pr) in err[retenu].items():
            if t in val:
                port['retenu']['v'].append((re * r['prix'], pr * r['prix']))

        # Fourchette : erreurs relatives du modèle retenu ; bâtie sur le choix, vérifiée sur le jugement
        rel = lambda ts: [(re - pr) / max(pr, 1) for (t, h), (re, pr) in err[retenu].items() if t in ts]
        rs, rv = rel(sel), [(t, h, re, pr) for (t, h), (re, pr) in err[retenu].items() if t in val]
        couverture = None
        if len(rs) >= 12 and rv:
            lo, hi = quantile(rs, (1 - niv) / 2), quantile(rs, 1 - (1 - niv) / 2)
            dedans = sum(1 for t, h, re, pr in rv if max(0, pr + lo * max(pr, 1)) <= re <= pr + hi * max(pr, 1))
            couverture = round(dedans / len(rv) * 100)
        toutes_rel = rel(sel | val)
        lo, hi = (quantile(toutes_rel, (1 - niv) / 2), quantile(toutes_rel, 1 - (1 - niv) / 2)) if len(toutes_rel) >= 12 else (-.5, .5)

        t0 = n - 1
        prev = []
        for h in range(1, H + 1):
            v = prevoir(retenu, y, d0, t0, h, fam)
            prev.append({'periode': periode_plus(periodes[-1], h), 'valeur': round(v, 1),
                         'bas': round(max(0, v + lo * max(v, 1)), 1), 'haut': round(v + hi * max(v, 1), 1)})
        tot = sum(p['valeur'] for p in prev)
        an_avant = [y[t0 + h - 12] for h in range(1, H + 1) if t0 + h - 12 >= d0]
        vs_an = round((tot / sum(an_avant) - 1) * 100, 1) if len(an_avant) == H and sum(an_avant) else None
        vs_6 = round((tot / sum(y[-6:]) - 1) * 100, 1) if sum(y[-6:]) else None

        # Stock : point de commande = demande haute (80 %) pendant le délai fournisseur
        stock, action, detail, pc, couv, qte_cmd = r['stock'], None, None, None, None, None
        if stock is not None:
            L = (r['delai'] or 4) / 4.345
            cumul = lambda k: sum(p[k] * min(1, max(0, L - i)) for i, p in enumerate(prev))
            pc = math.ceil(cumul('haut'))
            couv = round(stock / (tot / H), 1) if tot > 0 else None
            if stock < pc:
                qte_cmd = math.ceil(pc + prev[0]['valeur'] - stock)
                action, detail = 'Commander', f"Stock {round(stock)} sous le point de commande {pc} (délai {fr(r['delai'] or 4)} sem.) : commander {qte_cmd} unités."
            elif couv is not None and (couv > 9 or (couv > 6 and (vs_an or 0) < 0)):
                action, detail = 'Surstock', f"{fr(couv)} mois de stock alors que la demande prévue {'baisse' if (vs_an or 0) < 0 else 'ne le justifie pas'} : ralentir les achats."
            else:
                action, detail = 'OK', f"{fr(couv)} mois de stock, au-dessus du point de commande ({pc})."
        sortie.append({
            'article': a, 'description': r['description'], 'famille': r['famille'], 'famille_libelle': noms.get(r['famille'], r['famille']), 'abc': classes[a],
            'profil': profil(y[max(d0, n - 24):]), 'historique_mois': hist, 'prix_moyen': round(r['prix'], 2),
            'ventes_12m_cad': r['ventes_12m'], 'quantite_12m': round(sum(y[-12:])),
            'modele_retenu': retenu, 'modele_retenu_libelle': LIBELLES[retenu], 'gagnant_selection': gagnant,
            'bat_le_naif': bat, 'erreur_validation': sc.get(retenu, {}).get('erreur_validation'),
            'erreur_naif': sc.get('naif', {}).get('erreur_validation'),
            'gain_vs_naif_pct': round((1 - sc[retenu]['erreur_validation'] / sc['naif']['erreur_validation']) * 100) if bat else (0 if bat is False else None),
            'couverture_fourchette': couverture, 'niveau': round(niv * 100),
            'modeles': [sc[m] for m in dispo], 'previsions': prev,
            'cumul': {'quantite': round(tot), 'bas': round(sum(p['bas'] for p in prev)), 'haut': round(sum(p['haut'] for p in prev)),
                      'ventes_cad': round(tot * r['prix']), 'vs_an_avant_pct': vs_an, 'vs_6_derniers_mois_pct': vs_6},
            'stock': stock, 'delai_semaines': r['delai'], 'point_commande': pc, 'couverture_mois': couv,
            'a_commander': qte_cmd, 'action': action, 'action_detail': detail,
            'recent': [{'periode': periodes[s], 'valeur': y[s]} for s in range(max(d0, n - 24), n)],
        })

    # Familles : tes articles contre le marché public
    familles = []
    for f, F in fams.items():
        rows = [s for s in sortie if s['famille'] == f]
        av = sum(s['cumul']['ventes_cad'] for s in rows)
        ref = sum(arts[s['article']]['prix'] * sum(arts[s['article']]['y'][n - 1 + h - 12] for h in range(1, H + 1)) for s in rows)
        el = F['obj'].elan[n - 1]
        b = [F['obj'].coefs(n - 1, h) for h in range(1, H + 1)] if F['concept'] else None
        effet = round((math.exp(moy([bb[1] * (el or 0) for bb in b])) - 1) * 100, 1) if b and el is not None else None
        pair = {m: [] for m in ('saison', 'saison_marche')}
        for s in rows:
            d = {x['modele']: x['erreur_validation'] for x in s['modeles']}
            if d.get('saison') is not None and d.get('saison_marche') is not None:
                pair['saison'].append(d['saison'] * s['ventes_12m_cad'])
                pair['saison_marche'].append(d['saison_marche'] * s['ventes_12m_cad'])
        poids = sum(s['ventes_12m_cad'] for s in rows if any(x['modele'] == 'saison_marche' and x['erreur_validation'] is not None for x in s['modeles']))
        apport = round((sum(pair['saison']) - sum(pair['saison_marche'])) / poids, 1) if poids and pair['saison'] else None
        vs = round((av / ref - 1) * 100, 1) if ref else None
        lib = conf.get('moteurs_libelles', {}).get(F['concept'], F['concept'])
        txt = f"{len(rows)} article(s), {fr(round(av / 1000))} k$ prévus sur 6 mois"
        txt += f", {'+' if (vs or 0) >= 0 else ''}{fr(vs)} % vs les mêmes mois l'an dernier." if vs is not None else '.'
        if F['concept'] and el is not None:
            txt += (f" Moteur public : {lib} ({F['geo']}), élan actuel {'+' if el >= 0 else ''}{fr(round(el * 100, 1))} % "
                    f"(moyenne 3 mois vs 12 mois), ce qui {'ajoute' if (effet or 0) >= 0 else 'retire'} {fr(abs(effet or 0))} % à la prévision.")
            if apport is not None:
                txt += (f" Sur les mois de test, ajouter ce moteur a {'réduit' if apport > 0 else 'augmenté'} l'erreur de "
                        f"{fr(abs(apport))} point(s).")
        familles.append({'famille': f, 'famille_libelle': noms.get(f, f), 'articles': len(rows), 'ventes_12m_cad': sum(s['ventes_12m_cad'] for s in rows),
                         'ventes_6m_prevues_cad': av, 'vs_an_avant_pct': vs, 'moteur_public': F['concept'],
                         'moteur_libelle': lib, 'moteur_geo': F['geo'],
                         'elan_public_pct': round(el * 100, 1) if el is not None else None, 'effet_moteur_pct': effet,
                         'apport_moteur_points': apport, 'lecture': txt})
    familles.sort(key=lambda r: -r['ventes_12m_cad'])

    concours = [{'modele': m, 'libelle': LIBELLES[m] if m != 'retenu' else 'Meilleur modèle choisi pour chaque article',
                 'erreur_validation': wape(port[m]['v'])} for m in MODELES + ['retenu'] if port[m]['v']]
    e = {c['modele']: c['erreur_validation'] for c in concours}
    testes = [s for s in sortie if s['bat_le_naif'] is not None]
    return {
        'marche': code, 'genere_le': AUJ.isoformat(), 'donnees': origine,
        'avertissement': ("Données FICTIVES (exemple) : codes, quantités, prix et stocks inventés. Le rythme suit de vraies "
                          "séries publiques du Québec avec 2 à 3 mois de retard, donc le lien avec le marché est construit : "
                          "seul ton export réel dira s'il tient.") if origine == 'exemple' else conf.get('note'),
        'periode_debut': periodes[0], 'derniere_periode': periodes[-1], 'horizon_mois': H,
        'methode': (f"Test à origine glissante sur {O} mois : choix du modèle de chaque article sur les {S} premiers, jugement "
                    f"sur les {O - S} derniers (jamais vus au moment du choix). Retenu seulement s'il bat le naïf. Erreur = "
                    "écart absolu cumulé en % des ventes réelles (WAPE), pondérée en dollars pour le portefeuille. "
                    f"Fourchette à {round(niv * 100)} % tirée des erreurs passées."),
        'resume': {'articles': len(sortie), 'testes': len(testes), 'battent_le_naif': sum(1 for s in testes if s['bat_le_naif']),
                   'erreur_portefeuille': e.get('retenu'), 'erreur_naif': e.get('naif'),
                   'gain_vs_naif_pct': round((1 - e['retenu'] / e['naif']) * 100) if e.get('retenu') and e.get('naif') else None,
                   'couverture_fourchette': round(moy([s['couverture_fourchette'] for s in sortie if s['couverture_fourchette'] is not None])),
                   'ventes_6m_prevues_cad': sum(s['cumul']['ventes_cad'] for s in sortie),
                   'a_commander': sum(1 for s in sortie if s['action'] == 'Commander'),
                   'surstock': sum(1 for s in sortie if s['action'] == 'Surstock'),
                   'valeur_surstock_cad': round(sum(max(0, s['stock'] - s['cumul']['quantite']) * s['prix_moyen']
                                                    for s in sortie if s['action'] == 'Surstock'))},
        'concours': concours, 'familles': familles, 'articles': sortie,
        'format': {'ventes.csv': 'periode (AAAA-MM ou date), article, quantite ; facultatif : ventes_cad, region (ex. CA-QC)',
                   'catalogue.csv': 'article, description, famille (code du pilier, ex. RSI) ; facultatif : prix_liste_cad, stock_actuel, delai_semaines',
                   'ou': f'{os.path.basename(dossier)}/ventes-articles/prive/ (jamais publié sur GitHub)'},
    }, origine


def analyser(base, code=None):
    out = []
    for d in sorted(os.listdir(base)):
        dossier = os.path.join(base, d)
        if not os.path.exists(os.path.join(dossier, 'ventes-articles', 'config.json')):
            continue
        m = json.load(open(os.path.join(dossier, 'marche.json')))['code']
        if code and m != code:
            continue
        res, origine = analyser_marche(dossier, m)
        json.dump(res, open(os.path.join(dossier, 'ventes-articles', origine, 'prevision-articles.json'), 'w'), ensure_ascii=False, indent=1)
        out.append(res)
    return out


if __name__ == '__main__':
    args = [a for a in sys.argv[1:] if not a.startswith('--')]
    for res in analyser(BASE, args[0].upper() if args else None):
        r = res['resume']
        print(res['marche'], res['donnees'], f"{r['articles']} articles, {r['battent_le_naif']}/{r['testes']} battent le naïf ;",
              f"portefeuille {r['erreur_portefeuille']} % vs naïf {r['erreur_naif']} % ({r['gain_vs_naif_pct']} % plus précis)")
        for c in res['concours']:
            print('   ', f"{c['modele']:<14}", c['erreur_validation'])
        for f in res['familles']:
            print('  ', f['famille'], f['lecture'])
        for s in res['articles']:
            print('    ', f"{s['article']:<11} {s['abc']} {s['profil']:<12} {s['modele_retenu']:<14} {s['erreur_validation']} vs {s['erreur_naif']}",
                  f"couv {s['couverture_fourchette']}", s['cumul']['vs_an_avant_pct'], s['action'])
