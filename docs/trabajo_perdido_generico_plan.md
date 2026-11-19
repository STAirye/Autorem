<!--
This document was generated with the assistance of Claude Sonnet 5.5 (Anthropic).
The human author reviewed, modified, and integrated the content.

Author: Simon Tobar - CESFAM Dr. Luis Ferrada Urzua (APS, SSMC)
Copyright (C) 2026 Simon Tobar
SPDX-License-Identifier: GPL-3.0-or-later
Version: 2.1.0
-->

> **LISTO Y MERGEADO** — 2026-11-19, en 2.1.0 (commit `f1ae99e`, tag `2.1.0`).
> Se conserva como registro: lo citan CHANGELOG.md, programas/CLAUDE.md y modulos/CLAUDE.md.
> Lo único abierto (las `ReglaAgenda` del SM, a partir de un mes real) se sigue en el §12
> del CLAUDE.md raíz, no acá.

# Plan — Trabajo Perdido genérico + Agenda vs Actividad (2.1.0)

Estado: **implementado en 2.1.0**; queda pendiente escribir las `ReglaAgenda` del SM
mirando un mes real (ver «Lo que falta»).

## Por qué

`modulos/rem_sm_trabajo_perdido.py` (2.0.21) detectaba las atenciones «saco roto» de
Salud Mental con todo lo *del programa* cableado como constante SM (la red `mental` /
`demencia`, `EXCLUIR_SMISH`, `TRIBUTA_SM_REM`, la heurística, las auditorías, los textos
«SM»). Se pidió dos cosas:

1. **Generalizar:** un motor que cualquier programa use declarando una config, con SM
   como primera config y **resultados idénticos** a los de antes.
2. **Comparar el nombre de la agenda con la actividad registrada:** el cupo en que se
   citó al paciente («Control Salud Mental») contra lo que el funcionario anotó.

## Fase 1 — Motor genérico (`programas/trabajo_perdido.py`)

- `ConfigTP` (por programa): `id`, `sigla`, `red`, `tributa_rem`, `heuristica`,
  `casillas`, `excluir`, `auditorias`, `tag`, `agenda`.
- `analizar`, `procesar_rango`, `escribir` y las tablas (`TP_Resumen`, `Por_Actividad`,
  `Por_Funcionario`, `Por_Mes`) viven en el motor. El log y el resumen usan `cfg.sigla`.
- `modulos/rem_sm_trabajo_perdido.py` quedó como **CONFIG SM + auditorías**
  (`Ctrl_sin_Formulario`, `Sin_Consejeria`) + envoltorios `procesar` / `procesar_rango` /
  `analizar` con la misma firma de antes (la GUI y `autorem.TAREAS` no cambian).
- Verificado: el refactor da idéntico a HEAD (4 corridas) y los 28 tests TP originales
  siguen verdes.

### Cómo sumar otro programa

1. Un archivo `modulos/rem_<prog>_trabajo_perdido.py` con su `ConfigTP` (red,
   `tributa_rem` = los NUM REM del Maestro que sí caen en sus casillas, heurística de
   respaldo, auditorías propias si las hay) y los envoltorios + `TAREA`.
2. Una entrada en `programas/cobertura.py` (`tests/test_cobertura.py` falla si falta).
3. **No** se agregó ninguno en 2.1.0: sin validar contra datos reales sería un número
   plausible pero mal.

## Fase 2 — Agenda vs Actividad

### Decisiones

- **Agenda = columna `TIPO ATENCION` del export IRIS «Citas por Estado»** (Datos Madre >
  Citas). Ojo: `TIPO ATENCION` y `TIPO DE CUPO` son columnas distintas.
- **Llave del cruce = RUN + día + estamento.** Ese export **no trae `ATEN ID` ni
  `ACTIVIDADES`**, así que no hay llave por atención. Si el mismo día y estamento hay dos
  citas con agendas distintas, quedan las dos unidas por `SEP_ACTIVIDADES` (se ve en la
  tabla).
- Solo cuentan las citas **con atención** (`FECHA INICIO ATENCION` no vacía): una cita NSP
  o anulada no es la agenda de ninguna atención.
- **Pseudomaestro de agendas: descartado.** Una lista de agendas del centro no
  generaliza a otros centros; el nombre sale del propio export.
- **Reglas en el código, vacías para SM** hasta mirar un mes real: `ReglaAgenda(agenda,
  espera, nota)`, evaluada **por actividad** (`rem_utils.por_actividad`), para no repetir
  el bug de dos tokens repartidos en actividades distintas.
- **El reporte «Cita futura»** (el otro export de Citas) no sirve: no trae `FECHA CITA`
  ni `FECHA INICIO ATENCION` -> `ArchivoInvalido('sin_columnas')`.

### Fail loud

- `cargar_citas` va por `cargar_canonico` (`requeridas` RUN/FECHA/INICIO/AGENDA/INSTR;
  `no_vacias` RUN/INICIO/AGENDA) y tiene **contrato** (`tests/contratos_fuentes.py`).
- Es un **opcional** (`with opcional("citas")`, se carga PRIMERO): mes sin citas
  (`exigir_cada_mes`) o un cruce que no calza **ninguna** atención (`cruce_vacio`) ->
  `OpcionalInvalido`; la GUI pregunta «¿seguir sin él?» y la LEEME dice `OMITIDO`. Que
  muchas atenciones queden «sin cita» sí es legítimo (espontáneas, sobrecupo).
- Sin citas: no salen las hojas de agenda y la LEEME avisa «Agenda vs actividad / NO
  CALCULADO». Nunca un 0 callado.

### Salida

- `Agenda_vs_Actividad`: cada par (agenda, actividad registrada) con N atenciones, N
  funcionarios, N pacientes, % dentro de la agenda y las banderas «¿Agenda SM?» /
  «¿Actividad SM?». Universo: atenciones donde la agenda **o** alguna actividad cae en la
  `red` del programa. Es la vista para mirar a ojo.
- `Agenda_Descalce` (solo si el programa define reglas): atenciones cuya agenda cumple una
  regla y que no traen ninguna actividad esperada. Una atención cuya actividad esperada
  viene junto a otra **no** es descalce.

### GUI

`gui/paginas/sm.py`: input opcional «Citas por Estado (opc, agenda)». Igual que el
Maestro, se carga y se cruza **antes** de escribir nada para que un archivo malo dispare
la pregunta de `runner.sin_opcional` (el TP corre en su propio `try`, que lo habría
dejado en un «no se generó»).

## Lo que falta

- **Escribir las `ReglaAgenda` del SM** mirando `Agenda_vs_Actividad` de un mes real, con
  Simón; no a priori. Mismo criterio literal-antes-que-amplio que `EXCLUIR_SMISH`.
- Columna «N descalces agenda» en `Por_Funcionario` (idea original, no implementada).
- Validar contra datos reales el cruce por RUN + día + estamento (formatos de RUN,
  estamentos distintos entre ADA y citas).
- El TP no tributa a ninguna casilla: no lleva macro de `checks_excel/`.
