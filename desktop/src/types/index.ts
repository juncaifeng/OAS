export type BackendStatus = "starting" | "running" | "stopped" | "error"

export interface BackendInfo {
  host: string
  port: number
  status: BackendStatus
  pid?: number | null
  message?: string | null
}

export interface HealthInfo {
  status: string
  service: string
  version: string
}

export interface ConfigField {
  name: string
  title: string
  description?: string
  default: unknown
  value: unknown
  type: string
  enumEnum?: Array<string | number>
  minimum?: number
  maximum?: number
}

export type TaskConfig = Record<string, ConfigField[]>
export type ScriptMenu = Record<string, string[]>

export interface TaskSummary {
  enable: boolean
  next_run: string
}

export type TaskSummaryMap = Record<string, TaskSummary>

export type ScheduleMode = "time" | "loop"

export type LoopStepKind = "task" | "probe"

export interface LoopStep {
  id: string
  kind: LoopStepKind
  task: string
  operator: string
  threshold: number
  interval: number
  max_polls: number
}

export interface LoopPlan {
  enable: boolean
  steps: LoopStep[]
  interval: number
  timeout_minutes: number
  rest_every: number
  rest_every_jitter: number
  rest_duration: number
  rest_jitter: number
  max_cycles: number
  cycle_interval: number
  rotation: string
  idle_on_empty: boolean
  retry_on_failure: boolean
}

export interface LoopProbeRuntime {
  task: string
  value: number | null
  condition: boolean
  polls: number
}

export interface LoopRuntime {
  updated?: string
  cycle?: number
  task?: string
  kind?: string
  index?: number
  status?: string
  probe?: LoopProbeRuntime | null
  next_at?: string | null
}

export interface LoopProbeValue {
  value: number | null
  ok: boolean
  time?: string
}

export interface LoopCatalog {
  tasks: Array<{ task: string; category: string }>
  probes: Array<{ task: string; value_type: string; operator: string; threshold: number; interval: number }>
}

export interface LoopState {
  plan: LoopPlan
  mode: ScheduleMode
  state: number
  runtime: LoopRuntime | null
  probes: Record<string, LoopProbeValue>
  catalog: LoopCatalog
}

export type WeeklyRest = "none" | "single" | "double"

export interface RestSchedule {
  enable: boolean
  start: string
  end: string
  random_offset: number
  run_minutes: number
  break_minutes: number
  weekly_rest: WeeklyRest
}

export interface RestState {
  updated?: string
  allowed?: boolean
  status?: string
  work_minutes?: number
  break_minutes?: number
  window_start?: string | null
  window_end?: string | null
  next_at?: string | null
}

export interface RestPayload {
  schedule: RestSchedule
  state: RestState | null
}

export interface ScheduleWindow {
  task: string
  preset_id?: string
  enable: boolean
  start: string
  end: string
  days?: number[]
  all_day?: boolean
  lead_minutes: number
  note: string
}

export interface ScheduleCard {
  id: string
  name: string
  category: "daily" | "weekly" | "guild" | "custom" | string
  icon?: string
  task: string
  supported: boolean
  custom: boolean
  description: string
  enable: boolean
  start: string
  end: string
  days: number[]
  all_day: boolean
  period: "daily" | "weekly" | string
  count: number
  used?: number
  remaining?: number | null
  lead_minutes: number
  note: string
}

export interface SchedulePayload {
  windows: ScheduleWindow[]
  schedules: ScheduleCard[]
  summary: TaskSummaryMap
  mode: ScheduleMode
}

export interface StatsMetrics {
  runs: number
  success_rate: number
  total_seconds: number
  scheduled: number
  loop: number
  skips: number
  failures: number
}

export interface StatsTask {
  task: string
  count: number
  seconds: number
  success: number
  success_rate: number
}

export interface StatsException {
  time: string | null
  task: string | null
  kind: string
  reason: string
}

export interface StatsPayload {
  range: { key: string; start: string; end: string }
  metrics: StatsMetrics
  hourly: number[]
  tasks: StatsTask[]
  exceptions: StatsException[]
}

export interface LogTail {
  path: string | null
  lines: string[]
}

export interface DeployField {
  key: string
  value: unknown
  type: string
  description: string
}

export interface DeploySection {
  name: string
  fields: DeployField[]
}

export interface DeploySettings {
  path: string
  sections: DeploySection[]
}

export interface DeviceWindow {
  pid: number
  hwnd: number
  title: string
  x: number
  y: number
  width: number
  height: number
  foreground: boolean
}

export interface DesktopDeviceState {
  enabled: boolean
  input_mode: string
  game_path: string
  configured_handle: string
  install_root: string
  windows: DeviceWindow[]
  bound: DeviceWindow | null
  access: { oas_admin: boolean; can_access: boolean }
  blocking: string[]
  warnings: string[]
  ready: boolean
}

export interface AdbDeviceInfo {
  serial: string
  name?: string
  model?: string
  device_id?: string
  android_id?: string
  boot_id?: string
  mumu_name?: string
  mumu_index?: number | null
}

export interface AdbDeviceState {
  serial: string
  bound_device_id?: string
  bound_device_name?: string
  selected: string | null
  selected_name?: string
  selected_model?: string
  devices: AdbDeviceInfo[]
  resolution: string | null
  resolution_ok: boolean
  ready: boolean
  issues: string[]
  skipped?: boolean
}

export interface DeviceStatus {
  instance: string
  mode: "desktop" | "adb"
  ready: boolean
  launchable: boolean
  blocking: string[]
  warnings: string[]
  checked_at: string
  desktop: DesktopDeviceState
  adb: AdbDeviceState
}

export interface DeviceOptions {
  mode: "desktop" | "adb"
  desktop: DesktopDeviceState
  adb: AdbDeviceState
}

export interface EmulatorCleanupResult {
  success: boolean
  elevated: boolean
  stopped_instances: string[]
  stopped_services: Array<{ name: string; display_name: string }>
  killed_processes: Array<{ pid: number; name: string }>
  failed: Array<{ target: string; error: string }>
  remaining_processes: Array<{ pid: number; name: string }>
}

export interface PayloadVersion {
  version: string
  path: string
  active: boolean
  installedAt?: string | null
}

export interface PayloadStatus {
  source: string
  currentVersion?: string | null
  bundledVersion?: string | null
  payloadRoot: string
  versions: PayloadVersion[]
  signatureRequired: boolean
  message?: string | null
}

export interface ScheduleItem {
  name: string
  next_run: string
}

export interface ScheduleData {
  running?: ScheduleItem | Record<string, never>
  pending: ScheduleItem[]
  waiting: ScheduleItem[]
}

export interface InstanceStreamPayload {
  state?: number
  status?: string
  schedule?: ScheduleData
}

export type TeamRole = "none" | "leader" | "member"

export interface TeamConfig {
  role: TeamRole
  team_code: string
  leader_config: string
  follow_leader: boolean
  sync_break: boolean
  auto_accept_invite: boolean
  invite_wait_minutes: number
}

export interface TeamStateEntry {
  config: string
  role: string
  status: string
  task: string
  task_started?: string
  updated?: string
  stale?: boolean
  leader_config?: string
  schedule?: { id: string; name: string; task: string; start: string; end: string; all_day: boolean } | null
  schedule_busy?: boolean
}

export interface TeamPayload {
  config: TeamConfig
  team_code: string
  configs: string[]
  state: Record<string, TeamStateEntry>
}

export interface DeviceBindingInfo {
  config: string
  mode: "desktop" | "adb"
  serial: string
  device_id?: string
  device_name?: string
  resolved_serial?: string
  model?: string
  online?: boolean
  desktop_handle: string
  desktop_title: string
  state: number
}
