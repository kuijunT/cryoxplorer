import { ref, watch } from 'vue'

export const language = ref<'zh' | 'en'>('zh')
watch(language, value => { document.documentElement.lang = value === 'zh' ? 'zh-CN' : 'en' }, { immediate: true })
export const t = (zh: string, en: string) => language.value === 'zh' ? zh : en

const labels: Record<string, [string, string]> = {
  overview: ['工作台', 'Overview'], experiments: ['实验管理', 'Experiments'], new: ['新建实验', 'New experiment'],
  analysis: ['结果分析', 'Analysis'], viewer: ['结构查看', 'Structures'], environments: ['计算环境', 'Environments'],
  replay: ['重放', 'Replay'],
  templates: ['参数模板', 'Templates'], logs: ['日志中心', 'Logs'], settings: ['设置', 'Settings'],
  RUNNING: ['运行中', 'Running'], STOPPED: ['已停止', 'Stopped'], FAILED: ['失败', 'Failed'],
  DONE: ['已完成', 'Completed'], PENDING: ['排队中', 'Pending'], UNKNOWN: ['未知', 'Unknown'],
  CONVERGED: ['已收敛', 'Converged'], NONCONVERGED: ['未收敛', 'Unconverged'], INVALID: ['无效', 'Invalid'],
  GENERATED: ['已生成', 'Generated'], GENERATION_FAILED: ['生成失败', 'Generation failed'],
  all: ['全部候选', 'All candidates'], ranked: ['低焓排名', 'Ranked'],
  ap: ['弛豫日志', 'Relaxation'], generation: ['生成日志', 'Generation'], worker: ['执行日志', 'Worker'],
  events: ['操作记录', 'Events'], manager: ['进程管理', 'Supervisor'], slurm: ['集群日志', 'Slurm'],
  partition: ['分区', 'Partition'], account: ['账户', 'Account'], time_limit: ['时限', 'Time limit'],
  memory: ['内存', 'Memory'], gres: ['GPU 配额', 'GPU resources'], cpus_per_task: ['每任务 CPU 数', 'CPUs per task'],
  NFORM: ['化学式单元数', 'Formula units'], SYMMOPS: ['对称操作数', 'Symmetry operations'],
  SLACK: ['最小间距调整', 'Separation slack'], COMPACT: ['紧凑结构', 'Compact cells'],
  VARVOL: ['可变体积', 'Variable volume'], MINSEP: ['最小间距', 'Minimum separation'],
}
export function label(key?: string) {
  const pair = labels[key || 'UNKNOWN']
  return pair ? t(...pair) : (key || '—')
}
export const num = (n?: number | null) => n == null ? '—' : n.toLocaleString('en-US')
export const fixed = (n?: number | null, places = 4) => n == null ? '—' : n.toFixed(places)
export function bytes(size?: number | null) {
  if (size == null) return '—'
  const unit = Math.min(4, Math.floor(Math.log2(Math.max(1, size)) / 10))
  return fixed(size / 1024 ** unit, unit ? 1 : 0) + ' ' + ['B', 'KiB', 'MiB', 'GiB', 'TiB'][unit]
}
export const time = (s?: string) => s ? new Date(s).toLocaleString(language.value === 'zh' ? 'zh-CN' : 'en-GB', {
  month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', hour12: false,
}) : '—'
export function hint(message: string) {
  const cpu = message.match(/CPU budget exceeded: (\d+) required, (\d+) allowed, (\d+) per task/)
  if (cpu) {
    const fit = Math.floor(Number(cpu[2]) / Number(cpu[3]))
    return t(`需要 ${cpu[1]} 个 CPU，当前上限 ${cpu[2]}，每任务 ${cpu[3]} 个。`,
      `Need ${cpu[1]} CPUs, limit ${cpu[2]}, ${cpu[3]} per task. `) +
      (fit ? t(`请将并发降至 ${fit}。`, `Reduce workers to ${fit}.`) :
        t('请降低生成和弛豫线程或调整额度。', 'Reduce generation and relaxation threads or adjust the limit.'))
  }
  if (/workers=1/i.test(message)) return t('直接使用 CUDA 时请将并发数改为 1。', 'Set workers to 1 for direct CUDA.')
  if (/Slurm CPU allocation/i.test(message)) return t('请增加每任务 CPU 申请，或留空匹配生成和弛豫的线程需求。', 'Raise CPUs per task or leave it blank to match generation and relaxation threads.')
  if (/Slurm GPU allocation|Invalid Slurm gres/i.test(message)) return t('请填写有效的 GPU 申请，例如 gpu:1。', 'Request GPUs with a valid value such as gpu:1.')
  if (/preview expired|configuration changed/i.test(message)) return t('配置已变化，请重新检查参数。', 'The configuration changed. Validate again.')
  if (/positive and finite/i.test(message)) return t('请输入有限正数，累计时限可留空。', 'Enter a finite positive number. The cumulative limit may be blank.')
  if (/outside the configured workspace and history roots/i.test(message)) return t('工作台实验请到「计算环境」恢复计算端实验登记。命令行运行请核对只读历史目录。', 'For workbench experiments, use Environments → Restore experiment registrations. For command-line runs, check the registered history roots.')
  if (/authorize this data/i.test(message)) return t('请在「计算环境」中添加存储位置，或改选已授权的目录。', 'Add a storage location in Environments or choose an authorized folder.')
  if (/No free space|No space left on device/i.test(message)) return t('请检查实验目录和默认工作区的剩余空间。', 'Check available space in both the experiment folder and the default workspace.')
  if (/already exists|FileExistsError/i.test(message)) return t('目录已存在，请选择其他位置或名称。', 'This folder already exists. Choose a different name or location.')
  if (/Storage directory changed|mount|directory has changed/i.test(message)) return t('请检查原数据盘是否已挂载，确认后重新连接。', 'Check the original mount and reconnect.')
  if (/File changed/i.test(message)) return t('文件正在变化，请刷新后重试。', 'The file changed. Refresh and retry.')
  if (/directory|storage|folder|No such file/i.test(message)) return t('请检查计算端的目录、所有者和读写权限。', 'Check the folder, ownership and permissions on the computing host.')
  if (/external adapter|cryoxplorer-generators/i.test(message)) return t('请在生成器的独立 Python 环境中核对适配器版本，使用本次发行的匹配 wheel。', 'Check the adapter in the separate generator environment. Use the matching wheel from this release.')
  if (/convergence flag/i.test(message)) return t('RES 缺少可核验的收敛标记。请检查 AP 后端，先用单个候选验证输出格式。', 'The RES lacks a verifiable convergence flag. Check the AP backend on one candidate first.')
  if (/timeout|timed out/i.test(message)) return t('检查候选时限和首次加载耗时，确认资源充足后再试。', 'Check the candidate time limit, startup time and available resources.')
  if (/produced no candidate/i.test(message)) return t('检查生成条件和种子文件，再查看生成日志。', 'Check generation constraints, the seed and the generator log.')
  if (/SSH|agent unavailable|Reconnect/i.test(message)) return t('在终端检查 SSH 登录和远程 cryox 路径，再到计算环境重连。', 'Verify SSH and the remote cryox command in a terminal, then reconnect.')
  if (/hash|checksum|stale|corrupt/i.test(message)) return t('核对原始文件和运行目录，确认完整后重建索引。', 'Check the original files and run directory before reindexing.')
  if (/missing|file|model|registered/i.test(message)) return t('检查计算环境中的依赖、模型登记和文件权限。', 'Check the registered resources, dependencies and file permissions.')
  if (/preview|invalid|value|error/i.test(message)) return t('检查参数与运行日志，然后重试。', 'Check the parameters and run logs before retrying.')
  return t('检查连接和诊断日志。', 'Check connectivity and diagnostics.')
}
