# Contributing to Q-Scope

Thank you for helping. This page explains how changes get in. Please read it before opening a pull request.

## Ground rules
- Be kind. See the [Code of Conduct](CODE_OF_CONDUCT.md).
- Found a security problem? Do not open a public issue. Follow [SECURITY.md](SECURITY.md).
- Use synthetic or explicitly authorised data only. Never commit real financial data, secrets or `.env` files.
- Larger changes (a new feature, a change to the API contract or the data model) should start as an issue so we can agree on the approach before you write code.

## Licence and your rights
Q-Scope is released under the [Apache License 2.0](LICENSE). By contributing you agree that your contribution is licensed under it.

Two things are required before a pull request can be merged:

1. **DCO sign-off on every commit.** Add `-s` when you commit:
   ```bash
   git commit -s -m "feat: describe the change"
   ```
   This adds a `Signed-off-by: Your Name <you@example.com>` line and certifies the [Developer Certificate of Origin](https://developercertificate.org/): you wrote the change or have the right to submit it. A check on the pull request fails if any commit is missing the line. To fix a branch: `git rebase --signoff origin/<target-branch>` then `git push --force-with-lease`.
2. **A one-time Contributor License Agreement (CLA).** It lets the maintainers include your contribution in other editions of Q-Scope (for example a paid Pro edition) as well as the open-source project. A bot comments on your first pull request with a link to sign. You only sign once.

> The CLA text and the signing bot are still being set up. Until they are in place, outside pull requests will wait for them before merging.

## How the repository is organised
- `backend/` FastAPI service and worker. `frontend/` the web app. `docs/` design documents, decisions and the API contract. `research/` mathematical models. `infrastructure/` local Docker setup.
- Read [docs/architecture.md](docs/architecture.md) and [docs/conventions.md](docs/conventions.md) first. Module boundaries are enforced by `import-linter`.
- The API contract lives in `docs/api/src/` and is the only committed copy. Edit it first, then the code (contract-first). Generated files are never committed.

## Branches and pull requests
Q-Scope uses release branches. The full commands are in [docs/git_workflow.md](docs/git_workflow.md). In short:
- `main` is released and always deployable.
- Each release has a branch `release/<version>-<label>`; work for that release is merged there first.
- Make your branch from the release branch the maintainers point you to (ask in the issue if unsure) and open the pull request against it, not against `main`.
- One pull request does one thing. Keep it small enough to review.
- **Every pull request needs at least one approving review from a repository admin** (a code owner listed in `.github/CODEOWNERS`) before it can be merged. You cannot approve your own pull request, and new commits after an approval require a fresh approval.
- Use [Conventional Commits](https://www.conventionalcommits.org/): `feat:`, `fix:`, `docs:`, `test:`, `chore:`.

## Before you push
```bash
make check
```
This runs the linters, type checks, tests and the frontend build. A pull request needs a green CI run. New behaviour needs tests, and a bug fix needs a test that fails without the fix.

## What a good pull request contains
- A clear description: what changed and why, and how you tested it.
- Updated documentation and, if the API changed, the contract in `docs/api/src/`.
- No unrelated changes.
