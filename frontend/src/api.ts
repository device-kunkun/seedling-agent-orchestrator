import axios from "axios";
import {
  MqttStartParams,
  MqttStatusResponse,
  RunResponse,
  SenseResponse,
  VisionMockCasesResponse,
  VisionGroupsResponse,
  VisionPreviewResponse,
  VisionRenderManifest,
} from "./types";

const api = axios.create({
  baseURL: "/api",
  // /run may include YOLO inference (batch images) + GPT call; first run can exceed 15s.
  timeout: 120000,
});

export async function fetchSense(scenario = "seedling_demo", at?: string) {
  const res = await api.get<SenseResponse>("/sense", { params: { scenario, at } });
  return res.data;
}

export async function fetchRun(
  scenario = "seedling_demo",
  unit_id = "demo-unit",
  at?: string,
  vision_date = "2025-04-11",
  vision_limit = 20,
  vision_use_cache = true,
  vision_mock_case?: string
) {
  const res = await api.post<RunResponse>("/run", null, {
    params: { scenario, unit_id, at, vision_date, vision_limit, vision_use_cache, vision_mock_case },
  });
  return res.data;
}

export async function fetchRunWithImage(
  file: File,
  scenario = "seedling_demo",
  unit_id = "demo-unit",
  at?: string
) {
  const form = new FormData();
  form.append("scenario", scenario);
  form.append("unit_id", unit_id);
  if (at) form.append("at", at);
  form.append("image", file);

  const res = await api.post<RunResponse>("/run_with_image", form, {
    headers: { "Content-Type": "multipart/form-data" },
  });
  return res.data;
}

export async function fetchSenseMqtt(unit_id = "demo-unit", scenario = "seedling_demo", at?: string) {
  const res = await api.get<SenseResponse>("/sense_mqtt", { params: { unit_id, scenario, at } });
  return res.data;
}

export async function fetchRunMqtt(
  unit_id = "demo-unit",
  scenario = "seedling_demo",
  at?: string,
  vision_date = "2025-04-11",
  vision_limit = 20,
  vision_use_cache = true,
  vision_mock_case?: string
) {
  const res = await api.post<RunResponse>("/run_mqtt", null, {
    params: { unit_id, scenario, at, vision_date, vision_limit, vision_use_cache, vision_mock_case },
  });
  return res.data;
}

export async function mqttStatus() {
  const res = await api.get<MqttStatusResponse>("/mqtt/status");
  return res.data;
}

export async function mqttStart(params?: MqttStartParams) {
  const res = await api.post<MqttStatusResponse>("/mqtt/start", null, { params });
  return res.data;
}

export async function mqttStop() {
  const res = await api.post<MqttStatusResponse>("/mqtt/stop");
  return res.data;
}

export async function fetchVisionGroups() {
  const res = await api.get<VisionGroupsResponse>("/vision_groups");
  return res.data;
}

export async function fetchVisionPreview(date = "2025-04-11", limit = 20, use_cache = true) {
  const res = await api.get<VisionPreviewResponse>("/vision_preview", { params: { date, limit, use_cache } });
  return res.data;
}

export async function fetchVisionMockCases() {
  const res = await api.get<VisionMockCasesResponse>("/vision_mock_cases");
  return res.data;
}

export async function fetchVisionMockPreview(case_id = "first_leaf_normal") {
  const res = await api.get<VisionPreviewResponse>("/vision_mock_preview", { params: { case_id } });
  return res.data;
}

export async function fetchVisionRender(date = "2025-04-11", limit = 20, conf?: number) {
  const res = await api.get<VisionRenderManifest>("/vision_preview_render", { params: { date, limit, conf } });
  return res.data;
}
