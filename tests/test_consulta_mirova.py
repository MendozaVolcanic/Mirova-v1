"""Consultas condicionales a MIROVA: mismos bytes para el OCR, sin volver a bajarlos."""
import re
from pathlib import Path

import pytest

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


@pytest.fixture(autouse=True)
def _sin_fallas():
    c._fallas_seguidas = c._omitidas = 0
    yield
    c._fallas_seguidas = c._omitidas = 0


def test_servidor_caido_se_deja_de_insistir(tmp_path):
    class Caido:
        n = 0

        def get(self, url, **kw):
            self.n += 1
            return _Resp(503)
    s = Caido()
    assert not any(c.descargar(s, U, tmp_path / "a.png") for _ in range(66)) and s.n == c.FALLAS_SEGUIDAS_MAX + 12


def test_si_la_cache_no_se_puede_escribir_la_imagen_igual_sirve(tmp_path):
    (tmp_path / "ocupado").write_text("un archivo donde iria la carpeta")
    d = tmp_path / "d.png"
    assert c.descargar(_Servidor(), U, d, str(tmp_path / "ocupado")) and d.read_bytes() == _png(b"a")


def test_si_el_servidor_vuelve_se_retoman_las_imagenes(tmp_path):
    s, malos = _Servidor(), [5]
    bueno = s.get

    def get(url, **kw):
        if malos[0]:
            malos[0] -= 1
            return _Resp(500)
        return bueno(url, **kw)
    s.get = get
    r = [c.descargar(s, U, tmp_path / "a.png") for _ in range(30)]
    assert r.index(True) == 9 and all(r[9:])


def test_copia_danada_o_fecha_ilegible_se_baja_entera(tmp_path):
    for danar in (lambda p, f: p.write_bytes(b""), lambda p, f: p.write_bytes(_png(b"a")[:-20]),
                  lambda p, f: f.write_bytes(b"\xff\xfe\x00"), lambda p, f: f.unlink()):
        s, cache, d = _Servidor(), tmp_path / "c", tmp_path / "d.png"
        c.descargar(s, U, d, str(cache))
        p = cache / "Lascar_VIIRS375_Dist.png"
        danar(p, Path(str(p) + ".fecha"))
        s.codigos.clear()
        assert c.descargar(s, U, d, str(cache)) and s.codigos == [200] and d.read_bytes() == _png(b"a")


def test_una_consulta_fallida_no_es_sin_cambios(tmp_path):
    s, cache, d = _Servidor(), str(tmp_path / "c"), tmp_path / "d.png"
    c.descargar(s, U, d, cache)
    d.unlink()
    for codigo in (429, 500, 503, 404):
        malo = type("M", (), {"get": lambda self, *a, **k: _Resp(codigo)})()
        assert not c.descargar(malo, U, d, cache) and not d.exists()
