# Arbo

Strumento per trovare prodotti da rivendere su Amazon.it: confronta i prezzi tra i siti Amazon europei e valuta i prodotti dei fornitori cinesi.

Il tool fa tre analisi:
0. **Caccia offerte**: cerca da solo su Amazon DE, FR ed ES i prodotti con i cali di prezzo più forti e tiene solo quelli che conviene rivendere su Amazon.it.
1. **UE → IT**: confronta i prezzi su Amazon DE, FR ed ES con quelli su Amazon.it e calcola se conviene comprare all'estero e rivendere in Italia.
2. **Fornitori cinesi**: calcola il costo di ogni prodotto arrivato in Italia (merce, nolo, dazio, IVA import, spese fisse) e lo confronta con i prezzi e le vendite dei prodotti simili su Amazon.it.

## Dashboard sul Mac mini
1. Copia la cartella in `~/arbo` (non in Documenti, Scrivania o Download: macOS limita i servizi in quelle cartelle).
2. Dal Terminale: `cd ~/arbo && ./installa_mac.sh`
3. Apri `http://localhost:8765`. La dashboard riparte da sola a ogni accesso al Mac.

- Al primo avvio lo script ti chiede nome utente e password per la dashboard. Per cambiarli: `python3 dashboard.py --crea-utente`.
- `./installa_mac.sh --lan` la rende raggiungibile anche dal telefono sulla stessa rete Wi-Fi.
- `./installa_mac.sh --rimuovi` toglie il servizio.
- Serve `python3` (se manca: `xcode-select --install`).
- Sul Mac mini imposta l'accesso automatico dell'utente e disattiva lo stop del computer, altrimenti il controllo periodico si ferma.
- Chiave Keepa, regime fiscale, ROI minimi, cambio e controllo automatico ogni N ore si impostano dalla scheda Impostazioni. La chiave resta in `dati/config.json` sul Mac.

## Dashboard su un server (online)
Comando di avvio: `python3 dashboard.py`. Non servono librerie esterne. Imposta queste variabili d'ambiente:

| variabile | a cosa serve |
|---|---|
| `DASH_USER`, `DASH_PASSWORD` | credenziali di accesso (obbligatorie: senza, il server non parte) |
| `SESSION_SECRET` | stringa casuale lunga per firmare le sessioni; senza, a ogni riavvio bisogna rifare il login |
| `KEEPA_API_KEY` | chiave Keepa |
| `PORT` | porta di ascolto; di solito la imposta la piattaforma |

- Il sito deve essere servito in **HTTPS**, altrimenti la password viaggia in chiaro.
- Dopo 5 password sbagliate il login si blocca per 5 minuti.
- Le impostazioni, la watchlist e i risultati sono salvati su file (`dati/`, `watchlist.csv`, `fornitori.csv`). Su piattaforme senza disco persistente si azzerano a ogni nuovo deploy.

## Uso da riga di comando
```bash
export KEEPA_API_KEY="la-tua-chiave"     # piano a pagamento su keepa.com → API
python main.py ue watchlist.csv
python main.py cina fornitori.csv
python main.py offerte
```
Per provarlo senza chiave aggiungi `--demo`. Non servono librerie esterne: basta Python 3.10 o superiore.

Opzioni utili:
- `--regime forfettario`: calcola l'IVA come non detraibile (il default è il regime ordinario)
- `--roi-min 0.25`: imposta il ROI minimo per considerare un affare "ok"
- `--spedizione 2.5` (UE): costo per unità per far arrivare la merce in Italia o al magazzino FBA
- `--senza-piva` (UE): per acquisti senza fattura intracomunitaria, quando l'IVA estera resta un costo
- `--pubblicita 0.15` (Cina): quota del prezzo di vendita spesa in annunci Amazon. Il 15% di default è un segnaposto: al lancio di un prodotto nuovo può essere molto più alta
- `--cambio 0.86` (Cina): cambio USD→EUR da **aggiornare** a ogni uso

I report vengono salvati in `output/` come CSV con separatore `;`, quindi si aprono direttamente in Excel.

## Caccia offerte
Usa l'endpoint "deal" di Keepa per trovare i candidati, poi rifà i conti sui dati di prodotto. Un prodotto resta in lista solo se supera tutti i filtri:
- calo di almeno `--sconto-min` (default 40%) rispetto alla media a 90 giorni, nel mercato di acquisto
- prezzo tra `--prezzo-min` e `--prezzo-max` (default 40–300 €)
- ROI sopra il minimo, calcolato sul prezzo prudente di Amazon.it
- Amazon non vende direttamente il prodotto su Amazon.it
- al massimo `--max-venditori` venditori (default 6) e almeno `--min-vendite` vendite al mese (default 100) in Italia

Consumo token: circa 4 per ogni prodotto analizzato (`--max-candidati` per mercato, default 30), quindi fino a circa 360 a ricerca. Regola la frequenza automatica in base al tuo piano Keepa.

**Non verificato con Keepa reale**: i parametri della ricerca offerte (`dateRange`, `deltaPercentRange`, `priceTypes`) seguono la documentazione della libreria ufficiale ma vanno controllati al primo uso. Se la ricerca non restituisce nulla, il punto da guardare è `offerte()` in `keepa_client.py`.

Il tool non sa se un marchio è soggetto a restrizioni sul tuo account: controllalo su Seller Central prima di comprare.

## Formato dei file di input
**watchlist.csv**: una colonna `asin`, con un prodotto per riga.

**fornitori.csv** (separatore `;` oppure `,`):
| colonna | significato |
|---|---|
| nome | nome del prodotto |
| ean | codice EAN se esiste già su Amazon (opzionale) |
| parole_chiave | parole usate per cercare i prodotti simili su Amazon.it |
| prezzo_usd | prezzo unitario del fornitore (FOB/EXW) |
| quantita | quantità dell'ordine |
| nolo_usd_unita | spedizione fino in Italia per unità |
| aliquota_dazio | es. 0.027 = 2,7% (si ricava dal codice TARIC del prodotto) |
| costi_fissi_eur | spedizioniere, sdoganamento e campioni, per l'intero ordine |

## Colonne principali del report
- `utile_per_unita`, `roi_pct`, `margine_pct`: calcolati sul prezzo **prudente**, cioè il più basso tra il prezzo attuale e la media degli ultimi 90 giorni.
- `tua_quota_mese`: vendite mensili divise per (venditori + 1). È una stima grezza.
- `utile_mese_stimato` (UE): utile per unità moltiplicato per la tua quota mensile.
- `pubblicita` e `pubblicita_max_pct` (Cina): spesa in annunci per unità, e la quota massima che il prodotto regge prima di andare in perdita.
- `prezzo_minimo_vendita` (Cina): il prezzo sotto cui vai in perdita.
- `mesi_per_vendere_ordine` e `capitale_ordine` (Cina): quanto tempo e quanta cassa resta immobilizzata.
- `avvisi`: Amazon che vende sullo stesso prodotto, molti venditori, poche vendite, prezzo sopra la media, ordine troppo grande.

## Da verificare prima di usarlo sul serio
- **Commissioni**: quando Keepa le fornisce, il tool usa la commissione di categoria e la tariffa FBA reali del prodotto. Altrimenti usa i valori di default in `margine.py`, che sono segnaposto: controllali su Seller Central.
- **Nomi dei campi Keepa**: sono gestiti con controlli difensivi. Al primo uso con la chiave vera, confronta 2–3 prodotti con quello che vedi su keepa.com.
- **IVA e dogana**: la logica è semplificata. Fai validare dal commercialista gli acquisti intracomunitari (VIES, reverse charge) e le importazioni.
- **Prodotti dalla Cina**:
  - Se il prodotto è un marchio altrui, non puoi aggiungerti al suo listing. Vendilo con il tuo marchio, su un listing nuovo.
  - Servono marcatura CE dove obbligatoria, un responsabile UE secondo il regolamento GPSR, etichette e istruzioni in italiano, e la registrazione RAEE/pile per l'elettronica.
- **Arbitraggio UE**:
  - Verifica che il venditore estero spedisca in Italia e che non ci siano limiti di quantità.
  - Alcuni marchi sono soggetti ad approvazione per la vendita.
  - Amazon può chiederti fatture di fornitori autorizzati.

## Prossimi passi
- Avvisi su Telegram o email quando il controllo automatico trova un affare (`ok=True`).
- Apprendimento: salvare ogni acquisto reale (prezzo, tempo di vendita, utile vero) e usarlo per correggere le stime di quota e di prezzo.
