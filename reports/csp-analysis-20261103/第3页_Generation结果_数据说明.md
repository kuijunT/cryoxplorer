# 第3页 Structure Generation Results：数据与口径

本页基于最新统一字体版 PPT，只修改第3页。新版文件为：
`随机结构搜索结构总结_统一字体_补充第3页Generation结果.pptx`。

## 页面中的真实统计

| 等级 | 总 formula 数 | 成功 formula 数 | formula 匹配率 |
| --- | ---: | ---: | ---: |
| L1 | 45 | 24 | 53.33% |
| L3 | 45 | 10 | 22.22% |
| L5 | 44 | 1 | 2.27% |
| L8 | 44 | 0 | 0.00% |
| 合计 | 178 | 35 | 19.66% |

- 仅统计 `stage=generation`，即未经弛豫的初始输入结构，不纳入 relax 行。
- formula 成功：该 formula 至少一个 generation 候选匹配其指定 MP 参考；每个 formula 有1000个生成候选。
- 总计178000个初始候选中140个候选匹配，但140是候选数，35才是成功 formula 数。
- 四级 generation 记录均完成评价，未知/缺失数为0；L8 的0是44000个有效初始候选均未命中的实际结果。
- 使用本次批量匹配所采用的 CLI RMS 判据，`ltol=0.2, stol=0.3, angle_tolerance=5°`；
  不与之前使用 `StructureMatcher.fit()` 的统计混用。

## 核查方式

直接读取并按 formula 重新聚合以下各级 `matches.csv` 中的 generation 行：

`../matching/20261103-104209-L1-L3-L5-L8-both/{L1,L3,L5,L8}/matches.csv`

逐一确认候选ID无重复、标签可判定、评价状态正常；formula 集合与本任务输入 CSV 一致。
重新计算的候选数、成功 formula 数、匹配候选数与任务 `summary.csv` 交叉核对一致。

提取结果保存在 `slide3_generation_results.csv`，数据源和 PPT 的哈希、检查项保存在 `slide3_validation.json`。

## 版式与案例占位

左侧为原生可编辑表格与整体找回结果，右侧为3个案例展示区，分别预留：

1. formula 名称；
2. 后续插入结构图的位置；
3. 候选 ID / MP ID；
4. 一句匹配依据与结构特征说明。

本次没有选择或填入具体案例，没有创建或插入任何结构图片。
中文使用微软雅黑，英文和数字使用 Times New Roman，延续前两页的蓝色、灰白背景和卡片风格。
通过比较 PPT 压缩包各部分，确认只有 `ppt/slides/slide3.xml` 改变，原稿与其它四页保持不变。
已检查 XML、表格内容、字体及文本框边界；本环境未进行 Office 原生渲染。
