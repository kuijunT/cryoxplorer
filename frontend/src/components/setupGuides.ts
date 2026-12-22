/** Bilingual field guidance. Example paths are display-only and never populate the form. */
import { t } from '../locales'
import { generatorNames, modeName } from '../stores/setup'
import { installationDefaults, packageDefaults, pathExamples, modelRoot, officialModels, type InstallationPaths } from './installation'

export type FieldIssue = { key?: string; message: string }
export type FieldGuide = {
  label: string
  example: string
  hint: string
  tag: 'required' | 'optional' | 'prepare' | 'create' | 'auto'
  details?: { title: string; explain: string; files?: string; steps?: string[]; file?: boolean }
}

function tcspTree() {
  return [
    'TCSP/',
    '├── data/',
    '│   ├── data.csv',
    '│   ├── mixed_data4/  ' + t('（CIF 结构模板）', '(CIF templates)'),
    '│   └── matscholar-embedding.json',
    '└── BERTOS/',
    '    ├── trained_models/ICSD_CN/',
    '    │   ├── config.json',
    '    │   └── model.safetensors ' + t('或', 'or') + ' pytorch_model.bin',
    '    └── tokenizer/vocab.txt',
  ].join('\n')
}

const sources = {
  mattergen: 'mattergen/common/utils/globals.py',
  crystalflow: 'diffcsp/',
}
const flowMetadata = ['hparams.yaml', 'lattice_scaler.pt', 'prop_scalers.pt', 'prop_scaler.pt']

function modelFiles(kind: string) {
  return kind === 'mattergen' ? ['config.yaml', 'checkpoints/last.ckpt']
    : [...flowMetadata, '*.ckpt ' + t('（仅一个文件）', '(exactly one file)')]
}

export function registrationGuides(kind: string, mode: string, entered: Record<string, string>, dirs: InstallationPaths, model?: string, project = false): Record<string, FieldGuide> {
  const sample = pathExamples(dirs, kind, mode, entered, model)
  const name: FieldGuide = {
    label: t('配置名称', 'Configuration name'), example: (kind === 'model' ? 'MACE' : generatorNames[kind]) + '-01', tag: 'required',
    hint: t('取一个方便以后选择的新名称，以英文字母或数字开头，可用点、横线和下划线。', 'Choose a memorable, unique name. Start with a letter or digit. Dots, hyphens and underscores are allowed.'),
  }
  if (kind === 'model') return {
    name,
    model: {
      label: t('弛豫模型文件', 'Relaxation model file'), example: sample.model, tag: 'required',
      hint: t('请向站点维护者索取与所选后端匹配的模型，填写包含文件名的完整路径。', 'Ask your site for a model compatible with this backend. Include the file name in the path.'),
      details: {
        title: t('查看模型文件要求', 'Check the model file requirements'),
        file: true,
        explain: t('只使用可信来源的完整权重文件。安装助手只检查存放目录，需自行将模型上传到计算端。', 'Use complete weights from a trusted source. Upload the file to the host. The assistant only checks the folder.'),
        files: t('可用扩展名', 'Supported extensions') + '  .model   .pt   .pth   .ckpt',
      },
    },
  }
  if (kind === 'tcsp') return {
    name,
    resource_root: {
      label: t('TCSP 数据根目录', 'TCSP data root directory'), example: sample.resource_root, tag: 'required',
      hint: t('填写同时包含 data 和 BERTOS 两个文件夹的目录。', 'Choose the folder containing both data and BERTOS.'),
      details: {
        title: t('查看需要准备的文件', 'View the required files'),
        explain: t('向站点维护者获取完整的 TCSP 数据，按下图上传。请填 TCSP 这一层，避免多选一层 data。', 'Get the full TCSP dataset from your site and upload it as shown. Select the TCSP folder one level above data.'),
        files: tcspTree(),
      },
    },
    database: {
      label: t('原型数据库文件', 'Prototype database file'), example: sample.database, tag: 'optional',
      hint: t('选择记录晶体原型及其组成的 CSV 文件。', 'Choose the CSV file listing crystal prototypes and their compositions.'),
    },
    template_dir: {
      label: t('结构模板目录', 'Structure template directory'), example: sample.template_dir, tag: 'optional',
      hint: t('填写存放原型晶体结构 CIF 文件的文件夹。', 'Choose the folder containing the prototype CIF files.'),
    },
    embeddings: {
      label: t('元素嵌入文件', 'Element embedding file'), example: sample.embeddings, tag: 'optional',
      hint: t('选择用于计算元素相似程度的 JSON 文件。', 'Choose the JSON file used to calculate the similarity between elements.'),
    },
    model_dir: {
      label: t('模型权重目录', 'Model weights directory'), example: sample.model_dir, tag: 'optional',
      hint: t('填写存放 BERTOS 氧化态预测模型及 config.json 的文件夹。', 'Choose the folder with the BERTOS oxidation-state model and config.json.'),
    },
    tokenizer_dir: {
      label: t('分词器目录', 'Tokenizer directory'), example: sample.tokenizer_dir, tag: 'optional',
      hint: t('填写包含 vocab.txt 的文件夹，模型用这份词表识别元素。', 'Choose the folder with vocab.txt, the vocabulary used to recognize elements.'),
    },
  }
  const folder = sample.model_dir?.split('/').pop()
  const source = kind === 'mattergen'
    ? 'mattergen/\n└── common/\n    └── utils/\n        └── globals.py' : 'diffcsp/'
  const method = modeName(kind, mode)
  const official = kind === 'mattergen' ? 'checkpoints/' : 'ckpt-v1.0.0/'
  if (project) name.hint = t('名称可修改，保存后供所有模型共用。', 'Editable. All models will share this name.')
  return {
    name,
    environment: {
      label: project ? t('Python 环境目录', 'Python environment') : t('生成器独立 Python 环境目录', 'Generator Python environment directory'), example: sample.environment, tag: project ? 'auto' : 'required',
      hint: project ? t('选择安装了 ', 'Select the dedicated environment for ') + generatorNames[kind] + t(' 的独立环境，留空可尝试自动识别。', '. Leave blank to try automatic detection.')
        : t('填写含 bin/python 的专用环境文件夹，路径写到环境名称这一层。', 'Choose the dedicated environment folder containing bin/python. End the path at the environment name.'),
      details: {
        title: t('如何确认环境目录？', 'How to identify the environment folder'),
        explain: t('使用安装助手创建或选用的独立环境。请勿把 bin/python 追加到输入框。', 'Use the dedicated environment chosen in the installer. Omit bin/python from your entry.'),
        files: 'bin/\n└── python',
      },
    },
    source_root: {
      label: generatorNames[kind] + (project ? t(' 项目目录', ' project folder') : t(' 源码目录', ' source directory')), example: sample.source_root, tag: 'required',
      hint: project ? t('填写从 GitHub 克隆的项目根目录，工作台会检查其中的 ', 'Enter the project cloned from GitHub. The workbench checks ') + official
        : t('填写下载的项目根目录，只填到最外层的项目文件夹。', 'Enter the top-level folder of the downloaded project.'),
      details: {
        title: t('如何确认源码目录？', 'How to identify the source folder'),
        explain: t('在安装助手中执行「下载并核对生成器源码」。离线时向维护者获取完整仓库。', 'Follow “Download and check the generator source” in the assistant. Offline, get the complete checkout from your site.') +
          (kind === 'mattergen' ? t('输入框里不要加上内部的 mattergen 子目录或 globals.py 文件名。', ' Omit the inner mattergen folder and the globals.py file name.')
            : t('请填 diffcsp 的上一级目录。', ' Enter the parent folder of diffcsp.')),
        files: project ? ['.git/', official, source].join('\n') : source,
      },
    },
    model_root: {
      label: t('模型根目录', 'Model root directory'), example: sample.model_root, tag: project ? 'optional' : 'required',
      hint: project ? t('仅在模型存放于其他位置时填写。已有配置、官方目录和 model/ 中的完整模型均可复用。','Only needed for custom locations. Verified models in existing profiles, the official folder and model/ can be reused.')
        : t('填写所有模型文件夹的上一级目录。只需配置一次，补充模型后可重新识别。',
        'Choose the parent folder of the models. Save it once and rescan when you add more models.'),
      details: {
        title: t('如何找到模型根目录？', 'How to locate the model root'),
        explain: t('打开这个目录后，应能直接看到下列一个或多个模型文件夹。每个文件夹的名字要保留，输入框填到它们的上一级。',
          'Open this folder to find one or more of the following model folders. Keep their names and enter their parent folder.'),
        files: Object.values(officialModels[kind]).flat().map(id => id + '/').join('\n') +
          t('\n\n每个文件夹应包含\n', '\n\nRequired inside each folder\n') + modelFiles(kind).join('\n'),
      },
    },
    model_dir: {
      label: t('模型权重目录', 'Model weights directory'), example: sample.model_dir, tag: 'required',
      hint: t('当前选择「' + method + '」，请填写 ' + folder + ' 权重所在的文件夹。', 'For ' + method + ', choose the folder with the ' + folder + ' weights.'),
      details: {
        title: t('查看需要包含的模型文件', 'View the required model files'),
        explain: t('按安装助手的权重步骤下载并校验。填写当前模式的权重文件夹，末尾不要加上文件名。', 'Download and verify weights using the assistant. Enter the folder for this mode and omit file names.'),
        files: folder + '/\n' + (kind === 'mattergen'
          ? '├── config.yaml\n└── checkpoints/\n    └── last.ckpt'
          : modelFiles(kind).map((file,i) => (i === flowMetadata.length ? '└── ' : '├── ') + file).join('\n')),
      },
    },
    environment_file: {
      label: t('环境依赖清单文件（JSON）', 'Environment inventory file (JSON)'), example: sample.environment_file, tag: project ? 'optional' : 'required',
      hint: project ? t('默认读取该环境已有清单或 inventory.json。自定义路径需包含 .json 文件名。','Uses a saved inventory or inventory.json in this environment. Include the .json file name for an override.')
        : t('填写这套环境的完整清单文件路径，包含文件名和 .json 后缀。', 'Enter the full path to this environment’s inventory including the file name and .json extension.'),
      details: {
        title: t('如何获取环境依赖清单？', 'How to get the inventory file'),
        file: true,
        steps: [
          t('打开安装助手。', 'Open the installation assistant.'),
          t('选择该生成器和它的独立环境。', 'Select the generator and its dedicated environment.'),
          t('在计算端执行「检查依赖并生成环境清单」中的命令。', 'Run “Check dependencies and save the inventory” on the computing host.'),
          t('填写生成的 JSON 文件完整路径。', 'Enter the full path of the generated JSON file.'),
        ],
        explain: t('默认文件名为 inventory.json。也可选用其他名称的有效清单，文件中的版本信息须与当前环境一致。', 'The default name is inventory.json. Other JSON names are valid if the recorded versions match this environment.'),
      },
    },
  }
}

type InstallChoices = { mattergen_models?: string[]; features: string[]; offline: boolean; existing: boolean; reuse: string[] }
type Generator = keyof typeof sources

function sourceGuide(external: Generator[], tcsp: boolean, offline: boolean): FieldGuide {
  const folders = external.map(key => key + '/').join(' · ')
  const files = external.map(key => key + '/.git/\n' + key + '/' + sources[key])
  if (tcsp) files.push(tcspTree())
  const data = t('请提前向维护者获取 TCSP 数据并放在此目录下。', 'Obtain TCSP data from your site and place it here in advance.')
  const upload = t('请提前上传完整源码文件夹 ', 'Upload the complete source folders in advance · ')
  const download = t('运行命令后，源码保存在子目录 ', 'Running the commands downloads source into ')
  return {
    label: t('源码存放目录', 'Source parent directory'), example: installationDefaults.sources,
    tag: tcsp || offline ? 'prepare' : 'create',
    hint: [tcsp ? data : '', folders ? (offline ? upload : download) + folders : ''].filter(Boolean).join(' '),
    details: {
      title: t('查看源码和数据目录结构', 'View the source and data layout'),
      explain: t('填写以下文件夹的上一级目录。', 'Enter the parent of these folders. ') + (folders
        ? offline ? t('请向维护者获取与安装指南中版本一致的仓库，上传时保留隐藏的 .git 文件夹。', 'Ask for the revision specified in the guide. Include the hidden .git folder when uploading.')
          : t('命令会从项目仓库下载并核对版本，请保留下载后的文件夹。', 'The commands fetch and check each source revision. Keep the downloaded folders in place.')
        : t('安装命令会检查提前放好的 TCSP 文件夹。', 'The commands check the TCSP folder you provide.')),
      files: files.join('\n\n'),
    },
  }
}

function weightsGuide(external: Generator[], relaxation: boolean, offline: boolean, selected?: string[]): FieldGuide {
  const files = external.map(key => {
    const pinned = offline && key === 'crystalflow'
    const names = Object.values(officialModels[key]).flat()
    const flowFiles: Record<string, string> = {
      'CSP-mp-20': 'epoch=2462-step=261078.ckpt', 'DNG-mp-20': 'epoch=2694-step=72765.ckpt',
      'CSP-mp-calypso-60': 'epoch=1714-step=3524325.ckpt', 'DNG-mp-20-Ef': 'epoch=2219-step=59940.ckpt',
    }
    const folders = key === 'crystalflow'
      ? names.map(id => id + '/' + (pinned ? '\n  ' + flowFiles[id] : ''))
      : (selected ?? names).map(id => id + '/')
    const common = pinned ? flowMetadata : modelFiles(key)
    return [...folders, t('每个文件夹均需包含', 'Required in each folder'), ...common.map(file => '  ' + file)].join('\n')
  })
  const notes = []
  if (relaxation) {
    notes.push(t('请提前放好站点提供的弛豫模型文件。', 'Place the relaxation model from your site here in advance.'))
    files.push(t('弛豫模型文件，例如 MACE.model', 'Relaxation model, e.g. MACE.model'))
  }
  if (offline && external.includes('crystalflow')) notes.push(t('请提前准备四个模型的文件或官方压缩包。', 'Prepare the four models or the official archive.'))
  else if (external.length) notes.push(offline
    ? t('请上传所选模型的权重及配置。', 'Upload the selected weights and configurations.')
    : t('命令只下载缺少的文件。每个模型保存在这里的独立子目录中。', 'Only missing files are downloaded. Each model gets a folder here.'))
  const archive = offline && external.includes('crystalflow')
  return {
    label: external.length ? generatorNames[external[0]] + t(' 模型根目录', ' model root directory') : t('弛豫模型存放目录', 'Relaxation model directory'),
    example: external.length ? modelRoot(installationDefaults.sources, external[0]) : installationDefaults.weights,
    tag: relaxation || offline ? 'prepare' : 'create', hint: notes.join(' '),
    details: {
      title: t('查看权重文件清单', 'View the weights checklist'),
      explain: (external.length
        ? t('请保留原有目录结构和文件名。', 'Keep the original folder structure and file names. ')
        : t('这里填写存放目录，稍后配置弛豫模型时再选具体文件。', 'Use the parent folder here and the actual file in the relaxation configuration. ')) +
        (archive ? t('CrystalFlow 也可直接上传官方 ckpt-v1.0.0.zip，由命令校验并解压。', 'For CrystalFlow you may instead upload the official ckpt-v1.0.0.zip for the commands to verify and unpack.') : ''),
      files: files.join('\n\n'),
    },
  }
}

function environmentGuide(key: Generator | 'core', reuse: boolean): FieldGuide {
  const version = key === 'mattergen' ? (reuse ? '3.10+' : '3.10') : key === 'crystalflow' ? '3.11' : (reuse ? '3.12+' : '3.12')
  const title = key === 'core' ? t('主环境目录', 'Core directory') : generatorNames[key] + t(' 环境目录', ' environment directory')
  return {
    label: title + ' · Python ' + version, example: key === 'core' ? packageDefaults.core : installationDefaults[key],
    tag: reuse ? 'prepare' : 'create',
    hint: reuse ? t('选择含 bin/python 的已有专用目录，确保没有任务正在使用。', 'Choose an existing dedicated folder containing bin/python with no active jobs.')
      : t('填写一个尚不存在的目录，安装命令会创建它。', 'Enter a folder that does not yet exist. The commands will create it.'),
  }
}

function packageGuide(adapter: boolean): FieldGuide {
  const prefix = adapter ? 'cryoxplorer_generators-' : 'cryoxplorer-'
  return {
    label: adapter ? t('生成器适配器安装包（.whl 文件）', 'Generator adapter package (.whl file)')
      : t('CryoXplorer 安装包（.whl 文件）或源码目录', 'CryoXplorer package (.whl file) or source directory'),
    example: adapter ? packageDefaults.adapter : packageDefaults.package, tag: 'prepare',
    hint: adapter
      ? t('从配套发行包获取生成器连接组件（适配器）并上传，填写计算端的完整文件路径。', 'Upload the generator connector (adapter) from the matching release and enter its full path on the host.')
      : t('上传配套的主程序安装包，或填写包含 pyproject.toml 的 CryoXplorer 源码目录。', 'Upload the matching Core package or choose the CryoXplorer source folder containing pyproject.toml.'),
    details: {
      title: t('查看文件获取和上传方法', 'How to get and upload this file'),
      file: true,
      explain: t('向维护者索取计算端发行包，找到文件名以 ' + prefix + ' 开头的 .whl。用文件管理器或 SFTP 将它和 SHA256SUMS 放到计算端主目录下的 cryox 文件夹。保留原文件名和扩展名，无需解压。',
        'Ask for the computing release. Find the .whl starting with ' + prefix + ' and copy it with SHA256SUMS to the cryox folder in your host home directory using a file manager or SFTP. Keep its original name and leave it packed.'),
    },
  }
}

export function installationGuides(choices: InstallChoices, external: Generator[], calculators: string[]): Record<string, FieldGuide> {
  const { offline, existing, reuse, features } = choices
  const guides: Record<string, FieldGuide> = {
    wheelhouse: {
      label: t('离线安装包目录（wheelhouse）', 'Offline packages directory (wheelhouse)'),
      example: packageDefaults.wheelhouse, tag: 'prepare',
      hint: t('请提前上传与目标 Linux 和 Python 匹配的依赖安装包，填写存放这些文件的目录。', 'Upload dependency packages matching the target Linux and Python versions. Choose the folder holding the files.'),
      details: {
        title: t('离线时要备齐哪些文件？', 'What should I transfer for offline use?'),
        explain: t('请维护者在联网机器上备齐所选软件及构建工具的 .whl 和校验清单。将安装包放在这个文件夹内，源码和模型分别按下方提示存放。目标机器须已有对应的 Python。', 'Ask the maintainer for wheels for all selected packages and build tools, plus checksums. Put the wheels here. Use the separate paths below for source and models. The target needs the appropriate Python available locally.'),
      },
    },
    sources: sourceGuide(external, features.includes('tcsp'), offline),
    weights: weightsGuide([], true, offline),
    core: environmentGuide('core', existing), adapter: packageGuide(true), package: packageGuide(false),
    ap_wheel: {
      label: t('AIRSSpy 安装包（.whl 文件）', 'AIRSSpy .whl file'), example: '~/cryox/airsspy-….whl', tag: 'optional',
      hint: t('主环境已有适用的 ap 命令可留空，否则请上传站点提供的安装包并填写文件路径。', 'Leave blank if Core already has a compatible ap command. Otherwise upload the site build and enter its full file path.'),
    },
  }
  for (const key of external) {
    guides[key] = environmentGuide(key, reuse.includes(key))
    guides[key + '_root'] = weightsGuide([key], false, offline, choices.mattergen_models)
  }
  for (const key of calculators) guides[key] = {
    label: generatorNames[key] + t(' 站点安装包（.whl 文件）', ' site package (.whl file)'),
    example: '~/cryox/' + (key === 'torch_sim' ? 'torch_sim_atomistic' : key) + '-….whl', tag: 'optional',
    hint: t('需要安装时向维护者索取并上传对应的 .whl 文件，留空只检查已安装的软件。', 'Upload the wheel provided by your site to install it. Leave blank to only check the installed software.'),
  }
  return guides
}
