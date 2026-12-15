"""Cliente mínimo para Metasploit MessagePack RPC.

No usa la consola de Metasploit. Mantiene el token fuera de los resultados y
solo expone las llamadas que necesita esta fase.
"""

import os
import urllib.error
import urllib.request
from urllib.parse import urlsplit

import msgpack


class MetasploitRPCError(RuntimeError):
    pass


class ClienteMetasploit:
    def __init__(self):
        self.url = os.environ.get("MSF_RPC_URL", "http://127.0.0.1:55553/api/")
        self.usuario = os.environ.get("MSF_RPC_USER", "")
        self.contrasena = os.environ.get("MSF_RPC_PASSWORD", "")
        self.timeout = int(os.environ.get("MSF_RPC_TIMEOUT", "20"))
        self.token = None
        partes = urlsplit(self.url)
        if partes.hostname not in {"127.0.0.1", "localhost", "::1"}:
            raise MetasploitRPCError("MSF_RPC_URL debe apuntar a loopback; no se enviarán credenciales a otro host.")
        if partes.scheme not in {"http", "https"} or not partes.path.endswith("/api/"):
            raise MetasploitRPCError("MSF_RPC_URL debe ser HTTP(S) local y terminar en /api/.")

    def _llamar(self, metodo, *argumentos):
        cuerpo = msgpack.packb([metodo, *argumentos], use_bin_type=True)
        req = urllib.request.Request(
            self.url, data=cuerpo,
            headers={"Content-Type": "binary/message-pack"}, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as respuesta:
                datos = self._normalizar(
                    msgpack.unpackb(respuesta.read(), raw=False, strict_map_key=False))
        except (OSError, urllib.error.URLError, msgpack.UnpackException) as exc:
            raise MetasploitRPCError(f"No se pudo completar {metodo}: {exc}") from exc
        if isinstance(datos, dict) and datos.get("error"):
            raise MetasploitRPCError(str(datos.get("error_message", "error RPC")))
        if isinstance(datos, list) and datos and datos[0] is False:
            raise MetasploitRPCError(str(datos[-1]))
        return datos

    @classmethod
    def _normalizar(cls, valor):
        """Metasploit puede serializar las claves de los mapas como bytes."""
        if isinstance(valor, dict):
            return {
                k.decode("utf-8", errors="replace") if isinstance(k, bytes) else k:
                cls._normalizar(v)
                for k, v in valor.items()
            }
        if isinstance(valor, list):
            return [cls._normalizar(v) for v in valor]
        if isinstance(valor, bytes):
            return valor.decode("utf-8", errors="replace")
        return valor

    def conectar(self):
        if self.token:
            return
        if not self.usuario or not self.contrasena:
            raise MetasploitRPCError("Configura MSF_RPC_USER y MSF_RPC_PASSWORD en .env.")
        resultado = self._llamar("auth.login", self.usuario, self.contrasena)
        if isinstance(resultado, dict):
            if resultado.get("result") != "success" or not resultado.get("token"):
                raise MetasploitRPCError("Metasploit rechazó la autenticación RPC.")
            self.token = resultado["token"]
        elif isinstance(resultado, list) and len(resultado) >= 2 and resultado[0] is True:
            self.token = resultado[1]
        else:
            raise MetasploitRPCError("Metasploit rechazó la autenticación RPC.")

    def llamada(self, metodo, *argumentos):
        self.conectar()
        return self._llamar(metodo, self.token, *argumentos)

    def modulos(self, tipo):
        return self.llamada(f"module.{tipo}")

    @staticmethod
    def _sin_prefijo(nombre):
        # El modelo a veces escribe el módulo con su prefijo de tipo ("exploit/...").
        # El RPC pasa el tipo por separado y espera el nombre sin prefijo
        # (p. ej. "windows/smb/ms17_010_eternalblue"), así que lo quitamos aquí.
        if isinstance(nombre, str):
            nombre = nombre.strip()
            if nombre.startswith("exploit/"):
                nombre = nombre[len("exploit/"):]
        return nombre

    def informacion(self, tipo, nombre):
        return self.llamada("module.info", tipo, self._sin_prefijo(nombre))

    def ejecutar(self, nombre, opciones):
        return self.llamada("module.execute", "exploit", self._sin_prefijo(nombre), opciones)

    def comprobar(self, nombre, opciones):
        return self.llamada("module.check", "exploit", self._sin_prefijo(nombre), opciones)

    def resultados(self, uuid):
        return self.llamada("module.results", uuid)

    def sesiones(self):
        return self.llamada("session.list")

    def detener_sesion(self, identificador):
        return self.llamada("session.stop", identificador)

    def escribir_meterpreter(self, identificador, comando):
        return self.llamada("session.meterpreter_run_single", identificador, comando)

    def leer_meterpreter(self, identificador):
        return self.llamada("session.meterpreter_read", identificador)

    def escribir_shell(self, identificador, comando):
        return self.llamada("session.shell_write", identificador, comando)

    def leer_shell(self, identificador, puntero="0"):
        return self.llamada("session.shell_read", identificador, puntero)


_cliente = None


def cliente():
    global _cliente
    if _cliente is None:
        _cliente = ClienteMetasploit()
    return _cliente
