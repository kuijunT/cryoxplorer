# P4 三个 Generator 接入：实际交付与验证

**本次完成了 PyXtal 接入，已经可以通过 `cryox run` 在 CPU 上真实生成结构、交给 AP 弛豫并恢复任务。**
MatterGen 和 CrystalFlow 的环境、权重及此前的 CPU 模型加载检查已具备，但本次正式 GPU 分配仍失败，
因此没有通过原生生成前置验收，也没有提前实现或注册它们的 Adapter。**P4 整体尚未完成，不能将 C1 成功视为三个后端全部可用。**

这样修改是为了让指定组成和空间群的随机结构直接进入现有工作流；新增的是 PyXtal 调用和检查，
不是新的调度、保存或恢复系统。原有 AIRSS、TCSP 的执行路径不变。

## 1. 三个后端分别处于什么状态

| 阶段 | 当前 CLI 可用性 | 真实验证 | 未完成事项 |
| --- | --- | --- | --- |
| C1 PyXtal | **可用：formula，CPU** | 3 个 Na4Cl4 CELL 均为 8 原子、225 群；相同 seed 重复一致；CLI、任务身份、恢复通过；单候选真实 AP 弛豫收敛 | 其他空间群/组成尚未逐一实测，不保证每次构造成功 |
| C2 MatterGen | **未注册，不可通过 cryox 调用** | 既有环境导入本次复核通过，权重/config 摘要及源码提交一致；先前严格 CPU 加载通过 | unconditional 和 chemical_system 原生 GPU 生成、Adapter、CLI 和弛豫验收均未完成 |
| C3 CrystalFlow | **未注册，不可通过 cryox 调用** | 既有环境导入本次复核通过，CSP/DNG 权重、config、scaler 摘要及源码提交一致；先前 CPU 权重逐项检查通过 | CSP 和 DNG 原生 GPU 生成、Adapter、CLI 和弛豫验收均未完成 |

依据为已批准的 `reports/design/P4/P4-plan.md`、`P4-analysis.md`，以及当前源码。
工作树基线 `82c7fdeb7fad3717b6c9741215f7c8a7d32afb60`；原有未跟踪的 P4 设计和准备报告保留原样。

## 2. PyXtal 实现及实际结构

PyXtal 仍使用自己的原生 `from_random` 算法和对称性表。CryoXplorer Adapter 只处理：

- 固定晶胞计数：原始 formula 的正整数原子数乘以 `formula_units`，不先约分。
- 必填空间群和 seed；默认一个构造请求，`max_count=10`，每个任务共用一个 NumPy RNG。
- 每个请求最多调用上游构造一次；搜索耗尽、错误组成、群号偏离和识别失败分别记录原样本序号。
- 按 `symprec=0.01 Å`、角度容差 `5°` 严格检查实际空间群，偶然出现更高群也拒绝。
- 有效候选交给既有 CELL exporter。非空短池沿用 `inputs_exhausted`；全空明确失败，不无限补采。
- 保存 PyXtal 版本并散列 Adapter、上游 Python 实现、对称性/元素表及安装元数据，共 84 个文件。

请求数、构造出的有效端点数与接受数不是同一指标。`generated_count` 统计上游返回 valid 的端点，
包含之后因组成或空间群被拒绝的端点；`candidate_errors` 列出被拒绝/未构造成功的请求序号。
最终是否收敛仍以 Records 为准。

### 真实 CPU 结果

测试输入为 NaCl × 4、空间群 225、seed 2718，三个 CELL 回读结果：

| 样本 | 晶胞计数 | 原子数 | 空间群 | 体积（Å³） |
| --- | --- | ---: | ---: | ---: |
| 1 | Na4Cl4 | 8 | 225 | 139.285468 |
| 2 | Na4Cl4 | 8 | 225 | 263.909972 |
| 3 | Na4Cl4 | 8 | 225 | 148.790157 |

重复采样逐项比较晶格和周期坐标，绝对误差阈值 1e−8，通过；NaCl × 1 的 225 群重数不兼容负例明确失败。
另一个 task YAML 使用原始 `Na4Cl4` 和 `formula_units=1`，实际输出仍为 8 原子，证明没有传成 NaCl 两原子模型输入。
CLI 的三候选纯生成任务检查了 status、公开路径及 resume，恢复后生成日志和已提交数量不变。

单候选真实 AP/Symmetrix CPU 弛豫使用本地 `2023-12-03-mace-128-L1_epoch-199.model`、FIRE、
fmax=0.1 eV/Å、最大 200 步。实际 **4 步收敛**，末步 fmax=0.061649，晶胞总能量 −27.055159 eV，
候选 AP 实测耗时 18.46 秒。这是一次执行验证，不是通用性能或预测成功率结论。
结果 RES 用项目已有读取函数回读，组成及文件摘要正确。

保存的三份 CELL、RES、终态 JSON 和原始来源/摘要见 [native-evidence.json](native-evidence.json)。
这些是证据副本，不是迁移后的可恢复任务。真实运行均在 `/tmp` 的独立测试目录内完成。

## 3. 环境、模型及 GPU 阻碍

| 项目 | 实际环境 | 固定版本/模型 |
| --- | --- | --- |
| Core / PyXtal | `/home/taokuijun/.Structure-search`，Python 3.12.9 | PyXtal 1.1.5；NumPy 2.4.4；spglib 2.6.0；pymatgen 2025.10.7；ASE 3.26.0 |
| MatterGen | `/home/taokuijun/packages/.mattergen`，Python 3.10.18 | 提交 `92423660a8bd70e83679086e88f88596d484dc16`；Torch 2.2.1+cu121；PyG 2.8.1；mattergen_base、chemical_system |
| CrystalFlow | `/home/taokuijun/packages/.crystalflow`，Python 3.11.13 | 提交 `9c25ff0245d787efd87c9d1d797a8968443608cc`；Torch 2.3.1+cu121；PyG 2.5.3；CSP-mp-20、DNG-mp-20 |

PyXtal 预检和正式安装均使用 uv，仅新增 pyxtal、pyocse、lxml、toml、vasprun-xml、xmltodict 六个包，
没有升级已有包。最终 `uv pip check` 检查 Core 287 包无冲突，完整版本见 [core-freeze.txt](core-freeze.txt)。
两个外部环境没有改动，本次 `-I` 导入检查均通过，记录的依赖版本与前次准备完全一致。
权重、配置、scaler 的大小和 SHA256 全部重新核对通过，见 [verified-assets.json](verified-assets.json)。

| 权重 | 大小（bytes） | SHA256 |
| --- | ---: | --- |
| MatterGen base | 461370350 | `81668ee12afc1ee1b037f362420730de3460bfd2d36e547585fdcb911a3dfdef` |
| MatterGen chemical_system | 512404276 | `4ad21d977c2b776a31c92498c4d1c88d3e1e286deeb941e997af8e082310b80e` |
| CrystalFlow CSP | 226249798 | `b08366eb04d47698da7ea09dbccb1c4a1304a4c3f506fdc1d8c294910ade6dc2` |
| CrystalFlow DNG | 226013736 | `abd359240252e6b2fe1740f006b6d80ee6df2f4b11a60f7030f4c9a75f617780` |

本次依次尝试正式 Slurm 请求一张 4090、一张 A6000，每次 4 CPU、20G、30 分钟上限、5 秒即时分配等待。
Job 628230、628232 均退出 1：`Unable to allocate resources: Requested nodes are busy`。
生成脚本根本没有启动，四种深度模型模式实际生成数均为 0；没有实测 GPU 推理耗时、显存或产物。
最终 squeue 为空，没有遗留排队任务；没有在登录节点或改用不兼容的新 GPU 强行推理。
原始日志为 `gpu-4090-attempt.log`、`gpu-a6000-attempt.log`。

CrystalFlow checkpoint 与已安装 Lightning 的版本警告仍待真实采样验证，未通过升级或改算法绕过。
获得兼容 GPU 后重试本目录 `gpu-tests.sbatch` 的原生脚本；完整命令见 [commands.md](commands.md)。
每种模式独立通过前置验收后，才能实施并注册其 Adapter。

## 4. 测试结果与兼容性

| 验证 | 实际结果 | 性质 |
| --- | --- | --- |
| 实施前六个受影响测试文件 | 80 passed，75.71 s | 现有接口基线，包含 fake/mock |
| 新增 PyXtal 单元测试 | 38 passed，最终 4.17 s | fake sampler；真实 CELL、对称性及 Workflow 验证 |
| PyXtal 显式 CPU/AP 集成 | 4 passed，28.73 s | 真实 PyXtal、CLI、恢复、原生 AP/Symmetrix CPU |
| 全部测试 | **589 passed，8 skipped，0 failed，306.86 s** | 常规回归；原生集成开关显式关闭 |
| GPU 原生生成 | 未执行 | 正式资源分配失败，不计作通过 |
| 文档/CLI/依赖 | 检查通过 | CLI help、链接、diff 空白检查、uv pip check |

38 项新单测已经包含在全量 589 项通过数中，不能相加为额外通过数。
全量的 8 个跳过项为 4 个原有原生集成用例和 4 个新 PyXtal 用例；后者已在独立 opt-in 命令中实际通过。
没有为失败测试增加 skip/xfail 或放宽业务断言。
全量的两个警告来自既有 CIF 精度修正和 TCSP 错误物种替换负例，见原始日志。

新增测试覆盖默认数量、seed/RNG、原始计数、配置边界、部分/全部失败、识别异常、资源变更，
以及 formula/task × 纯生成/fake 弛豫四种组合的冻结、重复运行与损坏拒绝。
原有取消/超时/后代清理、Records/事务恢复、AIRSS Seed、TCSP Candidates、本地/模拟 Slurm、
Matching/Selection 等测试均包含在全量回归中。没有重新执行真实 AIRSS/TCSP 大规模推理或真实 Slurm 完成作业。

开发中的初次单元测试因错误传入 freeze_candidates 路径失败；新增原生测试先后误用了可选 extxyz 字段和
通用 ASE RES 读取器。均修正为当前公开接口，应用实现未因这些错误而改动。初次日志保留，最终日志以 `*-final.log` 为准。

## 5. 使用和修改范围

```bash
# 从项目根目录，在 Core Python 环境中安装可选包：
uv pip install -e '.[pyxtal]'
cryox run --generator pyxtal --generator-config examples/generators/pyxtal.yaml \
  --formula NaCl --num-structures 3 --run-dir runs/pyxtal-nacl --output-dir outputs/pyxtal-nacl
cryox status runs/pyxtal-nacl --json
cryox resume runs/pyxtal-nacl
```

例子使用新目录，不隐式覆盖或恢复旧任务。可选弛豫命令见 [usage](../../../docs/usage.md#pyxtal)。
不提供伪装成可运行的 MatterGen/CrystalFlow CryoX CLI 示例；这两个名称目前不是 Registry 选项。

业务及用户文档共 **13 个文件，新增 568 行、删除 1 行**（不含本报告、复制的验收脚本和运行日志）：

| 文件 | 新增 | 删除 | 用途 |
| --- | ---: | ---: | --- |
| src/cryoxplorer/generation/pyxtal.py | 122 | 0 | 原生 API 调用、计数/空间群检查、资源声明 |
| src/cryoxplorer/generation/registry.py | 1 | 0 | Candidates 延迟注册 |
| pyproject.toml | 1 | 0 | 可选依赖 |
| tests/unit/test_pyxtal_adapter.py | 219 | 0 | 38 项回归断言 |
| tests/integration/test_pyxtal_workflow.py | 106 | 0 | 4 项显式原生测试 |
| examples/generators/pyxtal.yaml | 9 | 0 | 可运行的 NaCl 配置 |
| README.md | 4 | 0 | 可用功能及阻碍 |
| docs/installation.md | 22 | 0 | uv 安装及环境边界 |
| docs/usage.md | 43 | 0 | 命令、完整计数、短池和恢复语义 |
| docs/generator-contract.md | 8 | 0 | PyXtal Candidates 合同 |
| docs/architecture-evolution.md | 9 | 0 | 模块边界记录 |
| docs/module-change-history.md | 11 | 0 | 行为及兼容性记录 |
| docs/references.md | 13 | 1 | PyXtal 归属与原始论文引用 |

机器可读增减见 [changed-files.csv](changed-files.csv)。运行证据和可复现命令放在本报告目录。
Core Python 业务代码实际仅新增 Adapter 122 行及 Registry 1 行，没有更改 CLI、Workflow、AP、Records、Frozen、Runtime 或 Bridge。

**必要性审查：** 重用现有 P1/P2/P3；没有复制上游算法，没有新增调度器、阶段状态机、进程管理或第二套保存机制。
P4 计划中的外部小包、共享外部 CELL 写函数和 `requires_external_python` 校验，因深度模型前置验收未通过而暂不添加，
避免无使用者的 Core 改动。原有两套生成协议、旧配置有效参数、目录格式和提交语义保留。
所有历史数据、Records、模型和原有报告均未修改；本次新安装的 PyXtal 以及新增测试结果已明确列出。
