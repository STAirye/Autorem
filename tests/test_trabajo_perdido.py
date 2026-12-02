#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# ==========================================================================
# This code was generated with the assistance of Claude Opus 4.8 (Anthropic).
# The human author reviewed, modified, and integrated the code.
# Author: Simón Tobar — CESFAM Dr. Luis Ferrada Urzúa (APS, SSMC)
# SPDX-License-Identifier: GPL-3.0-or-later
# ==========================================================================
"""Pruebas del módulo REM SM Trabajo Perdido + guarda multi-hoja. Datos SINTÉTICOS.
    python tests/test_trabajo_perdido.py"""

import sys
import tempfile
from pathlib import Path

import openpyxl

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))
import _aislar_cache   # noqa: E402,F401  (PRIMERO: nunca tocar el ~/.autorem real)

import modulos.rem_sm_trabajo_perdido as tp     # noqa: E402
from programas.rem_utils import ArchivoInvalido, verificar_hoja_unica   # noqa: E402

_TMP = Path(tempfile.mkdtemp(prefix="autorem_tp_"))

_ADA_HDR = ["NUMERO TIPO IDENTIFICACION", "ATEN ID", "FECHA ATENCION", "ACTIVIDADES",
            "DIAGNOSTICOS", "INSTRUMENTO", "PROFESIONAL ATENCION", "TIPO ATENCION",
            "SEXO", "AÑOS ATENCION", "FORMULARIOS CLINICOS"]
_ADA_K = {"run": 0, "id": 1, "fecha": 2, "act": 3, "dg": 4, "instr": 5,
          "prof": 6, "tipo": 7, "sexo": 8, "edad": 9, "form": 10}

_MAESTRO_HDR = ["ACTIVIDAD", "INSTRUMENTO ASOCIADO", "NUM REM", "NUM SECCION", "REM"]


def _mk_ada(rows, nombre="ada.xlsx"):
    p = _TMP / nombre
    wb = openpyxl.Workbook(); ws = wb.active
    ws.append(_ADA_HDR)
    for r in rows:
        line = [""] * len(_ADA_HDR)
        for k, v in r.items():
            if _ADA_K[k] < len(_ADA_HDR):     # header recortado = columna ausente
                line[_ADA_K[k]] = v
        ws.append(line)
    wb.save(p)
    return p


def _mk_maestro(pares, nombre="maestro.xlsx"):
    """pares = [(actividad, num_rem), ...]. Banner en fila 1 (como el real)."""
    p = _TMP / nombre
    wb = openpyxl.Workbook(); ws = wb.active
    ws.append(["Maestro de Actividades"])          # banner
    ws.append(_MAESTRO_HDR)
    for act, numrem in pares:
        ws.append([act, "Psicólogo(a)", numrem, "", "desc"])
    wb.save(p)
    return p


_N_AT = [0]


def _a(act, prof, run="1-1", instr="Psicólogo(a)", fecha="10/07/2026", id=None, form=""):
    """Una ATENCION del ADA. Sin `id` explicito, uno DISTINTO en cada llamada: en IRIS
    cada fila es una atencion, y desde la ronda 12 `cargar_atenciones` junta las filas
    que comparten ATEN ID (el `AT{run}{act[:3]}` de antes colisionaba entre actividades
    que empezaban igual, y las 3 atenciones del test se volvian una). Pasar el mismo
    `id` a dos filas es como se escribe una atencion de VARIAS actividades."""
    _N_AT[0] += 1
    return dict(act=act, prof=prof, run=run, instr=instr, fecha=fecha,
                id=f"AT{_N_AT[0]}" if id is None else id, form=form,
                dg="x", tipo="Espontánea", sexo="Femenino", edad="30 años")


def _quiet(*_a, **_k): pass


# VDI del PADDS: trae 'demencia' (como descriptor, y aquí NEGADO) -> la red SM-ish la
# capta, pero no es Salud Mental. Debe salir del universo (EXCLUIR_SMISH).
_PADDS = ("Visita domiciliaria integral a personas con PADDS - Familia con integrante "
          "con dependencia severa sin diagnóstico de demencia y/o que no se encuentra "
          "en etapa terminal - Elaboración plan de cuidados a cuidador")
# VDI de Salud Mental (A26 sección A): parecida en forma, pero SÍ tributa. Guarda
# contra excluir de más.
_VDI_SM = ("Visita domiciliaria integral familia con integrante con problema de salud "
           "mental - Primera visita")

_MAESTRO = [
    ("Consulta De Salud Mental", "REM-A04"),
    ("Controles Salud Mental", "REM-A06"),
    ("AG_Alta programa salud mental", "REM-Gestion"),
    ("AG_Atencion de salud mental adolescente", "REM-Gestion"),
    ("Confirmacion diagnostica salud mental", "REM-A03"),      # otro REM real
    ("Curacion simple", "REM-A28"),                            # no SM
    (_PADDS, "REM-A26"),                                       # A26 pero sección A1
    (_VDI_SM, "REM-A26"),                                      # A26 sección A -> SM
    ("Prioridad - con integrante con problema de salud mental", "REM-19A"),   # consejería
]


def _run(ada_rows, con_maestro=True, mes=(2026, 7)):
    ada = _mk_ada(ada_rows)
    maestro = _mk_maestro(_MAESTRO) if con_maestro else None
    E = tp.procesar(ada, maestro=maestro, mes=mes, log=_quiet)
    return E


# -- Tests --------------------------------------------------------------

def test_gestion_es_perdida():
    E = _run([_a("Consulta De Salud Mental", "ANA"),          # A04 -> tributa
              _a("AG_Alta programa salud mental", "JUAN"),    # Gestion -> PERDIDA
              _a("Controles Salud Mental", "ANA")])           # A06 -> tributa
    assert len(E) == 1, f"esperaba 1 perdida, hubo {len(E)}"
    assert E.iloc[0]["num_rem"].upper() == "REM-GESTION", E.iloc[0]["num_rem"]
    assert E.iloc[0]["profesional"] == "JUAN"


def test_otro_rem_real_tambien_es_perdida():
    # Definición elegida (referente): todo lo no-SM-estadístico es perdido, incluso A03.
    E = _run([_a("Confirmacion diagnostica salud mental", "MARIA")])
    assert len(E) == 1
    assert E.iloc[0]["num_rem"].upper() == "REM-A03"


def test_no_sm_se_ignora():
    E = _run([_a("Curacion simple", "PEDRO")])       # sin mental/demencia -> ni se mira
    assert len(E) == 0


def test_actividad_nueva_no_en_maestro():
    # 'Taller mental raro' no está en el Maestro y no matchea heurística -> PERDIDA.
    # 'Controles Salud Mental por chat' no está en el Maestro pero SÍ matchea heur -> tributa.
    E = _run([_a("Taller mental raro inventado", "LUCIA"),
              _a("Controles Salud Mental por chat", "LUCIA")])
    assert len(E) == 1, f"esperaba 1, hubo {len(E)}"
    assert "NO EN MAESTRO" in E.iloc[0]["num_rem"].upper()


def test_padds_fuera_del_universo_con_maestro():
    # Con Maestro el PADDS ya quedaba fuera del reporte, pero por la razón EQUIVOCADA:
    # caía en TRIBUTA_SM_REM por su NUM REM (REM-A26, sin sección), o sea se daba por
    # trabajo de SM bien tabulado. La salida (E) no cambia; lo que cambia es que ahora
    # se declara como exclusión. Por eso el assert va sobre el LOG, no sobre E: es la
    # única diferencia observable en esta ruta, y es la que hace que el día que
    # TRIBUTA_SM_REM gane granularidad de sección el PADDS no se vuelva 'perdida'.
    lineas = []
    ada = _mk_ada([_a(_PADDS, "SOFIA"), _a("AG_Alta programa salud mental", "JUAN")])
    E = tp.procesar(ada, maestro=_mk_maestro(_MAESTRO), mes=(2026, 7), log=lineas.append)
    assert len(E) == 1, f"esperaba 1 perdida (solo JUAN), hubo {len(E)}"
    assert E.iloc[0]["profesional"] == "JUAN"
    txt = "\n".join(lineas)
    assert "FUERA del universo SM" in txt, txt
    assert "padds" in txt.lower(), txt


def test_padds_fuera_del_universo_sin_maestro():
    # Sin Maestro la heurística NO matchea el PADDS -> antes salía como PERDIDA (falso
    # positivo). La exclusión vive al nivel SM-ish justamente para cubrir esta ruta.
    E = _run([_a(_PADDS, "SOFIA")], con_maestro=False)
    assert len(E) == 0, f"el PADDS no es trabajo perdido de SM, hubo {len(E)}"


def test_vdi_sm_no_se_excluye_de_mas():
    # Guarda simétrica: la VDI de SM (A26 sección A) sigue tributando, con y sin Maestro.
    assert len(_run([_a(_VDI_SM, "ANA")])) == 0
    assert len(_run([_a(_VDI_SM, "ANA")], con_maestro=False)) == 0


def test_por_funcionario_rankea():
    E = _run([_a("AG_Alta programa salud mental", "JUAN"),
              _a("AG_Atencion de salud mental adolescente", "JUAN"),
              _a("AG_Alta programa salud mental", "ANA")])
    pf = E.attrs["tablas"]["Por_Funcionario"]
    assert pf.iloc[0]["Funcionario"] == "JUAN"
    assert int(pf.iloc[0]["N a saco roto"]) == 2


def test_sin_maestro_usa_heuristica():
    # Sin Maestro: 'AG_Alta programa salud mental' es SM-ish y no matchea heurística -> PERDIDA.
    E = _run([_a("AG_Alta programa salud mental", "JUAN"),
              _a("Consulta De Salud Mental", "ANA")], con_maestro=False)
    assert len(E) == 1
    assert E.iloc[0]["num_rem"] == "(sin maestro)"


def test_solo_del_mes():
    E = _run([_a("AG_Alta programa salud mental", "JUAN", fecha="10/07/2026"),
              _a("AG_Alta programa salud mental", "JUAN", fecha="10/06/2026")])
    assert len(E) == 1, "solo la atención de julio cuenta"


# -- Auditorías por ATEN ID: control sin formulario / SM sin consejería --
_FORM_OK = "COLUMBIA-ESCALA DE SEVERIDAD SUICIDA (C-SSRS) 8  ;  Control de Salud Mental"
_CONS = "Prioridad - con integrante con problema de salud mental"


def test_control_sin_formulario():
    E = _run([_a("Controles Salud Mental", "ANA", id="A1", form=_FORM_OK),         # ok
              _a("Controles Salud Mental", "JUAN", run="2-7", id="A2",
                 form="MINIMENTAL ABREVIADO ; Otro formulario"),                   # minimental NO
              _a("Controles de Salud Mental por videollamadas", "LUCIA", id="A3"),  # remoto cuenta
              _a("Acciones remotas de salud mental por llamada", "PEDRO", id="A4"),  # no cuenta
              _a("Consulta De Salud Mental", "ANA", id="A5")])                     # no es control
    t = E.attrs["tablas"]["Ctrl_sin_Formulario"]
    assert sorted(t["aten_id"]) == ["A2", "A3"], list(t["aten_id"])
    assert set(t.columns) >= {"run", "profesional", "estamento"}


def test_sin_formulario_clinico_no_calcula_y_avisa():
    # El test base sin la columna FORMULARIOS CLINICOS = Monitoreo admin: no un 0 callado.
    global _ADA_HDR
    viejo = _ADA_HDR
    _ADA_HDR = viejo[:-1]
    try:
        E = _run([_a("Controles Salud Mental", "ANA")])
    finally:
        _ADA_HDR = viejo
    assert "Ctrl_sin_Formulario" not in E.attrs["tablas"]
    assert any(a[1] == "NO CALCULADO" for a in E.attrs["avisos"]), E.attrs["avisos"]


def test_sm_sin_consejeria_por_atencion():
    _vdi = "Visita domiciliaria integral familia con integrante con problema de salud mental"
    E = _run([_a("Controles Salud Mental", "ANA", id="B1", form=_FORM_OK),
              _a(_CONS, "ANA", id="B1", form=_FORM_OK),                   # misma atencion -> ok
              _a("Consulta De Salud Mental", "JUAN", id="B2"),              # sin consejeria
              _a(_vdi, "SOFIA", id="B3"),                                   # sin consejeria
              _a(_CONS, "SOFIA", id="B4"),                                  # consejeria en OTRA atencion
              _a("Curacion simple", "PEDRO", id="B5")])                     # no SM
    t = E.attrs["tablas"]["Sin_Consejeria"]
    assert sorted(t["aten_id"]) == ["B2", "B3"], list(t["aten_id"])


def test_consulta_sm_de_no_medico_se_acusa():
    """Una «Consulta de salud mental» de un NO médico tributa según el Maestro (A04),
    pero el A04 es solo médico: no entraba a ninguna casilla y el TP tampoco la
    marcaba (auditoría 2026-12-01, M6). Ahora sale en su propia hoja; la del médico no."""
    E = _run([_a("Consulta De Salud Mental", "JUAN", id="C1"),                   # psicólogo
              _a("Consulta De Salud Mental", "ANA", id="C2", instr="Médico"),    # va al A04
              _a("Controles Salud Mental", "SOFIA", id="C3", form=_FORM_OK)])    # no es consulta
    t = E.attrs["tablas"]["Consulta_SM_no_Medico"]
    assert list(t["aten_id"]) == ["C1"], list(t["aten_id"])


def test_stats_auditorias_por_estamento_y_funcionario(tmp_path):
    E = _run([_a("Consulta De Salud Mental", "JUAN", id="S1"),
              _a("Consulta De Salud Mental", "JUAN", id="S2"),
              _a("Consulta De Salud Mental", "SOFIA", id="S3")])
    s = E.attrs["tablas"]["Stats_Auditorias"]
    f = s[(s["auditoria"] == "Sin_Consejeria") & (s["nivel"] == "Funcionario")]
    assert dict(zip(f["profesional"], f["atenciones"])) == {"JUAN": 2, "SOFIA": 1}
    e = s[(s["auditoria"] == "Sin_Consejeria") & (s["nivel"] == "Estamento")]
    assert int(e["atenciones"].sum()) == 3 and int(e["funcionarios"].sum()) == 2
    assert s["barra"].max() == 1
    from openpyxl import load_workbook
    ruta = tp.escribir(E, tmp_path / "tp.xlsx")
    ws = load_workbook(ruta)["Stats_Auditorias"]
    assert len(ws.conditional_formatting) == 1


def test_aten_id_numerico_como_iris():
    # IRIS trae el ATEN ID como número (683.016.530,00 en Excel), float en una fila.
    E = _run([_a("Controles Salud Mental", "ANA", id=683016530.0, form=_FORM_OK),
              _a(_CONS, "ANA", id=683016530),                              # misma atencion
              _a("Consulta De Salud Mental", "JUAN", id=689438471.0)])
    t = E.attrs["tablas"]["Sin_Consejeria"]
    assert list(t["aten_id"]) == ["689438471"], list(t["aten_id"])


# -- Guardarraíl de mes vacío (CLAUDE.md §3: fail loud, como el A05) --
def test_mes_sin_datos_falla_duro():
    """Un ADA que no cubre el mes daría 0 perdidas, y eso se lee como la buena
    noticia que no es. Es archivo/mes equivocado -> ArchivoInvalido."""
    try:
        _run([_a("AG_Alta programa salud mental", "JUAN", fecha="10/07/2025")], mes=(2026, 7))
    except ArchivoInvalido as e:
        assert e.categoria == "mes_vacio" and "07/2026" in str(e)
        return
    raise AssertionError("un ADA que no cubre el mes debió levantar ArchivoInvalido")


def test_cero_perdidas_con_el_mes_cubierto_no_falla():
    """La guarda es sobre la FUENTE: con el mes cubierto, 0 perdidas es un
    resultado legítimo (y el ideal), no un error."""
    E = _run([_a("Consulta De Salud Mental", "ANA", fecha="10/07/2026")])   # tributa -> nada perdido
    assert len(E) == 0


def test_guarda_multihoja_rechaza():
    # ADA con datos en 2 hojas = modificado -> el loader debe rechazar.
    p = _TMP / "modificado.xlsx"
    wb = openpyxl.Workbook(); ws = wb.active
    ws.append(_ADA_HDR); ws.append(["1-1", "AT1", "10/07/2026", "Consulta De Salud Mental",
                                    "x", "Médico(a)", "ANA", "Esp", "F", "30 años"])
    wb.create_sheet("TablaDinamica").append(["pivote", "aqui"])
    wb.save(p)
    try:
        tp.procesar(p, mes=(2026, 7), log=_quiet)
        assert False, "debió rechazar el archivo modificado"
    except ArchivoInvalido as e:
        assert e.categoria == "modificado"


def test_guarda_una_hoja_pasa():
    p = _mk_ada([_a("Consulta De Salud Mental", "ANA")])   # 1 hoja con datos -> pasa
    verificar_hoja_unica(p)   # no debe levantar


def test_maestro_que_no_reconoce_nada_del_mes_se_avisa():
    """Ronda 9, 2a pasada: un Maestro cargado que no reconoce NINGUNA actividad del mes
    dejaba todo en la heuristica sin aviso (el aviso HEURISTICA solo salia sin Maestro)."""
    ada = _mk_ada([_a("Taller de salud mental comunitaria", "ANA")])
    E = tp.procesar(ada, maestro=_mk_maestro([("OTRA COSA DISTINTA", "")]), mes=(2026, 7), log=_quiet)
    assert any(a[1] == "HEURISTICA" for a in E.attrs["avisos"]), E.attrs["avisos"]
    E = tp.procesar(ada, maestro=_mk_maestro([("Taller de salud mental comunitaria", "")]),
                    mes=(2026, 7), log=_quiet)
    assert not any(a[1] == "HEURISTICA" for a in E.attrs["avisos"]), E.attrs["avisos"]


def test_maestro_por_actividad_en_atencion_de_varias():
    """2.0.21: el Maestro se buscaba con la celda canónica ENTERA ('A; B'), que solo
    calza si la atención tiene UNA actividad. Un mes de Control + Consejería caía
    entero a la heurística, con el aviso «no reconoce ninguna actividad»."""
    E = _run([_a("Controles Salud Mental", "ANA", id="M1"),
              _a(_CONS, "ANA", id="M1"),                                  # A06 + A19a
              _a("AG_Alta programa salud mental", "JUAN", id="M2"),
              _a("Curacion simple", "JUAN", id="M2")])                    # Gestion + A28
    assert not any(a[1] == "HEURISTICA" for a in E.attrs["avisos"]), E.attrs["avisos"]
    assert len(E) == 1 and E.iloc[0]["profesional"] == "JUAN", E
    assert E.iloc[0]["num_rem"].upper() == "REM-GESTION; REM-A28", E.iloc[0]["num_rem"]


def test_una_actividad_que_tributa_salva_la_atencion():
    """Decisión del autor (2.0.21): si alguna actividad de la atención tributa a SM, la
    atención quedó en el REM y no es saco roto, aunque otra hermana no tribute."""
    E = _run([_a("Consulta De Salud Mental", "ANA", id="S1"),
              _a("AG_Alta programa salud mental", "ANA", id="S1")])
    assert len(E) == 0, E


def test_actividad_fuera_del_maestro_avisa_parcial():
    """Una actividad SM-ish que no está en el Maestro va por heurística: antes solo se
    avisaba si NINGUNA calzaba, y el caso parcial era callado."""
    E = _run([_a("Consulta De Salud Mental", "ANA", id="P1"),
              _a("Taller mental raro inventado", "ANA", id="P2")])
    assert any(a[1] == "HEURISTICA" for a in E.attrs["avisos"]), E.attrs["avisos"]


def test_acepta_el_maestro_ya_cargado_y_no_lo_relee():
    """Ronda 12: la GUI tiene que abrir el Maestro cargado a mano ANTES de escribir nada
    (para poder preguntar «¿seguir sin el?» si no sirve), y botaba el resultado para que el
    TP lo volviera a leer: 8,6 MB y ~12 s de parseo, dos veces por corrida. `dfm=` es el
    gemelo del `d=` del ADA."""
    import programas.rem_utils as ru
    ada = _mk_ada([_a("AG_Alta programa salud mental", "JUAN")])
    dfm = ru.cargar_maestro(_mk_maestro(_MAESTRO))
    veces = []
    previo = ru.cargar_maestro
    ru.cargar_maestro = lambda *a, **k: veces.append(1) or previo(*a, **k)
    try:
        E = tp.procesar(ada, maestro="maestro_ya_cargado.xlsx", mes=(2026, 7), log=_quiet,
                        dfm=dfm)
    finally:
        ru.cargar_maestro = previo
    assert not veces, "releyo el Maestro habiendolo recibido en dfm"
    assert len(E) == 1 and E.iloc[0]["num_rem"].upper() == "REM-GESTION", E.attrs


# ======================================================================
# Rango de meses (docs/rango_meses_plan.md §4.3, §6)
# ======================================================================
def test_rango_distintos_no_se_triplican():
    """§6.2 del plan: el mismo RUN a saco roto en 3 meses -> 'pacientes afectados' = 1
    en el rango (nunique sobre TODO el período), no 3; 'N atenciones' SÍ suma 3."""
    ada = _mk_ada([
        _a("AG_Alta programa salud mental", "JUAN", run="1-1", fecha="10/07/2026"),
        _a("AG_Alta programa salud mental", "JUAN", run="1-1", fecha="10/08/2026"),
        _a("AG_Alta programa salud mental", "JUAN", run="1-1", fecha="10/09/2026"),
    ])
    meses = [(2026, 7), (2026, 8), (2026, 9)]
    E = tp.procesar_rango(ada, maestro=_mk_maestro(_MAESTRO), meses=meses, log=_quiet)
    assert len(E) == 3

    def valor(etiqueta):
        r = E.attrs["tablas"]["TP_Resumen"]
        return int(r.loc[r["Indicador"].str.contains(etiqueta), "Valor"].iloc[0])
    assert valor("pacientes afectados") == 1
    assert valor("saco roto") == 3

    pm = E.attrs["tablas"]["Por_Mes"]
    assert list(pm["Mes"]) == ["2026-07", "2026-08", "2026-09"]
    assert list(pm[tp._COL_POR_MES]) == [1, 1, 1]


def test_rango_mes_vacio_en_medio_falla_nombrandolo():
    """§6.3 del plan, gemelo del TP: `exigir_cada_mes` falla POR MES aunque el rango
    completo (jul + sep) tenga datos."""
    ada = _mk_ada([
        _a("AG_Alta programa salud mental", "JUAN", fecha="10/07/2026"),
        _a("AG_Alta programa salud mental", "JUAN", fecha="10/09/2026"),
    ])
    try:
        tp.procesar_rango(ada, maestro=_mk_maestro(_MAESTRO),
                          meses=[(2026, 7), (2026, 8), (2026, 9)], log=_quiet)
        assert False, "debió levantar ArchivoInvalido"
    except ArchivoInvalido as e:
        assert e.categoria == "mes_vacio" and "08/2026" in str(e), str(e)


def test_rango_un_solo_mes_igual_a_procesar():
    """§6.4 del plan: con un solo mes, `procesar_rango` da lo mismo que `procesar`."""
    ada = _mk_ada([_a("AG_Alta programa salud mental", "JUAN", fecha="10/07/2026")])
    maestro = _mk_maestro(_MAESTRO)
    E1 = tp.procesar(ada, maestro=maestro, mes=(2026, 7), log=_quiet)
    E2 = tp.procesar_rango(ada, maestro=maestro, meses=[(2026, 7)], log=_quiet)
    assert len(E1) == len(E2) == 1
    assert E1.attrs["mes"] == E2.attrs["mes"] == (2026, 7)
    assert "Por_Mes" not in E2.attrs["tablas"]


# -- El merge de la GUI 2.0 (1.9.17): las auditorias sobre la forma CANONICA ------

def test_control_sm_no_se_arma_con_tokens_de_dos_actividades():
    """La mascara del A32F2 son DOS tokens sueltos ("controles" + "salud mental por"),
    porque la actividad real es "Controles DE Salud Mental POR llamadas telefonicas".
    Sobre la celda canonica, que trae TODAS las actividades de la atencion unidas, uno
    puede venir de cada actividad y NINGUNA ser un Control SM: la atencion caia en
    Ctrl_sin_Formulario sin serlo -- falso positivo callado en una auditoria que se usa
    para ir a buscar registros incompletos. Se evalua `por_actividad`."""
    E = _run([_a("Controles de pie diabetico", "ANA", id="C1"),
              _a("Consulta de salud mental por psicologo", "ANA", id="C1"),
              _a("Controles de Salud Mental por videollamadas", "LUIS", id="C2")])
    t = E.attrs["tablas"]["Ctrl_sin_Formulario"]
    assert list(t["aten_id"]) == ["C2"], list(t["aten_id"])


def test_las_auditorias_dan_lo_mismo_desde_iris_que_desde_el_monitoreo():
    """El sentido entero de `_una_fila_por_atencion` (ronda 12): los dos formatos, el
    MISMO numero. Este es el test que habria cazado solo el choque del merge -- la rama
    movio la forma canonica aguas arriba y `auditar_atenciones` (main 1.9.16) seguia
    resolviendo el multilinea por su cuenta, con su propio groupby por ATEN ID.

    La misma atencion en los dos formatos: IRIS la trae en UNA fila con sus actividades
    juntas; el Monitoreo la abre en una fila por actividad, con la cabecera solo en la
    1a. Ojo que el Monitoreo NO trae FORMULARIOS CLINICOS, asi que ahi Ctrl_sin_Formulario
    no se calcula (aviso NO CALCULADO): lo comparable entre los dos es Sin_Consejeria."""
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from contratos_fuentes import Contrato, escribir, plantilla
    from programas.rem_utils import cargar_atenciones, _rango_mes

    def _fx(ref, filas, sufijo):
        b, h, pl = plantilla(Contrato(id=ref, cubre=(), llamar=None, fila={}, ref=ref))
        return escribir(_TMP / f"dosfmt_{sufijo}_{ref}", b, h, filas, pl)
    ctrl = "CONTROLES SALUD MENTAL"
    cons = "PRIORIDAD - CON INTEGRANTE CON PROBLEMA DE SALUD MENTAL"     # A19a 97
    pie = "CONTROLES DE PIE DIABETICO"
    consulta = "CONSULTA DE SALUD MENTAL POR PSICOLOGO"
    # At. 1: control SM CON consejeria -> no sale. At. 2: pie + consulta SM, sin
    # consejeria -> sale por la consulta, y NO por un "Control SM" que no existe.
    iris = _fx("ATENCIONESDIAGNOSTICOSACTIVIDADES_iris.xlsx", [
        {"NUMERO TIPO IDENTIFICACION": "11111111-1", "ATEN ID": "901",
         "FECHA ATENCION": "05/08/2026", "ACTIVIDADES": f"{ctrl}; {cons}",
         "DIAGNOSTICOS": "F32.1", "INSTRUMENTO": "MEDICO", "TIPO ATENCION": "CONTROL",
         "PROFESIONAL ATENCION": "DR X"},
        {"NUMERO TIPO IDENTIFICACION": "11111111-1", "ATEN ID": "902",
         "FECHA ATENCION": "06/08/2026", "ACTIVIDADES": f"{pie}; {consulta}",
         "DIAGNOSTICOS": "F32.1", "INSTRUMENTO": "MEDICO", "TIPO ATENCION": "CONSULTA",
         "PROFESIONAL ATENCION": "DR Y"}], "iris")
    mon = _fx("Monitoreo_de_Actividades_anonimizado.xlsx", [
        {"N°": 1, "RUN": "11111111-1", "FECHA CONSULTA": "05/08/2026", "AÑOS": 40,
         "ACTIVIDAD Y/O PROCEDIMIENTO": ctrl, "DIAGNÓSTICO": "DEPRESION",
         "INSTRUMENTO": "MEDICO", "TIPO DE ATENCIÓN": "CONTROL", "FUNCIONARIO": "DR X"},
        {"N°": 1, "ACTIVIDAD Y/O PROCEDIMIENTO": cons},
        {"N°": 2, "RUN": "11111111-1", "FECHA CONSULTA": "06/08/2026", "AÑOS": 40,
         "ACTIVIDAD Y/O PROCEDIMIENTO": pie, "DIAGNÓSTICO": "DEPRESION",
         "INSTRUMENTO": "MEDICO", "TIPO DE ATENCIÓN": "CONSULTA", "FUNCIONARIO": "DR Y"},
        {"N°": 2, "ACTIVIDAD Y/O PROCEDIMIENTO": consulta}], "mon")
    ini, fin = _rango_mes((2026, 8))
    n = {}
    for etiqueta, ruta in (("iris", iris), ("monitoreo", mon)):
        d = cargar_atenciones(ruta, log=_quiet)
        E = tp.analizar(d, ini, fin, log=_quiet)
        t = E.attrs["tablas"]["Sin_Consejeria"]
        n[etiqueta] = (len(t), sorted(t["actividades"]))
    assert n["iris"][0] == n["monitoreo"][0] == 1, n
    assert n["iris"][1] == n["monitoreo"][1], n     # la MISMA atencion, no otra
    assert "Ctrl_sin_Formulario" not in tp.analizar(
        cargar_atenciones(mon, log=_quiet), ini, fin, log=_quiet).attrs["tablas"]


# -- Agenda vs actividad (Citas por Estado) + motor generico -----------
import dataclasses                                       # noqa: E402

import programas.trabajo_perdido as motor               # noqa: E402
from programas.rem_utils import OpcionalInvalido, cargar_citas, norm   # noqa: E402

_N_CITAS = [0]


def _mk_citas(rows, ref="Citas_por_Estado_iris.xlsx"):
    """Export 'Citas por Estado' SINTETICO sobre el encabezado REAL de refs_tablas/.
    rows = [dict(run, fecha, inicio, agenda, instr)]."""
    from contratos_fuentes import Contrato, escribir, plantilla
    b, h, pl = plantilla(Contrato(id=ref, cubre=(), llamar=None, fila={}, ref=ref))
    filas = [{"NUMERO TIPO IDENTIFICACION": r["run"], "FECHA CITA": r["fecha"],
              "FECHA INICIO ATENCION": r.get("inicio", r["fecha"]),
              "TIPO ATENCION": r["agenda"], "INSTRUMENTO": r.get("instr", "Psicólogo(a)")}
             for r in rows]
    _N_CITAS[0] += 1
    return escribir(_TMP / f"citas{_N_CITAS[0]}_{ref}", b, h, filas, pl)


def _c(run, agenda, fecha="10/07/2026", inicio=None, instr="Psicólogo(a)"):
    return dict(run=run, agenda=agenda, fecha=fecha, instr=instr,
                **({} if inicio is None else {"inicio": inicio}))


def _con_citas(ada_rows, citas_rows, cfg=None, mes=(2026, 7)):
    ada = _mk_ada(ada_rows)
    citas = _mk_citas(citas_rows)
    if cfg is None:
        return tp.procesar(ada, mes=mes, log=_quiet, citas=citas)
    return motor.procesar_rango(cfg, ada, meses=[mes], log=_quiet, citas=citas)


def _debe_levantar(clase, fn):
    try:
        fn()
    except clase as e:
        return e
    raise AssertionError(f"tenia que levantar {clase.__name__}")


def _resumen(E, fragmento):
    r = E.attrs["tablas"]["TP_Resumen"]
    return int(r[r["Indicador"].str.contains(fragmento, regex=False)]["Valor"].iloc[0])


def test_agenda_calza_por_run_dia_y_estamento():
    E = _con_citas(
        [_a("Controles Salud Mental", "ANA", run="1-1"),
         _a("Consulta De Salud Mental", "ANA", run="2-2"),
         _a("Consulta De Salud Mental", "ANA", run="3-3")],        # sin cita
        [_c("1-1", "Control Salud Mental"), _c("2-2", "Morbilidad")])
    t = E.attrs["tablas"]["Agenda_vs_Actividad"]
    fila = lambda ag: t[t["Agenda"] == ag].iloc[0]
    assert len(t) == 2, t
    assert fila("Control Salud Mental")["Actividad"] == "Controles Salud Mental"
    assert float(fila("Control Salud Mental")["% de la agenda"]) == 100.0
    assert fila("Morbilidad")["Actividad"] == "Consulta De Salud Mental"
    assert fila("Morbilidad")["¿Agenda SM?"] == "NO", fila("Morbilidad")
    assert fila("Control Salud Mental")["¿Agenda SM?"] == "SI"
    assert _resumen(E, "sin cita") == 1
    assert "Agenda_Descalce" not in E.attrs["tablas"]       # CONFIG SM: agenda=() a proposito
    assert not any(a[0] == "Agenda vs actividad" for a in E.attrs["avisos"])


def test_porcentaje_dentro_de_la_agenda():
    E = _con_citas(
        [_a("Controles Salud Mental", "ANA", run="1-1"),
         _a("Controles Salud Mental", "ANA", run="2-2"),
         _a("Consulta De Salud Mental", "ANA", run="3-3"),
         _a("Consulta De Salud Mental", "ANA", run="4-4")],
        [_c(r, "Control Salud Mental") for r in ("1-1", "2-2", "3-3", "4-4")])
    t = E.attrs["tablas"]["Agenda_vs_Actividad"].set_index("Actividad")
    assert float(t.loc["Controles Salud Mental", "% de la agenda"]) == 50.0
    assert int(t.loc["Consulta De Salud Mental", "N atenciones"]) == 2


def test_cita_sin_atencion_no_calza():
    # La cita de 1-1 no tiene FECHA INICIO ATENCION (NSP/anulada): no es su agenda.
    E = _con_citas(
        [_a("Consulta De Salud Mental", "ANA", run="1-1"),
         _a("Consulta De Salud Mental", "ANA", run="2-2")],
        [_c("1-1", "AGENDA FANTASMA", inicio=""), _c("2-2", "Morbilidad")])
    t = E.attrs["tablas"]["Agenda_vs_Actividad"]
    assert list(t["Agenda"]) == ["Morbilidad"], t
    assert _resumen(E, "sin cita") == 1


def test_cruce_vacio_es_opcional_invalido_citas():
    e = _debe_levantar(OpcionalInvalido, lambda: _con_citas(
        [_a("Consulta De Salud Mental", "ANA", run="1-1")], [_c("9-9", "Morbilidad")]))
    assert e.entrada == "citas" and e.categoria == "cruce_vacio", (e.entrada, e.categoria)


def test_citas_de_otro_mes_fallan_como_opcional():
    e = _debe_levantar(OpcionalInvalido, lambda: _con_citas(
        [_a("Consulta De Salud Mental", "ANA", run="1-1")],
        [_c("1-1", "Morbilidad", fecha="10/06/2026")]))
    assert e.entrada == "citas" and e.categoria == "mes_vacio", (e.entrada, e.categoria)


def test_cita_futura_no_es_citas_por_estado():
    from contratos_fuentes import Contrato, escribir, plantilla
    ref = "Cita_Futura_iris.xlsx"
    b, h, pl = plantilla(Contrato(id=ref, cubre=(), llamar=None, fila={}, ref=ref))
    ruta = escribir(_TMP / ref, b, h, [{"NUMERO TIPO IDENTIFICACION": "11111111-1",
                                        "TIPO ATENCION": "Control", "INSTRUMENTO": "Médico"}], pl)
    e = _debe_levantar(ArchivoInvalido, lambda: cargar_citas(str(ruta), log=_quiet))
    assert e.categoria == "sin_columnas", e.categoria


def test_sin_citas_avisa_no_calculado():
    E = _run([_a("Consulta De Salud Mental", "ANA")])
    assert "Agenda_vs_Actividad" not in E.attrs["tablas"]
    av = [a for a in E.attrs["avisos"] if a[0] == "Agenda vs actividad"]
    assert len(av) == 1 and av[0][1] == "NO CALCULADO", E.attrs["avisos"]


_REGLA = motor.ReglaAgenda(("control", "salud mental"), ("controles salud mental",), "x")


def test_regla_agenda_detecta_descalce_y_no_el_que_cumple():
    cfg = dataclasses.replace(tp.CONFIG, agenda=(_REGLA,))
    E = _con_citas(
        [_a("Consulta De Salud Mental", "ANA", run="1-1"),                   # descalce
         _a("Controles Salud Mental", "ANA", run="2-2", id="X2"),            # cumple
         _a("Curacion simple", "ANA", run="2-2", id="X2"),                   # ... junto a otra
         _a("Controles", "ANA", run="3-3", id="X3"),                         # repartida en dos
         _a("Salud mental", "ANA", run="3-3", id="X3")],
        [_c(r, "Control Salud Mental") for r in ("1-1", "2-2", "3-3")], cfg=cfg)
    t = E.attrs["tablas"]["Agenda_Descalce"]
    assert sorted(t["run"]) == ["1-1", "3-3"], t       # 2-2 NO: su actividad esta, junto a otra
    assert _resumen(E, "descalce") == 2


def test_config_de_otro_programa():
    cfg = motor.ConfigTP(
        id="resp_trabajo_perdido", sigla="RESP", red=("respirat",),
        tributa_rem=frozenset({norm("REM-A23")}), casillas="A23", tag="resp",
        heuristica=lambda A: A.str.contains("SALA", regex=False))
    lineas = []
    ada = _mk_ada([_a("Control respiratorio X", "ANA"),      # Maestro -> A23: tributa
                   _a("Control respiratorio Y", "JUAN"),     # Maestro -> Gestion: perdida
                   _a("Control respiratorio SALA nuevo", "LUIS"),   # fuera del Maestro, SALA
                   _a("Curacion simple", "PEDRO")])          # no es del programa
    mae = _mk_maestro([("Control respiratorio X", "REM-A23"),
                       ("Control respiratorio Y", "REM-Gestion")])
    E = motor.procesar_rango(cfg, ada, maestro=mae, meses=[(2026, 7)], log=lineas.append)
    assert list(E["profesional"]) == ["JUAN"], E
    txt = "\n".join(lineas)
    assert "[resp]" in txt and "RESP" in txt and "a SACO ROTO (no tributan a A23)" in txt, txt
    assert E.attrs["modulo"] == "resp_trabajo_perdido"


def _main():
    pruebas = [v for k, v in sorted(globals().items())
               if k.startswith("test_") and callable(v)]
    fallos = 0
    for fn in pruebas:
        try:
            fn(); print(f"PASS  {fn.__name__}")
        except AssertionError as e:
            fallos += 1; print(f"FAIL  {fn.__name__} -> {e or 'assert'}")
        except Exception as e:  # noqa: BLE001
            import traceback
            fallos += 1; print(f"ERROR {fn.__name__} -> {type(e).__name__}: {e}")
            traceback.print_exc()
    print("-" * 50)
    print(f"{len(pruebas) - fallos}/{len(pruebas)} OK" + (f" ({fallos} problemas)" if fallos else ""))
    return 1 if fallos else 0


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    sys.exit(_main())
