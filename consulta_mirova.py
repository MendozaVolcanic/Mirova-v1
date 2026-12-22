"""
consulta_mirova.py: como le pedimos archivos a mirovaweb.it.

POR QUE (2026-12-22). El OCR bajaba completas las 66 imagenes en cada corrida (50 corridas al dia), cambiaran o no,
y todas las consultas se presentaban como un navegador. Ahora:
  - cada consulta dice que proyecto es y donde encontrarlo;
  - las imagenes del OCR se piden con If-Modified-Since: si no cambiaron, MIROVA responde 304 sin contenido y se usa
    la copia guardada. El analisis corre igual y sobre los mismos bytes, asi que no se pierde ninguna pasada;
  - ante 429 o 5xx se reintenta con espera creciente y se respeta Retry-After.
latest.php se sigue leyendo cada 5 min: desde el 2026-10-22, cada 15 min habria perdido hasta 50 filas y 5 alertas.
"""
import os
import shutil

from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

USER_AGENT = "Mirova-v1/5.1 (+https://github.com/MendozaVolcanic/Mirova-v1; VRP Chile project, non-commercial research)"
CABECERAS = {"User-Agent": USER_AGENT}
MIN_BYTES = 5000
FIN_PNG = b"IEND\xaeB`\x82"
FALLAS_SEGUIDAS_MAX = 5
_fallas_seguidas = 0
_omitidas = 0


class Reintento(Retry):
    """Respeta Retry-After con tope de 10 s: el OCR se cancela si llega otro disparo, asi que no puede dormir mas."""

    def get_retry_after(self, response):
        espera = super().get_retry_after(response)
        return None if espera is None else min(espera, 10)


def preparar(session):
    """Reintentos con espera creciente. Devuelve la misma sesion."""
    if hasattr(session, "mount"):
        session.mount("https://", HTTPAdapter(max_retries=Reintento(
            total=1, connect=0, read=0, backoff_factor=3, status_forcelist=(429, 500, 502, 503, 504),
            allowed_methods=("GET",), respect_retry_after_header=True, raise_on_status=False)))
    return session


def descargar(session, url, destino, cache=None, timeout=25):
    """Deja en `destino` la imagen vigente. Con `cache` (carpeta), solo la baja si cambio. True si quedo escrita."""
    global _fallas_seguidas, _omitidas
    if _fallas_seguidas >= FALLAS_SEGUIDAS_MAX:
        # El servidor no responde: insistir alarga la corrida y otro disparo la cancelaria. Se prueba 1 de cada 5,
        # por si vuelve; una respuesta buena reanuda todo.
        _omitidas += 1
        if _omitidas % 5:
            return False
    guardada = os.path.join(cache, url.split("/")[-1]) if cache else None
    fecha = None
    if guardada and _copia_sana(guardada):
        try:
            with open(guardada + ".fecha", encoding="ascii") as f:
                fecha = f.read().strip()
        except (OSError, ValueError):
            fecha = None   # sin fecha legible se baja entera
    condicion = {"If-Modified-Since": fecha} if fecha else {}
    try:
        r = session.get(url, headers=dict(CABECERAS, **condicion), timeout=timeout)
    except Exception:
        _fallas_seguidas += 1
        raise
    _fallas_seguidas = _fallas_seguidas + 1 if r.status_code == 429 or r.status_code >= 500 else 0
    if r.status_code == 304 and fecha:
        shutil.copyfile(guardada, destino)
        return True
    if r.status_code != 200 or len(r.content) <= MIN_BYTES:
        return False
    with open(destino, "wb") as f:
        f.write(r.content)
    nueva = getattr(r, "headers", {}).get("Last-Modified")
    if guardada:
        try:
            _guardar(guardada, r.content, nueva)
        except OSError as e:
            print(f"cache del OCR no escrita ({e}); se sigue sin ella")
    return True


def _copia_sana(ruta):
    """Una copia vacia o cortada no se usa: sin condicion en la consulta, MIROVA manda la imagen entera."""
    try:
        with open(ruta, "rb") as f:
            datos = f.read()
    except OSError:
        return False
    return len(datos) > MIN_BYTES and datos.endswith(FIN_PNG)


def _guardar(ruta, contenido, fecha):
    """La fecha se escribe al final: sin ella la copia no se usa. Una imagen cortada (MIROVA la reescribe en el
    lugar) no se guarda, y la proxima corrida la pide entera."""
    if os.path.exists(ruta + ".fecha"):
        os.remove(ruta + ".fecha")
    if fecha and contenido.endswith(FIN_PNG):
        os.makedirs(os.path.dirname(ruta), exist_ok=True)
        with open(ruta, "wb") as f:
            f.write(contenido)
        with open(ruta + ".fecha", "w", encoding="ascii") as f:
            f.write(fecha)
