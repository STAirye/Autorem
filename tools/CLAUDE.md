<!--
This document was generated with the assistance of Claude Fable 5 and Claude Opus 5 (Anthropic).
The human author reviewed, modified, and integrated the content.
Author: Simón Tobar — CESFAM Dr. Luis Ferrada Urzúa (APS, SSMC)
SPDX-License-Identifier: GPL-3.0-or-later
-->

# tools/ — desarrollo, privacidad y build

Se carga al trabajar en `tools/`. Los `§N` son las anclas del [CLAUDE.md raíz](../CLAUDE.md).

## Herramientas

| Archivo | Rol |
|---|---|
| `hook_pre_commit_rut.py` | **El check anti-RUT** (§8.2), en pre-commit y commit-msg. |
| `check_cp1252.py` | **El check** de que los `.py` sean cp1252-safe. |
| `check_version.py` | **El check** de versionado y contadores (§9). `--arreglar` · `--bump X.Y.Z`. |
| `check_fuentes.py` | **El check** de que todo lector de planillas del usuario tenga CONTRATO (`tests/contratos_fuentes.py`) y lo cumpla. Corre solo lo que el commit toca; `--todo` corre todo. Skill `tests-fuentes`. |
| `hooks_git.py` | **El instalador** que comparten los 4 checks (`encadenar()`) + `--instalar`, que instala y verifica todos (§8.2). |
| `catalogos_deis.py` | Mantenedor de catálogos: `--check` / `--fetch` / `--slim` (§14). |
| `scan_catalogo.py` | Escáner de PII antes de versionar un catálogo. |
| `limpiar_refs.py` | Deja en **banner + encabezado** lo que entra a `refs_tablas/` (libro nuevo, escaneado antes de escribirse). Skill `limpiar-refs`; lo vigila `tests/test_refs_tablas.py`. |
| `slim_maestro.py` | Genera el Maestro de Actividades slim comprimido. |
| `correr_tests.py` | **La suite completa en 3 procesos**, un archivo por proceso: ~30 s (2.0.16; 47 s en 2.0.14 con Tcl 9; en 2.0.2 eran 194 s -> 103 s). No reemplaza a `pytest` (para depurar un test suelto, pytest directo da mejor traceback). El reparto es por ARCHIVO y **no** por test suelto a propósito -> ver abajo. |

**¿Por qué el check anti-RUT y `hooks_git.py` son archivos separados?** Porque son
cosas distintas: uno **revisa**, el otro **instala**. Hasta 1.9.5 cada uno de los 3
checks traía su propia copia del instalador, y las copias divergieron: la de
`check_cp1252` dejaba su línea **después** del `exit 0`, o sea instalada y sin correr
nunca. `hooks_git.py` es la fuente única de esa lógica.

## Correr la suite: por qué 3 procesos y no `xdist -n auto`

```bash
python tools/correr_tests.py        # ~30 s (2.0.16)
```

> **2.0.16:** se cortó el trinquete de layout de `widgets.etiqueta_envolvente`
> (gui/CLAUDE.md) y `test_gui_construccion` bajó de ~46 s a **~20 s**: la suite entera
> queda en **~30 s** y el wall ya no es la GUI sino el proceso más cargado del resto.
> Era exactamente la palanca que decía el párrafo de abajo — «abaratar la GUI» —, y
> costó una línea.

> **Remedido en 2.0.14** (Python 3.14 + Tcl 9, mismo PC): 3 procesos = **~47 s**, y
> el wall **es** `test_gui_construccion` solo (~46 s); los otros dos procesos terminan
> a los 24 y 32 s. **La penalización por competencia de abajo ya no aparece.** Limitar
> los hilos de BLAS o bajarle la prioridad a los procesos no-Tk: medido, da lo mismo
> ([docs/evanesced/suite-2.0.14/](../docs/evanesced/suite-2.0.14/)). Lo de abajo es la
> medición de 2.0.2 y se conserva por el razonamiento, que sigue valiendo: **la única
> palanca es abaratar la GUI**. Comparar tiempos con al menos dos corridas: una suelta
> dio 84 s y no se repitió.

La culpa de todo es **Tk**. `test_gui_construccion.py` abre la ventana de verdad, se
lleva **90 s de los 191 s** de la suite y **no se paraleliza**: dos procesos Tk en
Windows se frenan entre sí. Medido en 2.0.2, ese archivo tarda **74 s solo** y 96 /
102 / 109 s con 1 / 2 / 3 procesos compitiendo al lado. O sea el wall de la suite es
`max(gui_penalizada(N), resto / (N-1))`, y esa fórmula predice las corridas reales
(N=2 -> 106 s · N=3 -> **103 s** · N=4 -> 110 s). De ahí dos cosas:

- **Más procesos no es mejor** pasado N=3: la GUI se degrada más rápido de lo que se
  acelera el resto. Por eso el default es 3 y no `os.cpu_count()`.
- **Todo Tk tiene que caer en UN proceso**, y por eso el reparto es por archivo.
  Repartir por test suelto — que es lo que hace `xdist -n auto` — esparce los tests de
  Tk entre todos los workers: es justo el caso malo, y medido dio peor. Si algún día se
  instala xdist, el equivalente honesto es `--dist loadfile`, nunca `-n auto` a secas.

El **piso duro** son esos 74 s de la GUI sola: no hay reparto que lo baje. Para ganar
más hay que hacer la GUI más barata — lo que ya empezó la 2.0.2, que la bajó de 106 s
a 90 s pese a sumar 5 tests —, no sumar procesos.

`PESOS` en el script solo **ordena** el reparto: un archivo que no esté ahí entra con
un peso por defecto y el reparto sigue funcionando. No hay que mantenerlo al día para
que corra, solo para que reparta bien.

**Los tests no están en el pre-commit** y esto no los mete: `check_version` cuenta los
`def test_` con regex justamente para no correr pytest en cada commit.

## §8 Privacidad (detalle)

- **Repo y datos separados:** el repo fuera de OneDrive, los exports con PII en la
  carpeta de trabajo. La herramienta lee por ruta.
- El único identificador en la salida es el **RUT**.
- El `.gitignore` excluye `*.xlsx/*.xls/*.csv`. `refs_tablas/` usa whitelist por archivo.
- Una planilla para debug dentro del repo va **anonimizada**.

### §8.1 Incidente sep-2026: un RUT real en el repo público

**Qué pasó.** Un RUT de una persona real vivió ~2 meses como «ejemplo» en CLAUDE.md y
`legacy/`, desde el commit inicial. El `.gitignore` esperaba la PII en planillas, no
en un comentario: **la malla tenía el tamaño equivocado**.

**Remediación:**
- Purga del árbol.
- `git filter-repo --replace-text` **y** `--replace-message` (son pasos separados).
- Repo borrado y recreado en GitHub: un `push --force` no basta, porque GitHub sirve
  los SHA viejos por URL.
- Hook anti-RUT.
- **Borrar todo clon anterior a la reescritura:** un `reset --hard` no limpia
  `.git/objects`. Ojo con los clones anidados.

**Desenlace:** jurídica del SSMC confirmó que, sin información clínica asociada, no
requiere acciones formales. **La regla queda igual:** un RUT nunca es un buen ejemplo.
Usar `11111111-1`. Un fixture que necesita un RUT con DV **válido** lo arma al correr
(`f"{cuerpo}-{dv(cuerpo)}"`), nunca escrito en el archivo. Hasta la 2.1.1 el hook dejaba
pasar los cuerpos que empiezan en `1000`, pero ese rango tiene RUTs reales (auditoría M12).

**Reincidencia dic-2026 (2.1.6): se arregló sin purgar.** Un code-review encontró un RUT
con DV válido en `docs/evanesced/gui-2.0_revision/sesion-principal/r11/ffill.py`, un
fixture armado a mano para un repro en la 1.9.17 (sep-2026), cuando todavía funcionaba la
excepción del `1000`. Pasó una semana más después de M12 porque **el hook revisa solo lo
que entra en el commit**: cuando se endurece, lo que ya estaba en el árbol no lo vuelve a
revisar nadie. El barrido de toda la historia (blobs y mensajes, todas las ramas y tags)
encontró **solo ese caso**.
- **Por qué no se purgó** (decisión del autor): en FONASA el RUT figura como de una
  persona real, pero (1) no es paciente del CESFAM, (2) no tiene nada en el RCE RAYEN y
  (3) jurídica ya había dicho que un RUT sin datos clínicos asociados no requiere
  reporte, porque un RUT es información pública. Los datos del script (diagnóstico,
  edad) son inventados y no corresponden a esa persona. Una purga cuesta borrar y
  recrear el repo en GitHub, con sus Releases. **Queda en la historia** (desde el commit
  `055e681` y en todos los tags desde la 2.0.0), y se sabe.
- **Qué se hizo:** en el archivo, el RUT se reemplazó por `22222222-2`, que es la única
  excepción a «no se reescribe» de `docs/evanesced/`. Además se agregó
  `test_arbol_versionado_sin_ruts` (`tests/test_hook_rut.py`), que revisa con la regla
  vigente **todo** lo versionado. Ese test habría encontrado el RUT el día de M12.
  **Moraleja: cada vez que se endurece el hook, hay que volver a revisar todo el
  árbol.** Desde la 2.1.7 eso lo hace el hook mismo en cada commit (§8.2), y el test
  queda como respaldo.

### §8.2 Los hooks (cuatro checks)

`hook_pre_commit_rut.py` bloquea cadenas con forma de RUT cuyo **DV cuadra** (módulo
11), también pegadas a letras, en **todo el index** (desde la 2.1.7, no solo lo que
cambia: endurecer la regla revisa de nuevo el árbol entero, ~0,1 s) y en el mensaje.
Deja pasar los placeholders obvios. Por eso, un RUT ya commiteado bloquea **cualquier**
commit siguiente hasta que se saque, aunque ese commit no lo toque.

```bash
python tools/hooks_git.py --instalar
```

- **Un solo comando instala los cuatro** (desde 1.9.15; `check_fuentes` desde 1.9.17). Llama al instalador de cada
  check, así los args de cada uno viven en un solo lugar, y después **verifica el
  resultado**: `pre-commit` debe listar los cuatro scripts y `commit-msg` el de RUT. Si
  falta alguno, sale con exit 1. Sin argumentos, muestra el uso y sale con exit 2.
  Hasta 1.9.14 ese mismo comando era un no-op silencioso.
- El `--instalar` de cada check (`hook_pre_commit_rut.py`, `check_cp1252.py`,
  `check_version.py`, `check_fuentes.py`) sigue funcionando para instalar uno solo.
- **`check_fuentes.py`** (sep-2026, tras 10 rondas de revisión cazando el mismo bug a
  mano): un LECTOR de planillas que el commit agrega o cambia y no tiene contrato
  **bloquea**; los contratos de lo tocado **corren** (0 filas, columna renombrada, clave
  vacía, fechas ilegibles, índice fijo). No re-verifica lo que no se tocó. ~5 s el
  barrido completo (`--todo`).
- **Los hooks no se versionan** (viven en `.git/hooks/`): hay que instalarlos en cada
  clon y en cada equipo.
- Se escriben contra `$REPO` (`git rev-parse --show-toplevel`), así corren bien desde
  los worktrees. Reinstalar migra en el lugar las invocaciones viejas con ruta absoluta.
- **Llevan la ruta absoluta del `python.exe`** con que se instalaron: **al cambiar de
  Python hay que reinstalarlos**, o al borrar el viejo bloquean todo commit. Reinstalar
  reemplaza la línea del intérprete viejo (desde la **2.0.12**; antes quedaban las dos) y
  la verificación exige una sola línea por script.
- El pre-commit anti-RUT **salta los binarios** (`.xlsx`, `.gz`). Por eso existe
  `scan_catalogo.py`, y `catalogos_deis.py --slim` se niega a vendorizar un catálogo
  con hallazgos.

## §10.1 Worktrees

Un worktree NO es un clon: es otro árbol de trabajo del mismo `.git`. **Compartidos:**
commits, refs, config, **hooks** y **stash**. **Propios de cada worktree:** los
archivos en disco, el index, `HEAD` y la rama.

- Un commit en el worktree existe de inmediato para `main` (no hay push entre ellos).
- **Stash compartido:** dos sesiones en paralelo comparten la pila → usar commits WIP.
- Una rama no puede estar checkouteada en dos worktrees a la vez.

**Cerrar un worktree en Windows:**
1. Mergear, y después `git worktree remove <ruta>`. Si responde «Deletion … failed. Try
   again?», contestar **n**: algún proceso tiene la carpeta como cwd (normalmente la
   propia sesión de Claude Code). Cerrar la sesión y borrar.
2. Si `git worktree prune` da `Permission denied`, son archivos ReadOnly:
   `attrib -R ".git\worktrees\<nombre>" /S /D` y otra vez `git worktree prune -v`.
3. Al final, `git branch -d <rama>`. Si se niega, el problema es el merge.

Un worktree que ya no aparece en `git worktree list` pero sigue en disco es cascarón:
no hay trabajo en riesgo.

## §11 Build del `.exe`

```bash
pyinstaller --clean autoREM.spec
# -> dist/autoREM.exe
```

- **Un build que «funciona» y pare un exe roto: la trampa de la 2.0.0.**
  `collect_submodules('gui.paginas')` necesita poder **importar** el paquete, y el
  script `pyinstaller` **no pone la raíz del repo en `sys.path`** (`python -m
  PyInstaller` sí). Sin ella devolvía `[]` **en silencio**: el build terminaba OK, el
  exe pesaba 126 KB menos y recién al abrirlo moría con «gui/paginas/ no expuso ninguna
  PANTALLA». Desde la **2.0.1** el `.spec` se agrega a sí mismo a `sys.path` (`SPECPATH`)
  y **aborta el build** si no encuentra ninguna página. Moraleja para validar un
  empaquetado: **compilar con el comando que está documentado**, no con uno equivalente.
- **`autoREM.spec` está versionado** (única excepción al `*.spec` del `.gitignore`):
  lleva a mano los `--add-data` (el `maestro_slim.csv.gz` y la carpeta `catalogos/`,
  con su `FUENTES.json`) y el `hiddenimports` de `programas.catalogos`. Los datos no son
  imports, y PyInstaller no los sigue solo. **Si cambia lo que shippea el exe, se edita
  el `.spec` y se commitea.**
- **`python_calamine` va en el `hiddenimports`** del `.spec` (2.0.15): el import es
  perezoso (dentro de `rem_utils._hojas_calamine`), y sin él el exe nace sin lector de
  exports. Tras compilar, buscarlo en `build/autoREM/warn-autoREM.txt`: no debe figurar.
- Sin el Maestro slim en el bundle, el Trabajo Perdido corre en heurística y lo avisa
  en el log. Sin `catalogos/`, `catalogos.cargar()` tira `FileNotFoundError`.
- **`--clean` → `PermissionError [WinError 5]`** sobre `build/`: es el atributo
  ReadOnly, no faltan privilegios (correr como admin no lo arregla).
  `attrib -R "build\*" /S /D`. A `dist/` le pasa igual.
- **Plataforma:** oficialmente Windows (PyInstaller no cross-compila). En Linux lo
  compilas tú, y probablemente corre en Wine. macOS: sin soporte.
- **`--onefile` (oficial):** un solo archivo, pero cada arranque descomprime ~37 MB a
  una carpeta temporal. `--onedir` arranca más rápido y a veces molesta menos al
  antivirus; quien quiera, que lo compile.
- **SmartScreen / antivirus institucional:** un exe sin firmar puede requerir whitelist
  de IT. Argumento para IT: procesa todo local y no sube nada.
- Distribuir `LICENSE` junto al `.exe`.
