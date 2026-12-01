# Security policy

## Status of this project
Q-Scope is a research prototype under active development. It has not been through an independent security audit and holds no compliance certification. Do not use it with real, sensitive financial data unless you have assessed the risks for your own situation. See [docs/security.md](docs/security.md) for the threat model and current controls.

## Supported versions
Only the latest released version on `main` receives security fixes while the project is on `0.x`.

## Reporting a vulnerability
Please **do not open a public issue** for a security problem.

Report it privately through GitHub: open the **Security** tab of this repository and choose **Report a vulnerability**. Include:
- what you found and where,
- steps to reproduce it (a minimal example helps),
- the version or commit you tested,
- your assessment of the impact, if you have one.

Please do not access, change or delete data that is not yours, and do not run tests that degrade the service for others.

## What to expect
- We aim to acknowledge your report within 7 days.
- We will tell you whether we consider it a vulnerability and keep you updated on the fix.
- We will credit you in the release notes if you wish, once a fix is released.
- Please give us reasonable time to fix the problem before you disclose it publicly.

## Scope
In scope: the code in this repository (backend, frontend, worker, container setup). Out of scope: vulnerabilities in third-party services or libraries that should be reported to their own maintainers, and attacks that need physical access to a machine you do not own.
