# Formal verification models

Each model, the Python code it models and how to run it are listed in `manifest.toml`. CI job
"Formal verification" runs every model and fails when covered code changed without the model.

| Model | Tool | Covers | Laws |
|---|---|---|---|
| `bend/` divergence-pivots | Bend 2.0.40 (dependent types) | `DivergenceConfig`, `_find_pivot_candidates`, `_classify_pivots`, `_build_confirmed_event` in `backend/app/services/divergence_detector.py` | 7 laws in `bend/LAWS.bend`, proved in `bend/PROOF.bend` |
| `tla/` sync lock and recovery | TLA+ / TLC | `backend/app/sync/runner.py`, `backend/app/services/data_sync.py` | planned (#38, Shinobu) |

## Run

    cd backend && uv run python ../scripts/check_fv_manifest.py --run   # hashes + every model
    cd fv/bend && BEND_NO_TELEMETRY=1 bend PROOF.bend                   # one model; expect ALL PROOFS CHECK

Bend on codenv: `~/.bend/bin/bend`. CI installs the pinned release archive and checks its sha256.

## When you change covered code

1. Update the model so it still describes the code (`bend/kernel.bend` for the divergence pivots).
2. Re-run it. A law that no longer holds is a finding: open an issue, never delete the law.
3. Refresh the hashes: `cd backend && uv run python ../scripts/check_fv_manifest.py --update`.
4. Commit code, model and `manifest.toml` in the same PR.

Laws that pin known findings: `default_shadows_conf_max` and `default_conf_max_unreached` prove
#51 at the current defaults, and `lookahead_strict_future` shows why stamping a signal at `p2`
is look-ahead (#50). The fix for #51 must rewrite the first two to state the fixed behaviour.
