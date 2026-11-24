# P4 独立环境与模型准备记录

**MatterGen 和 CrystalFlow 的独立 uv 环境、完整权重、依赖检查和 CPU 模型加载已完成；尚不能宣称已成功生成结构。**
真实 Slurm GPU 请求因节点繁忙失败，四种模式实际均生成 0 条。当前状态是“准备完成、GPU 生成验收受阻”，不是 P4 全部通过。
本次只准备官方项目及原生 API 验收，不安装 CryoXplorer Adapter，不修改业务代码。

## 路径和版本

| 项目 | 源码及模型根目录 | uv 环境 | 固定源码提交 | Python |
| --- | --- | --- | --- | --- |
| MatterGen | `/home/taokuijun/packages/mattergen` | `/home/taokuijun/packages/.mattergen` | `92423660a8bd70e83679086e88f88596d484dc16` | 3.10.18 |
| CrystalFlow | `/home/taokuijun/packages/crystalflow` | `/home/taokuijun/packages/.crystalflow` | `9c25ff0245d787efd87c9d1d797a8968443608cc`（v1.0.1） | 3.11.13 |

开始检查时两个源码目录为空、两个环境不存在，因此没有覆盖既有源码或环境。
uv 为系统已有的 0.8.3。项目基线为 `82c7fdeb7fad3717b6c9741215f7c8a7d32afb60`。
原有未跟踪的 `reports/design/P4/` 保留。所有命令使用 uv，没有执行 Conda 或直接使用 pip。

## 已验证权重

| 模型 | 大小（bytes） | SHA256 | 状态 |
| --- | ---: | --- | --- |
| MatterGen mattergen_base | 461370350 | `81668ee12afc1ee1b037f362420730de3460bfd2d36e547585fdcb911a3dfdef` | 实际下载，大小及摘要与固定提交 LFS 指针一致 |
| MatterGen chemical_system | 512404276 | `4ad21d977c2b776a31c92498c4d1c88d3e1e286deeb941e997af8e082310b80e` | 实际下载，大小及摘要与固定提交 LFS 指针一致 |

两份 MatterGen 文件位于 `checkpoints/<模型名>/checkpoints/last.ckpt`，已替换新克隆中的 LFS 指针。
官方配置保留原样。机器缺少 Git LFS，实际文件从固定提交的官方 media.githubusercontent.com 获取。
详细证据见 [mattergen-assets.json](mattergen-assets.json)。校验成功不等于已完成模型加载及推理。

CrystalFlow 已从[官方 Release](https://github.com/ixsluo/CrystalFlow/releases/tag/v1.0.0-alpha.1)获取
`ckpt-v1.0.0.zip`。发布大小为 882862517 bytes，摘要为
`e0fa32e383d46f8d051859d90e3a11313970cabca2b0688ac9d4ed6e0156d728`。
实际 ZIP 大小、SHA256 及全部成员的 CRC 均验证通过，已改名为 `ckpt-v1.0.0.zip`。
只提取 `ckpt-v1.0.0/CSP-mp-20` 与 `ckpt-v1.0.0/DNG-mp-20`；其他模型不解压。

| CrystalFlow 模型 | 唯一 checkpoint | 大小（bytes） | SHA256 |
| --- | --- | ---: | --- |
| CSP-mp-20 | `epoch=2462-step=261078.ckpt` | 226249798 | `b08366eb04d47698da7ea09dbccb1c4a1304a4c3f506fdc1d8c294910ade6dc2` |
| DNG-mp-20 | `epoch=2694-step=72765.ckpt` | 226013736 | `abd359240252e6b2fe1740f006b6d80ee6df2f4b11a60f7030f4c9a75f617780` |

各目录均有 `hparams.yaml`、`lattice_scaler.pt`、`prop_scalers.pt`、`prop_scaler.pt`。
配置及 scaler 的逐文件摘要见 [assets.json](assets.json) 和 [config-hashes.json](config-hashes.json)。
ZIP 摘要与官方 release 的 digest 对照；解压文件的摘要是本地实测，用于后续追溯，不冒充官方独立签名。

## 安装与加载检查的实际结果

| 项目 | 实际安装组合 | 验证结果 |
| --- | --- | --- |
| MatterGen | Torch 2.2.1+cu121；torch-geometric 2.8.1；scatter 2.1.2、sparse 0.6.18、cluster 1.6.3 的 pt22cu121 wheel；pytorch-lightning 2.0.6；NumPy 1.26.4；ASE 3.25.0；pymatgen 2024.10.29；Hydra 1.3.1 | 关键库导入成功，原生 `generate.main` 导入成功；uv 检查 264 包，无依赖冲突 |
| CrystalFlow | Torch 2.3.1+cu121；torch-geometric 2.5.3；pyg-lib 0.4.0 及 scatter/sparse/cluster/spline-conv 的 pt23cu121 wheel；lightning 2.3.2；NumPy 1.26.4；ASE 3.29.0；pymatgen 2026.10.24；Hydra 1.3.8；finetuning-scheduler 2.3.3 | 关键库及原生 CSP/DNG 入口导入成功；官方源码 editable 安装成功；uv 检查 183 包，无依赖冲突 |

完整版本清单见 [MatterGen freeze](mattergen-freeze.txt)、[CrystalFlow freeze](crystalflow-freeze.txt)，
导入路径、版本与 CUDA 编译版本见对应 `*-environment.json`。两个 Torch 均为 CUDA 12.1 编译版；
这不代表当前登录节点有可用 CUDA GPU。
CrystalFlow 环境另有依赖自动解析出的 `pytorch-lightning 2.6.6`；上游模型实际 `import lightning as pl`，使用的是 2.3.2。
MatterGen 官方依赖没有要求 `pyg-lib` 本体，因此该环境没有额外安装它；实际所需三个扩展导入通过。

CPU 检查仅实例化模型、加载真实权重并检查配置，不调用 `sample` 或 `forward`：

| 模型 | 实际检查 | 实测耗时 |
| --- | --- | ---: |
| MatterGen base | 官方 `load_model_diffusion`，strict=True，281 个状态张量，无缺失/额外键，CPU | 16.35 s |
| MatterGen chemical_system | 同上，303 个状态张量，无缺失/额外键，CPU | 15.49 s |
| CrystalFlow CSP | 官方 `load_model(load_data=False)`；逐项比较 checkpoint 和加载后模型的键、形状、数值，差异均为空；pred_type=False | 35.12 s |
| CrystalFlow DNG | 同上，差异均为空；pred_type=True | 34.73 s |

CrystalFlow 三类 scaler 均实际加载，检查其 means/stds 的形状及有限性。
属性 scaler 为标量，晶格 scaler 维度以 `crystalflow-*-load.json` 的实测记录为准；
无属性引导的本次采样调用不对属性条件执行 transform。
checkpoint 提示由 Lightning 2.4.0 生成，高于安装的官方示例 2.3.2。
当前加载检查通过，不能因此断言 GPU 采样完全兼容；该警告是待真实推理验证的风险。

## 网络与安装问题

1. MatterGen 初次 uv 安装下载 matplotlib 超时；CrystalFlow Torch 安装下载 cusparse 超时。
2. 设置 `UV_HTTP_TIMEOUT` 并复用已有缓存重试，没有修改系统或其他环境。
3. MatterGen 详细日志确认系统默认 PyPI 源为清华镜像，并长时间等待索引重新验证。
   本次命令显式指定官方 PyPI，保留上游 Torch/PyG 配置；没有修改全局 uv 配置。
4. CrystalFlow CUDA 依赖下载出现 broken pipe；checkpoint ZIP 出现 HTTP/2 stream 中断。
   ZIP 改用 HTTP/1.1 和 `--continue-at -`，保留部分文件。
5. 最初 curl 的总超时和自动重试会导致从头下载，已经停止这三个本次下载进程并改用断点续传。
   原始进度与错误日志均保留，没有掩盖首次失败。

6. CrystalFlow 的普通 `--find-links` 安装选择了源码分发，构建隔离环境报缺少 torch。
   没有关闭构建隔离或本地编译；改为官方索引中精确的 cp311/pt23cu121 二进制 wheel，安装成功。
7. 登录节点导入 Torch/PyG 出现 `Can't initialize NVML`；没有以此开启 CPU 采样或绕过正式分配。
   旧版 Lightning 的 pkg_resources 弃用警告已留在日志，环境使用 setuptools<81。

日志及已执行命令见 [commands.md](commands.md)。不修改全局镜像、Core 环境或上游依赖声明。

## GPU 条件与真实生成

当前会话未获得 Slurm GPU 分配，因此没有在登录节点运行推理。
只读检查显示 A5000/A6000/4090 均已占用。`sbatch --test-only` 返回：

| 请求 | 调度器当时预估 | 是否实际提交 |
| --- | --- | --- |
| gpu:a6000:1，4 CPU，20G，30 分钟 | 2026-11-21 03:28:58 | 否 |
| gpu:4090:1，同上 | 2026-11-19 05:28:21 | 否 |
| gpu:a5000:1，同上 | Requested node configuration is not available | 否 |

时间是调度器预测，不是保证。`--test-only` 显示的 Job 号码不代表已创建排队任务。
没有使用 5090/PRO6000 运行旧版 cu121 Torch，以免引入额外架构兼容问题。

**实际分配尝试：** 环境检查后执行下列正式请求，5 秒内无法分配就结束：

```bash
srun --partition=gpu --gres=gpu:4090:1 --cpus-per-task=4 --mem=20G --time=00:30:00 \
  --immediate=5 --job-name=p4-native-generation \
  bash /home/taokuijun/cryoxplorer/reports/preparation/p4-20261118/gpu-tests.sbatch
```

退出码 1，日志为 `job 628185 queued and waiting for resources` 随后
`Unable to allocate resources: Requested nodes are busy`，没有执行 Python 生成脚本。
后续 `squeue -h -u taokuijun` 返回空，确认未留下排队任务。
原始记录见 [gpu-immediate-attempt.log](gpu-immediate-attempt.log)。

| 模式 | 计划请求数 | 当前真实生成数 | 当前结论 |
| --- | ---: | ---: | --- |
| MatterGen unconditional | 2 | 0 | 未执行真实推理 |
| MatterGen chemical_system，Li–O | 2 | 0 | 未执行真实推理 |
| CrystalFlow CSP，Na4Cl4 | 2 | 0 | 未执行真实推理 |
| CrystalFlow DNG，mp_20 先验 | 2 | 0 | 未执行真实推理 |

没有实测 GPU 型号、推理耗时、显存或产物，不用环境探测和脚本语法检查冒充真实生成。

## 后续复测

环境及完整资产校验已经完成。使用正式可分配的兼容 GPU 复测：

```bash
cd /home/taokuijun/cryoxplorer
# 先确认依赖、assets.json 和模型目录；以下才是真实提交：
sbatch --gres=gpu:4090:1 reports/preparation/p4-20261118/gpu-tests.sbatch
```

脚本只申请一张 GPU，四种模式依次运行；分别保留退出码和日志。
每种模式输出到 `gpu-JOB_ID/MODE/`，不会写入模型目录。
`verify_generation.py` 直接调用上游 API，不是 Adapter：
MatterGen 使用 `mattergen.scripts.generate.main`、1000 步原始采样及关闭轨迹；
CrystalFlow 使用原生 `SampleDataset`、`load_model` 和 `diffusion`、100 步，串行转换端点。
脚本先验证实际 CUDA 分配及权重键和值，再检查 2 条结构的组成、非空原子、有限晶格和坐标、
正体积及 CIF 回读；化学系统要求实际元素集合恰好为 Li/O，CSP 要求 Na/Cl 各 4 个。
关闭轨迹记录，不启动任何后续弛豫。CIF 核对允许笛卡尔取向和位点排列变化，
比较晶格度量、物种及周期分数坐标，不把文件格式引入的重排误判为结构改变。
四个 Python 文件的语法检查与 Slurm 脚本的 `bash -n` 已通过；GPU 脚本尚未获得运行资源。
有任何模式失败时脚本最终返回非零，同时继续记录其余模式结果。

## 修改范围

CryoXplorer 只新增本报告目录内的独立验证脚本、命令记录、版本快照、资产清单和日志。
可复用 Python 验证脚本共 4 个、308 行，Slurm 验收脚本 29 行；业务代码新增/删除均为 0 行。
各文件增减和大小见 [changed-files.csv](changed-files.csv)，原始日志和机器可读快照另行保留。
`src/`、运行配置、项目依赖声明、历史实验和原有 `reports/design/P4/` 均未改动。
没有创建 Adapter，也没有启动 CryoXplorer Workflow、弛豫、DFT 或训练。

指定 packages 目录中新建两个 uv 环境、两个官方源码仓库及所需官方资产。
上游 Git 跟踪文件的变化只有 MatterGen 两个 134-byte 指针被真实权重替代；
源码安装生成的 egg-info、下载 ZIP 和提取模型是新增安装产物，未修改科学算法。

## Adapter 准入

**尚未满足。** 环境安装、完整资产和 CPU 配置/权重加载检查均已通过；
四种模式的真实小样本生成及磁盘结构回读尚无运行证据。
下一步是获得兼容 GPU 的正式分配并运行已保存脚本，核查每种模式的退出码、2 条实际结构及结果 JSON。
GPU 不可立即分配是当前阻碍；Lightning 版本警告和 GPU 扩展/驱动兼容性仍需实跑确认。
本次不提前实施 P4-B 接入，不把安装成功当成科学生成验收通过。
