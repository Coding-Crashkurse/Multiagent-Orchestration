#!/usr/bin/env bash
# Startet/stoppt alle Services NICHT-BLOCKIEREND (Linux/macOS/Git-Bash).
#
#   ./start.sh           -> startet alles im Hintergrund, Terminal bleibt frei
#   ./start.sh status    -> zeigt, welche Services laufen
#   ./start.sh stop      -> beendet alle Services
#
# Logs liegen in ./logs/<service>.log
set -e
cd "$(dirname "$0")"
export PYTHONUTF8=1
mkdir -p logs

ports=(9002 9003 9004 9005 9001 8000)
names=(agent2-flug agent3-hotel agent4-mietwagen agent5-invoice agent1-orchestrator client-webui)
files=(server2.py server3.py server4.py server5.py server1.py client.py)

if [ "$1" = "status" ]; then
  for i in "${!ports[@]}"; do
    if (exec 3<>"/dev/tcp/127.0.0.1/${ports[$i]}") 2>/dev/null; then
      echo "LÄUFT  ${names[$i]} :${ports[$i]}"; exec 3>&- 2>/dev/null
    else
      echo "AUS    ${names[$i]} :${ports[$i]}"
    fi
  done
  exit 0
fi

if [ "$1" = "stop" ]; then
  pkill -f "server[1-5].py" 2>/dev/null || true
  pkill -f "client.py"      2>/dev/null || true
  echo "Alle Services gestoppt."
  exit 0
fi

echo "Starte Sub-Agenten (9002-9004)..."
nohup uv run python server2.py > logs/agent2-flug.log 2>&1 &
nohup uv run python server3.py > logs/agent3-hotel.log 2>&1 &
nohup uv run python server4.py > logs/agent4-mietwagen.log 2>&1 &
nohup uv run python server5.py > logs/agent5-invoice.log 2>&1 &

echo "Warte 8s bis die Agenten bereit sind..."
sleep 8

echo "Starte Orchestrator (9001)..."
nohup uv run python server1.py > logs/agent1-orchestrator.log 2>&1 &
sleep 4

echo "Starte Client Web-UI (8000)..."
nohup uv run python client.py > logs/client-webui.log 2>&1 &
sleep 2

echo ""
echo "Fertig - Terminal ist wieder frei."
echo "Web-UI:   http://localhost:8000"
echo "Status:   ./start.sh status"
echo "Stoppen:  ./start.sh stop"
echo "Logs:     ./logs/*.log"
