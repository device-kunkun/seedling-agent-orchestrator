## Summary

Describe the problem, the focused change, and its user or developer impact.

## Validation

List the exact commands and results used to verify this change.

## Safety and scope

- [ ] The change is focused and does not include unrelated files.
- [ ] Relevant tests, smoke checks, builds, or documentation checks pass.
- [ ] Safe defaults remain `DECISION_MODE=mock` and `EXECUTOR_MODE=simulate` unless the PR explicitly documents otherwise.
- [ ] Examples and tests use synthetic or built-in mock data.
- [ ] No credentials, private datasets, real device identifiers, internal URLs, logs, model weights, or generated runtime artifacts are included.
- [ ] User-visible changes are recorded under `Unreleased` in `CHANGELOG.md`.

## Limitations

State what this PR does not test or guarantee, especially for real LLM, vision, MQTT, or physical-device paths.
