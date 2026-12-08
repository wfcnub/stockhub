# Formal verification models

Each model, the Python code it models and how to run it are listed in `manifest.toml`. CI job
"Formal verification" runs every model and fails when covered code changed without the model.

| Model | Tool | Covers | Laws |
|---|---|---|---|
| `bend/` divergence-pivots | Bend 2.0.40 (dependent types) | `DivergenceConfig`, `_find_pivot_candidates`, `_classify_pivots`, `_build_confirmed_event` in `backend/app/services/divergence_detector.py` | 7 laws in `bend/LAWS.bend`, proved in `bend/PROOF.bend` |
| `tla/smoke/` CI smoke counter | TLA+ / TLC 1.7.4 | nothing (`covers = []`) | `TypeOK`; proves TLC works in CI |
| `tla/sync/` sync lock and recovery | TLA+ / TLC 1.7.4 | `IndexLock`, `recover_stale_jobs`, `run_job`, `_fail_job` in `backend/app/sync/runner.py` | 4 laws in `tla/sync/SyncLock.tla`; all hold for the fixed protocol (#53 fixed) |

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

All 7 laws in `bend/LAWS.bend` now hold on the production defaults (#50 and #51 fixed):
`default_config_is_valid` and `default_conf_max_reaches_confirmed` prove that the default config
is valid and `confirmed_right_max` (4) reaches `Confirmed`, and `lookahead_ge_pivot` /
`lookahead_strict_future` prove the confirming-bar index (`p2 + right_count`).

## Sync lock and recovery model (`tla/sync/`)

`SyncLock.tla` models two workers and one `recover_stale_jobs` pass at statement granularity.
`Protocol = "fixed"` models the production protocol (#53 fixed: recovery reads `pg_locks` instead
of taking the lock, the failing UPDATE is conditional on the status it read, and a worker re-reads
its job after acquiring the lock). `tla/sync/run.sh` runs `fixed.cfg` and succeeds only when TLC
finds no error across all four laws (`MutualExclusion`, `RunningJobIsInProgress`, `NoSpuriousBusy`,
`TerminalStable`).

TLC is only run in CI (no Java on codenv).
Not modelled: tickers, cancel, the pending grace period, repeated recovery passes.
