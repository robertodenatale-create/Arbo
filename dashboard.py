"""
Dashboard locale: python3 dashboard.py  →  http://localhost:8765

L'accesso richiede sempre nome utente e password:
  - in locale:  python3 dashboard.py --crea-utente   (salva l'hash in dati/utente.json)
  - su un server: variabili d'ambiente DASH_USER e DASH_PASSWORD (più SESSION_SECRET e KEEPA_API_KEY)

Di default risponde solo dal computer stesso. Con --lan, o quando è impostata la
variabile PORT (hosting), ascolta su tutte le interfacce. Su internet va messa
sempre dietro HTTPS: la password viaggia nella richiesta di login.
"""

from __future__ import annotations

import argparse
import csv
import getpass
import hashlib
import hmac
import io
import json
import os
import secrets
import threading
import time
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

BASE = os.path.dirname(os.path.abspath(__file__))
os.chdir(BASE)

from analisi import arbitraggio_ue, caccia_offerte, fornitori_cina  # noqa: E402
from keepa_client import KeepaClient  # noqa: E402
from margine import Fiscale  # noqa: E402

DATI = os.path.join(BASE, "dati")
CONFIG = os.path.join(DATI, "config.json")
WATCHLIST = os.path.join(BASE, "watchlist.csv")
FORNITORI = os.path.join(BASE, "fornitori.csv")
CAMPI_FORNITORI = ["nome", "ean", "parole_chiave", "prezzo_usd", "quantita",
                   "nolo_usd_unita", "aliquota_dazio", "costi_fissi_eur"]
DEFAULT = {"demo": True, "keepa_key": "", "regime": "ordinario", "con_piva": True,
           "roi_min_ue": 0.20, "roi_min_cina": 0.30, "spedizione": 4.0,
           "cambio": 0.90, "pubblicita_cina": 0.15, "intervallo_ore": 0,
           "sconto_min": 0.40, "prezzo_min": 40.0, "prezzo_max": 300.0, "max_venditori": 6,
           "min_vendite": 100, "max_candidati": 30, "intervallo_offerte_ore": 0}

UTENTE = os.path.join(DATI, "utente.json")
SEGRETO = os.path.join(DATI, "segreto")
DURATA_SESSIONE = 7 * 24 * 3600
MAX_TENTATIVI, BLOCCO_SECONDI = 5, 300

blocco = threading.Lock()
tentativi = {}   # ip -> [errori, bloccato_fino_a]


# ------------------------------------------------------------------ accesso

def _hash(password, sale, giri=200_000):
    return hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(sale), giri).hex()


def crea_utente():
    os.makedirs(DATI, exist_ok=True)
    nome = input("Nome utente: ").strip()
    pw = getpass.getpass("Password (almeno 10 caratteri): ")
    if not nome or len(pw) < 10 or pw != getpass.getpass("Ripeti la password: "):
        raise SystemExit("Nome vuoto, password troppo corta o non coincidente. Riprova.")
    sale = secrets.token_hex(16)
    scrivi_json(UTENTE, {"utente": nome, "sale": sale, "hash": _hash(pw, sale)}, privato=True)
    print("Utente salvato.")


def credenziali_presenti():
    return bool(os.environ.get("DASH_USER") and os.environ.get("DASH_PASSWORD")) or os.path.exists(UTENTE)


def verifica(nome, password):
    env_u, env_p = os.environ.get("DASH_USER"), os.environ.get("DASH_PASSWORD")
    if env_u and env_p:
        return hmac.compare_digest(nome.encode(), env_u.encode()) & hmac.compare_digest(password.encode(), env_p.encode())
    u = leggi_json(UTENTE, None)
    if not u:
        return False
    return hmac.compare_digest(nome.encode(), u["utente"].encode()) & hmac.compare_digest(_hash(password, u["sale"]), u["hash"])


def segreto():
    if os.environ.get("SESSION_SECRET"):
        return os.environ["SESSION_SECRET"].encode()
    try:
        with open(SEGRETO, "rb") as f:
            return f.read()
    except FileNotFoundError:
        os.makedirs(DATI, exist_ok=True)
        s = secrets.token_bytes(32)
        with open(SEGRETO, "wb") as f:
            f.write(s)
        os.chmod(SEGRETO, 0o600)
        return s


def nuova_sessione():
    scade = str(int(time.time()) + DURATA_SESSIONE)
    return scade + "." + hmac.new(segreto(), scade.encode(), hashlib.sha256).hexdigest()


def sessione_valida(token):
    try:
        scade, firma = token.split(".", 1)
        attesa = hmac.new(segreto(), scade.encode(), hashlib.sha256).hexdigest()
        return hmac.compare_digest(firma, attesa) and int(scade) > time.time()
    except (ValueError, AttributeError):
        return False


# ------------------------------------------------------------------ file

def leggi_json(percorso, default):
    try:
        with open(percorso, encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return default


def scrivi_json(percorso, dati, privato=False):
    os.makedirs(DATI, exist_ok=True)
    tmp = percorso + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(dati, f, ensure_ascii=False, indent=1)
    if privato:
        os.chmod(tmp, 0o600)   # contiene la chiave Keepa
    os.replace(tmp, percorso)


def config():
    return {**DEFAULT, **leggi_json(CONFIG, {})}


def leggi_csv(percorso):
    try:
        with open(percorso, newline="", encoding="utf-8-sig") as f:
            testo = f.read()
    except FileNotFoundError:
        return []
    sep = ";" if testo.count(";") > testo.count(",") else ","
    return list(csv.DictReader(testo.splitlines(), delimiter=sep))


def scrivi_csv(percorso, campi, righe):
    with open(percorso, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=campi, delimiter=";", extrasaction="ignore")
        w.writeheader()
        w.writerows(righe)


def risultati(modo):
    return leggi_json(os.path.join(DATI, f"risultati_{modo}.json"), {"quando": None, "righe": []})


# ------------------------------------------------------------------ analisi

def esegui(modo):
    cfg = config()
    extra = {}
    with blocco:
        client = KeepaClient(api_key=cfg["keepa_key"] or None, demo=cfg["demo"])
        fisc = Fiscale(regime=cfg["regime"])
        if modo == "ue":
            asin = [r["asin"].strip() for r in leggi_csv(WATCHLIST) if (r.get("asin") or "").strip()]
            righe = arbitraggio_ue(client, asin, fisc, con_piva=cfg["con_piva"],
                                   spedizione_it=float(cfg["spedizione"]), roi_min=float(cfg["roi_min_ue"]))
        elif modo == "offerte":
            dati = caccia_offerte(client, fisc, con_piva=cfg["con_piva"], spedizione_it=float(cfg["spedizione"]),
                                  roi_min=float(cfg["roi_min_ue"]), sconto_min=float(cfg["sconto_min"]),
                                  prezzo_min=float(cfg["prezzo_min"]), prezzo_max=float(cfg["prezzo_max"]),
                                  max_venditori=int(cfg["max_venditori"]), min_vendite=int(cfg["min_vendite"]),
                                  max_candidati=int(cfg["max_candidati"]))
            righe = dati["righe"]
            extra = {"analizzati": dati["analizzati"], "scartati": dati["scartati"]}
        else:
            righe = fornitori_cina(client, leggi_csv(FORNITORI), float(cfg["cambio"]), fisc,
                                   roi_min=float(cfg["roi_min_cina"]),
                                   pubblicita_pct=float(cfg["pubblicita_cina"]))
        esito = {"quando": datetime.now().strftime("%d/%m/%Y %H:%M"), "epoch": time.time(),
                 "demo": cfg["demo"], "token_rimasti": client.token_rimasti, "righe": righe, **extra}
        scrivi_json(os.path.join(DATI, f"risultati_{modo}.json"), esito)
        return esito


def monitor():
    """Riesegue l'analisi UE ogni N ore, se attivato nelle impostazioni."""
    while True:
        time.sleep(60)
        try:
            ore = float(config()["intervallo_ore"] or 0)
            if ore > 0 and time.time() - (risultati("ue").get("epoch") or 0) >= ore * 3600:
                esegui("ue")
            ore = float(config()["intervallo_offerte_ore"] or 0)
            if ore > 0 and time.time() - (risultati("offerte").get("epoch") or 0) >= ore * 3600:
                esegui("offerte")
        except Exception as e:  # il monitor non deve mai fermarsi
            print("Monitor:", e)


def stato():
    cfg = config()
    pubblica = {k: v for k, v in cfg.items() if k != "keepa_key"}
    pubblica["chiave_presente"] = bool(cfg["keepa_key"] or os.environ.get("KEEPA_API_KEY"))
    return {
        "config": pubblica,
        "watchlist": [r["asin"].strip() for r in leggi_csv(WATCHLIST) if (r.get("asin") or "").strip()],
        "fornitori": [{c: (r.get(c) or "") for c in CAMPI_FORNITORI} for r in leggi_csv(FORNITORI)],
        "ue": risultati("ue"), "cina": risultati("cina"), "offerte": risultati("offerte"),
    }


# ------------------------------------------------------------------ server

class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _rispondi(self, codice, corpo, tipo="application/json; charset=utf-8", extra=None):
        if not isinstance(corpo, bytes):
            corpo = json.dumps(corpo, ensure_ascii=False).encode()
        self.send_response(codice)
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(len(corpo)))
        self.send_header("Cache-Control", "no-store")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(corpo)

    def _autenticato(self):
        for pezzo in (self.headers.get("Cookie") or "").split(";"):
            nome, _, valore = pezzo.strip().partition("=")
            if nome == "sessione" and sessione_valida(valore):
                return True
        return False

    def _cookie(self, valore, durata):
        sicuro = "; Secure" if self.headers.get("X-Forwarded-Proto") == "https" else ""
        return {"Set-Cookie": f"sessione={valore}; Path=/; Max-Age={durata}; HttpOnly; SameSite=Strict{sicuro}"}

    def _login(self, corpo):
        ip = self.client_address[0]
        errori, fino = tentativi.get(ip, [0, 0])
        if time.time() < fino:
            return self._rispondi(429, {"errore": "Troppi tentativi. Riprova tra qualche minuto."})
        if verifica(str(corpo.get("utente", "")), str(corpo.get("password", ""))):
            tentativi.pop(ip, None)
            return self._rispondi(200, {"ok": True}, extra=self._cookie(nuova_sessione(), DURATA_SESSIONE))
        time.sleep(0.5)
        errori += 1
        tentativi[ip] = [0, time.time() + BLOCCO_SECONDI] if errori >= MAX_TENTATIVI else [errori, 0]
        self._rispondi(401, {"errore": "Nome utente o password errati"})

    def do_GET(self):
        url = urlparse(self.path)
        if url.path == "/login":
            with open(os.path.join(BASE, "login.html"), "rb") as f:
                return self._rispondi(200, f.read(), "text/html; charset=utf-8")
        if not self._autenticato():
            if url.path == "/":
                return self._rispondi(302, b"", "text/plain", {"Location": "/login"})
            return self._rispondi(401, {"errore": "accesso richiesto"})
        if url.path == "/":
            with open(os.path.join(BASE, "dashboard.html"), "rb") as f:
                self._rispondi(200, f.read(), "text/html; charset=utf-8")
        elif url.path == "/api/stato":
            self._rispondi(200, stato())
        elif url.path == "/api/export":
            modo = parse_qs(url.query).get("modo", ["ue"])[0]
            if modo not in ("ue", "cina", "offerte"):
                return self._rispondi(400, {"errore": "modo non valido"})
            righe = risultati(modo)["righe"]
            campi = list(dict.fromkeys(k for r in righe for k in r))
            buf = io.StringIO()
            w = csv.DictWriter(buf, fieldnames=campi, delimiter=";")
            w.writeheader()
            for r in righe:
                w.writerow({k: (str(v).replace(".", ",") if isinstance(v, float) else v) for k, v in r.items()})
            self._rispondi(200, buf.getvalue().encode("utf-8-sig"), "text/csv; charset=utf-8",
                           {"Content-Disposition": f'attachment; filename="report_{modo}.csv"'})
        else:
            self._rispondi(404, {"errore": "non trovato"})

    def do_POST(self):
        # Solo JSON: impedisce a una pagina web qualsiasi di inviare comandi alla dashboard
        if "application/json" not in (self.headers.get("Content-Type") or ""):
            return self._rispondi(415, {"errore": "serve application/json"})
        try:
            n = int(self.headers.get("Content-Length") or 0)
            corpo = json.loads(self.rfile.read(n) or b"{}")
            percorso = urlparse(self.path).path

            if percorso == "/api/login":
                return self._login(corpo)
            if not self._autenticato():
                return self._rispondi(401, {"errore": "accesso richiesto"})
            if percorso == "/api/logout":
                return self._rispondi(200, {"ok": True}, extra=self._cookie("", 0))

            if percorso == "/api/config":
                cfg = config()
                for k in DEFAULT:
                    if k in corpo and not (k == "keepa_key" and not corpo[k]):
                        cfg[k] = corpo[k]
                if corpo.get("cancella_chiave"):
                    cfg["keepa_key"] = ""
                scrivi_json(CONFIG, cfg, privato=True)
            elif percorso == "/api/watchlist/aggiungi":
                attuali = [r["asin"].strip() for r in leggi_csv(WATCHLIST) if (r.get("asin") or "").strip()]
                nuovi = [a.strip().upper() for a in corpo.get("asin", []) if a.strip()]
                tutti = list(dict.fromkeys(attuali + nuovi))
                scrivi_csv(WATCHLIST, ["asin"], [{"asin": a} for a in tutti])
            elif percorso == "/api/watchlist":
                asin = list(dict.fromkeys(a.strip().upper() for a in corpo.get("asin", []) if a.strip()))
                scrivi_csv(WATCHLIST, ["asin"], [{"asin": a} for a in asin])
            elif percorso == "/api/fornitori":
                righe = [r for r in corpo.get("righe", []) if (r.get("nome") or "").strip()]
                scrivi_csv(FORNITORI, CAMPI_FORNITORI, righe)
            elif percorso == "/api/esegui":
                if corpo.get("modo") not in ("ue", "cina", "offerte"):
                    return self._rispondi(400, {"errore": "modo non valido"})
                esegui(corpo["modo"])
            else:
                return self._rispondi(404, {"errore": "non trovato"})
            self._rispondi(200, stato())
        except Exception as e:
            self._rispondi(400, {"errore": f"{type(e).__name__}: {e}"})


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--porta", type=int, default=8765)
    ap.add_argument("--lan", action="store_true", help="raggiungibile dalla rete locale")
    ap.add_argument("--crea-utente", action="store_true", help="imposta nome utente e password, poi esce")
    a = ap.parse_args()
    os.makedirs(DATI, exist_ok=True)
    if a.crea_utente:
        return crea_utente()
    if not credenziali_presenti():
        raise SystemExit("Nessun utente configurato. Esegui: python3 dashboard.py --crea-utente\n"
                         "(su un server imposta invece DASH_USER e DASH_PASSWORD)")
    if os.environ.get("PORT"):          # hosting: la piattaforma assegna la porta
        a.porta, a.lan = int(os.environ["PORT"]), True
    threading.Thread(target=monitor, daemon=True).start()
    host = "0.0.0.0" if a.lan else "127.0.0.1"
    print(f"Dashboard su http://localhost:{a.porta}" + ("  (aperta alla rete locale)" if a.lan else ""))
    ThreadingHTTPServer((host, a.porta), Handler).serve_forever()


if __name__ == "__main__":
    main()
