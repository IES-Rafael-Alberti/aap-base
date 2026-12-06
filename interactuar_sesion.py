"""Cliente interactivo mínimo para una sesión ya abierta en Metasploit RPC."""

import argparse
import os
import select
import sys
import time
from pathlib import Path

from herramientas.msf_rpc import MetasploitRPCError, cliente


def cargar_env():
    ruta = Path(__file__).with_name(".env")
    if not ruta.exists():
        return
    for linea in ruta.read_text(encoding="utf-8").splitlines():
        if "=" in linea and not linea.lstrip().startswith("#"):
            clave, valor = linea.split("=", 1)
            os.environ.setdefault(clave.strip(), valor.strip().strip("\"'"))


def main():
    parser = argparse.ArgumentParser(description="Interactúa con una sesión RPC existente.")
    parser.add_argument("sesion", help="ID devuelto por session.list")
    args = parser.parse_args()
    if not args.sesion.isdigit():
        parser.error("el ID de sesión debe ser numérico")

    cargar_env()
    rpc = cliente()
    try:
        sesiones = rpc.sesiones()
        sesion = (next((valor for clave, valor in sesiones.items()
                        if str(clave) == args.sesion), None)
                  if isinstance(sesiones, dict) else None)
        if not isinstance(sesion, dict):
            parser.error(f"la sesión {args.sesion} no está activa en este servidor RPC")
        tipo = str(sesion.get("type", "")).lower()
        if tipo not in {"meterpreter", "shell"}:
            parser.error(f"tipo de sesión no compatible: {tipo or 'desconocido'}")

        print(f"Sesión {args.sesion} ({tipo}) contra "
              f"{sesion.get('target_host') or sesion.get('tunnel_peer', 'objetivo')}.")
        print("Escribe comandos. /salir desconecta sin cerrar la sesión; /cerrar termina la sesión.")
        puntero = "0"
        while True:
            try:
                if tipo == "meterpreter":
                    salida = rpc.leer_meterpreter(args.sesion)
                    datos = salida.get("data", "") if isinstance(salida, dict) else ""
                else:
                    salida = rpc.leer_shell(args.sesion, puntero)
                    if isinstance(salida, dict):
                        datos = salida.get("data", "")
                        puntero = str(salida.get("seq", puntero))
                    else:
                        datos = ""
                if datos:
                    print(datos, end="" if datos.endswith("\n") else "\n", flush=True)
            except MetasploitRPCError as exc:
                print(f"\nLa sesión dejó de estar disponible: {exc}", file=sys.stderr)
                return 1

            disponible, _, _ = select.select([sys.stdin], [], [], 0.25)
            if not disponible:
                continue
            linea = sys.stdin.readline()
            if not linea:
                print("\nEntrada cerrada; la sesión remota sigue abierta.")
                return 0
            comando = linea.rstrip("\r\n")
            if comando == "/salir":
                return 0
            if comando == "/cerrar":
                rpc.detener_sesion(args.sesion)
                print(f"Sesión {args.sesion} cerrada.")
                return 0
            if not comando:
                continue
            if tipo == "meterpreter":
                rpc.escribir_meterpreter(args.sesion, comando)
            else:
                rpc.escribir_shell(args.sesion, comando + "\n")
            time.sleep(0.1)
    except MetasploitRPCError as exc:
        print(f"Error de Metasploit RPC: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
