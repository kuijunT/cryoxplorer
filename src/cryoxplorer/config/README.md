# Generator 资源配置

`cryox run --generator NAME` 自动读取包内 `src/cryoxplorer/config/NAME.yaml`。
`--generator-config FILE` 可指定其他 YAML；有效配置在创建运行时冻结，resume 不重新读取它。
使用已有 PyYAML safe_load，不允许 YAML 覆盖公共执行参数。

```yaml
# airss.yaml
seed_cell: ref_seed.cell
```

`--seed-cell` 可显式覆盖 YAML。YAML 内的相对 seed 路径相对于 YAML 目录；
空/缺失默认 AIRSS 配置保留工作目录 ref_seed.cell 的旧缺省行为。
buildcell 科学生成约束仍保存在 seed 文件，不在 YAML 重复定义。

```yaml
# tcsp.yaml
resource_root: /home/taokuijun/packages/TCSP
database: data/data.csv
template_dir: data/mixed_data4
embeddings: data/matscholar-embedding.json
model_dir: BERTOS/trained_models/ICSD_CN
tokenizer_dir: BERTOS/tokenizer
save_metadata: false
```

resource_root 的相对值按 YAML 目录解析；其余资源项的相对值均以 resource_root 为基准，绝对值直接使用。
资源路径解析/校验集中在 config/generators.py；缺省布局仅在此定义，以读取已有冻结运行。
资源项不填时采用上述相对布局。模型、数据库等外部资源不随包复制或下载。

`topn` 不再属于 YAML；使用 CLI `--topn`，仅 TCSP 使用，默认 10，表示模板化学式数。
`--num-structures` 对 AIRSS 表示生成尝试次数（默认 1），对 TCSP 表示按原顺序最多保留 N 个候选（默认全部）。
TCSP 仍先运行完整原生生成，再截取、导出和冻结；数量限制不会提前停止模板检索。
`--chunk-size` 只控制 Workflow 分批，`--candidate-timeout` 仍控制 AP 批次或 TCSP 整次准备。
`--max_running_time` 为每个 formula 的总秒数预算；没有单独 preparation_timeout。

save_metadata=true 仅增加控制目录 FORMULA/.prepared/candidates 下的同名 JSON，不参与执行和恢复判断。
run.json、prepared.json、结果 JSON 的作用不变，旧运行不改写。
纯生成 TCSP 无需 AP 或弛豫模型；AIRSS 仍需要 AP/buildcell，但不初始化弛豫模型或 Symmetrix 缓存。
外部 input_candidates/replay 不读取 Generator YAML。

参见 [TCSP 测试基准](../../../tests/fixtures/tcsp/README.md)和[工作流集成测试](../../../tests/integration/test_tcsp_workflow.py)。
