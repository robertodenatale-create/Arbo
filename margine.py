"""
Calcolo del margine reale per prodotti da rivendere su Amazon.it (online arbitrage).

ATTENZIONE: le percentuali di default sono SEGNAPOSTO. Prima di usare lo strumento
verifica commissioni per categoria, tariffe FBA e supplemento servizi digitali sul
listino ufficiale di Amazon Seller Central, e il trattamento IVA con il tuo commercialista.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass
class Prodotto:
    prezzo_vendita: float          # prezzo su Amazon, IVA inclusa
    prezzo_acquisto: float         # quanto paghi il prodotto, IVA inclusa
    commissione_pct: float = 0.15  # commissione di riferimento della categoria (verifica!)
    commissione_min: float = 0.30  # commissione minima per unità (verifica!)
    tariffa_fba: float = 3.50      # costo logistica FBA per unità (dipende da peso/misure)
    stoccaggio: float = 0.20       # stoccaggio stimato per unità
    spedizione_magazzino: float = 0.50  # invio della merce al magazzino Amazon, per unità
    preparazione: float = 0.20     # etichette, buste, imballo
    tasso_resi: float = 0.03       # quota di unità rese
    perdita_per_reso: float = 5.0  # quanto perdi in media su un reso
    supplemento_digitale: float = 0.03  # supplemento sulle commissioni Amazon (verifica!)
    pubblicita_pct: float = 0.0    # spesa pubblicitaria Amazon come quota del prezzo di vendita (IVA incl.)
    costo_gia_finale: bool = False # True: prezzo_acquisto è già il costo da usare (IVA già gestita)


@dataclass
class Fiscale:
    regime: str = "ordinario"      # "ordinario" oppure "forfettario"
    iva: float = 0.22
    fattura_con_iva: bool = True   # l'acquisto ha fattura con IVA detraibile?


def calcola(p: Prodotto, f: Fiscale = Fiscale()) -> dict:
    commissione = max(p.prezzo_vendita * p.commissione_pct, p.commissione_min)
    commissioni_amazon = (commissione + p.tariffa_fba + p.stoccaggio) * (1 + p.supplemento_digitale)

    if f.regime == "ordinario":
        ricavo = p.prezzo_vendita / (1 + f.iva)  # l'IVA sulla vendita la versi allo Stato
        if p.costo_gia_finale:
            costo = p.prezzo_acquisto
        else:
            costo = p.prezzo_acquisto / (1 + f.iva) if f.fattura_con_iva else p.prezzo_acquisto
        # commissioni Amazon in reverse charge: IVA neutra per chi è in ordinario
    else:
        # forfettario: niente IVA in vendita, IVA sugli acquisti è un costo,
        # IVA da reverse charge sulle commissioni da versare e non detraibile
        ricavo = p.prezzo_vendita
        costo = p.prezzo_acquisto
        commissioni_amazon *= (1 + f.iva)

    # Pubblicità: fatturata da Amazon come le commissioni (IVA neutra in ordinario, costo in forfettario)
    pubblicita = p.prezzo_vendita * p.pubblicita_pct
    if f.regime != "ordinario":
        pubblicita *= (1 + f.iva)

    altri_costi = p.spedizione_magazzino + p.preparazione + p.tasso_resi * p.perdita_per_reso
    utile = ricavo - costo - commissioni_amazon - altri_costi - pubblicita

    return {
        "ricavo_netto": round(ricavo, 2),
        "costo_netto": round(costo, 2),
        "commissioni_amazon": round(commissioni_amazon, 2),
        "altri_costi": round(altri_costi, 2),
        "pubblicita": round(pubblicita, 2),
        "utile_per_unita": round(utile, 2),
        "margine_pct": round(utile / ricavo * 100, 1) if ricavo else 0,
        "roi_pct": round(utile / costo * 100, 1) if costo else 0,
    }


def prezzo_acquisto_max(p: Prodotto, roi_obiettivo: float, f: Fiscale = Fiscale()) -> float:
    """Prezzo massimo (IVA inclusa) a cui comprare per ottenere il ROI desiderato."""
    lo, hi = 0.0, p.prezzo_vendita * 2
    for _ in range(60):
        mid = (lo + hi) / 2
        p_test = Prodotto(**{**p.__dict__, "prezzo_acquisto": mid})
        if calcola(p_test, f)["roi_pct"] >= roi_obiettivo * 100:
            lo = mid
        else:
            hi = mid
    return round(lo, 2)


def prezzo_vendita_pareggio(p: Prodotto, f: Fiscale = Fiscale()) -> float:
    """Prezzo di vendita minimo (IVA inclusa) sotto il quale vai in perdita."""
    lo, hi = 0.0, p.prezzo_acquisto * 5 + 50
    for _ in range(60):
        mid = (lo + hi) / 2
        p_test = Prodotto(**{**p.__dict__, "prezzo_vendita": mid})
        if calcola(p_test, f)["utile_per_unita"] >= 0:
            hi = mid
        else:
            lo = mid
    return round(hi, 2)


def mesi_per_vendere(quantita: int, vendite_mensili_stimate: float, venditori: int) -> float:
    """Stima grezza: la tua quota di vendite è divisa con gli altri venditori della Buy Box."""
    tua_quota = vendite_mensili_stimate / (venditori + 1)
    return round(quantita / tua_quota, 1) if tua_quota else float("inf")


if __name__ == "__main__":
    # Esempio: prodotto in offerta a 39,90 € che su Amazon.it si vende a 59,90 €
    prod = Prodotto(prezzo_vendita=59.90, prezzo_acquisto=39.90)

    print("Regime ordinario:", calcola(prod))
    print("Regime forfettario:", calcola(prod, Fiscale(regime="forfettario")))
    print("Prezzo max d'acquisto per ROI 30%:", prezzo_acquisto_max(prod, 0.30), "€")
    print("Prezzo di vendita di pareggio:", prezzo_vendita_pareggio(prod), "€")
    print("Mesi per vendere 10 pezzi (60 vendite/mese, 5 venditori):",
          mesi_per_vendere(10, 60, 5))
