#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# ==========================================================================
# This code was generated with the assistance of Claude Opus 4.8 (Anthropic).
# The human author reviewed, modified, and integrated the code.
#
# Author: Simón Tobar — CESFAM Dr. Luis Ferrada Urzúa (APS, SSMC)
# Copyright (C) 2026 Simón Tobar
# SPDX-License-Identifier: GPL-3.0-or-later
# Version: 2.1.3
#
# This program is free software: you can redistribute it and/or modify it
# under the terms of the GNU General Public License as published by the
# Free Software Foundation, either version 3 of the License, or (at your
# option) any later version. Distributed WITHOUT ANY WARRANTY. See the GNU
# General Public License for more details: <https://www.gnu.org/licenses/>.
# ==========================================================================
"""
REM Salud Mental — TRABAJO PERDIDO ("saco roto").

Reporte de auditoría (no tributa a ninguna casilla del REM). Detecta atenciones del
ADA cuya ACTIVIDAD parece de Salud Mental (contiene 'mental' o 'demencia', heurístico
—RAYEN agrega actividades nuevas seguido, no hay lista fija—) pero que NO tributan a
las casillas SM que el exe reporta (A04·A06·19A·A26·A27·A32). Objetivo: disminuir el
trabajo a "saco roto" mostrando QUÉ actividades mal elegidas se registran y QUÉ
FUNCIONARIOS (nombre y apellido, columna 'PROFESIONAL ATENCION') las registran, para
corregirlos.

CLASIFICACIÓN (autoridad = Maestro de Actividades; ver rem_utils.cargar_maestro):
  - Actividad SM-ish EN el Maestro -> tributa sii su NUM REM en {A04,A06,19A,A26,A27,A32}.
    Si su NUM REM es otro (REM-Gestion, A03 screening, A28, B17…) -> PERDIDA (se muestra
    el NUM REM para que el referente vea por qué y refine).
  - Actividad SM-ish que NO está en el Maestro (RAYEN la agregó después) -> heurística
    de respaldo: tributa sii matchea los patrones de rem_sm_actividades.mask_tributa_ada.
  - Sin Maestro cargado -> todo por heurística (menos preciso).
  Se clasifica cada ACTIVIDAD de la atención, y la atención tributa si alguna tributa.

QUÉ NO ES TRABAJO PERDIDO SM (EXCLUIR_SMISH) — sep-2026
-------------------------------------------------------
La red `_SMISH` es un substring sobre la ACTIVIDAD, y eso captura actividades donde la
palabra gatillo aparece como **descriptor de la persona atendida**, no como materia de
la atención. Esas NO son Salud Mental y no pertenecen a este reporte — ni como perdidas
ni como tributadas: **salen del universo**.

Caso vigente: las 24 VDI del **PADDS** (Programa de Atención Domiciliaria a Personas
con Dependencia Severa):

    Visita domiciliaria integral a personas con PADDS - Familia con integrante con
    dependencia severa {con diagnóstico de demencia | con etapa terminal (excluye
    estadíos avanzados de demencia) | sin diagnóstico de demencia ...} -
    {Elaboración | 1ª/2ª/3ª+ visita anual - Evaluación y actualización}
    plan de cuidados a cuidador

Por qué se excluyen, en orden de peso:

  1. **No son atención de SM.** La visita es al *cuidador* de una persona con
     dependencia severa, en el marco del PADDS. La demencia es el criterio que parte
     la VDI en subtipos (y una variante dice literalmente «SIN diagnóstico de
     demencia», que el substring captura igual). El sujeto del trabajo es la
     dependencia, no el trastorno mental.
  2. **Están bien registradas.** Tributan correctamente a REM-A26·A1. No hay nada que
     corregirle a nadie — que es todo el propósito de este reporte.
  3. **Hoy contaminan las dos rutas, en direcciones opuestas.** Con Maestro caían en
     `TRIBUTA_SM_REM` por su NUM REM (REM-A26, sin sección) -> se daban por tributadas
     a SM, que es un falso negativo silencioso. Sin Maestro, `mask_tributa_ada` no las
     matchea -> aparecían como PERDIDAS, un falso positivo. Por eso la exclusión vive
     al nivel SM-ish y no en `TRIBUTA_SM_REM`: es el único punto que arregla ambas
     rutas de una vez, y el único que funciona sin Maestro cargado.

El corte es limpio en el Maestro: dentro de la red SM-ish, REM-A26 se parte en
**sección A = VDI de Salud Mental** (9 actividades, las que sí tributan acá) y
**sección A1 = las 24 del PADDS**, sin solapamiento.

DÓNDE DEBERÍAN IR (parking lot, no descarte)
--------------------------------------------
Esto es una decisión de RUTEO, no un borrado: el trabajo existe y alguien debería
tabularlo — simplemente no es este módulo. Su lugar natural es un futuro módulo
**`rem_a26_domiciliaria`** (o el programa «Dependencia/Domiciliaria» de la matriz de
§9 del CLAUDE.md), que cubriría A26·A1 completo: VDI PADDS por subtipo (con demencia /
etapa terminal / sin demencia) × (elaboración | 1ª/2ª/3ª+ evaluación), más las
`Elaboración plan cuidado integral a persona con dependencia severa` y
`Evaluación y actualización plan de cuidados a cuidador` de la misma sección.
Ese módulo YA tiene la mitad del camino hecho: la página «Dependencia» del PowerBI y
`programas/poblacion.py` (tabla Ferrada, transversal) son su base.

Cuando exista, la lista de abajo es su punto de entrada: lo que acá se excluye por no
ser SM es exactamente lo que allá se cuenta. Mientras tanto, la exclusión **se loguea
con su conteo en cada corrida** (fail loud, §CLAUDE.md): sale del reporte, pero nunca
en silencio.

Desde 2.1.0 el motor es GENÉRICO (`programas/trabajo_perdido.py`) y este archivo es solo
la CONFIG de Salud Mental (`CONFIG`) + sus auditorías por atención. Recicla el módulo de
actividades (mismo ADA): `cargar_atenciones` y la heurística `mask_tributa_ada`.

Salida `escribir()`: TP_Resumen + Por_Actividad (qué strings son basura, con su NUM
REM) + Por_Funcionario (a quién avisar) + TP_Detalle (auditable). Más dos auditorías
POR ATENCIÓN de atenciones que SÍ tributan pero quedaron a medias (`auditar_atenciones`):
Ctrl_sin_Formulario (Control SM sin formulario «Control de Salud Mental»; solo IRIS) y
Sin_Consejeria (Control/Consulta/VDI SM sin consejería SM A19a en la misma atención).
"""

import pandas as pd

from programas.rem_utils import (norm, contiene_todos, contiene_alguno, por_actividad,
                                 clave_atencion, mes_anterior)
from programas import trabajo_perdido as motor
from programas.trabajo_perdido import COL_POR_MES as _COL_POR_MES   # noqa: F401 (tests)
from modulos.rem_sm_actividades import mask_tributa_ada, es_medico_a04

# Heurística SM-ish sobre la ACTIVIDAD (no exhaustiva, por diseño). Ampliable.
_SMISH = ("mental", "demencia")
# Actividades que _SMISH captura pero NO son de Salud Mental: la palabra gatillo es
# DESCRIPTOR de la persona, no materia de la atención. Salen del universo del reporte
# (ni perdidas ni tributadas). Cada entrada = (patrón normalizado, a-dónde-pertenece).
# Ver «QUÉ NO ES TRABAJO PERDIDO SM» y «DÓNDE DEBERÍAN IR» en el docstring.
# Patrón deliberadamente LITERAL, no un 'padds' suelto: excluir de más borra trabajo SM
# real en silencio; excluir de menos deja ruido VISIBLE en el reporte, que se corrige.
EXCLUIR_SMISH = [
    ("a personas con padds",
     "VDI del PADDS (dependencia severa) -> REM-A26·A1, futuro modulo de domiciliaria"),
]
# NUM REM (normalizados) que SÍ tributan a las casillas SM del exe. Lo demás = perdido.
TRIBUTA_SM_REM = {norm(x) for x in
                  ("REM-A04", "REM-A06", "REM-19A", "REM-A26", "REM-A27", "REM-A32")}

# -- Auditorías POR ATENCIÓN ---------------------------------------------------------
# Estas SÍ tributan (no son saco roto), pero están registradas a medias.
#   1. Ctrl_sin_Formulario: actividad Control SM (presencial o remoto A32F2) sin el
#      formulario clínico «Control de Salud Mental» en la atención.
#   2. Sin_Consejeria: Control / Consulta / VDI de SM sin consejería SM (A19a 97/99)
#      en la misma atención.
#   3. Consulta_SM_no_Medico: «Consulta de salud mental» registrada por alguien que NO
#      es médico. Tributa según el Maestro (A04), pero el A04 es solo médico
#      (`rem_sm_actividades.es_medico_a04`): no entraba a NINGUNA casilla y, como
#      «tributa», tampoco salía acá. Se evaporaba de los dos reportes (auditoría
#      2026-12-01, M6). Casi siempre es un CONTROL mal registrado como consulta.
# Sobre la forma canónica de `cargar_atenciones` (1.9.17) cada FILA ya es una atención,
# con todas sus actividades unidas por SEP_ACTIVIDADES: no hay groupby que hacer, son
# máscaras por fila. Lo que SÍ hay que cuidar es la máscara de VARIOS tokens, que va
# `por_actividad` -- ver su docstring en rem_utils, y el test de los dos formatos.
# FORMULARIOS CLINICOS viene como 'FORM A 8  ;  Control de Salud Mental': se parte por
# ';' y se compara EXACTO. Nunca substring: 'mental' capta el «Minimental».
FORM_CONTROL_SM = "Control de Salud Mental"
CONSEJERIA_SM = ("prioridad - con integrante con problema de salud mental",   # A19a 97
                 "prioridad - con integrante con demencia")                   # A19a 99
_DET_AT_COLS = ["fecha", "profesional", "estamento", "run", "aten_id", "actividades"]


def _mask_control_sm(A):
    # A06 + A32F2 (remotos: el nombre real lleva «de» en medio, ver rem_sm_actividades).
    # Los dos tokens del A32F2 parten el nombre de UNA actividad -> `por_actividad`, o
    # «Controles de pie diabético; Consulta de salud mental por psicólogo» dispara sin
    # que ninguna de las dos sea un Control de Salud Mental.
    return (contiene_todos(A, "controles salud mental")
            | por_actividad(A, lambda s: contiene_todos(s, "controles", "salud mental por")))


def _tiene_form(celda, form=FORM_CONTROL_SM):
    return any(norm(p) == norm(form) for p in str(celda or "").split(";"))


def _atenciones_sin(dm, marca, falta):
    """Las atenciones de `marca` a las que les falta `falta` (máscaras por fila: cada
    fila ES una atención). Trae todas sus actividades, para que sea auditable."""
    cols = _DET_AT_COLS + ["formularios"]
    sub = dm[marca & ~falta]
    if not len(sub):
        return pd.DataFrame(columns=cols)
    col = lambda k: sub[k] if k in sub.columns else pd.Series("", index=sub.index)
    out = pd.DataFrame({
        "aten_id": sub["ATENID"].map(clave_atencion), "fecha": sub["FECHA"],
        "profesional": col("PROF").map(lambda x: norm(x) or "(SIN PROFESIONAL)"),
        "estamento": col("INSTR").astype(str), "run": sub["RUN"].astype(str),
        "actividades": sub["ACT"].astype(str),
        "formularios": col("FORMCLIN").fillna("").astype(str),
    })
    return out[cols].sort_values(["profesional", "fecha"], ignore_index=True)


def _stats_auditorias(tablas):
    """Hoja `Stats_Auditorias`: para cada auditoria por atencion, el conteo POR ESTAMENTO
    y POR FUNCIONARIO. `barra` = n / maximo del bloque (0-1): el motor la pinta como
    barra de datos (histograma en la celda) y esconde el numero."""
    filas = []
    for hoja in ("Ctrl_sin_Formulario", "Sin_Consejeria"):
        t = tablas.get(hoja)
        if t is None or not len(t):
            continue
        f = t.groupby(["estamento", "profesional"]).size().rename("n").reset_index()
        e = f.groupby("estamento")["n"].agg(["sum", "count", "mean", "max"]).reset_index()
        e.columns = ["estamento", "atenciones", "funcionarios", "promedio", "maximo"]
        e["nivel"], e["profesional"] = "Estamento", "(todos)"
        f = f.rename(columns={"n": "atenciones"}).sort_values(
            ["estamento", "atenciones"], ascending=[True, False])
        f["nivel"], f["funcionarios"] = "Funcionario", 1
        f["promedio"] = f["maximo"] = f["atenciones"]
        for b in (e.sort_values("atenciones", ascending=False), f):
            b = b.assign(auditoria=hoja, barra=b["atenciones"] / b["atenciones"].max())
            filas.append(b)
    cols = ["auditoria", "nivel", "estamento", "profesional", "atenciones", "funcionarios",
            "promedio", "maximo", "barra"]
    if not filas:
        return pd.DataFrame(columns=cols)
    return pd.concat(filas, ignore_index=True)[cols].round({"promedio": 1, "barra": 3})


def auditar_atenciones(d, dm, log=print):
    """Las tres auditorías por ATENCIÓN sobre el ADA del mes `dm` (forma canónica: una
    fila = una atención, en los dos formatos). Devuelve ({hoja: DataFrame}, [filas
    resumen], [avisos]). Sin FORMULARIOS CLINICOS (Monitoreo admin) la 1 NO se calcula:
    se avisa, nunca un 0 callado."""
    A = dm["ACT_n"]
    control = _mask_control_sm(A)
    sm = (control | contiene_todos(A, "consulta de salud mental")
          | contiene_todos(A, "visita domiciliaria integral familia con integrante con "
                              "problema de salud mental"))
    tablas, filas, avisos = {}, [], []
    if "FORMCLIN" in d.attrs.get("fuente", ("", []))[1]:
        avisos.append(("Control SM sin formulario", "NO CALCULADO",
                       "el export no trae FORMULARIOS CLINICOS (solo lo trae el A/D/A de IRIS)",
                       "Cargar el A/D/A de IRIS para esta auditoria"))
        log("[tp] Control SM sin formulario: NO calculado (falta FORMULARIOS CLINICOS; "
            "solo IRIS)")
    else:
        t = _atenciones_sin(dm, control, dm["FORMCLIN"].map(_tiene_form))
        tablas["Ctrl_sin_Formulario"] = t
        filas.append(("Atenciones con Control SM sin formulario Control de Salud Mental", len(t)))
        log(f"[tp] {len(t)} atencion(es) con Control SM SIN formulario «{FORM_CONTROL_SM}»")
    t = _atenciones_sin(dm, sm, contiene_alguno(A, CONSEJERIA_SM))
    tablas["Sin_Consejeria"] = t.drop(columns="formularios")
    filas.append(("Atenciones con Control/Consulta/VDI SM sin consejeria SM", len(t)))
    log(f"[tp] {len(t)} atencion(es) con Control/Consulta/VDI SM SIN consejeria SM")
    instr = dm["INSTR"] if "INSTR" in dm.columns else pd.Series("", index=dm.index)
    t = _atenciones_sin(dm, contiene_todos(A, "consulta de salud mental"),
                        es_medico_a04(instr.map(norm)))
    tablas["Consulta_SM_no_Medico"] = t.drop(columns="formularios")
    filas.append(("Atenciones con Consulta SM registrada por NO medico (no van al A04)", len(t)))
    log(f"[tp] {len(t)} atencion(es) con Consulta SM de NO medico (fuera del A04)")
    tablas["Stats_Auditorias"] = _stats_auditorias(tablas)
    return tablas, filas, avisos


CONFIG = motor.ConfigTP(
    id="sm_trabajo_perdido", sigla="SM", red=_SMISH, excluir=EXCLUIR_SMISH,
    tributa_rem=frozenset(TRIBUTA_SM_REM), heuristica=mask_tributa_ada,
    casillas="A04/A06/19A/A26/A27/A32", auditorias=auditar_atenciones,
    # Reglas agenda -> actividad: VACÍAS a propósito. Se escriben mirando la hoja
    # Agenda_vs_Actividad de un mes real (motor.ReglaAgenda), no a priori: una regla
    # inventada acusa a funcionarios que registraron bien.
    agenda=())


def analizar(d, ini, fin, rem_map=None, log=print, citas=None):
    return motor.analizar(CONFIG, d, ini, fin, rem_map=rem_map, log=log, citas=citas)


def procesar(ada, maestro=None, mes=None, log=print, d=None, dfm=None, citas=None, dfc=None):
    """Standalone: carga el ADA (+ Maestro opcional) y analiza. `ada` = ruta o lista.
    `maestro` = 'Maestro de Actividades' (opcional; sin él, todo por heurística).
    `mes` = (año, mes) o None (mes anterior). `d`/`dfm` = ADA / Maestro ya cargados
    (ver `motor.procesar_rango`). `citas`/`dfc` = 'Citas por Estado' (opcional: agenda
    vs actividad). Caso particular de UN solo mes de `procesar_rango`."""
    m = mes if mes is not None else mes_anterior()
    return procesar_rango(ada, maestro=maestro, meses=[m], log=log, d=d, dfm=dfm,
                          citas=citas, dfc=dfc)


def procesar_rango(ada, maestro=None, meses=None, log=print, d=None, dfm=None,
                   citas=None, dfc=None):
    return motor.procesar_rango(CONFIG, ada, maestro=maestro, meses=meses, log=log,
                                d=d, dfm=dfm, citas=citas, dfc=dfc)


escribir = motor.escribir


# -- Descriptor para el registro (lo consume autorem.py) --
TAREA = {
    "id": "sm_trabajo_perdido",
    "nombre": "SM · Trabajo perdido",
    "correr": procesar,       # (ada, maestro, mes, log) -> E
    "escribir": escribir,
}
