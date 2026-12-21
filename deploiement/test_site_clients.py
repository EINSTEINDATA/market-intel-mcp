"""Tests sans réseau des versions clients : python3 deploiement/test_site_clients.py"""
import json, os, re, subprocess, sys, tempfile, unittest
from pathlib import Path
RACINE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE / 'agent'))
from version_client import CHIFFRES, cite, ligne_client


def construire(clients):
    t = Path(tempfile.mkdtemp())
    (t / 'clients.json').write_text(json.dumps(clients), encoding='utf-8')
    r = subprocess.run([sys.executable, '-I', str(RACINE / 'deploiement/construire_site_clients.py'), str(t / 'd'), '--clients', str(t / 'clients.json')],
                       env={**os.environ, 'MI_BASE': str(RACINE) + '/'}, capture_output=True, text=True)
    return r, t / 'd' / 'site'


class TestSiteClients(unittest.TestCase):
    def test_forfaits(self):
        r, d = construire([{'code': 'client-a1', 'forfait': 'essentiel', 'marches': ['DME']}, {'code': 'client-b2', 'forfait': 'pro'}])
        self.assertEqual(r.returncode, 0, r.stderr)
        codes = lambda c: [m['code'] for m in json.loads((d / c / 'data/marches.json').read_text())]
        self.assertEqual(codes('client-a1'), ['DME'])
        self.assertEqual(len(codes('client-b2')), len(json.loads((RACINE / '_dashboard/marches.json').read_text())))
        for f in (d / 'client-a1/data').glob('*.json'):
            if f.name not in ('scian.json', 'marches.json'):
                self.assertLessEqual({x['marche'] for x in json.loads(f.read_text())}, {'DME'}, f.name)
        self.assertNotIn('GitHub', (d / 'client-a1/index.html').read_text())

    def test_refus(self):
        for c in ({'code': 'abcd', 'forfait': 'essentiel'}, {'code': 'abcd', 'forfait': 'essentiel', 'marches': ['DME', 'CVC']},
                  {'code': 'abcd', 'forfait': 'or'}, {'code': '../x', 'forfait': 'pro'}, {'code': 'abcd', 'forfait': 'pro', 'marches': ['ZZZ']}):
            r, d = construire([c])
            self.assertNotEqual(r.returncode, 0, c)
            self.assertIn('ARRÊT', r.stderr)

    def test_non_revendable(self):
        self.assertIsNone(ligne_client({'signal': 'Sondage EFC T4', 'marche': 'DME'}))
        self.assertIsNone(ligne_client({'source': 'https://www.hrai.ca/x.pdf', 'marche': 'CVC'}))
        self.assertIsNone(ligne_client({'hausse': 60, 'revente': False}))
        self.assertEqual(ligne_client({'a': 'HRAI', 'b': 1, 'client': {'a': 'StatCan', 'b': None}}), {'a': 'StatCan'})
        self.assertIsNone(ligne_client({'a': 'x', 'b': 'HRAI', 'client': {'a': 'StatCan'}}))
        self.assertTrue(cite('voir electrofed.com'))

    def test_chiffre_repris(self):
        ancien = dict(CHIFFRES)
        try:
            CHIFFRES['CVC'] = re.compile('12[ ]?345')  # chiffre fictif : les vrais sont hors du dépôt public
            self.assertTrue(cite('12 345 unités', 'CVC'))
            self.assertFalse(cite('12 345 unités', 'SOL'))
        finally:
            CHIFFRES.clear()
            CHIFFRES.update(ancien)

    def test_depot_public(self):
        r = subprocess.run([sys.executable, '-I', str(RACINE / 'agent/version_publique.py'), '--verifier'],
                           env={**os.environ, 'MI_BASE': str(RACINE) + '/'}, capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)


if __name__ == '__main__':
    unittest.main()
