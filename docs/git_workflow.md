# Git workflow: exact commands per phase

Repo: https://github.com/UTSAVS26/q-scope (remote `origin` is already configured locally; verify with `git remote -v`).
Rule: one phase = one branch = one pull request = one tag. Nothing is pushed until you have reviewed that phase.
Never commit `.env`, uploaded datasets, or secrets (`.gitignore` covers these; check `git status` before every commit).

## One-time setup (before Phase M0)
The local repo is already initialised on `main` with `origin` set and no commits yet. From `Projects/q-scope` (if the GitHub repo already has commits such as a README, run `git pull origin main --allow-unrelated-histories` first):

```bash
git remote -v                   # expect UTSAVS26/q-scope
git add README.md .gitignore
git commit -m "chore: initialise repository"
git push -u origin main
```
Then in GitHub: Settings → Branches → add a rule for `main`: require a pull request before merging.

## Phase M0 — Design documents
```bash
git checkout -b docs/m0-design
git add docs research
git status                      # confirm only docs/ and research/ files are staged
git commit -m "docs: add M0 architecture, ADRs, API contract, data model, security and conventions"
git push -u origin docs/m0-design
```
Open a pull request `docs/m0-design → main` on GitHub, review it, merge, then:
```bash
git checkout main
git pull origin main
git tag -a v0.0.1-m0-design -m "M0: design approved"
git push origin v0.0.1-m0-design
```

## Phase M1 — Foundation
```bash
git checkout main && git pull origin main
git checkout -b feature/m1-foundation
# ...work and tests...
git add backend frontend infrastructure scripts .env.example docs
git status
git commit -m "feat: add project foundation (backend, frontend, compose, migrations, test tooling)"
git push -u origin feature/m1-foundation
```
PR → merge → tag `v0.1.0-m1-foundation` (same tag commands as above).

## Phase M2 — Database and ingestion
Branch `feature/m2-ingestion-and-auth`; commit message `feat: add schema, auth, upload, ingestion and job worker`; tag `v0.1.0-m2-ingestion`.

## Phase M3 — Graph engine
Branch `feature/m3-temporal-graph-engine`; commit message `feat: add temporal multigraph engine and graph query endpoints`; tag `v0.1.0-m3-graph-engine`.

## Within a phase (recommended)
Make several small Conventional Commits on the phase branch (`feat:`, `test:`, `docs:`) instead of one large commit, then push the branch. Squash-merge is acceptable.

## Authentication note
Pushing over HTTPS requires a GitHub Personal Access Token or Git Credential Manager sign-in (installed with Git for Windows); passwords are not accepted. Never paste tokens into files or chat.
