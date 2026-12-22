# MATCSG CLI 参数参考

[English](cli-parameters.md) · **简体中文** · [离线双语版（HTML）](cli-parameters.html)

MATCSG 1.0.0

<a id="contents"></a>

[快速开始](#overview) · [结构生成](#run) · [弛豫与运行](#execution) · [结果分析](#analysis)

<a id="overview"></a>

## 快速开始

[English](cli-parameters.md#overview) · [目录](#contents)

在 Linux 计算端激活 Core 环境，使用 `matcsg 子命令 [选项]`。请从源码仓库根目录执行示例，以便找到配套文件。

```bash
matcsg --version
matcsg --help
matcsg run --help
```

<a id="example"></a>

### 生成并匹配 NaCl

在允许直接使用 CPU 的 Linux 计算端安装好 Core 和 PyXtal 1.1.5 后，从仓库根目录执行。命令会新建一个临时目录并打印路径。

```bash
DEMO=$(mktemp -d)
echo "$DEMO"
matcsg run --generator pyxtal --formula NaCl \
  --generator-config examples/generators/pyxtal-rocksalt.yaml \
  --num-structures 1 --workers 1 \
  --run-dir "$DEMO/run" --output-dir "$DEMO/structures" --dry-run
matcsg resume "$DEMO/run" --workers 1 --no-progress
matcsg status "$DEMO/run" --json
matcsg match --run "$DEMO/run" --stage generation \
  --csv examples/01-prepare-inputs/references.csv --output "$DEMO/matches.csv"
cat "$DEMO/formula_summary.csv"
```

`run --dry-run` 先保存配置，`resume` 生成 1 个候选，`match` 将初始结构与[参考 CIF](../examples/01-prepare-inputs/NaCl.cif) 比较。[PyXtal 输入](../examples/generators/pyxtal-rocksalt.yaml)指定了边长 5.64 Å 的立方晶胞、空间群 225、Na 占 4a、Cl 占 4b。

> 状态 JSON 中应有 `tasks[0].statuses.GENERATED = 1`，汇总 CSV 中应有 `match_count = 1`。只生成时 `converged = 0` 正常。若要在工作台保留此运行，请在已登记的工作区内创建 `DEMO`。

<a id="commands"></a>

### 命令速查

| 目标 | 命令 | 用途 |
| --- | --- | --- |
| 创建或执行 | [`matcsg run`](#run) | 生成、弛豫或重放一组结构。 |
| 查看进度 | [`matcsg status`](#resume) · [`matcsg resume`](#resume) | 查看状态，或按已保存的输入继续计算。 |
| 调整资源 | [`matcsg calibration`](#calibration) | 查看或取消自动调度试算。 |
| 分析结果 | [`matcsg select`](#analysis) · [`matcsg match`](#match) | 按焓排序，或把候选与参考晶体匹配。 |
| 准备数据 | [`matcsg dataset build`](#data) · [`matcsg getref`](#getref) · [`matcsg benchmark`](#benchmark) | 构建数据集、补齐参考结构或抽取基准样本。 |
| 检查计算端 | [`matcsg agent --check`](#agent) | 显示计算端 Agent 提供的功能。 |

命令行开关无需另填值。YAML 布尔值写 `true` 或 `false`。

| 参数 | 类型 | 默认值 | 说明 |
| --- | --- | --- | --- |
| `--help` | 开关 | 关闭 | 显示帮助并退出。短选项为 `-h`，例如 `matcsg match -h`。 |
| `--version` | 开关 | 关闭 | 打印计算端版本并退出。顶层命令为 `matcsg --version`。 |

<a id="workbench"></a>

<details>
<summary>前后端默认值对照</summary>

CLI 和工作台共用计算核心。复现实验时，请显式对齐输入、请求数、模型文件和弛豫设置。两端有些默认值不同。

| 工作台 | CLI 对应项 | 核对要点 |
| --- | --- | --- |
| 研究体系 | `--formula` / `--csv` | `run --csv` 读取化学式表。性质目标表需转成[任务 YAML](#tasks)。 |
| 模型配置 | `model_dir` | 工作台按生成器扫描权重根目录。CLI 的 YAML 要写到具体模型目录，例如 `~/packages/mattergen/checkpoints/dft_band_gap`。 |
| 请求样本数 | `--num-structures` | 全新表单每个体系或任务预填 10。CLI 中 AIRSS、PyXtal、MatterGen 和 CrystalFlow 默认 1，TCSP 和候选重放默认使用全部可用候选。 |
| PyXtal 化学式单元数 | `formula_units` | 新表单为 4，CLI 省略时为 1。NaCl 示例需写 `formula_units: 4`。 |
| 结构弛豫 | `--backend` | 有可用的已登记模型时，全新表单默认开启弛豫。只生成时在工作台关闭弛豫，CLI 省略后端和弛豫参数。 |
| 检查参数 | `run --dry-run` | 普通 CLI 预演保存运行记录。工作台预检和 `--auto-optimize --dry-run` 只显示计划。 |
| 低焓筛选 | `select --top-n N` | 收敛数不足 N 时，工作台显示已有结果，`select` 会报错。 |
| 登记已有运行 | `realpath RUN` | 工作台只读登记[控制目录](#resume)后，可查看三维结构并导出 ZIP。 |

> 即便科学参数相同，独立随机采样也可能产生不同结构。比较结果前，请核对保存的任务条件和模型标识。

</details>

<a id="agent"></a>

<details>
<summary>环境检查 · matcsg agent</summary>

工作台通常会自动启动 Agent。在终端用 `--check` 查看当前环境，分享输出前请移除私人路径。此检查不能验证 GPU 实际执行或模型推理。

```bash
matcsg agent --check
```

| 参数 | 类型 | 默认值 | 说明 |
| --- | --- | --- | --- |
| `--check` | 开关 | 关闭 | 打印环境信息后退出。省略时 Agent 通过标准输入输出为工作台提供服务。 |
| `--config` | 文件 | 自动 | 本地可信 JSON 配置。省略时，先看 `MATCSG_AGENT_CONFIG`，默认路径为 `~/.config/matcsg/agent.json`。 |

</details>

<a id="run"></a>

## 结构生成

[English](cli-parameters.md#run) · [目录](#contents)

用 `matcsg run` 生成、弛豫或重放结构。以下三种输入方式任选一种。

```text
matcsg run (--formula FORMULA | --csv FILE | --task-config FILE) [OPTIONS]
```

<a id="generators"></a>

### 生成器与计数规则

`--num-structures` 分别作用于每个体系或任务。3 个带隙目标各设 `--num-structures 2`，共请求 6 个样本。失败或被拒绝的结构可能减少可用候选数。

| 生成器 | 输入 | 默认值 | 方法与计数 |
| --- | --- | --- | --- |
| [AIRSS](#airss) | `--formula` / `--csv` | `1` | 随机搜索。最多尝试次数，含失败。 |
| [PyXtal](#pyxtal) | `--formula` / `--csv` | `1` | 按空间群与位点生成。每种化学式请求的结构数。 |
| [TCSP](#tcsp) | `--formula` / `--csv` | 全部 | 检索原型，替换元素后最多保留指定数量的候选。 |
| [MatterGen](#mattergen) | `--task-config` | `1` | 扩散生成。每行条件请求的样本数。 |
| [CrystalFlow](#crystalflow) | `--task-config` | `1` | 流模型生成。每个任务请求的样本数。CSP 保留完整晶胞计量。 |
| [重放](#relax) | `--input-candidates` | 全部 | 复用已保存的结构。每种化学式最多读取的候选数。 |

输入多个化学式可参考[化学式 CSV](../examples/01-prepare-inputs/formulas.csv)。工作台的性质 CSV 列结构不同，命令行用[任务 YAML](#tasks) 表达这些目标。

<a id="common"></a>

### 通用参数

需要优化结构时指定[弛豫后端](#relax)，只生成候选时省略 `--backend`。示例中的 [`--dry-run`](#slurm) 用于预演，不会启动计算。

| 参数 | 类型 | 默认值 | 说明 |
| --- | --- | --- | --- |
| `--formula` | 化学式 | 三选一 | 可重复指定，在一次运行中处理多个体系，如 `--formula Si --formula NaCl`。 |
| `--csv` | 文件 | 三选一 | UTF-8 CSV，含 `formula` 列。每份文件创建独立运行。本机依次执行，Slurm 并发数可能叠加。 |
| `--task-config` | 文件 | 三选一 | [任务 YAML](#tasks) 指定生成器、配置文件和条件。不要同时传入下列生成器、种子或重放选项。 |
| `--generator` | 枚举 | `airss` | 可选 `airss`、`pyxtal`、`tcsp`、`mattergen`、`crystalflow`。显式任务在任务文件中指定。 |
| `--generator-config` | 文件 | 内置 | 算法 YAML。AIRSS 与 TCSP 有内置配置，PyXtal 和深度模型需要提供文件。 |
| `--seed-cell` | 文件 | 模板决定 | AIRSS 的 UTF-8 种子模板，优先于生成器 YAML 中的 `seed_cell`。 |
| `--topn` | 整数 | `10` | 仅 TCSP。初筛的原型化学式数，正整数。见 [TCSP](#tcsp)。 |
| `--input-candidates` | 目录 | 无 | 重放含 `化学式/generation/*.cell` 的候选库。需提供化学式输入和 `--backend`，省略 `--generator-config` 和 `--topn`。 |
| `--generate-only` | 开关 | 只生成 | 明确要求只生成初始结构，与 `--backend` 互斥。 |
| `--num-structures` | 整数 | 按方法 | 每体系或每任务的正整数，见[计数规则](#generators)。重放时省略则处理全部候选。 |
| `--run-dir` | 目录 | `ROOT/runs/ID` | 控制目录，保存 `run.json`、任务状态、日志和生成轨迹。新运行使用新目录。 |
| `--output-dir` | 目录 | `ROOT/outputs/ID` | 保存结构文件。指定多份 CSV 时，两个目录参数都作为父目录，程序为每次运行追加独立 ID。 |

> 使用 `--task-config` 时，省略 `--formula`、`--csv`、`--generator`、`--generator-config`、`--seed-cell`、`--topn` 和 `--input-candidates`。仍可指定样本数、弛豫后端和执行资源。

`ID` 表示运行编号。`ROOT` 取任务 YAML 或 CSV 所在目录。直接指定化学式和 AIRSS 种子时取种子文件目录。其他情况取启动目录。命令行传入的相对路径以启动目录为准。

<a id="tasks"></a>

<details>
<summary>任务 YAML 通用格式</summary>

任务文件每行一个目标，生成器文件指定共用的权重与采样参数。下面从[三组带隙目标](../examples/generators/mattergen/band-gaps.yaml)取一行，引用同目录下的 [dft_band_gap.yaml](../examples/generators/mattergen/dft_band_gap.yaml)。

```yaml
version: 1
generator: mattergen
generator_config: dft_band_gap.yaml
tasks:
  - task_id: gap-02
    generation_mode: property
    conditions: {dft_band_gap: 2.0}
```

| 参数 | 类型 | 默认值 | 说明 |
| --- | --- | --- | --- |
| `version` | 整数 | 必填 | 填写整数 `1`。 |
| `generator` | 字符串 | 必填 | 每个文件只选一个生成器，填写[命令行名称](#run)的小写形式。 |
| `generator_config` | 文件 | 内置 | 相对任务文件的配置路径。PyXtal 和两种深度生成器需要配置文件。 |
| `generator_options` | 映射 | `{}` | TCSP 可填 `{topn: 1}`，其他生成器省略。 |
| `tasks` | 列表 | 必填 | 非空列表，每项只填下面三个字段。 |
| `task_id` | 字符串 | 必填 | 唯一编号，1–128 个字符。以英文字母或数字开头，之后还可用点、短横线、下划线和圆括号。 |
| `generation_mode` | 枚举 | 必填 | 按生成器及模型支持情况选择 `formula`、`unconditional`、`chemical_system` 或 `property`。 |
| `conditions` | 映射 | 必填 | 须与模型要求的字段完全一致。联合目标写在同一个映射内，无条件生成写 `{}`。 |

任务编号须避开保留名 `inputs`、`submissions`、`run.json`、`local-execution.json` 和 `worker.sbatch`。资源路径相对生成器文件解析，可用 `~/` 表示主目录。YAML 不展开 `$HOME` 等 Shell 变量。

</details>

<a id="airss"></a>

### AIRSS

[English](cli-parameters.md#airss) · [目录](#contents)

使用 `ap` 和 `buildcell`，按[种子模板](../examples/01-prepare-inputs/si.cell)随机搜索 Si 结构。

```bash
matcsg run --generator airss --formula Si \
  --seed-cell examples/01-prepare-inputs/si.cell \
  --num-structures 1 --workers 1 --dry-run
```

<a id="airss-parameters"></a>

#### 参数

| 参数 | 类型 | 默认值 | 说明 |
| --- | --- | --- | --- |
| `#NFORM` | 整数或范围 | `1-4` | 每个晶胞的化学式单元数。可填正整数或范围。 |
| `#SYMMOPS` | 整数或范围 | `1-4` | 对称操作数，1–48。工作台中与 `#SYMMNO` 二选一。 |
| `#VARVOL` | 浮点数 | 省略 | 正的参考体积（Å³）。手动指定后优先于自动估算。 |
| `#MINSEP` | 数值或范围 | 省略 | 正的最小距离或范围（Å）。先给默认值再覆盖元素对，如 `#MINSEP=1.5 Na-Cl=2.4`。 |
| `#SLACK` | 浮点数 | `0.25` | 固定放宽最小间距的比例，范围 [0, 1)。25% 写成 `0.25`。 |
| `#COMPACT` | 开关 | 开启 | 约化晶胞。单独写这条指令，无需赋值。 |

<a id="airss-more"></a>

<details>
<summary>更多晶胞与对称性控制</summary>

| 参数 | 类型 | 默认值 | 说明 |
| --- | --- | --- | --- |
| `#SYMMNO` | 列表 | 省略 | 空间群号 1–230，支持列表和范围，如 `#SYMMNO=62,139,221-230`。 |
| `#SYSTEM` | 枚举 | 省略 | 晶系。可选 `Tric`、`Mono`、`Orth`、`Tetra`、`Rhom`、`Hexa` 或 `Cubi`。 |
| `#PACKING` | 浮点数 | 省略 | 填充率，范围 (0, 1]。值越大，估算体积越小。 |
| `#AUTOSLACK` | 浮点数 | 省略 | 逐步放宽间距的起始比例，范围 [0, 1)。启用时删除 `#SLACK`。 |
| `#CONS` | 浮点数 | 省略 | 限制晶胞边长差异，范围 [0, 1]。 |
| `#ACONS` | 浮点数 | 省略 | 限制晶胞扁平程度，范围 [0, 1)。 |
| `#BREAKAMP` | 浮点数 | 省略 | 破坏对称性的随机位移幅度（Å），非负。 |

</details>

AIRSS 需要 `ap` 和 `buildcell`。`--seed-cell` 优先于 YAML 的 `seed_cell`。在[种子模板](../examples/01-prepare-inputs/si.cell)中每行写一条指令，计算端按输入写入 `#FORMULA`。

下表默认值来自[内置种子](../src/matcsg/config/ref_seed.cell)。“省略”表示模板未写该项，由生成器处理。Si 示例采用 `NFORM=1`、`SYMMOPS=1`、`VARVOL=20` 和 `MINSEP=1.5`。

> AIRSS 生成和弛豫一起执行时共用弛豫资源，省略生成器的 `runtime` 块。

[← 返回通用生成参数](#run)

<a id="pyxtal"></a>

### PyXtal

[English](cli-parameters.md#pyxtal) · [目录](#contents)

按空间群和 Wyckoff 位点构造三维无机晶体。以下命令预演[岩盐型 NaCl](../examples/generators/pyxtal-rocksalt.yaml) 的生成。

```bash
matcsg run --generator pyxtal --formula NaCl \
  --generator-config examples/generators/pyxtal-rocksalt.yaml --dry-run
```

<a id="pyxtal-parameters"></a>

#### 参数

| 参数 | 类型 | 默认值 | 说明 |
| --- | --- | --- | --- |
| `space_group` | 整数 | 必填 | 空间群号 1–230，生成后要求初始空间群精确匹配。检测到更高对称性也会拒绝。 |
| `seed` | 整数 | 必填 | 随机种子 0–4294967295，示例为 `2718`。 |
| `formula_units` | 整数 | `1` | 化学式单元数，正整数。NaCl 取 4 时有 4 个 Na 和 4 个 Cl。 |
| `max_count` | 整数 | `10` | 每个候选的构造尝试上限，正整数。 |
| `factor` | 浮点数 | `1.1` | 随机晶胞的初始体积缩放系数，正数。指定 `lattice` 时必须删除此项。 |

<a id="pyxtal-more"></a>

<details>
<summary>Hall 设置、晶格、位点与距离</summary>

| 参数 | 类型 | 默认值 | 说明 |
| --- | --- | --- | --- |
| `conventional` | 布尔值 | `true` | 按常规胞计量。设为 `false` 时按原胞计量输入，由计算端换算。 |
| `hall_number` | 整数 | 自动 | Hall 设置 1–530，须属于所选空间群。例如空间群 225 选 523。 |
| `use_asu` | 布尔值 | `false` | 在不对称单元内采样。 |
| `t_factor` | 浮点数 | `1.0` | 默认原子对距离容差的缩放系数，正数。 |
| `symprec` | 浮点数 | `0.01` | 对称性识别的距离容差（Å），正数。 |
| `angle_tolerance` | 浮点数 | `5` | 对称性识别的角度容差（°），范围 (0, 180]。 |
| `lattice` | 映射 | 自动 | 填写三条边长（Å）和三个夹角（°）。`a,b,c` 为正数，`alpha,beta,gamma` 在 (0, 180) 内。体积须为正，晶格须符合所选 Hall 设置。 |
| `sites` | 映射 | 自动 | 各元素下列出 `wyckoff` 位点和可选的三个分数坐标 `coords`。允许部分指定，剩余原子须能分配到可用位点。 |
| `element_pairs` | 列表 | 内置 | 每项含 `elements` 和正的 `distance`（Å）。只覆盖指定元素对，其余仍按 `t_factor` 计算。 |

</details>

<a id="pyxtal-config"></a>

<details>
<summary>YAML 配置示例</summary>

用 `--generator-config` 指定配置文件。下面是 [NaCl 示例](#example)所用的 [pyxtal-rocksalt.yaml](../examples/generators/pyxtal-rocksalt.yaml) 的等价简写。

```yaml
space_group: 225
hall_number: 523
formula_units: 4
seed: 2718
lattice: {a: 5.64, b: 5.64, c: 5.64, alpha: 90, beta: 90, gamma: 90}
sites:
  Na: [{wyckoff: 4a, coords: [0, 0, 0]}]
  Cl: [{wyckoff: 4b}]
element_pairs:
  - {elements: [Na, Cl], distance: 2.4}
```

</details>

[← 返回通用生成参数](#run)

<a id="tcsp"></a>

### TCSP

[English](cli-parameters.md#tcsp) · [目录](#contents)

在已有晶体原型上替换元素，生成 SrTiO₃。运行前先[配置 tcsp.yaml](#tcsp-files)。

```bash
matcsg run --generator tcsp --formula SrTiO3 \
  --generator-config tcsp.yaml --topn 1 --num-structures 1 --dry-run
```

<a id="tcsp-parameters"></a>

#### 参数

| 参数 | 类型 | 默认值 | 说明 |
| --- | --- | --- | --- |
| `--topn` | 整数 | `10` | 初筛的原型化学式数，正整数。 |
| `--num-structures` | 整数 | 全部 | 替换后保留的候选数上限。 |
| `database` | 文件 | `data/data.csv` | 原型数据库索引。 |
| `target_space_group` | 整数 | 不限 | 按空间群 1–230 筛选生成的结构。 |

<a id="tcsp-files"></a>

<details>
<summary>资源路径、氧化态与元数据</summary>

将[资源模板](../examples/01-prepare-inputs/tcsp.yaml)复制为 `tcsp.yaml`。预演前把 `resource_root` 改为实际安装目录。其他相对资源路径以此目录为起点。

| 参数 | 类型 | 默认值 | 说明 |
| --- | --- | --- | --- |
| `resource_root` | 目录 | 必填 | 自定义 YAML 必填。内置配置为 `~/packages/TCSP`。相对路径以 YAML 所在目录为准。 |
| `template_dir` | 目录 | `data/mixed_data4` | 原型 CIF 文件目录。 |
| `embeddings` | 文件 | `data/matscholar-embedding.json` | 元素嵌入文件。 |
| `model_dir` | 目录 | `BERTOS/trained_models/ICSD_CN` | BERTOS 氧化态模型。 |
| `tokenizer_dir` | 目录 | `BERTOS/tokenizer` | 分词器与词表。 |
| `allow_oxidation_fallback` | 布尔值 | `true` | 无匹配时允许放宽氧化态约束。 |
| `save_metadata` | 布尔值 | `false` | 保留原型来源与元素替换记录。 |

</details>

> `--topn` 控制初筛的原型化学式数，`--num-structures` 限制保留的候选数，`select --top-n` 筛选弛豫后的低焓结构。用任务文件时把 `topn` 写进 `generator_options`，不要写进资源 YAML。

[← 返回通用生成参数](#run)

<a id="mattergen"></a>

### MatterGen

[English](cli-parameters.md#mattergen) · [目录](#contents)

使用扩散模型生成晶体结构。以下命令预演 [1、2、3 eV 三组带隙目标](../examples/generators/mattergen/band-gaps.yaml)。

```bash
matcsg run --task-config examples/generators/mattergen/band-gaps.yaml --dry-run
```

<a id="mattergen-parameters"></a>

#### 采样参数

| 参数 | 类型 | 默认值 | 说明 |
| --- | --- | --- | --- |
| `seed` | 整数 | `2718` | 随机种子，范围 0–4294967295。 |
| `sampling_batch_size` | 整数 | `2` | 采样批量，正整数。按默认值请求 3 个样本时分为 2 + 1。 |
| `diffusion_guidance_factor` | 浮点数 | `2.0` | 条件引导强度，正数。无条件生成时省略。 |
| `record_trajectories` | 布尔值 | `false` | 将生成轨迹保存到  `RUN/任务编号/generation-trajectories/*.extxyz`，会增加内存和磁盘消耗。 |

<a id="mattergen-more"></a>

<details>
<summary>更多采样参数</summary>

| 参数 | 类型 | 默认值 | 说明 |
| --- | --- | --- | --- |
| `n_steps_corrector` | 整数 | `1` | 每个扩散步的校正次数，非负整数。设为 0 时关闭校正，以下四项不再生效。 |
| `position_snr` | 浮点数 | `0.4` | 原子位置校正的信噪比，正数。 |
| `cell_snr` | 浮点数 | `0.2` | 晶胞校正的信噪比，正数。 |
| `position_max_step_size` | 浮点数 | `1000000` | 原子位置校正步长的正上限，按采样器原生尺度填写。 |
| `cell_max_step_size` | 浮点数 | `1000000` | 晶胞校正步长的正上限，按采样器原生尺度填写。 |

> 最后一个不满批次使用 `(seed + 1) mod 2³²`。总请求数小于一个批量时也适用。记录实验时应同时保存请求数、批量和种子。

</details>

<a id="models"></a>

#### 模型与目标

| 模型 | 目标 | 单位 | 示例 |
| --- | --- | --- | --- |
| [`mattergen_base`](../examples/generators/mattergen/mattergen_base-tasks.yaml) | 无条件生成 | — | [任务](../examples/generators/mattergen/mattergen_base-tasks.yaml) · [配置](../examples/generators/mattergen/mattergen_base.yaml) |
| [`mp_20_base`](../examples/generators/mattergen/mp_20_base-tasks.yaml) | MP-20 无条件生成 | — | [任务](../examples/generators/mattergen/mp_20_base-tasks.yaml) · [配置](../examples/generators/mattergen/mp_20_base.yaml) |
| [`chemical_system`](../examples/generators/mattergen/chemical_system-tasks.yaml) | 元素集合一致，比例可变 | — | [任务](../examples/generators/mattergen/chemical_system-tasks.yaml) · [配置](../examples/generators/mattergen/chemical_system.yaml) |
| [`space_group`](../examples/generators/mattergen/space_group-tasks.yaml) | 目标对称性 | — | [任务](../examples/generators/mattergen/space_group-tasks.yaml) · [配置](../examples/generators/mattergen/space_group.yaml) |
| [`dft_band_gap`](../examples/generators/mattergen/dft_band_gap-tasks.yaml) | 带隙 | eV | [任务](../examples/generators/mattergen/dft_band_gap-tasks.yaml) · [配置](../examples/generators/mattergen/dft_band_gap.yaml) |
| [`dft_mag_density`](../examples/generators/mattergen/dft_mag_density-tasks.yaml) | 磁矩密度 | μB/Å³ | [任务](../examples/generators/mattergen/dft_mag_density-tasks.yaml) · [配置](../examples/generators/mattergen/dft_mag_density.yaml) |
| [`ml_bulk_modulus`](../examples/generators/mattergen/ml_bulk_modulus-tasks.yaml) | 体积模量 | GPa | [任务](../examples/generators/mattergen/ml_bulk_modulus-tasks.yaml) · [配置](../examples/generators/mattergen/ml_bulk_modulus.yaml) |
| [`chemical_system_energy_above_hull`](../examples/generators/mattergen/chemical_system_energy_above_hull-tasks.yaml) | 元素集合与凸包上方能量 | eV/atom | [任务](../examples/generators/mattergen/chemical_system_energy_above_hull-tasks.yaml) · [配置](../examples/generators/mattergen/chemical_system_energy_above_hull.yaml) |
| [`dft_mag_density_hhi_score`](../examples/generators/mattergen/dft_mag_density_hhi_score-tasks.yaml) | 磁矩密度与 HHI | μB/Å³、指数 | [任务](../examples/generators/mattergen/dft_mag_density_hhi_score-tasks.yaml) · [配置](../examples/generators/mattergen/dft_mag_density_hhi_score.yaml) |

目标值用于引导采样，实际性质仍需单独计算验证。

<a id="runtime"></a>

<details>
<summary>模型路径与运行环境</summary>

以下生成器 YAML 字段适用于 MatterGen 和 CrystalFlow。执行前核对[模型环境](maintenance/model-environments.md)。`runtime.python` 和 `runtime.device` 需要在 YAML 的 `runtime` 下缩进。以下以 MatterGen 带隙模型为例，路径要改为计算端实际位置。

```yaml
source_root: ~/packages/mattergen
model_dir: ~/packages/mattergen/checkpoints/dft_band_gap
environment_file: ~/matcsg-envs/mattergen/inventory.json
runtime:
  python: ~/matcsg-envs/mattergen/bin/python
  device: cuda
  omp_threads: 2
  mkl_threads: 1
  timeout: 1800
```

| 参数 | 类型 | 默认值 | 说明 |
| --- | --- | --- | --- |
| `source_root` | 目录 | 必填 | 使用项目锁定版本的源码仓库目录。 |
| `model_dir` | 目录 | 必填 | 单个模型的权重目录。CrystalFlow 示例为 `~/packages/crystalflow/ckpt-v1.0.0/CSP-mp-20`。 |
| `environment_file` | 文件 | 必填 | 生成器环境的 JSON 清单，须包含 `versions` 映射。 |
| `runtime.python` | 程序 | 必填 | 对应独立环境中的 Python 可执行文件，须安装适配器。 |
| `runtime.device` | 枚举 | 必填 | 两种深度模型须显式填 `cuda`。AIRSS、PyXtal 和 TCSP 默认使用 `cpu`。 |
| `runtime.omp_threads` | 整数 | 继承 | 生成阶段的 OpenMP 线程数，正整数。默认继承运行设置。 |
| `runtime.mkl_threads` | 整数 | 继承 | 生成阶段的 MKL 线程数，正整数。默认继承运行设置。 |
| `runtime.timeout` | 浮点数 | 批次时限 | 单次生成调用超时（s），正数。示例值为 1800 秒，仍受任务总时限约束。 |
| `runtime.cuda_visible_devices` | 字符串 | 不覆盖 | 仅 CUDA。单个设备编号写成字符串，须位于调度器分配的范围内。 |
| `runtime.env` | 映射 | `{}` | 额外环境变量，值为字符串。不能覆盖系统管理的线程、Python 和 GPU 变量。 |

</details>

<a id="mattergen-conditions"></a>

<details>
<summary>YAML 条件与取值范围</summary>

无条件模型自行采样组成和结构，条件模型使用指定输入引导生成。点击模型名查看对应的任务 YAML。数值后无需填写单位。

参照[任务文件格式](#tasks)，将 `generation_mode` 和 `conditions` 配套填写。

| 模型 | `generation_mode` | `conditions` 示例 |
| --- | --- | --- |
| `mattergen_base` | `unconditional` | `{}` |
| `mp_20_base` | `unconditional` | `{}` |
| `chemical_system` | `chemical_system` | `{elements: [Li, O]}` |
| `space_group` | `property` | `{space_group: 225}` |
| `dft_band_gap` | `property` | `{dft_band_gap: 2.0}` |
| `dft_mag_density` | `property` | `{dft_mag_density: 0.15}` |
| `ml_bulk_modulus` | `property` | `{ml_bulk_modulus: 200.0}` |
| `chemical_system_energy_above_hull` | `property` | `{elements: [Li, O], energy_above_hull: 0.05}` |
| `dft_mag_density_hhi_score` | `property` | `{dft_mag_density: 0.15, hhi_score: 1000.0}` |

| 参数 | 类型 | 默认值 | 说明 |
| --- | --- | --- | --- |
| `elements` | 列表 | 必填 | 非空、无重复，元素须受模型支持。指定的元素都须出现。 |
| `space_group` | 整数 | 必填 | MatterGen 的空间群引导目标，范围 1–230。实际对称性须另行核对。 |
| `dft_band_gap` | 浮点数 | 必填 | 目标带隙（eV），非负。 |
| `dft_mag_density` | 浮点数 | 必填 | 单位体积磁矩（μB/Å³），非负。 |
| `ml_bulk_modulus` | 浮点数 | 必填 | 目标体积模量（GPa），正数。 |
| `energy_above_hull` | 浮点数 | 必填 | 凸包上方能量（eV/atom），非负。同一行还需填写 `elements`。 |
| `hhi_score` | 浮点数 | 必填 | 供应集中度指标，非负。与 `dft_mag_density` 配对填写。 |

> “必填”仅针对上表中使用该字段的模型。性质目标用于引导生成，实际带隙、形成能等仍需独立计算验证。

压力和形成能模型见 [CrystalFlow](#crystalflow-models)。

</details>

<a id="mattergen-slurm"></a>

<details>
<summary>Slurm 提交预演</summary>

锁定模型的扩散步数固定为 1000，批次数由请求样本数和采样批量决定。[三组带隙示例](../examples/generators/mattergen/band-gaps.yaml)分别请求 1、2、3 eV。

```bash
matcsg run --task-config examples/generators/mattergen/band-gaps.yaml \
  --num-structures 1 --executor slurm --workers 1 \
  --cpus-per-task 2 --mem 16G --gres gpu:1 --time 00:30:00 \
  --run-dir runs/gaps --output-dir outputs/gaps --dry-run
```

</details>

[← 返回通用生成参数](#run)

<a id="crystalflow"></a>

### CrystalFlow

[English](cli-parameters.md#crystalflow) · [目录](#contents)

用流模型生成晶体结构。以下命令预演[在 10 GPa 下生成 Si₃O₆](../examples/generators/crystalflow/CSP-mp-calypso-60-tasks.yaml)。

```bash
matcsg run --task-config examples/generators/crystalflow/CSP-mp-calypso-60-tasks.yaml --dry-run
```

<a id="crystalflow-parameters"></a>

#### 采样参数

| 参数 | 类型 | 默认值 | 说明 |
| --- | --- | --- | --- |
| `seed` | 整数 | `2718` | 随机种子，范围 0–4294967295。 |
| `sampling_batch_size` | 整数 | `2` | 采样批量，正整数。按默认值请求 3 个样本时分为 2 + 1。 |
| `ode_steps` | 整数 | `100` | 积分步数，正整数。使用 `step_lr` 时省略。 |
| `step_lr` | 浮点数 | 省略 | 步长，范围 (0, 1]。实际步数为 `round(1 / step_lr)`，恰好为半整数时取最近偶数。与 `ode_steps` 互斥。 |
| `guide_factor` | 浮点数 | `1.0` | 引导强度，正数。仅压力和形成能模型可用。 |
| `record_trajectories` | 布尔值 | `false` | 将生成轨迹保存到  `RUN/任务编号/generation-trajectories/*.extxyz`，会增加内存和磁盘消耗。 |

<a id="crystalflow-more"></a>

<details>
<summary>退火与原子数分布</summary>

| 参数 | 类型 | 默认值 | 说明 |
| --- | --- | --- | --- |
| `anneal_coords` | 布尔值 | CSP `true`，DNG `false` | 对坐标更新启用退火。 |
| `anneal_lattice` | 布尔值 | `false` | 对晶格更新启用退火。 |
| `anneal_type` | 布尔值 | `false` | 仅 DNG。若所设 `guide_factor` 与 1 的差的绝对值小于 0.0001，则不能开启。 |
| `anneal_slope` | 浮点数 | CSP `5`，DNG `0` | 退火斜率，非负。要让退火改变更新强度，需设置正值。 |
| `anneal_offset` | 浮点数 | `0` | 退火起点，范围 [0, 1]。 |
| `dataset` | 枚举 | `mp_20` | DNG 的原子数分布。还可选 `alex_20`、`alex_mp_20`、`perov_5`。 |

</details>

<a id="crystalflow-models"></a>

#### 模型与目标

| 模型 | 目标 | 单位 | 示例 |
| --- | --- | --- | --- |
| [`CSP-mp-20`](../examples/generators/crystalflow/CSP-mp-20-tasks.yaml) | 固定晶胞组成 | — | [任务](../examples/generators/crystalflow/CSP-mp-20-tasks.yaml) · [配置](../examples/generators/crystalflow/CSP-mp-20.yaml) |
| [`DNG-mp-20`](../examples/generators/crystalflow/DNG-mp-20-tasks.yaml) | 无条件生成 | — | [任务](../examples/generators/crystalflow/DNG-mp-20-tasks.yaml) · [配置](../examples/generators/crystalflow/DNG-mp-20.yaml) |
| [`CSP-mp-calypso-60`](../examples/generators/crystalflow/CSP-mp-calypso-60-tasks.yaml) | 固定计量与压力目标 | GPa | [任务](../examples/generators/crystalflow/CSP-mp-calypso-60-tasks.yaml) · [配置](../examples/generators/crystalflow/CSP-mp-calypso-60.yaml) |
| [`DNG-mp-20-Ef`](../examples/generators/crystalflow/DNG-mp-20-Ef-tasks.yaml) | 形成能 | eV/atom | [任务](../examples/generators/crystalflow/DNG-mp-20-Ef-tasks.yaml) · [配置](../examples/generators/crystalflow/DNG-mp-20-Ef.yaml) |

> 在 `conditions.pressure` 中设置生成压力。若要按同一压力弛豫，本例还需选择弛豫后端并传入 `--pressure 10`。两处设置不会自动同步。

<a id="crystalflow-runtime"></a>

<details>
<summary>模型路径与运行环境</summary>

将 `model_dir` 指向具体的 CrystalFlow 模型目录，如 `~/packages/crystalflow/ckpt-v1.0.0/CSP-mp-calypso-60`。参考[环境配置](maintenance/model-environments.md)，按实际位置调整下列路径。

```yaml
source_root: ~/packages/crystalflow
model_dir: ~/packages/crystalflow/ckpt-v1.0.0/CSP-mp-calypso-60
environment_file: ~/matcsg-envs/crystalflow/inventory.json
runtime:
  python: ~/matcsg-envs/crystalflow/bin/python
  device: cuda
  omp_threads: 2
  mkl_threads: 1
  timeout: 1800
```

| 参数 | 类型 | 默认值 | 说明 |
| --- | --- | --- | --- |
| `source_root` | 目录 | 必填 | 使用项目锁定版本的源码仓库目录。 |
| `model_dir` | 目录 | 必填 | 单个模型的权重目录，例如 `~/packages/crystalflow/ckpt-v1.0.0/CSP-mp-20`。 |
| `environment_file` | 文件 | 必填 | 生成器环境的 JSON 清单，须包含 `versions` 映射。 |
| `runtime.python` | 程序 | 必填 | 对应独立环境中的 Python 可执行文件，须安装适配器。 |
| `runtime.device` | 枚举 | 必填 | 两种深度模型须显式填 `cuda`。AIRSS、PyXtal 和 TCSP 默认使用 `cpu`。 |
| `runtime.omp_threads` | 整数 | 继承 | 生成阶段的 OpenMP 线程数，正整数。默认继承运行设置。 |
| `runtime.mkl_threads` | 整数 | 继承 | 生成阶段的 MKL 线程数，正整数。默认继承运行设置。 |
| `runtime.timeout` | 浮点数 | 批次时限 | 单次生成调用超时（s），正数。示例值为 1800 秒，仍受任务总时限约束。 |
| `runtime.cuda_visible_devices` | 字符串 | 不覆盖 | 仅 CUDA。单个设备编号写成字符串，须位于调度器分配的范围内。 |
| `runtime.env` | 映射 | `{}` | 额外环境变量，值为字符串。不能覆盖系统管理的线程、Python 和 GPU 变量。 |

</details>

<a id="crystalflow-conditions"></a>

<details>
<summary>YAML 条件与取值范围</summary>

无条件模型自行采样组成和结构，条件模型使用指定输入引导生成。点击模型名查看对应的任务 YAML。数值后无需填写单位。

参照[任务文件格式](#tasks)，将 `generation_mode` 和 `conditions` 配套填写。

| 模型 | `generation_mode` | `conditions` 示例 |
| --- | --- | --- |
| `CSP-mp-20` | `formula` | `{formula: Na4Cl4}` |
| `DNG-mp-20` | `unconditional` | `{}` |
| `CSP-mp-calypso-60` | `property` | `{formula: Si3O6, pressure: 10.0}` |
| `DNG-mp-20-Ef` | `property` | `{formation_energy_per_atom: -2.0}` |

| 参数 | 类型 | 默认值 | 说明 |
| --- | --- | --- | --- |
| `formula` | 化学式 | 必填 | CrystalFlow 的 CSP 模型按完整晶胞计量。`Si3O6` 含 9 个原子，`SiO2` 只有 3 个。 |
| `pressure` | 浮点数 | 必填 | 生成压力（GPa），可为负。弛豫阶段的外部压力由 `--pressure` 独立设置。 |
| `formation_energy_per_atom` | 浮点数 | 必填 | 每原子形成能（eV/atom），可为负。保留目标值的正负号。 |

> “必填”仅针对上表中使用该字段的模型。性质目标用于引导生成，实际带隙、形成能等仍需独立计算验证。

带隙、磁矩密度和体积模量模型见 [MatterGen](#models)。

</details>

<a id="crystalflow-slurm"></a>

<details>
<summary>Slurm 提交预演</summary>

晶体结构预测（CSP）使用指定的完整晶胞组成，从头生成（DNG）还会预测原子种类。[压力示例](../examples/generators/crystalflow/CSP-mp-calypso-60-tasks.yaml)指定 3 个 Si 和 6 个 O，生成压力为 10 GPa。

```bash
matcsg run --task-config examples/generators/crystalflow/CSP-mp-calypso-60-tasks.yaml \
  --num-structures 1 --executor slurm --workers 1 \
  --cpus-per-task 2 --mem 16G --gres gpu:1 --time 00:30:00 \
  --run-dir runs/press --output-dir outputs/press --dry-run
```

</details>

[← 返回通用生成参数](#run)

<a id="execution"></a>

## 弛豫与运行

[English](cli-parameters.md#execution) · [目录](#contents)

<a id="relax"></a>

### 结构弛豫

用 `--backend` 开启弛豫。下面预演重放一个已有的 Si 候选。将 `LIB` 设为含 `Si/generation/*.cell` 的目录，`MACE` 设为可读的本地权重文件。

```bash
LIB="$HOME/MATCSGProjects/outputs/si"
MACE="$HOME/models/MACE.model"
matcsg run --formula Si --input-candidates "$LIB" \
  --backend symmetrix --model "$MACE" --device cpu \
  --optimizer FIRE --fmax 0.1 --max-iterations 200 --pressure 0.001 \
  --num-structures 1 --workers 1 --dry-run
```

若想一次生成并弛豫，把 `--input-candidates "$LIB"` 换成 `--seed-cell examples/01-prepare-inputs/si.cell`。选择重放可确保使用同一批初始候选。

| 参数 | 类型 | 默认值 | 说明 |
| --- | --- | --- | --- |
| `--backend` | 枚举 | 无 | `symmetrix` 支持 `cpu` 和 `cuda`，`ase` 仅支持 `cpu`，`torch_sim` 还支持 `cuda:0` 等带编号的设备。 |
| `--model` | 文件 | 预设 | 本地弛豫权重。源码预设为 `data/model/2023-12-03-mace-128-L1_epoch-199.model`，请按计算端实际路径填写。与 `--calculator` 互斥。 |
| `--calculator` | 字符串 | 按后端 | 与后端匹配的 AP 计算器字符串，如 `ase:symmetrix:/path/to/MACE.model`。 |
| `--device` | 枚举 | `cpu` | 弛豫设备。生成设备由 `runtime.device` 指定。 |
| `--optimizer` | 枚举 | `FIRE` | 优化器，可选 `FIRE` 或 `BFGS`。 |
| `--fmax` | 浮点数 | `0.1` | 最大力收敛阈值（eV/Å），正数。 |
| `--max-iterations` | 整数 | `200` | 最大优化步数，正整数。 |
| `--pressure` | 浮点数 | `0.001` | 弛豫阶段的外部压力（GPa），可填有限数，包含 0。 |
| `--batch-size` | 整数 | `1` | 弛豫批量上限，正整数。仅 `torch_sim` 弛豫已准备好的候选时可使用大于 1 的批量，实际值不超过本次调用的结构数。直接 AIRSS 搜索不会向 AP 传递批量。 |
| `--keep-trajectories` | 开关 | 关闭 | 保留弛豫轨迹。生成轨迹单独使用 `record_trajectories`。 |
| `--ap-executable` | 程序 | `ap` | AP 程序名或路径。AIRSS 生成和各类结构弛豫都需要。 |

> 在本项目验证的 AIRSSpy 0.1.4 中，Symmetrix 和 ASE/MACE 传 `--pressure 0` 时固定晶胞。默认值 0.001 GPa（1 MPa）允许变胞，详见[零压说明](installation.zh-CN.md#airsspy-与零压弛豫)。

<a id="resources"></a>

### 并发、线程与时限

以下选项在新建运行时设置。手动模式续跑可调整 `--workers` 和执行选项，科学参数、线程数和候选限制沿用原运行记录。

| 参数 | 类型 | 默认值 | 说明 |
| --- | --- | --- | --- |
| `--workers` | 整数 | `1` | 单次运行的并发工作进程数，正整数。Slurm 下限制数组任务的并发数。 |
| `--chunk-size` | 整数 | `1` | 每次 AP 调用处理的尝试数，正整数。采样批量和弛豫批量另行设置。 |
| `--omp-threads` | 整数 | `1` | 每个工作进程的 OpenMP 线程数，正整数。与 `--auto-threads` 互斥。 |
| `--mkl-threads` | 整数 | `1` | 每个工作进程的 MKL 线程数，正整数。 |
| `--auto-threads` | 开关 | 关闭 | 按可用 CPU 自动分配 OpenMP 线程。Slurm 下须给 `--cpus-per-task`，本机 CUDA 弛豫不支持此项。 |
| `--candidate-timeout` | 浮点数 | `600` | 单个候选的超时（s），正数。AP 调用时限为该值乘实际批量。生成阶段可用 `runtime.timeout` 覆盖。 |
| `--max_running_time` | 浮点数 | 不限 | 每体系或任务的总时限（s），正数。参数名使用下划线。 |

#### 几个数量参数有何不同

| 示例 | 实际作用 |
| --- | --- |
| `--num-structures 6` | 深度模型每条任务请求 6 个样本。 |
| `sampling_batch_size: 2` | 上述 6 个样本按每批 2 个生成，共 3 批。 |
| `--workers 2` | 资源允许时，可同时运行 2 个工作进程。 |
| `--batch-size 2` | 用 `torch_sim` 重放时配合 `--chunk-size 2`，每批最多弛豫 2 个结构。 |

<a id="slurm"></a>

### 本机执行与 Slurm 调度

下列选项适用于 `run` 和 `resume`。执行 [CrystalFlow 预演](#crystalflow-slurm)后，可用下面的命令再次核对申请，并按集群要求补充分区、账户和激活脚本。

```bash
matcsg resume runs/press --executor slurm --workers 1 \
  --cpus-per-task 2 --mem 16G --gres gpu:1 --time 00:30:00 --dry-run
```

> 保留 `--dry-run` 可检查计划中的 `sbatch` 命令。从 `resume` 去掉该开关后会正式提交并可能占用配额。使用原运行的控制目录。

| 参数 | 类型 | 默认值 | 说明 |
| --- | --- | --- | --- |
| `--executor` | 枚举 | `local` | 可选 `local` 或 `slurm`。Slurm 续跑时须再次指定 `--executor slurm`，调度资源选项仅适用于 Slurm。 |
| `--dry-run` | 开关 | 关闭 | 手动 `run` 创建控制目录，用 `resume` 启动。[自动模式](#auto)仅打印计划，去掉 `--dry-run` 后重新执行 `run`。`resume` 预演检查已有运行。预演不启动计算或试算。 |
| `--partition` | 字符串 | 站点默认 | Slurm 分区名。 |
| `--account` | 字符串 | 站点默认 | 计费账户。 |
| `--cpus-per-task` | 整数 | 线程数 | 每任务的逻辑 CPU 数，正整数。须覆盖生成和弛豫阶段的最大线程需求。 |
| `--mem` | 容量 | 站点默认 | 内存申请量，例如 `16G`。无单位后缀时按 MiB 计算。 |
| `--time` | 时限 | 站点默认 | 作业总时限，如 `00:30:00`。与 `--max_running_time` 分开设置。 |
| `--gres` | 字符串 | 无 | CUDA 任务需显式申请 GPU，例如 `gpu:1` 或 `gpu:型号:1`。 |
| `--exclude` | 字符串 | 无 | 排除的节点列表。 |
| `--activate-script` | 文件 | 无 | 计算节点可访问的环境激活脚本。 |
| `--array-batch-size` | 整数 | `1001` | 每次提交的数组元素数上限，正整数。 |
| `--max-retries` | 整数 | `2` | 每个数组索引允许的额外提交次数，非负整数。再次提交时检查。 |
| `--sbatch` | 命令 | `sbatch` | 作业提交程序名或路径。 |
| `--squeue` | 命令 | `squeue` | 队列查询命令。`status` 也可指定。 |
| `--sacct` | 命令 | `sacct` | 作业历史查询命令。`status` 也可指定。 |
| `--no-progress` | 开关 | 关闭 | 关闭动态进度显示，也适用于 `status --watch`。 |

<a id="resume"></a>

### 查看状态与恢复运行

`RUN` 为包含 `run.json` 的控制目录。以下命令在同一个终端中查看 [NaCl 示例](#example)。

```bash
matcsg status "$DEMO/run" --json
realpath "$DEMO/run"
```

| 参数 | 类型 | 默认值 | 说明 |
| --- | --- | --- | --- |
| `RUN` | 目录 | 必填 | `matcsg status RUN` 和 `matcsg resume RUN` 的位置参数。填控制目录，避免误填结构输出目录。 |
| `--json` | 开关 | 关闭 | 用于 `status`。用 JSON 输出各项计数和候选状态，与 `--watch` 互斥。 |
| `--watch` | 开关 | 关闭 | 用于 `status`。持续观察进度。Ctrl+C 只退出观察，计算可继续。 |

`DONE` 表示任务达到了停止条件。初始结构看 `GENERATED`，弛豫结果看 `CONVERGED` 或 `NONCONVERGED`。有限候选池用完时可显示 `inputs_exhausted`。失败时查看 `generation.log` 或 `ap.log`。

确认没有活动作业后，本机手动运行可用 `matcsg resume RUN --workers 1` 继续。自动运行沿用已保存的并发计划。Slurm 续跑需再次指定[调度选项](#slurm)。修改科学参数时另建运行。

<a id="auto"></a>

<details>
<summary>自动优化与资源试算</summary>

自动规划支持 AIRSS 配合 Symmetrix 搜索，也支持用 Symmetrix 重放已有候选。指定一个或多个 `--formula`，或一份 `--csv`。预演前准备有效的 MACE 文件。

```bash
MACE="$HOME/models/MACE.model"
matcsg run --formula Si --seed-cell examples/01-prepare-inputs/si.cell \
  --num-structures 4 --backend symmetrix --model "$MACE" --device cpu \
  --auto-optimize --cpu-budget 2 --dry-run
```

| 参数 | 类型 | 默认值 | 说明 |
| --- | --- | --- | --- |
| `--auto-optimize` | 开关 | 关闭 | 自动规划进程和批次。与 `--dry-run` 合用时不保存运行，确认后去掉预演开关再执行 `run`。 |
| `--cpu-budget` | 整数 | 必填 | 自动模式所有工作进程共用的逻辑 CPU 总数，1–65536。 |
| `--gpu-budget` | 整数 | `0` | CPU 任务填 0，单卡 CUDA 填 1。不能超过 CPU 预算。自动 CUDA 在 Slurm 下还需 `--gres gpu:型号:1`。多卡 Slurm 属实验功能。 |
| `--calibrate` | 开关 | 关闭 | 正式搜索前执行真实试算，与 `--calibration-id` 互斥。 |
| `--calibration-time` | 整数 | `600` | 仅配合 `--calibrate`。试算时限 1–86400 s，不含排队时间。 |
| `--calibration-id` | 字符串 | 无 | 复用同一工作区中设置匹配的已完成试算。 |

> `--auto-optimize` 自行分配并发与线程。请省略 `--workers`、`--chunk-size`、`--omp-threads`、`--mkl-threads`、`--auto-threads` 和 `--cpus-per-task`。

<a id="calibration"></a>

#### 查看试算

```text
matcsg calibration {status,results,cancel} ID [--workspace ROOT]
```

`status` 查看进度，`results` 查看报告，`cancel` 取消指定试算。见[自动计算说明](automatic-computing.zh-CN.md)。

| 参数 | 类型 | 默认值 | 说明 |
| --- | --- | --- | --- |
| `ID` | 字符串 | 必填 | 位置参数。使用 `matcsg run --calibrate` 打印的 32 位试算编号。 |
| `--workspace` | 目录 | 当前目录 | 本次试算所在的工作区，应包含 `.matcsg` 目录。 |

</details>

<a id="analysis"></a>

## 结果分析

[English](cli-parameters.md#analysis) · [目录](#contents)

<a id="select"></a>

### 结构筛选 · matcsg select

在同一组成下按每原子焓升序筛选。比较时保持模型和外部条件一致。将 `runs/relax` 替换为至少含一个已收敛 Si 候选的运行目录。

```bash
matcsg select --run runs/relax --formula Si --top-n 1 --output si.csv --cp best
```

| 参数 | 类型 | 默认值 | 说明 |
| --- | --- | --- | --- |
| `--run` | 目录 | 必填 | 含弛豫结果的运行控制目录。 |
| `--formula` | 化学式 | 二选一 | 从化学式运行中选择一个体系。 |
| `--task-id` | 字符串 | 二选一 | 从显式任务运行中选择一个任务。 |
| `--composition` | 化学式 | 省略 | 仅配合 `--task-id`。若收敛结构含多种约简组成，须先限定组成。 |
| `--top-n` | 整数 | `1` | 返回的结果数，须为正整数且不能超过可选结果数。 |
| `--output` | 文件 | 终端 | 写入排名 CSV，省略时打印到标准输出。 |
| `--cp` | 目录 | 无 | 将入选的 RES 文件复制到指定目录。 |

<a id="match"></a>

### 参考结构匹配 · matcsg match

将[快速示例](#example)中的 NaCl 初始结构与本地[参考表](../examples/01-prepare-inputs/references.csv)匹配。使用独立的输出目录保留本次报告。

```bash
mkdir -p "$DEMO/check"
matcsg match --run "$DEMO/run" --csv examples/01-prepare-inputs/references.csv \
  --stage generation --output "$DEMO/check/matches.csv" \
  --structures-output-dir "$DEMO/check/hits"
```

| 参数 | 类型 | 默认值 | 说明 |
| --- | --- | --- | --- |
| `--run` | 目录 | 必填 | 包含正式记录的运行控制目录。 |
| `--output` | 文件 | 必填 | 逐候选匹配结果 CSV。汇总表写在同一目录。 |
| `--csv` | 文件 | 按运行类型 | 化学式运行必填。需要 `formula,reference_cif` 列。CIF 相对路径以 CSV 所在目录为基准。 |
| `--task-id` | 字符串 | 全部 | 仅对显式任务运行按编号筛选。没有适用参考结构时，任务匹配结果标记为 `no_reference`。 |
| `--stage` | 枚举 | `relax` | `generation` 比较初始候选，`relax` 仅比较已收敛结果，`both` 分阶段出表。 |
| `--top-n` | 整数或 all | `all` | 仅 `relax` 可填正整数，选最低焓的 N 个候选。`generation` 或 `both` 使用 `all`。 |
| `--ltol` | 浮点数 | `0.2` | 相对晶格长度容差，正数。 |
| `--stol` | 浮点数 | `0.3` | 归一化位点距离容差，正数。以每个原子的平均自由长度为尺度。 |
| `--angle-tolerance` | 浮点数 | `5` | 结构匹配角度容差（°），正数。 |
| `--success-output` | 文件 | `success.csv` | 匹配成功的分组报告，默认在主输出文件所在目录。 |
| `--fail-output` | 文件 | `fail.csv` | 匹配失败的分组报告，默认在主输出文件所在目录。 |
| `--structures-output-dir` | 目录 | 无 | 另存匹配成功的结构，省略时只写报告。 |

> 几何匹配成功不能证明热力学稳定。缺失参考结构、文件读取失败和几何不匹配需要分别判断。

<a id="files"></a>

### 定位文件或在工作台中查看

初始结构位于 `输出目录/化学式/generation/`，弛豫结果位于 `输出目录/化学式/relax/后端/运行编号/`。显式任务使用 `输出目录/tasks/任务编号/`。工作台可能再按组成分目录。

在工作台「全部实验 → 登记已有运行」中粘贴 `realpath` 打印的绝对路径。控制目录和输出目录均须位于默认工作区或已登记的历史目录内。登记为只读，仍在 CLI 续跑。

<a id="data"></a>

<details>
<summary>构建数据集 · matcsg dataset build</summary>

示例输入为包含化学式和本地参考路径的 CSV。输出标准化的 `dataset.csv` 和参考目录。首次执行请使用新的输出目录。

```bash
matcsg dataset build examples/01-prepare-inputs/references.csv \
  --output-dir reports/dataset
```

| 参数 | 类型 | 默认值 | 说明 |
| --- | --- | --- | --- |
| `INPUT.csv` | 文件 | 必填 | 位置参数，输入数据表。本地 `reference_cif` 相对该 CSV 解析。 |
| `--output-dir` | 目录 | 必填 | 存放标准化数据集。 |
| `--reference-dir` | 目录 | 无 | 用于查找本地参考结构的附加来源目录。 |
| `--from-mp` | 开关 | 关闭 | 通过 Materials Project（MP）查询未解析的参考结构。先在计算端配置 `MP_API_KEY`。 |
| `--timeout` | 整数 | `180` | MP 请求超时（s），正整数。 |
| `--overwrite` | 开关 | 关闭 | 允许覆盖已有数据集输出。 |

</details>

<a id="getref"></a>

<details>
<summary>补齐参考结构 · matcsg getref</summary>

> 省略 `--output-csv` 时，`getref` 会写回输入 CSV。指定新文件名可保留原表。示例复用本地 CIF，联网查询 MP 时需要 `MP_API_KEY`。

```bash
matcsg getref --csv examples/01-prepare-inputs/references.csv \
  --output-dir refs --output-csv references-new.csv --missing-csv missing.csv
```

| 参数 | 类型 | 默认值 | 说明 |
| --- | --- | --- | --- |
| `--csv` | 文件 | 必填 | 需要补齐参考结构的输入表，含化学式或材料编号。 |
| `--output-dir` | 目录 | CSV 所在目录 | 存放下载的参考结构。 |
| `--output-csv` | 文件 | 输入文件 | 写出更新了 `reference_cif` 列的表格。 |
| `--missing-csv` | 文件 | 无 | 另存未成功解析的条目。 |
| `--timeout` | 整数 | `180` | MP 请求超时（s），正整数。 |

</details>

<a id="benchmark"></a>

<details>
<summary>抽取基准样本 · matcsg benchmark</summary>

下面预演使用[构建数据集](#data)得到的单条记录。样本内百分位为 100%，因此它落在 L8。这只能用于练习抽样，不能推断材料的绝对搜索难度。

```bash
matcsg benchmark --source csv --input reports/dataset/dataset.csv \
  --dataset salt --levels L8 --per-level 1 --seed 2718 --dry-run
```

| 参数 | 类型 | 默认值 | 说明 |
| --- | --- | --- | --- |
| `--source` | 枚举 | 必填 | 本地文件用 `csv`，Materials Project 用 `mp`。联网查询 MP 须配置 `MP_API_KEY`。 |
| `--input` | 文件 | 按来源 | `--source csv` 时必填，`--source mp` 时不能传。 |
| `--dataset` | 字符串 | `crystal_bench_v1` | 基准数据集名称。与 CrystalFlow 的 `dataset` 字段分别使用。 |
| `--output-dir` | 目录 | `data/benchmark` | 基准数据集输出根目录。 |
| `--levels` | 列表 | 自动 | 按空格分隔指定等级，如 `L1 L3`。省略时生成 L1、L3、L5 和 L8 的均衡文件。 |
| `--per-level` | 整数 | `200` | 显式指定 `--levels` 后每级抽取的样本数，正整数。 |
| `--seed` | 整数 | `20260727` | 抽样随机种子。 |
| `--batch-size` | 整数 | `250` | MP 请求批量，正整数。 |
| `--symprec` | 浮点数 | `0.01` | 对称性识别的距离容差（Å）。 |
| `--angle-tolerance` | 浮点数 | `5` | 对称性识别的角度容差（°）。 |
| `--limit` | 整数 | 不限 | 只读取前 N 条记录，N 为正整数。 |
| `--timeout` | 整数 | `180` | MP 请求超时（s），正整数。 |
| `--overwrite` | 开关 | 关闭 | 允许覆盖清单和内容变化的 CIF 文件。 |
| `--dry-run` | 开关 | 关闭 | 只分析和抽样，不写输出文件。 |

</details>

[命令行指南](usage.zh-CN.md) · [生成器参数](generation-controls.zh-CN.md) · [工作台指南](workbench.zh-CN.md)

参数编排参考 [ASE 优化器文档](https://docs.ase-lib.org/ase/optimize.html)和 [LAMMPS 命令参考](https://docs.lammps.org/minimize.html)。默认值以 MATCSG 为准。
