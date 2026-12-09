# -*- coding: utf-8 -*-
# This code was generated with the assistance of Claude Opus 5.5 (Anthropic).
# The human author reviewed, modified, and integrated the code.
# Author: Simon Tobar - CESFAM Dr. Luis Ferrada Urzua (APS, SSMC)
# SPDX-License-Identifier: GPL-3.0-or-later
"""Pruebas del detector anti-RUT (tools/hook_pre_commit_rut.py, CLAUDE.md §8.2).

Los RUT de prueba se ARMAN en runtime con `dv()` a partir de un cuerpo: escribir uno
con DV valido en este archivo lo haria bloquear por su propio hook."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import _aislar_cache   # noqa: E402,F401  (PRIMERO: nunca tocar el ~/.autorem real)

from tools.hook_pre_commit_rut import dv, sospechosos   # noqa: E402

_CUERPO = "23456789"   # 8 digitos, no placeholder


def _con_puntos(cuerpo):
    """'23456789' -> '23.456.789' (y '2345678' -> '2.345.678')."""
    c = cuerpo[::-1]
    return ".".join(c[i:i + 3] for i in range(0, len(c), 3))[::-1]


def test_rut_contiguo_se_detecta():
    rut = f"{_CUERPO}-{dv(_CUERPO)}"
    assert sospechosos(f"el RUT {rut} aca") == {rut}


def test_rut_con_puntos_se_detecta():
    """El formato con puntos de miles es como se escribe un RUT en Chile, y hasta
    2.1.0 pasaba el hook (auditoria 2026-12-01, H3)."""
    for cuerpo in (_CUERPO, _CUERPO[1:]):          # 8 y 7 digitos
        rut = f"{_con_puntos(cuerpo)}-{dv(cuerpo)}"
        assert sospechosos(f"el RUT {rut} aca") == {f"{cuerpo}-{dv(cuerpo)}"}, rut


def test_dv_que_no_cuadra_no_se_detecta():
    malo = "0" if dv(_CUERPO) != "0" else "1"
    assert sospechosos(f"{_con_puntos(_CUERPO)}-{malo}") == set()
    assert sospechosos(f"{_CUERPO}-{malo}") == set()


def test_placeholder_canonico_pasa():
    assert sospechosos("11111111-1 y 11.111.111-1 y 00000000-0") == set()


def test_cuerpo_1000_ya_no_es_placeholder():
    """El rango que empieza en 1000 tiene RUTs reales; hasta 2.1.1 pasaba entero
    (auditoria 2026-12-01, M12)."""
    cuerpo = "10000" + "001"
    rut = f"{cuerpo}-{dv(cuerpo)}"
    assert sospechosos(rut) == {rut}


def test_archivo_renombrado_tambien_se_revisa(tmp_path, monkeypatch):
    """`git mv` + un RUT agregado al archivo movido, en el mismo commit: el diff lo
    marca R (rename), y con `--diff-filter=ACM` no se revisaba (auditoria 2026-12-01,
    M13)."""
    import subprocess
    from tools import hook_pre_commit_rut as h

    def git(*a):
        subprocess.run(["git", *a], cwd=tmp_path, capture_output=True, check=True)
    git("init", "-q")
    git("config", "user.email", "t@t")
    git("config", "user.name", "t")
    (tmp_path / "a.txt").write_text("hola\n" * 20, encoding="utf-8")
    git("add", ".")
    git("commit", "-qm", "i", "--no-verify")
    git("mv", "a.txt", "b.txt")
    rut = f"{_CUERPO}-{dv(_CUERPO)}"
    (tmp_path / "b.txt").write_text("hola\n" * 20 + rut + "\n", encoding="utf-8")
    git("add", "-A")
    monkeypatch.chdir(tmp_path)
    assert h.revisar_staged() == {rut: {"b.txt"}}


def test_arbol_versionado_sin_ruts():
    """El hook revisa solo lo que se va a commitear: cuando se endurece, lo que ya
    estaba en el arbol queda sin revisar. Asi sobrevivio un RUT real en un script de
    docs/evanesced/ desde la 1.9.17 hasta la 2.1.6, una semana despues del arreglo M12
    (tools/CLAUDE.md §8.1). Este test barre TODO lo versionado con la regla vigente."""
    import subprocess
    from tools.hook_pre_commit_rut import BIN
    raiz = Path(__file__).resolve().parent.parent
    # quotePath=false + utf-8: sin eso git devuelve "Georrefenciaci\303\263n..." entre
    # comillas, la ruta no existe y el archivo se saltaba EN SILENCIO
    rutas = subprocess.run(["git", "-c", "core.quotePath=false", "ls-files"], cwd=raiz,
                           capture_output=True, encoding="utf-8", check=True).stdout
    hallazgos = {}
    for f in rutas.split("\n"):
        if f and not f.lower().endswith(BIN):
            texto = (raiz / f).read_text(encoding="utf-8", errors="ignore")
            for r in sospechosos(texto):
                hallazgos.setdefault(f, set()).add(r[:2] + "#" * (len(r) - 4) + r[-2:])
    assert not hallazgos, hallazgos   # enmascarado: el RUT no se reimprime en la salida


def _main():
    pruebas = [v for k, v in sorted(globals().items())
               if k.startswith("test_") and callable(v)]
    fallos = 0
    for fn in pruebas:
        try:
            fn(); print(f"PASS  {fn.__name__}")
        except AssertionError as e:
            fallos += 1; print(f"FAIL  {fn.__name__} -> {e or 'assert'}")
    print(f"{len(pruebas) - fallos}/{len(pruebas)} OK")
    return 1 if fallos else 0


if __name__ == "__main__":
    sys.exit(_main())
