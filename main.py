"""
Uso:
  python main.py ue watchlist.csv            # arbitraggio Amazon DE/FR/ES -> IT
  python main.py cina fornitori.csv          # verifica prodotti dei fornitori cinesi
  python main.py offerte                     # cerca da solo i cali di prezzo su DE/FR/ES
Aggiungi --demo per provare con dati finti, senza chiave Keepa.
I risultati finiscono in output/*.csv (separatore ; e virgola decimale, si aprono in Excel).
"""

from __future__ import annotations

import argparse
import csv
import os
from datetime import datetime

from analisi import arbitraggio_ue, caccia_offerte, fornitori_cina
from keepa_client import KeepaClient
from margine import Fiscale


def leggi_csv(percorso):
    with open(percorso, newline="", encoding="utf-8-sig") as f:
        testo = f.read()
    sep = ";" if testo.count(";") > testo.count(",") else ","
    return list(csv.DictReader(testo.splitlines(), delimiter=sep))


def scrivi_csv(righe, nome):
    os.makedirs("output", exist_ok=True)
    percorso = f"output/{nome}_{datetime.now():%Y%m%d_%H%M}.csv"
    if not righe:
        return None
    campi = list(dict.fromkeys(k for r in righe for k in r))
    with open(percorso, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=campi, delimiter=";")
        w.writeheader()
        for r in righe:
            w.writerow({k: (str(v).replace(".", ",") if isinstance(v, float) else v) for k, v in r.items()})
    return percorso


def stampa(righe, colonne):
    print(" | ".join(colonne))
    for r in righe:
        print(" | ".join(str(r.get(c, "")) for c in colonne))


def main():
    ap = argparse.ArgumentParser(description="Analisi arbitraggio Amazon e fornitori")
    ap.add_argument("modo", choices=["ue", "cina", "offerte"])
    ap.add_argument("file", nargs="?", help="CSV di input (non serve per 'offerte')")
    ap.add_argument("--sconto-min", type=float, default=0.40, help="offerte: calo minimo sulla media 90g")
    ap.add_argument("--prezzo-min", type=float, default=40.0)
    ap.add_argument("--prezzo-max", type=float, default=300.0)
    ap.add_argument("--max-venditori", type=int, default=6)
    ap.add_argument("--min-vendite", type=int, default=100)
    ap.add_argument("--max-candidati", type=int, default=30, help="offerte: ASIN da analizzare per mercato")
    ap.add_argument("--demo", action="store_true", help="usa dati finti, senza chiave Keepa")
    ap.add_argument("--regime", choices=["ordinario", "forfettario"], default="ordinario")
    ap.add_argument("--roi-min", type=float, default=None, help="ROI minimo, es. 0.25 = 25%%")
    ap.add_argument("--spedizione", type=float, default=4.0, help="UE: costo spedizione in Italia per unità")
    ap.add_argument("--senza-piva", action="store_true", help="UE: acquisti da privato, IVA estera non recuperabile")
    ap.add_argument("--pubblicita", type=float, default=0.15,
                    help="Cina: quota del prezzo di vendita spesa in annunci Amazon, es. 0.15 = 15%%")
    ap.add_argument("--cambio", type=float, default=0.90, help="Cina: cambio USD->EUR (aggiornalo!)")
    a = ap.parse_args()

    client = KeepaClient(demo=a.demo)
    fisc = Fiscale(regime=a.regime)
    if a.modo != "offerte" and not a.file:
        ap.error("serve il file CSV di input")
    righe = leggi_csv(a.file) if a.file else []

    if a.modo == "offerte":
        esito = caccia_offerte(client, fisc, con_piva=not a.senza_piva, spedizione_it=a.spedizione,
                               roi_min=a.roi_min or 0.20, sconto_min=a.sconto_min, prezzo_min=a.prezzo_min,
                               prezzo_max=a.prezzo_max, max_venditori=a.max_venditori,
                               min_vendite=a.min_vendite, max_candidati=a.max_candidati)
        ris = esito["righe"]
        print(f"Analizzati {esito['analizzati']} prodotti, {len(ris)} candidati. Scartati: {esito['scartati']}")
        stampa(ris, ["asin", "titolo", "compra_su", "prezzo_origine", "sconto_origine_pct", "prezzo_it",
                     "utile_per_unita", "roi_pct", "venditori_it", "vendite_it_mese", "utile_mese_stimato"])
    elif a.modo == "ue":
        asin = [r["asin"].strip() for r in righe if r.get("asin")]
        ris = arbitraggio_ue(client, asin, fisc, con_piva=not a.senza_piva,
                             spedizione_it=a.spedizione, roi_min=a.roi_min or 0.20)
        stampa(ris, ["asin", "compra_su", "prezzo_origine", "prezzo_it", "utile_per_unita",
                     "roi_pct", "tua_quota_mese", "utile_mese_stimato", "ok", "avvisi"])
    else:
        ris = fornitori_cina(client, righe, a.cambio, fisc, roi_min=a.roi_min or 0.30,
                             pubblicita_pct=a.pubblicita)
        stampa(ris, ["prodotto", "costo_unita", "prezzo_mercato_it", "pubblicita", "utile_per_unita", "roi_pct",
                     "pubblicita_max_pct",
                     "prezzo_minimo_vendita", "mesi_per_vendere_ordine", "capitale_ordine", "esito", "avvisi"])

    out = scrivi_csv(ris, a.modo)
    print(f"\nReport salvato in {out}" if out else "\nNessun risultato")
    if client.token_rimasti is not None and not a.demo:
        print(f"Token Keepa rimasti: {client.token_rimasti}")


if __name__ == "__main__":
    main()
