#!/usr/bin/env bash
# Prepara Metasploit RPC si falta y lanza UD3 en una sola terminal.
set -Eeuo pipefail

RAIZ="$(cd -- "$(dirname -- "$0")" && pwd)"
cd "$RAIZ"

if [[ ! -x .venv/bin/python ]]; then
  echo "ERROR: falta .venv/bin/python. Instala primero las dependencias del proyecto." >&2
  exit 1
fi
if [[ ! -f .env ]]; then
  echo "ERROR: falta .env. Copia .env.ejemplo a .env y completa la configuración." >&2
  exit 1
fi

set -a
# .env es un fichero local de configuración controlado por el usuario.
source .env
set +a

for variable in MSF_RPC_URL MSF_RPC_USER MSF_RPC_PASSWORD MSF_MODULOS_PERMITIDOS MSF_PAYLOADS_PERMITIDOS; do
  if [[ -z "${!variable:-}" ]]; then
    echo "ERROR: completa $variable en .env (consulta .env.ejemplo)." >&2
    exit 1
  fi
done

read -r rpc_host rpc_port < <(.venv/bin/python - "$MSF_RPC_URL" <<'PY'
import sys
from urllib.parse import urlsplit

url = urlsplit(sys.argv[1])
if url.hostname not in {"127.0.0.1", "localhost", "::1"}:
    raise SystemExit("MSF_RPC_URL debe apuntar a loopback.")
if url.scheme not in {"http", "https"} or not url.path.endswith("/api/"):
    raise SystemExit("MSF_RPC_URL debe ser HTTP(S) local y terminar en /api/.")
print(url.hostname, url.port or (443 if url.scheme == "https" else 80))
PY
)

rpc_check() {
  PYTHONPATH="$RAIZ/herramientas${PYTHONPATH:+:$PYTHONPATH}" \
    .venv/bin/python - <<'PY' >/dev/null 2>&1
from msf_rpc import cliente
cliente().sesiones()
PY
}

puerto_abierto() {
  .venv/bin/python - "$rpc_host" "$rpc_port" <<'PY'
import socket
import sys

try:
    with socket.create_connection((sys.argv[1], int(sys.argv[2])), timeout=1):
        pass
except OSError:
    raise SystemExit(1)
PY
}

if rpc_check; then
  echo "Metasploit RPC ya está activo en $rpc_host:$rpc_port."
elif puerto_abierto; then
  echo "ERROR: el puerto $rpc_host:$rpc_port está ocupado, pero RPC no acepta estas credenciales." >&2
  echo "Comprueba MSF_RPC_URL, MSF_RPC_USER y MSF_RPC_PASSWORD en .env. No he iniciado otro servidor." >&2
  exit 1
else
  if ! command -v msfrpcd >/dev/null 2>&1; then
    echo "ERROR: no encuentro msfrpcd. Instala Metasploit en esta Kali." >&2
    exit 1
  fi
  log="${TMPDIR:-/tmp}/aap-msfrpcd-${UID}-${rpc_port}.log"
  pidfile="${TMPDIR:-/tmp}/aap-msfrpcd-${UID}-${rpc_port}.pid"
  nohup msfrpcd -U "$MSF_RPC_USER" -P "$MSF_RPC_PASSWORD" \
    -a "$rpc_host" -p "$rpc_port" -S -n -f >"$log" 2>&1 </dev/null &
  rpc_pid=$!
  echo "$rpc_pid" >"$pidfile"
  echo "Iniciando Metasploit RPC en segundo plano..."
  listo=0
  for _ in $(seq 1 60); do
    if rpc_check; then listo=1; break; fi
    if ! kill -0 "$rpc_pid" 2>/dev/null; then break; fi
    sleep 1
  done
  if [[ "$listo" != 1 ]]; then
    echo "ERROR: Metasploit RPC no respondió. Registro: $log" >&2
    if [[ -f "$log" ]]; then tail -40 "$log" >&2; fi
    exit 1
  fi
  echo "Metasploit RPC está activo. Seguirá en segundo plano para conservar las sesiones."
fi

exec .venv/bin/python explotar.py "$@"
