"""
SCRAPER_OCR.PY V21 - Integración contexto latest.php
BASE: V20 (FIX KeyError 'nota') + NUEVO contexto latest.php

CAMBIO V31 (2026-10-09): la fila OCR solo se crea si la cabecera "Last Update"
de Dist.png es la pasada de la fila (±TOLERANCIA_CABECERA_S). Si no, la pasada
va a monitoreo_satelital/ocr_rechazos_cabecera.csv con el VRP de su celda, y
las imágenes permanentes se guardan solo si su cabecera es esa pasada.
Ver motivo_rechazo_cabecera() y ocr_utils.leer_last_update().

CAMBIO V31.1 (2026-10-15): si Dist.png es de una pasada POSTERIOR y el VRP de la
celda es mayor que 0, la pasada SÍ entra a registro_vrp_ocr.csv con su VRP, con
tipo propio ALERTA_SIN_GEOMETRIA_OCR, sin distancia (vacía, no 0) y con clase
SIN_GEOMETRIA (Metodo_Validacion
vrp_sin_geometria_propia). El log de rechazos se sigue llenando igual. Ver
fila_vrp_sin_geometria() y backfill_vrp_sin_geometria_v31.py.

CAMBIO V21:
- NUEVO: Llamada a obtener_contexto_latest() después de OCR
- MODIFICADO: Pasar contexto_latest a analizar_puntos_distancia()
- ESTRATEGIA: Usar eventos en latest.php para evitar duplicados
  * Si evento está en latest.php → NO guardar en OCR
  * Si evento NO está en latest.php → Guardar en OCR
  
COMPATIBLE CON: ocr_utils V27

PRESERVA V20:
- FIX KeyError 'nota'
- Filtro 24h
- Orden parámetros correcto
"""

import requests
import os
import pandas as pd
from datetime import datetime, timedelta
import pytz
import time
from ocr_utils import (
    extraer_eventos_latest10nti,
    analizar_puntos_distancia,
    clasificar_confianza,
    verificar_evento_no_existe,
    obtener_contexto_latest,  # =====NUEVO V21=====
    leer_last_update,         # V31: de qué pasada es cada imagen
    cabecera_coincide,
    TOLERANCIA_CABECERA_S,
)

# =========================
# CONFIGURACIÓN
# =========================

# Configuración de volcanes centralizada en volcanes.py (fuente única de verdad)
from volcanes import VOLCANES_CONFIG, clasificacion_mirova, archivo_volcan
from horas_utc import ahora_cl_y_utc, convertir_local_cl, COL_PROCESO_UTC, COL_ULTIMA_UTC
from dist_aprox_columnas import COLUMNAS as COLUMNAS_DIST_APROX, escribir_ocr
from orden_registros import ordenar_registros
from consulta_mirova import CABECERAS, descargar, preparar

# Imagenes de la corrida anterior, para no volver a bajar lo que no cambio (la carpeta la define ocr_workflow.yml).
CACHE_IMAGENES = os.environ.get("MIROVA_CACHE_OCR") or None

SENSORES = ["VIIRS375", "VIIRS", "MODIS"]

# VRP (MW) desde el cual una detección en pasada DIURNA se marca como posible
# artefacto (cirrus / reflexión solar). Ver justificación en el uso, más abajo.
UMBRAL_VRP_DIURNO_SOSPECHOSO = 10.0

CARPETA_PRINCIPAL = "monitoreo_satelital"
CARPETA_TEMP = os.path.join(CARPETA_PRINCIPAL, "ocr_temp")
CARPETA_IMAGENES = os.path.join(CARPETA_PRINCIPAL, "imagenes_satelitales")
CARPETA_LOGS = os.path.join(CARPETA_PRINCIPAL, "ocr_logs")

DB_OCR = os.path.join(CARPETA_PRINCIPAL, "registro_vrp_ocr.csv")
DB_CONSOLIDADO = os.path.join(CARPETA_PRINCIPAL, "registro_vrp_consolidado.csv")

# V31: pasadas que el OCR leyó en Latest10NTI pero NO pasaron a registro_vrp_ocr.csv
# porque Dist.png ya era de otra pasada (o su cabecera no se pudo leer). Se guarda
# el VRP de la celda para no perder el dato de MIROVA, pero aparte: sin distancia
# verificada no es una alerta. Archivo chico, una fila por pasada (sin repetir).
LOG_RECHAZOS_CABECERA = os.path.join(CARPETA_PRINCIPAL, "ocr_rechazos_cabecera.csv")
COLUMNAS_RECHAZOS = [
    "fecha_proceso_utc", "volcan", "sensor", "fecha_pasada_utc", "vrp_mw_celda",
    "zen_deg", "azi_deg", "cabecera_dist_utc", "cabecera_latest_utc", "motivo",
]
# Rechazos de esta corrida (para el resumen final del log del workflow).
RECHAZOS_CABECERA_CORRIDA = []

COLUMNAS_OCR = [
    "timestamp", "Fecha_Satelite_UTC", "Fecha_Captura_Chile",
    "Volcan", "Sensor", "VRP_MW", "Distancia_km", "Tipo_Registro",
    "Clasificacion Mirova", "Ruta Foto", "Fecha_Proceso_GitHub",
    "Ultima_Actualizacion", "Editado",
    "Color_Punto_Dist", "Confianza_Validacion", "Requiere_Verificacion",
    "Metodo_Validacion", "Nota_Validacion", "Version_OCR",
    # V30 — geometria de observacion leida de Latest10NTI (se AGREGAN al final:
    # el CSV lo consume VRP Chile y su frontend parte por split(",") sin comillas,
    # asi que ningun valor puede traer coma, y toda fila lleva todas las columnas).
    'Zenith_Sat_deg', 'Azimut_Sat_deg', 'Nivel_Anomalia_MIROVA', 'Confianza_Geometria',
    # POR QUE (issue #23): Fecha_Proceso_GitHub y Ultima_Actualizacion estan en
    # HORA DE CHILE (America/Santiago), sin desfase, aunque la primera suene a
    # reloj de GitHub (UTC). Sin desfase la hora repetida de abril queda ambigua.
    # Se AGREGAN al final sus versiones en UTC (ISO con Z) del mismo instante; no
    # se renombra nada. La historia la rellena backfill_horas_utc.py.
    COL_PROCESO_UTC, COL_ULTIMA_UTC,
]



# POR QUE (auditoria 2026-10-22, H-O4): Metodo_Validacion dice 'roi_temporal_v26' para casi todas
# las filas y no distingue con que se decidio la clase. Metodo_Clase si: 'estrella_verde_v16',
# 'grupo_pixeles_v29' (precision medida 0,795 de noche y 0,104 de dia contra latest.php) o
# 'vrp_sin_geometria_propia'. Va AL FINAL, despues de Distancia_aprox_*, para no mover ninguna
# columna existente (VRP Chile lee el CSV). Vacia en las filas anteriores a esta columna.
COLUMNAS_CLASE = ['Metodo_Clase']


def guardar_ocr(df_ocr, eventos_nuevos, ruta):
    """Agrega los eventos nuevos y reescribe registro_vrp_ocr.csv, ordenado por timestamp descendente.
    Conserva las columnas Distancia_aprox_* (las llena backfill_distancia_aprox.py, que corre despues en el
    mismo workflow; las filas nuevas van vacias). Sin eso el reindex las borraba en cada corrida con eventos
    nuevos y el backfill tenia que rehacer la historia. escribir_ocr deja los pareos como entero."""
    df = pd.concat([df_ocr, pd.DataFrame(eventos_nuevos)], ignore_index=True)
    # reindex y no [COLUMNAS_OCR]: tolera un CSV anterior a alguna columna.
    df = ordenar_registros(df.reindex(columns=COLUMNAS_OCR + COLUMNAS_DIST_APROX + COLUMNAS_CLASE))
    escribir_ocr(df, ruta)
    return df

# =========================
# DETECCIÓN DE FORMATO ERRÁTICO DE MIROVA (#1)
# =========================
# La calibración del OCR (ROI, geometría, geofencing) asume imágenes 850×600
# (o la variante 850×596). Si MIROVA cambia el tamaño/formato del gráfico, la
# lectura se corrompe. Registramos las dimensiones inesperadas en un log chico
# como alerta temprana — sin guardar imágenes extra.
DIMS_ESPERADAS = {(850, 600), (850, 596)}


def formato_anomalo(w, h):
    """True si las dimensiones de la imagen MIROVA no son las calibradas."""
    return (w, h) not in DIMS_ESPERADAS


def registrar_formato(path, volcan, sensor, tipo):
    """Si la imagen de MIROVA tiene dimensiones inesperadas, lo anota en
    monitoreo_satelital/mirova_formato_log.csv (solo anomalías → se mantiene chico)."""
    try:
        from PIL import Image
        with Image.open(path) as im:
            w, h = im.size
    except Exception:
        return
    if not formato_anomalo(w, h):
        return
    import csv
    ahora = datetime.now(pytz.utc).strftime("%Y-%m-%d %H:%M:%S")
    log = os.path.join(CARPETA_PRINCIPAL, "mirova_formato_log.csv")
    nuevo = not os.path.exists(log)
    try:
        with open(log, "a", newline="", encoding="utf-8") as f:
            wr = csv.writer(f)
            if nuevo:
                wr.writerow(["fecha_utc", "volcan", "sensor", "tipo", "ancho", "alto"])
            wr.writerow([ahora, volcan, sensor, tipo, w, h])
        print(f"  ⚠️ FORMATO INESPERADO de MIROVA: {volcan} {sensor} {tipo} = {w}x{h} "
              f"(esperado 850×600/596) — registrado en mirova_formato_log.csv")
    except OSError as e:
        print(f"  ⚠️ no se pudo registrar formato: {e}")


# =========================
# V31: VERIFICACIÓN DE CABECERA "Last Update"
# =========================
# El fenómeno: MIROVA mantiene una sola imagen viva por volcán y sensor y la
# reemplaza en cada pasada. Latest10NTI trae las 10 últimas pasadas, cada una
# con su fecha y su VRP en su propia celda (ese VRP sí es de esa pasada). Pero
# la distancia y la clase (ALERTA dentro del límite / fuera) salen de Dist.png,
# cuya estrella marca SOLO la pasada de su cabecera. Si el OCR corre después de
# que MIROVA procesó otra pasada, las celdas viejas heredaban la distancia y la
# clase de la pasada nueva, y sus imágenes se guardaban con la hora vieja.
# Medido (VRP Chile, docs/S150_IMAGENES_SNPP.md): 5 de 5 filas OCR de Suomi NPP
# revisadas tenían la imagen y la estrella de la pasada siguiente.

def _fmt_utc(dt):
    return dt.strftime("%Y-%m-%d %H:%M:%S") if dt is not None else ""


def motivo_rechazo_cabecera(dt_pasada, cab_dist, hay_dist=True):
    """
    Devuelve None si Dist.png es de la pasada dt_pasada (la fila se puede crear),
    o un texto corto con el motivo para NO crearla. Sin comas (va a CSV y log).
    Cabecera ilegible o Dist ausente -> se rechaza: lo que no se puede
    comprobar no entra como alerta.
    """
    if not hay_dist:
        return "sin Dist.png: la distancia no se puede verificar"
    if cab_dist is None:
        return "cabecera Last Update de Dist.png ilegible: no se sabe de que pasada es"
    if cabecera_coincide(cab_dist, dt_pasada):
        return None
    if dt_pasada.tzinfo is None:
        dt_pasada = dt_pasada.replace(tzinfo=pytz.utc)
    delta_min = (cab_dist - dt_pasada).total_seconds() / 60.0
    lado = "POSTERIOR" if delta_min > 0 else "ANTERIOR"
    return (f"Dist.png es de otra pasada ({lado}: Last Update {_fmt_utc(cab_dist)} "
            f"vs pasada {_fmt_utc(dt_pasada)} = {delta_min:+.1f} min; "
            f"tolerancia {TOLERANCIA_CABECERA_S} s)")


def registrar_rechazo_cabecera(volcan, sensor, evento, cab_dist, cab_latest, motivo,
                               ruta_log=None):
    """Anota la pasada rechazada en LOG_RECHAZOS_CABECERA, una sola vez por
    (volcan, sensor, pasada): el OCR vuelve a ver la misma celda cada hora
    durante 24 h. Devuelve True si la anotó, False si ya estaba."""
    import csv
    ruta_log = ruta_log or LOG_RECHAZOS_CABECERA
    clave = (volcan, sensor, _fmt_utc(evento['datetime']))
    existentes = set()
    if os.path.exists(ruta_log):
        try:
            with open(ruta_log, newline="", encoding="utf-8") as f:
                for r in csv.DictReader(f):
                    existentes.add((r.get("volcan"), r.get("sensor"), r.get("fecha_pasada_utc")))
        except OSError as e:
            print(f"  ⚠️ no se pudo leer {ruta_log}: {e}")
    if clave in existentes:
        return False
    nuevo = not os.path.exists(ruta_log)
    try:
        with open(ruta_log, "a", newline="", encoding="utf-8") as f:
            wr = csv.writer(f)
            if nuevo:
                wr.writerow(COLUMNAS_RECHAZOS)
            wr.writerow([
                _fmt_utc(datetime.now(pytz.utc)), volcan, sensor, clave[2],
                evento.get('vrp_mw', ''),
                '' if evento.get('zen') is None else evento['zen'],
                '' if evento.get('azi') is None else evento['azi'],
                _fmt_utc(cab_dist), _fmt_utc(cab_latest), motivo,
            ])
        return True
    except OSError as e:
        print(f"  ⚠️ no se pudo escribir {ruta_log}: {e}")
        return False


# =========================
# V31.1: GUARDAR EL VRP AUNQUE LA GEOMETRÍA SEA DE OTRA PASADA
# =========================
# El fenómeno: cuando MIROVA procesa dos pasadas seguidas antes de que corra el
# OCR (o cuando su tabla latest.php se salta una pasada), Dist.png ya muestra la
# pasada POSTERIOR. V31 hizo bien en no copiar esa distancia ni esa clase a la
# pasada vieja, pero también botaba su VRP, que sí es de ella: sale de su propia
# celda en Latest10NTI. Una pasada que la tabla se salta y que no es la última
# nunca tendrá su propia Dist.png, así que con V31 se perdía siempre.
# Caso que lo motivó: Nevados de Chillán 2026-10-15 05:00 UTC, 22,13 MW en
# VIIRS375 y 14 MW en VIIRS750, en erupción, ausente de latest.php y rechazada
# por V31 (Dist.png de las 06:00).
# Regla: la fila se guarda con un tipo PROPIO, ALERTA_SIN_GEOMETRIA_OCR, con el
# VRP de la celda, la distancia VACÍA (0 significaría "en el cráter") y la clase
# SIN_GEOMETRIA. No es ALERTA_TERMICA_OCR porque esa etiqueta dice "dentro del
# radio del volcán", y de esta pasada no se sabe la distancia: puede ser un foco
# lejano (caso Isluga 2026-10-14 05:12, 0,08 MW, cuya pasada de las 05:30 figura
# en la tabla como FALSO_POSITIVO a 9,07 km). La distancia y la clase nunca se
# copian de otra pasada. Solo aplica cuando Dist.png es POSTERIOR: si es
# anterior, ilegible o no existe, no hay razón para creer que la celda de la
# pasada ya está escrita y se sigue rechazando como en V31.
TIPO_SIN_GEOMETRIA = "ALERTA_SIN_GEOMETRIA_OCR"
METODO_SIN_GEOMETRIA = "vrp_sin_geometria_propia"
CLASIFICACION_SIN_GEOMETRIA = "SIN_GEOMETRIA"
VERSION_OCR_SIN_GEOMETRIA = "31.1"
RUTA_FOTO_SIN_GEOMETRIA = "No descargada - la imagen de MIROVA ya era de otra pasada"


def dist_es_posterior(dt_pasada, cab_dist):
    """True si la cabecera de Dist.png es de una pasada POSTERIOR a dt_pasada
    (fuera de la tolerancia de V31). Cabecera ilegible -> False."""
    if cab_dist is None or dt_pasada is None:
        return False
    if dt_pasada.tzinfo is None:
        dt_pasada = dt_pasada.replace(tzinfo=pytz.utc)
    if cabecera_coincide(cab_dist, dt_pasada):
        return False
    return cab_dist > dt_pasada


def fila_vrp_sin_geometria(volcan, sensor, dt_pasada, vrp_mw, cab_dist,
                           zen=None, azi=None, ahora_cl=None, origen="ocr",
                           ahora_utc=None):
    """Fila de registro_vrp_ocr.csv para una pasada cuyo VRP es válido pero cuya
    Dist.png ya era de una pasada posterior. Devuelve None si no corresponde
    (VRP no positivo o Dist.png no posterior). `origen` solo cambia la nota
    ("ocr" en la corrida normal, "backfill" desde ocr_rechazos_cabecera.csv).
    Ningún valor lleva coma: el CSV lo consume VRP Chile partiendo por coma."""
    try:
        vrp = float(vrp_mw)
    except (TypeError, ValueError):
        return None
    if not vrp > 0:
        return None
    if dt_pasada.tzinfo is None:
        dt_pasada = dt_pasada.replace(tzinfo=pytz.utc)
    if not dist_es_posterior(dt_pasada, cab_dist):
        return None
    if ahora_cl is None:
        ahora_cl, ahora_utc = ahora_cl_y_utc(datetime.now(pytz.utc))
    elif ahora_utc is None:
        # Llamada con solo la hora de Chile: se convierte (vacia si es ambigua).
        ahora_utc, _ = convertir_local_cl(ahora_cl)
    delta_min = (cab_dist - dt_pasada).total_seconds() / 60.0
    nota = (f"VRP de la celda de esta pasada en Latest10NTI. SIN geometria propia: "
            f"cuando el OCR corrio Dist.png ya era la pasada de las {_fmt_utc(cab_dist)} UTC "
            f"({delta_min:+.0f} min) y la regla V31 no copia su distancia ni su clase. "
            f"Distancia_km vacia = desconocida (no es 0 = en el crater)")
    if origen == "backfill":
        nota += " | recuperada de ocr_rechazos_cabecera.csv (backfill V31.1)"
    if sensor in ('VIIRS', 'MODIS') and vrp >= 1 and vrp == int(vrp):
        nota += (f" | VRP truncado por MIROVA en {sensor}: real entre "
                 f"{int(vrp)} y {int(vrp) + 1} MW")
    # Mismo criterio de artefacto diurno que las filas con geometría (ver abajo).
    if 12 <= dt_pasada.hour <= 23 and vrp >= UMBRAL_VRP_DIURNO_SOSPECHOSO:
        nota += (f" | CANDIDATO A ARTEFACTO: {vrp:.2f} MW en pasada DIURNA "
                 f"({dt_pasada.hour:02d}h UTC); posible cirrus o reflexion solar")
    return {
        'timestamp': int(dt_pasada.timestamp()),
        'Fecha_Satelite_UTC': dt_pasada.strftime("%Y-%m-%d %H:%M:%S"),
        'Fecha_Captura_Chile': dt_pasada.astimezone(
            pytz.timezone('America/Santiago')).strftime("%Y-%m-%d %H:%M:%S"),
        'Volcan': volcan,
        'Sensor': sensor,
        'VRP_MW': vrp,
        'Distancia_km': '',            # desconocida, NUNCA 0
        'Tipo_Registro': TIPO_SIN_GEOMETRIA,
        'Clasificacion Mirova': CLASIFICACION_SIN_GEOMETRIA,
        'Ruta Foto': RUTA_FOTO_SIN_GEOMETRIA,
        'Fecha_Proceso_GitHub': ahora_cl,
        'Ultima_Actualizacion': ahora_cl,
        'Editado': 'NO',
        'Color_Punto_Dist': 'sin_punto',
        'Confianza_Validacion': 'media',
        'Requiere_Verificacion': True,
        'Metodo_Validacion': METODO_SIN_GEOMETRIA,
        'Metodo_Clase': METODO_SIN_GEOMETRIA,
        'Nota_Validacion': nota,
        'Version_OCR': VERSION_OCR_SIN_GEOMETRIA,
        # La geometría de observación sí es de la celda de esta pasada (V30).
        'Zenith_Sat_deg': '' if zen in (None, '') else str(int(float(zen))),
        'Azimut_Sat_deg': '' if azi in (None, '') else str(int(float(azi))),
        # El banner de MIROVA describe la pasada de la cabecera, no esta.
        'Nivel_Anomalia_MIROVA': '',
        'Confianza_Geometria': ('alta' if zen not in (None, '') and azi not in (None, '')
                                else 'parcial' if zen not in (None, '') or azi not in (None, '')
                                else ''),
        COL_PROCESO_UTC: ahora_utc,
        COL_ULTIMA_UTC: ahora_utc,
    }


# =========================
# FUNCIONES
# =========================

def descargar_imagen_temp(session, url, ruta_destino):
    """Descarga imagen temporal"""
    try:
        return descargar(session, url, ruta_destino, CACHE_IMAGENES)
    except Exception as e:
        print(f"  ⚠️ Descarga temporal falló ({url.split('/')[-1]}): {e}")
    return False


def descargar_imagenes_permanentes(session, volcan_id, sensor, evento, es_verificar):
    """
    Descarga y guarda imágenes permanentes
    Normalización CONSISTENTE: solo espacios → guión bajo (NO guiones)
    """
    conf = VOLCANES_CONFIG[volcan_id]
    nombre_v = conf["nombre"]
    
    # Solo reemplazar espacios, NO guiones
    nombre_v_normalizado = archivo_volcan(nombre_v)  # canónico: espacio Y guión -> _
    id_mirova = conf["id_mirova"]
    
    dt_utc = evento['datetime']
    f_c = dt_utc.strftime("%Y-%m-%d")
    h_a = dt_utc.strftime("%H-%M-%S")
    
    ruta_dia = os.path.join(CARPETA_IMAGENES, nombre_v_normalizado, f_c)
    os.makedirs(ruta_dia, exist_ok=True)
    
    s_url = "VIIRS750" if sensor == "VIIRS" else sensor
    sufijo = "_VERIFICAR" if es_verificar else ""
    
    tipos = ["VRP", "logVRP", "Latest10NTI", "Dist"]
    ruta_relativa = "No descargada"
    
    for t in tipos:
        if t == "Latest10NTI":
            t_url = "Latest10NTI"
            filename = f"{h_a}_{nombre_v_normalizado}_{s_url}_Latest{sufijo}.png"
        else:
            t_url = t
            filename = f"{h_a}_{nombre_v_normalizado}_{s_url}_{t}{sufijo}.png"
        
        url = f"https://www.mirovaweb.it/OUTPUTweb/MIROVA/{s_url}/VOLCANOES/{id_mirova}/{id_mirova}_{s_url}_{t_url}.png"
        path_f = os.path.join(ruta_dia, filename)
        
        if os.path.exists(path_f):
            if t == "VRP":
                ruta_relativa = f"imagenes_satelitales/{nombre_v_normalizado}/{f_c}/{filename}"
            continue
        
        try:
            r = session.get(url, headers=CABECERAS, timeout=25)
            if r.status_code == 200 and len(r.content) > 5000:
                # V31: esta descarga es aparte de la que se analizó, y MIROVA
                # pudo cambiar la imagen entre medio. Se guarda con la hora de la
                # pasada solo si su cabecera es de esa pasada; si no, no se guarda:
                # evidencia con la hora de una pasada y el contenido de otra es peor
                # que no tener evidencia.
                import cv2
                import numpy as np
                img = cv2.imdecode(np.frombuffer(r.content, np.uint8), cv2.IMREAD_COLOR)
                cab = leer_last_update(img)
                if not cabecera_coincide(cab, dt_utc):
                    print(f"  🚫 V31: {t} NO se guarda: cabecera {_fmt_utc(cab) or 'ilegible'} "
                          f"no es la pasada {_fmt_utc(dt_utc)}")
                    time.sleep(0.3)
                    continue
                with open(path_f, 'wb') as f:
                    f.write(r.content)
                if t == "VRP":
                    ruta_relativa = f"imagenes_satelitales/{nombre_v_normalizado}/{f_c}/{filename}"
            time.sleep(0.3)
        except Exception as e:
            print(f"  ⚠️ Descarga permanente falló ({t}): {e}")
            continue
    
    return ruta_relativa


def procesar_volcan_sensor(session, volcan_id, sensor, df_ocr, df_consolidado):
    """Procesa un volcán-sensor específico"""
    conf = VOLCANES_CONFIG[volcan_id]
    nombre_v = conf["nombre"]
    id_mirova = conf["id_mirova"]
    
    print(f"\n🔍 Procesando: {nombre_v} - {sensor}")
    
    # URLs de imágenes
    s_url = "VIIRS750" if sensor == "VIIRS" else sensor
    url_latest = f"https://www.mirovaweb.it/OUTPUTweb/MIROVA/{s_url}/VOLCANOES/{id_mirova}/{id_mirova}_{s_url}_Latest10NTI.png"
    url_dist = f"https://www.mirovaweb.it/OUTPUTweb/MIROVA/{s_url}/VOLCANOES/{id_mirova}/{id_mirova}_{s_url}_Dist.png"
    
    # Descargar temporales
    temp_latest = os.path.join(CARPETA_TEMP, f"{nombre_v}_{sensor}_Latest10NTI.png")
    temp_dist = os.path.join(CARPETA_TEMP, f"{nombre_v}_{sensor}_Dist.png")
    
    if not descargar_imagen_temp(session, url_latest, temp_latest):
        print(f"  ⚠️ No se pudo descargar Latest10NTI")
        return []
    registrar_formato(temp_latest, nombre_v, sensor, "Latest10NTI")  # #1 alerta de formato

    if not descargar_imagen_temp(session, url_dist, temp_dist):
        print(f"  ⚠️ No se pudo descargar Dist.png")
    else:
        registrar_formato(temp_dist, nombre_v, sensor, "Dist")  # #1 alerta de formato

    # V31: de qué pasada es cada imagen descargada. Dist.png decide (de ahí salen la
    # distancia y la clase); Latest10NTI se anota para el log.
    cab_latest = leer_last_update(temp_latest)
    cab_dist = leer_last_update(temp_dist) if os.path.exists(temp_dist) else None
    print(f"  🕒 V31 Last Update: Latest10NTI={_fmt_utc(cab_latest) or 'ilegible'} | "
          f"Dist={_fmt_utc(cab_dist) or ('ilegible' if os.path.exists(temp_dist) else 'sin imagen')}")

    # OCR de Latest10NTI
    eventos = extraer_eventos_latest10nti(temp_latest)
    
    if not eventos:
        print(f"  ℹ️ No se detectaron eventos")
        return []
    
    # ===== NUEVO V18: FILTRO DE FECHA 24H =====
    ahora_utc = datetime.now(pytz.utc)
    limite_tiempo = ahora_utc - timedelta(hours=24)
    
    eventos_validos = []
    eventos_descartados = 0
    
    for evento in eventos:
        dt_utc = evento['datetime']
        if dt_utc >= limite_tiempo:
            eventos_validos.append(evento)
        else:
            eventos_descartados += 1
    
    if eventos_descartados > 0:
        print(f"  ⏭️ Descartados {eventos_descartados} eventos antiguos (>24h)")
    
    if not eventos_validos:
        print(f"  ℹ️ No hay eventos recientes (últimas 24h)")
        return []
    
    print(f"  ✅ Eventos válidos (últimas 24h): {len(eventos_validos)}")
    eventos = eventos_validos
    # ==============================================
    
    # =====NUEVO V21: OBTENER CONTEXTO LATEST.PHP=====
    # Buscar eventos en latest.php cercanos temporalmente (±10 min)
    # Permite identificar duplicados y asociar correctamente grupos
    # ================================================
    print(f"\n📊 OBTENIENDO CONTEXTO LATEST.PHP...")
    contexto_latest = obtener_contexto_latest(
        volcan_nombre=nombre_v,
        sensor=sensor,
        eventos_ocr=eventos,
        df_consolidado=df_consolidado
    )
    
    if contexto_latest['tiene_eventos_latest']:
        print(f"   ✅ Eventos encontrados en latest.php:")
        if contexto_latest['eventos_lejanos']:
            print(f"      Lejanos (>límite): {len(contexto_latest['eventos_lejanos'])}")
            for ev in contexto_latest['eventos_lejanos']:
                print(f"         - {ev['vrp_mw']:.2f} MW @ {ev['distancia_km']:.1f} km")
        if contexto_latest['eventos_cercanos']:
            print(f"      Cercanos (≤límite): {len(contexto_latest['eventos_cercanos'])}")
            for ev in contexto_latest['eventos_cercanos']:
                print(f"         - {ev['vrp_mw']:.2f} MW @ {ev['distancia_km']:.1f} km")
    else:
        print(f"   ℹ️ No hay eventos en latest.php (todos son exclusivos OCR)")
    # ================================================
    
    # =====MODIFICADO V21: Pasar contexto_latest=====
    # analizar_puntos_distancia(PATH, LISTA, NOMBRE, CONTEXTO)
    # El contexto permite identificar duplicados con latest.php
    # ========================================================
    if os.path.exists(temp_dist):
        eventos = analizar_puntos_distancia(
            temp_dist,           # 1° PATH_string
            eventos,             # 2° LISTA_eventos
            nombre_v,            # 3° NOMBRE_string
            contexto_latest      # 4° =====NUEVO V21: contexto_latest=====
        )
    
    # Preparar img_dist_path para FASE 2 (estrella verde)
    img_dist_path = temp_dist if os.path.exists(temp_dist) else None
    
    print(f"\n📋 PROCESANDO {len(eventos)} EVENTOS INDIVIDUALES:")
    
    # Procesar cada evento
    eventos_nuevos = []
    # Hora de Chile (columnas de siempre) y hora UTC (issue #23) del MISMO instante.
    ahora_cl, ahora_utc = ahora_cl_y_utc(datetime.now(pytz.utc))

    for i, evento in enumerate(eventos, 1):
        ts = evento['timestamp']
        vrp_mw = evento['vrp_mw']
        dt_utc = evento['datetime']
        fecha_str = dt_utc.strftime('%d-%b %H:%M')
        
        print(f"\n   {'='*60}")
        print(f"   📌 EVENTO {i}/{len(eventos)}: {fecha_str} | {vrp_mw} MW")
        print(f"   {'='*60}")
        
        # Clasificar confianza (3 parámetros)
        clasificacion = clasificar_confianza(evento, img_dist_path, nombre_v)
        
        print(f"   📊 CLASIFICACIÓN:")
        print(f"      Tipo: {clasificacion['tipo_registro']}")
        print(f"      Confianza: {clasificacion['confianza']}")
        print(f"      Guardar: {clasificacion['guardar']}")
        print(f"      Guardar imágenes: {clasificacion.get('guardar_imagenes', False)}")
        print(f"      Color punto: {evento.get('color_punto', 'sin_punto')}")
        # =====FIX V20: Usar .get() para evitar KeyError si 'nota' no existe=====
        if 'nota' in clasificacion:
            print(f"      Nota: {clasificacion['nota']}")
        # ========================================================================
        
        tipo_cls = clasificacion['tipo_registro']
        if tipo_cls in ('VRP_INVALIDO', 'DUPLICADO_LATEST'):
            print(f"   ❌ SKIP: guardar=False ({tipo_cls})")
            continue

        # Verificar duplicados (V31: antes de la cabecera, para que una pasada que
        # ya tiene fila no se anote como rechazada en las corridas siguientes)
        print(f"\n   🔍 VERIFICANDO DUPLICADOS:")
        print(f"      Buscando: ts={ts}, volcan={nombre_v}, sensor={sensor}")

        es_nuevo = verificar_evento_no_existe(evento, nombre_v, sensor, df_consolidado, df_ocr)

        print(f"      ¿Es nuevo? {es_nuevo}")

        if not es_nuevo:
            print(f"   ⭕ SKIP: Ya existe en CSV (duplicado)")
            continue

        # V31: la distancia y la clase de arriba salen de Dist.png. Solo valen para
        # esta pasada si la cabecera de Dist.png ES esta pasada. Si no, NO se crea
        # la fila: el VRP de la celda es de esta pasada, pero la distancia y la
        # clase serían de otra. El VRP queda anotado aparte en el log de rechazos.
        motivo = motivo_rechazo_cabecera(dt_utc, cab_dist, hay_dist=img_dist_path is not None)
        if motivo:
            print(f"   🚫 SKIP V31: {motivo}")
            print(f"      La clase '{tipo_cls}' y la distancia NO son de esta pasada; "
                  f"el VRP {vrp_mw} MW sí es de su celda en Latest10NTI.")
            if registrar_rechazo_cabecera(nombre_v, sensor, evento, cab_dist, cab_latest, motivo):
                print(f"      📝 Anotado en {LOG_RECHAZOS_CABECERA}")
            else:
                print(f"      📝 Ya estaba anotado en {LOG_RECHAZOS_CABECERA}")
            RECHAZOS_CABECERA_CORRIDA.append((nombre_v, sensor, _fmt_utc(dt_utc), vrp_mw, motivo))
            # V31.1: si Dist.png es POSTERIOR, el VRP de la celda se guarda igual,
            # sin distancia ni clase (ver fila_vrp_sin_geometria).
            fila_sg = fila_vrp_sin_geometria(
                nombre_v, sensor, dt_utc, vrp_mw, cab_dist,
                zen=evento.get('zen'), azi=evento.get('azi'), ahora_cl=ahora_cl,
                ahora_utc=ahora_utc)
            if fila_sg:
                print(f"   💾 V31.1: se guarda el VRP {vrp_mw} MW SIN distancia ni clase "
                      f"({METODO_SIN_GEOMETRIA})")
                eventos_nuevos.append(fila_sg)
            continue

        if not clasificacion['guardar']:
            print(f"   ❌ SKIP: guardar=False ({tipo_cls})")
            continue

        print(f"   ✅ ES NUEVO - Procediendo a guardar")
        
        # Descargar imágenes si es necesario
        guardar_imgs = clasificacion.get('guardar_imagenes', False)
        
        if guardar_imgs:
            print(f"   📥 Descargando imágenes permanentes...")
            es_verificar = clasificacion['requiere_verificacion']
            ruta_foto = descargar_imagenes_permanentes(
                session, volcan_id, sensor, evento, es_verificar
            )
            print(f"      Ruta: {ruta_foto}")
        else:
            ruta_foto = "No descargada - Evento descartado"
            print(f"   💾 Imágenes NO descargadas (FALSO_POSITIVO)")
        
        # Clasificación MIROVA: escala única del sistema (Coppola, en volcanes.py).
        # Antes el OCR usaba una escala ad-hoc distinta a la de scraper.py.
        etiqueta_mirova = clasificacion_mirova(vrp_mw, es_alerta=True)

        # Nota de precisión (verificado 2026-06-12 contra latest.php a ciegas):
        # MIROVA renderiza el VRP TRUNCADO A ENTERO en VIIRS750/MODIS (VIIRS375 lleva
        # 2 decimales). Por eso un "X MW" leído de esos sensores significa X.00–X.99.
        nota_final = clasificacion['nota']
        if sensor in ('VIIRS', 'MODIS') and vrp_mw >= 1 and vrp_mw == int(vrp_mw):
            nota_final += (f" | ⚠️ VRP truncado por MIROVA en {sensor}: "
                           f"real ∈ [{int(vrp_mw)}, {int(vrp_mw)+1}) MW (±1)")

        confianza_final = clasificacion['confianza']
        requiere_ver = clasificacion['requiere_verificacion']

        # Distancia: si el clasificador NO pudo medirla se guardaba 0.0 en silencio,
        # o sea "en el cráter" -> dentro de radio automático (fail-open). Se sigue
        # guardando 0.0 para no cambiar el esquema del CSV, pero queda marcado:
        # "no medida" no es lo mismo que "cero".
        dist_medida = clasificacion.get('distancia_km')
        if dist_medida is None:
            nota_final += (" | ⚠️ distancia NO medida (se registra 0.0 por compatibilidad "
                           "de esquema; el geofence NO pudo verificarse)")
            requiere_ver = True

        # Artefactos diurnos: la pasada satelital confiable para térmico es la
        # NOCTURNA (sin sol). En pasada diurna, cirrus y reflexión solar producen
        # VRP altos espurios que MIROVA grafica en el momento pero después no lista
        # en latest.php -> el sweep de reconciliación no los puede corregir.
        # Umbral calibrado sobre el histórico (ago-2026): las alertas OCR tienen
        # mediana 0.38 y p99 5.51 MW, y NO hay ningún evento nocturno >= 10 MW.
        # Con 10 MW se marcan 5 eventos (0.7%), justo la familia sospechosa
        # (1357, 761, 37, 19, 15 MW). Marcar != descartar: el dato crudo se guarda
        # igual y el dashboard lo pinta ámbar por confianza 'media'.
        if 12 <= dt_utc.hour <= 23 and vrp_mw >= UMBRAL_VRP_DIURNO_SOSPECHOSO:
            nota_final += (f" | ⚠️ CANDIDATO A ARTEFACTO: {vrp_mw:.2f} MW en pasada DIURNA "
                           f"({dt_utc.hour:02d}h UTC). Posible cirrus/reflexión solar; "
                           f"verificar contra la imagen antes de usarlo.")
            requiere_ver = True
            if confianza_final == 'alta':
                confianza_final = 'media'

        # Crear registro
        nuevo_evento = {
            'timestamp': ts,
            'Fecha_Satelite_UTC': dt_utc.strftime("%Y-%m-%d %H:%M:%S"),
            'Fecha_Captura_Chile': dt_utc.replace(tzinfo=pytz.utc).astimezone(
                pytz.timezone('America/Santiago')
            ).strftime("%Y-%m-%d %H:%M:%S"),
            'Volcan': nombre_v,
            'Sensor': sensor,
            'VRP_MW': vrp_mw,
            # Distancia APROX desde el cráter (geometría medida del ROI; ±~0.2-0.3 km).
            # Antes era 0.0 fijo aunque el clasificador ya la calculaba (V29.2).
            'Distancia_km': round(dist_medida, 2) if dist_medida is not None else 0.0,
            'Tipo_Registro': clasificacion['tipo_registro'],
            'Clasificacion Mirova': etiqueta_mirova,
            'Ruta Foto': ruta_foto,
            'Fecha_Proceso_GitHub': ahora_cl,
            'Ultima_Actualizacion': ahora_cl,
            COL_PROCESO_UTC: ahora_utc,
            COL_ULTIMA_UTC: ahora_utc,
            'Editado': 'NO',
            'Color_Punto_Dist': evento.get('color_punto', 'sin_punto'),
            'Confianza_Validacion': confianza_final,
            'Requiere_Verificacion': requiere_ver,
            'Metodo_Validacion': evento.get('metodo', 'desconocido'),
            # Metodo que decidio la clase (estrella o grupo de pixeles): ver COLUMNAS_CLASE.
            'Metodo_Clase': clasificacion.get('Metodo_Deteccion', ''),
            # Geometria de observacion del satelite (V30). Enteros sin simbolo de
            # grado: el simbolo es no-ASCII y no aporta. Vacio si el OCR no pudo
            # leerlo -> nunca "None" ni "nan" (los consumidores leen por nombre y
            # esperan celdas vacias, no literales).
            'Zenith_Sat_deg': '' if evento.get('zen') is None else str(evento['zen']),
            'Azimut_Sat_deg': '' if evento.get('azi') is None else str(evento['azi']),
            # Nivel que declara el BANNER de MIROVA. Distinto de 'Clasificacion
            # Mirova', que la calculamos con la escala de Coppola. Solo se puebla
            # en la adquisicion mas reciente de cada imagen (verificado 20/20: el
            # "Last Update" del banner coincide con esa celda). Guion bajo, sin coma.
            'Nivel_Anomalia_MIROVA': evento.get('nivel_mirova', ''),
            # Trazabilidad de los dos campos de arriba, como Confianza_Validacion
            # lo es del resto: un numero sin procedencia no sirve para auditar.
            'Confianza_Geometria': ('alta' if (evento.get('zen') is not None and
                                               evento.get('azi') is not None)
                                    else 'parcial' if (evento.get('zen') is not None or
                                                       evento.get('azi') is not None)
                                    else ''),
            'Nota_Validacion': nota_final,
            # V31: la fila solo se crea si la cabecera "Last Update" de Dist.png es
            # esta pasada (antes, V30: + geometria ZEN/AZI y nivel del banner MIROVA)
            'Version_OCR': '31.0'
        }
        
        eventos_nuevos.append(nuevo_evento)
        print(f"   ✅ AGREGADO A LISTA DE GUARDADO")
    
    print(f"\n{'='*80}")
    print(f"📊 RESUMEN {nombre_v} - {sensor}:")
    print(f"   Total procesados: {len(eventos)}")
    print(f"   Eventos a guardar: {len(eventos_nuevos)}")
    print(f"{'='*80}")
    
    return eventos_nuevos


def procesar():
    """Proceso principal"""
    os.makedirs(CARPETA_PRINCIPAL, exist_ok=True)
    os.makedirs(CARPETA_TEMP, exist_ok=True)
    os.makedirs(CARPETA_LOGS, exist_ok=True)
    
    print("="*80)
    print("🔬 SCRAPER OCR V21 - INICIO (Contexto latest.php)")
    print("="*80)
    
    session = preparar(requests.Session())
    
    # Cargar CSVs existentes
    df_ocr = pd.read_csv(DB_OCR) if os.path.exists(DB_OCR) else pd.DataFrame(columns=COLUMNAS_OCR)
    df_consolidado = pd.read_csv(DB_CONSOLIDADO) if os.path.exists(DB_CONSOLIDADO) else pd.DataFrame()
    
    print(f"\n📊 CSVs CARGADOS:")
    print(f"   registro_vrp_ocr.csv: {len(df_ocr)} registros")
    print(f"   registro_vrp_consolidado.csv: {len(df_consolidado)} registros")
    
    todos_eventos_nuevos = []
    
    # Procesar cada volcán × sensor
    # Cada corrida parte en otro volcan: si el servidor falla y se corta, no quedan fuera siempre los mismos.
    ids = list(VOLCANES_CONFIG)
    k = int(time.time() // 1800) % len(ids)
    for volcan_id in ids[k:] + ids[:k]:
        for sensor in SENSORES:
            try:
                eventos_nuevos = procesar_volcan_sensor(
                    session, volcan_id, sensor, df_ocr, df_consolidado
                )
                todos_eventos_nuevos.extend(eventos_nuevos)
            except Exception as e:
                print(f"❌ Error en {VOLCANES_CONFIG[volcan_id]['nombre']} {sensor}: {e}")
                import traceback
                traceback.print_exc()
                continue
    
    # Guardar eventos nuevos
    print(f"\n{'='*80}")
    print(f"💾 GUARDANDO EN CSV:")
    print(f"{'='*80}")
    
    if todos_eventos_nuevos:
        print(f"   Eventos a agregar: {len(todos_eventos_nuevos)}")
        
        df_nuevos = pd.DataFrame(todos_eventos_nuevos)
        print(f"   DataFrame creado: {len(df_nuevos)} filas")
        
        df_ocr_final = guardar_ocr(df_ocr, todos_eventos_nuevos, DB_OCR)
        print(f"   CSV final: {len(df_ocr_final)} filas totales")
        print(f"   ✅ Guardado en: {DB_OCR}")
        
        print(f"\n✅ Se agregaron {len(todos_eventos_nuevos)} eventos nuevos")
        
        # Mostrar eventos guardados
        print(f"\n📝 EVENTOS GUARDADOS:")
        for ev in todos_eventos_nuevos:
            print(f"   - {ev['Fecha_Satelite_UTC']} | {ev['Volcan']} | {ev['Sensor']} | {ev['VRP_MW']} MW | {ev['Tipo_Registro']}")
    else:
        print(f"   ℹ️ No hay eventos nuevos para agregar")

    # V31: resumen de pasadas que NO entraron porque Dist.png era de otra pasada
    print(f"\n🚫 V31 - PASADAS NO CREADAS POR CABECERA 'Last Update': {len(RECHAZOS_CABECERA_CORRIDA)}")
    for v, s, f, vrp, motivo in RECHAZOS_CABECERA_CORRIDA:
        print(f"   - {f} | {v} | {s} | {vrp} MW (celda) | {motivo}")
    if RECHAZOS_CABECERA_CORRIDA:
        print(f"   Detalle persistente en {LOG_RECHAZOS_CABECERA}")

    # Limpiar temporales
    import shutil
    if os.path.exists(CARPETA_TEMP):
        shutil.rmtree(CARPETA_TEMP)
        os.makedirs(CARPETA_TEMP)
    
    print(f"\n✅ Proceso completado")
    print("="*80)


if __name__ == "__main__":
    procesar()
