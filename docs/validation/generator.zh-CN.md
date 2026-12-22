# 结构生成器验证记录

> 历史科研与验证记录。下列版本、路径和实测结果来自 CryoXplorer，不代表 MATCSG 的验收结果。
>
> 下方界面链接展示 MATCSG 1.0.0 的示例输入。原始截图见 Git 标签 `cryoxplorer-final` 下的 `docs/images/`。历史样本和统计数据保持原样。

2026 年 12 月 20–21 日，Linux x86-64。工作台 `0.1.10`，计算端 `0.2.0+workbench.8`，独立模型环境适配器 `0.1.0+workbench.3`，PyXtal `1.1.5`。

[参数与执行示例](../generation-controls.zh-CN.md) · [English guide](../generation-controls.md) · [逐任务数据](samples/samples.json) · [带隙界面](../images/workbench-band-gaps-zh.png) · [压力界面](../images/workbench-pressure-zh.png) · [晶格与位点界面](../images/workbench-rocksalt-zh.png)

**9 个 MatterGen 和 4 个 CrystalFlow 官方模型均完成真实 GPU 采样，PyXtal 完成三维无机晶体构造。** 这些测试验证输入、采样和结构文件。**没有测算带隙、磁性、体积模量、凸包上方能量、形成能或其他目标性质。** 例如，将 225 传入 MatterGen 后，CLI 和浏览器得到的结构分别识别为空间群 1 和 166。对初始空间群有硬要求时，应使用 PyXtal。

## 样本清单

| 独立运行 | MatterGen | CrystalFlow | PyXtal | 文件数 | 运行依据 |
|---|---:|---:|---:|---:|---|
| CLI 基本及尾批测试 | 14 | 10 | 21 | 45 | Slurm 651649、CPU 测试 |
| CLI 非默认采样设置 | 1 | 1 | 0 | 2 | Slurm 651723 |
| CLI 提交 Slurm 作业和数组 | 3 | 0 | 2 | 5 | 651688、651663 |
| 浏览器逐模型提交 | 11 | 6 | 1 | 18 | Slurm 651657 |
| Linux 分发包浏览器复测 | 1 | 1 | 1 | 3 | Slurm 651719 |
| **归档总数** | **30** | **18** | **25** | **73** | 逐文件校验 |

每项均从冻结清单读取候选，复算 SHA-256，用 ASE 回读 CASTEP CELL，检查晶格、体积和坐标，再按实际生成模式核对硬约束。表中按独立采样计数，同一份文件的复制、下载和恢复不重复计入。不同采样可能产生相同结构。空间群复核统一使用 spglib、距离容差 0.01 Å、角度容差 5°，版本记录在 JSON 中。

- 可直接查看 [NaCl 固定晶胞](samples/NaCl-rocksalt.cell)、[Si₃O₆ 压力任务](samples/CSP-mp-calypso-60.cell) 和 [2 eV 带隙引导样本](samples/dft_band_gap.cell)。
- 本地交付目录 `dist/workbench-0.1.10` 中的 `structure-samples.zip` 含全部归档结构、生成轨迹和 `samples.json`。按 `suite/case/task_id` 分目录，`001.cell` 对应从 1 开始的样本序号。`SHA256SUMS` 覆盖归档和软件包。无需权重即可读取样本。
- 额外探索时，NaCl 目标空间群 50、Hall 235 的两次尝试中，第一份结构识别为 65，被按 `space_group_mismatch` 拒绝，第二份通过。这个探索用例独立于上表，没有自动补采，不能从上表推断一般成功率。

## 实际模型输入

计算节点使用 Slurm 分配的 NVIDIA GeForce RTX 4090。对照锁定源码和发布文件校验 13 个权重 SHA-256、9 个 MatterGen 配置及 4 套 CrystalFlow 超参数和标准化器。安装助手在隔离目录校验了全部 MatterGen 文件，从原版 CrystalFlow 压缩包解出 20 个文件并验证。计算端还核对 CrystalFlow 加载后的模型张量摘要。

在独立测试环境中使用只读 PyTorch 钩子，观察 MatterGen 的条件标准化器和 CrystalFlow 的条件嵌入输入。下表给出 CLI 基本测试的实测输入，数值列四舍五入。模型使用自身的标准化器。验证过程保留了物理单位下的输入值。

| 模型 | 用户给定的条件 | 模型端观测或硬检查 | CLI 样本 |
|---|---|---|---:|
| `mattergen_base` | 无 | 无性质引导 | 1 |
| `mp_20_base` | 无 | 无性质引导 | 1 |
| `chemical_system` | Li、O | `Li-O`，两份仅含 Li、O 且均含两种元素 | 2 |
| `space_group` | 225 | 225，成品空间群另行检测 | 1 |
| `dft_band_gap` | 2 eV | 0.853843 | 1 |
| `dft_mag_density` | 0.15 μB/Å³ | 9.229359 | 1 |
| `ml_bulk_modulus` | 200 GPa | 1.628492 | 1 |
| `chemical_system_energy_above_hull` | Li、O 和 0.05 eV/atom | `Li-O` 和 0.145535，两份均通过元素集合检查 | 2 |
| `dft_mag_density_hhi_score` | 0.15 μB/Å³ 和 HHI 1000 | 9.229360 和 −1.654430 | 1 |
| `CSP-mp-20` | Na₄Cl₄ | 逐份检查 4 Na 和 4 Cl | 2 |
| `CSP-mp-calypso-60` | Si₃O₆、10 GPa | −0.719258，逐份检查 3 Si 和 6 O | 2 |
| `DNG-mp-20` | 无 | 从 `mp_20` 原子数分布抽样 | 1 |
| `DNG-mp-20-Ef` | −2 eV/atom | −0.765322 | 2 |

工作台按目标匹配模型，联合目标按行传入。另用实际 wheel 通过 `cryox run --executor slurm` 提交三行带隙 YAML，分别收到 1、2、3 eV，标准化为 0.143608、0.853843、1.564078。三个子任务均为 `DONE`，各生成一份。运行 `status` 和 `resume` 前后，三个 `generation.log` 与三个 `prepared.json` 的摘要保持一致。

## 采样、轨迹与晶体学检查

- **MatterGen**。从原生运行日志解析 Hydra 实际使用的 `sampler_partial` 和 `condition_loader_partial`。核对 24 个任务共 25 次采样调用的批量、采样数、1000 个扩散步、引导强度、每步校正次数、位置及晶胞的 SNR 与步长上限。额外带隙任务使用种子 1234、批量 1、引导 1.8、校正 2 次、SNR 0.33 和 0.11、上限 500 和 900.5。轨迹为 3000 帧。校正次数为 0 和 1 的记录各为 1000 和 2000 帧。
- **CrystalFlow**。压力模型读取对应的压力标准化器，使用固定组成。形成能任务在浏览器使用 `guide_factor=1.2`、`alex_mp_20` 和类型退火。额外 CLI 任务使用种子 1234、批量 1、`dataset=alex_20`、`guide_factor=1.3`、坐标/晶格/类型退火、斜率 1.2、偏移 0.25。`step_lr=0.02` 对应 50 步，记录初始帧后共 51 帧。默认 100 步的压力任务有 101 帧。`step_lr` 与 `ode_steps` 同时给定、固定组成时指定类型退火，以及引导因子为 1 时启用无效的类型退火均被拒绝。
- **尾批**。`mattergen_base` 和 `DNG-mp-20` 各请求 3 个、批量 2，均收到 3 个有效端点。MatterGen 原生批量依次为 2、1。CrystalFlow 使用 `perov_5`，三份均为 5 个原子。`mp_20`、`alex_20`、`alex_mp_20` 和 `perov_5` 均有实际采样记录。
- **轨迹文件**。14 份 EXTXYZ，共 10,758 帧，逐帧使用 ASE 解析。从压缩包重新读取所有结构和轨迹，逐个核验文件摘要、帧数及晶格与坐标的有限性。关闭记录的任务没有额外的生成轨迹。真实浏览器对带隙和压力任务执行下载并按字节比对，分发包重复验证。弛豫轨迹和历史结果浏览另行回归。
- **PyXtal**。与 spglib 2.6.0 比对 230 个空间群的全部 530 个 Hall 设置的对称操作，把 3,467 条 Wyckoff 代表坐标表达式逐一代回位点校验。此项遍历验证设置和坐标映射。实际结构构造覆盖下表代表情形。

| PyXtal CLI 情形 | 实测空间群 | 数量 | 确认内容 |
|---|---:|---:|---|
| NaCl 随机晶格 | 225 | 3 | 组成、空间群和恢复 |
| NaCl 完整位点、部分位点、原胞计量 | 225 | 2 + 2 + 2 | 4a/4b、剩余位点分配和计量换算 |
| NaCl 固定晶格 | 225 | 2 | Hall 523，5.64 Å 立方胞，体积 179.406144 Å³，Na–Cl 最近距离 2.82 Å，满足设定下限 2.4 Å |
| Si 金刚石 | 227 | 2 | 每个常规胞 8 个 Si |
| Mg 六方 | 194 | 2 | Hall 488，每胞 2 个原子 |
| Bi 菱方 | 166 | 2 | Hall 459，菱方轴，`2c` 及指定代表坐标，每胞 2 个原子 |
| NaCl 单斜、正交 | 3、68 | 2 + 2 | Hall 4 的独特轴与固定晶格，Hall 324 的原点选择和不对称单元采样 |

## 自动化与回归

各行按独立命令报告，复跑和重叠用例不累加。覆盖率由 pytest-cov 测量。测试环境沿用项目虚拟环境、工作台现有的固定版本依赖、Chromium 和中日韩字体。未更改用户安装的模型、环境或实验记录。

| 检查 | 结果 | 说明 |
|---|---|---|
| 核心完整测试 | 959 通过、35 按开关跳过、0 失败，84% | 开启 SSH 和 CPU 原生后端。35 个 GPU 用例由下列两个专用作业覆盖 |
| CPU 与 SSH 单独复核 | CPU 20 通过、SSH 2 通过 | 真实 PyXtal、AIRSS/buildcell、AP/ASE、TCSP 归档、真实 TCSP 模型与模拟 AP 流程、本机 OpenSSH |
| GPU 651649 | 31 通过、0 失败 | 15 组采样及恢复、15 组工作台和 CLI 等价性、全部 13 模型注册预览、保存与解析 |
| GPU 651723 | 19 通过、16 未选、0 失败 | 两组非默认采样和全套 17 组等价性。另将更新后的日志断言用于已生成的原生记录 |
| 客户端 | 165 通过、1 跳过、0 失败，91% | 唯一跳过项依赖 Windows Win32/GDI |
| 前端 | 39 单元测试通过，类型检查和构建通过 | 含字段、批量导入、互斥、目标配对与安装命令 |
| 常规浏览器 651712 | 72 通过、20 按环境跳过、0 失败 | 覆盖中英文、两种主题、窄屏、预览提交、模板草稿、旧 Agent、Slurm、10 万条记录 |
| 专用浏览器 | 14 + 5 + 1 通过 | 覆盖上述 20 项。651657 逐模型查看三维结构，另测 5 项历史实验及 651690 的真实 Si 搜索 |
| 额外浏览器回归 | 1 + 5 + 3 通过 | 651704 实际自动校准，Linux 分发包的 5 项表单/离线界面和 651719 的 3 项真实端到端检查 |
| 分发包 | Linux 启动、升级回退与三平台文件校验通过 | 0.1.9 与 0.1.10 往返保留模板和 5 个实验。Windows 浏览器版与桌面版只验证构建、清单与摘要，未在 Windows 原生环境启动 |

等价性检查使用同一份输入，比较 `generator`、`tasks`、`generator_config`、`generator_assets` 和 `num_structures`。PyXtal 对照覆盖固定晶格、位点和元素对。真实浏览器还逐项比对预检与提交的表单，检查结果页的目标摘要、可下载文件和三维结构。独立的 GPU 采样可能返回不同的结构。


## 代码与接口复核

| 范围 | 实际复核内容 |
|---|---|
| `src/cryoxplorer/generation/` | `models.py`、`parameters.py`、`registry.py`、`deep_resources.py`、`mattergen.py`、`crystalflow.py`、`pyxtal.py`、`crystal_controls.py`、`runtime.py`、`frozen.py`。模型识别、资产哈希、条件类型、晶体学、外部结果和冻结恢复 |
| 运行和 Agent | `identity.py`、`workflow/request.py`、`agent/{generators,planning,registrations,diagnostics,resources,service}.py`。模型注册、`generators`、`generator_targets`、`pyxtal_symmetry`、预检、提交、独立任务计数和固定组成 |
| 外部适配器 | `external/generators/cryox_mattergen.py`、`cryox_crystalflow.py`、`cryox_cells.py` 和版本声明。核对原生采样器输入、张量和标准化器、批量、文件命名、CELL 导出 |
| 客户端 | `client/src/cryox_client/{api/__init__,api/models,workbench,installation}.py`。结构参数传输、版本协商、`GET /environments/{id}/pyxtal-symmetry`、预检与提交、安装命令、下载接口 |
| 前端 | `api/types.ts`、`stores/setup.ts`、`views/{NewExperiment,Templates,ExperimentDetail}.vue`、`components/{MethodMenu,GeneratorParameters,ParameterGroups,CrystalFields,PropertyTasks,TargetSummary,ApplyTemplate,ExperimentFiles}.vue` 和 `methods.ts`、`parameterText.ts`、`targets.ts`。方法选择、草稿回填、旧配置、联合输入、单位、互斥、压力和结果状态 |
| 环境与打包 | `EnvironmentChecks.vue`、`InstallAssistant.vue`、`InstallationWalkthrough.vue`、`RegistrationDialog.vue`、`installation.ts`、`installGuide.ts`、`setupGuides.ts`、相关样式、三个 Python 版本声明、前端包版本和锁文件、`scripts/bundle_workbench.py`。打包后验证图片、双语说明、YAML 与 CSV 存在且相对链接可用 |
| 测试与资料 | `tests/unit/test_{crystal_controls,model_targets,deep_generators,environment_setup}.py`、`tests/integration/{test_model_generation,model_observer,test_pyxtal_workflow}.py`、`client/tests/test_{api,desktop_bundle}.py`、`frontend/tests/{generation,setup,generators-real}.spec.ts` 和 `{methods,targets}.test.ts`。同步核对 `examples/generators/`、用户指南、安装、维护、接口约定和更新记录 |

## 静态检查、已有问题及复测

- **高严重性**。本次检查未发现高严重性 Bandit 问题。CI 范围及本次变更的生产文件在 `-ll` 阈值下通过。3 份客户端锁文件的 `pip-audit` 和 `npm audit` 均未报告已知漏洞。没有更换依赖版本。
- **中严重性**。将 Bandit 扩展至整个 `generation` 后有一项既有 B615，位于 `src/cryoxplorer/generation/tcsp/bertos.py:35`。检查该调用发现它传入本地目录并使用 `local_files_only=True`，未改动 TCSP 加载逻辑。
- **格式、兼容性及工具**。Ruff lint 通过，34 个相关 Python 文件的格式通过。全仓格式检查报告 213 个文件通过，已有的 `tests/user/cryox_user_scenarios.ipynb` 第 3、5 个单元需格式化，与开始工作时内容一致。Pyright 为 0 错误、0 警告。`git diff --check` 和暂存区检查通过。未找到 `sonar-scanner`，没有 SonarQube 结果。
- **警告**。核心套件报告 CIF 坐标舍入和 TCSP 负例的元素替换警告。客户端报告 Starlette 测试客户端的 httpx 弃用提示。前端构建报告现有 3Dmol 的 eval 和大文件提示。
- **复测过程**。初始虚拟环境缺少 FastAPI，加载项目已有的固定版本客户端依赖后，基线 132 项通过。隐藏的 NFS 临时目录曾触发存储和文件布局测试失败，改用本地 `/tmp` 后完整回归通过。发生资源变化、信号中断及构建期间懒加载失败的运行均重新执行。真实浏览器首轮 12 项通过、2 项在切换模型后定位控件失败，调整测试定位后 14 项通过。另修复了表单编辑导致 Hall 表重复加载及提示重复的问题。旧的失败与中断运行没有计入通过数。

## 复核命令

以下为在仓库根目录使用的命令。运行前激活项目虚拟环境。私有路径用环境变量表示，模型环境、数据及 GPU 资源需事先就绪。

```bash
source ~/.Structure-search/bin/activate
export PYTHONPATH="$PWD/src:$PWD/client/src:$PWD/.local-build/py:$PWD"
export PLAYWRIGHT_BROWSERS_PATH="$PWD/.local-build/browsers"
export FONTCONFIG_FILE="$PWD/.local-build/fonts.conf"
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=2 MKL_NUM_THREADS=1

TMPDIR=/tmp CUDA_VISIBLE_DEVICES="" CRYOX_PRIVATE_SSH=1 \
  CRYOX_RUN_PYXTAL_INTEGRATION=1 CRYOX_RUN_AP_INTEGRATION=1 \
  CRYOX_RUN_TCSP_EXPORT_INTEGRATION=1 CRYOX_RUN_TCSP_WORKFLOW_INTEGRATION=1 \
  python -m pytest tests/unit tests/integration -q --tb=short --cov=cryoxplorer --cov-report=term-missing -rs
python -m pytest client/tests -q --tb=short --cov=cryox_client --cov-report=term-missing -rs

tools=(scripts/{benchmark_workbench,benchmark_automatic,benchmark_automatic_index,benchmark_airsspy_variants,verify_automatic_report,bundle_workbench,client_entry,prepare_torchsim_ap,verify_workbench}.py)
files=(src tests client/src client/tests desktop "${tools[@]}" external/generators/*.py)
ruff check "${files[@]}"
ruff format --check "${files[@]}"
pyright src client/src desktop "${tools[@]}"
bandit -r src/cryoxplorer/{agent,optimization} client/src desktop "${tools[@]}" -ll
bandit -r src/cryoxplorer/{agent,optimization,generation} client/src desktop "${tools[@]}" external/generators/*.py -ll
for lock in client/locks/*.txt; do pip-audit --disable-pip --no-deps -r "$lock"; done
git diff --check
git diff --cached --check

npm --prefix frontend run check
npm --prefix frontend run build
npm --prefix frontend test
npm --prefix frontend audit --audit-level=high
CRYOX_STORAGE_GUI=1 CRYOX_UI_SCALE=1 npm --prefix frontend run e2e -- --reporter=list
```

GPU 用例在 Slurm 分配内运行。`CRYOX_TEST_MODELS` 指向各 MatterGen 权重目录和 `ckpt-v1.0.0` 的父目录。`CRYOX_TEST_ENVS` 下分别准备 `mattergen` 和 `crystalflow` 两个环境及各自的 `inventory.json`。默认源码目录为 `~/packages`，可通过 `CRYOX_TEST_SOURCES` 指定。真实输入观测仅在一次性测试环境启用，将 `tests/integration/model_observer.py` 放入两个独立环境的 `site-packages`，通过临时 `.pth` 导入，并设置 `CRYOX_OBSERVE_TARGETS=1`。生产适配器不依赖这个钩子。

```bash
python -m pytest tests/integration/test_model_generation.py -s -vv --tb=short \
  -k 'native_generation or equivalence or register'
python -m pytest tests/integration/test_model_generation.py -s -vv --tb=short -k 'custom or equivalence'
CRYOX_REAL_GENERATORS=1 npm --prefix frontend run e2e -- generators-real.spec.ts --reporter=list
CRYOX_REAL_GUI=1 npm --prefix frontend run e2e -- real.spec.ts --reporter=list
CRYOX_UI_SCALE=1 npm --prefix frontend run e2e -- history.spec.ts scale.spec.ts --reporter=list
```

真实浏览器测试通过 `CRYOX_AGENT_CONFIG` 指定独立工作区，逐模型测试使用所有 13 项任务配置。历史实验与自动校准使用对应的测试数据目录及模型环境变量。打包时使用 `python -m pip wheel --no-deps --no-index --no-build-isolation` 构建本地 wheel，分别调用 `scripts/bundle_workbench.py` 的 `linux`、`windows`、`windows-desktop` 目标。Linux 用 `python scripts/verify_workbench.py <新版目录> --previous <旧版目录>` 回归，另设置 `CRYOX_WORKBENCH_EXECUTABLE` 和 `CRYOX_PROGRAM` 运行真实客户端测试。

在本地交付目录执行 `sha256sum --check SHA256SUMS` 后，可用下列命令核对每个样本及轨迹摘要。

```bash
python - <<'PY'
import hashlib
import json
from zipfile import ZipFile

with ZipFile("structure-samples.zip") as archive:
    data = json.loads(archive.read("samples.json"))
    for run in data["runs"]:
        folder = "/".join((run["suite"], run["case"], run["task_id"]))
        for row in run["cells"]:
            path = f"{folder}/{row['sample']:03d}.cell"
            assert hashlib.sha256(archive.read(path)).hexdigest() == row["cell_sha256"]
        for row in run.get("trajectories", []):
            path = f"{folder}/{row['file']}"
            assert hashlib.sha256(archive.read(path)).hexdigest() == row["sha256"]
    print(sum(data["counts"].values()), "verified cells")
PY
```

