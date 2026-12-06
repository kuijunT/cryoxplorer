# 维护与实验报告索引

[用户教程](../docs/README.zh-CN.md) · [English tutorial](../docs/README.md)

| 要做什么 | 固定入口 | 更新时机 |
|---|---|---|
| 查阅、追加代码变更日志 | [模块变更记录](implementation/module-change-history.md) | CLI、默认行为、API、schema、输出或模块职责变动；记录日期、范围、兼容性和验证结果 |
| 理解架构及设计决策 | [架构演进](design/architecture-evolution.md) · [设计报告目录](design/) | 模块边界、执行流程或设计约束变化 |
| 追查已复现故障 | [故障修复记录](fixes/troubleshooting-fixes.md) | 记录症状、证据、原因、修复和验证 |
| 查看实施与测试证据 | [实施报告](implementation/) · [测试报告](testing/) · [环境准备](preparation/) | 每项任务建立独立子目录并从长期记录链接 |
| 查科研分析 | [CSP 分析与汇报](csp-analysis-20261103/) | 按实验保留输入依据、结果和图表 |

## 旧 docs 路径对照

历史报告中的路径按撰写时的位置保留。下表供查找现行文件：

| 旧位置 | 当前位置 |
|---|---|
| `docs/architecture-evolution.md` | [design/architecture-evolution.md](design/architecture-evolution.md) |
| `docs/generator-contract.md` | [design/generator-contract.md](design/generator-contract.md) |
| `docs/generator-runtime.md` | [design/generator-runtime.md](design/generator-runtime.md) |
| `docs/task-contract.md` | [design/task-contract.md](design/task-contract.md) |
| `docs/datasets-architecture-design.md` | [design/datasets-architecture-design.md](design/datasets-architecture-design.md) |
| `docs/module-change-history.md` | [implementation/module-change-history.md](implementation/module-change-history.md) |
| `docs/troubleshooting-fixes.md` | [fixes/troubleshooting-fixes.md](fixes/troubleshooting-fixes.md) |
| `docs/archive/` | [archive/docs/archive/](archive/docs/archive/README.md) |
| `docs/bash.ipynb`、`docs/test.ipynb` | [bash.ipynb](archive/docs/bash.ipynb) · [test.ipynb](archive/docs/test.ipynb) |

每次匹配可在 `reports/matching/<日期>-<任务名>/` 单独保存 CSV、结构和摘要。实际结构与控制目录由运行者指定。
当变更影响用户操作时，请同时更新两版教程和对应示例；详细验证记录可另存于 `testing/`。

本次[双语教程与示例验收](testing/user-tutorial-20261119/report.md)记录了真实 CPU 生成、弛豫、匹配及 GPU 配置检查的结果。

[2026-11-24 代码审查与测试报告](testing/code-review-20261124.md)收录完整回归、覆盖率、静态检查和依赖审计结果。

[2026-11-24 代码审查修复报告](testing/code-review-fixes-20261124.md)记录了已修复缺陷、模型加载兼容性、回归验证与待审批的依赖事项。
