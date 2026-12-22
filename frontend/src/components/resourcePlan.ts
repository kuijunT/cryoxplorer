/** Preflight estimates in logical CPUs, individual GPUs and seconds. */
import type { NodeSnapshot, Plan, Profile, Reading, Settings } from '../api/types'

export type ResourceFields = {
  count: number; workers: number; chunk: number; omp: number; mkl: number
  timeout: number; total: number | ''; cap: number | ''
}

type Translate = (zh: string, en: string) => string

export function positiveInt(value: unknown): value is number {
  return typeof value === 'number' && Number.isSafeInteger(value) && value > 0
}

export function cpuLimit(cpus: number, node?: NodeSnapshot) {
  const visible = node?.cores ?? cpus
  if (!positiveInt(visible)) return null
  return node?.cpu_limit == null ? visible : Math.min(visible, Math.floor(node.cpu_limit))
}

function gpuCount(gres: string) {
  let count = 0
  for (const item of gres.split(',')) {
    if (item.split(':')[0] !== 'gpu') continue
    const match = item.match(/^gpu(?::[^,:]+)?:([1-9][0-9]*)$/)
    if (!match) return null
    count += Number(match[1])
    if (!positiveInt(count)) return null
  }
  return count
}

export function estimateResources(
  fields: ResourceFields, settings: Settings, systems: Reading, hostLimit: Reading,
  plan?: Plan, runtime?: Profile['runtime'],
) {
  const { workers, count, chunk, omp, mkl, cap, timeout, total } = fields
  const { slurm, relaxation, replay, profile } = settings
  const checked = plan?.resources
  const tasks = plan?.systems.length ?? systems
  const attempts = plan ? plan.attempts : replay || tasks == null || !positiveInt(count) ? null : tasks * count
  const concurrent = checked?.concurrent ?? (tasks != null && positiveInt(workers) ? Math.min(tasks, workers) : null)
  // Older agents expose profile names only. Leave their stage overrides unknown until validation.
  const unknown = profile && !runtime
  const generator = replay ? null : checked?.generation_device ?? (unknown ? null : runtime?.device ?? 'cpu')
  const generationThreads = checked?.generation_threads ?? (replay || unknown ? null
    : Math.max(runtime?.omp_threads ?? omp, runtime?.mkl_threads ?? mkl))
  const generationTimeout = replay ? null : (checked ? checked.generation_timeout : runtime?.timeout) ?? null
  const relaxThreads = relaxation.backend || replay ? Math.max(omp, mkl) : null
  const stageThreads = Math.max(generationThreads ?? 0, relaxThreads ?? 0)
  const threads = checked?.threads ?? (unknown || !positiveInt(stageThreads) ? null : stageThreads)
  const cuda = checked?.uses_cuda ?? (relaxation.device?.startsWith('cuda') || generator === 'cuda' ? true : unknown ? null : false)
  const perTask = checked?.cpus_per_task ?? slurm?.cpus_per_task ?? threads
  const cpus = positiveInt(perTask) ? perTask : null
  const demand = concurrent != null && cpus != null ? concurrent * cpus : null
  const gpus = slurm ? checked?.gpus_per_task ?? gpuCount(String(slurm.gres ?? '')) : null
  const gpuTotal = concurrent != null && gpus != null ? concurrent * gpus : null
  let limit = slurm ? null : checked?.cpu_limit ?? hostLimit
  if (!slurm && positiveInt(cap)) limit = Math.min(cap, limit ?? cap)
  const batch = checked?.max_chunk ?? (positiveInt(chunk) && positiveInt(count) ? Math.min(count, chunk) : null)
  const airss = !replay && (plan ? plan.generator === 'airss' : !profile && !settings.generation)
  const callTime = (size: number) => Math.min(generationTimeout ?? timeout * size, total === '' ? Infinity : total)
  const seconds = airss && batch && timeout > 0 && (total === '' || total > 0) && Number.isFinite(callTime(batch))
    ? callTime(batch) : null
  const tail = airss && batch && count % batch ? count % batch : 0
  const tailSeconds = tail && seconds ? callTime(tail) : null
  return { tasks, attempts, concurrent, threads, cuda, generator, cpus, demand, limit, gpus, gpuTotal,
    generationThreads, generationTimeout, relaxThreads, batch, airss, seconds, tail, tailSeconds }
}

export type Estimate = ReturnType<typeof estimateResources>

export function resourceProblem(fields: ResourceFields, settings: Settings, view: Estimate, t: Translate) {
  const { count, workers, chunk, omp, mkl, timeout, total, cap } = fields
  const { slurm, relaxation } = settings
  const { concurrent, threads, cpus, gpus, cuda, demand, limit } = view
  if (settings.optimization) {
    const { cpu_budget: cpu, gpu_budget: gpu } = settings.optimization
    if (!positiveInt(cpu) || cpu > 65536 || (!slurm && limit != null && cpu > limit))
      return t('请填写有效的 CPU 总核数，不能超过可用额度。','Enter a positive CPU budget within the available limit.')
    if (cuda && (!positiveInt(gpu) || gpu > cpu || (!slurm && gpu !== 1)))
      return t('每张 GPU 至少配 1 个 CPU 核，直接运行限 1 张卡。','Allow at least one CPU per GPU. Direct runs support a single card.')
    if (slurm && cuda && !/^gpu:[a-zA-Z0-9_.-]+:1$/.test(String(slurm.gres || '')))
      return t('请选择 GPU 型号。自动计算的每个作业使用一张显卡。','Select a GPU model. Each automatic job uses one GPU.')
    if (!positiveInt(count) || !Number.isFinite(timeout) || timeout <= 0 ||
        (total !== '' && (!Number.isFinite(total) || total <= 0)))
      return t('请检查尝试数和时限。','Check attempt count and time limits.')
    return ''
  }
  if (![count, workers, chunk, omp, mkl, relaxation.batch_size ?? 1].every(positiveInt)
      || (slurm?.cpus_per_task != null && !positiveInt(slurm.cpus_per_task))
      || (!slurm && cap !== '' && !positiveInt(cap))) {
    return t('尝试数、并发、批量、线程数和 CPU 数必须是正整数。', 'Use positive integers for attempts, concurrency, batches, threads and CPUs.')
  }
  if (!Number.isFinite(timeout) || timeout <= 0 || (total !== '' && (!Number.isFinite(total) || total <= 0))
      || !Number.isFinite(timeout * Math.min(chunk, count))) {
    return t('时限必须是有限正数。仅累计时限可留空。', 'Use finite positive time limits. Only the cumulative limit can be blank.')
  }
  if (slurm) {
    if (cpus != null && threads != null && cpus < threads) {
      return t(`每任务至少需要 ${threads} 个 CPU。请增加 Slurm 申请或留空自动匹配。`,
        `Request at least ${threads} CPUs per Slurm task or leave it blank to match the thread budget.`)
    }
    if (gpus == null || (cuda && !gpus)) {
      return t('请选择 GPU 型号与数量，或检查手动填写的申请。', 'Choose a GPU model and count or check the manual request.')
    }
  } else {
    if (cuda && workers !== 1) {
      return t('直接使用 CUDA 时，请将并发数设为 1，即使只有一个体系。', 'Direct CUDA requires 1 worker, even for a single system.')
    }
    if (limit != null && threads && concurrent && demand != null && demand > limit) {
      const fit = Math.floor(limit / threads)
      const each = Math.floor(limit / concurrent)
      const reduce = fit ? t(`可将并发降至 ${fit}。`, `Reduce workers to ${fit}. `) : ''
      const adjust = fit && each && !settings.profile
        ? t(`或将每任务 OpenMP 和 MKL 均设为不超过 ${each}。`, `Alternatively, set both OpenMP and MKL to at most ${each} per task.`)
        : t('请核对生成与弛豫线程或调整额度。', 'Review generation and relaxation threads or raise the budget.')
      return t(`${concurrent} 个任务 × ${threads} CPU = ${demand}，当前上限 ${limit}。`,
        `${concurrent} tasks × ${threads} CPUs = ${demand}, limit ${limit}. `) + reduce + adjust
    }
  }
  return ''
}

/** Never infer an exclusive share of a host from the instantaneous load. */
export function suggestedWorkers(view: Estimate, explicitBudget: boolean) {
  if (view.threads == null || view.tasks == null) return null
  const fit = view.limit == null ? 1 : Math.floor(view.limit / view.threads)
  return Math.min(view.tasks, fit, !explicitBudget || view.cuda ? 1 : Infinity)
}
