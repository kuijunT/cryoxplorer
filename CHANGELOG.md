# 更新记录 / Release notes

## MATCSG 1.0.0

- 工作台、前端、Linux 计算端和生成器适配器共用一个发行版本。请在独立环境中安装同一发行包的组件。
- The desktop client, web UI, Linux core and generator adapters share a single release. Install matching packages in separate environments.

- Linux 计算端和 Python 包使用 `matcsg`，独立工作台使用 `matcsg-client`。旧作业请在原环境完成。历史实验只读，配置通过[显式迁移](docs/workbench.zh-CN.md#migration)复制。
- The Linux CLI and Python package use `matcsg`. Launch the standalone client with `matcsg-client`. Finish running jobs in their original environment. Historical experiments open read-only. [Preview settings migration](docs/workbench.md#migration) before applying it.

[生成参数](docs/generation-controls.zh-CN.md) · [生成器安装](docs/generator-installation.zh-CN.md) · [Generation controls](docs/generation-controls.md) · [Generator installation](docs/generator-installation.md)

[工作台](docs/workbench.zh-CN.md#第一次打开) · [自动计算](docs/automatic-computing.zh-CN.md) · [Workbench](docs/workbench.md#open-the-offline-client) · [Automatic computing](docs/automatic-computing.md)

## 历史版本 / History

查看更名前的源代码和完整更新记录，请使用 Git 标签 `cryoxplorer-final`。
For the original release notes, architecture history and troubleshooting records, use the archived snapshot.

```bash
git show cryoxplorer-final:CHANGELOG.md
git show cryoxplorer-final:docs/design/architecture-evolution.md
git show cryoxplorer-final:docs/maintenance/troubleshooting-fixes.md
```
