"""Los rotulos MAX y ULTIMA tienen que caber enteros en el area del grafico.

La posicion del rotulo se calculaba una sola vez, en Python, suponiendo que la
ventana visible eran siempre los ultimos 30 dias. Un volcan sin datos recientes
abre mostrando toda la serie, y los botones 1M/3M/6M/Todo mueven el eje en el
navegador: en ambos casos el punto cambiaba de lugar y la caja se salia por el
borde, cortando justo el valor (Copahue y Llaima, dic-2026).

Se corre en node el JS real embebido en el HTML, con las anotaciones reales de
crear_grafico, y se calcula la caja con las mismas reglas de anclaje de Plotly.
"""
import json
import os
import re
import subprocess
from datetime import datetime, timedelta, timezone

import pandas as pd
import pytest

import visualizador
from test_navegacion_js import _script_navegacion, requiere_node

ARNES = r"""
const vm = require('vm'), fs = require('fs');
const fig = JSON.parse(fs.readFileSync(process.argv[3], 'utf8'));
const [W, H] = JSON.parse(process.argv[4]);
const ANCHO = t => t.length * 7.5 + 6, ALTO = 21;     // caja a 12 px
const pared = v => Date.parse(String(v).slice(0, 19).replace(' ', 'T') + 'Z');
const oyentes = {};
const gd = {data: fig.data, layout: fig.layout,
            on: (e, f) => (oyentes[e] = oyentes[e] || []).push(f)};
gd._fullLayout = {_size: {l: 40, t: 35, w: W, h: H}, xaxis: gd.layout.xaxis,
                  yaxis: gd.layout.yaxis, font: {family: 'Arial'}};
const emitir = (e, d) => (oyentes[e] || []).forEach(f => f(d));
const Plotly = {relayout(div, upd) {
  for (const k of Object.keys(upd)) {
    const p = k.replace(/\[(\d+)\]/g, '.$1').split('.');
    let o = div.layout;
    while (p.length > 1) { const q = p.shift(); o = o[q] = o[q] || {}; }
    o[p[0]] = upd[k];
  }
  emitir('plotly_relayout', upd); emitir('plotly_afterplot');
  return {then(f) { f(); return {catch() {}}; }};
}};
let alCargar;
const ctx = {Plotly, console, location: {search: '?nav=ext'}, document: {
  getElementsByClassName: () => [gd],
  addEventListener: (e, f) => { alCargar = f; },
  createElement: () => ({getContext: () => ({measureText: t => ({width: t.length * 7.5})})}),
}};
ctx.window = ctx;
vm.createContext(ctx);
vm.runInContext(fs.readFileSync(process.argv[2], 'utf8'), ctx);

function cajas() {
  const [x0, x1] = gd.layout.xaxis.range.map(pared), [y0, y1] = gd.layout.yaxis.range;
  return gd.layout.annotations.filter(a => a.showarrow && a.visible !== false).map(a => {
    const px = (pared(a.x) - x0) / (x1 - x0) * W, py = (y1 - a.y) / (y1 - y0) * H;
    const w = ANCHO(a.text), cx = px + a.ax, cy = py + a.ay;
    const izq = cx - {left: 0, center: w / 2, right: w}[a.xanchor];
    const arr = cy - {top: 0, middle: ALTO / 2, bottom: ALTO}[a.yanchor];
    return {texto: a.text, visible: px >= 0 && px <= W && py >= 0 && py <= H,
            punto: [px, py], caja: [izq, arr, izq + w, arr + ALTO]};
  });
}
const r = {};
alCargar(); emitir('plotly_afterplot'); r.inicial = cajas();
r.boton = ctx.mirovaVentanaInicial ? ctx.mirovaVentanaInicial() : 30;
for (const d of [30, 90, 180, 0]) { ctx.mirovaVentana(d); r[d] = cajas(); }
console.log(JSON.stringify(r));
"""

# (dias hacia atras, MW). Cubren los cuatro bordes y puntos vecinos.
SERIES = {
    "sin datos recientes, maximo a la derecha": [(250, 0.2), (60, 5.0)],
    "sin datos recientes, maximo a la izquierda": [(250, 5.0), (60, 0.2)],
    "recientes, con historia larga": [(300, 0.3), (29, 0.4), (1, 0.1)],
    "maximo y ultima vecinos": [(200, 0.1), (1.2, 0.32), (1, 0.30)],
    "maximo y ultima vecinos, altos": [(200, 0.1), (1.2, 900.0), (1, 850.0)],
    "pico historico que cambia la escala": [(200, 760.0), (20, 1.6), (0.1, 0.05)],
}


def _flecha_sobre(x, y):
    """La flecha de x (del punto al centro de su caja) pasa sobre la caja de y."""
    (px, py), (a, b, c, d) = x["punto"], x["caja"]
    cx, cy = (a + c) / 2, (b + d) / 2
    e, f, g, h = y["caja"]
    return any(e < px + (cx - px) * k / 200 < g and f < py + (cy - py) * k / 200 < h
               for k in range(201))


@requiere_node
@pytest.mark.parametrize("modo_log", [False, True], ids=["lineal", "log"])
@pytest.mark.parametrize("area", [[550, 235], [280, 210]], ids=["computador", "celular"])
@pytest.mark.parametrize("serie", SERIES)
def test_rotulos_enteros_y_separados(tmp_path, serie, area, modo_log):
    ahora = datetime.now(timezone.utc)
    pts = SERIES[serie]
    df = pd.DataFrame({
        "timestamp": [str(i) for i in range(len(pts))],
        "Fecha_Satelite_UTC": [(ahora - timedelta(days=d)).strftime("%Y-%m-%d %H:%M:%S")
                               for d, _ in pts],
        "VRP_MW": [mw for _, mw in pts],
        "Sensor": "VIIRS375", "Distancia_km": 5.3, "Tipo_Registro": "ALERTA_TERMICA",
        "Confianza_Validacion": "alta", "Ruta Foto": "No descargada",
    })
    fig = visualizador.crear_grafico(df, "Isluga", modo_log=modo_log)
    for nombre, texto in (("nav.js", _script_navegacion()), ("arnes.js", ARNES),
                          ("fig.json", fig.to_json())):
        (tmp_path / nombre).write_text(texto, encoding="utf-8")
    out = subprocess.run(["node", "arnes.js", "nav.js", "fig.json", json.dumps(area)],
                         cwd=tmp_path, capture_output=True, text=True,
                         encoding="utf-8", timeout=60)
    assert out.returncode == 0, out.stderr
    r = json.loads(out.stdout)

    fallas = []
    # El boton marcado al abrir es el de la ventana que de verdad se muestra.
    hay_recientes = min(d for d, _ in pts) < 30
    if r.pop("boton") != (30 if hay_recientes else 0):
        fallas.append("el boton marcado no es el de la ventana que se abre")
    for ventana, rotulos in r.items():
        # MAX y ULTIMA son los de la ventana que se esta mirando.
        dias = int(ventana) if ventana != "inicial" else (30 if hay_recientes else 0)
        en_vista = [p for p in pts if not dias or p[0] < dias]
        esperado = []
        if en_vista:
            maximo, ultima = max(en_vista, key=lambda p: p[1]), min(en_vista)
            esperado = ([f"MÁX/ÚLTIMA: {maximo[1]:.2f} MW · 5.3 km"] if maximo == ultima else
                        [f"MÁX: {maximo[1]:.2f} MW · 5.3 km", f"ÚLTIMA: {ultima[1]:.2f} MW · 5.3 km"])
        if [x["texto"] for x in rotulos] != esperado:
            fallas.append(f"{ventana}: dice {[x['texto'] for x in rotulos]}, debia decir {esperado}")
        vis = [x for x in rotulos if x["visible"]]
        if len(vis) != len(rotulos):
            fallas.append(f"{ventana}: falta un rotulo")
        for x in vis:
            a, b, c, d = x["caja"]
            if a < 0 or b < 0 or c > area[0] or d > area[1]:
                fallas.append(f"{ventana}: {x['texto']} fuera del area {x['caja']}")
            for y in vis:
                px, py = y["punto"]
                if a < px < c and b < py < d:
                    fallas.append(f"{ventana}: {x['texto']} tapa el punto de {y['texto']}")
        if len(vis) == 2:
            p, q = vis[0]["caja"], vis[1]["caja"]
            if p[0] < q[2] and q[0] < p[2] and p[1] < q[3] and q[1] < p[3]:
                fallas.append(f"{ventana}: los rotulos se tapan entre si")
            if _flecha_sobre(*vis) or _flecha_sobre(*vis[::-1]):
                fallas.append(f"{ventana}: una flecha cruza el texto del otro rotulo")
    assert not fallas, "\n".join(fallas)


@requiere_node
@pytest.mark.parametrize("ventana", [30, 0])
def test_el_dashboard_marca_el_boton_de_la_ventana_abierta(tmp_path, ventana):
    """prepararNav (index.html) marcaba siempre 1M, tambien en Copahue y Llaima,
    que sin datos en 30 dias abren con la serie completa."""
    raiz = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    with open(os.path.join(raiz, "index.html"), encoding="utf-8") as f:
        fn = re.search(r"function prepararNav\(iframe\) \{.*?\n        \}\n", f.read(), re.S).group(0)
    js = tmp_path / "boton.js"
    js.write_text(fn + """
const botones = [30, 90, 180, 0].map(d => ({dataset: {dias: String(d)}, style: {},
  classList: {toggle(c, si) { this.on = si; }}}));
prepararNav({closest: () => ({querySelectorAll: () => botones}),
  contentWindow: {mirovaDiasSerie: () => 250, mirovaVentanaInicial: () => %d}});
console.log(JSON.stringify(botones.filter(b => b.classList.on).map(b => +b.dataset.dias)));
""" % ventana, encoding="utf-8")
    out = subprocess.run(["node", str(js)], capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stderr
    assert json.loads(out.stdout) == [ventana]
