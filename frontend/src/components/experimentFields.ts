/** Older agents identify invalid fields in the error text, without a separate field path. */
const aliases: [RegExp, string][] = [
  [/experiment name/i, 'name'],
  [/chemical formula|formula length/i, 'formulas'],
  [/registered.*model file|model is registered for a different backend/i, 'model'],
  [/invalid relaxation device/i, 'device'],
  [/AIRSS seed|\.cell template/i, 'raw-seed'],
  [/generation profile|registered checkpoint|generator configuration/i, 'profile'],
  [/one candidate at a time/i, 'batch_size'],
  [/OpenMP threads|OMP threads/i, 'omp_num_threads'],
  [/MKL threads/i, 'mkl_num_threads'],
  [/Slurm CPU allocation|CPUs per Slurm task|每任务至少需要/i, 'cpus_per_task'],
  [/Slurm GPU allocation|GPU model|GPU 型号|显卡型号|GRES/i, 'gres'],
  [/GPU budget|GPU 总卡数|每张 GPU 至少|one CPU per GPU/i, 'gpu_budget'],
  [/CPU budget exceeded|workers=1|Direct CUDA|直接使用 CUDA|并发数|可将并发降至/i, 'workers'],
  [/CPU budget|CPU 上限|CPU 总核数|当前上限|CPUs = \d+, limit/i, 'cpu_budget'],
  [/time limit|作业时限/i, 'time_limit'],
  [/timeout|候选超时/i, 'candidate_timeout'],
  [/partition|分区/i, 'partition'],
  [/account|账户/i, 'account'],
  [/storage|directory|folder|space left|free space|authorize this data/i, 'storage'],
]

export function experimentField(message: string, fields: string[]) {
  const words = message.match(/[a-z][a-z0-9_]*/gi) ?? []
  // Prioritize explicit parameter names, e.g. "Invalid Slurm time_limit".
  for (const word of words) {
    if (fields.includes(word) && !['name', 'model', 'profile', 'seed'].includes(word)) return word
  }
  const alias = aliases.find(([pattern, field]) => fields.includes(field) && pattern.test(message))
  return alias?.[1] ?? words.find(word => fields.includes(word))
}
