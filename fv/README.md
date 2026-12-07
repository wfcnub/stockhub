# Formal verification models

Each model, the Python code it models and how to run it are listed in `manifest.toml`. CI job
"Formal verification" runs every model and fails when covered code changed without the model.

| Model | Tool | Covers | Laws |
|---|---|---|---|
| `bend/` divergence-pivots | Bend 2.0.40 (dependent types) | `DivergenceConfig`, `_find_pivot_candidates`, `_classify_pivots`, `_build_confirmed_event` in `backend/app/services/divergence_detector.py` | 7 laws in `bend/LAWS.bend`, proved in `bend/PROOF.bend` |
| `tla/smoke/` CI smoke counter | TLA+ / TLC 1.7.4 | nothing (`covers = []`) | `TypeOK`; proves TLC works in CI |
| `tla/` sync lock and recovery | TLA+ / TLC | `backend/app/sync/runner.py`, `backend/app/services/data_sync.py` | planned (#38, Shinobu) |

## Run

    cd backend && uv run python ../scripts/check_fv_manifest.py --run   # hashes + every model
    cd fv/bend && BEND_NO_TELEMETRY=1 bend PROOF.bend                   # one model; expect ALL PROOFS CHECK

Bend on codenv: `~/.bend/bin/bend`. CI installs the pinned release archive and checks its sha256.

TLC (TLA+ model checker): needs Java 21 (not on codenv, so TLA+ models run in CI) and `tla2tools.jar`.
CI installs Temurin 21 with a SHA-pinned `actions/setup-java` and downloads `tla2tools.jar` v1.7.4 (the
latest stable release) from the official `tlaplus/tlaplus` release, checked against the sha256 in
`.github/workflows/ci.yml`; the path is exported as `TLA2TOOLS_JAR`. To run a model by hand on a machine with
Java 21: download the jar, `export TLA2TOOLS_JAR=/path/to/tla2tools.jar`, then
`cd fv/tla/<model> && java -cp "$TLA2TOOLS_JAR" tlc2.TLC -config <Model>.cfg <Model>.tla`; expect
`No error has been found`. To bump TLC, change `TLA_VERSION` and `TLA_SHA256` together in `ci.yml`.
A manifest entry may have `covers = []` (a model of no code, such as the smoke model); the entry still runs.

## When you change covered code

1. Update the model so it still describes the code (`bend/kernel.bend` for the divergence pivots).
2. Re-run it. A law that no longer holds is a finding: open an issue, never delete the law.
3. Refresh the hashes: `cd backend && uv run python ../scripts/check_fv_manifest.py --update`.
4. Commit code, model and `manifest.toml` in the same PR.

Laws that pin known findings: `default_shadows_conf_max` and `default_conf_max_unreached` prove
#51 at the current defaults, and `lookahead_strict_future` shows why stamping a signal at `p2`
is look-ahead (#50). The fix for #51 must rewrite the first two to state the fixed behaviour.
