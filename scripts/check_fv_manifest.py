"""Fail when code covered by a formal-verification model changes without the model.

    cd backend && uv run python ../scripts/check_fv_manifest.py            # check
    cd backend && uv run python ../scripts/check_fv_manifest.py --update   # refresh hashes
    cd backend && uv run python ../scripts/check_fv_manifest.py --run      # also run the models

`fv/manifest.toml` lists each model, its files and the Python symbols it models
(`Class`, `function` or `Class.method`). A symbol's hash is the sha256 of `ast.unparse` of
its definition, so formatting and comments do not count; any code change does.
"""

from __future__ import annotations

import argparse
import ast
import hashlib
import re
import subprocess
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MANIFEST = ROOT / "fv" / "manifest.toml"


def find_symbol(tree: ast.Module, symbol: str) -> ast.AST | None:
    nodes: list[ast.stmt] = list(tree.body)
    found: ast.AST | None = None
    for part in symbol.split("."):
        found = next(
            (
                n
                for n in nodes
                if isinstance(n, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))
                and n.name == part
            ),
            None,
        )
        if found is None:
            return None
        nodes = list(getattr(found, "body", []))
    return found


def symbol_hash(path: str, symbol: str) -> str | None:
    tree = ast.parse((ROOT / path).read_text(encoding="utf-8"))
    node = find_symbol(tree, symbol)
    if node is None:
        return None
    return hashlib.sha256(ast.unparse(node).encode()).hexdigest()


def update_hashes(text: str, manifest: dict) -> str:
    for model in manifest["model"]:
        for cover in model.get("covers", []):
            new = symbol_hash(cover["path"], cover["symbol"])
            if new is None:
                sys.exit(f"{cover['path']}: symbol {cover['symbol']} not found")
            block = re.compile(
                r'(symbol = "' + re.escape(cover["symbol"]) + r'"\nsha256 = ")[0-9a-f]*(")'
            )
            text, n = block.subn(lambda m: m.group(1) + new + m.group(2), text)
            if n != 1:
                sys.exit(f"could not place the hash for {cover['symbol']} (found {n} blocks)")
    return text


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    ap.add_argument("--update", action="store_true", help="rewrite the hashes in the manifest")
    ap.add_argument("--run", action="store_true", help="also run each model and check its output")
    args = ap.parse_args()

    text = MANIFEST.read_text(encoding="utf-8")
    manifest = tomllib.loads(text)
    if args.update:
        MANIFEST.write_text(update_hashes(text, manifest), encoding="utf-8")
        print(f"updated {MANIFEST.relative_to(ROOT)}")
        manifest = tomllib.loads(MANIFEST.read_text(encoding="utf-8"))

    errors: list[str] = []
    for model in manifest["model"]:
        name = model["name"]
        for f in model["files"]:
            if not (ROOT / f).is_file():
                errors.append(f"[{name}] model file {f} is missing")
        for cover in model.get("covers", []):
            actual = symbol_hash(cover["path"], cover["symbol"])
            where = f"{cover['path']}::{cover['symbol']}"
            if actual is None:
                errors.append(f"[{name}] {where} no longer exists; update the model and manifest")
            elif actual != cover["sha256"]:
                errors.append(
                    f"[{name}] {where} changed since the model was last checked against it. "
                    "Update the model, re-run it, then refresh the hash with --update"
                )
        if args.run:
            proc = subprocess.run(
                ["bash", "-c", model["run"]], cwd=ROOT, capture_output=True, text=True
            )
            out = proc.stdout + proc.stderr
            if proc.returncode != 0 or model["expect"] not in out:
                errors.append(f"[{name}] run failed (rc={proc.returncode}):\n{out.strip()}")
            else:
                print(f"[{name}] {model['expect']}")

    if errors:
        print(f"FV manifest check failed ({len(errors)}):")
        for e in errors:
            print(f"  - {e}")
        return 1
    suffix = ", models run" if args.run else ""
    print(f"FV manifest check passed: every covered symbol matches its model{suffix}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
