# 晶体生成参数与批量任务

[English](generation-controls.md) · [工作台使用说明](workbench.zh-CN.md)

## 从带隙目标开始

在**新建实验**打开**生成方法**，选择**条件生成**下的 **MatterGen · 按材料性质生成**，再选择**带隙**。工作台在[共享配置](workbench.zh-CN.md#一次配置同一生成器的多个模型)中自动匹配 `dft_band_gap` 权重。有多个匹配项时可以自己选择。缺少配置时，保存草稿并进入环境设置，使用安装助手准备权重或登记已有目录。返回草稿后检查模型名称、单位及每行的目标值。

逐行添加任务，或粘贴三行数字 `1.0`、`2.0`、`3.0`。也可导入[带隙 CSV](../examples/generators/mattergen/band-gaps.csv)。每行对应一个任务，样本数填 10 共请求 30 个候选。**目标带隙尚未实测。** 完成生成仅说明获得了候选结构。带隙、磁性、模量、能量等需要另行计算。空间群引导也可能偏离目标，如需严格检查初始空间群可选 PyXtal。

- CSV 用 UTF-8，表头用下表的条件键，可加 `task_id` 列。粘贴支持逗号或制表符分隔，可省略表头和编号。任务编号需唯一，以英文字母或数字开头。每次最多导入 10,000 行。
- 联合目标在同一行配对。参考[元素与稳定性](../examples/generators/mattergen/composition-stability.csv)和[晶胞与压力](../examples/generators/crystalflow/pressures.csv)。带逗号的元素列表要加双引号，如 `"Li,O"`。不要把单位写进数值。
- 每个实验共用一个模型和一组采样参数。更换目标时检查当前行内容。不同权重的任务分别提交。模板、复制实验和草稿会保留任务条件。

[带隙批量任务界面](images/workbench-band-gaps-zh.png) · [压力与晶胞组成界面](images/workbench-pressure-zh.png) · [岩盐晶格与位点界面](images/workbench-rocksalt-zh.png)

**核对预览。** 带隙截图使用示例 CSV 的 `gap-01` 到 `gap-03`，对应 1、2、3 eV。压力截图使用 `ambient` 和 `compressed` 两行，分别对同一个完整晶胞 `Si3O6` 指定 0 和 10 GPa。每行请求 10 个样本时，两组实验分别请求 30 和 20 个。CrystalFlow 的 `conditions.pressure` 是生成条件。后续弛豫如需相同压力，须单独设置弛豫压力，按不同压力拆分运行。

### 对应的 CLI 操作

工作台、Linux 计算端和两个模型环境的适配器应来自同一发行版。安装助手提供在线和离线命令。模型权重需另行准备。

从仓库根目录或解压后的工作台目录运行。先按计算端实际目录修改[模型 YAML](../examples/generators/mattergen/dft_band_gap.yaml) 中的 `source_root`、`model_dir`、`environment_file` 和 `runtime.python`。工作台选择[独立环境和项目目录](generator-installation.zh-CN.md)。CLI 的 `model_dir` 指向单个模型文件夹，例如 `~/packages/mattergen/checkpoints/dft_band_gap`。独立环境默认位于 `~/matcsg-envs`。任务文件中的 `generator_config` 相对于任务文件所在目录。每次新运行使用新目录，在已分配的 GPU 资源内运行深度模型。

```bash
matcsg run --task-config examples/generators/mattergen/band-gaps.yaml \
  --num-structures 10 --workers 1 --omp-threads 2 --candidate-timeout 1200 \
  --run-dir runs/gaps --output-dir outputs/gaps
matcsg status runs/gaps --json
```

若计算中断，先确认原任务已停止，再在相同的 GPU 环境中执行 `matcsg resume runs/gaps`。此示例的模型 YAML 指定 `runtime.timeout: 1800`，生成阶段使用该时限（秒）。

[带隙任务 YAML](../examples/generators/mattergen/band-gaps.yaml) 把不同目标写在 `tasks[].conditions` 里。算法参数放在共用的生成器 YAML 中。已冻结的候选在 `resume` 时复用，保留模型、源码、环境及适配器资源摘要。独立 GPU 采样即使种子相同也可能不同。

## 官方模型和条件

无条件生成由模型采样元素和结构。条件生成在采样时加入选定的输入。每个模型只接受表中的整组条件。表中加号表示同一行或同一 `conditions` 映射内的两个字段。

| 官方模型 | `generation_mode` | 条件示例和范围 |
|---|---|---|
| `mattergen_base` | `unconditional` | `{}` |
| `mp_20_base` | `unconditional` | `{}` |
| `chemical_system` | `chemical_system` | `elements: [Li, O]` |
| `space_group` | `property` | `space_group: 225` (1–230) |
| `dft_band_gap` | `property` | `dft_band_gap: 2.0` (≥ 0 eV) |
| `dft_mag_density` | `property` | `dft_mag_density: 0.15` (≥ 0 μB/Å³) |
| `ml_bulk_modulus` | `property` | `ml_bulk_modulus: 200` (> 0 GPa) |
| `chemical_system_energy_above_hull` | `property` | `elements: [Li, O]` + `energy_above_hull: 0.05` (≥ 0 eV/atom) |
| `dft_mag_density_hhi_score` | `property` | `dft_mag_density: 0.15` (≥ 0 μB/Å³) + `hhi_score: 1000` (≥ 0) |
| `CSP-mp-20` | `formula` | `formula: Na4Cl4` |
| `CSP-mp-calypso-60` | `property` | `formula: Si3O6` + `pressure: 10` (GPa) |
| `DNG-mp-20` | `unconditional` | `{}` |
| `DNG-mp-20-Ef` | `property` | `formation_energy_per_atom: -2` (eV/atom) |

MatterGen 的 `elements` 必须是模型支持的非空、无重复元素集合。每个指定元素都要出现，比例可变。`hhi_score` 采用模型原始供应集中度指标，无量纲。CrystalFlow 的 `formula` 保留完整晶胞计量，`Na4Cl4` 为 8 个原子。压力和形成能允许有符号的有限数值，由模型自带的对应标准化器转换。生成压力和弛豫压力独立设置，界面提示差异。上述数值约束仅针对输入，训练数据分布以官方模型为准。

### 每个模型的命令

先定义一次 `sample` 函数，按需执行下方命令。每个模型都有独立的 `模型名.yaml` 和 `模型名-tasks.yaml`，使用前按前述步骤设置路径。

```bash
sample() {
  matcsg run --task-config "examples/generators/$1/$2-tasks.yaml" \
    --num-structures "$3" --workers 1 --omp-threads 2 --candidate-timeout 1200 \
    --run-dir "runs/$2" --output-dir "outputs/$2"
}
sample mattergen mattergen_base 1
sample mattergen mp_20_base 1
sample mattergen chemical_system 2
sample mattergen space_group 1
sample mattergen dft_band_gap 1
sample mattergen dft_mag_density 1
sample mattergen ml_bulk_modulus 1
sample mattergen chemical_system_energy_above_hull 2
sample mattergen dft_mag_density_hhi_score 1
sample crystalflow CSP-mp-20 2
sample crystalflow CSP-mp-calypso-60 2
sample crystalflow DNG-mp-20 1
sample crystalflow DNG-mp-20-Ef 2
```

## 采样参数

深度模型共用 `seed`（默认 2718，整数 0–4294967295）、`sampling_batch_size`（默认 2，正整数）和 `record_trajectories`（默认 `false`）。例如请求 3 个、批量 2，实际采样 2 + 1。无效候选记入结果，系统不会自动补采。

### MatterGen

MatterGen 的完整批次使用指定的 `seed`。若有不满一批的剩余样本，适配器会单独调用采样器，使用 `(seed + 1) mod 2³²`。请求数小于批量时也使用这个种子。复现实验时请保持批量大小和样本数一致。

| 参数 | 默认值 | 作用和约束 |
|---|---:|---|
| `diffusion_guidance_factor` | 2 | 条件引导强度，正数，仅条件模型 |
| `n_steps_corrector` | 1 | 每个扩散步的校正次数，非负整数，0 关闭校正 |
| `position_snr`、`cell_snr` | 0.4、0.2 | 位置和晶胞校正的信噪比，正数 |
| `position_max_step_size`、`cell_max_step_size` | 各 1000000 | 对应校正器的原生步长上限，正数 |

离散扩散步数固定为 1000，批次数由请求数决定。关闭校正时信噪比和步长上限不参与更新。参见 [MatterGen 锁定源码](https://github.com/microsoft/mattergen/tree/92423660a8bd70e83679086e88f88596d484dc16)。

### CrystalFlow

| 参数 | 默认值 | 作用和约束 |
|---|---:|---|
| `ode_steps` | 100 | 正整数，积分步数 |
| `step_lr` | 留空 | 取值 (0, 1]。使用时删去 `ode_steps`，实际步数为 `round(1 / step_lr)`，半整数舍入至偶数 |
| `anneal_coords` | CSP 开，DNG 关 | 坐标退火 |
| `anneal_lattice` | 关 | 晶格退火 |
| `anneal_type` | 关 | 仅 DNG 预测原子类型时可用。`guide_factor` 与 1 的差的绝对值小于 0.0001 时，原生实现跳过该分支，禁止开启 |
| `anneal_slope` | CSP 5，DNG 0 | 退火斜率，非负。使用退火时设置非零值以改变更新强度 |
| `anneal_offset` | 0 | 退火起点，范围 [0, 1] |
| `guide_factor` | 1 | 正数，仅压力和形成能模型 |
| `dataset` | `mp_20` | 仅 DNG 使用的原子数分布，可选 `mp_20`、`alex_20`、`alex_mp_20`、`perov_5` |

原子数分布只决定抽样的晶胞大小。参见 [CrystalFlow 锁定源码](https://github.com/ixsluo/CrystalFlow/tree/9c25ff0245d787efd87c9d1d797a8968443608cc) 和[权重压缩包](https://github.com/ixsluo/CrystalFlow/releases/tag/v1.0.0-alpha.1)。

## PyXtal 1.1.5 三维无机晶体

CPU 环境安装 PyXtal 后可以直接试用[固定岩盐晶胞](../examples/generators/pyxtal-rocksalt.yaml)，也可换用[随机晶格示例](../examples/generators/pyxtal.yaml)。

```bash
matcsg run --generator pyxtal --generator-config examples/generators/pyxtal-rocksalt.yaml \
  --formula NaCl --num-structures 2 --workers 1 \
  --run-dir runs/rocksalt --output-dir outputs/rocksalt
```

| 参数 | 默认值或示例 | 作用和校验 |
|---|---|---|
| `space_group`、`seed` | 表单 225、2718 | YAML 必填，空间群整数 1–230，种子范围同上 |
| `formula_units` | YAML 1，表单 4 | 输入化学式的正整数倍数，保留原子数 |
| `conventional` | `true` | 按所选晶胞计量。设为 `false` 时输入为原胞计量，程序按晶格中心化关系换算 |
| `hall_number` | 可选，示例 523 | 1–530，必须属于所选空间群。设置决定晶轴、原点、位点多重性和分数坐标 |
| `use_asu` | `false` | 在不对称单元内随机采样 |
| `max_count` | 10 | 每个候选的原生构造尝试上限，正整数 |
| `factor` | 1.1 | 正的随机晶胞体积缩放系数。固定晶格时必须省略 |
| `t_factor` | 1 | 正的原子距离容差缩放系数 |
| `symprec`、`angle_tolerance` | 0.01 Å、5° | 空间群识别距离容差为正，角度容差在 (0, 180°] 内 |
| `lattice` | 可选 | `a,b,c` 正值，单位 Å。`alpha,beta,gamma` 在 (0, 180°) 内，体积为正且与 Hall 设置相容 |
| `sites` | 可选 | 按元素列出 `wyckoff` 和可选的 `coords: [x, y, z]` 分数代表坐标。允许仅指定部分元素或位点 |
| `element_pairs` | 可选 | 每行包括 `elements: [Na, Cl]` 和正的 `distance: 2.4`（Å）。该对覆盖默认距离，其余继续使用 `t_factor` |

例如 `NaCl` 乘 4 得到 4 个 Na 和 4 个 Cl，可分别占据 `4a` 和 `4b`。剩余原子必须能分配到可用位点。检查重复占位、代表坐标、周期镜像最短距离、实际组成和**精确**初始空间群。检测到更高空间群也会拒绝，`force_pass` 始终关闭。详见 [PyXtal API](https://pyxtal.readthedocs.io/en/latest/pyxtal.html#pyxtal.pyxtal.from_random)。

## 生成轨迹和排错

开启 `record_trajectories` 后原生中间帧会增加内存和磁盘用量。在实验详情的文件页下载 `<运行目录>/<任务编号>/generation-trajectories/sample-000001.extxyz` 等文件。序号从 1 开始，和弛豫轨迹分开。中间帧可包含高噪声结构，最终结果以导出的 `.cell` 为准。

遇到条件不匹配时，先核对权重目录名、任务模式和列名。遇到摘要错误时，检查官方权重、配置、标准化器及适配器版本，避免修改已冻结运行引用的资源。有效候选少于请求数时，在 `generation.log` 和准备记录中查看各样本原因。
