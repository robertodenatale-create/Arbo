"""
Client minimo per l'API di Keepa (https://keepa.com/#!api).

La chiave si legge dalla variabile d'ambiente KEEPA_API_KEY: non scriverla nel codice.
Ogni prodotto richiesto consuma token del tuo piano Keepa (circa 1 token a prodotto
con stats; di più se chiedi offerte o storico completo).

Con demo=True usa dati finti (demo_data.py) per provare tutto senza chiave.
"""

from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request

# Codici mercato Keepa
DOMINI = {"it": 8, "de": 3, "fr": 4, "es": 9}

# Indici delle serie nei campi stats.current / stats.avg90
AMAZON, NEW, SALES_RANK, COUNT_NEW, BUY_BOX = 0, 1, 3, 11, 18


def _prezzo(serie, idx):
    """Keepa esprime i prezzi in centesimi; -1 o assente = nessun dato."""
    if not serie or len(serie) <= idx or serie[idx] is None or serie[idx] < 0:
        return None
    return serie[idx] / 100


def _intero(serie, idx):
    if not serie or len(serie) <= idx or serie[idx] is None or serie[idx] < 0:
        return None
    return serie[idx]


def riassumi(p: dict, mercato: str) -> dict:
    """Riduce l'oggetto prodotto di Keepa ai campi che servono all'analisi."""
    st = p.get("stats") or {}
    cur, avg = st.get("current"), st.get("avg90")

    buy_box = st.get("buyBoxPrice")
    buy_box = buy_box / 100 if buy_box and buy_box > 0 else None
    prezzo = buy_box or _prezzo(cur, BUY_BOX) or _prezzo(cur, NEW) or _prezzo(cur, AMAZON)

    fba = (p.get("fbaFees") or {}).get("pickAndPackFee")
    referral = p.get("referralFeePercentage") or p.get("referralFeePercent")

    return {
        "mercato": mercato,
        "asin": p.get("asin"),
        "titolo": (p.get("title") or "")[:80],
        "ean": (p.get("eanList") or [None])[0],
        "prezzo": prezzo,                                   # prezzo attuale (Buy Box se c'è)
        "prezzo_medio_90g": _prezzo(avg, BUY_BOX) or _prezzo(avg, NEW),
        "amazon_vende": _prezzo(cur, AMAZON) is not None,   # Amazon stessa sul listing
        "offerte_nuovo": _intero(cur, COUNT_NEW) or 0,
        "sales_rank": _intero(cur, SALES_RANK),
        # Vendite/mese: dato "X acquistati nel mese" se c'è, altrimenti cali di rank a 30g
        "vendite_mese": p.get("monthlySold") or st.get("salesRankDrops30") or 0,
        "commissione_pct": referral / 100 if referral else None,
        "tariffa_fba": fba / 100 if fba and fba > 0 else None,
    }


class KeepaClient:
    BASE = "https://api.keepa.com"

    def __init__(self, api_key: str | None = None, demo: bool = False):
        self.demo = demo
        self.key = api_key or os.environ.get("KEEPA_API_KEY")
        if not self.key and not demo:
            raise RuntimeError("Imposta la variabile d'ambiente KEEPA_API_KEY oppure usa --demo")
        self.token_rimasti = None

    def _get(self, endpoint: str, params: dict, tentativi: int = 3) -> dict:
        if self.demo:
            import demo_data
            return demo_data.risposta(endpoint, params)

        url = f"{self.BASE}/{endpoint}?" + urllib.parse.urlencode({"key": self.key, **params})
        for _ in range(tentativi):
            try:
                with urllib.request.urlopen(url, timeout=60) as r:
                    data = json.load(r)
                self.token_rimasti = data.get("tokensLeft")
                if data.get("error"):
                    raise RuntimeError(f"Errore Keepa: {data['error']}")
                return data
            except urllib.error.HTTPError as e:
                if e.code == 429:  # token finiti: aspetta la ricarica
                    attesa = 60
                    try:
                        attesa = max(1, json.load(e).get("refillIn", 60000) / 1000)
                    except Exception:
                        pass
                    print(f"Token Keepa esauriti, attendo {attesa:.0f}s…")
                    time.sleep(attesa)
                    continue
                raise
        raise RuntimeError("Keepa non risponde dopo vari tentativi")

    def prodotti(self, mercato: str, asin: list[str] | None = None, ean: list[str] | None = None) -> list[dict]:
        """Dati per ASIN (max 100 per chiamata) oppure per codici EAN/UPC."""
        params = {"domain": DOMINI[mercato], "stats": 90, "buybox": 1}
        if asin:
            params["asin"] = ",".join(asin)
        elif ean:
            params["code"] = ",".join(ean)
        else:
            return []
        return [riassumi(p, mercato) for p in self._get("product", params).get("products", [])]

    def offerte(self, mercato: str, sconto_min: float = 0.40, prezzo_min: float = 40,
                prezzo_max: float = 300, quanti: int = 30) -> list[str]:
        """
        ASIN dei prodotti il cui prezzo "nuovo" è sceso di almeno sconto_min rispetto
        alla media degli ultimi 90 giorni (endpoint "deal" di Keepa, max 150 per pagina).
        Serve solo a trovare i candidati: i conti veri si fanno poi sui dati di prodotto.
        """
        selezione = {
            "page": 0, "domainId": DOMINI[mercato],
            "priceTypes": [NEW],          # prezzo del nuovo
            "dateRange": 3,               # confronto con la media a 90 giorni
            "isRangeEnabled": True,
            "deltaPercentRange": [int(sconto_min * 100), 95],
            "currentRange": [int(prezzo_min * 100), int(prezzo_max * 100)],
            "isOutOfStock": False, "filterErotic": True,
        }
        dati = self._get("deal", {"domain": DOMINI[mercato], "selection": json.dumps(selezione)})
        elenco = (dati.get("deals") or {}).get("dr") or []
        return [d["asin"] for d in elenco[:quanti] if d.get("asin")]

    def cerca(self, mercato: str, testo: str, quanti: int = 5) -> list[dict]:
        """Ricerca per parole chiave, come la barra di ricerca di Amazon."""
        params = {"domain": DOMINI[mercato], "type": "product", "term": testo, "stats": 90}
        risultati = self._get("search", params).get("products", [])
        return [riassumi(p, mercato) for p in risultati[:quanti]]
