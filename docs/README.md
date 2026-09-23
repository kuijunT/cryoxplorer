# 项目知识库

本目录的长期知识按三个体系维护：

| 体系 | 文档 | 用途 |
| --- | --- | --- |
| Architecture Evolution | [architecture-evolution.md](architecture-evolution.md) | 当前架构、边界、目录、数据流，以及架构调整的原因和影响 |
| Troubleshooting & Fixes | [troubleshooting-fixes.md](troubleshooting-fixes.md) | 可复用的问题症状、定位证据、根因、修复、验证和运维结论 |
| Module Change History | [module-change-history.md](module-change-history.md) | 按模块记录代码/API/Schema/运行行为的变更及兼容性影响 |

## 原始材料

以下文档保留具体设计细节、命令示例和实验原始记录，作为上述知识条目的证据来源：

- `architecture.md`、`workflow.md`：早期架构与端到端流程设计；
- `基于 CSV 的 Slurm 任务管理方案.md`、`slurm-sharded-relaxation.md`：调度器设计和当前分片用法；
- `ERRO_solve.md`、`interruption-recovery-design.md`：故障现场与中断恢复细节；
- `run-*.md`：具体集群运行、安装和资源观测；
- `docs-history/CHANGELOG.md`：面向发布的逐项变更清单；历史设计和现场报告也集中在 `docs-history/`。

原始材料可以保留实验编号、作业号和完整命令；三个知识文档只收录能帮助后续开发或诊断的稳定结论。

## 后续记录规则

1. 架构边界、目录布局、数据契约、任务粒度或不可变性规则改变时，更新 `architecture-evolution.md`。
2. 新故障先在 `troubleshooting-fixes.md` 记录“症状 → 证据 → 根因 → 修复 → 验证 → 遗留风险”；没有验证的猜测标为“待确认”。
3. 代码/API/Schema/默认值/后端行为变化时，更新 `module-change-history.md`，注明影响模块、迁移方式和影响范围。
4. 面向用户的逐项版本说明仍写入 `docs-history/CHANGELOG.md`；不要用 changelog 替代三个知识体系。
5. 每条记录使用日期或提交/计划 ID，并链接到原始报告或代码路径，避免把一次性实验参数误当成架构契约。
