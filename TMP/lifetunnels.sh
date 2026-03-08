#!/bin/bash
# lifetunnels.sh - CLEAN multi-SSH tunnel guardian (NO config overwrite)
CONFIG_DIR="$HOME/.ssh-tunnels"
CONFIG_FILE="$CONFIG_DIR/tunnels.conf"
PID_FILE="$CONFIG_DIR/pids"
HEALTH_PORTS="$CONFIG_DIR/health_ports"

shopt -s nullglob  # empty globs expand to nothing instead of literal string

mkdir -p "$CONFIG_DIR" "$PID_FILE" "$HEALTH_PORTS"

start_tunnel() {
  name=$1 host=$2 user=$3 lport=$4 rcheck=$5
  health=${6:-"nc -z localhost $rcheck"}
  opts=${7:-"-o ServerAliveInterval=30"}
  pid_file="$PID_FILE/$name.pid"
  health_file="$HEALTH_PORTS/$name.port"

  [ -f "$pid_file" ] && {
    pid=$(cat "$pid_file")
    kill $pid 2>/dev/null
    rm "$pid_file"
  }

  echo "Starting $name -> localhost:$lport..."
  autossh -M 0 -f $opts -N -L "$lport:localhost:$lport" "${user:+${user}@}$host" &
  echo $! > "$pid_file"
  echo "$rcheck $health" > "$health_file"
}

case "$1" in
  start)
    while IFS=' ' read -r name host user lport rcheck health opts; do
      [ -z "$name" ] || [[ "$name" =~ ^# ]] && continue
      start_tunnel "$name" "$host" "$user" "$lport" "$rcheck" "$health" "$opts"
    done < "$CONFIG_FILE"
    echo "All tunnels started! Use: while true; do ./lifetunnels.sh status; sleep 10; done"
    ;;
  stop)
    for pid_file in "$PID_FILE"/*.pid; do
      name=${pid_file##*/}; name=${name%.pid}
      pid=$(cat "$pid_file")
      kill $pid 2>/dev/null
      rm "$pid_file" "$HEALTH_PORTS/$name.port" 2>/dev/null
      echo "Stopped $name"
    done
    ;;
  status)
    echo "=== Tunnel Status ==="
    found=0
    for pid_file in "$PID_FILE"/*.pid; do
      found=1
      name=${pid_file##*/}; name=${name%.pid}
      pid=$(cat "$pid_file")
      if kill -0 $pid 2>/dev/null; then
        read rcheck health < "$HEALTH_PORTS/$name.port" 2>/dev/null
        $health >/dev/null 2>&1 && echo "- $name: UP  (PID $pid)" || echo "- $name: DOWN (PID $pid)"
      else
        echo "- $name: DEAD (PID $pid)"
      fi
    done
    [ $found -eq 0 ] && echo "No tunnels running."
    ;;
  edit)
    nano "$CONFIG_FILE"
    ;;
  *)
    echo "Usage: $0 {start|stop|status|edit}"
    echo "Config: $CONFIG_FILE"
    ;;
esac
