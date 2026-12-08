# Formal verification models

Each model, the Python code it models and how to run it are listed in `manifest.toml`. CI job
"Formal verification" runs every model and fails when covered code changed without the model.

| Model | Tool | Covers | Laws |
|---|---|---|---|
| `bend/` divergence-pivots | Bend 2.0.40 (dependent types) | `DivergenceConfig`, `_find_pivot_candidates`, `_classify_pivots`, `_build_confirmed_event` in `backend/app/services/divergence_detector.py` | 7 laws in `bend/LAWS.bend`, proved in `bend/PROOF.bend` |
| `tla/smoke/` CI smoke counter | TLA+ / TLC 1.7.4 | nothing (`covers = []`) | `TypeOK`; proves TLC works in CI |
| `tla/sync/` sync lock and recovery | TLA+ / TLC 1.7.4 | `IndexLock`, `recover_stale_jobs`, `run_job`, `_fail_job` in `backend/app/sync/runner.py` | 4 laws in `tla/sync/SyncLock.tla`; 3 are violated by the current code (#53, expected), all hold for the fixed protocol |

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
`Protocol = "current"` is the code today; `Protocol = "fixed"` is the repair designed for #53 (recovery
only reads the lock instead of taking it, the failing UPDATE is conditional on the status it read, and a
worker re-reads its job after acquiring the lock). `tla/sync/run.sh` runs four TLC configs and succeeds
only when all four outcomes are the expected ones, so CI is green while the violations stay visible in the log:

| Config | Law | Expected | Shortest counterexample (steps) |
|---|---|---|---|
| `current_spurious_busy.cfg` | `NoSpuriousBusy`: recovery's lock probe never makes a starting worker exit busy | violated | recovery loads a pending job and probes the lock; the worker acquires, is refused, fails its own job (5) |
| `current_running_failed.cfg` | `RunningJobIsInProgress`: recovery never fails a job whose worker holds the lock and runs | violated | recovery loads a pending job, probes and releases; the worker acquires and starts; recovery commits `failed` over `in_progress` (8) |
| `current_terminal_overwritten.cfg` | `TerminalStable`: a completed job never becomes failed | violated | as above, but the worker finishes first and recovery overwrites `completed` (9) |
| `fixed.cfg` | all of the above and `MutualExclusion` | no error | |

The step counts come from an independent breadth-first search of the same transitions; TLC is only
run in CI (no Java on codenv), so the counterexamples in the CI log are authoritative.
Not modelled: tickers, cancel, the pending grace period, repeated recovery passes.

When #53 is fixed: change the code as the `fixed` protocol says, make `current_*.cfg` use it (or delete
them and their lines in `run.sh`), update the table above and refresh the manifest hashes.
