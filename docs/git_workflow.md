# Git workflow: release branches, exact commands

Repo: https://github.com/KERYNTH/q-scope (the local `origin` should point at it; check with `git remote -v`).
Never commit `.env`, uploaded datasets, or secrets (`.gitignore` covers these; check `git status` before every commit).
Every commit is signed off (`git commit -s`), see [CONTRIBUTING.md](../CONTRIBUTING.md).

## The model
- `main` = released and always deployable. Protected: changes arrive only by pull request.
- `release/<version>-<label>` = the integration branch for one release, for example `release/v0.4.0-frontend-explorer`. Created from the latest `main`. Protected like `main`.
- Work happens on short branches (`feature/…`, `fix/…`, `docs/…`, `chore/…`) cut from the release branch and merged back into it by pull request. One sub-step = one branch = one pull request.
- When the release is complete and `make check` is green on the release branch, a pull request `release/… → main` is merged, and the tag is created on `main`.
- A tag on `main` (`v0.N.0-label`) triggers the release workflow that publishes container images.

## Start a release (once per release)
```bash
git checkout main
git pull origin main
git status -sb                  # must be clean and not ahead or behind
git checkout -b release/v0.4.0-frontend-explorer
git push -u origin release/v0.4.0-frontend-explorer
```

## Work on a step inside a release
```bash
git checkout release/v0.4.0-frontend-explorer
git pull origin release/v0.4.0-frontend-explorer
git checkout -b feature/m4a-frontend-foundation
# ...work, then run: make check
git add <the files you changed>
git status                      # confirm only the intended files are staged
git commit -s -m "feat: describe the change"
git push -u origin feature/m4a-frontend-foundation
```
Open a pull request `feature/m4a-frontend-foundation → release/v0.4.0-frontend-explorer` on GitHub (base branch = the release branch, not `main`). Review, wait for green checks, merge. Then update the local release branch before the next step:
```bash
git checkout release/v0.4.0-frontend-explorer
git pull origin release/v0.4.0-frontend-explorer
```
Make several small Conventional Commits on a step branch (`feat:`, `fix:`, `docs:`, `test:`, `chore:`) instead of one large commit.

## Finish a release
```bash
git checkout release/v0.4.0-frontend-explorer
git pull origin release/v0.4.0-frontend-explorer
make check                      # must be green
```
Open a pull request `release/v0.4.0-frontend-explorer → main`, review, merge. Then tag the merged commit on `main`:
```bash
git checkout main
git pull origin main
git tag -a v0.4.0-frontend-explorer -m "v0.4.0: frontend explorer"
git push origin v0.4.0-frontend-explorer
```
Update `CHANGELOG.md` in the release branch before the release pull request.

## Hotfix (a bug on `main` that cannot wait for the next release)
```bash
git checkout main && git pull origin main
git checkout -b fix/short-description
# ...fix, test, commit -s...
git push -u origin fix/short-description
```
Pull request `fix/… → main`, merge, tag a patch version (for example `v0.3.2-short-description`), then bring the fix into any open release branch:
```bash
git checkout release/<open-release>
git pull origin release/<open-release>
git merge main
git push origin release/<open-release>
```

## Dependency update pull requests
Automated dependency updates target `main`. Before opening a release pull request, merge `main` into the release branch (same `git merge main` commands as the hotfix section) so the release contains them.

## History
Releases so far were merged straight into `main` with tags `v0.0.1-m0-design`, `v0.1.0-m1-foundation`, `v0.2.0-m2-ingestion` and `v0.3.0-m3-graph-engine`. The release-branch model starts with `release/v0.3.1-foundations`.

## Authentication note
Pushing over HTTPS requires a GitHub Personal Access Token or Git Credential Manager sign-in (installed with Git for Windows); passwords are not accepted. Never paste tokens into files or chat.
