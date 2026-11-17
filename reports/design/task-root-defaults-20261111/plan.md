# 任务列表与显式seed的默认根目录：确定方案

日期：2026-11-11。修订3。状态：仅计划，未修改代码、现行使用文档或任何任务。

## 1. 决策

默认根目录按以下优先级确定：有CSV时每个CSV取自己的实际父目录；没有CSV、直接运行AIRSS且显式提供--seed-cell时取seed文件的实际父目录；其余formula列表任务取启动时的当前工作目录。显式output/run目录仍按第4节覆盖。

只增加显式seed的目录锚点，不把seed变成独立任务列表：仍必须提供formula或CSV，不新增“只传seed就自动推断formula”的功能。Generator YAML、模型、参考CIF、候选库不决定根目录。

| 输入方式 | 默认任务根目录 |
|---|---|
| 单个formula：--formula Si（无显式AIRSS seed） | 命令启动时的当前工作目录 |
| 多个formula：--formula Si --formula C（无显式AIRSS seed） | 命令启动时的当前工作目录 |
| 单个CSV：--csv experiments/formulas.csv | 该CSV实际路径的父目录 |
| 多个CSV：--csv A.csv --csv B.csv | 每个CSV分别使用自己的实际父目录，并建立独立run |
| AIRSS显式seed：--formula Si --seed-cell FILE | seed文件实际路径的父目录；多个formula共用该seed时也采用此规则 |

多个CSV无论是否同目录，都分别建立run，不再合并成一个run，也不回退到当前工作目录。每个run只包含对应CSV的任务列表与来源记录；跨CSV不合并formula，同一CSV内部仍按现有规则规范化任务。formula和CSV仍互斥。

重复指定同一个规范化CSV实际路径应报错，避免意外重复提交。不同目录下同名CSV不冲突。

CSV与显式seed同时存在时，CSV优先，保留上版“每个CSV各自保存”的约定。只从默认配置或自定义YAML取得seed、没有显式--seed-cell时，不采用seed目录，防止结果写入包安装目录或共享配置目录。TCSP和候选重放不启用AIRSS seed目录规则。

## 2. 路径规范化

- 在CLI入口捕获一次当前工作目录；相对输入路径基于这个目录解析。
- CSV沿用现有expanduser/resolve行为，分别使用规范化后的实际父目录；符号链接CSV按其实际目标位置计算。
- 显式seed也按现有expanduser/resolve行为解析，并验证文件可读；根目录取解析后文件的parent，不在文件本身下面创建目录。
- 多CSV先完成全部CSV的存在性、字段、formula及基础目标路径校验，再创建任务目录；不因后面的错误CSV先启动前面的任务。后续运行期异常不承诺跨run原子回滚，已完成结果保留。
- 默认路径的可写性和安全校验失败时明确报错，不静默换到别处。用户可以显式指定可写的--output-dir/--run-dir。
- 保留现有结构路径禁止符号链接等检查，不为自动路径计算放宽规则。

## 3. 自动目录布局

两个默认目录统一为：

```text
TASK_ROOT/
  outputs/RUN_ID/FORMULA/...
  runs/RUN_ID/run.json
  runs/RUN_ID/FORMULA/records/...
```

复用新任务的run_id作为自动目录标识，生成一次，两个默认目录共用；不另建任务命名系统。一个formula列表或一个CSV只有一个run_id，各formula在其下分组；一次命令中的多个CSV分别拥有独立run_id。

例如从/work/search运行：

```text
--formula Si
  /work/search/outputs/RUN_ID/Si/...
  /work/search/runs/RUN_ID/...

--formula Si --formula C
  /work/search/outputs/RUN_ID/{Si,C}/...
  /work/search/runs/RUN_ID/{Si,C}/...

--generator airss --formula Si --seed-cell /experiments/Si/si.cell
  /experiments/Si/outputs/RUN_ID/Si/...
  /experiments/Si/runs/RUN_ID/...

--generator airss --csv /datasets/A/formulas.csv --seed-cell /shared/seeds/common.cell
  /datasets/A/outputs/RUN_ID/...
  /datasets/A/runs/RUN_ID/...

--csv /datasets/experiment/formulas.csv
  /datasets/experiment/outputs/RUN_ID/...
  /datasets/experiment/runs/RUN_ID/...

--csv /datasets/experiment/A.csv --csv /datasets/experiment/B.csv
  /datasets/experiment/outputs/RUN_A/...
  /datasets/experiment/runs/RUN_A/...
  /datasets/experiment/outputs/RUN_B/...
  /datasets/experiment/runs/RUN_B/...

--csv /datasets/A/formulas.csv --csv /datasets/B/formulas.csv
  /datasets/A/outputs/RUN_A/...
  /datasets/A/runs/RUN_A/...
  /datasets/B/outputs/RUN_B/...
  /datasets/B/runs/RUN_B/...
```

## 4. 显式参数优先

以下精确路径规则适用于单CSV或formula列表：

| 显式指定情况 | output目录 | control目录 |
|---|---|---|
| 两者都省略 | TASK_ROOT/outputs/RUN_ID | TASK_ROOT/runs/RUN_ID |
| 仅--output-dir OUT | 精确使用OUT | TASK_ROOT/runs/RUN_ID |
| 仅--run-dir RUN | TASK_ROOT/outputs/RUN_ID | 精确使用RUN |
| 两者都提供 | 精确使用OUT | 精确使用RUN |

显式相对路径仍相对于命令启动的当前目录，而不是CSV目录；不擅自为显式路径追加RUN_ID。
多CSV时，共用的显式目录参数作为容器：--output-dir OUT对应每个CSV的OUT/RUN_ID，--run-dir RUN对应RUN/RUN_ID；未指定的一侧仍位于该CSV父目录的outputs/RUN_ID或runs/RUN_ID。单CSV/formula列表的显式路径保持精确语义。

这是为多个独立run避免共用run.json或结构根而明确的多CSV规则，帮助与文档必须说明，不能静默把所有CSV写入同一最终目录。每次新建任务生成新RUN_ID。显式路径已存在时沿用现有拒绝覆盖和恢复提示，不自动续算或合并。
控制目录仍必须位于公开formula结构目录之外，现有发布意图、锁与JSON最后提交机制保留。

## 5. 恢复、执行与范围边界

- 只在新建run时解析默认路径，保存并使用最终绝对路径。
- resume使用该run已冻结的路径，不看新的cwd、CSV或seed位置，不重新生成RUN_ID。
- Local/Slurm worker不重新推导默认根，避免计算节点工作目录改变输出位置。
- 本地多CSV按输入顺序分别调用现有执行器；workers是当前run的formula并发，不创建多套并行本地执行池。
- Slurm多CSV分别提交现有run；workers按每个run生效，多个数组的总并发可能叠加，必须在帮助/输出中明确，不宣称它是跨run全局限制。不新增全局调度器。
- 为每个CSV打印输入文件、最终output/control目录，便于分别status、resume和match；不引入自动选择最新run的逻辑。
- AIRSS和TCSP的formula/CSV根规则一致；只有AIRSS直接生成允许显式seed作为补充锚点。是否弛豫不影响路径规则。
- 不把隐式seed、Generator YAML、TCSP资源根、model、reference_cif或input-candidates目录作为自动根。
- 不改旧run/JSON/哈希，不迁移历史结构，不恢复旧schema任务，不扫描最新目录来猜测运行。
- 本计划只确定四种任务列表输入及显式AIRSS seed的目录规则；默认纯生成及--backend触发弛豫属于另一项CLI行为调整，不假定它已实现。

## 6. 后续最小实现范围（本次不执行）

1. CLI的output-dir默认值改为“未指定”，以识别显式覆盖；保留两个参数。
2. 单CSV/formula列表沿用单run；多CSV在CLI层逐文件调用现有prepare_run，每次传入一个CSV并按其父目录计算根。无CSV的AIRSS formula列表仅在显式seed存在时取seed父目录，其他情况用cwd；复用校验，不扩展多输出根schema。
3. 将新run_id生成时机提前到自动目录计算前；相同ID用于新manifest与两默认目录，不改候选原生ID或科学哈希。
4. 修改新run目录选择及CLI的多CSV调用组织；worker、records发布合同和算法不重构，不开发跨run状态机。
5. 更新CLI帮助、README、安装/使用指南及模块变更说明。当前文档在代码实施前保持原行为描述。

## 7. 需要的验收

- 四种输入；同父和不同父的多个CSV均每文件一个run，各落对应父目录，不受CSV顺序影响根位置。
- 相对/绝对路径、用户目录展开、CSV链接实际目标父目录；错误CSV不先创建任务目录。
- AIRSS单/多formula配合显式seed，根为seed实际父目录；相对seed按启动cwd解析。
- CSV与seed同时指定时CSV优先；默认或仅YAML指定的seed不改变根；TCSP/重放不套用seed规则。
- 只提供seed、不提供formula/CSV仍拒绝；YAML/模型/参考/候选库路径变化不改变根目录。
- 单run显式参数四种组合：路径精确、不追加ID；多CSV显式容器按每run追加ID；相对显式参数都基于cwd。
- 同一CSV内的formula共用ID，不同CSV独立ID；同名CSV、跨CSV相同formula不混合。重复CSV路径拒绝，显式冲突拒绝覆盖。
- 从不同cwd分别恢复各run仍访问原路径，Slurm worker不重新计算目录；本地顺序执行和Slurm每run并发含义符合文档。
- 只读或不安全的默认目录报错，不静默回退；哈希、锁、原子提交和路径安全回归。

本次仅修订本计划。没有进行功能测试，因为没有实现修改。
