#!/usr/bin/env python3
"""
Reconstruye `infra/` a partir de los bloques de codigo de docs/02-produccion-aws.md.

Por que existe
--------------
`infra/` no esta versionado a proposito: la guia es la fuente. El efecto colateral
es que NINGUN `terraform validate` toca el HCL que la guia publica, asi que el
documento diverge del codigo en silencio (variables usadas sin declarar, outputs
que ya no existen, modulos que no reciben lo que necesitan).

Este script cierra ese hueco: extrae los bloques, los escribe en un arbol temporal
y deja que Terraform valide la guia como si fuera codigo. Uso previsto:

    python3 scripts/extract_infra_from_docs.py --out /tmp/infra-check
    terraform -chdir=/tmp/infra-check/envs/prod init -backend=false -input=false
    terraform -chdir=/tmp/infra-check/envs/prod validate

Como resuelve el destino de cada bloque
---------------------------------------
En orden de prioridad, para cada fence dentro de la Parte 3:

  1. Un marcador explicito `Pegar este bloque en: `<path>`` en la seccion actual.
  2. El encabezado `#### 3.x.y `<path>`` que nombra el archivo.
  3. El encabezado `#### 3.x.y Apendear `module "X"` en `<path>``.
  4. Un sub-encabezado `##### 3.x.y.z — `<archivo>.tf`` o "(parte N/M de `main.tf`)",
     resuelto contra el directorio del modulo en curso.
  5. Herencia del ultimo destino resuelto dentro del mismo `####`.

Los bloques marcados en la guia como "ejemplo de referencia" (#3.4.5) se saltan.
Si algun bloque queda sin destino, el script FALLA en vez de adivinar: un extractor
que archiva mal es peor que no tener extractor.
"""

from __future__ import annotations

import argparse
import re
import shutil
import sys
from pathlib import Path

DOC = Path("docs/02-produccion-aws.md")

RE_PEGAR = re.compile(
    r"Pegar\s+(?:este bloque|los\s+\d+\s+sub-bloques\s*\([^)]*\))\s+en\**:?\s*`([^`]+)`",
    re.IGNORECASE,
)
RE_HEAD_PATH = re.compile(r"^#{3,5}\s+[\d.]+\s+`([\w./-]+\.(?:tf|tfvars|json|tftpl))`")
RE_HEAD_APPEND = re.compile(r"^#{3,5}\s+[\d.]+\s+Apendear.*?\ben\s+`([\w./-]+)`")
RE_SUB_FILE = re.compile(r"^#{5}\s+[\d.]+[a-z]?\s*—.*?`([\w-]+\.tf)`")
RE_MODULE_SECTION = re.compile(r"^###\s+[\d.]+\s+`?modules/([\w-]+)/?`?")
RE_SHARED_FILE = re.compile(r"`modules/_shared/([\w.-]+)`")
RE_COMMENT_PATH = re.compile(r"^#\s*(infra/[\w./-]+\.(?:tf|tfvars))\s*$")


def unquote(line: str) -> tuple[str, bool]:
    """Quita el prefijo de blockquote. `>` a secas (linea en blanco citada) cuenta."""
    stripped = line.lstrip()
    if stripped.startswith(">"):
        rest = stripped[1:]
        return (rest[1:] if rest.startswith(" ") else rest), True
    return line, False


def normalize(dest: str) -> str:
    """`modules/x/y.tf` y `envs/prod/z.tf` -> ruta bajo infra/."""
    dest = dest.strip().lstrip("./")
    if dest.startswith("infra/"):
        return dest[len("infra/") :]
    return dest


def extract(doc_lines: list[str]) -> tuple[dict[str, list[str]], list[int]]:
    try:
        start = next(i for i, ln in enumerate(doc_lines) if ln.startswith("## Parte 3"))
        end = next(i for i, ln in enumerate(doc_lines) if ln.startswith("## Parte 4"))
    except StopIteration:
        sys.exit("ERROR: no encuentro los limites de la Parte 3 en el documento.")

    files: dict[str, list[str]] = {}
    unresolved: list[int] = []

    cur_module_dir: str | None = None
    cur_section_start = start
    in_reference_section = False

    i = start
    while i < end:
        raw = doc_lines[i]
        line, quoted = unquote(raw)
        line = line.lstrip()

        if line.startswith("#"):
            m = RE_MODULE_SECTION.match(line)
            if m:
                cur_module_dir = f"modules/{m.group(1)}"
                in_reference_section = m.group(1) == "_shared"
            if re.match(r"^#{4,5}\s", line):
                cur_section_start = i
            i += 1
            continue

        if line.rstrip() in ("```hcl", "```json"):
            lang = line.rstrip()[3:]
            body, close = [], i + 1
            while close < end:
                probe, _ = unquote(doc_lines[close])
                if probe.strip() == "```":
                    break
                body.append(probe.rstrip("\n"))
                close += 1

            # En #3.4.5 los bloques HCL son "ejemplos de uso" que la guia marca
            # explicitamente como NO pegables; solo los JSON de ahi son archivos reales.
            if in_reference_section and lang == "hcl":
                dest = None
            else:
                dest = resolve(doc_lines, i, cur_section_start, cur_module_dir, lang, body, quoted)

            if dest is None:
                # Los bloques citados sin comentario-ruta son ilustraciones en prosa
                # (fragmentos que ya viven completos en su seccion): no son un error.
                if not in_reference_section and not quoted:
                    unresolved.append(i + 1)
            else:
                key = normalize(dest)
                files.setdefault(key, []).append("\n".join(body).rstrip() + "\n")
            i = close + 1
            continue

        i += 1

    return files, unresolved


def resolve(
    doc: list[str],
    fence: int,
    section_start: int,
    module_dir: str | None,
    lang: str,
    body: list[str],
    quoted: bool,
) -> str | None:
    # Bloques citados (dentro de `>`): solo se extraen si su PRIMERA linea es un
    # comentario que declara la ruta. Asi entra rds_secret.tf y quedan fuera los
    # fragmentos ilustrativos.
    if quoted:
        if body:
            m = RE_COMMENT_PATH.match(body[0].strip())
            if m:
                return m.group(1)
        return None

    if lang == "json":
        for j in range(fence - 1, max(section_start - 6, 0), -1):
            m = RE_SHARED_FILE.search(doc[j])
            if m:
                return f"modules/_shared/{m.group(1)}"
        return None

    # 1. marcador explicito en la seccion
    for j in range(fence - 1, section_start - 1, -1):
        m = RE_PEGAR.search(doc[j])
        if m:
            return m.group(1)

    head = doc[section_start]
    # 2. el encabezado nombra la ruta completa
    m = RE_HEAD_PATH.match(head)
    if m:
        return m.group(1)
    # 3. "Apendear module X en <path>"
    m = RE_HEAD_APPEND.match(head)
    if m:
        return m.group(1)
    # 4. sub-encabezado que nombra un archivo suelto
    m = RE_SUB_FILE.match(head) or re.search(r"parte \d+/\d+ de `([\w-]+\.tf)`", head)
    if m and module_dir:
        return f"{module_dir}/{m.group(1)}"

    # 5. herencia: mismo archivo que el bloque anterior de la seccion padre
    for j in range(section_start - 1, 0, -1):
        if re.match(r"^####\s", doc[j]):
            mm = RE_HEAD_PATH.match(doc[j]) or RE_HEAD_APPEND.match(doc[j])
            if mm:
                return mm.group(1)
            for k in range(j, min(j + 40, len(doc))):
                p = RE_PEGAR.search(doc[k])
                if p:
                    return p.group(1)
            break
    return None


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", default="/tmp/infra-check", help="directorio destino")
    ap.add_argument("--doc", default=str(DOC), help="ruta de la guia")
    args = ap.parse_args()

    doc_path = Path(args.doc)
    if not doc_path.is_file():
        sys.exit(f"ERROR: no existe {doc_path} (corre esto desde la raiz del repo).")

    files, unresolved = extract(doc_path.read_text(encoding="utf-8").split("\n"))

    if unresolved:
        print("ERROR: bloques sin destino resoluble (lineas):", file=sys.stderr)
        for ln in unresolved:
            print(f"  - {doc_path}:{ln}", file=sys.stderr)
        print(
            "\nAgregar un marcador `Pegar este bloque en: `<path>`` en esas secciones.",
            file=sys.stderr,
        )
        return 1

    out = Path(args.out)
    if out.exists():
        shutil.rmtree(out)

    for rel, chunks in sorted(files.items()):
        target = out / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("\n".join(chunks), encoding="utf-8")

    print(f"==> {len(files)} archivos escritos en {out}/")
    for rel in sorted(files):
        print(f"    {rel}  ({len(files[rel])} bloque/s)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
