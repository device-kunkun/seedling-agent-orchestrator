# Seedling Agent Orchestrator

[![Offline demo](https://github.com/device-kunkun/seedling-agent-orchestrator/actions/workflows/offline-demo.yml/badge.svg)](https://github.com/device-kunkun/seedling-agent-orchestrator/actions/workflows/offline-demo.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

面向育秧环境的闭环智能体系统：融合传感器状态、视觉模型与农业规则，通过 GPT / OpenAI-compatible 模型完成受约束的工具决策，并由 MQTT 将动作下发到设备侧。

这是我的本科毕业设计作品。我是东北农业大学计算机科学与技术专业 2026 届本科毕业生，项目用于探索 Agent 编排、视觉感知、规则约束与物联网执行之间的工程闭环。

## Highlights

- **Agent 闭环**：Sense → Perceive → Reason → Validate → Act → Observe。
- **多模态感知**：传感器时序特征、YOLO 育秧盘视觉特征和机理模型联合输入。
- **受约束决策**：GPT 只能从方法白名单中选择工具，动作参数还会经过规则校验。
- **真实/模拟双通道**：MQTT 可连接真实设备；默认 mock + simulate 模式无需 Broker、API Key、数据集或模型权重。
- **可视化控制台**：FastAPI 后端配合 React、TypeScript 与 Ant Design 前端。

## Architecture

```text
Sensors / Image groups
        │
        ▼
FastAPI ingestion ──► feature & vision models ──► rule context
        │                                           │
        └────────────────► Agent decision ◄─────────┘
                                  │
                         allow-list + validation
                                  │
                        simulate or MQTT execute
                                  │
                              observation
```

## Offline demo

The repository is safe to explore without external services. Mock decision-making and simulated execution are the defaults.

### 3-minute Quick Start

Run the complete Sense → Perceive → Reason → Validate → Act → Observe loop with built-in synthetic inputs:

```powershell
git clone https://github.com/device-kunkun/seedling-agent-orchestrator.git
Set-Location seedling-agent-orchestrator
python -m pip install -r requirements-demo.txt
python scripts/offline_demo.py --compact
```

The command requires Python 3.9+ and prints a machine-readable JSON trace. It explicitly forces mock decisions plus simulated execution, even if your shell contains settings for real integrations. The demo runtime makes no network request and requires no API key, MQTT broker, dataset, model weight, frontend, or device.

The default healthy case ends with `NO_OP_WAIT`. Compare it with a simulated vision outage, which safely requests `ALERT_CHECK_SENSOR`:

```powershell
python scripts/offline_demo.py --case vision_inference_failed_abnormal --compact
python scripts/offline_demo.py --list-cases
```

Run the lightweight verification suite:

```powershell
python -m unittest discover -s tests -v
python scripts/smoke_test.py
```

### Full local UI

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
uvicorn app.main:app --reload --env-file .env
```

In a second terminal:

```powershell
Set-Location frontend
npm ci
Copy-Item .env.example .env
npm run dev
```

Open `http://127.0.0.1:5173`. Built-in vision cases let the UI demonstrate normal and abnormal seedling states without publishing private images or model artifacts.

## Current limitations

- This is a portfolio and research prototype, not agronomic advice, a safety-certified controller, or a production device-management platform.
- The offline policy and bundled vision cases are deterministic demonstrations; they are not evidence of field accuracy or model performance.
- Real OpenAI-compatible, YOLO, MQTT, and physical actuator paths require separate integration, security, failure-mode, and hardware-interlock validation.
- The API is intended for trusted local development and does not currently provide authentication, authorization, rate limiting, or multi-tenant isolation. Do not expose it directly to the public internet.
- Action history, caches, and runtime logs are local/in-memory or file-based and are not designed for distributed or highly available deployment.
- Model weights, private images, real device identifiers, credentials, and production telemetry are intentionally not included.

## Real integrations

Copy `.env.example` to a local `.env` and provide only the integrations you intend to enable:

- Set `DECISION_MODE=openai`, `OPENAI_API_KEY`, optional `OPENAI_BASE_URL`, and `GPT_MODEL` for LLM decisions.
- Set `VISION_IMAGE_ROOT` and `VISION_MODEL_PATH` for real image inference.
- Configure the `MQTT_*` variables and set `EXECUTOR_MODE=mqtt` to enable the physical execution path.

Never commit a populated `.env`. MQTT credentials are read only from the environment; the start endpoint does not accept them as request parameters.

## Repository layout

```text
app/                 FastAPI API, Agent decision, validation and MQTT adapters
app/models_local/    Vision and mechanistic model adapters
configs/             Action registry and agricultural rule knowledge base
frontend/            React + TypeScript operations console
scripts/             Local verification utilities
tests/               Offline workflow regression tests
```

## Data and models

Raw seedling images, trained weights, device identifiers, logs and generated outputs are intentionally excluded. Place authorized local assets under the paths configured by `VISION_IMAGE_ROOT` and `VISION_MODEL_PATH`.

## Status

This is a portfolio release of a graduation project. The current focus is reproducible offline demonstration, safe configuration, and a clear path to real MQTT/vision/LLM integrations.

Contributions are welcome; see [CONTRIBUTING.md](CONTRIBUTING.md) for the lightweight verification path and data-safety rules.

Project resources: [CI](https://github.com/device-kunkun/seedling-agent-orchestrator/actions/workflows/offline-demo.yml) · [Changelog](CHANGELOG.md) · [Bug report](https://github.com/device-kunkun/seedling-agent-orchestrator/issues/new?template=bug-report.yml) · [Feature request](https://github.com/device-kunkun/seedling-agent-orchestrator/issues/new?template=feature-request.yml)

## License

Released under the [MIT License](LICENSE). Third-party dependencies retain their own licenses.
