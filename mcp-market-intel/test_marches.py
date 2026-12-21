"""Tests sans réseau de la création d'un marché : python mcp-market-intel/test_marches.py"""
import copy, json, shutil, sys, tempfile, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import marches as M
import server as S

DEMANDE = '''> SIGMA-MARCHE:{"v":1,"marche":"Marché d'essai","geos":["CA","CA-QC","XX"],
> "segments":[["Scieries d'essai","3211"],["Sans code",""]],"clients":["Constructeurs"]}
Merci'''


class FauxStatCan:
    API, NOM = "", "Statistique Canada"
    panne = False

    def serie(self, spec, geo, n):
        if self.panne and n > 2:
            raise OSError("panne")
        a = S.datetime.date.today().year
        return {"points": [{"periode": f"{a - 1 + (i > 11)}-{i % 12 + 1:02d}", "valeur": 1000.0 + 10 * i} for i in range(13)], "ref": "x", "url": "https://www150.statcan.gc.ca/"}


class TestMarches(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        (self.tmp / "mcp").mkdir()
        self.avant = (M.RACINE, M.ICI, copy.deepcopy(S.CONF), dict(S.CONNECTEURS), S._membre_scian)
        M.RACINE, M.ICI = self.tmp, self.tmp / "mcp"
        self.sc = FauxStatCan()
        S.CONNECTEURS["statcan"] = self.sc
        S._membre_scian = lambda pid, pos, scian, *a: (1, scian, "Nom officiel")

    def tearDown(self):
        M.RACINE, M.ICI, conf, con, S._membre_scian = self.avant
        S.CONF.clear(); S.CONF.update(conf)
        S.CONNECTEURS.clear(); S.CONNECTEURS.update(con)
        shutil.rmtree(self.tmp)

    def test_lecture(self):
        d = M.lire_demande(DEMANDE)
        self.assertEqual(d["geos"], ["CA", "CA-QC"])
        self.assertEqual([s["scian"] for s in d["segments"]], ["3211", ""])
        self.assertIn("erreur", M.lire_demande("rien"))
        self.assertIn("erreur", M.lire_demande('SIGMA-MARCHE:{"marche":"x'))

    def test_refus(self):
        s = [{"nom": "A", "scian": "3211"}]
        for d in ({"nom": "Bois", "segments": [{"nom": "A", "scian": "../x"}]}, {"nom": "Bois", "segments": []},
                  {"nom": "", "segments": s}, {"nom": "Bois", "segments": s * 1 + [{"nom": f"s{i}", "scian": "3211"} for i in range(12)]},
                  {"nom": "Bois", "code": "../", "segments": s}, {"nom": "Bois", "code": "DME", "segments": s}):
            self.assertIn("erreur", M.creer(S, d, True))
        self.assertEqual([p.name for p in self.tmp.iterdir()], ["mcp"])

    def test_apercu_puis_creation(self):
        d = {**M.lire_demande(DEMANDE), "code": "ESS"}
        conf = copy.deepcopy(S.CONF)
        self.assertFalse(M.creer(S, d)["ecrit"])
        self.assertEqual(conf, S.CONF)
        r = M.creer(S, d, True)
        self.assertTrue(r["ecrit"], r)
        dos = self.tmp / r["dossier"]
        self.assertEqual(json.loads((dos / "marche.json").read_text())["statut"], M.PREPARATION)
        self.assertEqual(json.loads((dos / "segments.json").read_text())[0]["tendance"], "En hausse")
        self.assertIn("Sans code", json.loads((dos / "fiche-marche.json").read_text())["segments"].values())
        self.assertIn("erreur", M.creer(S, d, True))              # deux fois : refusé
        m = json.loads((dos / "marche.json").read_text()); m.pop("statut"); M._ecrire(dos / "marche.json", m)
        self.assertFalse(M.remplir(dos))                         # marché validé : jamais réécrit

    def test_panne_ne_laisse_rien(self):
        self.sc.panne = True
        conf = copy.deepcopy(S.CONF)
        self.assertIn("erreur", M.creer(S, {**M.lire_demande(DEMANDE), "code": "ESS"}, True))
        self.assertEqual([p.name for p in self.tmp.iterdir()], ["mcp"])
        self.assertEqual(conf, S.CONF)

    def test_segment_partage(self):
        self.assertEqual(S._id_concept("ESS", "Batteries et piles", "335910"), "seg_batteries_et_piles")
        self.assertEqual(S._id_concept("ESS", "Batteries et piles", "9999"), "seg_batteries_et_piles_ess")
        p = S._preparer_segment("ESS", "Batteries et piles", "335910", [])
        S._enregistrer_segment(S.CONF, "ESS", p)
        self.assertEqual(S.CONF["concepts"]["seg_batteries_et_piles"]["marches"], ["SOL", "ESS"])


if __name__ == "__main__":
    unittest.main()
