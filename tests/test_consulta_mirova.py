"""Consultas condicionales a MIROVA: mismos bytes para el OCR, sin volver a bajarlos."""
import re
from pathlib import Path

import consulta_mirova as c

U = "https://www.mirovaweb.it/x/Lascar_VIIRS375_Dist.png"


def _png(letra):
    return b"\x89PNG" + letra * 6000 + c.FIN_PNG


class _Resp:
    def __init__(self, codigo, content=b"", fecha=None):
        self.status_code, self.content, self.headers = codigo, content, {"Last-Modified": fecha} if fecha else {}


class _Servidor:
    def __init__(self):
        self.fecha, self.data, self.codigos, self.agentes = "F1", _png(b"a"), [], []

    def get(self, url, headers=None, timeout=None):
        self.agentes.append(headers["User-Agent"])
        igual = headers.get("If-Modified-Since") == self.fecha
        self.codigos.append(304 if igual else 200)
        return _Resp(304) if igual else _Resp(200, self.data, self.fecha)


def test_sin_cambio_entrega_los_mismos_bytes_sin_bajarlos(tmp_path):
    s, cache, d = _Servidor(), tmp_path / "c", tmp_path / "d.png"
    for esperado in (200, 304, 304):
        d.unlink(missing_ok=True)
        assert c.descargar(s, U, d, str(cache)) and d.read_bytes() == _png(b"a") and s.codigos[-1] == esperado
    s.fecha, s.data = "F2", _png(b"b")
    assert c.descargar(s, U, d, str(cache)) and d.read_bytes() == _png(b"b")


def test_una_imagen_cortada_no_queda_en_la_cache(tmp_path):
    s, d = _Servidor(), tmp_path / "d.png"
    s.data = _png(b"a")[:-20]
    c.descargar(s, U, d, str(tmp_path / "c"))
    s.data = _png(b"a")
    assert c.descargar(s, U, d, str(tmp_path / "c")) and s.codigos == [200, 200] and d.read_bytes() == _png(b"a")


def test_sin_cache_baja_siempre(tmp_path):
    s = _Servidor()
    assert c.descargar(s, U, tmp_path / "a.png") and c.descargar(s, U, tmp_path / "a.png") and s.codigos == [200, 200]


def test_todas_las_consultas_se_identifican():
    raiz = Path(__file__).resolve().parent.parent
    for f in ("scraper.py", "scraper_ocr.py"):
        t = (raiz / f).read_text(encoding="utf-8")
        assert "Mozilla" not in t
        assert len(re.findall(r"session\.get\(", t)) == len(re.findall(r"session\.get\([^\n]*headers=CABECERAS", t))
    assert "github.com/MendozaVolcanic/Mirova-v1" in c.USER_AGENT and "@" not in c.USER_AGENT
