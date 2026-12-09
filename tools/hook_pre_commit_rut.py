#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# ==========================================================================
# This code was generated with the assistance of Claude Opus 5 (Anthropic).
# The human author reviewed, modified, and integrated the code.
#
# Author: Simon Tobar - CESFAM Dr. Luis Ferrada Urzua (APS, SSMC)
# Copyright (C) 2026 Simon Tobar
# SPDX-License-Identifier: GPL-3.0-or-later
# Version: 2.1.7
#
# This program is free software: you can redistribute it and/or modify it
# under the terms of the GNU General Public License as published by the
# Free Software Foundation, either version 3 of the License, or (at your
# option) any later version. Distributed WITHOUT ANY WARRANTY. See the GNU
# General Public License for more details: <https://www.gnu.org/licenses/>.
# ==========================================================================
"""
hook_pre_commit_rut.py - bloquea RUTs reales antes de que entren a un commit.

Nace de un incidente real (sep-2026): un RUT de una persona real vivio como
"ejemplo" en CLAUDE.md y en legacy/ desde el commit inicial, y llego a GitHub
publico. Hubo que reescribir el historial y recrear el repositorio.

QUE BLOQUEA
  Cualquier cadena con forma de RUT (NNNNNNNN-D o NN.NNN.NNN-D) cuyo DIGITO VERIFICADOR CUADRE
  (modulo 11), en TODO el index (no solo lo que cambia: desde 2.1.7) Y en el
  mensaje de commit. Tambien pegada a letras (`RUN_<rut>`).
  Validar el DV es lo que distingue un RUT plausible de un placeholder cualquiera.

QUE DEJA PASAR (placeholders obvios, para tests y documentacion)
  - digitos todos iguales:            11111111-1, 22222222-2 ...
  - todos ceros:                      00000000-0
  Nada mas. Hasta 2.1.1 tambien pasaba todo cuerpo que empezara en 1000, y ese
  rango tiene RUTs reales (auditoria 2026-12-01, M12). Un test que necesita un RUT
  con DV VALIDO lo arma al correr con `dv()`; nunca se escribe literal.

INSTALACION
    python tools/hook_pre_commit_rut.py --instalar

Copia este archivo a .git/hooks/pre-commit (y a commit-msg). Los hooks NO se
versionan, asi que hay que instalarlo en cada clon.

SALTARSE EL HOOK (solo si estas SEGURO de que es sintetico)
    git commit --no-verify
"""

import re
import subprocess
import sys
from pathlib import Path

# Cuerpo contiguo (11111111-1) o con puntos de miles (11.111.111-1 / 1.111.111-4),
# que es como se ESCRIBE un RUT en Chile. Hasta 2.1.0 solo el contiguo: el RUT con
# puntos pasaba el hook (auditoria 2026-12-01, H3). Los puntos se sacan antes del DV.
# Bordes = "no un digito", no \b: con \b, un RUT pegado a una letra o a `_`
# (`RUN_<rut>`, `paciente<rut>.xlsx`) no matcheaba (dic-2026).
RUT = re.compile(r"(?<!\d)(\d{1,2}(?:\.\d{3}){2}|\d{7,9})-([\dkK])(?!\d)")

BIN = (".xlsx", ".xlsm", ".xls", ".gz", ".png", ".jpg", ".jpeg", ".pdf",
       ".exe", ".pyc", ".zip")


def dv(cuerpo):
    """Digito verificador chileno (modulo 11)."""
    suma, mult = 0, 2
    for ch in reversed(str(cuerpo)):
        suma += int(ch) * mult
        mult = 2 if mult == 7 else mult + 1
    r = 11 - (suma % 11)
    return "0" if r == 11 else "K" if r == 10 else str(r)


def es_placeholder(cuerpo):
    return len(set(cuerpo)) == 1   # incluye todo ceros


def sospechosos(texto):
    """RUTs con DV valido que NO son placeholders obvios."""
    out = set()
    for cuerpo, d in RUT.findall(texto or ""):
        cuerpo = cuerpo.replace(".", "")
        if not es_placeholder(cuerpo) and d.upper() == dv(cuerpo):
            out.add(f"{cuerpo}-{d}")
    return out


def revisar_staged():
    """Barre TODO el index (lo que va a quedar en el commit), no solo lo que cambio.
    Mirar solo el diff dejaba sin re-revisar el arbol cada vez que se endurecia la
    regla: asi sobrevivio un RUT una semana despues de M12 (tools/CLAUDE.md 8.1). De
    paso cierra dos huecos del diff: los renombrados (M13) y las rutas no-ASCII, que
    git cita ("Georrefenciaci\\303\\263n...") y `git show :<ruta>` no encontraba.
    Un solo `cat-file --batch`: ~0,1 s para el repo entero."""
    entradas = subprocess.run(["git", "ls-files", "-s", "-z"], capture_output=True,
                              check=True).stdout.decode("utf-8").split("\0")
    blobs = []                                  # (sha, ruta); "modo sha etapa\truta"
    for e in filter(None, entradas):
        meta, ruta = e.split("\t", 1)
        modo, sha = meta.split()[:2]
        if modo != "160000" and not ruta.lower().endswith(BIN):   # 160000 = submodulo
            blobs.append((sha, ruta))
    out = subprocess.run(["git", "cat-file", "--batch"], capture_output=True, check=True,
                         input="\n".join(s for s, _ in blobs).encode()).stdout
    hallazgos, i = {}, 0
    for sha, ruta in blobs:                     # "<sha> blob <tam>\n<contenido>\n"
        j = out.index(b"\n", i)
        if out[i:j].endswith(b" missing"):      # `git add -N`: blob vacio sin escribir
            i = j + 1
            continue
        tam = int(out[i:j].split()[2])
        for r in sospechosos(out[j + 1:j + 1 + tam].decode("utf-8", errors="ignore")):
            hallazgos.setdefault(r, set()).add(ruta)
        i = j + 2 + tam
    return hallazgos


def revisar_mensaje(ruta):
    try:
        return sospechosos(Path(ruta).read_text(encoding="utf-8", errors="ignore"))
    except OSError:
        return set()


def instalar():
    """Logica de encadenado comun en tools/hooks_git.py (rutas relativas al
    worktree: el hook es uno solo y compartido, ver ese modulo)."""
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    from tools.hooks_git import encadenar
    for nombre in ("pre-commit", "commit-msg"):
        encadenar("tools/hook_pre_commit_rut.py", hook=nombre,
                  args=f'--hook {nombre} "$@"')
    print("\nListo. Para saltarlo puntualmente: git commit --no-verify")


def main():
    if "--instalar" in sys.argv:
        instalar()
        return 0

    modo = sys.argv[sys.argv.index("--hook") + 1] if "--hook" in sys.argv else "pre-commit"

    if modo == "commit-msg":
        ruta = sys.argv[-1]
        malos = revisar_mensaje(ruta)
        donde = {r: {"(mensaje de commit)"} for r in malos}
    else:
        donde = revisar_staged()

    if not donde:
        return 0

    print("=" * 70, file=sys.stderr)
    print("COMMIT BLOQUEADO: hay RUT(s) con digito verificador VALIDO", file=sys.stderr)
    print("=" * 70, file=sys.stderr)
    for r, archivos in sorted(donde.items()):
        print(f"  {r}", file=sys.stderr)
        for a in sorted(archivos):
            print(f"      {a}", file=sys.stderr)
    print("\nUn RUT con DV valido es, muy probablemente, de una persona REAL.", file=sys.stderr)
    print("Reemplazalo por un placeholder (11111111-1) antes de commitear.", file=sys.stderr)
    print("Si estas SEGURO de que es sintetico:  git commit --no-verify", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
