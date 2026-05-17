#!/usr/bin/env bash
# Starts/stops all services NON-BLOCKING (Linux/macOS/Git-Bash).
#
#   ./start.sh           -> start everything in background, terminal stays free
#   ./start.sh status    -> show which services are running
#   ./start.sh stop      -> stop all services
#
# Logs are in ./logs/<service>.log
set -e
cd "$(dirname "$0")"
export PYTHONUTF8=1
mkdir -p logs

ports=(9002 9003 9004 9005 9001 8000)
names=(agent2-flight agent3-hotel agent4-car agent5-invoice agent1-orchestrator client-webui)
files=(server2.py server3.py server4.py server5.py server1.py client.py)

if [ "$1" = "status" ]; then
  for i in "${!ports[@]}"; do
    if (exec 3<>"/dev/tcp/127.0.0.1/${ports[$i]}") 2>/dev/null; then
      echo "[ UP ] ${names[$i]} :${ports[$i]}"; exec 3>&- 2>/dev/null
    else
      echo "[DOWN] ${names[$i]} :${ports[$i]}"
    fi
  done
  exit 0
fi

if [ "$1" = "stop" ]; then
  pkill -f "server[1-5].py" 2>/dev/null || true
  pkill -f "client.py"      2>/dev/null || true
  echo "All services stopped."
  exit 0
fi

echo "Starting agents 2-5 (9002-9005)..."
nohup uv run python server2.py > logs/agent2-flight.log 2>&1 &
nohup uv run python server3.py > logs/agent3-hotel.log 2>&1 &
nohup uv run python server4.py > logs/agent4-car.log 2>&1 &
nohup uv run python server5.py > logs/agent5-invoice.log 2>&1 &

echo "Waiting 8s for the agents to be ready..."
sleep 8

echo "Starting orchestrator (9001)..."
nohup uv run python server1.py > logs/agent1-orchestrator.log 2>&1 &
sleep 4

echo "Starting client web UI (8000)..."
nohup uv run python client.py > logs/client-webui.log 2>&1 &
sleep 2

echo ""
echo "Done - terminal is free again."
echo "Web UI:  http://localhost:8000"
echo "Status:  ./start.sh status"
echo "Stop:    ./start.sh stop"
echo "Logs:    ./logs/*.log"
