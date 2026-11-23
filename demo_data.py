"""Dati finti con la stessa forma delle risposte Keepa, per provare il tool senza chiave."""

from __future__ import annotations

# asin: titolo, ean, {mercato: (prezzo €, amazon_vende, offerte, vendite_mese)}, commissione %, fba €
_CATALOGO = {
    "B0DEMO0001": ("Frullatore portatile USB 380ml", "8051234000011",
                   {"it": (34.90, False, 4, 220), "de": (22.99, False, 9, 900),
                    "fr": (27.50, False, 6, 400), "es": (25.99, False, 5, 300)}, 15, 3.20),
    "B0DEMO0002": ("Lampada LED da scrivania dimmerabile", "8051234000028",
                   {"it": (39.99, True, 12, 600), "de": (29.99, True, 20, 1500),
                    "fr": (36.00, True, 10, 700), "es": (37.50, False, 7, 350)}, 15, 4.10),
    "B0DEMO0003": ("Set 6 contenitori ermetici vetro", "8051234000035",
                   {"it": (44.90, False, 3, 150), "de": (41.90, False, 8, 500),
                    "fr": (43.00, False, 4, 220), "es": (39.90, False, 3, 120)}, 15, 5.60),
    "B0DEMO0004": ("Organizer cavi da scrivania in silicone", "8051234000042",
                   {"it": (16.99, False, 6, 450), "de": (12.49, False, 15, 1200),
                    "fr": (14.99, False, 9, 500), "es": (13.99, False, 6, 300)}, 15, 2.70),
    "B0DEMO0005": ("Spazzolino elettrico sonico con 4 testine", "8051234000059",
                   {"it": (89.90, False, 5, 380), "de": (47.99, False, 11, 1400),
                    "fr": (69.90, False, 6, 500), "es": (64.99, False, 4, 260)}, 15, 3.50),
    "B0DEMO0006": ("Macchina sottovuoto per alimenti con rotoli", "8051234000066",
                   {"it": (79.99, False, 4, 260), "de": (41.99, False, 10, 1100),
                    "fr": (62.00, False, 5, 300), "es": (58.90, False, 4, 200)}, 15, 4.20),
    "B0DEMO0007": ("Rasoio elettrico uomo ricaricabile", "8051234000073",
                   {"it": (99.00, True, 9, 700), "de": (52.90, True, 14, 2000),
                    "fr": (74.90, True, 8, 600), "es": (71.00, False, 6, 300)}, 15, 3.40),
    "B0DEMO0008": ("Bilancia pesapersone smart", "8051234000080",
                   {"it": (69.90, False, 3, 40), "de": (35.90, False, 8, 600),
                    "fr": (49.90, False, 4, 150), "es": (47.00, False, 3, 90)}, 15, 4.60),
}

_RICERCHE = {
    "frullatore portatile": ["B0DEMO0001"],
    "lampada led scrivania": ["B0DEMO0002"],
    "contenitori vetro ermetici": ["B0DEMO0003"],
    "organizer cavi": ["B0DEMO0004"],
}

_MERCATO = {8: "it", 3: "de", 4: "fr", 9: "es"}


def _prodotto(asin, mercato):
    titolo, ean, mercati, comm, fba = _CATALOGO[asin]
    if mercato not in mercati:
        return None
    prezzo, amazon, offerte, vendite = mercati[mercato]
    cent = int(prezzo * 100)
    current = [-1] * 19
    current[0] = cent if amazon else -1
    current[1] = cent
    current[3] = 5000
    current[11] = offerte
    current[18] = cent
    avg90 = list(current)
    avg90[18] = int(cent * (1.04 if mercato == "it" else 1.75))  # all'estero il prezzo è in forte calo
    return {
        "asin": asin, "title": titolo, "eanList": [ean], "monthlySold": vendite,
        "referralFeePercentage": comm, "fbaFees": {"pickAndPackFee": int(fba * 100)},
        "stats": {"current": current, "avg90": avg90, "buyBoxPrice": cent},
    }


def risposta(endpoint, params):
    mercato = _MERCATO[params["domain"]]
    if endpoint == "product":
        if "asin" in params:
            asins = params["asin"].split(",")
        else:
            codici = params["code"].split(",")
            asins = [a for a, v in _CATALOGO.items() if v[1] in codici]
    elif endpoint == "search":
        termine = params["term"].lower()
        asins = next((v for k, v in _RICERCHE.items() if k in termine or termine in k), [])
    elif endpoint == "deal":
        return {"deals": {"dr": [{"asin": a} for a, v in _CATALOGO.items() if mercato in v[2]]},
                "tokensLeft": 999}
    else:
        asins = []
    prodotti = [p for a in asins if a in _CATALOGO and (p := _prodotto(a, mercato))]
    return {"products": prodotti, "tokensLeft": 999}
