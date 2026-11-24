# P4 续作：MatterGen 与 CrystalFlow 已接入

**两个 Generator 现在可以通过 CryoXplorer CLI 真实生成结构，并复用已有保存和恢复功能。**
MatterGen 开放 unconditional、chemical_system；CrystalFlow 开放完整晶胞组成 CSP、unconditional DNG。
原生模型验证、实际 CLI 生成、恢复及小规模 AP 弛豫均有运行证据；不是以模拟测试代替真实模型。
此前 PyXtal 的实现保持不变，因此三个 Generator 均已有可用入口。

接入的目的，是把模型的未弛豫结构交给同一套工作流。没有接入上游训练、评价或弛豫系统，
也没有重写 Workflow 或增加调度器。模型算法仍属于原项目团队，CryoXplorer 提供调用、检查和工作流适配。

**一个已发现的限制：固定 seed 不保证新的 GPU run 产生完全相同的候选。**
本次纯生成与带弛豫运行使用相同 seed/批大小，但初始端点不一致；未隔离具体原因，不能据此归因为某一个库。
冻结后 resume 则确实复用原始候选，不重新采样。严格的跨 run/跨物理 GPU 重现性尚未建立。

## 1. 先用原项目生成，再接入

正式 Slurm Job **628579** 获得 RTX 4090；驱动 610.43.02、CUDA UMD 13.3，两个 PyTorch 都是 cu121 编译版。
GPU 信息与四个结果 JSON 保存在 [原生验收目录](../p4-20261119/gpu-628579)。
所有 checkpoint 在前次准备中已通过官方 SHA256 验证，没有重新下载或覆盖。

| 原生模式 | 实际结构数 | 进程内耗时（s） | PyTorch 峰值分配（MiB） | 结果 |
| --- | ---: | ---: | ---: | --- |
| MatterGen unconditional | 2 | 56.81 | 538.96 | 组成、有限晶胞/坐标、CIF 与 extxyz 回读通过 |
| MatterGen chemical_system，Li–O | 2 | 57.67 | 675.85 | 实际元素集合恰好 Li/O，回读通过 |
| CrystalFlow CSP，Na4Cl4 | 2 | 34.33 | 297.49 | 每条 Na/Cl 各 4 个，回读通过 |
| CrystalFlow DNG，MP-20 先验 | 2 | 30.94 | 297.16 | 真实端点与磁盘结构通过 |

耗时包含脚本导入、加载与检查，不是纯采样速度；Torch 峰值分配不是整张 GPU 的总显存占用。
模型输出检查只证明交付结构可解析，不证明所有无条件样本化学稳定或是基态。

## 2. CryoXplorer 真实运行结果

Job **628582** 从四个 task YAML 分别通过 `cryox run` 调用现有 Bridge，均请求 N=3、batch=2：

| 模式 | 提交候选 | Records 状态 | 恢复 |
| --- | ---: | --- | --- |
| MatterGen unconditional | 3 | GENERATED ×3 | 成功，无重新采样 |
| MatterGen chemical_system | 3 | GENERATED ×3；Li4O4、Li9O3、Li14O4 | 成功，无重新采样 |
| CrystalFlow CSP | 3 | GENERATED ×3；均为 Na4Cl4 | 成功，无重新采样 |
| CrystalFlow DNG | 3 | GENERATED ×3；保存各自实际组成 | 成功，无重新采样 |

每个生成日志只有两次进程启动：一次外部采样、一次 Core 校验。恢复后没有额外准备进程。
12 个公开 CELL 全部回读，详情见 [cli-evidence.json](cli-evidence.json)。
MatterGen 的整批和余批使用不同的确定子种子，N=3 的调用参数为 (2×1, seed=2718)、(1×1, seed=2719)。
这项参数合同也有单元测试，不通过截取过量采样或补采隐藏错误。

Job **628589** 另测了直接入口：`--generator crystalflow --formula Na4Cl4`，没有传 num-structures。
实际默认交付 1 个八原子结构；任务目录名是约化式 NaCl，但模型收到并保留 Na4Cl4，
见 [shortcut-evidence.json](shortcut-evidence.json)。

### 统一 AP 弛豫与恢复

Job **628587** 分别对 chemical_system、CSP 使用新 run，生成三条后交给既有 AP/Symmetrix CPU 后端。
使用本地 MACE 模型 `2023-12-03-mace-128-L1_epoch-199.model`、FIRE、fmax=0.1、最大 200 步。

| 模式 | 实际计数 | 弛豫终态 | 恢复 |
| --- | --- | --- | --- |
| MatterGen chemical_system | Li6O2、Li6O6、Li12O6 | CONVERGED ×3 | 生成日志摘要不变 |
| CrystalFlow CSP | Na4Cl4 ×3 | CONVERGED ×3 | 生成日志摘要不变 |

已核对终态记录及结果文件存在，见 [relax-evidence.json](relax-evidence.json)。
该文件同时保留了与纯生成 run 的初始 CELL 比较：MatterGen 三条的元素计数发生变化；
CSP 的物种顺序相同，但周期分数坐标最大分量差约 0.009–0.024，晶格矩阵最大分量差约 0.005–0.011 Å。
这不是严格重复通过的结果，不将随机种子参数传递正确等同于逐位复现。
真实 AP 小样本只覆盖 chemical_system 和 CSP；unconditional/DNG 的任意组成弛豫没有逐一验证。

## 3. 环境及模型版本

| 项目 | Python 环境 | 固定源码 | 资源 |
| --- | --- | --- | --- |
| MatterGen | `/home/taokuijun/packages/.mattergen`，Python 3.10.18，Torch 2.2.1+cu121 | `92423660a8bd70e83679086e88f88596d484dc16` | mattergen_base、chemical_system |
| CrystalFlow | `/home/taokuijun/packages/.crystalflow`，Python 3.11.13，Torch 2.3.1+cu121 | `9c25ff0245d787efd87c9d1d797a8968443608cc` | CSP-mp-20、DNG-mp-20；三个 scaler |

前次的 [资产摘要](../p4-20261119/verified-assets.json) 和环境记录沿用不变。
本次只用 uv 给两个环境各安装一个本地 `cryoxplorer-generators==0.1.0`，没有安装 Core 或升级科学依赖。
最终 `uv pip check` 分别检查 265、184 个包，无冲突。
轻量包导入及实际调用均在独立 Python 的 `-I` Bridge 下完成，Core 不导入模型/Torch。

模型配置声明 `source_root`、`model_dir`、`environment_file`。这些文件和实际使用的源码属于冻结资源；
外部运行时核对版本清单和安装的 Adapter 源文件字节，资源摘要由原有 Bridge/冻结机制验证。
CrystalFlow 原 loader 的 strict=False 不被视为完整加载证据：运行端逐项比较权重键和值，并检查 scaler 均已加载。
其 Lightning 版本警告仍保留，但这次已经实测成功采样，而不只是成功 import。

## 4. 修改了什么，为什么需要

- 新增三个 Core 模块：MatterGen 条件/配置、CrystalFlow 完整计数/配置，以及共享本地资源检查。
- 新增独立轻量包：两个原生 API 调用模块、一个共用 CELL 写函数和一个环境清单生成脚本。
  外部环境不能安装 Python ≥3.12 的整个 Core；这个共享 CELL 写函数维持相同精度和往返校验。
- Registry 增加两个 Candidates 条目及默认 False 的 `requires_external_python` 字段。
- Runtime 增加五行通用预检：replay 之后检查模式支持和必需的外部解释器。
  [修复前日志](preflight-before.log) 中两个测试实际失败，证明原先会漏过这两种错误。
- 复用同一 prepared.json、发布事务、锁、进程监督和终态记录；没有更改 Workflow、AP、Records、Frozen、Bridge 消息格式或 schema。

文件清单及行数见 [changed-files.csv](changed-files.csv)：`added_vs_HEAD/removed_vs_HEAD` 包含此前 C1；
`net_lines_since_C1` 列区分本轮净变化，不能把此前 PyXtal 代码再次算成这轮新增。
README、安装/使用指南、Generator 合同、架构记录、模块变更记录和第三方引用已按实际可用模式更新。
较早报告保留其当时 GPU 受阻的历史结论，当前状态以本报告和真实结果为准。

## 5. 验证、使用及实际限制

| 验证 | 实际结果 |
| --- | --- |
| 修复前预检负例 | 2 项失败，原因均为没有抛出应有错误；证据保留 |
| 预检与现有 Runtime/外部进程专项 | 49 passed，38.75 s |
| 扩展后的新单元文件 | 10 passed，3.61 s |
| 全量回归 | **599 passed，8 skipped，0 failed，312.38 s** |
| 原生 GPU | 四种模式均通过，各 2 条 |
| 真正 CLI/Bridge | 四种模式均通过，各 3 条，并成功恢复 |
| 真正 AP | chemical_system/CSP 各 3 条均收敛 |
| 直接 formula 入口 | 默认 1 条 Na4Cl4，完整计数通过 |

49 项专项和 10 项新测试已包含在全量中，不相加。8 个跳过项是常规回归关闭的显式原生集成，
不是为了回避失败；实际 GPU/API/CLI 作业另列。原有 AIRSS/TCSP、PyXtal、P0–P3、取消与恢复、
匹配/筛选测试均通过。真实 Slurm 验证使用分配内的本地 executor，不冒充完成了 Slurm array 全链路验收。
真实取消模型采样没有执行；进程清理/取消使用既有 fake sampler 回归验证。

安装、资源 YAML、任务 YAML 和命令见 [用户指南](../../../docs/usage.md#external-model-generators) 及 [commands.md](commands.md)。
当前目录的 `mg-base-task.yaml`、`mg-chemical-task.yaml`、`cf-csp-task.yaml`、`cf-dng-task.yaml` 是本地实测配置。
例如，在正式 GPU 分配内从项目根目录使用新的输出目录：

```bash
cryox run --task-config reports/implementation/p4-deep-generators-20261119/mg-base-task.yaml \
  --num-structures 3 --workers 1 --omp-threads 2 --run-dir runs/mg-new --output-dir outputs/mg-new
cryox status runs/mg-new --json
cryox resume runs/mg-new
```

GPU 跨 run 的严格复现性、其他 checkpoint/平台以及大规模性能不在本次已验证结论中。
本次使用 source-checkout/editable Core，外部源码声明依赖仓库中的 external/generators；非 editable Core wheel 部署未验证。
没有使用 MatterGen 固定 formula、任意物性/空间群条件或 CrystalFlow 化学系统条件冒充已实现能力。
checkpoint 不随项目再分发，特别是 CrystalFlow 权重的独立再分发许可仍需另行确认。
所有计算是新的受控 run；历史结构、JSON、权重及先前报告内容均未覆盖。
