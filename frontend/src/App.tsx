import { useEffect, useMemo, useState } from "react";
import { PageContainer, ProCard } from "@ant-design/pro-components";
import { Alert, Button, Descriptions, Form, Input, Tag, Typography, message, Space, Divider, List, Card, Upload, Tabs, Table, Image, InputNumber, DatePicker, Select } from "antd";
import type { UploadProps } from "antd";
import { UploadOutlined } from "@ant-design/icons";
import {
  fetchRun,
  fetchRunMqtt,
  fetchRunWithImage,
  fetchSense,
  fetchSenseMqtt,
  fetchVisionMockCases,
  fetchVisionMockPreview,
  fetchVisionGroups,
  fetchVisionPreview,
  fetchVisionRender,
  mqttStart,
  mqttStatus as fetchMqttStatus,
  mqttStop,
} from "./api";
import { Decision, RunResponse, SenseResponse, State } from "./types";
import dayjs, { Dayjs } from "dayjs";

const { Title, Paragraph, Text } = Typography;

function StateCard({ state }: { state: State | null }) {
  if (!state) return <Alert message="尚未获取状态" type="info" showIcon />;
  const s = state;
  return (
    <ProCard title="环境状态 (当前)" split="vertical">
      <ProCard colSpan="50%">
        <Descriptions column={1} size="small" bordered>
          <Descriptions.Item label="时间">{s.current_time}</Descriptions.Item>
          <Descriptions.Item label="温度 (°C)">{s.temp_c}</Descriptions.Item>
          <Descriptions.Item label="湿度">{s.humidity}</Descriptions.Item>
          <Descriptions.Item label="光照 (lux)">{s.light_lux}</Descriptions.Item>
          <Descriptions.Item label="PAR (μmol)">{s.par_umol.toFixed(2)}</Descriptions.Item>
          <Descriptions.Item label="风速 (m/s)">{s.wind_m_s}</Descriptions.Item>
          <Descriptions.Item label="土温 (°C)">{s.soil_temp_c}</Descriptions.Item>
          <Descriptions.Item label="土壤湿度">{s.soil_moisture}</Descriptions.Item>
          <Descriptions.Item label="CO₂ (ppm)">{s.co2_ppm}</Descriptions.Item>
          <Descriptions.Item label="DLI (mol/m²/d)">{s.dli_mol_m2_d}</Descriptions.Item>
          <Descriptions.Item label="光合速率 A">{s.photosynthesis_A?.toFixed(3)}</Descriptions.Item>
        </Descriptions>
      </ProCard>
      <ProCard>
        <Descriptions column={1} size="small" bordered title="日内统计">
          <Descriptions.Item label="温度 min/avg/max">
            {s.daily.temp_min} / {s.daily.temp_avg.toFixed(2)} / {s.daily.temp_max}
          </Descriptions.Item>
          <Descriptions.Item label="湿度 min/avg/max">
            {s.daily.rh_min} / {s.daily.rh_avg.toFixed(2)} / {s.daily.rh_max}
          </Descriptions.Item>
          <Descriptions.Item label="光照峰值">{s.daily.lux_peak} @ {s.daily.lux_peak_time}</Descriptions.Item>
          <Descriptions.Item label="风速 avg/max">
            {s.daily.wind_avg.toFixed(2)} / {s.daily.wind_max}
          </Descriptions.Item>
        </Descriptions>
      </ProCard>
    </ProCard>
  );
}

function PredictionsCard({ pred }: { pred: RunResponse["predictions"] | null }) {
  if (!pred) return <Alert message="尚未运行本地模型" type="info" showIcon />;
  return (
    <ProCard title="本地模型输出" split="vertical">
      <ProCard>
        <Title level={5}>视觉模型</Title>
        <Paragraph code>{JSON.stringify(pred.model_vision, null, 2)}</Paragraph>
      </ProCard>
      <ProCard>
        <Title level={5}>机理模型</Title>
        <Descriptions column={1} size="small" bordered>
          <Descriptions.Item label="PAR (μmol)">{pred.model_mechanistic.par_umol}</Descriptions.Item>
          <Descriptions.Item label="光合速率 A">{pred.model_mechanistic.photosynthesis_A.toFixed(3)}</Descriptions.Item>
        </Descriptions>
      </ProCard>
    </ProCard>
  );
}

function DecisionCard({ decision }: { decision: Decision | null }) {
  if (!decision) return <Alert message="尚未调用 GPT 决策" type="info" showIcon />;
  return (
    <ProCard title="GPT 决策">
      <Space direction="vertical" size="middle" style={{ width: "100%" }}>
        <Space>
          <Tag color="blue">{decision.method_name}</Tag>
          <Tag color={decision.confidence >= 0.7 ? "green" : "orange"}>confidence: {decision.confidence}</Tag>
        </Space>
        <Paragraph>{decision.reason}</Paragraph>
        {decision.args && Object.keys(decision.args).length > 0 && (
          <>
            <Divider style={{ margin: "8px 0" }} />
            <Paragraph code>{JSON.stringify(decision.args, null, 2)}</Paragraph>
          </>
        )}
      </Space>
    </ProCard>
  );
}

function ExecutionCard({ run }: { run: RunResponse | null }) {
  if (!run) return <Alert message="尚未执行" type="info" showIcon />;
  return (
    <ProCard title="执行与校验结果" split="vertical">
      <ProCard>
        <Descriptions column={1} size="small" bordered>
          <Descriptions.Item label="校验">{run.validated ? "通过" : "未通过"}</Descriptions.Item>
          <Descriptions.Item label="校验信息">{run.validate_msg}</Descriptions.Item>
          <Descriptions.Item label="降级">{run.degraded_to || "无"}</Descriptions.Item>
          <Descriptions.Item label="最终方法">{run.final_method}</Descriptions.Item>
          <Descriptions.Item label="执行结果">{run.exec_res?.message}</Descriptions.Item>
        </Descriptions>
      </ProCard>
      <ProCard>
        <Title level={5}>警告</Title>
        {run.arg_warnings.length === 0 ? (
          <Text type="secondary">无</Text>
        ) : (
          <List
            size="small"
            dataSource={run.arg_warnings}
            renderItem={(it) => <List.Item>{it}</List.Item>}
          />
        )}
      </ProCard>
    </ProCard>
  );
}

export default function App() {
  const [form] = Form.useForm();
  const dataSource = Form.useWatch("data_source", form);
  const [sense, setSense] = useState<SenseResponse | null>(null);
  const [runResult, setRunResult] = useState<RunResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [senseLoading, setSenseLoading] = useState(false);
  const [imageFile, setImageFile] = useState<File | null>(null);
  const [visionDate, setVisionDate] = useState<string>("2025-04-11");
  const [visionLimit, setVisionLimit] = useState<number>(20);
  const [visionGroups, setVisionGroups] = useState<any>(null);
  const [visionPreview, setVisionPreview] = useState<any>(null);
  const [visionRender, setVisionRender] = useState<any>(null);
  const [visionLoading, setVisionLoading] = useState(false);
  const [mqttInfo, setMqttInfo] = useState<any>(null);
  const [mqttLoading, setMqttLoading] = useState(false);
  const [visionMode, setVisionMode] = useState<"real" | "mock">("real");
  const [visionMockCases, setVisionMockCases] = useState<any[]>([]);
  const [selectedVisionMockCase, setSelectedVisionMockCase] = useState<string>("first_leaf_normal");

  const onSense = async () => {
    const vals = form.getFieldsValue();
    setSenseLoading(true);
    try {
      const data: any =
        vals.data_source === "mqtt"
          ? await fetchSenseMqtt(vals.unit_id, vals.scenario, vals.at || undefined)
          : await fetchSense(vals.scenario, vals.at || undefined);
      if (data?.error) {
        throw new Error(`获取状态失败: ${data.error}`);
      }
      setSense(data);
      message.success("已获取当前状态");
    } catch (e: any) {
      message.error(e?.message || "获取状态失败");
    } finally {
      setSenseLoading(false);
    }
  };

  const onRun = async () => {
    const vals = await form.validateFields();
    setLoading(true);
    try {
      let data: any;
      if (vals.data_source === "mqtt") {
        data = await fetchRunMqtt(
          vals.unit_id,
          vals.scenario,
          vals.at || undefined,
          visionDate,
          visionLimit,
          true,
          visionMode === "mock" ? selectedVisionMockCase : undefined
        );
      } else if (imageFile && visionMode !== "mock") {
        data = await fetchRunWithImage(imageFile, vals.scenario, vals.unit_id, vals.at || undefined);
      } else {
        data = await fetchRun(
          vals.scenario,
          vals.unit_id,
          vals.at || undefined,
          visionDate,
          visionLimit,
          true,
          visionMode === "mock" ? selectedVisionMockCase : undefined
        );
      }
      if (data?.error || !data?.state) {
        throw new Error(`执行失败: ${data?.error || "missing state in response"}`);
      }
      setRunResult(data);
      setSense({
        ...(sense as SenseResponse),
        state: data.state,
        quality: data.quality,
        payload: sense?.payload || { static: data.state.static, series: {} },
      });
      message.success("决策完成");
    } catch (e: any) {
      message.error(e?.message || "执行失败");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    form.setFieldsValue({ scenario: "seedling_demo", unit_id: "demo-unit", at: "20:00", data_source: "mock" });
  }, [form]);

  useEffect(() => {
    if (dataSource !== "mqtt") return;
    void refreshMqttStatus();
  }, [dataSource]);

  useEffect(() => {
    if (dataSource === "mqtt") {
      form.setFieldsValue({ at: undefined });
      return;
    }
    if (dataSource === "mock" && !form.getFieldValue("at")) {
      form.setFieldsValue({ at: "20:00" });
    }
  }, [dataSource, form]);

  useEffect(() => {
    const loadMockCases = async () => {
      try {
        const data = await fetchVisionMockCases();
        setVisionMockCases(data.cases || []);
        if (data.cases?.length && !selectedVisionMockCase) {
          setSelectedVisionMockCase(data.cases[0].case_id);
        }
      } catch {
        // keep page usable even if mock case API is unavailable
      }
    };
    void loadMockCases();
  }, [selectedVisionMockCase]);

  const refreshMqttStatus = async () => {
    setMqttLoading(true);
    try {
      const data = await fetchMqttStatus();
      setMqttInfo(data);
      const keys = data.store?.keys || [];
      const currentUnitId = form.getFieldValue("unit_id");
      if (keys.length > 0) {
        const matched = keys.find((it: { unit_id: string }) => it.unit_id === currentUnitId);
        const preferred = matched || keys[0];
        form.setFieldsValue({
          unit_id: preferred.unit_id,
          scenario: preferred.scenario || form.getFieldValue("scenario"),
        });
      }
    } catch (e: any) {
      message.error(e?.message || "读取 MQTT 状态失败");
    } finally {
      setMqttLoading(false);
    }
  };

  const startMqtt = async () => {
    setMqttLoading(true);
    try {
      const data = await mqttStart();
      setMqttInfo(data);
      message.success("MQTT 已启动");
    } catch (e: any) {
      message.error(e?.message || "启动 MQTT 失败");
    } finally {
      setMqttLoading(false);
    }
  };

  const stopMqtt = async () => {
    setMqttLoading(true);
    try {
      const data = await mqttStop();
      setMqttInfo(data);
      message.success("MQTT 已停止");
    } catch (e: any) {
      message.error(e?.message || "停止 MQTT 失败");
    } finally {
      setMqttLoading(false);
    }
  };

  const qualityBadges = useMemo(() => {
    if (!sense?.quality) return null;
    return sense.quality.is_good ? <Tag color="green">数据质量: OK</Tag> : <Tag color="red">数据质量: {sense.quality.flags.join(",")}</Tag>;
  }, [sense]);

  const mqttDeviceOptions = useMemo(() => {
    const keys = mqttInfo?.store?.keys || [];
    return keys.map((it: { unit_id: string; scenario: string }) => ({
      label: `${it.unit_id} | ${it.scenario}`,
      value: it.unit_id,
      scenario: it.scenario,
    }));
  }, [mqttInfo]);

  const handleMqttDeviceChange = (value: string) => {
    const selected = mqttDeviceOptions.find((it) => it.value === value);
    form.setFieldsValue({
      unit_id: value,
      scenario: selected?.scenario || form.getFieldValue("scenario"),
    });
  };

  const loadVisionGroups = async () => {
    setVisionLoading(true);
    try {
      const data = await fetchVisionGroups();
      setVisionGroups(data);
      if (data?.groups?.length && !visionDate) setVisionDate(data.groups[0].date);
      message.success("已加载图片分组");
    } catch (e: any) {
      message.error(e?.message || "加载分组失败");
    } finally {
      setVisionLoading(false);
    }
  };

  const visionDateSet = useMemo(() => {
    const groups = visionGroups?.groups || [];
    return new Set<string>(groups.map((g: any) => String(g.date)));
  }, [visionGroups]);

  const visionDateCount = useMemo(() => {
    const groups = visionGroups?.groups || [];
    const found = groups.find((g: any) => String(g.date) === visionDate);
    return found?.count as number | undefined;
  }, [visionGroups, visionDate]);

  const disableVisionDate = (d: Dayjs) => {
    // If groups not loaded, allow picking any date for manual debugging.
    if (!visionDateSet.size) return false;
    return !visionDateSet.has(d.format("YYYY-MM-DD"));
  };

  const runVisionPreview = async () => {
    setVisionLoading(true);
    try {
      const data =
        visionMode === "mock"
          ? await fetchVisionMockPreview(selectedVisionMockCase)
          : await fetchVisionPreview(visionDate, visionLimit, true);
      setVisionPreview(data);
      message.success(visionMode === "mock" ? "已获取视觉 mock 输出" : "已获取 YOLO 预览输出");
    } catch (e: any) {
      message.error(e?.message || "视觉预览失败");
    } finally {
      setVisionLoading(false);
    }
  };

  const runVisionRender = async () => {
    setVisionLoading(true);
    try {
      const data = await fetchVisionRender(visionDate, visionLimit);
      setVisionRender(data);
      message.success("已生成带框图片");
    } catch (e: any) {
      message.error(e?.message || "生成带框图片失败");
    } finally {
      setVisionLoading(false);
    }
  };

  return (
    <PageContainer
      header={{
        title: "Seedling Workflow Dashboard",
        ghost: true,
        extra: qualityBadges ? [qualityBadges] : [],
      }}
    >
      <Tabs
        defaultActiveKey="workflow"
        items={[
          {
            key: "workflow",
            label: "闭环工作流",
            children: (
              <ProCard gutter={12} direction="column">
                <ProCard>
                  <Form layout="inline" form={form} style={{ width: "100%" }}>
                    <Form.Item label="scenario" name="scenario" initialValue="seedling_demo" rules={[{ required: true }]}>
                      <Input placeholder="seedling_demo" style={{ width: 180 }} />
                    </Form.Item>
                    <Form.Item label="source" name="data_source" initialValue="mock">
                      <Select
                        style={{ width: 130 }}
                        options={[
                          { label: "mock", value: "mock" },
                          { label: "mqtt", value: "mqtt" },
                        ]}
                      />
                    </Form.Item>
                    <Form.Item label="unit_id" name="unit_id" initialValue="demo-unit" rules={[{ required: true }]}>
                      {dataSource === "mqtt" ? (
                        <Select
                          showSearch
                          placeholder={mqttDeviceOptions.length ? "选择已接入设备" : "先点 MQTT状态/启动MQTT"}
                          style={{ width: 260 }}
                          options={mqttDeviceOptions}
                          onChange={handleMqttDeviceChange}
                          optionFilterProp="label"
                          notFoundContent={mqttLoading ? "加载中..." : "暂无设备"}
                        />
                      ) : (
                        <Input style={{ width: 160 }} />
                      )}
                    </Form.Item>
                    <Form.Item label="at" name="at">
                      <Input
                        placeholder={dataSource === "mqtt" ? "可留空，默认取最新时间" : "例如 14:00"}
                        style={{ width: 160 }}
                      />
                    </Form.Item>
                    <Form.Item label="vision">
                      <Select
                        style={{ width: 120 }}
                        value={visionMode}
                        onChange={(v) => setVisionMode(v)}
                        options={[
                          { label: "real", value: "real" },
                          { label: "mock", value: "mock" },
                        ]}
                      />
                    </Form.Item>
                    {visionMode === "mock" ? (
                      <Form.Item label="mock_case">
                        <Select
                          showSearch
                          style={{ width: 260 }}
                          value={selectedVisionMockCase}
                          onChange={(v) => setSelectedVisionMockCase(v)}
                          options={visionMockCases.map((it) => ({
                            label: `${it.case_id} | ${it.case_label}`,
                            value: it.case_id,
                          }))}
                        />
                      </Form.Item>
                    ) : null}
                    <Form.Item label="image">
                      <Upload
                        maxCount={1}
                        beforeUpload={(file) => {
                          setImageFile(file as File);
                          message.success(`已选择图片：${file.name}`);
                          return false;
                        }}
                        onRemove={() => setImageFile(null)}
                      >
                        <Button icon={<UploadOutlined />}>选择图片</Button>
                      </Upload>
                    </Form.Item>
                    <Form.Item>
                      <Space>
                        <Button onClick={onSense} loading={senseLoading}>获取状态</Button>
                        <Button type="primary" onClick={onRun} loading={loading}>一键决策</Button>
                        <Button onClick={refreshMqttStatus} loading={mqttLoading}>MQTT状态</Button>
                        <Button onClick={startMqtt} loading={mqttLoading}>启动MQTT</Button>
                        <Button onClick={stopMqtt} loading={mqttLoading}>停止MQTT</Button>
                      </Space>
                    </Form.Item>
                  </Form>
                  {mqttInfo?.mqtt ? (
                    <Descriptions size="small" bordered column={1} style={{ marginTop: 12 }}>
                      <Descriptions.Item label="MQTT running">{String(mqttInfo.mqtt.running)}</Descriptions.Item>
                      <Descriptions.Item label="connected_at_ts">{String(mqttInfo.mqtt.connected_at_ts)}</Descriptions.Item>
                      <Descriptions.Item label="topic">{String(mqttInfo.mqtt.cfg?.topic || "")}</Descriptions.Item>
                      <Descriptions.Item label="store size">{String(mqttInfo.store?.size ?? "")}</Descriptions.Item>
                      <Descriptions.Item label="devices">
                        {mqttDeviceOptions.length ? mqttDeviceOptions.map((it) => it.label).join(" ; ") : ""}
                      </Descriptions.Item>
                      <Descriptions.Item label="last_error">{String(mqttInfo.mqtt.last_error || "")}</Descriptions.Item>
                    </Descriptions>
                  ) : null}
                </ProCard>

                <ProCard gutter={12} direction="column">
                  <StateCard state={sense?.state || runResult?.state || null} />
                  <PredictionsCard pred={runResult?.predictions || null} />
                  <DecisionCard decision={runResult?.decision || null} />
                  <ExecutionCard run={runResult} />
                </ProCard>

                <ProCard>
                  <Card bordered={false} style={{ width: "100%" }}>
                    <Title level={4}>流程说明</Title>
                    <Paragraph>
                      1) 获取状态：调用后端 <code>/sense</code>，返回固定种子数据 + 特征工程后的 state。<br />
                      2) 一键决策：不选图调用 <code>/run</code>（按天 YOLO 输出会参与 predictions）；选择单张图片则调用 <code>/run_with_image</code>。<br />
                      3) 本界面展示 state / predictions / decision / 执行结果，便于透明化排查。<br />
                    </Paragraph>
                  </Card>
                </ProCard>
              </ProCard>
            ),
          },
          {
            key: "vision",
            label: "YOLO 视觉调试",
            children: (
              <ProCard gutter={12} direction="column">
                <ProCard>
                  <Space wrap>
                    <Button onClick={loadVisionGroups} loading={visionLoading}>加载分组</Button>
                    <span>mode:</span>
                    <Select
                      style={{ width: 120 }}
                      value={visionMode}
                      onChange={(v) => setVisionMode(v)}
                      options={[
                        { label: "real", value: "real" },
                        { label: "mock", value: "mock" },
                      ]}
                    />
                    {visionMode === "mock" ? (
                      <Select
                        showSearch
                        style={{ width: 320 }}
                        value={selectedVisionMockCase}
                        onChange={(v) => setSelectedVisionMockCase(v)}
                        options={visionMockCases.map((it) => ({
                          label: `${it.case_id} | ${it.case_label} | ${it.case_kind}`,
                          value: it.case_id,
                        }))}
                      />
                    ) : null}
                    <span>date:</span>
                    <DatePicker
                      allowClear={false}
                      value={dayjs(visionDate, "YYYY-MM-DD")}
                      format="YYYY-MM-DD"
                      disabledDate={disableVisionDate}
                      onChange={(v) => {
                        if (!v) return;
                        setVisionDate(v.format("YYYY-MM-DD"));
                      }}
                      disabled={visionMode === "mock"}
                    />
                    {typeof visionDateCount === "number" ? <Tag>count: {visionDateCount}</Tag> : null}
                    <span>limit:</span>
                    <InputNumber min={1} max={200} value={visionLimit} onChange={(v) => setVisionLimit(Number(v || 20))} disabled={visionMode === "mock"} />
                    <Button onClick={runVisionPreview} loading={visionLoading}>预览输出(JSON)</Button>
                    <Button type="primary" onClick={runVisionRender} loading={visionLoading} disabled={visionMode === "mock"}>生成带框图片</Button>
                  </Space>
                </ProCard>

                <ProCard title="按天分组" collapsible>
                  {visionMode === "mock" ? (
                    <Table
                      rowKey="case_id"
                      size="small"
                      pagination={{ pageSize: 8 }}
                      dataSource={visionMockCases}
                      columns={[
                        { title: "case_id", dataIndex: "case_id", width: 180 },
                        { title: "label", dataIndex: "case_label", width: 220 },
                        { title: "kind", dataIndex: "case_kind", width: 100 },
                        { title: "period", dataIndex: "key_period_name", width: 180 },
                        {
                          title: "leaf_stage",
                          dataIndex: "leaf_stage",
                          width: 120,
                          render: (v: string | null) => v || "-",
                        },
                      ]}
                      onRow={(record: any) => ({
                        onClick: () => setSelectedVisionMockCase(record.case_id),
                      })}
                    />
                  ) : visionGroups?.groups?.length ? (
                    <Table
                      rowKey="date"
                      size="small"
                      pagination={{ pageSize: 8 }}
                      dataSource={visionGroups.groups}
                      columns={[
                        { title: "date", dataIndex: "date", width: 120 },
                        { title: "count", dataIndex: "count", width: 80 },
                        {
                          title: "example_files",
                          dataIndex: "example_files",
                          render: (v: string[]) => <Text type="secondary">{(v || []).slice(0, 2).map((x) => x.split("\\").pop()).join(", ")}</Text>,
                        },
                      ]}
                      onRow={(record: any) => ({
                        onClick: () => setVisionDate(record.date),
                      })}
                    />
                  ) : (
                    <Text type="secondary">点击“加载分组”</Text>
                  )}
                </ProCard>

                <ProCard title="YOLO 预览输出(JSON)" collapsible>
                  {visionPreview ? (
                    <Paragraph code style={{ whiteSpace: "pre-wrap" }}>{JSON.stringify(visionPreview, null, 2)}</Paragraph>
                  ) : (
                    <Text type="secondary">点击“预览输出(JSON)”</Text>
                  )}
                </ProCard>

                <ProCard title="苗情阶段(基于 ROI 绿色占比)" collapsible>
                  {visionPreview?.vision?.vision_features?.enabled ? (
                    <Descriptions size="small" bordered column={1}>
                      <Descriptions.Item label="stage">{visionPreview.vision.vision_features.stage || "-"}</Descriptions.Item>
                      <Descriptions.Item label="stage_cn">{visionPreview.vision.vision_features.stage_cn || "-"}</Descriptions.Item>
                      <Descriptions.Item label="key_period_name">{visionPreview.vision.vision_features.key_period_name}</Descriptions.Item>
                      <Descriptions.Item label="day_range">
                        {Array.isArray(visionPreview.vision.vision_features.day_range)
                          ? `${visionPreview.vision.vision_features.day_range[0]} ~ ${visionPreview.vision.vision_features.day_range[1]}`
                          : "-"}
                      </Descriptions.Item>
                      <Descriptions.Item label="leaf_age_range">
                        {Array.isArray(visionPreview.vision.vision_features.leaf_age_range)
                          ? `${visionPreview.vision.vision_features.leaf_age_range[0]} ~ ${visionPreview.vision.vision_features.leaf_age_range[1]}`
                          : "-"}
                      </Descriptions.Item>
                      <Descriptions.Item label="standard_temp_c_range">
                        {Array.isArray(visionPreview.vision.vision_features.standard_temp_c_range)
                          ? `${visionPreview.vision.vision_features.standard_temp_c_range[0]} ~ ${visionPreview.vision.vision_features.standard_temp_c_range[1]}`
                          : "-"}
                      </Descriptions.Item>
                      <Descriptions.Item label="management_focus">
                        {visionPreview.vision.vision_features.management_focus || "-"}
                      </Descriptions.Item>
                      <Descriptions.Item label="roi_count">{visionPreview.vision.vision_features.roi_count}</Descriptions.Item>
                      <Descriptions.Item label="observed_date">
                        {visionPreview.vision.vision_features.observed_profile?.observed_date || "-"}
                      </Descriptions.Item>
                      <Descriptions.Item label="leaf_age">
                        {visionPreview.vision.vision_features.observed_profile?.leaf_age ?? "-"}
                      </Descriptions.Item>
                      <Descriptions.Item label="height_mm">
                        {visionPreview.vision.vision_features.observed_profile?.height_mm ?? "-"}
                      </Descriptions.Item>
                      <Descriptions.Item label="stem_base_width_mm">
                        {visionPreview.vision.vision_features.observed_profile?.stem_base_width_mm ?? "-"}
                      </Descriptions.Item>
                      <Descriptions.Item label="first_internode_mm">
                        {visionPreview.vision.vision_features.observed_profile?.first_internode_mm ?? "-"}
                      </Descriptions.Item>
                      <Descriptions.Item label="heart_length_mm">
                        {visionPreview.vision.vision_features.observed_profile?.heart_length_mm ?? "-"}
                      </Descriptions.Item>
                      <Descriptions.Item label="leaf_temp_c">
                        {visionPreview.vision.vision_features.observed_profile?.leaf_temp_c ?? "-"}
                      </Descriptions.Item>
                      <Descriptions.Item label="temp_max/min/avg">
                        {visionPreview.vision.vision_features.observed_profile?.temp_max_c ?? "-"} / {visionPreview.vision.vision_features.observed_profile?.temp_min_c ?? "-"} / {visionPreview.vision.vision_features.observed_profile?.temp_avg_c ?? "-"}
                      </Descriptions.Item>
                      <Descriptions.Item label="effective_accum_temp">
                        {visionPreview.vision.vision_features.observed_profile?.effective_accum_temp ?? "-"}
                      </Descriptions.Item>
                      <Descriptions.Item label="humidity_max/min/avg">
                        {visionPreview.vision.vision_features.observed_profile?.humidity_max_pct ?? "-"} / {visionPreview.vision.vision_features.observed_profile?.humidity_min_pct ?? "-"} / {visionPreview.vision.vision_features.observed_profile?.humidity_avg_pct ?? "-"}
                      </Descriptions.Item>
                      <Descriptions.Item label="anomaly_notes">
                        <Text code>{JSON.stringify(visionPreview.vision.vision_features.anomaly_notes || [])}</Text>
                      </Descriptions.Item>
                      <Descriptions.Item label="phenotype_reference">
                        <Text code>{JSON.stringify(visionPreview.vision.vision_features.phenotype_reference || null)}</Text>
                      </Descriptions.Item>
                    </Descriptions>
                  ) : (
                    <Text type="secondary">先点“预览输出(JSON)”，模型会在 tray ROI 内计算绿像素占比等特征。</Text>
                  )}
                </ProCard>

                <ProCard title="带框图片结果" collapsible>
                  {visionRender?.per_image?.length ? (
                    <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(220px, 1fr))", gap: 12 }}>
                      {visionRender.per_image.slice(0, 60).map((it: any) => (
                        <Card key={it.output_url} size="small" title={String(it.index).padStart(3, "0")}>
                          <Image src={it.output_url} style={{ width: "100%" }} />
                          <Text type="secondary">{it.output_url.split("/").pop()}</Text>
                        </Card>
                      ))}
                    </div>
                  ) : (
                    <Text type="secondary">点击“生成带框图片”后，这里会展示缩略图（通过后端 /runs 静态服务）。</Text>
                  )}
                </ProCard>
              </ProCard>
            ),
          },
        ]}
      />
    </PageContainer>
  );
}
