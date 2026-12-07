Closes #

## What and why

<!-- One or two sentences. One issue per PR. -->

## Verification

<!-- Commands you ran and their result (gate scripts, docs check, targeted runs). -->

## Checklist (AGENTS.md section 7)

- [ ] Tests added or updated for the new behavior; known bugs touched are pinned (strict xfail) or fixed per their issue
- [ ] Frontend `lib/api.ts` and `types/index.ts` still match the backend
- [ ] FV: covered code unchanged, or the model, its hash and its run are updated

Docs (tick a box only when it is true; CI checks these against the changed files):

- [ ] API contract: no behaviour change
- [ ] DB design: no schema change
- [ ] AGENTS.md: no workflow change
