#!/bin/bash
# Installa la dashboard come servizio che parte da solo all'accesso sul Mac.
# Uso:  ./installa_mac.sh          (solo da questo Mac)
#       ./installa_mac.sh --lan    (anche da telefono/PC sulla stessa rete)
#       ./installa_mac.sh --rimuovi
set -e

DIR="$(cd "$(dirname "$0")" && pwd)"
NOME="com.arbo.dashboard"
PLIST="$HOME/Library/LaunchAgents/$NOME.plist"

launchctl unload "$PLIST" 2>/dev/null || true
if [ "$1" = "--rimuovi" ]; then
  rm -f "$PLIST"
  echo "Servizio rimosso."
  exit 0
fi

PY="$(command -v python3 || true)"
if [ -z "$PY" ]; then
  echo "python3 non trovato. Installalo con: xcode-select --install"
  exit 1
fi

case "$DIR" in
  "$HOME/Documents"*|"$HOME/Desktop"*|"$HOME/Downloads"*)
    echo "Attenzione: macOS limita i servizi in Documenti/Scrivania/Download."
    echo "Sposta la cartella, per esempio in $HOME/arbo, e rilancia questo script."
    exit 1;;
esac

if [ ! -f "$DIR/dati/utente.json" ]; then
  echo "Scegli nome utente e password per entrare nella dashboard:"
  "$PY" "$DIR/dashboard.py" --crea-utente
fi

EXTRA=""
[ "$1" = "--lan" ] && EXTRA="<string>--lan</string>"

mkdir -p "$HOME/Library/LaunchAgents" "$DIR/dati"
cat > "$PLIST" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>$NOME</string>
  <key>ProgramArguments</key>
  <array>
    <string>$PY</string>
    <string>$DIR/dashboard.py</string>
    $EXTRA
  </array>
  <key>WorkingDirectory</key><string>$DIR</string>
  <key>RunAtLoad</key><true/>
  <key>KeepAlive</key><true/>
  <key>StandardOutPath</key><string>$DIR/dati/dashboard.log</string>
  <key>StandardErrorPath</key><string>$DIR/dati/dashboard.log</string>
</dict>
</plist>
EOF

launchctl load "$PLIST"
echo "Fatto. Apri http://localhost:8765"
if [ "$1" = "--lan" ]; then
  IP="$(ipconfig getifaddr en0 2>/dev/null || ipconfig getifaddr en1 2>/dev/null || true)"
  [ -n "$IP" ] && echo "Dal telefono (stessa rete Wi-Fi): http://$IP:8765"
fi
