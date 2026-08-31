# CSPbenchmark 数据分级说明

`CSPbenchmark_test_data.csv` 共包含 180 条不重复材料记录。由于源表只提供组成、原子数、空间群和晶系，
没有 CIF 或逐位点对称性信息，本目录中的四级 CSV 使用元数据代理进行可复现分级。

## 分级方法

- `formula` 取源表的 `pretty_formula`；
- `n_atoms` 取 `nsites`；
- `n_elements` 取 `nelements`；
- 源表缺少真实的 `n_inequivalent_sites`，暂以 `nsites` 作为保守代理，并在输出中增加
  `inequivalent_sites_is_proxy=true`；
- `complexity_score` 使用项目现有公式：

  ```text
  log2(n_atoms + 1) + 1.5 * n_elements
  + 2 * log2(n_inequivalent_sites + 1) + crystal_system_penalty
  ```

- 按 `(complexity_score, material_id)` 稳定升序排列后等分为四组，依次标记为 L1、L3、L5、L8；
- 每级 45 条，四个 CSV 的并集与原始 180 条记录一一对应；
- 源表没有参考 CIF，因此 `reference_cif` 留空。这些 CSV 可用于按 formula 创建生成/弛豫计划，但在补充参考结构前
  不能用于结构找回率评价。

输出位于 `csv/L1.csv`、`csv/L3.csv`、`csv/L5.csv` 和 `csv/L8.csv`。原始字段以 `original_*` 命名保留。
