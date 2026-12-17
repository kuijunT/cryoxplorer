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
export const time = (s?: string) => s ? new Date(s).toLocaleString(language.value === 'zh' ? 'zh-CN' : 'en-GB', {
  month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', hour12: false,
}) : '—'
export function hint(message: string) {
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
