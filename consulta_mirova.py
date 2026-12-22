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


class Reintento(Retry):
    """Respeta Retry-After hasta 60 s: mas que eso se deja para la corrida siguiente."""

    def get_retry_after(self, response):
        espera = super().get_retry_after(response)
        return None if espera is None else min(espera, 60)


def preparar(session):
    """Reintentos con espera creciente. Devuelve la misma sesion."""
    if hasattr(session, "mount"):
        session.mount("https://", HTTPAdapter(max_retries=Reintento(
            total=2, connect=1, read=0, backoff_factor=3, status_forcelist=(429, 500, 502, 503, 504),
            allowed_methods=("GET",), respect_retry_after_header=True, raise_on_status=False)))
    return session


def descargar(session, url, destino, cache=None, timeout=25):
    """Deja en `destino` la imagen vigente. Con `cache` (carpeta), solo la baja si cambio. True si quedo escrita."""
    guardada = os.path.join(cache, url.split("/")[-1]) if cache else None
    fecha = None
    if guardada and os.path.exists(guardada) and os.path.exists(guardada + ".fecha"):
        with open(guardada + ".fecha", encoding="ascii") as f:
            fecha = f.read().strip()
    r = session.get(url, headers=dict(CABECERAS, **({"If-Modified-Since": fecha} if fecha else {})), timeout=timeout)
    if r.status_code == 304 and fecha:
        shutil.copyfile(guardada, destino)
        return True
    if r.status_code != 200 or len(r.content) <= MIN_BYTES:
        return False
    with open(destino, "wb") as f:
        f.write(r.content)
    nueva = getattr(r, "headers", {}).get("Last-Modified")
    if guardada:
        # Una imagen cortada (MIROVA la reescribe en el lugar) no se guarda: la proxima corrida la pide entera.
        if os.path.exists(guardada + ".fecha"):
            os.remove(guardada + ".fecha")
        if nueva and r.content.endswith(FIN_PNG):
            os.makedirs(cache, exist_ok=True)
            with open(guardada, "wb") as f:
                f.write(r.content)
            with open(guardada + ".fecha", "w", encoding="ascii") as f:
                f.write(nueva)
    return True
