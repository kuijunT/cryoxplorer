# CryoXplorer

当前开发目录：`/home/taokuijun/cryoxplorer`。Python 包名仍为 `cryoxplorer`，命令仍为 `cryox`。
原 `/home/taokuijun/airss-benchmark` 保留历史实验及报告，新任务使用新目录；不要批量改写旧记录中的路径。

CryoXplorer 提供晶体结构 benchmark 构建、AIRSS 候选生成、结构弛豫、低能筛选、参考结构匹配和 Slurm
任务管理。安装后统一使用 `cryox` 命令：

```bash
python -m pip install -e .
cryox --help
```

## Benchmark 构建命令

使用 `cryox benchmark` 从 Materials Project 或本地 CSV 构建结构 benchmark：

```bash
source /home/taokuijun/.Structure-search/bin/activate
python -m pip install -e .

export MP_API_KEY="<your-api-key>"
cryox benchmark --source mp --dataset crystal_bench_v1 --levels L1 L3 L5 L8 --per-level 200

cryox benchmark --source csv --input structures.csv --dataset local_bench --levels L1 L3 L5 L8 --per-level 200
```

参考 CIF 按难度写入 `data/benchmark/<dataset>/references/<level>/`，对应的分级 CSV 写入
`data/benchmark/<dataset>/csv/`。使用 `cryox benchmark --help` 查看全部参数。

默认不指定 `--levels` 时，无论输入来源是 Materials Project 还是 CSV，都会保留分析后的全部有效结构，按
`complexity_score` 从低到高尽可能平均分成 `L1.csv`、`L3.csv`、`L5.csv` 和 `L8.csv`。显式指定 `--levels` 后，
才使用原有 L1-L8 百分位分级和 `--per-level` 抽样。

`cryox benchmark` 支持两种输入：`--source mp` 从 Materials Project 全库获取，或 `--source csv` 读取包含
`material_id`/`formula`（也可使用 `pretty_formula`）的元数据 CSV。CSV 模式会使用 `MP_API_KEY` 从 Materials Project
补齐结构，再计算复杂度并输出完整字段：
`source,material_id,formula,reference_cif,difficulty,complexity_score,n_atoms,n_elements,n_inequivalent_sites,crystal_system`。
生成的参考结构命名为 `ref_<formula>.cif`。
当一行包含有效 `material_id` 时优先精确查询；只有没有有效 MP ID 时才按 formula 查询。

## 标准输入 dataset

对于只包含 `formula`、`material_id` 或本地参考 CIF 的输入，推荐使用新的 Input Data Layer 构建标准
`dataset.csv`。它会规范化化学式、补充结构 JSON 和 metadata，并在发布前验证 reference CIF：

```bash
cryox dataset build formulas.csv \
  --output-dir data/datasets/my_dataset \
  --reference-dir references
```

需要从 Materials Project 补齐缺失参考结构时，显式增加 `--from-mp` 并设置 `MP_API_KEY`：

```bash
export MP_API_KEY="<your-api-key>"
cryox dataset build formulas.csv \
  --output-dir data/datasets/my_dataset \
  --reference-dir references \
  --from-mp
```

`cryox getref --csv formulas.csv` 是直接给旧式 CSV 增加 `reference_cif` 列的轻量入口；它保留原地更新、
`--output-csv`、`--output-dir` 和 `--missing-csv` 选项，适合迁移已有流程。新建 dataset 优先使用
`cryox dataset build`，完成后可直接将 `dataset.csv` 传给 `cryox match`。

已有包含 `formula` 的 benchmark CSV 时，可单独从 Materials Project 下载参考 CIF。CSV 中存在 MP
`material_id` 时优先精确下载，否则选择该 formula 最低 `energy_above_hull` 的有序结构：

```bash
export MP_API_KEY="<your-api-key>"
python scripts/download_mp_references.py \
  --csv data/benchmark/CSPbenchmark/csv/L1.csv
```

默认原地更新输入 CSV 并新增 `reference_cif` 列；找不到有效 MP 结构的行写入 `无`。使用
`--output-csv PATH` 可以把结果写到另一个 CSV。增加 `--output-dir PATH` 后才会下载参考 CIF，并把实际
CIF 路径写入该列；增加 `--missing-csv PATH` 后才会额外输出缺失记录。用于匹配时可执行：

```bash
python scripts/download_mp_references.py \
  --csv data/benchmark/CSPbenchmark/csv/L1.csv \
  --output-dir data/airss_structures_L1_1000/REF_STRUCTURE \
  --missing-csv data/airss_structures_L1_1000/REF_STRUCTURE/missing.csv
```

## 统一 Workflow（0.2）

主任务是一个 formula 的“生成后立即弛豫”循环。只有完整、数值有效且明确标记收敛的结果才使成功数增加。
新运行按固定数量执行，数量预算完成标记 DONE，时间限制或取消可提前停止；DONE 不代表结构已收敛。
历史运行恢复时仍遵循原冻结的停止条件。
DFT、训练和迭代生成的新接口不在本次实现范围内。

`--num-structures N` 对 AIRSS 表示生成尝试次数，默认 1，失败也计数；
对 TCSP 表示按原有顺序最多保留 N 个候选，未指定则保留全部。TCSP 先完成原生生成，再截取、导出和冻结；
`--chunk-size` 仍只控制每批数量。旧选项 `--stop-after-attempts` 已更名，不再接受。

```bash
source /home/taokuijun/.Structure-search/bin/activate

# 新搜索：每个 formula 处理 1000 个候选，分别记录是否收敛。
cryox run --csv dataset.csv --output-dir data/csp_csv/search-001 --run-dir runs/search-001 \
  --seed-cell ref_seed.cell --num-structures 1000 \
  --workers 20 --omp-threads 1 --chunk-size 1

# TCSP：默认 topn=10、保留所有原生候选；只有需要截取时才传 --num-structures。
cryox run --generator tcsp --formula SrTiO3 --topn 1 --generate-only \
  --run-dir runs/tcsp-example --output-dir data/tcsp-example

# 同一运行可以在本地或 Slurm 恢复；计算参数不会被静默更改。
cryox resume runs/search-001 --workers 20
cryox status runs/search-001 --json

# 冻结候选重放：同一内核，固定尝试预算，适用于公平比较。
cryox run --formula Si --input-candidates data/csp_csv/L1_1000 \
  --output-dir data/csp_csv/L1_1000 --run-dir runs/replay-001 --num-structures 1000 --workers 1

# 以固定尝试预算生成候选，仍使用同一个 worker。
cryox run --formula Si --generate-only --num-structures 1000 \
  --seed-cell ref_seed.cell --output-dir data/csp_csv/candidates-001 --run-dir runs/candidates-001

# Slurm：先预览，实际提交时去掉 --dry-run。
cryox resume runs/search-001 --executor slurm --workers 20 \
  --partition compute --cpus-per-task 1 --mem 4G --dry-run
```

有弛豫的运行默认使用 Symmetrix、FIRE、fmax=0.1、200 步、0.001 GPa。
纯生成不检查弛豫模型或初始化 Symmetrix 缓存，TCSP 纯生成不要求 AP。`--model` 可指定本地模型；
`--calculator` 可指定完整 calculator，两者互斥。ASE/torch-sim preset 继续通过 `--backend` 显式选择。
Symmetrix 按 `--device cpu|cuda` 选择原生后端（默认 cpu），覆盖父环境中的 `SYMMETRIX_BACKEND`。
CPU 映射到 cpu；CUDA 复用 Symmetrix 的匹配选择，记录具体原生 selector，无兼容 CUDA 后端时明确报错，不退回 CPU。
Symmetrix 暂不支持 `cuda:N`；torch_sim 仍支持该形式。纯生成不探测弛豫 GPU。
首次 CPU JIT 编译可能较慢，AP 日志记录请求后端。选择 CUDA 不会自动修复 CUDA 动态库依赖。
CUDA 仅允许本地 workers=1，Slurm 需要显式 `--gres`。`--batch-size` 是 torch-sim 重放时的进程内批大小上限。

`--workers` 控制 formula 并发；`--omp-threads`、`--mkl-threads` 控制每任务线程数。
CPU 槽位不重叠并尊重当前允许使用的逻辑 CPU 集合。`--auto-threads` 是显式自动分配选项；
Slurm 使用该选项时必须指定 `--cpus-per-task`。恢复时修改并发数和 CPU 编号不改变已有冻结计算配置；自动线程仅在创建运行时解析。

`--chunk-size` 控制一次 AP 调用最多处理的候选数，默认为 1，以退出进程的方式回收原生内存。
AIRSS 搜索复用 `ap run search`，不分别启动 generation/relaxation 两套任务；`--nmax` 仍按尝试计数，
收敛状态由项目层验证和记录。较大的 chunk 减少初始化开销，但需要先验证真实内存上限。
`--candidate-timeout` 默认 600 秒；AP 整批时限为该值乘批量，TCSP 整次准备使用一次该时限。`--max_running_time` 可限制每公式累计运行秒数。
AIRSS 默认 seed 路径来自包内 airss.yaml，--seed-cell 可覆盖；TCSP 资源来自 tcsp.yaml，
topn 只通过 CLI 设置，默认 10。
计数按候选 ID，不做晶体结构去重；收敛结构数量不等于不同晶体的数量。

Symmetrix JIT 默认缓存于本机 `/tmp/cryoxplorer-<uid>/symmetrix-jit`，目录权限 0700；
模型转换 JSON 仍位于运行的 `.cache/models`。显式设置 `SYMMETRIX_JIT_CACHE` 时必须选择支持
原子不覆盖重命名的本地文件系统；启动 AP 前会检查该能力，NFS 不支持时立即给出路径和错误。
缓存删除只会触发下次重新编译，不影响已提交结构。AP 启动日志记录实际 CPU 槽位及有效线程/缓存设置。

### 终端进度与只读监视

本地 `run` / `resume` 与 `status --watch` 共用 Rich 显示。公式“已结束”包括正常结束、失败和停止，摘要分别计数。
AIRSS 按 `--num-structures` 显示尝试进度（失败也计数），另列成功生成数；生成＋弛豫分别显示候选数与收敛数。
批次运行时显示活动动画、本批计划数量，计数仍在批次结果提交后更新。
TCSP 准备阶段只显示“正在准备候选”、formula、topn 与阶段用时，不显示未知分母、百分比、速度或预计剩余时间。
冻结后按实际保留候选数显示提交/弛豫处理进度；恢复时区分校验冻结候选和重新准备。
Replay 直接显示已知候选处理进度。多 formula 总数未全部确定时暂不显示累计结构百分比。
界面每秒刷新，运行公式每 5 秒轮播，优先展示候选准备；不为每个并发任务创建进度条。
有新增结果后才显示处理速度，采用最近约 30 秒的增量，恢复/接入前的历史数量不计入速度。

当前已运行的任务也可以在另一个终端查看，无需重启：

```bash
cryox status data/imported_runs/L5_1000/generation-run --watch
```

参数中的路径是启动时打印的 `Prepared run` 控制目录。`status --watch` 只读已有快照，Ctrl-C 只退出监视器，
不向计算进程发送信号；全部任务进入终态后自动退出（全部 DONE 返回 0，有 FAILED/STOPPED 返回 1）。
`--json` 与 `--watch` 互斥。JSON 中的 `status` 保留原调度含义；可选 `display_status` 仅提示已上报的终态。

输出重定向时不输出终端控制符，开始、阶段/终态变化、每 30 秒和结束输出普通摘要；`--no-progress` 关闭进度显示。
在本地 run/resume 中关闭后保留原有 formula 退出信息。AP 详细输出继续写入日志。
监视每秒读取小型 progress.json，Slurm 调度查询最多每 10 秒一次；不扫描结构库、不启动 worker。

### 在脚本中配置

弛豫已生成的 L5_1000 全部候选，使用独立脚本：

```bash
bash scripts/relax_L5_1000_local.sh
```

脚本顶部可修改 CSV、候选/输出目录、模型、每公式尝试数、并发和线程、优化参数。
默认每公式最多尝试 1000 个已有候选，不按收敛 500 个提前停止；输入不足时按已有数量结束，不补生成。
默认 Symmetrix/FIRE、20 并发、OMP 2/MKL 1 线程、chunk=1、fmax=0.1、200 步、0.001 GPa、600 秒/结构。
输入保留在 L5_1000，结果进入 `<formula>/relax/symmetrix/<run_id>/`，失败结构不算收敛成功。
控制目录固定为 `data/imported_runs/L5_1000`，重复执行同一脚本自动续算。
恢复时仅并发参数重新生效；若需更改线程、模型、预算或优化参数，修改脚本中的 RUN_DIR 创建新运行。
加 `--dry-run` 可以预检并保存运行配置而不启动 worker；普通执行启用终端进度。

L8 对应脚本为 `bash scripts/relax_L8_1000_local.sh`，读取 `L8.csv`，
INPUT_DIR/OUTPUT_DIR 均为 `data/csp_csv/L8_1000`，控制目录为 `data/imported_runs/L8_1000`。
其余默认参数与 L5 脚本相同，可在顶部修改。

已完成的 L1/L3/L5/L8 统一将结构保存在 `data/csp_csv/L<等级>_1000/<formula>/`，
弛豫/导入控制记录位于 `data/imported_runs/L<等级>_1000/`；L5/L8 的生成控制记录在其下的
`generation-run/`。`cryox status`、`select` 和 `match --run` 使用控制目录。
formula 下的 `relax/<backend>/<run_id>/run.json`、`summary.json` 与 `ap.log` 仍保留为结果元数据。
结构根目录的 `.workflow` 只保留输出所有权等索引。此次整理不会改变其他新运行的 CLI 默认路径。
迁移审计位于 `reports/archive/layout/20261102-unify/`；重复结构副本保留在
`data/csp_csv/.layout-backup-20261102/`，没有删除实验数据。

编辑 `scripts/run_local.sh` 开头的 FORMULAS/CSV_PATH、TARGET_SUCCESSES、MAX_ATTEMPTS、MAX_WORKERS、
OMP_THREADS、MKL_THREADS、CHUNK_SIZE、OUTPUT_DIR 和 RUN_DIR，然后执行：

```bash
bash scripts/run_local.sh
```

相同 RUN_DIR 已存在时脚本执行 resume。新搜索需要新的 OUTPUT_DIR/RUN_DIR；重放可以复用同一冻结候选库。
旧 `relax_L1_1000_local.sh`、`relax_L3_1000_local.sh` 和旧阶段式 Slurm 示例已移除，避免误走另一条执行路径。

### 结果与恢复

`--output-dir` 指定结构根目录，默认为 `data/airss_structures`。`--run-dir` 只指定控制目录，
不再决定结构位置；省略时自动使用 `<output-dir>/.workflow/<workflow_id>/`，CLI 会打印其完整路径。
resume/status/select/match 使用这个明确的控制目录。

```text
<output-dir>/
  <formula>/
    <formula>.cell
    generation/<native_id>.cell
    relax/<backend>/<run_id>/
      <native_id>.res               # 已校验收敛结果，保留原始 TITL
      fail/<native_id>.{cell,res}    # 失败输入及可用输出
      ap.log                        # 实时 AP 输出和批次耗时
      run.json
      summary.json
      packed.res                    # 停止/完成时汇总已提交成功结果
  .workflow/<workflow_id>/          # 或显式 --run-dir
    run.json                       # 不可变参数、结构根目录、输入及模型哈希
    inputs/
    <formula>/
      records/a00000001.json        # 原子提交依据；编号只是内部 attempt
      progress.json                # 可重建缓存
      worker.log
      .work/                       # 当前批次与恢复映射
```

只生成时没有 relax 目录，AP 日志位于控制目录下的 `<formula>/generation.log`。
文件沿用 AIRSS 名称（例如 `Si-261030-120000-abcdef.cell`），重放也保留输入名；不再改为 c00000001。
`generation` 保存唯一的已提交初始候选，以 `input_path/input_sha256` 校验。没有 tasks.tsv 或 chunk/shard 多层副本；extxyz/轨迹需显式 `--keep-trajectories`。
run_id 创建后固定，不随生成数量变化。`summary.json` 的 goal_reached 只在达到成功目标时为 true，
达到尝试预算不代表弛豫成功。新搜索拒绝已有 formula 目录；同名结构即使内容相同也不静默覆盖。
显式重放可复用同一冻结候选库，文件内容必须与冻结哈希一致。
新任务使用 schema 3；旧 run 不支持在新版下继续执行或分析。历史数据及已有 `generation-orig` 原样保留，
新任务请使用新的控制目录和输出根；AIRSS 内部 `*-orig.cell` 和 TCSP 冻结库仍保留。

worker 验证候选记录后重建进度，已提交候选不会重计；环境错误停止公式，普通不收敛不增加成功数。
SIGTERM/SIGINT 转发给 AP 并保留完整结果，resume 会对未完成的原始候选补做弛豫。
单结构可能仍有较高内存峰值；进程回收只限制跨候选的累积。日志中的 RSS 是采样值。

### 筛选、匹配和历史数据迁移

```bash
cryox select --run runs/search-001 --formula Si --top-n 10 --output selected.csv
cryox match --run runs/search-001 --csv dataset.csv --top-n 10 --output matches.csv

# 历史数据只读导入：必须明确指定原始候选和所选旧结果目录。
python scripts/import_legacy_run.py --formula Si \
  --generation data/airss_structures/Si/generation \
  --results data/airss_structures/Si/relax/symmetrix/OLD_RUN_ID \
  --output runs/imported-Si
```

旧的 schema-1 `candidates/results/c000...` Workflow 不可直接 resume。先用原版本结束或恢复在途任务，
确认本地/Slurm 作业均已停止，再复制到新的目录（不重新计算）：

```bash
python scripts/restore_workflow_layout.py runs/old-run --output-dir data/csp_csv/restored-run
```

迁移要求原始 native_id 和完整哈希，拒绝在途工作区、运行中的公式、未知/活跃的 Slurm 状态及重名覆盖。
新目录为只读迁移副本，可 select/match，或作为新 replay 的输入；原目录不移动、不重命名。
历史 importer 同样保留原始候选名，结构位于导入控制目录的 `structures/` 下。

按整个等级批量导入旧结果，可提供明确的 formula → run ID JSON：

```bash
python scripts/import_legacy_run.py \
  --source-root data/csp_csv/L1_1000 \
  --run-map reports/archive/imports/legacy-L1-L3-20261102/L1-run-map.json \
  --output data/imported_runs/L1_1000
```

每个等级生成一份 schema-2 只读运行，所有 formula 共用同一 `--run` 入口；不按修改时间选结果，不重新弛豫。
候选与 RES 复制到新目录，原始名称和文件内容保留；已知失败但缺少/无效结果的结构记为 INVALID，
无历史失败证据的结构只记 GENERATED，不推断成功。导入后逐公式核对原 summary 的尝试/收敛/失败数，
不一致就拒绝发布整个等级。历史 run.json/summary.json 保存在 inputs/legacy 下。

本次 L1/L3 的导入位置为 `data/imported_runs/L1_1000`、`data/imported_runs/L3_1000`。
匹配用 CSV 副本位于 reports/archive/imports/legacy-L1-L3-20261102/*-matching.csv：formula 已规范化，
原始写法保留在 original_formula，参考 CIF 路径仍指向原文件，原始 CSV 不变。
完成导入后可执行以下 Top-1 匹配（导入命令不应对已有目标目录重复执行）：

```bash
cryox match --csv reports/archive/imports/legacy-L1-L3-20261102/L1-matching.csv \
  --run data/imported_runs/L1_1000 --top-n 1 --output reports/matching/L1/top1/matches.csv
cryox match --csv reports/archive/imports/legacy-L1-L3-20261102/L3-matching.csv \
  --run data/imported_runs/L3_1000 --top-n 1 --output reports/matching/L3/top1/matches.csv
```

选择必须给出明确 run，不按修改时间猜测“最新”结果。运行中已提交的收敛结果也可查询；
指定 `--structures-output-dir DIR` 即复制匹配成功的结构；省略此参数时只输出匹配报告。
该参数接收目录路径，不接收布尔值；不再提供独立的保存开关。导入运行只能读取或作为新 replay 的输入；
缺少明确收敛标记的历史输出不会被推断为成功。原数据不移动、不覆盖，模型来源不明时保留 unknown 标记。
旧 Python 生成/弛豫 API、generate/relax/slurm 阶段 CLI 和旧 Slurm plan Schema 2/3/4 不再由运行时兼容。

### 生成与弛豫结构匹配

`cryox match` 通过显式 `--run` 的提交记录读取结构，不扫描其它运行或未提交文件；
`--csv` 提供 `formula,reference_cif`，formula 使用项目统一规则规范化。

| 参数 | 行为 |
| --- | --- |
| `--stage relax` | 默认；只匹配已收敛的弛豫终态 |
| `--stage generation` | 匹配已提交的生成结构，包括后续未收敛候选的原始输入 |
| `--stage both` | 分别匹配以上两阶段，使用同一 candidate_id 对应 |
| `--top-n all` | 默认；匹配该阶段全部合格候选 |
| `--top-n N` | 仅用于 `--stage relax`，按每原子焓选择最低 N 个；不足 N 个时记录为未知 |

默认匹配数量已从 1 改为全部。要保持旧的 Top-1 行为，请显式加 `--top-n 1`。
generation/both 不接受数值 Top-N；不新增收敛状态筛选参数，不纳入未收敛终态。

```bash
cryox match --csv data/benchmark/CSPbenchmark/csv/L1.csv \
  --run data/imported_runs/L1_1000 --stage both \
  --output reports/matching/20261103-L1-both/matches.csv \
  --structures-output-dir reports/matching/20261103-L1-both/structures
```

所有 CSV 按 formula、reference、stage 连续分组，generation 在 relax 前；生成候选按 ID 排列，
弛豫候选按每原子焓、ID 排列，不按候选交错输出两阶段。

- `matches.csv`：候选明细，新增 `stage,relax_status,evaluation`；生成结构的能量留空。
- `success.csv`、`fail.csv`：以 formula/reference/stage 为组，任一命中即该组成功；
  分组文件保留组内全部候选，不仅包含命中的候选。
- `formula_summary.csv`：相邻排列各 formula 的两阶段候选数、可评价数、命中/未命中数、异常数和状态。
  有命中记 success；无命中且有异常或无可用候选记 unknown；全部完成评价且均未命中才记 fail。
- 缺失、解析、完整性和匹配器异常的 `is_match` 留空，并记录原因；unknown 组不写入 fail.csv，
  仍可从主表和汇总表追溯。
- 命中结构复制到 `structures/generation/<formula>/*.cell` 或 `structures/relax/<formula>/*.res`，
  保留 AIRSS 原名、拒绝覆盖不同内容；单阶段采用相同布局。省略目录参数则不复制。

输出主表、成功分组、失败分组和汇总路径必须互不相同。可通过 `--success-output`、`--fail-output`
改写分组文件位置，汇总固定在主表同目录。

## 既有研究背景

以下内容记录原始实验目标与方法背景，不作为 0.2 命令行接口说明。

## 1. 背景与目标

基于 AIRSSpy 建立一个仅以元素组成或化学式为输入的随机晶体结构搜索基线，并与代表性的生成式晶体结构预测方法进行公平比较。

这一基线并不是“完全无先验”的随机猜测。AIRSS 的 `buildcell` 已能使用空间群、对称操作、晶胞体积、化学式单元数和最小原子间距等约束，生成具有合理几何特征的候选结构。生成式模型同样会学习空间群、Wyckoff 点位和局部配位模式。因此，只有当生成模型在相同候选数量或计算预算下显著提高目标结构找回率、降低搜索成本，或解决随机搜索明显困难的体系时，才能证明其实际优势。

项目需要回答三个主要问题：

1. 经过合理参数化的随机结构搜索本身能够达到怎样的结构找回率？
2. PyTorch 批处理、通用 ASE 和 Symmetrix 三种后端在结果一致性与计算效率上有何差别？
3. 生成式 CSP 方法相对于该随机基线的提升，是否足以超过训练数据、弛豫势和计算预算带来的影响？

## 2. 总体研究路线

研究可分为四个阶段：

1. 安装并验证 AIRSSpy、AIRSS、ASE 和机器学习势环境。
2. 建立一次生成、可跨后端复用的随机初始结构库。
3. 调研并筛选合适的公开测试集，开展并行结构弛豫和搜索。
4. 使用统一的匹配、能量和计算成本指标，与生成式 CSP 报道的结果比较。

## 3. AIRSSpy 与计算后端

### 3.1 AIRSSpy 基础验证

建议使用 [AIRSSpy](GitHub - zhubonan/airsspy: Python bindings for the `buildcell` program for Ab Initio Random Structur) 的开发分支，并记录实际 commit。首先完成小体系的冒烟测试，确认以下环节能够贯通：

- 根据化学式或元素集合生成随机结构；
- 设置或估计 `VARVOL`、`MINSEP` 和 `NFORM`；
- 使用 ASE `Atoms` 传递结构；
- 完成单点能、力、应力和结构弛豫；
- 对结果进行排序、去重及 `.res`/extxyz 转换。

### 3.2 三种后端的定位

| 后端 | 主要用途 | 关注点 |
|---|---|---|
| PyTorch/torch-sim | GPU 上批量处理大量相近规模的结构 | 批量大小、显存、GPU 利用率和吞吐量 |
| 通用 ASE calculator | 兼容常规 ASE 势函数与优化器 | 正确性、可调试性和通用性 |
| Symmetrix + MACE-MPA-0 | 使用优化后的 MACE 执行路径，重点测试 CPU/OpenMP，也可评估 CUDA | 编译配置、线程数、Sobek 路径和结果一致性 |

MACE 模型使用 **MACE-MPA-0**，其常用模型标识为 `medium-mpa-0`。不同后端应尽量使用同一模型权重、数值精度和弛豫设置，以免把模型差异误认为后端差异。

### 3.3 Symmetrix 配置提示

Symmetrix 固定使用 [`bonan-group/symmetrix` 的 `sobek-opt` 分支](GitHub - bonan-group/symmetrix at sobek-opt)，并在实验记录中保存 commit：

```bash
git clone --recursive -b sobek-opt GitHub - bonan-group/symmetrix
cd symmetrix/symmetrix
pip install .
git rev-parse HEAD
```

推荐的 ASE calculator 配置示例为：

```python
from symmetrix import Symmetrix

calc = Symmetrix(
    model_file,
    use_kokkos=True,
    dtype="float32",
    streamed_edges="sobek_r1",
    sobek_jit="auto",
)
```

其中 `streamed_edges="sobek_r1"` 选择 Sobek R1 算法，是当前重点测试的加速路径；`sobek_jit` 控制专用实现的获得方式，两者含义不同。Sobek 需要 Kokkos，因此应同时记录 OpenMP/CUDA 构建选项、`OMP_NUM_THREADS`、编译器和硬件信息。正式大规模运行前，应以能量、力和应力对照测试确认其与标准 MACE/ASE 路径在允许误差内一致。

## 4. 测试集调研任务

测试集不在本指引中预先指定。学生需要系统检索 DeepCSP、OpenCSP 及其他生成式 CSP 论文、代码仓库和补充材料，整理可公开获得的测试组成、参考结构与既有预测结果，并形成候选基准清单。

调研时应重点回答：

- 数据是否公开，能否获得组成、参考结构和明确的数据版本；
- 输入是否与本项目一致，即只给元素组成或化学式；
- 是否覆盖元素、二元、三元及不同晶系和结构复杂度；
- 参考结构来自何处，是否存在训练集或验证集泄漏风险；
- 原论文使用了多少候选、何种弛豫势和怎样的成功判据；
- 是否能够在合理超算预算内完成重复测试。

构建一个测试集调研表，至少列出论文、数据链接、体系数量、组成范围、参考结构来源、训练重叠风险、原始评价方法和推荐使用理由。项目负责人据此确定最终测试集及候选数量。

对于 OpenCSP 相关数据，本项目只考虑**常压任务**，不把高压稳定相或不同压力下的焓排序混入主基准。同时需区分“从组成搜索结构”和“在已知结构上测试势函数能量”这两类任务。

正式大规模计算前，可由学生自行选择少量代表性体系完成端到端功能测试；该集合只用于排查环境、模型覆盖、应力和优化器问题，不用于得出科学结论。

## 5. 随机初始结构的保存与复用

可复现性应以“保存实际生成结构”为核心，而不能只依赖随机种子。`buildcell`、依赖库或随机数实现变化后，同一随机种子未必产生相同结果。

建议每个组成只生成一次候选结构库，并为每个结构保存：

- 唯一 ID 和结构哈希；
- 化学式、原子数、晶胞、元素顺序和分数坐标；
- 空间群或对称性生成条件；
- `VARVOL`、`MINSEP`、`NFORM` 等参数；
- 随机种子、AIRSS/buildcell 和 AIRSSpy commit；
- 原始 `.cell`、`.res` 或 extxyz 文件。

随后所有后端、机器和重复实验均读取同一结构库。这样可以将“候选生成差异”与“后端弛豫差异”分开，也便于以后替换势函数而无需重新随机采样。

## 6. 结构弛豫策略

搜索阶段不宜一开始就设置过小的 force tolerance。一方面，大量高能随机结构没有必要进行昂贵的高精度弛豫；另一方面，过严阈值容易使单个异常结构占用过多计算时间。

建议采用分阶段策略，具体数值在小型测试后确定：

1. **粗弛豫**：使用相对宽松的力阈值和有限步数，快速排除明显高能或失败结构；例如可从 `0.1-0.2 eV/Å` 量级开始测试。
2. **中等弛豫**：对低能候选收紧至约 `0.05 eV/Å`，用于初步排序和去重。适用对象为低能量结构
3. **精细弛豫**：只对最终低能、独特候选进一步收紧至约 `0.01-0.03 eV/Å`，并重新计算能量、力和应力。适用对象为最终进行结构判断的候选

这些数值是起始建议，不是固定规范；应根据体系、优化器和模型稳定性调整，并在所有比较方法之间保持一致。

空间群对弛豫精度和对称性容差非常敏感，因此不应把单一空间群编号作为唯一成功判据。建议以 Pymatgen `StructureMatcher` 的结构等价判断为主，空间群和 Wyckoff 匹配为辅助；对最终候选使用多个 `symprec` 复核，并报告结论是否随容差变化。

## 7. 超算并行测试

可按“测试体系 × 初始结构分片 × 后端”组织 Slurm job array。ASE 和 Symmetrix 后端可按结构或小批任务分发到 CPU 节点。每个任务应能断点续算，并记录成功、未收敛、模型不支持、数值异常和超时等状态。

性能比较至少记录：

- 总墙钟时间与单结构平均时间；
- CPU 核时或 GPU 时；
- 批量大小、显存峰值和 GPU 利用率；
- OpenMP 线程数与并行扩展效率；
- 弛豫成功率、平均优化步数和重试次数。

## 8. 评价指标与公平比较

主要科学指标包括：

- Top-1/Top-k 目标结构找回率；
- 首次找到目标结构所需的候选数量；
- 最低能结构与参考结构的能量差；
- 去重后的有效候选比例和结构多样性；
- 找回率随候选数、墙钟时间和算力消耗的变化曲线；
- 弛豫失败率及不同后端的结果一致性。

随机基线与生成模型比较时，应统一化学组成、每个组成的候选数量、后处理势、弛豫阶段、结构匹配阈值和总计算预算。建议同时给出“按候选数量”和“按实际计算成本”两种比较，避免只报告一个最终成功率。

## 9. 预期成果

项目最终应形成：

1. 经验证的 AIRSSpy 搜索环境及三个后端的性能对照；
2. 带完整元数据的随机初始结构库；
3. 经文献检索、来源核验和泄漏分析后确定的测试集清单；
4. 随机基线与生成式 CSP 的结构找回率和成本曲线；
5. 可供后续论文复用的参数说明、失败记录和结果数据。

## 10. 文献检索起点

以下资料可作为调研起点，不代表预先指定的测试集：

- Pickard and Needs, *Ab initio random structure searching*, [J. Phys.: Condens. Matter 23, 053201 (2011)](https://doi.org/10.1088/0953-8984/23/5/053201)。
- [AIRSSpy](GitHub - zhubonan/airsspy: Python bindings for the `buildcell` program for Ab Initio Random Structur)。
- [torch-sim](GitHub - TorchSim/torch-sim: Torch-native, batchable, atomistic simulations.)。
- Batatia et al., *MACE: Higher Order Equivariant Message Passing Neural Networks for Fast and Accurate Force Fields*, [NeurIPS 2022](https://openreview.net/forum?id=YPpSngE-ZU)。
- Batatia et al., *A foundation model for atomistic materials chemistry*, [arXiv:2401.00096](https://arxiv.org/abs/2401.00096)。
- Wei et al., *CSPBench: A Benchmark and Critical Evaluation of Crystal Structure Prediction*, [arXiv:2407.00733](https://arxiv.org/abs/2407.00733)。
- Wang et al., *OpenCSP: A Deep Learning Framework for Crystal Structure Prediction from Ambient to High Pressure*, [arXiv:2509.10293](https://arxiv.org/abs/2509.10293)。s
