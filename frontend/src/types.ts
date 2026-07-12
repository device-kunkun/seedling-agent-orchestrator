export interface StaticData {
  coverage: number;
  height_cm: number;
  leaf_age: number;
  photosynthesis_rate_umol_co2_m2_s: number;
  soil_temp_c: number;
  soil_moisture: number;
  dli_mol_m2_d: number;
  co2_ppm: number;
}

export interface SeriesPoint {
  temp_c: number;
  rh: number;
  lux: number;
  wind_m_s: number;
}

export interface Payload {
  static: StaticData;
  series: Record<string, SeriesPoint>;
}

export interface DailyAgg {
  temp_avg: number;
  temp_min: number;
  temp_max: number;
  rh_avg: number;
  rh_min: number;
  rh_max: number;
  lux_peak: number;
  lux_peak_time: string;
  wind_avg: number;
  wind_max: number;
}

export interface State {
  static: StaticData;
  current_time: string;
  temp_c: number;
  humidity: number;
  light_lux: number;
  par_umol: number;
  wind_m_s: number;
  soil_temp_c: number;
  soil_moisture: number;
  co2_ppm: number;
  dli_mol_m2_d: number;
  daily: DailyAgg;
  photosynthesis_A?: number;
}

export interface Predictions {
  model_vision: Record<string, any>;
  model_mechanistic: {
    par_umol: number;
    photosynthesis_A: number;
  };
}

export interface Quality {
  flags: string[];
  is_good: boolean;
}

export interface Decision {
  method_name: string;
  reason: string;
  confidence: number;
  args: Record<string, any>;
}

export interface RunResponse {
  state: State;
  predictions: Predictions;
  quality: Quality;
  decision: Decision;
  validated: boolean;
  validate_msg: string;
  arg_warnings: string[];
  final_method: string;
  degraded_to: string | null;
  exec_res: { ok: boolean; message: string };
  vision_meta?: Record<string, any>;
  mqtt?: Record<string, any>;
}

export interface SenseResponse {
  payload: Payload;
  state: State;
  quality: Quality;
}

export interface VisionGroup {
  date: string;
  count: number;
  example_files: string[];
}

export interface VisionGroupsResponse {
  root: string;
  groups: VisionGroup[];
}

export interface VisionPreviewResponse {
  cached?: boolean;
  mock?: boolean;
  date?: string;
  limit?: number;
  case_id?: string;
  vision: any;
}

export interface VisionMockCaseItem {
  case_id: string;
  case_label: string;
  case_kind: string;
  key_period_name: string;
  leaf_stage: string | null;
  rule_stage: string | null;
  vision_enabled: boolean;
}

export interface VisionMockCasesResponse {
  cases: VisionMockCaseItem[];
}

export interface VisionRenderItem {
  index: number;
  input_path: string;
  output_file: string;
  output_url: string;
}

export interface VisionRenderManifest {
  date: string;
  num_images: number;
  out_dir: string;
  out_dir_url: string;
  per_image: VisionRenderItem[];
  vision_model_path?: string;
}

export interface MqttStartParams {
  host?: string;
  port?: number;
  topic?: string;
  username?: string;
  password?: string;
  client_id?: string;
  qos?: number;
  tls_enabled?: boolean;
  tls_insecure?: boolean;
}

export interface MqttStatusResponse {
  ok?: boolean;
  error?: string;
  mqtt: {
    running: boolean;
    last_error: string | null;
    connected_at_ts: number | null;
    cfg: Record<string, any>;
  };
  store?: {
    size: number;
    keys: Array<{ unit_id: string; scenario: string }>;
  };
}
