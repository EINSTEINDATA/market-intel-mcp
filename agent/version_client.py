"""Ce qu'un client a le droit de voir (noyau) : retire les chiffres non revendables.

Règle : agent/non-revendables.json nomme les organismes dont les données ne peuvent pas être revendues. Dans une version
client, toute ligne qui les cite (texte ou source) est retirée, sans rien à marquer à la main. Deux champs l'ajustent :
  "client": {…}      remplace des champs de la ligne pour la version client (valeur null = champ retiré) ; la ligne reste
                     si, une fois remplacée, elle ne cite plus l'organisme ;
  "revente": false   retire la ligne même si elle ne nomme pas l'organisme (ex. un chiffre repris sans sa source).
L'app privée de JAY ignore ces deux champs et montre tout.
"""
import json
import os
import re

_ICI = os.path.dirname(os.path.abspath(__file__))
_F = json.load(open(os.path.join(_ICI, 'non-revendables.json'), encoding='utf-8'))
# Chiffres repris sans nommer leur source : fichier privé, absent du dépôt public (dont les données sont déjà nettoyées).
_PRIVE = os.path.join(_ICI, 'non-revendables-prive.json')
LISTE_COMPLETE = os.path.exists(_PRIVE)
_REPRIS = json.load(open(_PRIVE, encoding='utf-8'))['chiffres_repris'] if LISTE_COMPLETE else {}
NOMS = re.compile('|'.join(_F['motifs']), re.I)
CHIFFRES = {m: re.compile('|'.join(c), re.I) for m, c in _REPRIS.items()}


def cite(x, marche=None):
    """Vrai si l'objet (ou le texte) nomme un organisme non revendable, ou reprend un de ses chiffres connus dans ce marché."""
    t = x if isinstance(x, str) else json.dumps(x, ensure_ascii=False)
    return bool(NOMS.search(t) or (marche in CHIFFRES and CHIFFRES[marche].search(t)))


def ligne_client(r):
    """La ligne telle qu'un client la voit, ou None si elle doit disparaître."""
    if r.get('revente') is False:
        return None
    n = {k: v for k, v in r.items() if k not in ('client', 'revente')}
    for k, v in (r.get('client') or {}).items():
        if v is None:
            n.pop(k, None)
        else:
            n[k] = v
    return None if cite(n, n.get('marche') or n.get('code')) else n


def lignes_client(rs):
    return [n for n in map(ligne_client, rs) if n is not None]
