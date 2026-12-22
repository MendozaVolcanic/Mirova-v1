# Mirova-v1: datos de MIROVA para volcanes de Chile

> **Los datos e imágenes de este repositorio son de MIROVA** (Middle InfraRed Observation of Volcanic Activity), Universidad de Turín, Italia:
> [mirovaweb.it](https://www.mirovaweb.it/). Este visor no es de MIROVA ni está afiliado a ella. Uso sin fines comerciales y con atribución:
> ver [Atribución y condiciones de uso](#atribución-y-condiciones-de-uso).
>
> *Data and images belong to MIROVA, University of Turin. This is an unofficial, non-commercial viewer for Chilean volcanoes.*

Reúne y grafica lo que MIROVA publica sobre 11 volcanes chilenos. Sirve de referencia para comparar [VRP Chile](https://github.com/MendozaVolcanic/VRP-chile).

⚠️ **Aclaración:** Este software es una herramienta independiente de soporte técnico. No reemplaza los canales oficiales de alerta temprana de instituciones estatales.

---

## 📡 Dashboard e Interfaz de Auditoría 

El sistema cuenta con un **Dashboard** que permite visualizar el estado de salud del monitor y las tendencias térmicas en tiempo real.

> [!IMPORTANT]
> **[👉 Abrir el visor](https://mendozavolcanic.github.io/Mirova-v1/)**

### 🟢 Semáforo de Salud del Sistema

El Dashboard integra una **Barra de Auditoría Técnica** que verifica la sincronización con los satélites:

* **Monitor Operativo:** Confirma que el robot ha procesado los datos exitosamente en el último ciclo.
* **Sincronización UTC:** Indica la hora exacta de la última captura de datos desde MIROVA.
* **📅 Tiempo Universal:** Todas las fechas se muestran en **hora UTC** para consistencia científica internacional.

---

## 📈 Visualización de Tendencias (V4.1)

El módulo `visualizador.py` genera gráficos de alta precisión con las siguientes características técnicas:

### **Gráficos Duales (Escala Lineal y Logarítmica)**

* **Escala Lineal:** Para visualización intuitiva de tendencias y comparación de magnitudes relativas.
* **Escala Logarítmica:** Permite detectar eventos de baja energía que serían invisibles en escala lineal, esencial para monitoreo de fondo térmico.

### **Características Avanzadas**

* **Sombreado Dinámico Inteligente:** El fondo del gráfico se colorea automáticamente (Verde, Amarillo, Naranja) solo si la energía detectada alcanza los umbrales de alerta, evitando distorsiones visuales en niveles bajos.

* **Iconografía Multisensor:** Diferenciación visual de la fuente del dato para auditoría científica:
  * `▲` **MODIS**: Sensor histórico de amplio espectro.
  * `■` **VIIRS 375m**: Alta resolución para detección de anomalías pequeñas.
  * `●` **VIIRS 750m**: Alta sensibilidad térmica.

* **Etiquetado Automático:** Marcado dinámico del valor **MAX** (en MW) detectado en el periodo mensual y anual.

* **Sistema de Confianza OCR:** Los eventos capturados por OCR se marcan con nivel de confianza:
  * 🟢 **Alta**: Evento confirmado con grupo de píxeles rojos en ROI (V19)
  * 🟡 **Media**: Evento validado por estrella verde (V16)

---

## 🛰️ Estrategia de Captura Dual: latest.php + OCR (V5.0)

El sistema implementa una **arquitectura de doble captura** que combina dos fuentes complementarias:

### **1. Scraper Primario (latest.php)**

Motor principal de captura que ejecuta ciclos cada **5 minutos**:

* **Detección de Alerta:** Si se detecta **VRP > 0** dentro del radio de seguridad, el sistema descarga el set de evidencia completo.
* **Soporte Tri-Sensor:** Captura simultánea de **MODIS**, **VIIRS 375m** y **VIIRS 750m** para el mismo evento.
* **Auditoría de Procesamiento:** Detecta cuando MIROVA actualiza datos NRT a Standard y sincroniza el registro histórico.

### **2. Scraper Secundario OCR (Recuperación de Eventos Perdidos - V5.0)**

Sistema de **detección visual automática** que opera cada **1 hora** para recuperar eventos no capturados por latest.php:

#### **Pipeline OCR (3 etapas mejoradas):**

**ETAPA 1: Extracción de texto (Latest10NTI.png)**
* Descarga imágenes `Latest10NTI.png` de cada volcán × sensor
* Usa **Tesseract OCR** con estrategias múltiples para extraer fechas y valores VRP
* Detecta hasta 10 eventos simultáneos por imagen
* **Robustez:** 3 estrategias de extracción garantizan 10/10 detecciones
* **NUEVO V18:** Filtro de fecha 24h - Solo procesa eventos de últimas 24 horas

**ETAPA 2: Validación visual (Dist.png - V19 MEJORADO)**

**Sistema de 3 Fases para clasificación inteligente:**

**FASE 1 (V19): Detección de Grupos de Píxeles Rojos**
* Analiza **ROI Temporal** (últimas 24h del gráfico)
  * Área optimizada: 0.6% del gráfico total (3,162 px² vs 510,000 px²)
  * Máxima precisión temporal sin mezcla de días
* **NUEVO:** Detecta **grupos separados** de píxeles rojos usando clustering (cv2.findContours)
* Asocia cada grupo a su evento correspondiente
* Valida posición Y de cada grupo vs límite del volcán:
  * `Y_grupo >= Y_LIMITE_PX` → **ALERTA_TERMICA_OCR** ✅
  * `Y_grupo < Y_LIMITE_PX` → **FALSO_POSITIVO_OCR** ❌

**FASE 2 (V16): Validación por Estrella Verde**
* Si no hay grupo individual detectado, busca estrella verde (última detección MIROVA)
* **Filtro de zona crítico:** Solo busca en gráfico (Y>100, X>250), NO en interfaz
* Valida posición Y de estrella vs límite del volcán

**FASE 3 (V17): Píxeles Negros (Fallback)**
* Si ratio_negros > 0.70 → Evento fuera de límite
* Sin señal clara → Falso positivo

**INNOVACIÓN V19 - Solución para Eventos Superpuestos:**

*Caso real: Lastarria 14-Feb-2026*
```
Antes (V17):
  05:42:00 | 0.05 MW (VRP REAL dentro 3km)  → ❌ SE PERDÍA
  06:06:01 | 0.34 MW (FALSO fuera 3km)      → ✅ Detectado

Ahora (V19):
  Detecta 2 grupos separados de píxeles rojos:
  Grupo 1 (Y=259) → Asociado a 06:06 → FALSO_POSITIVO ❌
  Grupo 2 (Y=275) → Asociado a 05:42 → ALERTA_TERMICA_OCR ✅
```

**ETAPA 3: Clasificación y almacenamiento selectivo**
* **Confianza alta:** Grupo píxeles rojos dentro límite (V19)
* **Confianza media:** Estrella verde dentro límite (V16)
* **Falso positivo:** Fuera de límite o ROI vacío

#### **Almacenamiento inteligente:**
* **Se guardan imágenes SOLO si:** Confianza alta o media (eventos probables)
* **NO se guardan imágenes si:** Falsos positivos o eventos descartados
* **Auditoría completa:** Todos los eventos (incluso falsos) se registran en `registro_vrp_ocr.csv`

#### **Integración con sistema principal:**
* `merger_maestro.py` combina datos de latest.php + OCR
* Elimina duplicados (mismo timestamp + volcán + sensor)
* Genera `registro_vrp_maestro_publicable.csv` con eventos validados
* **Solo se publican:** ALERTA_TERMICA (alta/media), NO falsos positivos

---

## 🎯 Volcanes incluidos

Se aplica un filtro de precisión geográfica (**Geofencing**). Desde V29 (jun 2026) la
clasificación dentro/fuera usa la **geometría medida en cada imagen** (detección de las
espinas 25 km/0 km del panel "Last Month" → conversión píxel↔km, validada en 576/576
imágenes); los `Y_LIMITE_PX` calibrados quedan como **fallback**. Configuración única
en [`volcanes.py`](volcanes.py):

| Volcán | ID MIROVA | Límite (km) | Y_LIMITE_PX (fallback) | Región |
| --- | --- | --- | --- | --- |
| **Isluga** | 355030 | 5.0 | 257 | Tarapacá |
| **Láscar** | 355100 | 5.0 | 257 | Antofagasta |
| **Lastarria** | 355120 | 3.0 | 272 | Antofagasta |
| **Tupungatito** | 357010 | 7.0 | 243 | Metropolitana |
| **Planchón-Peteroa** | 357040 | 3.0 | 272 | Maule |
| **N. de Chillán** | 357070 | 5.0 | 257 | Ñuble |
| **Copahue** | 357090 | 4.0 | 266 | Biobío |
| **Llaima** | 357110 | 5.0 | 257 | Araucanía |
| **Villarrica** | 357120 | 5.0 | 257 | Araucanía |
| **Puyehue-C. Caulle** | 357150 | 20.0 | 148 | Los Ríos |
| **Chaitén** | 358041 | 5.0 | 257 | Los Lagos |

---

## 📂 Estructura de Datos

### **Bases de datos maestras:**
* `registro_vrp_consolidado.csv`: Datos capturados por latest.php (fuente primaria)
* `registro_vrp_ocr.csv`: Eventos recuperados por OCR (incluye falsos positivos para auditoría)
* `registro_vrp_maestro_publicable.csv`: Base final combinada y filtrada para el Dashboard

### **Zona horaria de cada columna de hora (issue #23):**
En `registro_vrp_consolidado.csv` y `registro_vrp_ocr.csv`:

| Columna | Zona | Qué es |
|---|---|---|
| `Fecha_Satelite_UTC` | UTC | Hora de la pasada del satélite (`timestamp` es su epoch) |
| `Fecha_Captura_Chile` | Hora de Chile (`America/Santiago`), sin desfase | La misma pasada, en hora de Chile |
| `Fecha_Proceso_GitHub` | **Hora de Chile**, sin desfase (pese al nombre, NO es UTC) | Corrida que vio la fila por primera vez |
| `Ultima_Actualizacion` | **Hora de Chile**, sin desfase | Última corrida que la encontró |
| `Fecha_Proceso_UTC` | UTC, ISO con `Z` | `Fecha_Proceso_GitHub` en UTC, del mismo instante |
| `Ultima_Actualizacion_UTC` | UTC, ISO con `Z` | `Ultima_Actualizacion` en UTC, del mismo instante |

Por qué las dos últimas: una hora de Chile sin desfase es ambigua una hora cada abril (la hora 23:00 a 23:59
del día en que Chile vuelve a UTC-4 ocurre dos veces). Para análisis, usar `Fecha_Satelite_UTC` y las
columnas `_UTC`, nunca restar un -3 o -4 fijo. La historia la rellena `backfill_horas_utc.py` desde la hora de
Chile con `zoneinfo`; quedan **vacías** las horas ambiguas (en el consolidado, 10 filas de
`Fecha_Proceso_UTC` y 11 de `Ultima_Actualizacion_UTC`, todas del 2026-04-04 entre 23:45 y 23:51) y las
filas de enero de 2026 anteriores a la columna de proceso (104 y 96). No se adivinan.

### **Distancia aproximada leída en la serie de tiempo de `Dist.png` (`Distancia_aprox_*`):**
Qué pasa en la página de MIROVA: el panel "Last Month" de `Dist.png` no es una foto de una pasada, es una serie
de tiempo de unos 30 días con un marcador por pasada con anomalía, a la altura de su distancia al cráter. El OCR
lee solo la estrella, que es la pasada de la cabecera "Last Update"; cuando la imagen ya era de otra pasada, la
fila queda sin distancia (`ALERTA_SIN_GEOMETRIA_OCR`) o, antes del 2026-06-13, con un 0 fijo. Esa pasada sigue
dibujada en las imágenes que vienen después, y ahí se lee.

**Es un complemento, no una corrección.** `Distancia_km` no se toca nunca. En las filas sin distancia
`Distancia_aprox_*` es el dato que falta; en las que tienen distancia del OCR es una segunda lectura. Para el lado
cráter o lejana, la distancia que midió el OCR acierta: en las 192 pasadas OCR VIIRS 375 desde el 2026-06-13 que
también están en la tabla de `latest.php`, el OCR acierta el lado en las 192 (su error de distancia en Puyehue-Cordón
Caulle y Tupungatito existe, pero no cruza el límite). La serie decide 157 de ellas y acierta 155. **Cuando las dos
discrepan de lado, en ese control acertó el OCR.**

| Columna | Qué es |
|---|---|
| `Distancia_aprox_km` | Distancia en km, solo cuando la columna de la noche deja un único marcador sin explicar (`unico`); vacía en los demás |
| `Distancia_aprox_min_km`, `Distancia_aprox_max_km` | Intervalo de lo posible; en `unico`, iguales al valor |
| `Distancia_aprox_metodo` | `unico`; `ambiguo` (varios marcadores posibles, o el único que queda lo reclama también otra fila de la misma noche); `solapado` (todos los marcadores los explican otras pasadas de la noche: la distancia es una de esas); `sin_marcador` (columna vacía: **posible a más de 25 km**, nunca "cerca"); `pendiente` (todavía no hay imagen de 1 a 25 días después; se recalcula sola); `calado_debil` (el eje de tiempo no se pudo calar con confianza); `error_lectura` (la imagen no bajó o no se pudo leer, o la fila trae un volcán o una fecha ilegible; se reintenta en cada corrida); `sin_control` (VIIRS 750 y MODIS: sin control propio, no se lee) |
| `Distancia_aprox_pareos` | Cuántos marcadores de la imagen calzaron con pasadas de la tabla al calar el eje de tiempo |
| `Distancia_aprox_imagen` | `png_path` de la imagen usada, en `mirova-tif-archive` (trazabilidad) |

Cómo se lee (`dist_serie.py`): la `Dist.png` más reciente de 1 a 25 días después de la pasada (archivo de
`mirova-tif-archive`, que guarda las imágenes desde el 2026-05-09); el eje de tiempo se cala con las pasadas de la
tabla (nunca con distancias del OCR), y a la columna de la noche se le descuentan los marcadores que explican las
otras pasadas de la tabla de esa noche. Si la fila trae una distancia del OCR, su columna tiene un marcador a esa
cifra y la eliminación se queda con otro, la fila queda `ambiguo` y no "lejos": con ese patrón la serie se equivocó
de lado en 5 de 9 pasadas de control. Y si dos filas de la misma noche se quedan con el mismo marcador (las vecinas que
solo trae el OCR no se descuentan), ninguna es `unico`: las dos quedan `ambiguo` con el intervalo de su columna (33
filas en el CSV de octubre de 2026).

**Desde cuándo vale:** desde el **2026-04-14** en VIIRS 375 (el archivo de imágenes empieza el 05-09 y el panel
cubre 30 días). Antes, `pendiente`.

**Error esperado, por población** (dos controles con este mismo código sobre muestras de imágenes casi disjuntas:
2.919 pasadas de la tabla VIIRS 375 con VRP > 0, del 2026-04-14 al 2026-10-11; `scripts/control_distancia_aprox.py`,
`scripts/umbral_pareos.py`, `tests/fixtures/dist/control_juntas.csv`):
- Se decide cerca o lejos en el 80 %, con 3,3 % de error (margen de 0,6 km a cada lado del límite del volcán,
  `dist_serie.decidir`).
- En las **ALERTA**: 37 de 1.493 decididas eran cráter y se leyeron lejanas (2,5 %). En el control ninguna ALERTA era
  lejana, así que "lejana leída como cerca" en una ALERTA **no tiene muestra**.
- En las **FALSO_POSITIVO** del primer control: 21 lejanas leídas como cerca, 18 de ellas a más de 25 km (el panel no
  las dibuja).
- Caso `unico`: error mediano 0,07 km, p90 0,31 km (primer control). El riesgo no es la precisión, es saber de qué
  pasada es cada marcador.
- `calado_debil`: menos de `dist_serie.PAREOS_MINIMOS` (5) pareos. **Umbral PROVISIONAL**: con la banda de 4 pareos
  es el menor cuyos calados más débiles yerran no más que el global, pero no es estable. Con banda de 2, 3 u 8 da 1;
  cada muestra por separado da otro número (la del PR, 1; la del verificador, entre 1 y 7), y un bootstrap por imagen
  da 1 en el 43 % de las réplicas y 5 o 6 en el 35 %. Es 5, elegido entre 1 y 7. Afecta 14 filas del CSV de octubre
  de 2026 (las de 4 pareos).

La decisión cerca o lejos **no se escribe** en el CSV (depende del límite de cada volcán): está en
`dist_serie.decidir`. Lo llena `backfill_distancia_aprox.py` en `ocr_workflow.yml`, **después** del commit del OCR
(el OCR nunca depende de él): filas de los últimos 26 días, las nunca calculadas y las con error, con presupuesto de
5 minutos. La primera vez hay que lanzar a mano `distancia_aprox_historia.yml`, que cala las ~430 imágenes (unos 27
minutos) y deja los calados en la caché de Actions sin escribir el repo; con eso la corrida siguiente del OCR escribe
la historia en menos de un minuto. Estudio y verificador: repo VRP-chile,
`experiments/_s151_distancia_ocr/`.

### **Registros por volcán:**
* `registro_[Volcan].csv`: CSV individual por cada volcán (se actualiza automáticamente)

### **Evidencia visual:**
* `imagenes_satelitales/`: Repositorio organizado por volcán y fecha con la evidencia visual de los sensores
* `graficos_tendencia/`: Gráficos de actividad térmica procesados para el Dashboard

### **Logs técnicos:**
* `bitacora_robot.txt`: Registro técnico de cada ciclo de ejecución
* `ocr_logs/`: Logs detallados del sistema OCR con clasificación 3 fases

---

## 🔬 Innovaciones Técnicas (V5.0 - Feb 2026)

### **1. Sistema OCR Ultra-Robusto (V19)**
* **Múltiples estrategias de extracción** evitan pérdida de datos por inconsistencias de Tesseract
* **Detección de grupos separados (clustering)** para eventos superpuestos en misma hora
* **Filtro temporal 24h (V18)** evita procesar eventos antiguos de Latest10NTI
* **ROI Temporal optimizado (V17)** reduce área análisis en 99.4% manteniendo precisión

### **2. Validación Visual 3 Fases (V19)**
* **FASE 1:** Validación por grupo individual de píxeles (NUEVO - precisión máxima)
* **FASE 2:** Validación por estrella verde con filtro de zona (Y>100, X>250)
* **FASE 3:** Detección píxeles negros (fallback para casos ambiguos)

### **3. Prevención de Regresiones (V17+)**
* **GitHub Actions:** Validación automática en cada commit
  * ✅ ROI temporal (coordenadas exactas)
  * ✅ Sistema 3 fases completo
  * ✅ Filtro estrella verde
  * ✅ Filtro fecha 24h
  * ✅ 11 volcanes configurados
* **Script validación local:** `validar_sistema_v17.py`

### **4. Almacenamiento Eficiente**
* **Descarga selectiva de imágenes** solo para eventos probables
* **Auditoría completa** mantiene registro de falsos positivos sin desperdiciar espacio
* **Actualización automática** de registros individuales por volcán

---

## 🛠️ Tecnologías y Autoría

* **Motor:** Python 3.10 (Pandas, Matplotlib, Plotly, BeautifulSoup4, Pytesseract, OpenCV, NumPy)
* **OCR Engine:** Tesseract 4.x/5.x
* **Clustering:** OpenCV cv2.findContours() para detección grupos
* **Infraestructura:** GitHub Actions (Automated Workflows)
* **Validación:** GitHub Actions + Scripts Python locales
* **Arquitectura:** Mendoza Volcanic
* **Asistencia Técnica:** Claude AI (Anthropic)

---

## Atribución y condiciones de uso

**Fuente: MIROVA**, desarrollado y mantenido por el Departamento de Ciencias de la Tierra de la Universidad de Turín (Diego Coppola y colaboradores).
Según [su página de créditos](https://www.mirovaweb.it/NRT/credits.php) («Use of Data», leída el 2026-12-22):

- se puede copiar, compartir y citar **sin fines comerciales y con atribución a MIROVA**;
- alterar, transformar o usar con fines comerciales requiere su permiso explícito.

Este repositorio no otorga ninguna licencia sobre esos datos. Las tablas se leen de sus páginas y, en parte, de sus imágenes con OCR: pueden traer errores de lectura que no son
de MIROVA. Para uso científico, MIROVA pide citar una o más de estas referencias:

* Coppola et al. (2016), *Enhanced volcanic hot-spot detection using MODIS IR data*, [10.1144/SP426.5](https://doi.org/10.1144/SP426.5)
* Coppola et al. (2020), *Thermal Remote Sensing for Global Volcano Monitoring*, [10.3389/feart.2019.00362](https://doi.org/10.3389/feart.2019.00362)
* Massimetti et al. (2020), *Volcanic Hot-Spot Detection Using SENTINEL-2*, [10.3390/rs12050820](https://doi.org/10.3390/rs12050820)
* Campus et al. (2022), *The Transition from MODIS to VIIRS*, [10.3390/s22051713](https://doi.org/10.3390/s22051713)

MIROVA agradece a NASA LANCE por los productos MODIS y VIIRS casi en tiempo real. Si MIROVA prefiere que algo no esté aquí, se retira:
[abrir un issue](https://github.com/MendozaVolcanic/Mirova-v1/issues).

---

## 📊 Estadísticas del Sistema (V5.0)

* **Cobertura:** 11 volcanes activos de Chile (Tupungatito agregado en V17)
* **Frecuencia latest.php:** Cada 5 minutos
* **Frecuencia OCR:** Cada 1 hora
* **Filtro temporal:** Últimas 24 horas (V18)
* **Sensores monitoreados:** MODIS, VIIRS 375m, VIIRS 750m
* **Tasa de recuperación OCR:** ~5-10% de eventos perdidos
* **Precisión de clasificación:** 
  * Alta (V19): Grupo píxeles dentro límite
  * Media (V16): Estrella verde dentro límite
* **ROI Temporal:** 99.4% reducción área análisis (3,162 px² vs 510,000 px²)
* **Validación automática:** 5 checks críticos en cada commit

---

## 📝 Changelog

### **V5.1 (Jun 2026) - Fuente única + OCR espacial + estrella v2**
- ➕ `volcanes.py`: fuente única de verdad de los 11 volcanes (config antes duplicada
  en 6 lugares); el dashboard carga la lista desde `volcanes.js` generado.
- ➕ OCR V28: extracción **espacial por celdas** de Latest10NTI (fecha↔VRP emparejados
  por celda física de la grilla 2×5 → inmune a corrimientos; benchmark 330/330).
- ➕ OCR V29: **geometría medida por imagen** (espinas 25/0 km → km reales, fallback a
  px fijos) + **estrella v2** (verde=anomalía activa→alta; GRIS=detección débil
  sub-umbral 0.02–0.05 MW→media) + lectura del header "Thermal anomaly".
- 🔧 Calibración corregida: Tupungatito 257→243 px (7 km reales); eje 0 km = y295;
  fórmula de distancia FASE 1 (estaba invertida).
- 🔧 Datos: 65 registros huérfanos "Peteroa" migrados a "PlanchonPeteroa".
- 🔧 Clasificación de intensidad unificada a la escala MIROVA/Coppola (antes el OCR
  usaba una escala ad-hoc distinta).
- 🔧 Infraestructura: Python 3.12 + acciones Node 24, deps fijadas + Dependabot,
  deploy a Pages reparado (environment github-pages), `git add` selectivo en bots.
- 📊 Validación empírica completa: 576 imágenes, 9.455 marcadores rojos vs límites
  (0 violaciones), ROI vs línea del "ahora" (576/576). Ver `tasks/AUDITORIA_*.md`.

### **V5.0 (Feb 2026) - Detección Grupos Píxeles**
- ➕ FASE 1 mejorada: Detección grupos separados (clustering)
- ➕ Solución eventos superpuestos (ej: Lastarria 05:42 + 06:06)
- ➕ Asociación inteligente grupo ↔ evento
- ✅ Preserva ROI temporal, 3 fases, filtro estrella, filtro fecha 24h

### **V4.1 (Feb 2026) - Filtro Temporal**
- ➕ Filtro fecha 24h en scraper_ocr.py
- ➕ Evita procesar eventos antiguos de Latest10NTI
- ➕ Sistema prevención regresiones (GitHub Actions + scripts)

### **V4.0 (Ene 2026) - ROI Temporal + Tupungatito**
- ➕ ROI Temporal restaurado (perdido V5-V16)
- ➕ Tupungatito agregado (11 volcanes totales)
- ➕ Sistema 3 fases completo documentado

### **V3.0 (Ene 2026) - Filtro Estrella Verde**
- ➕ Filtro zona estrella verde (Y>100, X>250)
- ➕ Evita confusión con interfaz MIROVA
- ➕ FASE 2 implementada correctamente

---

## 🔐 Funcionalidades Críticas Inmutables

**Estas decisiones están protegidas por validación automática:**

1. ✅ **ROI Temporal:** x: 0.8424-0.8635, y: 0.1817-0.4933
2. ✅ **Sistema 3 Fases:** rojos → estrella (verde/gris) → negros
3. ✅ **Fuente única `volcanes.py`:** 11 volcanes; test de equivalencia golden-master en CI
4. ✅ **Tupungatito 7 km / y=243** (corregido jun 2026)
5. ✅ **Filtro Estrella Verde:** mask_grafico[100:, 250:]
6. ✅ **Filtro Fecha 24h:** VENTANA_HORAS = 24
7. ✅ **import os:** Presente en ocr_utils.py

---

**Versión:** 5.1
**Última actualización:** Junio 2026
**Autor:** Nicolás Mendoza
**Asistente:** Claude (Anthropic)
