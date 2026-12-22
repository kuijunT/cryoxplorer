/** Locate existing setup errors without changing the computing host's validation rules. */
import { t } from '../locales'
import type { ResourceEntry } from '../api/types'
import type { FieldIssue } from './setupGuides'

function invalidPath(path: string) {
  return !/^(~?\/)/.test(path) || path.split('/').includes('..') || /^~?\/[/.]*$/.test(path) || /\p{Cc}/u.test(path)
}

const missingFields: Record<string, string> = {
  source: 'source_root', diffcsp: 'source_root', vocab: 'tokenizer_dir', config: 'model_dir', checkpoint: 'model_dir',
  'hparams.yaml': 'model_dir', 'lattice_scaler.pt': 'model_dir', 'prop_scalers.pt': 'model_dir', 'prop_scaler.pt': 'model_dir',
}

function checkPath(key: string, entry: ResourceEntry) {
  if (entry.kind === 'tcsp' && !entry.paths[key])
    return t('请检查数据根目录。文件放在其他位置时，可在此指定路径。', 'Check the data root. If the item is elsewhere, specify its path here.')
  if (key === 'source_root') return entry.kind === 'mattergen'
    ? t('请填写项目根目录。打开它后应能找到 mattergen/common/utils/globals.py，输入框中请勿追加这段路径。',
      'Enter the project root. Look for mattergen/common/utils/globals.py inside it and omit this part from the field.')
    : t('请填写包含 diffcsp 文件夹的项目根目录。', 'Choose the project root containing the diffcsp folder.')
  if (key === 'environment') return t('请填专用环境文件夹，核对其中是否有 bin/python。', 'Enter the dedicated folder containing bin/python.')
  if (key === 'environment_file') return t('请填写环境依赖清单文件的完整路径，包含 .json 文件名。', 'Include the inventory file name and .json extension.')
  if (key === 'model_root') return t('请填写包含各模型子目录的文件夹。', 'Enter the parent directory of the model folders.')
  if (key === 'model_dir') return t('请填写权重文件夹，在其中核对上面缺少的文件和读取权限。', 'Enter the weights folder and check that the listed file exists and is readable inside it.')
  return t('请检查路径、文件内容及读取权限。', 'Check the path, file contents and read permissions.')
}

export function registrationIssue(message: string, entry: ResourceEntry): FieldIssue {
  if (/shared paths are already configured/.test(message))
    return { key: 'model_root', message: t('这些路径已有共享配置。请在计算环境重新识别模型。', 'These paths are already configured. Rescan the models in Environments.') }
  const missing = message.match(/Missing or unreadable ([\w.]+): (.+)/)
  if (missing) {
    const key = missingFields[missing[1]] || missing[1]
    const hint = checkPath(key, entry)
    return { key, message: t('找不到或无法读取 ', 'Missing or unreadable item · ') + missing[2] + t('。', '. ') + hint }
  }
  if (/new short registration name/.test(message))
    return { key: 'name', message: t('配置名称已被使用，请换一个新名称。', 'This configuration name is taken. Choose a new one.') }
  if (/Unsafe path component/.test(message))
    return { key: 'name', message: t('请以英文字母或数字开头，避免空格。', 'Start with a letter or digit and avoid spaces.') }
  if (/registration preview|registration changed/i.test(message))
    return { message: t('文件或配置已变化，请重新检查并预览。', 'The files or configuration changed. Check and preview again.') }
  if (/checkpoint and mode/.test(message))
    return { key: 'model_dir', message: t('请填写当前模式的权重文件夹，路径末尾请勿追加 config.yaml 或 checkpoints/last.ckpt。', 'Choose the weights folder for this mode. Leave off config.yaml and checkpoints/last.ckpt.') }
  if (/exactly one checkpoint/.test(message))
    return { key: 'model_dir', message: t('请选择只含一个 .ckpt 文件的模型文件夹。请检查 ', 'Choose a folder with exactly one .ckpt file. Check ') + entry.paths.model_dir }
  if (/LFS pointer/.test(message))
    return { key: entry.kind === 'model' ? 'model' : 'model_dir', message: t('权重文件只有下载链接，请获取完整的模型文件。', 'The file is a download pointer. Obtain the full weights.') }
  if (/trusted model checkpoint/.test(message))
    return { key: 'model', message: t('请选择 .model、.pt、.pth 或 .ckpt 文件。', 'Select a .model, .pt, .pth or .ckpt file.') }
  if (/inventory|Expecting value|JSONDecodeError|Expecting property name|Extra data: line/i.test(message))
    return { key: 'environment_file', message: t('请选取该环境的 JSON 文件，须包含非空的 versions 对象且不超过 4 MiB。文件名可以自定。', 'Choose an inventory JSON file for this environment with a nonempty versions object and size up to 4 MiB. Any JSON file name is allowed.') }
  if (/bin\/python|independent environment|absolute directory|trusted environment/.test(message))
    return { key: 'environment', message: t('请检查专用环境目录和权限，确认 bin/python 可以执行，并与主环境分开。', 'Check permissions and the executable bin/python in a dedicated environment separate from Core.') }
  if (/absolute path|symbolic links/.test(message)) {
    const key = Object.keys(entry.paths).find(k => invalidPath(entry.paths[k]))
    return { key, message: t('请使用计算端的实际路径，以 / 或 ~/ 开头，避免符号链接和 ..。', 'Use a real host path starting with / or ~/. Avoid symbolic links and .. components.') }
  }
  return { message }
}

export function installationIssue(message: string, paths: Record<string, string>, core: string): FieldIssue {
  if (message.includes('separate directories')) {
    const normalized = (p: string) => p.split('/').filter(s => s && s !== '.').join('/')
    const seen = new Set([normalized(core)])
    for (const key of ['mattergen', 'crystalflow']) {
      if (!paths[key]) continue
      const path = normalized(paths[key])
      if (seen.has(path)) return { key, message: t('主环境、MatterGen 和 CrystalFlow 必须使用不同的目录。', 'Choose separate directories for Core, MatterGen and CrystalFlow.') }
      seen.add(path)
    }
  }
  if (message.includes('Linux absolute path')) {
    const key = Object.keys(paths).find(k => invalidPath(paths[k]))
    return { key, message: t('请填写计算端的完整路径，以 / 或 ~/ 开头，不能包含 ..。', 'Enter a path on the computing host starting with / or ~/. Do not include .. components.') }
  }
  return { message }
}
