# Contributing

Small, testable improvements are welcome, especially around deterministic Agent behavior, validation, local observability, and documentation.

Before proposing a change, review the project's [current limitations](README.md#current-limitations). Use the structured [bug report](https://github.com/device-kunkun/seedling-agent-orchestrator/issues/new?template=bug-report.yml) or [feature request](https://github.com/device-kunkun/seedling-agent-orchestrator/issues/new?template=feature-request.yml) form so maintainers receive enough context to reproduce and evaluate it.

## Local verification

The lightweight path does not require an API key, MQTT broker, model weights, or private images:

```bash
python -m pip install -r requirements-demo.txt
python -m unittest discover -s tests -v
python scripts/smoke_test.py
python scripts/offline_demo.py --compact
```

For frontend changes, also run:

```bash
cd frontend
npm ci
npm run build
```

## Pull requests

- Keep each change focused and explain how it was verified.
- Add or update tests when behavior changes.
- Preserve the safe defaults: `DECISION_MODE=mock` and `EXECUTOR_MODE=simulate`.
- Do not commit `.env` files, credentials, private datasets, device identifiers, logs, model weights, or generated runtime artifacts.
- Use synthetic or built-in mock cases in examples and bug reports.
- Add a short entry under `Unreleased` in [CHANGELOG.md](CHANGELOG.md) for user-visible behavior or workflow changes.

By contributing, you agree that your contribution is licensed under the repository's MIT License.
