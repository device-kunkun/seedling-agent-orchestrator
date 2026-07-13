# Changelog

Notable user-facing changes are recorded here. Until the project publishes its first tagged release, changes remain under `Unreleased`.

## Unreleased

### Added

- Dependency-light CLI for a complete offline Sense → Perceive → Reason → Validate → Act → Observe walkthrough.
- Regression tests for healthy and degraded vision paths, environment isolation, JSON output, and all built-in mock cases.
- Lightweight GitHub Actions verification, structured issue forms, and contribution guidance.

### Changed

- Mock decisions now conservatively request `ALERT_CHECK_SENSOR` when a built-in vision case is abnormal or unavailable.
- README now provides a three-minute Quick Start, explicit prototype limitations, and accurate MIT license information.

## Release process

When publishing a release, move the relevant entries from `Unreleased` under a version and ISO date, then use that section as the GitHub release-note summary. Do not claim validation of real devices, private datasets, model performance, or production integrations unless those checks were actually performed.
