# Changelog

All notable changes are listed here, one section per release. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## Versioning
Q-Scope uses [Semantic Versioning](https://semver.org/) with a short label. While the major version
is `0`, the API and data model may still change between minor versions.

- A release is a tag on `main` named `v<major>.<minor>.<patch>-<label>`, for example `v0.3.1-foundations`.
- Each release is built on a branch `release/v<major>.<minor>.<patch>-<label>` and merged into `main` first
  (see [docs/git_workflow.md](docs/git_workflow.md)).
- Pushing the tag builds and publishes the backend container image to `ghcr.io/<organization>/q-scope-backend`,
  tagged with the version tag and the commit.
- Update this file in the release branch before the release pull request.

## [0.3.1] — v0.3.1-foundations — 2026-12-01
### Added
- Apache-2.0 licence, `NOTICE`, `CONTRIBUTING.md` (DCO sign-off and a one-time CLA), `SECURITY.md` and a code of conduct.
- Required `dco` check on pull requests; weekly Dependabot updates; code owners; issue and pull request templates.
- Automatic review request, area labels and a mention for the admins named in `.github/CODEOWNERS` on new pull requests.
- Release pipeline: pushing a version tag on `main` publishes the backend image for `linux/amd64` and `linux/arm64`.
- This changelog.

### Changed
- Work now flows through release branches into `main` (`docs/git_workflow.md`).
- CI runs on pull requests and pushes for `main` and `release/**`, with read-only permissions; third-party actions are pinned to commit IDs.

### Removed
- The roadmap and open-questions notes; references to them were rewritten as plain text.

## [0.3.0] — v0.3.0-m3-graph-engine
### Added
- Pure temporal multigraph engine with time windows, summary, neighbourhood, reachability, paths and activity buckets, checked against brute-force searches.
- Graph read endpoints (list, summary, nodes, edges, subgraph) and temporal endpoints (temporal view, reachability, paths).
- Bounded in-memory analysis: requests over the configured transaction limit are refused with advice to narrow the window.

## [0.2.0] — v0.2.0-m2-ingestion
### Added
- Database schema and migrations, append-only audit log, authentication with roles, datasets and secure upload.
- Row validation, import jobs and a background worker with exact decimal amounts.

## [0.1.0] — v0.1.0-m1-foundation
### Added
- Backend and frontend foundations, Docker Compose setup and continuous integration.

## [0.0.1] — v0.0.1-m0-design
### Added
- Design documents, architecture decisions and the API contract.
