"""Fail when the repo docs drift from the code.

Run from the repo root with the backend environment:

    cd backend && uv run python ../scripts/check_docs.py
    cd backend && uv run python ../scripts/check_docs.py --pr-base origin/master   # PR path rules

Checks:
  routes    every API route in the FastAPI app has a `### METHOD /path` heading in
            API_CONTRACT.md, and every heading there is a real route.
  tables    every SQLAlchemy table and column appears in DB_DESIGN.md (section heading
            and `CREATE TABLE` block), and nothing documented is missing from the models.
  versions  stack versions named in README.md / AGENTS.md match package.json,
            pyproject.toml, .nvmrc and the compose files.
  doc-versions  API_CONTRACT.md / DB_DESIGN.md header version equals the newest changelog row.
  paths     repo paths written in backticks in README.md / AGENTS.md exist.
  pr-rules  (only with --pr-base) code changes that need a doc change carry it, or the PR
            body ticks the matching "no change" box from .github/pull_request_template.md.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
API_PREFIX = "/api/v1"

# PR path rules: (name, changed-path regex, required doc, opt-out line in the PR body)
PR_RULES = [
    (
        "API contract",
        r"^backend/app/(routers|schemas)/|^backend/app/main\.py$",
        "API_CONTRACT.md",
        "API contract: no behaviour change",
    ),
    (
        "DB design",
        r"^backend/app/models/|^backend/migrations/versions/",
        "DB_DESIGN.md",
        "DB design: no schema change",
    ),
    (
        "Agent brief",
        r"^\.github/workflows/|^backend/scripts/|^scripts/|^deploy/|^frontend/package\.json$|^backend/pyproject\.toml$",
        "AGENTS.md",
        "AGENTS.md: no workflow change",
    ),
]

errors: list[str] = []


def fail(check: str, msg: str) -> None:
    errors.append(f"[{check}] {msg}")


def read(rel: str) -> str:
    return (ROOT / rel).read_text(encoding="utf-8")


# --------------------------------------------------------------------------- routes
def code_routes() -> set[str]:
    os.environ.setdefault("DATABASE_URL", "postgresql+psycopg://docs:docs@localhost:5432/docs")
    sys.path.insert(0, str(ROOT / "backend"))
    from app.main import app  # noqa: PLC0415

    routes: set[str] = set()
    for path, ops in app.openapi()["paths"].items():
        short = path[len(API_PREFIX) :] if path.startswith(API_PREFIX) else path
        for method in ops:
            if method.upper() in {"GET", "POST", "PUT", "PATCH", "DELETE"}:
                # FastAPI redirects `/tickers` <-> `/tickers/`, so compare without the slash.
                routes.add(f"{method.upper()} {short.rstrip('/') or '/'}")
    return routes


def contract_routes() -> set[str]:
    heads = re.findall(
        r"^###\s+(GET|POST|PUT|PATCH|DELETE)\s+(\S+)\s*$", read("API_CONTRACT.md"), re.M
    )
    return {f"{m} {p.rstrip('/') or '/'}" for m, p in heads}


def check_routes() -> None:
    code, doc = code_routes(), contract_routes()
    for r in sorted(code - doc):
        fail("routes", f"`{r}` exists in the app but has no `### {r}` heading in API_CONTRACT.md")
    for r in sorted(doc - code):
        fail("routes", f"API_CONTRACT.md documents `{r}`, which the app does not serve")


# --------------------------------------------------------------------------- tables
SQL_NON_COLUMNS = {"PRIMARY", "UNIQUE", "CONSTRAINT", "FOREIGN", "CHECK", "EXCLUDE", "INDEX", ")"}


def doc_tables() -> tuple[set[str], dict[str, set[str]]]:
    text = read("DB_DESIGN.md")
    headings = set(re.findall(r"^###\s+\d+\.\s+([a-z_]+)", text, re.M))
    blocks: dict[str, set[str]] = {}
    for name, body in re.findall(
        r"CREATE TABLE\s+(?:IF NOT EXISTS\s+)?([a-z_]+)\s*\((.*?)\n\);", text, re.S
    ):
        cols = set()
        for line in body.splitlines():
            tok = line.strip().split(" ", 1)[0].strip('",')
            if tok and tok.upper() not in SQL_NON_COLUMNS and not tok.startswith("--"):
                cols.add(tok)
        blocks[name] = cols
    return headings, blocks


def check_tables() -> None:
    from app.models import Base  # noqa: PLC0415  (imported after code_routes set sys.path)

    model = {name: {c.name for c in t.columns} for name, t in Base.metadata.tables.items()}
    headings, blocks = doc_tables()
    for name in sorted(model.keys() - headings):
        fail("tables", f"table `{name}` has no `### N. {name}` section in DB_DESIGN.md")
    for name in sorted(headings - model.keys()):
        fail("tables", f"DB_DESIGN.md has a section for `{name}`, which is not a model table")
    for name in sorted(model.keys() - blocks.keys()):
        fail("tables", f"table `{name}` has no `CREATE TABLE {name}` block in DB_DESIGN.md")
    for name in sorted(model.keys() & blocks.keys()):
        for col in sorted(model[name] - blocks[name]):
            fail("tables", f"column `{name}.{col}` is missing from the DB_DESIGN.md SQL schema")
        for col in sorted(blocks[name] - model[name]):
            fail("tables", f"DB_DESIGN.md SQL schema has `{name}.{col}`, which the model lacks")


# --------------------------------------------------------------------------- versions
def major(spec: str) -> str:
    m = re.search(r"(\d+)", spec)
    return m.group(1) if m else spec


def actual_versions() -> dict[str, str]:
    pkg = json.loads(read("frontend/package.json"))
    deps = {**pkg.get("dependencies", {}), **pkg.get("devDependencies", {})}
    py = tomllib.loads(read("backend/pyproject.toml"))["project"]["requires-python"]
    pg = {
        major(m)
        for f in ("docker-compose.yml", "docker-compose.prod.yml")
        for m in re.findall(r"image:\s*postgres:(\d+)", read(f))
    }
    if len(pg) != 1:
        fail("versions", f"compose files disagree on the PostgreSQL major version: {sorted(pg)}")
    return {
        "Next.js": major(deps["next"]),
        "React": major(deps["react"]),
        "Tailwind": major(deps["tailwindcss"]),
        "Python": re.search(r"3\.\d+", py).group(0),  # type: ignore[union-attr]
        "PostgreSQL": next(iter(pg)) if pg else "?",
        "Node.js": major(read("frontend/.nvmrc").strip()),
    }


VERSION_PATTERNS = {
    "Next.js": r"Next\.?js\s+(\d+)",
    "React": r"React\s+(\d+)",
    "Tailwind": r"Tailwind(?:\s*CSS)?\s+v?(\d+)",
    "Python": r"Python\s+(3\.\d+)",
    "PostgreSQL": r"PostgreSQL\s+(\d+)",
    "Node.js": r"Node(?:\.js)?\s+(\d+)",
}


def check_versions() -> None:
    actual = actual_versions()
    for doc in ("README.md", "AGENTS.md"):
        text = read(doc)
        for name, pat in VERSION_PATTERNS.items():
            for found in set(re.findall(pat, text)):
                if found != actual[name]:
                    fail(
                        "versions",
                        f"{doc} says {name} {found}, the code uses {name} {actual[name]}",
                    )


def check_doc_versions() -> None:
    for doc in ("API_CONTRACT.md", "DB_DESIGN.md"):
        text = read(doc)
        head = re.search(r"^#\s.*\(v(\d+\.\d+\.\d+)\)", text, re.M)
        rows = re.findall(r"^\|\s*(\d+\.\d+\.\d+)\s*\|", text, re.M)
        if not head or not rows:
            fail("doc-versions", f"{doc}: missing `(vX.Y.Z)` title or changelog table")
            continue
        newest = max(rows, key=lambda v: tuple(map(int, v.split("."))))
        if head.group(1) != newest:
            fail(
                "doc-versions",
                f"{doc}: title says v{head.group(1)}, newest changelog row is {newest}",
            )
    # Other docs must not restate these versions (one source of truth).
    for doc in ("README.md", "AGENTS.md"):
        for m in re.finditer(r"(API contract|Database design|DB design)\s+v\d", read(doc), re.I):
            fail(
                "doc-versions",
                f"{doc} restates a doc version ('{m.group(0)}...'); link the file instead",
            )


# --------------------------------------------------------------------------- paths
PATH_RE = re.compile(r"`((?:backend|frontend|deploy|scripts|fv|\.github)/[^`\s*<>{}]+)`")


def check_paths() -> None:
    for doc in ("README.md", "AGENTS.md"):
        for rel in sorted(set(PATH_RE.findall(read(doc)))):
            rel = rel.split("::", 1)[0].rstrip(".,:;")
            ignored = subprocess.run(["git", "check-ignore", "-q", rel], cwd=ROOT).returncode == 0
            if not (ROOT / rel).exists() and not ignored:
                fail("paths", f"{doc} mentions `{rel}`, which does not exist")


# --------------------------------------------------------------------------- PR rules
def changed_files(base: str) -> list[str]:
    out = subprocess.run(
        ["git", "diff", "--name-only", f"{base}...HEAD"],
        cwd=ROOT,
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    return [line for line in out.splitlines() if line]


def ticked(body: str, line: str) -> bool:
    return re.search(r"^\s*[-*]\s*\[[xX]\]\s*" + re.escape(line), body, re.M) is not None


def check_pr_rules(base: str, body: str) -> None:
    files = changed_files(base)
    for name, pattern, doc, optout in PR_RULES:
        hits = [f for f in files if re.search(pattern, f)]
        if hits and doc not in files and not ticked(body, optout):
            shown = ", ".join(hits[:3]) + ("..." if len(hits) > 3 else "")
            fail(
                "pr-rules",
                f"{name}: {len(hits)} file(s) changed ({shown}) without {doc}; "
                f"update it or tick '- [x] {optout}' in the PR body",
            )


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    ap.add_argument("--pr-base", help="git ref to diff against for the PR path rules")
    ap.add_argument("--pr-body-file", help="file with the PR body (default: $PR_BODY)")
    args = ap.parse_args()

    check_routes()
    check_tables()
    check_versions()
    check_doc_versions()
    check_paths()
    if args.pr_base:
        body = (
            Path(args.pr_body_file).read_text()
            if args.pr_body_file
            else os.environ.get("PR_BODY", "")
        )
        check_pr_rules(args.pr_base, body)

    if errors:
        print(f"Docs drift check failed ({len(errors)}):")
        for e in errors:
            print(f"  - {e}")
        return 1
    print(
        "Docs drift check passed: routes, tables, versions, doc versions, paths"
        + (", PR rules" if args.pr_base else "")
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
