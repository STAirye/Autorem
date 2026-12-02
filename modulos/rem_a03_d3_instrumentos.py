#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# ==========================================================================
# This code was generated with the assistance of Claude Opus 4.8 (Anthropic).
# The human author reviewed, modified, and integrated the code.
#
# Author: Simón Tobar — CESFAM Dr. Luis Ferrada Urzúa (APS, SSMC)
# Copyright (C) 2026 Simón Tobar
# SPDX-License-Identifier: GPL-3.0-or-later
# Version: 2.1.5
#
# This program is free software: you can redistribute it and/or modify it
# under the terms of the GNU General Public License as published by the
# Free Software Foundation, either version 3 of the License, or (at your
# option) any later version.
#
# This program is distributed in the hope that it will be useful, but
# WITHOUT ANY WARRANTY; without even the implied warranty of MERCHANTABILITY
# or FITNESS FOR A PARTICULAR PURPOSE. See the GNU General Public License
# for more details: <https://www.gnu.org/licenses/>.
# ==========================================================================
"""
Instrumentos de monitoreo del PSM (REM A03 sección D.3) — PSC / PSC-Y / GHQ-12.

Procesa el export RAYEN de un formulario de screening (aplicado al ingreso y
egreso del Programa de Salud Mental) y, por cada aplicación, reporta:
  - Instrumento (PSC / PSC-Y / GHQ-12) — DETECTADO por contenido (no por nombre
    de archivo: RAYEN baja todo como 'Formulario_Rayen.xlsx').
  - Momento (Ingreso / Egreso), del campo '1.- Estado'.
  - Puntaje (el que suma RAYEN).
  - Resultado AUTOMÁTICO (columna RESULTADO de RAYEN, tal cual).
  - Resultado CALCULADO (recalcula el puntaje con los cortes REM/DISAM, abajo).
  - Discrepancia (SI el automático != el calculado).
  - Estamento de quien aplicó (solo IRIS: la columna mal rotulada 'INSTRUMENTO').

Dos formatos (perfiles), igual que el A05: IRIS y Administrativo. Se autodetectan.

CORE: 1 fila por aplicación con ambos resultados + estamento (IRIS directo, o
Administrativo vía lookup 'Utilización de Cupos' -> programas/estamentos.py).

REPORTE UNIFICADO (procesar_unificado): junta los 3 instrumentos -> tabla A03·D.3
lista para copiar-pegar al SA_26 (Evaluación ingreso/egreso × Bajo/Medio/Alto ×
banda etaria × sexo, con `rem_utils.grid`) + hoja de DETALLE auditable al final.
Solo INGRESADOS al PSM; 'Sin riesgo' (bajo el corte) va al detalle pero NO al D.3
(no es categoría del REM). Los instrumentos de TAMIZAJE (PSC-17/PHQ-9…) van al
A03·H, hoy fuera de alcance. `procesar(salida=None)` devuelve las filas sin escribir.

Contexto completo: docs/CONTEXTO_REM_A03_D3_INSTRUMENTOS.md
"""

from programas.rem_utils import (
    OPENPYXL_OK, OPENPYXL_ERR, openpyxl,
    ArchivoInvalido,
    norm, solo_entero, buscar_col, num_pregunta,
    encontrar_fila_encabezado, edad_anios,
    grid as _grid, BANDAS_A06, LBL_A06,
    verificar_hoja_unica, exigir_filas_ws, aviso_fuera_de_grid,
)
from programas import formatos
from programas.estamentos import (cargar_estamentos, buscar_estamento,
                                  faltantes, estamentos_conocidos, aplicar_resoluciones)

# +===================================================================+
# |  CORTES (REM SA 2026 = los que pasó DISAM). Reclasifican el puntaje.|
# +===================================================================+
# Resultado para PSC/PSC-Y bajo el corte REM (<33): NO es una de las 3 bandas de
# riesgo del REM, pero es un resultado VÁLIDO y el MÁS común (la mayoría de los
# tamizajes salen negativos). Antes se perdía como None (celda vacía, sin contar,
# sin comparar) -> ahora se etiqueta, se cuenta y se compara. Renómbralo acá si
# DISAM/RAYEN usa otra palabra (ej. "Negativo", "Sin sospecha").
LABEL_SIN_RIESGO = "Sin riesgo"
# Columna Discrepancia cuando RAYEN trae un RESULTADO que no sabemos leer (M9).
NO_COMPARADO = "NO COMPARADO"

def clasificar_psc(p):
    """PSC / PSC-Y (cortes idénticos). <33 = bajo el corte REM -> 'Sin riesgo'
    (resultado válido, no es banda de riesgo). None SOLO si no hay puntaje."""
    if p is None: return None
    if p < 33:  return LABEL_SIN_RIESGO
    if p <= 63: return "Bajo"
    if p <= 69: return "Medio"
    return "Alto"   # >= 70

def clasificar_ghq12(p):
    if p is None: return None
    if 0 <= p <= 4:  return "Bajo"
    if 5 <= p <= 6:  return "Medio"
    if 7 <= p <= 12: return "Alto"
    return None

# -- RESULTADO de RAYEN -> banda canónica ------------------------------
# OJO: RAYEN NO usa un vocabulario único. PSC / PSC-Y dicen 'Bajo/Medio/Alto' (y
# blanco bajo el corte), pero GHQ-12 (Goldberg) usa frases clínicas:
#   'Ausencia de psicopatología'              -> Bajo   (0-4)
#   'Sospecha de psicopatología subumbral'    -> Medio  (5-6)
#   'Indicativos de presencia de psicopatología' -> Alto (7-12)
# Verificado contra exports reales (jul-2026). Sin canonizar, TODO Goldberg saldría
# como discrepancia FALSA (la redacción difiere aunque la banda coincida). Orden =
# keyword más específico primero. Extiende esto si aparece otra redacción.
_MAP_RESULTADO = [
    (["SUBUMBRAL"],                 "Medio"),        # GHQ: sospecha subumbral
    (["AUSENCIA"],                  "Bajo"),         # GHQ: ausencia de psicopatología
    (["INDICATIVOS", "PRESENCIA"],  "Alto"),         # GHQ: indicativos de presencia
    (["ALTO"],                      "Alto"),         # PSC / PSC-Y
    (["MEDIO"],                     "Medio"),
    (["BAJO"],                      "Bajo"),
    (["SIN RIESGO", "NEGATIVO"],    LABEL_SIN_RIESGO),
]

def canon_resultado(v):
    """Lleva el RESULTADO crudo de RAYEN a la banda canónica
    {Sin riesgo, Bajo, Medio, Alto}. None si viene en blanco (PSC/PSC-Y bajo el
    corte) o si la redacción no se reconoce (para no inventar discrepancias)."""
    n = norm(v)
    if not n:
        return None
    for keys, banda in _MAP_RESULTADO:
        if any(k in n for k in keys):
            return banda
    return None

# Registro de instrumentos. `patrones` = substrings (normalizados) para detectar
# el instrumento en el nombre del formulario. Orden de chequeo: PSC-Y antes que
# PSC (porque 'PSC' es substring), luego GHQ, luego PSC.
INSTRUMENTOS = {
    "PSC-Y":  {"nombre": "PSC-Y",  "clasificar": clasificar_psc,   "patrones": ["PSC-Y", "ADOLESCENTES"]},
    "GHQ-12": {"nombre": "GHQ-12", "clasificar": clasificar_ghq12, "patrones": ["GOLDBERG", "GHQ"]},
    # OJO: "PSC para padres" = el MISMO test que "PSC 5 a 9" (mismo instrumento,
    # distinto nombre según la fuente). En RAYEN baja como 'Cuestionario para
    # padres PSC'. NO es un instrumento aparte.
    "PSC":    {"nombre": "PSC",    "clasificar": clasificar_psc,   "patrones": ["PADRES PSC", "CUESTIONARIO PARA PADRES", "PADRES"]},
}
_ORDEN_DETECCION = ["PSC-Y", "GHQ-12", "PSC"]

# El eje IRIS/Admin (firmas, detección, resolución de identidad) vive en
# `programas.formatos`, compartido con A05/estamentos. El export de instrumentos
# es el MISMO formulario RAYEN que el A05, así que usa las firmas estándar.
NOMBRE_HOJA_SALIDA = "A03_D3_Instrumentos"


# -- Detección de instrumento ------------------------------------------
# (El encabezado lo ubica `encontrar_fila_encabezado(ws, formatos.ANCLA[formato])`: los
# dos formatos traen banner arriba y solo cambia el ancla. Había un `_fila_encabezado`
# que elegía entre dos llamadas equivalentes; se fue en la ronda 12.)


def detectar_instrumento(ws, formato, header_idx, headers_norm):
    """Detecta PSC / PSC-Y / GHQ-12 por CONTENIDO (nunca por nombre de archivo):
    en IRIS por la columna 'FORMULARIO'; en Administrativo por el banner
    'Formulario: ...'. Devuelve la clave o None si no se reconoce."""
    texto = ""
    if formato == "iris":
        col = buscar_col(headers_norm, exacto="FORMULARIO")
        if col:
            for r in range(header_idx + 1, ws.max_row + 1):
                v = ws.cell(row=r, column=col).value
                if v not in (None, ""):
                    texto = norm(v); break
    else:
        for r in range(1, header_idx):
            for c in range(1, ws.max_column + 1):
                v = ws.cell(row=r, column=c).value
                if v and "FORMULARIO" in norm(v) and ":" in str(v):
                    texto = norm(v); break
            if texto:
                break
    for key in _ORDEN_DETECCION:
        if any(norm(p) in texto for p in INSTRUMENTOS[key]["patrones"]):
            return key
    return None


# -- Apertura + validación ---------------------------------------------
def abrir_validado(entrada):
    """Carga el workbook y valida que sea un export de instrumentos RAYEN
    (formato reconocido + columnas PUNTAJE y RESULTADO). Devuelve
    (wb, ws, formato, header_idx). Levanta ImportError/ArchivoInvalido."""
    if not OPENPYXL_OK:
        raise ImportError(
            "Falta 'openpyxl'. Instálala con:  pip install openpyxl\n"
            f"(detalle: {OPENPYXL_ERR})")
    verificar_hoja_unica(entrada)   # rechaza exports modificados (datos en >1 hoja)
    wb = openpyxl.load_workbook(entrada)
    ws = wb.active
    formato = formatos.detectar_eje(ws)
    if formato == "desconocido":
        raise ArchivoInvalido(
            "desconocido",
            "No reconozco este archivo como un export RAYEN (ni IRIS ni "
            "Administrativo). Descárgalo de nuevo sin modificarlo.")
    header_idx = encontrar_fila_encabezado(ws, formatos.ANCLA[formato],
                                           formatos.MAX_FILAS_HEADER)
    headers_norm = [norm(ws.cell(row=header_idx, column=c).value)
                    for c in range(1, ws.max_column + 1)]
    if not (buscar_col(headers_norm, tokens=["PUNTAJE"]) and
            buscar_col(headers_norm, tokens=["RESULTADO"])):
        raise ArchivoInvalido(
            "no_instrumento",
            "Este export no parece un formulario de instrumento (PSC/PSC-Y/"
            "Goldberg): no encontré columnas PUNTAJE y RESULTADO.\n"
            "¿Quizás cargaste el formulario de 'Control de Salud Mental'? "
            "Ese va en el módulo de egresos/ingresos.")
    # Fail loud sobre la FUENTE (CLAUDE.md regla 2): sin esto, un export con solo
    # el encabezado deja la tabla D.3 entera en 0, con cara de resultado legitimo.
    exigir_filas_ws(ws, header_idx, "el export del instrumento")
    return wb, ws, formato, header_idx


# -- Núcleo ------------------------------------------------------------
def procesar(entrada, salida=None, instrumento=None, estamentos=None,
             resolver_estamento=None, log=print):
    """Detecta formato + instrumento, arma la hoja de instrumentos y guarda.
    `salida` None = NO escribe (solo devuelve las filas, para el reporte unificado).
    `instrumento` opcional fuerza el instrumento (si None, autodetecta).
    `estamentos` opcional (ruta al reporte 'Utilización de Cupos' o dict ya
    cargado): en Administrativo rellena el estamento por nombre de funcionario.
    `resolver_estamento` opcional: callback (faltantes, opciones) -> {nombre:
    estamento|None} para resolver a mano los que no matchean (None = IGNORAR).
    Devuelve un resumen."""
    wb, ws, formato, header_idx = abrir_validado(entrada)

    headers_norm0 = [norm(ws.cell(row=header_idx, column=c).value)
                     for c in range(1, ws.max_column + 1)]
    detectado = detectar_instrumento(ws, formato, header_idx, headers_norm0)
    if instrumento is None:
        instrumento = detectado
    elif detectado is not None and detectado != instrumento:
        # Los 3 casilleros de la GUI FIJAN el instrumento. Si el contenido dice otro
        # (CLAUDE.md regla 5: detectar por CONTENIDO), los cortes son los de otro test:
        # un PSC-Y en el casillero GHQ-12 cae entero fuera de rango y un GHQ-12 en el
        # del PSC entero bajo 33 -> la D.3 en 0 con "N aplicaciones" en el resumen.
        raise ArchivoInvalido(
            "instrumento_cruzado",
            f"Cargaste este export en el casillero de {INSTRUMENTOS[instrumento]['nombre']}, "
            f"pero por su contenido es un {INSTRUMENTOS[detectado]['nombre']}.\n\n"
            "Los cortes de cada cuestionario son distintos: la tabla A03·D.3 saldría mal. "
            "Muévelo a su casillero.")
    if instrumento not in INSTRUMENTOS:
        raise ArchivoInvalido(
            "instrumento_desconocido",
            "No pude detectar qué instrumento es (PSC / PSC-Y / GHQ-12). "
            "Especifícalo a mano al procesar.")
    inst = INSTRUMENTOS[instrumento]
    clasificar = inst["clasificar"]
    log(f"[corte] formato={formato} | encabezado fila {header_idx} | instrumento={inst['nombre']}")

    ncols = ws.max_column
    headers = [ws.cell(row=header_idx, column=c).value for c in range(1, ncols + 1)]
    hn = [norm(h) for h in headers]

    rut_col, edad_col, sexo_col = formatos.resolver_identidad(hn)
    punt_col  = buscar_col(hn, tokens=["PUNTAJE"])
    resu_col  = buscar_col(hn, tokens=["RESULTADO"])
    func_col  = buscar_col(hn, exacto="FUNCIONARIO")
    estam_col = buscar_col(hn, exacto="INSTRUMENTO")   # mal rotulada = estamento (solo IRIS)
    momento_col = next((i + 1 for i, h in enumerate(headers)
                        if num_pregunta(h) == 1 and norm(h).endswith("ESTADO")), None)
    log(f"[cols] RUT=col{rut_col} Edad=col{edad_col} Sexo=col{sexo_col} "
        f"Puntaje=col{punt_col} Resultado=col{resu_col} Momento=col{momento_col} "
        f"Estamento=col{estam_col}")
    avisos = []   # degradaciones de ESTA corrida -> hoja LEEME (programas/cobertura.py)
    tabla_estam = None
    if estamentos is not None:
        tabla_estam = (estamentos if isinstance(estamentos, dict)
                       else cargar_estamentos(estamentos, log=log)[0])
    if formato != "iris" and not estam_col and tabla_estam is None:
        log("[estamento] AUSENTE en Administrativo y sin tabla de estamentos -> "
            "columna vacía. (Carga el reporte 'Utilización de Cupos' para rellenarlo.)")
        avisos.append(("Estamento (detalle)", "VACIA",
                        "formato Administrativo sin tabla de estamentos (ni cargada ni "
                        "guardada de un mes anterior)",
                        "Cargar el reporte 'Utilizacion de Cupos' una vez: queda guardado"))

    filas = []
    n_desde_rayen = 0     # sin puntaje: el nivel del D.3 sale del RESULTADO de RAYEN
    no_reconocidos = {}   # RESULTADO de RAYEN con redacción no mapeada
    fuera_rango = []      # puntaje presente que no cae en ninguna banda del corte (p.ej. GHQ-12 >12)
    for r in range(header_idx + 1, ws.max_row + 1):
        fila = [ws.cell(row=r, column=c).value for c in range(1, ncols + 1)]
        puntaje = solo_entero(fila[punt_col - 1]) if punt_col else None
        resu_rayen = fila[resu_col - 1] if resu_col else None
        # fila vacía / sin aplicación -> saltar
        if puntaje is None and (resu_rayen in (None, "")):
            continue
        rut  = fila[rut_col - 1]  if rut_col  else ""
        edad = edad_anios(fila[edad_col - 1]) if edad_col else None
        sexo = fila[sexo_col - 1] if sexo_col else ""
        momento = fila[momento_col - 1] if momento_col else ""
        funcionario = fila[func_col - 1] if func_col else ""
        estamento = fila[estam_col - 1] if estam_col else ""  # IRIS: en col; Admin: se rellena abajo
        resu_disam = clasificar(puntaje)
        if puntaje is not None and resu_disam is None:   # puntaje presente FUERA de las bandas del corte
            fuera_rango.append(puntaje)
        banda_rayen = canon_resultado(resu_rayen)   # canoniza la redacción de RAYEN
        # Nivel que va al D.3: el calculado (DISAM) manda. SIN puntaje no hay nada que
        # calcular, pero si RAYEN trae su resultado se usa ESE (y se avisa): antes la
        # fila quedaba en el detalle y en el total de "aplicaciones", y fuera del D.3
        # en silencio.
        nivel_d3 = resu_disam
        if nivel_d3 is None and puntaje is None and banda_rayen is not None:
            nivel_d3 = banda_rayen
            n_desde_rayen += 1
        if resu_rayen not in (None, "") and banda_rayen is None:
            k = str(resu_rayen)
            no_reconocidos[k] = no_reconocidos.get(k, 0) + 1
        # Discrepancia = las BANDAS difieren (no la redacción). Solo si ambas existen.
        disc = ""
        if banda_rayen is not None and resu_disam is not None:
            disc = "SI" if banda_rayen != resu_disam else ""
        elif resu_rayen not in (None, "") and banda_rayen is None and resu_disam is not None:
            # RAYEN dijo algo que no sabemos leer: "" diria «concuerdan» sin haber
            # comparado nada (auditoria 2026-12-01, M9).
            disc = NO_COMPARADO
        filas.append({
            "rut": rut, "edad": edad, "sexo": sexo, "instrumento": inst["nombre"],
            "momento": momento, "puntaje": puntaje,
            "resu_rayen": resu_rayen if resu_rayen is not None else "",
            "banda_rayen": banda_rayen if banda_rayen is not None else "",
            "resu_disam": resu_disam if resu_disam is not None else "",
            "nivel_d3": nivel_d3 if nivel_d3 is not None else "",
            "disc": disc, "estamento": estamento, "funcionario": funcionario,
            "fila": r,
        })

    # -- Momento (Ingreso/Egreso): el D.3 solo tiene esas dos filas --
    # Una aplicacion sin momento reconocible NO entra al D.3. Si es TODA la planilla
    # (columna '1.- ESTADO' ausente, en blanco o con otro vocabulario), la tabla salia
    # entera en 0 mientras el resumen decia "N aplicaciones": fail loud.
    momentos_d3 = {m for _, m in _D3_MOMENTOS}
    sin_momento = sum(1 for e in filas if norm(e["momento"]) not in momentos_d3)
    if filas and sin_momento == len(filas):
        vistos = sorted({str(e["momento"]) for e in filas})[:5]
        raise ArchivoInvalido(
            "sin_columnas" if momento_col is None else "sin_datos",
            f"El export de {inst['nombre']} trae {len(filas)} aplicacion(es), pero "
            + ("no encuentro la columna del momento ('1.- ESTADO')"
               if momento_col is None else
               f"ninguna dice Ingreso o Egreso en '1.- ESTADO' (valores: "
               f"{', '.join(repr(v) for v in vistos)})")
            + ".\n\nLa tabla A03·D.3 solo tiene filas de Ingreso y Egreso: saldría "
            "entera en 0. Revisa que sea el export correcto, SIN modificar.")
    if sin_momento:
        log(f"[aviso] {sin_momento} aplicacion(es) sin momento Ingreso/Egreso -> NO van "
            "al D.3 (sí al detalle).")
        avisos.append(("Tabla D.3", "SUBCONTADO",
                       f"{sin_momento} aplicacion(es) de {inst['nombre']} sin momento "
                       "Ingreso/Egreso en '1.- ESTADO': quedan fuera del D.3",
                       "Revisar el momento de esas aplicaciones en RAYEN"))
    if filas and len(fuera_rango) == len(filas):
        # TODAS con puntaje fuera de las bandas: la D.3 de este instrumento entera en 0.
        raise ArchivoInvalido(
            "sin_datos",
            f"Las {len(filas)} aplicacion(es) de {inst['nombre']} traen un puntaje FUERA "
            f"del rango de sus cortes (valores: {sorted(set(fuera_rango))[:8]}): ninguna "
            "entra a la tabla A03·D.3.\n\n¿Es el export de este cuestionario, o cambió el "
            "puntaje (p.ej. GHQ-12 en Likert 0-36)? Revisa el archivo.")
    if fuera_rango:
        avisos.append(("Tabla D.3", "SUBCONTADO",
                       f"{len(fuera_rango)} aplicacion(es) de {inst['nombre']} con puntaje "
                       f"fuera del rango del corte ({sorted(set(fuera_rango))[:8]}): quedan "
                       "fuera del D.3",
                       "Revisar el puntaje de esas aplicaciones en RAYEN"))
    if no_reconocidos:
        # Hasta 2.1.1 esto iba SOLO al log (que no persiste): la discrepancia RAYEN vs
        # DISAM -- el valor del modulo -- se saltaba sin rastro en el .xlsx (M9).
        avisos.append(("Detalle D.3 (Discrepancia)", "REVISAR",
                       f"{sum(no_reconocidos.values())} aplicacion(es) de {inst['nombre']} con "
                       "un RESULTADO de RAYEN de redaccion no reconocida: NO se compararon con "
                       f"el calculo DISAM (Discrepancia = {NO_COMPARADO}). Redacciones: "
                       + "; ".join(f"{k} ({v})" for k, v in no_reconocidos.items()),
                       "Avisar al dev para agregarla a _MAP_RESULTADO"))
    if n_desde_rayen:
        log(f"[aviso] {n_desde_rayen} aplicacion(es) SIN puntaje: su nivel en el D.3 es el "
            "RESULTADO de RAYEN (no se pudo recalcular).")
        avisos.append(("Tabla D.3", "REVISAR",
                       f"{n_desde_rayen} aplicacion(es) de {inst['nombre']} sin puntaje: el "
                       "nivel del D.3 sale del resultado de RAYEN, no del recalculo",
                       "Revisar el puntaje de esas aplicaciones en RAYEN"))

    # -- Estamento (Administrativo): rellenar por nombre desde el lookup --
    # Failsafe: los funcionarios sin match se resuelven a mano (o se IGNORAN, p.ej.
    # externos que prestan servicios transitorios) vía el callback resolver_estamento.
    n_estam = 0
    sin_estam = []
    if tabla_estam is not None:
        pend = [e["funcionario"] for e in filas if not e["estamento"] and e["funcionario"]]
        falt = faltantes(pend, tabla_estam)
        if falt:
            log(f"[estamento] sin match en la tabla: {len(falt)} "
                f"({', '.join(falt[:5])}{'…' if len(falt) > 5 else ''})")
            if resolver_estamento is not None:
                resol = resolver_estamento(falt, estamentos_conocidos(tabla_estam)) or {}
                if resol:
                    aplicar_resoluciones(tabla_estam, resol)
                    n_ig = sum(1 for v in resol.values() if not v)
                    log(f"[estamento] resueltos a mano: {sum(1 for v in resol.values() if v)}"
                        + (f" | ignorados: {n_ig}" if n_ig else ""))
        for e in filas:
            if not e["estamento"] and e["funcionario"]:
                v = buscar_estamento(e["funcionario"], tabla_estam)
                if v:
                    e["estamento"] = v; n_estam += 1
        sin_estam = sorted({e["funcionario"] for e in filas
                            if e["funcionario"] and not e["estamento"]})
        log(f"[estamento] rellenados: {n_estam}"
            + (f" | quedan sin estamento: {len(sin_estam)}" if sin_estam else ""))

    orden_mom = {"INGRESO": 0, "EGRESO": 1}
    filas.sort(key=lambda e: (orden_mom.get(norm(e["momento"]), 9),
                              str(e["resu_disam"]), str(e["rut"])))

    # -- hoja de salida (solo si hay `salida`; el reporte unificado no escribe acá) --
    if salida is not None:
        if NOMBRE_HOJA_SALIDA in wb.sheetnames:
            del wb[NOMBRE_HOJA_SALIDA]
        ws2 = wb.create_sheet(NOMBRE_HOJA_SALIDA)
        cols = ["RUT", "Edad", "Sexo", "Instrumento", "Momento", "Puntaje",
                "Resultado_RAYEN", "Banda_RAYEN", "Resultado_DISAM", "Discrepancia",
                "Estamento", "Funcionario", "Fila_Origen"]
        ws2.append(cols)
        for e in filas:
            ws2.append([e["rut"], e["edad"], e["sexo"], e["instrumento"], e["momento"],
                        e["puntaje"], e["resu_rayen"], e["banda_rayen"], e["resu_disam"],
                        e["disc"], e["estamento"], e["funcionario"], e["fila"]])
        from openpyxl.styles import Font
        for cell in ws2[1]:
            cell.font = Font(bold=True)
        ws2.freeze_panes = "A2"
        if ws2.max_row >= 1:
            ws2.auto_filter.ref = ws2.dimensions
        from openpyxl.utils import get_column_letter
        anchos = [13, 6, 8, 12, 10, 8, 30, 12, 16, 12, 22, 22, 11]
        for i, w in enumerate(anchos, 1):
            ws2.column_dimensions[get_column_letter(i)].width = w
        wb.save(salida)
        log(f"[ok] guardado: {salida}  (hoja '{NOMBRE_HOJA_SALIDA}')")

    n_disc = sum(1 for e in filas if e["disc"] == "SI")
    por_momento = {}
    por_resultado = {}
    for e in filas:
        k = str(e["momento"]) or "(sin momento)"
        por_momento[k] = por_momento.get(k, 0) + 1
        rk = str(e["resu_disam"]) or "(sin puntaje)"
        por_resultado[rk] = por_resultado.get(rk, 0) + 1
    log(f"[resumen] aplicaciones: {len(filas)} | discrepancias RAYEN vs DISAM: {n_disc}")
    for k, v in por_momento.items():
        log(f"          {k}: {v}")
    log("          resultado DISAM -> " +
        " · ".join(f"{k}: {v}" for k, v in por_resultado.items()))
    if no_reconocidos:
        log("[aviso] RESULTADO de RAYEN con redacción NO reconocida (no se comparó "
            "con DISAM; agrégala a _MAP_RESULTADO): "
            + " · ".join(f"{k!r}: {v}" for k, v in no_reconocidos.items()))
    if fuera_rango:
        log(f"[aviso] {len(fuera_rango)} puntaje(s) FUERA del rango del corte "
            f"({inst['nombre']}) -> sin banda, NO tributan al D.3. Valores: "
            f"{sorted(set(fuera_rango))}. ¿El instrumento cambió de scoring (p.ej. "
            "GHQ-12 en Likert 0–36 en vez del binario 0–12)? Revisar el export.")

    return {
        "salida": (str(salida) if salida is not None else None),
        "instrumento": inst["nombre"], "formato": formato,
        "total": len(filas), "discrepancias": n_disc, "por_momento": por_momento,
        "por_resultado": por_resultado, "hoja": NOMBRE_HOJA_SALIDA,
        "estam_rellenados": n_estam, "estam_faltan": len(sin_estam),
        "filas": filas, "avisos": avisos,
    }


# +===================================================================+
# |  REPORTE UNIFICADO A03·D.3 (tabla copy-paste al SA_26, pestaña A03)|
# +===================================================================+
# El D.3 registra el resultado del MONITOREO al ingreso/egreso del PSM (solo personas
# INGRESADAS; los instrumentos de TAMIZAJE van al A03·H, hoy fuera de alcance). Los 3
# instrumentos colapsan en UNA tabla: 6 filas (ingreso/egreso × Bajo/Medio/Alto) ×
# [Total(Ambos·H·M) + bandas etarias × sexo]. 'Sin riesgo' (bajo el corte REM, la
# mayoría) NO va al D.3: no es categoría válida del REM (ver clasificar_psc).
_D3_MOMENTOS = [("Evaluación al ingreso", "INGRESO"), ("Evaluación al egreso", "EGRESO")]
_D3_NIVELES = ["Bajo", "Medio", "Alto"]


def _tabla_d3(det):
    """DataFrame de aplicaciones (`det`, cols instrumento/momento/nivel_d3/edad/sexo)
    -> tabla A03·D.3 en el ORDEN del template SA_26. `nivel_d3` = el nivel calculado
    (DISAM), o el de RAYEN si la aplicacion no trae puntaje (ver `procesar`)."""
    import pandas as pd
    d = det.copy()
    d["mom_n"] = d["momento"].map(norm)
    d["edad"] = pd.to_numeric(d["edad"], errors="coerce")
    nivel = d["nivel_d3"] if "nivel_d3" in d.columns else d["resu_disam"]
    filas = []
    for lbl_mom, mom in _D3_MOMENTOS:
        for niv in _D3_NIVELES:
            sub = d[(d["mom_n"] == mom) & (nivel == niv)]
            filas.append({"Evaluación": lbl_mom, "Resultado": niv,
                          **_grid(sub, BANDAS_A06, LBL_A06)})
    return pd.DataFrame(filas)


def _escribir_unificado(det, tabla, salida, avisos=(), contexto=None):
    """Escribe la tabla D.3 (copy-paste) + SIEMPRE el detalle auditable al FINAL (una
    fila por aplicación, con RUT/puntaje/estamento/funcionario para auditorías)."""
    import pandas as pd
    from programas import cobertura
    # orden y rótulos del detalle (igual que la hoja del modo single-file)
    ren = [("instrumento", "Instrumento"), ("momento", "Momento"),
           ("resu_disam", "Resultado_DISAM"), ("nivel_d3", "Nivel_D3"),
           ("banda_rayen", "Banda_RAYEN"),
           ("resu_rayen", "Resultado_RAYEN"), ("disc", "Discrepancia"),
           ("edad", "Edad"), ("sexo", "Sexo"), ("rut", "RUT"), ("puntaje", "Puntaje"),
           ("estamento", "Estamento"), ("funcionario", "Funcionario"), ("fila", "Fila_Origen")]
    cols = [(k, v) for k, v in ren if k in det.columns]
    det2 = det[[k for k, _ in cols]].rename(columns=dict(cols))
    orden = {"INGRESO": 0, "EGRESO": 1}
    det2 = det2.assign(_o=det["momento"].map(lambda x: orden.get(norm(x), 9))) \
               .sort_values(["_o", "Resultado_DISAM", "Instrumento"]).drop(columns="_o")
    with pd.ExcelWriter(salida, engine="openpyxl") as xw:
        cobertura.escribir_hoja(xw.book, "a03_d3_instrumentos", contexto, avisos=avisos)
        tabla.to_excel(xw, index=False, sheet_name="A03_D3")
        det2.to_excel(xw, index=False, sheet_name="A03_D3_Detalle")   # auditable, al final
    return str(salida)


def procesar_unificado(por_instrumento, salida, estamentos=None,
                       resolver_estamento=None, log=print):
    """Reporte A03·D.3 UNIFICADO de los 3 instrumentos de monitoreo. `por_instrumento`
    = dict {instrumento: ruta} (carga los que existan, >=1; el slot fija el instrumento,
    sin autodetección). Junta las aplicaciones, arma DETALLE + tabla D.3, y escribe UN
    .xlsx. Devuelve resumen con `.attrs`-free tabla para el mensaje final."""
    import pandas as pd
    from pathlib import Path
    todas, resumen, avisos, vistos = [], {}, [], set()
    for inst, ruta in por_instrumento.items():
        if not ruta:
            continue
        res = procesar(ruta, salida=None, instrumento=inst, estamentos=estamentos,
                       resolver_estamento=resolver_estamento, log=log)
        todas.extend(res["filas"])
        resumen[res["instrumento"]] = res["total"]
        for a in res.get("avisos", ()):
            if a not in vistos:
                vistos.add(a); avisos.append(a)
    if not todas:
        raise ArchivoInvalido("sin_datos", "No hay aplicaciones en los archivos cargados.")
    det = pd.DataFrame(todas)
    tabla = _tabla_d3(det)
    # Solo las que VAN al D.3 (momento Ingreso/Egreso + nivel Bajo/Medio/Alto): un
    # 'Sin riesgo' sin sexo no descuadra ninguna fila de la tabla.
    en_d3 = det["momento"].map(norm).isin({m for _, m in _D3_MOMENTOS}) & \
        det["nivel_d3"].isin(_D3_NIVELES)
    _av = aviso_fuera_de_grid(det[en_d3], BANDAS_A06, "Tabla D.3 (columnas por sexo / edad)",
                              log=log)
    if _av:
        avisos.append(_av)
    contexto = {"archivos": [Path(r).name for r in por_instrumento.values() if r]}
    _escribir_unificado(det, tabla, salida, avisos=avisos, contexto=contexto)
    log(f"[a03] D.3 unificado: {len(todas)} aplicaciones de {len(resumen)} instrumento(s) "
        f"-> {salida}")
    return {"salida": str(salida), "total": len(todas), "por_instrumento": resumen,
            "tabla": tabla, "avisos": avisos}


# -- Descriptor para el registro de tareas (lo consume autorem.py) --
# OJO: es un REPORTE distinto al 'Control de Salud Mental' (otros perfiles y
# autodetección propia). La GUI ahora usa `procesar_unificado` (3 slots -> tabla D.3).
TAREA = {
    "id": "a03_d3_instrumentos",
    "nombre": "A03 D.3 · Instrumentos (PSC/PSC-Y/GHQ-12)",
    "correr": procesar,                  # (entrada, salida, instrumento=None, log) -> resumen
    "hoja": NOMBRE_HOJA_SALIDA,
}
