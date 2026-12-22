/** Explain each runnable Bash block and how to recover without deleting existing files. */
import { t } from '../locales'
import type { InstallStep } from './installation'

export function instruction(step: InstallStep, offline: boolean, reuse: boolean, verifyOnly = false) {
  const version = step.feature === 'mattergen' ? '3.10' : '3.11'
  const phase = step.feature === 'mattergen_weights' && !['base_weights', 'element_weights', 'mattergen_weights'].includes(step.phase)
    ? 'target_weights' : step.phase
  switch (phase) {
    case 'tools':
      return {
        title: t('检查工具和安装文件', 'Check tools and installation files'),
        action: t('先确认终端连到了目标 Linux 机器。这一步只读取信息，不会安装软件。', 'Check that the terminal is on the target Linux machine. This step only reads information.'),
        result: t('第一行是 Linux，下面列出所需工具和文件的位置。', 'The output starts with Linux and lists the required tools and files.') +
          (step.command.includes('sha256sum ') ? t('用文本编辑器打开可信发行包里的 SHA256SUMS，找到同名 .whl 那一行。把开头的 64 位字符与终端输出的摘要逐位核对，完全一致才继续。', ' Open SHA256SUMS from the trusted release in a text editor. Locate the same .whl filename. Continue only if all 64 characters match the terminal digest.') : ''),
        fix: t('看到 Missing 时，请让服务器管理员提供该行点名的工具，加载后重试。看到 No such file 时，核对文件名和大小写，把安装包上传到提示的目录，或返回修改路径。', 'For Missing, ask the host administrator how to load the named tool and try again. For No such file, check spelling and case, upload the file or edit the path.'),
      }
    case 'core_environment':
      return {
        title: reuse ? t('检查已有主环境', 'Check the existing Core environment') : t('创建主环境', 'Create the Core environment'),
        action: reuse ? t('检查所选环境里的 Python 和 pip。后续命令可能在这里安装软件，请确认它没有在运行任务。', 'Check Python and pip in the selected environment. Later commands can install software here. Make sure no jobs are using it.') : t('用 Python 3.12 创建一个只供 CryoXplorer 使用的目录，再确认安装工具可用。', 'Create a directory for CryoXplorer with Python 3.12 and check its installation tools.'),
        result: t('能看到 Python 和 pip 的版本。', 'Both Python and pip report their versions.'),
        fix: t('新建时请选择还不存在的目录。使用已有环境时，请选包含 bin/python 的目录，确认 Python 版本至少为 3.12。', 'For a new environment choose an unused directory. For an existing one choose the folder containing bin/python with Python 3.12 or later.'),
      }
    case 'core_install':
      return {
        title: t('安装 CryoXplorer 和选中的扩展', 'Install CryoXplorer and selected extras'),
        action: t('把安装包或源码装入主环境。勾选的 PyXtal 和 TCSP 依赖也在这里安装。请等待下载结束。', 'Install the package or source tree into Core, including PyXtal and TCSP dependencies when selected. Wait for downloads to finish.'),
        result: t('安装完成，或提示软件已经存在。下一步将检查它能否启动。', 'The packages install or are already present. The next step checks startup.'),
        fix: t('检查安装包是否匹配当前 Python。找不到依赖时，联网安装请检查网络，离线安装请补齐对应版本的安装包。', 'Check that the package matches Python. For missing dependencies, check network access or add the matching offline wheels.'),
      }
    case 'core_check':
      return {
        title: t('验证主环境能否启动', 'Verify Core startup'),
        action: t('先检查各软件版本能否配合使用，再启动 CryoXplorer 的环境检查。这里不会提交作业。', 'Check package compatibility and start the CryoXplorer environment check. This does not submit a job.'),
        result: t('能看到计算端版本和功能清单。没有选装的功能可稍后配置。', 'The agent reports its version and capabilities. Unselected features can be configured later.'),
        fix: t('若找不到 cryox，请返回选择正确的主环境或勾选 Core。若列出冲突的包，请在新的独立目录按匹配版本重装。', 'If cryox is missing, choose the right environment or select Core. For conflicting packages, install matching versions in a new directory.'),
      }
    case 'database':
      return {
        title: t('核对原型数据库文件', 'Check the prototype database'),
        action: t('将站点提供的完整 TCSP 文件夹放在源码存放目录下，保留 data 和 BERTOS 两个子目录。运行命令逐项查看。', 'Place the complete TCSP folder from your site in the source parent folder. Preserve data and BERTOS. Run the command to list the required items.'),
        result: t('列出数据库、结构模板、嵌入文件、模型和词表。', 'The database, templates, embeddings, model and vocabulary are listed.'),
        fix: t('核对 TCSP 的大小写和解压层级。若出现 TCSP/TCSP，请选择内层 TCSP 的上一级目录。', 'Check the case and extraction level. For TCSP/TCSP, choose the parent of the inner TCSP folder.'),
      }
    case 'source':
      return {
        title: offline ? t('核对已上传的源码版本', 'Check the uploaded source revision') : t('下载并核对生成器源码', 'Download and check the generator source'),
        action: offline ? t('请将包含隐藏目录 .git 的完整源码复制到指定位置。命令会核对当前版本。', 'Transfer the entire source tree including the hidden .git directory. The command checks the selected revision.') : t('普通 GitHub 源码 ZIP 没有 .git。下方命令克隆兼容版本，已有项目只核对版本。', 'GitHub source ZIPs omit .git. Clone the supported revision with the command below. Existing checkouts are only checked.'),
        result: t('源码版本匹配。已有源码时可能只显示通过标记。', 'The source revision matches. An existing checkout may print only the success marker.'),
        fix: t('检查网络或离线源码是否完整。已有源码版本不符时，改用新的源码存放目录，保留原目录。', 'Check network access or the offline checkout. For a revision mismatch use another parent directory and preserve the old tree.'),
      }
    case 'environment':
      return {
        title: reuse ? t('检查生成器独立环境', 'Check the generator environment') : t('新建生成器独立环境', 'Create the generator environment'),
        action: reuse ? t('核对你提供的目录里的 Python。后续命令会在这里安装依赖，确认没有任务正在使用它。', 'Check Python in your chosen directory. Dependencies will be installed here. Check that no jobs use it.') : t('让 uv 创建专用 Python 环境，随后检查版本。无需手动激活这个环境。', 'Let uv create a dedicated Python environment and check its version. No manual activation is needed.'),
        result: reuse && step.feature==='mattergen' ? t('显示 Python 3.10 或更高的 3.x 版本。','Look for Python 3.10 or a later 3.x version.') : t('看到 Python ', 'Look for Python ') + version + '.x',
        fix: t('若目录已存在，请换一个新目录，或返回勾选使用已有环境。版本不符时请另建环境。离线安装前需在目标机备好对应的 Python。', 'If the folder exists, choose a fresh path or select reuse. Use a separate environment for a different Python version. Offline hosts need the matching Python in advance.'),
      }
    case 'flow_dependencies':
      return {
        title: t('安装 CrystalFlow 的计算库', 'Install CrystalFlow computing libraries'),
        action: t('为 Linux x86_64 和 CUDA 12.1 安装指定版本的 PyTorch 和图计算库。文件较大，请等待终端返回提示符。', 'Install pinned PyTorch and graph libraries for Linux x86_64 and CUDA 12.1. Large downloads may take a while.'),
        result: t('两批依赖均安装完成。GPU 是否可用还需在计算节点检查。', 'Both dependency groups finish installing. GPU access still needs a compute-node check.'),
        fix: t('核对机器架构、Python 3.11、可用空间和 CUDA 版本，离线时还要核对每个安装包。', 'Check the machine architecture, Python 3.11, available space and CUDA version. Check every wheel when offline.'),
      }
    case 'dependencies':
      return {
        title: t('安装生成器和依赖', 'Install the generator and dependencies'),
        action: t('从刚才核对过的源码安装生成器。这一步可能耗时较长。安装后还会使用源码目录，请保留它。', 'Install from the verified source tree. This can take time. Keep the source folder in place after installation.'),
        result: t('依赖解析和安装都已完成。', 'Dependency resolution and installation finish.'),
        fix: offline ? t('记录第一条错误中缺少的包名和版本，请维护者补齐离线安装包后重试。', 'Note the first missing package and version. Ask for matching offline wheels and try again.') : t('检查机器能否访问软件源、磁盘空间是否足够。若网络受限，返回选择离线安装。', 'Check access to the package index and free disk space. Use offline installation on a restricted network.'),
      }
    case 'adapter':
      return {
        title: t('安装生成器连接组件', 'Install the generator connector'),
        action: t('安装负责传递结构的适配器，再用生成器自己的 Python 检查能否找到它。', 'Install the adapter that transfers structures and check that the generator’s Python can find it.'),
        result: t('适配器已安装，并且能在这个独立环境中找到。', 'The adapter is installed and discoverable in this environment.'),
        fix: t('选择发行包内文件名以 cryoxplorer_generators 开头的 .whl，确认已上传到目标机器，并检查路径拼写。', 'Select the release .whl starting with cryoxplorer_generators. Check that it was uploaded and the path is correct.'),
      }
    case 'inventory':
      return {
        title: t('检查依赖并生成环境清单', 'Check dependencies and save the inventory'),
        action: t('核对软件包的版本要求，然后把已安装的版本写入独立环境目录下的 inventory.json。稍后配置时要用这个文件。', 'Check package requirements and write the installed versions to inventory.json in the generator environment. Setup uses this file later.'),
        result: t('依赖检查通过，已创建非空的 inventory.json。', 'Dependencies pass and a nonempty inventory.json is created.'),
        fix: t('若提示 File exists，旧清单已保留。已完成过这一步可查看下一步。软件版本变动时请使用新环境，避免沿用旧清单。', 'File exists means the previous inventory was preserved. Continue only if this step already succeeded. Use a fresh environment when package versions change.'),
      }
    case 'mattergen_weights':
    case 'target_weights':
    case 'base_weights':
    case 'element_weights':
    case 'flow_archive':
    case 'flow_weights': {
      const archive = step.phase === 'flow_archive'
      const verify = verifyOnly || offline || step.phase === 'flow_weights'
      const title = {
        target_weights: 'MatterGen · ' + step.phase.replace(/_weights$/, ''),
        mattergen_weights: t(' MatterGen 预训练模型', 'MatterGen pretrained models'),
        base_weights: t('扩散生成权重 · mattergen_base', 'Diffusion weights · mattergen_base'),
        element_weights: t('限定元素集合权重 · chemical_system', 'Element-set weights · chemical_system'),
        flow_archive: t('CrystalFlow 权重压缩包', 'CrystalFlow weights archive'),
        flow_weights: t(' CrystalFlow 预训练模型', 'CrystalFlow pretrained models'),
      }[phase]
      return {
        title: (verify ? t('校验', 'Verify ') : t('下载并校验', 'Download and verify ')) + title,
        action: archive ? t('文件齐全时跳过下载。缺文件时校验并解压 ckpt-v1.0.0.zip。命令会清理临时下载的压缩包，保留你上传的压缩包。',
          'Skip downloading if all files are present. Otherwise verify and unpack ckpt-v1.0.0.zip. Temporary downloads are removed. Archives you uploaded are kept.') :
          (verify ? t('读取本机已有的权重。', 'Read the staged weights. ') : t('只下载缺少的权重文件，请等待下载完成。', 'Download only missing files and wait for completion. ')) +
          t('用 SHA-256 对比预期内容，检查文件是否完整。', 'Compare SHA-256 digests to check file integrity.'),
        result: archive ? t('解压结束或已找到离线文件。下一步还要校验权重。', 'Extraction finishes or files are already staged. Model verification follows.') : t('文件校验一致，无需自己比较长串数字。', 'The files match. There is no need to compare long numbers manually.'),
        fix: t('请核对目录和剩余空间。Git LFS 失败时可改用「官方文件直连」。校验失败时请换一个空目录，保留旧文件。', 'Check paths and free space. If Git LFS fails choose direct official files. For checksum failures use an empty folder and preserve the old files.'),
      }
    }
    case 'ap_install':
    case 'calculator_install':
      return {
        title: t('安装站点提供的软件包', 'Install the site package'),
        action: t('用主环境的 Python 安装已上传的 .whl 文件。', 'Use the Core Python to install your uploaded .whl file.'),
        result: t('安装完成，下一步检查程序接口。', 'Installation completes. The next step checks the interface.'),
        fix: t('核对文件名、Python 版本和站点提供的依赖清单。', 'Check the file name, Python version and site dependencies.'),
      }
    case 'search':
    case 'relax':
      return {
        title: step.phase === 'search' ? t('检查随机搜索命令', 'Check search commands') : t('检查弛豫命令', 'Check relaxation commands'),
        action: t('查看站点的 AIRSSpy 命令帮助。不会启动搜索或弛豫。', 'Read your site’s AIRSSpy command help without starting a search or relaxation.'),
        result: t('显示命令用法和可用选项。', 'The command usage and options appear.'),
        fix: t('找不到 buildcell 时请加载站点的 AIRSS。找不到 ap 时请向维护者索取兼容的 AIRSSpy 安装包。', 'Load your site’s AIRSS for buildcell. If ap is missing, obtain a compatible AIRSSpy wheel from the maintainer.'),
      }
    case 'calculator_check':
      return {
        title: t('检查弛豫软件和模型存放目录', 'Check relaxation software and the model folder'),
        action: t('查看计算器和 MACE 的版本，检查依赖，确认权重存放目录可见。', 'List calculator and MACE versions, check dependencies and locate the weights folder.'),
        result: t('列出软件版本和目录。接下来还需单独选择模型文件。', 'The versions and directory are listed. Choose the model file separately.'),
        fix: t('核对站点安装包、模型所在目录及读取权限。', 'Check the site packages, model folder and read permissions.'),
      }
    case 'scheduler':
    case 'device':
      return {
        title: step.phase === 'scheduler' ? t('检查 Slurm 命令', 'Check Slurm commands') : t('查看当前节点的 GPU', 'Check GPUs on the current node'),
        action: t('只查看当前机器提供的功能，不申请计算资源。', 'Inspect the current machine without requesting an allocation.'),
        result: step.phase === 'scheduler' ? t('列出五个 Slurm 命令的位置。', 'Five Slurm command paths are listed.') : t('显示当前可见的 GPU 和驱动信息。', 'Visible GPU and driver information appears.'),
        fix: t('登录节点可能看不到 GPU。请向管理员确认需要加载的模块，或稍后通过「按任务检查」申请节点检查。', 'Login nodes may hide GPUs. Ask about site modules or request a node check later under Check by task.'),
      }
    default: throw new Error('Unknown installation step ' + step.phase)
  }
}
