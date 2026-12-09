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


def test_rut_pegado_a_letras_se_detecta():
    """Con `\\b` como borde, un RUT pegado a una letra o a `_` no matcheaba (dic-2026)."""
    rut = f"{_CUERPO}-{dv(_CUERPO)}"
    for t in (f"RUN_{rut}", f"paciente{rut}.xlsx", f"x{rut}x"):
        assert sospechosos(t) == {rut}, t


def _repo(tmp_path, monkeypatch):
    """Repo git temporal con cwd adentro; devuelve el `git(*args)` para manejarlo."""
    import subprocess

    def git(*a):
        subprocess.run(["git", *a], cwd=tmp_path, capture_output=True, check=True)
    git("init", "-q")
    git("config", "user.email", "t@t")
    git("config", "user.name", "t")
    monkeypatch.chdir(tmp_path)
    return git


def test_archivo_renombrado_tambien_se_revisa(tmp_path, monkeypatch):
    """`git mv` + un RUT agregado al archivo movido, en el mismo commit: el diff lo
    marca R (rename), y con `--diff-filter=ACM` no se revisaba (auditoria 2026-12-01,
    M13)."""
    from tools import hook_pre_commit_rut as h
    git = _repo(tmp_path, monkeypatch)
    (tmp_path / "a.txt").write_text("hola\n" * 20, encoding="utf-8")
    git("add", ".")
    git("commit", "-qm", "i", "--no-verify")
    git("mv", "a.txt", "b.txt")
    rut = f"{_CUERPO}-{dv(_CUERPO)}"
    (tmp_path / "b.txt").write_text("hola\n" * 20 + rut + "\n", encoding="utf-8")
    git("add", "-A")
    assert h.revisar_staged() == {rut: {"b.txt"}}


def test_index_entero_y_rutas_no_ascii(tmp_path, monkeypatch):
    """El hook barre TODO el index, no solo lo que cambia: un RUT ya commiteado (entro
    con una regla mas floja) lo bloquea igual en el commit siguiente, aunque ese commit
    no lo toque. Asi sobrevivio uno una semana despues de M12 (tools/CLAUDE.md §8.1).
    Y una ruta no-ASCII, que git cita y `git show :<ruta>` no encontraba, se revisa."""
    from tools import hook_pre_commit_rut as h
    git = _repo(tmp_path, monkeypatch)
    rut = f"{_CUERPO}-{dv(_CUERPO)}"
    (tmp_path / "viejo.txt").write_text(rut + "\n", encoding="utf-8")
    git("add", ".")
    git("commit", "-qm", "i", "--no-verify")
    (tmp_path / "otro.txt").write_text("nada\n", encoding="utf-8")
    (tmp_path / "Georrefenciación.md").write_text(rut + "\n", encoding="utf-8")
    git("add", ".")
    assert h.revisar_staged() == {rut: {"viejo.txt", "Georrefenciación.md"}}


def test_arbol_versionado_sin_ruts(monkeypatch):
    """El index real del repo pasa el hook vigente. Es el respaldo de que el hook
    barra todo el index: si algun dia vuelve a mirar solo el diff, este test sigue
    revisando el arbol entero."""
    from tools.hook_pre_commit_rut import revisar_staged
    monkeypatch.chdir(Path(__file__).resolve().parent.parent)
    hallazgos = {r[:2] + "#" * (len(r) - 4) + r[-2:]: f for r, f in revisar_staged().items()}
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
