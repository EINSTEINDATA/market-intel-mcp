import json, time, urllib.request
# L'en-tête User-Agent garde le lien du dépôt : le pare-feu d'EIA (Akamai) refuse « market-intel-mcp/2.0 » seul.
def appel(url, methode="GET", corps=None, texte=False):
    data = json.dumps(corps).encode() if corps is not None else None
    req = urllib.request.Request(url, data=data, method=methode,
                                 headers={"Content-Type": "application/json", "User-Agent": "market-intel-mcp/2.0 (+https://github.com/einsteindata/market-intel-mcp)"})
    for essai in range(3):
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                b = r.read().decode("utf-8")
                return b if texte else json.loads(b)
        except Exception:
            if essai == 2:
                raise
            time.sleep(2 * (essai + 1))
