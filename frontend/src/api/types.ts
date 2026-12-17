export type ExecutionDefaults = { execution: 'direct' | 'slurm'; slurm: Record<string, string | number> }
export type Environment = {
  id: string; name: string; kind: 'local' | 'demo' | 'ssh'; host?: string; port?: number
  directory?: string; defaults?: ExecutionDefaults
}
export type Capabilities = {
  features?: string[]
  core: string; workspace: string; tools: Record<string, boolean>; packages: Record<string, string | null>
  models: Record<string, boolean>; references: string[]; cpus: number; supervisor: string; slurm_only: boolean
  profiles: { name: string; kind: 'formula' | 'task'; generator: string; available: boolean }[]
  backends: string[]; seed: string; timeout: number; relaxation: Relaxation; python: string
}
export type Relaxation = {
  backend: string; model: string; optimizer: string; fmax: number; max_iterations: number; pressure_gpa: number
  device: string; batch_size: number; keep: boolean; omp_num_threads: number; mkl_num_threads: number
}
export type Settings = {
  name: string; formulas?: string[]; profile?: string; seed?: string; replay?: string; stage?: string; workers: number
  options: { num_structures: number; chunk_size?: number; candidate_timeout?: number; max_running_time?: number }
  slurm?: Record<string, string | number>
  relaxation: Partial<Relaxation>
}
export type Theme = 'light' | 'dark'
export type Bootstrap = {
  first_launch?: boolean
  environments: Environment[]; settings: { environment: string; language: 'zh' | 'en'; theme?: Theme }
  templates: Record<string, Settings>; version: string; protocol: number; offline: Record<string, string>
}
export type Reading = number | null
export type NodeSnapshot = {
  demo?: boolean; timestamp: number; host: string; os: string; python: string; cpu: string; cores: number
  busy: Reading; cpu_limit: Reading; memory: Reading; available: Reading; memory_limit: Reading
  memory_current: Reading; disk_free: Reading; disk_path: string; slurm: boolean; gpu_status: string | null
  gpus: { index: number; name: string; utilization: Reading; used: Reading; total: Reading }[]
  tools?: Record<string, boolean>
}
export type UsagePoint = { cpu: Reading; rss: Reading; sm: Reading; vram: Reading }
export type UsageSummary = {
  source: 'ap' | 'worker' | 'missing' | 'slurm'; start: Reading; end: Reading; through: Reading
  elapsed: Reading; cumulative: Reading; queue: Reading; paused: Reading; suspended: Reading
  cpu_hours: Reading; slurm_cpu_hours: Reading; allocated_hours: Reading; efficiency: Reading
  gpu_hours: Reading; gpu_average: Reading; gpu_seconds: number; sampled: number; peak_rss: Reading
  peak_vram: Reading; attempted: Reading; converged: Reading; throughput: Reading
  nodes: string[]; gpu_names: string[]; instances: number; uses_gpu: boolean
  current: UsagePoint & { cpus: Reading; stale: boolean }
}
export type UsageTask = UsageSummary & {
  task: string; status: string
  jobs: { job: string; node: string | null; state: string; cpus: Reading; gpus: Reading; memory?: Reading; seconds: Reading; max_rss?: Reading }[]
  hardware: { node: string; job?: string; cpu: string; visible: number; cpu_limit: Reading; memory_limit: Reading; gpus: string[] }[]
}
export type UsageReport = {
  id: string; task: string | null; total: UsageSummary; tasks: UsageTask[]
  series: (UsagePoint & { time: number; seconds: number })[]
  warnings: string[]; synced: Reading; offline: boolean; demo: boolean; slurm: boolean
}
export type Plan = {
  id: string; preview: string; config_hash: string; normalized: string[]; systems: string[]
  generator: string; attempts: number; run_dir: string; output_dir: string; seed: string | null
  resources: { threads: number; uses_cuda: boolean }
}
export type Task = {
  formula?: string; task_id?: string; status: string; attempted: number; converged: number; failed: number
  generated?: number; job_id?: string; scheduler_state?: string; wall_seconds?: number; reason?: string
  activity?: { name: string }; statuses?: Record<string, number>
}
export type Experiment = {
  id: string; name: string; environment: string; run_id: string; created: string; attempts: number | null
  settings: Settings | null; generator: string; mode: string; backend: string | null; model_hashes: string[]
  pressure: number | null; config_hash: string; software: Record<string, string>; systems: string[]
  state: { status: string; tasks: Task[]; updated: string; scheduler_errors: string[] } | null
  incomplete: boolean; imported: boolean; run_dir: string; task_run: boolean
}
export type Group = {
  task: string; composition: string; minimum: number | null; attempted: number; generated: number
  converged: number; generation_failed: number; nonconverged: number; invalid: number
}
export type Candidate = {
  reason?: string | null
  experiment: string
  id: string; candidate: string; attempt: number; task: string; composition: string; status: string; trajectory: boolean
  atoms: number | null; initial: boolean; result: boolean; enthalpy: number | null; delta: number | null
}
export type Results = {
  count: number; minimum: number | null; rows: Candidate[]; insufficient: boolean; converged: number
  bins: { bin: number; low: number; high: number; count: number }[]; trend: number[][]
}
export type Cell = { lattice: number[][]; elements: string[]; positions: number[][]; volume: number }
export type Crystal = { initial?: Cell; relaxed?: Cell }
export type Panel = 'overview' | 'experiments' | 'new' | 'analysis' | 'viewer' | 'environments' | 'templates' | 'logs' | 'settings'
