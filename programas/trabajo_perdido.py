#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# ==========================================================================
# This code was generated with the assistance of Claude Opus 5.5 (Anthropic).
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
TRABAJO PERDIDO ("saco roto") — motor GENÉRICO, agnóstico al programa de salud.

Nació en Salud Mental (`modulos/rem_sm_trabajo_perdido.py`, que ahora es solo su
CONFIG + sus auditorías). Un programa nuevo = un `ConfigTP` en su propio módulo:

  - `red`         palabras de la ACTIVIDAD que la meten al universo del programa
                  (heurística, no exhaustiva por diseño: RAYEN agrega actividades
                  seguido y no hay lista fija).
  - `excluir`     (patrón literal, a-dónde-pertenece): la palabra gatillo describe a la
                  PERSONA y no a la atención (ver el PADDS en el módulo SM). Sale del
                  universo con conteo en el log, nunca en silencio.
  - `tributa_rem` NUM REM del Maestro de Actividades que SÍ caen en las casillas que el
                  exe reporta para ese programa. Lo demás del universo = perdido.
  - `heuristica`  respaldo cuando la actividad no está en el Maestro (o no hay Maestro):
                  Serie ACT_n -> máscara «tributa».
  - `auditorias`  opcional, (d, dm, log) -> ({hoja: df}, [filas resumen], [avisos]):
                  atenciones que SÍ tributan pero quedaron a medias (propias de cada
                  programa).

Clasificación (autoridad = Maestro; rem_utils.cargar_maestro): cada ACTIVIDAD de la
atención se busca en el Maestro; si está, tributa sii su NUM REM está en `tributa_rem`;
si no está, decide la heurística. La atención tributa si ALGUNA de sus actividades
tributa (decisión del autor, 2.0.21).

AGENDA vs ACTIVIDAD (2.1.0, opcional): con el export 'Citas por Estado' de IRIS, cada
atención del A/D/A recibe la AGENDA en que se citó (`TIPO ATENCION` de la cita) por la
llave (RUN, día, estamento) -- ese export no trae ATEN ID (`cruzar_agenda`). Salen dos
hojas, sobre las atenciones donde la agenda O alguna actividad cae en la `red` del
programa:
  - `Agenda_vs_Actividad`: cada par (agenda, actividad registrada) con N y % dentro de la
    agenda. Es la vista para mirar a ojo: un cupo «Control Salud Mental» que se usa para
    otra cosa, o una actividad SM registrada en un cupo de morbilidad.
  - `Agenda_Descalce`: las atenciones que rompen una `ReglaAgenda` del programa (su
    agenda pide alguna actividad y no trae ninguna). Las reglas se escriben mirando la
    tabla cruzada de un mes real, no a priori; sin reglas, la hoja no sale.

Salida `escribir()`: LEEME + TP_Resumen + Por_Actividad + Por_Funcionario + las hojas de
las auditorías + las de agenda + TP_Detalle (+ Por_Mes en un rango).
"""

from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional

import pandas as pd

from programas.rem_utils import (norm, cargar_atenciones, cargar_maestro, maestro_rem_map,
                                 _rango_mes, filtrar_mes, exigir_cada_mes, etiqueta_periodo,
                                 SEP_ACTIVIDADES, cargar_citas, clave_run, clave_atencion,
                                 contiene_todos, opcional, ArchivoInvalido)
from programas.rem_utils import por_actividad as _por_actividad_celda

SIN_MAESTRO = "(sin maestro)"
NO_EN_MAESTRO = "(nueva / no en maestro)"
DET_COLS = ["fecha", "profesional", "estamento", "actividad", "num_rem", "run"]
FUENTE_ADA = "el ADA (Atenciones Diarias Ambulatorias)"
FUENTE_CITAS = "el reporte Citas por Estado"
COL_POR_MES = ("Atenciones a saco roto (los DISTINTOS de TP_Resumen/Por_Funcionario "
               "NO se suman entre meses: ver esa hoja para el período completo)")


@dataclass(frozen=True)
class ReglaAgenda:
    agenda: tuple                 # la AGENDA trae TODOS estos tokens (contiene_todos)
    espera: tuple                 # ... y alguna ACTIVIDAD de la atención trae alguno
    nota: str = ""                # qué se le dice al funcionario


@dataclass(frozen=True)
class ConfigTP:
    id: str                       # id de la TAREA y de la LEEME (cobertura.py)
    sigla: str                    # «SM»: va al log y al resumen
    red: tuple
    tributa_rem: frozenset        # NUM REM YA normalizados
    heuristica: Callable
    casillas: str                 # «A04/A06/19A/A26/A27/A32», para el log
    excluir: list = field(default_factory=list)
    auditorias: Optional[Callable] = None
    tag: str = "tp"               # prefijo del log: «[tp] ...»
    agenda: tuple = ()            # ReglaAgenda del programa (ver docstring)


def mask_any(A, terminos):
    m = pd.Series(False, index=A.index)
    for t in terminos:
        m |= A.str.contains(norm(t), regex=False, na=False)
    return m


def _prof(df):
    if "PROF" not in df.columns:
        return pd.Series("(SIN PROFESIONAL)", index=df.index)
    return df["PROF"].map(lambda x: norm(x) or "(SIN PROFESIONAL)")


def cruzar_agenda(dm, citas, ini, fin, log=print, tag="tp"):
    """AGENDA de cada atención de `dm` (A/D/A del período), desde las citas CON atención
    del mismo período, por la llave (RUN, día, estamento). '' = sin cita (espontánea,
    sobrecupo, o el funcionario la abrió sin agendar). Si la llave trae dos citas con
    agendas distintas, quedan las dos unidas por SEP_ACTIVIDADES (se ve en la tabla).

    Fail loud sobre la FUENTE: citas sin ninguna del período, o un cruce que no calza
    NI UNA atención (otro centro, otro período, RUN en otro formato) -> ArchivoInvalido.
    Que muchas atenciones queden sin cita SÍ es legítimo."""
    cm = filtrar_mes(citas, ini, fin, FUENTE_CITAS)
    cm = cm[cm["atendida"]]
    llave = lambda run, f, i: run + "|" + f.dt.strftime("%Y-%m-%d") + "|" + i
    ag = cm.groupby(llave(cm["RUN_k"], cm["FECHA"], cm["INSTR_n"]))["AGENDA"].agg(
        lambda s: SEP_ACTIVIDADES.join(sorted({str(v).strip() for v in s})))
    agenda = llave(dm["RUN"].map(clave_run), dm["FECHA"], dm["INSTR_n"]).map(ag).fillna("")
    n = int(agenda.ne("").sum())
    if not n:
        raise ArchivoInvalido(
            "cruce_vacio",
            f"Las citas ({len(cm)} con atención en el período) no calzan con NINGUNA de las "
            f"{len(dm)} atenciones del A/D/A por RUN + día + estamento.\n\n"
            "¿Son del mismo centro y del mismo período que el A/D/A?")
    amb = int(agenda.str.contains(SEP_ACTIVIDADES, regex=False).sum())
    log(f"[{tag}] agenda: {n} de {len(dm)} atenciones con cita ({len(dm) - n} sin cita)"
        + (f"; {amb} con 2+ agendas el mismo dia" if amb else ""))
    return agenda


def tablas_agenda(cfg, dm, agenda, log=print):
    """Las hojas de agenda vs actividad (ver docstring del módulo). Devuelve
    ({hoja: df}, [filas resumen])."""
    A, ag_n = dm["ACT_n"], agenda.map(norm)
    con = agenda.ne("")
    univ = (con & (mask_any(ag_n, cfg.red) | mask_any(A, cfg.red))
            & ~mask_any(A, [p for p, _ in cfg.excluir]))
    sub = dm[univ]
    base = pd.DataFrame({"Agenda": agenda[univ],
                         "Actividad": sub["ACT"].astype(str).str.split(SEP_ACTIVIDADES.strip()),
                         "aten": sub["ATENID"].map(clave_atencion), "prof": _prof(sub),
                         "run": sub["RUN"].astype(str)})
    cols = ["Agenda", "Actividad", "N atenciones", "% de la agenda", "N funcionarios",
            "N pacientes", f"¿Agenda {cfg.sigla}?", f"¿Actividad {cfg.sigla}?"]
    if len(base):
        x = base.explode("Actividad")
        x["Actividad"] = x["Actividad"].str.strip()
        g = (x.groupby(["Agenda", "Actividad"])
              .agg(**{"N atenciones": ("aten", "nunique"), "N funcionarios": ("prof", "nunique"),
                      "N pacientes": ("run", "nunique")}).reset_index())
        tot = base.groupby("Agenda")["aten"].nunique()
        g["% de la agenda"] = (100 * g["N atenciones"] / g["Agenda"].map(tot)).round(1)
        si = lambda col: mask_any(g[col].map(norm), cfg.red).map({True: "SI", False: "NO"})
        g[cols[-2]], g[cols[-1]] = si("Agenda"), si("Actividad")
        cruz = g.sort_values(["Agenda", "N atenciones"], ascending=[True, False],
                             ignore_index=True)[cols]
    else:
        cruz = pd.DataFrame(columns=cols)
    tablas = {"Agenda_vs_Actividad": cruz}
    filas = [(f"Atenciones con agenda (Citas por Estado), universo {cfg.sigla}", len(base)),
             ("  · atenciones del periodo sin cita", int((~con).sum())),
             ("Reglas agenda -> actividad definidas", len(cfg.agenda))]
    if cfg.agenda:
        det = []
        for r in cfg.agenda:
            m = con & contiene_todos(ag_n, *r.agenda) & ~_por_actividad_celda(
                A, lambda s, r=r: mask_any(s, r.espera))
            filas.append((f"  · descalce: {r.nota or ' '.join(r.agenda)}", int(m.sum())))
            det.append(pd.DataFrame({
                "fecha": dm.loc[m, "FECHA"], "profesional": _prof(dm[m]),
                "estamento": dm.loc[m, "INSTR"].astype(str), "agenda": agenda[m],
                "actividades": dm.loc[m, "ACT"].astype(str), "regla": r.nota,
                "run": dm.loc[m, "RUN"].astype(str)}))
        tablas["Agenda_Descalce"] = pd.concat(det, ignore_index=True).sort_values(
            ["profesional", "fecha"], ignore_index=True)
        log(f"[{cfg.tag}] agenda: {len(tablas['Agenda_Descalce'])} descalce(s) agenda -> actividad")
    return tablas, filas


def analizar(cfg, d, ini, fin, rem_map=None, log=print, citas=None):
    """`d` = ADA ya cargado (trae ACT_n, FECHA, PROF...). `rem_map` = {ACT_n -> NUM
    REM} del Maestro (opcional). Devuelve DataFrame de eventos PERDIDOS con
    `.attrs['tablas']` = {hoja: DataFrame}."""
    t = cfg.tag
    # Fail loud (§3): sin atenciones del mes el reporte sale vacío y se lee como
    # "no hubo trabajo perdido" — la buena noticia que no es. Guarda sobre la FUENTE:
    # con el mes cubierto, 0 perdidas SÍ es un resultado legítimo (y el ideal).
    dm = filtrar_mes(d, ini, fin, FUENTE_ADA).copy()
    A = dm["ACT_n"]
    # Universo del programa MENOS lo que es de otro: la exclusión va acá y no en
    # `tributa_rem` para que valga con y sin Maestro.
    bruto = mask_any(A, cfg.red)
    fuera = bruto & mask_any(A, [p for p, _ in cfg.excluir])
    universo = bruto & ~fuera
    if rem_map:
        # El Maestro se consulta POR ACTIVIDAD (2.0.21): la celda canónica trae todas las
        # de la atención unidas, y buscarla entera solo calzaba las de UNA actividad -- un
        # mes de Control + Consejería caía entero a la heurística.
        partes = A.astype(str).str.split(SEP_ACTIVIDADES.strip()).explode().str.strip()
        numrem = partes.map(rem_map.get)                  # None si no está en el Maestro
        en_m = numrem.notna()
        trib = (en_m & numrem.isin(cfg.tributa_rem)) | (~en_m & cfg.heuristica(partes))
        g = lambda s: s.groupby(level=0)
        tributa = g(trib).any().reindex(A.index, fill_value=False)
        en_maestro = g(en_m).any().reindex(A.index, fill_value=False)
        con_heur = universo & g(~en_m & mask_any(partes, cfg.red)).any().reindex(
            A.index, fill_value=False)
        etiqueta = g(numrem.fillna(NO_EN_MAESTRO)).agg(
            lambda s: SEP_ACTIVIDADES.join(dict.fromkeys(s))).reindex(A.index)
    else:
        tributa = cfg.heuristica(A)
        etiqueta = pd.Series(SIN_MAESTRO, index=A.index)

    perd_mask = universo & ~tributa
    rep = dm[perd_mask]
    prof = _prof(rep)
    E = pd.DataFrame({
        "fecha": rep["FECHA"].values,
        "profesional": prof.values,
        "estamento": rep["INSTR"].astype(str).values if "INSTR" in rep.columns else "",
        "actividad": rep["ACT"].astype(str).values,
        "num_rem": etiqueta[perd_mask].astype(str).values,
        "run": rep["RUN"].astype(str).values,
    })

    t_at, f_at, av_at = cfg.auditorias(d, dm, log=log) if cfg.auditorias else ({}, [], [])
    av_at = list(av_at)
    if citas is not None:
        with opcional("citas"):
            agenda = cruzar_agenda(dm, citas, ini, fin, log=log, tag=t)
        t_ag, f_ag = tablas_agenda(cfg, dm, agenda, log=log)
        t_at, f_at = {**t_at, **t_ag}, list(f_at) + f_ag
    else:
        av_at.append(("Agenda vs actividad", "NO CALCULADO",
                      "no se cargo el reporte 'Citas por Estado' (IRIS)",
                      "Cargarlo para comparar el nombre de agenda con la actividad registrada"))
    E.attrs["tablas"] = {
        "TP_Resumen": tabla_resumen(cfg, E, ini, rem_map is not None, f_at),
        "Por_Actividad": por_actividad(E),
        "Por_Funcionario": por_funcionario(E),
        **t_at,
    }
    E.attrs["mes"] = (ini.year, ini.month)
    E.attrs["modulo"] = cfg.id
    E.attrs["avisos"] = av_at
    if rem_map and len(dm) and not en_maestro.any():
        # Un Maestro cargado que no reconoce NI UNA actividad del mes es otro catalogo
        # (o uno muy viejo): todo cae a la heuristica igual que sin Maestro, pero el
        # log decia "Maestro: N actividades" y no quedaba ningun aviso.
        log(f"[{t}] el Maestro NO reconoce ninguna de las {len(dm)} atenciones del mes: "
            "¿es el 'Maestro de Actividades' de RAYEN, y está al día? Todo se clasificó "
            "por heurística.")
        E.attrs["avisos"].append((
            "Clasificacion de trabajo perdido", "HEURISTICA",
            "el 'Maestro de Actividades' cargado no reconoce ninguna actividad del mes "
            "-> todo por heuristica (menos precisa)",
            "Cargar el Maestro de Actividades vigente de RAYEN"))
    elif rem_map and con_heur.any():
        # Parcial: alguna actividad del universo no está en el Maestro y se clasificó
        # por heurística.
        log(f"[{t}] {int(con_heur.sum())} atencion(es) {cfg.sigla} con actividades que NO "
            "estan en el Maestro: esas actividades se clasificaron por heuristica.")
        E.attrs["avisos"].append((
            "Clasificacion de trabajo perdido", "HEURISTICA",
            f"{int(con_heur.sum())} atencion(es) con actividades que no estan en el "
            "'Maestro de Actividades' -> esas, por heuristica (menos precisa)",
            "Ver TP_Detalle (num_rem '(nueva / no en maestro)'); actualizar el Maestro"))
    if fuera.any():   # fail loud: sale del reporte, pero nunca en silencio
        log(f"[{t}] {int(fuera.sum())} atencion(es) FUERA del universo {cfg.sigla} (otro "
            f"programa, no son trabajo perdido de {cfg.sigla}):")
        for pat, destino in cfg.excluir:
            n = int((fuera & A.str.contains(norm(pat), regex=False, na=False)).sum())
            if n:
                log(f"[{t}]   · {n} x «{pat}» -> {destino}")
    log(f"[{t}] mes {ini:%Y-%m}: {len(E)} atenciones {cfg.sigla} a SACO ROTO (no tributan a "
        f"{cfg.casillas})")
    if len(E):
        ta, na = _top(E, "actividad")
        tf, nf = _top(E, "profesional")
        log(f"[{t}]   actividad top: «{ta}» ×{na}")
        log(f"[{t}]   funcionario top: {tf} ×{nf}  (ver Por_Funcionario para corregir)")
    return E


def _top(sub, col):
    if not len(sub):
        return ("—", 0)
    vc = sub[col].value_counts()
    return (str(vc.index[0]), int(vc.iloc[0]))


def tabla_resumen(cfg, E, ini, con_maestro, extra=()):
    filas = [
        (f"Atenciones {cfg.sigla} a saco roto (no tributan)", len(E)),
        ("  · funcionarios involucrados", E["profesional"].nunique() if len(E) else 0),
        ("  · actividades distintas mal usadas", E["actividad"].nunique() if len(E) else 0),
        ("  · pacientes afectados (RUN distintos)", E["run"].nunique() if len(E) else 0),
    ]
    if con_maestro and len(E):     # desglose por a-dónde-sí-iba (NUM REM del Maestro)
        for rem, n in E["num_rem"].value_counts().items():
            filas.append((f"  · a {rem}", int(n)))
    filas += list(extra)
    df = pd.DataFrame(filas, columns=["Indicador", "Valor"])
    df.attrs["mes"] = f"{ini:%Y-%m}"
    return df


def por_actividad(E):
    """Una fila por (ACTIVIDAD, NUM REM): cuántas veces, cuántos funcionarios, cuántos
    pacientes. Ordena por frecuencia (lo más rentable de corregir arriba)."""
    cols = ["Actividad registrada", "NUM REM", "N atenciones", "N funcionarios", "N pacientes"]
    if not len(E):
        return pd.DataFrame(columns=cols)
    g = (E.groupby(["actividad", "num_rem"])
          .agg(**{"N atenciones": ("run", "size"),
                  "N funcionarios": ("profesional", "nunique"),
                  "N pacientes": ("run", "nunique")})
          .reset_index()
          .rename(columns={"actividad": "Actividad registrada", "num_rem": "NUM REM"})
          .sort_values("N atenciones", ascending=False, ignore_index=True))
    return g[cols]


def por_funcionario(E):
    """Una fila por FUNCIONARIO: cuántas atenciones a saco roto y qué actividad más
    repite. Ordena por N (a quién conviene avisar primero)."""
    cols = ["Funcionario", "Estamento", "N a saco roto", "Actividad más repetida", "N pacientes"]
    if not len(E):
        return pd.DataFrame(columns=cols)
    filas = []
    for prof, s in E.groupby("profesional"):
        est = s["estamento"].mode()
        top = s["actividad"].value_counts()
        filas.append({
            "Funcionario": prof,
            "Estamento": (str(est.iloc[0]) if len(est) else ""),
            "N a saco roto": len(s),
            "Actividad más repetida": str(top.index[0]),
            "N pacientes": s["run"].nunique(),
        })
    return pd.DataFrame(filas).sort_values("N a saco roto", ascending=False, ignore_index=True)


def tabla_por_mes(E, meses):
    """Hoja `Por_Mes` (auditoría, docs/rango_meses_plan.md §4.3): conteo de ATENCIONES
    a saco roto por mes (columna `fecha` de `E`). La advertencia de que los
    funcionarios/pacientes DISTINTOS no se pueden sumar entre columnas va en el propio
    encabezado de la columna (no hay otra fila para ponerla: `escribir()` solo hace
    `to_excel`)."""
    filas = []
    for y, m in meses:
        ini, fin = _rango_mes((y, m))
        n = int(((E["fecha"] >= ini) & (E["fecha"] <= fin)).sum())
        filas.append({"Mes": f"{y:04d}-{m:02d}", COL_POR_MES: n})
    return pd.DataFrame(filas)


def procesar_rango(cfg, ada, maestro=None, meses=None, log=print, d=None, dfm=None,
                   citas=None, dfc=None):
    """Carga el ADA (+ Maestro opcional) y analiza un RANGO de meses
    (docs/rango_meses_plan.md §4.3). `d` = ADA ya cargado (lo comparte con el módulo de
    actividades del programa) y `dfm` = el Maestro ya cargado, su gemelo: el Maestro
    completo de RAYEN son 8,6 MB y ~12 s de parseo.

    Acá NO hay reglas ancladas al mes (`analizar` es por atención): filtrar por el
    RANGO ENTERO es equivalente a concatenar mensuales, y es justo lo que da bien los
    DISTINTOS. El fail loud sigue siendo POR MES (`rem_utils.exigir_cada_mes`): un mes
    vacío en el medio no pasa callado.

    `citas` = 'Citas por Estado' (opcional, agenda vs actividad); `dfc` = ya cargado.
    Se carga PRIMERO (programas/CLAUDE.md §3.1): si no sirve, la pregunta de la GUI
    llega antes del trabajo pesado."""
    t = cfg.tag
    if citas is not None or dfc is not None:
        with opcional("citas"):
            dfc = cargar_citas(citas, log=log) if dfc is None else dfc
            exigir_cada_mes(dfc, meses, FUENTE_CITAS)
    d = cargar_atenciones(ada, log=log) if d is None else d
    rem_map = None
    if maestro is not None:
        dfm = cargar_maestro(maestro) if dfm is None else dfm
        rem_map = maestro_rem_map(dfm)
        log(f"[{t}] Maestro: {len(rem_map)} actividades clasificadas por RAYEN")
    span = (f"{d['FECHA'].min():%Y-%m-%d}..{d['FECHA'].max():%Y-%m-%d}"
            if d["FECHA"].notna().any() else "sin fechas")
    log(f"[{t}] ADA: {len(d)} atenciones ({span})")
    exigir_cada_mes(d, meses, FUENTE_ADA)
    ini, _ = _rango_mes(meses[0])
    _, fin = _rango_mes(meses[-1])
    E = analizar(cfg, d, ini, fin, rem_map=rem_map, log=log, citas=dfc)
    if maestro is None:
        E.attrs["avisos"].append((
            "Clasificacion de trabajo perdido", "HEURISTICA",
            "sin 'Maestro de Actividades' -> clasificacion por heuristica (menos "
            "precisa que el Maestro)",
            "Cargar el Maestro de Actividades, o dejar el slim embebido en el exe"))
    if len(meses) > 1:
        E.attrs["tablas"]["Por_Mes"] = tabla_por_mes(E, meses)
    fuentes = [Path(p).name for p in (ada if isinstance(ada, (list, tuple)) else [ada])]
    if maestro is not None:
        fuentes.append(Path(maestro).name)
    if citas is not None:
        fuentes += [Path(p).name for p in (citas if isinstance(citas, (list, tuple)) else [citas])]
    E.attrs["fuentes"] = fuentes
    E.attrs["mes"] = etiqueta_periodo(meses) if len(meses) > 1 else meses[0]
    return E


def escribir(E, salida):
    """Escribe el reporte de trabajo perdido (LEEME + resumen + vistas + detalle)."""
    from programas import cobertura
    tablas = E.attrs.get("tablas", {})
    contexto = {"mes": E.attrs.get("mes"), "archivos": E.attrs.get("fuentes")}
    with pd.ExcelWriter(salida, engine="openpyxl") as xw:
        cobertura.escribir_hoja(xw.book, E.attrs["modulo"], contexto,
                                avisos=E.attrs.get("avisos", ()))
        for nombre, df in tablas.items():
            df.to_excel(xw, index=False, sheet_name=nombre[:31])
            if "barra" in df.columns and len(df):   # histograma en la celda (0-1, sin numero)
                from openpyxl.formatting.rule import DataBarRule
                ws, c = xw.sheets[nombre[:31]], list(df.columns).index("barra") + 1
                ws.conditional_formatting.add(
                    f"{ws.cell(2, c).coordinate}:{ws.cell(len(df) + 1, c).coordinate}",
                    DataBarRule(start_type="num", start_value=0, end_type="num",
                                end_value=1, color="5B9BD5", showValue=False))
        det = E[[c for c in DET_COLS if c in E.columns]].sort_values(
            ["num_rem", "profesional", "fecha"])
        det.to_excel(xw, index=False, sheet_name="TP_Detalle")
    return str(salida)
