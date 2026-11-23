"""
Due analisi:
  1. arbitraggio_ue: compri su Amazon DE/FR/ES e rivendi su Amazon.it
  2. fornitori_cina: prodotti dei fornitori cinesi, costo sbarcato in Italia vs mercato Amazon.it
"""

from __future__ import annotations

from statistics import median

from margine import Fiscale, Prodotto, calcola, prezzo_vendita_pareggio

IVA_PAESE = {"it": 0.22, "de": 0.19, "fr": 0.20, "es": 0.21}
ORIGINI_UE = ["de", "fr", "es"]


def _prezzo_prudente(info):
    """Usa il più basso tra prezzo attuale e media 90 giorni: evita di farsi ingannare da un picco."""
    prezzi = [x for x in (info["prezzo"], info["prezzo_medio_90g"]) if x]
    return min(prezzi) if prezzi else None


def _prodotto_amazon(prezzo_vendita, costo, info_it, pubblicita_pct=0.0):
    p = Prodotto(prezzo_vendita=prezzo_vendita, prezzo_acquisto=costo, costo_gia_finale=True,
                 pubblicita_pct=pubblicita_pct)
    if info_it.get("commissione_pct"):
        p.commissione_pct = info_it["commissione_pct"]
    if info_it.get("tariffa_fba"):
        p.tariffa_fba = info_it["tariffa_fba"]
    return p


def _sconto(info):
    """Sconto del prezzo attuale rispetto alla media degli ultimi 90 giorni, in %."""
    if not info["prezzo"] or not info["prezzo_medio_90g"]:
        return None
    return round((1 - info["prezzo"] / info["prezzo_medio_90g"]) * 100, 1)


def _quota_mensile(info_it):
    """Quante unità al mese puoi sperare di vendere, dividendo con gli altri venditori."""
    return info_it["vendite_mese"] / (info_it["offerte_nuovo"] + 1)


def _avvisi(info_it, prezzo_vendita):
    avvisi = []
    if info_it["amazon_vende"]:
        avvisi.append("Amazon vende direttamente: Buy Box difficile")
    if info_it["prezzo"] and prezzo_vendita and info_it["prezzo"] > prezzo_vendita * 1.10:
        avvisi.append("prezzo attuale sopra la media 90g")
    if info_it["offerte_nuovo"] >= 10:
        avvisi.append("molti venditori")
    if info_it["vendite_mese"] < 30:
        avvisi.append("poche vendite")
    return "; ".join(avvisi)


# ---------------------------------------------------------------- 1. Arbitraggio UE

def costo_acquisto_ue(prezzo, paese, fisc: Fiscale, con_piva: bool, spedizione_it: float) -> float:
    """
    Costo finale per unità di un acquisto fatto su un Amazon europeo.
    - Con partita IVA e fattura intracomunitaria (es. Amazon Business): niente IVA estera,
      l'IVA italiana va in reverse charge (neutra in ordinario, costo in forfettario).
    - Senza partita IVA: paghi l'IVA estera e non la recuperi.
    """
    netto = prezzo / (1 + IVA_PAESE[paese])
    if con_piva and fisc.regime == "ordinario":
        costo = netto
    elif con_piva:
        costo = netto * (1 + fisc.iva)
    else:
        costo = prezzo
    return costo + spedizione_it


def arbitraggio_ue(client, asin, fisc: Fiscale, con_piva=True, spedizione_it=4.0, roi_min=0.20):
    righe = []
    for i in range(0, len(asin), 100):
        blocco = asin[i:i + 100]
        it = {x["asin"]: x for x in client.prodotti("it", asin=blocco)}
        origini = {m: {x["asin"]: x for x in client.prodotti(m, asin=blocco)} for m in ORIGINI_UE}

        for a, info_it in it.items():
            vendita = _prezzo_prudente(info_it)
            if not vendita:
                continue
            for m in ORIGINI_UE:
                info_o = origini[m].get(a)
                if not info_o or not info_o["prezzo"]:
                    continue
                costo = costo_acquisto_ue(info_o["prezzo"], m, fisc, con_piva, spedizione_it)
                p = _prodotto_amazon(vendita, costo, info_it)
                r = calcola(p, fisc)
                quota = _quota_mensile(info_it)
                righe.append({
                    "asin": a, "titolo": info_it["titolo"], "compra_su": m.upper(),
                    "prezzo_origine": info_o["prezzo"], "sconto_origine_pct": _sconto(info_o),
                    "prezzo_it": vendita,
                    "costo_unita": round(costo, 2), **r,
                    "vendite_it_mese": info_it["vendite_mese"], "venditori_it": info_it["offerte_nuovo"],
                    "tua_quota_mese": round(quota, 1),
                    "utile_mese_stimato": round(r["utile_per_unita"] * quota, 2),
                    "amazon_vende_it": info_it["amazon_vende"],
                    "ok": r["roi_pct"] >= roi_min * 100,
                    "avvisi": _avvisi(info_it, vendita),
                })
    # tieni solo la migliore origine per ogni ASIN
    migliori = {}
    for r in righe:
        if r["asin"] not in migliori or r["roi_pct"] > migliori[r["asin"]]["roi_pct"]:
            migliori[r["asin"]] = r
    return sorted(migliori.values(), key=lambda r: r["utile_mese_stimato"], reverse=True)


# ---------------------------------------------------------------- 2. Fornitori cinesi

def costo_sbarcato(riga, cambio_usd_eur, fisc: Fiscale) -> dict:
    """
    Costo per unità di un prodotto importato dalla Cina, arrivato nel tuo magazzino.
    Valore in dogana (CIF) = prezzo + nolo; dazio sul CIF; IVA import 22% su CIF + dazio.
    """
    qta = max(1, int(riga["quantita"]))
    merce = float(riga["prezzo_usd"]) * cambio_usd_eur
    nolo = float(riga["nolo_usd_unita"]) * cambio_usd_eur
    cif = merce + nolo
    dazio = cif * float(riga["aliquota_dazio"])
    iva_import = (cif + dazio) * fisc.iva
    fissi = float(riga.get("costi_fissi_eur") or 0) / qta   # spedizioniere, sdoganamento, campioni
    netto = cif + dazio + fissi
    finale = netto if fisc.regime == "ordinario" else netto + iva_import
    return {"costo_unita": round(finale, 2), "iva_import_unita": round(iva_import, 2),
            "capitale_ordine": round((netto + iva_import) * qta, 2)}  # cassa da anticipare


def fornitori_cina(client, righe_csv, cambio_usd_eur, fisc: Fiscale, roi_min=0.30, pubblicita_pct=0.15):
    """pubblicita_pct: quota del prezzo di vendita spesa in annunci Amazon (un prodotto nuovo ne ha bisogno)."""
    out = []
    for riga in righe_csv:
        costi = costo_sbarcato(riga, cambio_usd_eur, fisc)
        ean = (riga.get("ean") or "").strip()
        simili = client.prodotti("it", ean=[ean]) if ean else []
        metodo = "EAN"
        if not simili and riga.get("parole_chiave"):
            simili = client.cerca("it", riga["parole_chiave"])
            metodo = "parole chiave"
        simili = [s for s in simili if s["prezzo"]]

        base = {"prodotto": riga["nome"], "quantita": riga["quantita"], **costi, "confronto": metodo}
        if not simili:
            out.append({**base, "esito": "nessun prodotto simile trovato su Amazon.it"})
            continue

        prezzo_rif = round(median(_prezzo_prudente(s) for s in simili), 2)
        riferimento = min(simili, key=lambda s: abs(_prezzo_prudente(s) - prezzo_rif))
        p = _prodotto_amazon(prezzo_rif, costi["costo_unita"], riferimento, pubblicita_pct)
        r = calcola(p, fisc)
        # Quota massima di pubblicità che il prodotto regge prima di andare in perdita
        senza = calcola(_prodotto_amazon(prezzo_rif, costi["costo_unita"], riferimento), fisc)
        peso_iva = 1 if fisc.regime == "ordinario" else 1 + fisc.iva
        pub_max = round(max(0.0, senza["utile_per_unita"]) / (prezzo_rif * peso_iva) * 100, 1)
        quota = _quota_mensile(riferimento)
        mesi = round(int(riga["quantita"]) / quota, 1) if quota else None
        avvisi = _avvisi(riferimento, prezzo_rif)
        if mesi and mesi > 6:
            avvisi = "; ".join(x for x in (avvisi, f"ordine grande: ~{mesi} mesi per venderlo") if x)
        out.append({
            **base, "prezzo_mercato_it": prezzo_rif,
            "range_prezzi": f"{min(_prezzo_prudente(s) for s in simili):.2f}-{max(_prezzo_prudente(s) for s in simili):.2f}",
            "prodotti_simili": len(simili), "asin_riferimento": riferimento["asin"], **r,
            "utile_senza_pubblicita": senza["utile_per_unita"], "pubblicita_max_pct": pub_max,
            "prezzo_minimo_vendita": prezzo_vendita_pareggio(p, fisc),
            "vendite_mese_riferimento": riferimento["vendite_mese"],
            "mesi_per_vendere_ordine": mesi,
            "esito": "OK" if r["roi_pct"] >= roi_min * 100 else "margine basso",
            "avvisi": avvisi,
        })
    return sorted(out, key=lambda r: r.get("roi_pct", -999), reverse=True)


# ---------------------------------------------------------------- 3. Caccia alle offerte

def caccia_offerte(client, fisc: Fiscale, con_piva=True, spedizione_it=4.0, roi_min=0.20,
                   sconto_min=0.40, prezzo_min=40.0, prezzo_max=300.0,
                   max_venditori=6, min_vendite=100, max_candidati=30):
    """
    Cerca su Amazon DE/FR/ES i prodotti con i cali di prezzo più forti, poi tiene solo
    quelli che su Amazon.it superano tutti i filtri. Restituisce i candidati e il
    conteggio degli scartati per motivo.
    Token Keepa: circa 4 per ogni ASIN candidato, più le tre ricerche offerte.
    """
    asin = []
    for m in ORIGINI_UE:
        asin += client.offerte(m, sconto_min, prezzo_min, prezzo_max, max_candidati)
    asin = list(dict.fromkeys(asin))

    righe = arbitraggio_ue(client, asin, fisc, con_piva, spedizione_it, roi_min)
    scartati = {}
    candidati = []
    for r in righe:
        if not r["ok"]:
            motivo = "ROI sotto il minimo"
        elif r["amazon_vende_it"]:
            motivo = "Amazon vende direttamente in Italia"
        elif r["venditori_it"] > max_venditori:
            motivo = "troppi venditori"
        elif r["vendite_it_mese"] < min_vendite:
            motivo = "poche vendite in Italia"
        elif r["prezzo_it"] < prezzo_min:
            motivo = "prezzo italiano troppo basso"
        else:
            candidati.append(r)
            continue
        scartati[motivo] = scartati.get(motivo, 0) + 1
    senza_dati = len(asin) - len(righe)
    if senza_dati > 0:
        scartati["non presente o senza prezzo su Amazon.it"] = senza_dati
    return {"righe": candidati, "analizzati": len(asin), "scartati": scartati}
