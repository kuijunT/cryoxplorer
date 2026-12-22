export type SlurmOptions = Record<string, string | number>
export type SlurmPartition = {
  name: string; state: string; nodes: number | null; gpu_nodes: number | null; max_gpus: number | null
  gpus: Record<string, number>; accounts: string[] | null
}
export type SlurmResources = {
  partitions: SlurmPartition[]; accounts: string[]; default_partition: string | null
  default_account: string | null; warnings: string[]
}
export type ExecutionDefaults = { execution: 'direct' | 'slurm'; slurm: SlurmOptions; gpu_slurm?: SlurmOptions }
export type Environment = {
  temporary?: boolean
  id: string; name: string; kind: 'local' | 'demo' | 'ssh'; host?: string; port?: number
  directory?: string; defaults?: ExecutionDefaults
  recent_slurm?: Partial<Record<'cpu' | 'gpu', SlurmOptions>>
}
export type Capabilities = {
  features?: string[]
  core: string; directory?:string; workspace: string; tools: Record<string, boolean>; packages: Record<string, string | null>
  models: Record<string, boolean>; model_backends?: Record<string,string>; references: string[]; cpus: number; supervisor: string; slurm_only: boolean
  profiles: { name: string; kind: 'formula' | 'task'; generator: string; available: boolean }[]
  backends: string[]; seed: string; timeout: number; relaxation: Relaxation; python: string
}
export type Relaxation = {
  backend: string; model: string; optimizer: string; fmax: number; max_iterations: number; pressure_gpa: number
  device: string; batch_size: number; keep: boolean; omp_num_threads: number; mkl_num_threads: number
}
export type Conditions = { formula?: string; elements?: string[]; [key: string]: string | string[] | number | undefined }
export type GenerationTask = { task_id: string; generation_mode: string; conditions: Conditions }
export type Lattice = Record<'a' | 'b' | 'c' | 'alpha' | 'beta' | 'gamma', number>
export type Site = { wyckoff: string; coords?: number[] }
export type Sites = Record<string, Site[]>
export type PairDistance = { elements: string[]; distance: number }
export type SymmetryOptions = {
  space_group: number; hall_number: number; default_hall: number; cell_multiplier: number
  halls: { number: number; symbol: string }[]
  sites: { label: string; multiplicity: number; representative: string }[]
}
export type ConditionRule = {
  key: string; type: 'formula' | 'elements' | 'integer' | 'number'; example: string | string[] | number
  unit?: string; min?: number; max?: number; exclusiveMin?: number
}
export type ModelSpec = { mode: string; fields: Record<string, ParameterRule>; conditions: ConditionRule[] }
export type Generation = {
  name: string; mode: string; model_id?: string
  parameters: Record<string, number | boolean | string | Lattice | Sites | PairDistance[] | null>; tasks?: GenerationTask[]
}
export type GeneratorInfo = {
  modes: string[]; devices: string[]; external: boolean; parameters: Generation['parameters']
  fields?: Record<string, Record<string, ParameterRule>>
  models?: Record<string, ModelSpec>
}
export type ParameterRule = {
  type: 'integer' | 'number' | 'boolean' | 'choice' | 'range' | 'pairs' | 'lattice' | 'sites' | 'distances'
  default: number | boolean | string | null
  min?: number; max?: number; exclusiveMin?: number; exclusiveMax?: number
  optional?: boolean; choices?: string[]; multiple?: boolean
}
export type ModelCheck = {
  model_id: string; mode: string; status: 'ready' | 'missing' | 'invalid'; reason?: string; model_dir?: string
}
export type Profile = {
  shared_name?: string; aliases?: string[]; model_status?: ModelCheck['status']; reason?: string
  model_id?: string
  name: string; kind: string; generator: string; available: boolean; mode: string; seed?: string
  parameters: Generation['parameters']; tasks: GenerationTask[]
  runtime?: { device?: string; omp_threads?: number; mkl_threads?: number; timeout?: number }
}
export type Catalog = { generators: Record<string, GeneratorInfo>; profiles: Profile[] }
export type Target = {
  generator: string; operation: string; mode: string; backend: string; device: string; model: string
  profile: string; slurm: boolean; gres: string
}
export type Check = {
  group: string; component: string; key: string; state: 'ready' | 'unknown' | 'missing' | 'unregistered'
  required: boolean; value: string; expected: string; profile: string; action: string; environment: string
}
export type CheckReport = { checks: Check[]; node: string; timestamp: string; deep: boolean }
export type ResourceEntry = {
  name: string; kind: string; mode: string; paths: Record<string, string>; model_dirs?: Record<string, string>
}
export type Registrations = {
  entries: ResourceEntry[]; interpreters: string[]; shared_profiles?: boolean; generator_project_discovery?: boolean
}
export type ProjectCheck = { state: 'ready' | 'missing' | 'invalid' | 'unknown'; reason?: string; expected?: string }
export type ProjectReport = {
  paths: Record<string, string>; model_dirs: Record<string, string>; models: ModelCheck[]
  checks: Record<'environment' | 'adapter' | 'source_root' | 'environment_file' | 'model_root', ProjectCheck>
  interpreters: string[]
}
export type Settings = {
  optimization?: { cpu_budget: number; gpu_budget: number; calibration_id?: string }
  generation?: Generation
  check_environment?: boolean
  name: string; formulas?: string[]; profile?: string; seed?: string; replay?: string; stage?: string; workers: number
  options: { num_structures: number; chunk_size?: number; candidate_timeout?: number; max_running_time?: number }
  slurm?: Record<string, string | number>
  relaxation: Partial<Relaxation>
}
export type Theme = 'light' | 'dark'
export type Bootstrap = {
  first_launch?: boolean
  desktop_ssh?: boolean
  environments: Environment[]; settings: { environment: string; language: 'zh' | 'en'; theme?: Theme; auto_connect?: boolean; auto_reconnect?: boolean; pinned?: Record<string, string[]> }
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
  cpu_hours: Reading; cpu_hours_lower_bound?: Reading; slurm_cpu_hours: Reading; allocated_hours: Reading; efficiency: Reading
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
export type ResourcePlan = {
  automatic?: boolean; gpu_budget?: number; calibration_id?: string; memory_per_worker?: number
  systems?: { formula: string; count: number; threads: number; parts: number }[]
  calibration_cost?: CalibrationCost
  threads: number; uses_cuda: boolean
  workers?: number; concurrent?: number; cpu_budget?: Reading; cpu_limit?: Reading
  cpus_per_task?: number; gpus_per_task?: number; max_chunk?: number
  generation_device?: string | null; generation_threads?: Reading; generation_timeout?: Reading
}
export type UsageReport = {
  budget?: ResourcePlan | null
  id: string; task: string | null; total: UsageSummary; tasks: UsageTask[]
  series: (UsagePoint & { time: number; seconds: number })[]
  warnings: string[]; synced: Reading; offline: boolean; demo: boolean; slurm: boolean
}
export type Plan = {
  experiment_dir?: string
  id: string; preview: string; config_hash: string; normalized: string[]; systems: string[]
  generator: string; mode?: string; attempts: Reading; run_dir: string; output_dir: string; seed: string | null
  resources: ResourcePlan
}
export type CalibrationCost = {
  status: 'PENDING' | 'RUNNING' | 'BUDGET' | 'DONE' | 'CANCELLED' | 'FAILED'
  completed: number; total: number; queue_seconds: number; elapsed: number
  cpu_hours: number; gpu_hours: number; vram_bytes: Reading
  allocated_cpu_hours?: number; allocated_gpu_hours?: number; billing_pending?: boolean
}
export type Calibration = CalibrationCost & {
  id: string; examined: number; widths: number[]; cpus: number; gpus: number; seconds: number
  job_id?: string; node?: string; cancelling?: boolean; reason?: string
}
export type TrialResults = Calibration & {
  more: boolean
  results: Record<string, {
    source: 'measured' | 'history' | 'fallback'; reason?: string; atoms?: number; threads: number
    fastest?: number; warmup_seconds?: number; seconds?: number
    measurements?: { threads: number; seconds: number }[]
  }>
}
export type Task = {
  job_ids?: string[]
  performance?: {
    parts: number; active: number; chunks: number[]; threads: number[]; sizes: Record<string, number>
    initialization: Record<string, number>; hardware_changed: boolean; converged_hour: Reading
    steady_hour: Reading; steady_samples: number; remaining_s: Reading
    by_atoms?: Record<string, { attempted: number; converged: number; worker_seconds: number }>
    mixed_attempts?: number
    first?: { task: string; attempt: number; seconds: number; verified: string; committed: string }
  }
  formula?: string; task_id?: string; status: string; attempted: number; converged: number; failed: number
  generated?: number; job_id?: string; scheduler_state?: string; wall_seconds?: number; reason?: string
  activity?: { name: string }; statuses?: Record<string, number>
}
export type Experiment = {
  module?: string
  trashed_at?: string
  purge_request?: string | null
  resources?: ResourcePlan
  generation_mode?: string
  experiment_dir?: string; output_dir?: string
  id: string; name: string; environment: string; run_id: string; created: string; attempts: number | null
  settings: Settings | null; generator: string; mode: string; backend: string | null; model_hashes: string[]
  pressure: number | null; config_hash: string; software: Record<string, string>; systems: string[]
  state: { generation_mode?: string; status: string; tasks: Task[]; updated: string; scheduler_errors: string[]
    execution_pending?: boolean
    calibration_cost?: CalibrationCost
    first_available?: { id: string; task: string; attempt: number; indexed: string; committed: string; verified?: string; seconds?: Reading }
  } | null
  incomplete: boolean; imported: boolean; run_dir: string; task_run: boolean
}
export type StorageInfo = {
  path: string; writable: boolean; free_bytes?: number; exists?: boolean; error?: string; experiment_dir?: string
}
export type DirectoryPage = StorageInfo & { root: string; items: string[]; next: string | null }
export type FileSection = 'run' | 'outputs' | 'management'
export type FileLocation = { section: FileSection; path: string }
export type FilePaths = { experiment_dir?: string; run_dir: string; output_dir?: string; management_dir?: string; resource_dir?: string }
export type FileItem = {
  name: string; directory: boolean; modified: number; size: number | null; preview: boolean; structure: boolean
}
export type FilePage = { path: string; items: FileItem[]; next: string | null }
export type Group = {
  task: string; composition: string; minimum: number | null; attempted: number; generated: number
  converged: number; generation_failed: number; nonconverged: number; invalid: number
}
export type Candidate = {
  checksum: string
  reason?: string | null
  experiment: string
  id: string; candidate: string; attempt: number; task: string; composition: string; status: string; trajectory: boolean
  atoms: number | null; initial: boolean; result: boolean; enthalpy: number | null; delta: number | null
}
export type Results = {
  offset?: number
  count: number; minimum: number | null; rows: Candidate[]; insufficient: boolean; converged: number
  bins: { bin: number; low: number; high: number; count: number }[]; trend: number[][]
}
export type Cell = { lattice: number[][]; elements: string[]; positions: number[][]; volume: number }
export type Crystal = { initial?: Cell; relaxed?: Cell }
export type Panel = 'overview' | 'experiments' | 'structure' | 'recycle' | 'detail' | 'new' | 'environments' | 'templates' | 'settings'
