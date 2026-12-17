# CryoXplorer 更新记录

## 2026-12-17 · 工作台 0.1.3 · Linux 计算端 0.2.0+workbench.2

- 首次使用可直接选择 SSH 或本机 Linux，演示工作区单独提供模拟实验和资源曲线。保留旧用户的环境、模板和缓存。
- 新增 SSH 别名选择、端口、远端环境发现、节点资源面板和每个连接的 Slurm 默认值。认证继续交给系统 OpenSSH。
- 在实验管理中按实验或体系查看 CPU、RSS、进程级 GPU 和显存曲线。在计算端持续记录，用量报告包含并行用时、续跑、Slurm 分配和 CSV 导出。驱动不支持的指标保持缺失。
- 保留 API v1 和 Agent 协议 1。旧 Agent 可继续处理原有操作。监控新实验时，请在独立环境安装新版计算端，既有任务仍使用原环境。先退出旧客户端，再将新版解压至新目录。需要回滚时切回原目录和原计算环境。Windows 桌面试用版未签名。

Version 0.1.3 adds first-run setup, SSH discovery, node inspection, saved Slurm defaults and per-experiment resource charts and reports. New recordings require Linux core `0.2.0+workbench.2`. API v1 and agent protocol 1 remain compatible. Keep the previous installation and computing environment for rollback and for jobs already submitted.

## 2026-12-17 · 客户端与工作台 0.1.2

- 重做工作台、实验表单、分析页和结构查看等页面的布局。浅色和深色共用一套数据图表，主题偏好保存在本机。
- 支持用 `Ctrl + K` 按名称、化学式、编号或方法查找实验。小窗口可以展开或收起侧栏，宽表单独滚动。
- 更新晶体预览、元素图例和窗口图标。聚焦三维视图后，方向键旋转，加减键缩放，`0` 重置。
- Windows 桌面包和浏览器包、Linux 浏览器包同步更新。先退出旧程序，再解压到新目录。沿用原来的模板和缓存，计算端和 Agent 协议不变。Windows 试用包未签名，仍需实机复核。

Version 0.1.2 refreshes the workspace, plots and 3D controls. Use the sun or moon to switch themes and Ctrl + K to find an experiment. Extract to a new folder after exiting the previous client. Existing data and the Agent protocol remain compatible.

## 2026-12-16 · 客户端 0.1.1

- Windows x64 新增桌面便携包。完整解压后双击 `CryoXplorer.exe`，保留同一目录的 `_runtime`。桌面窗口使用系统 WebView2，支持文件导出和 SSH 终端。
- 浏览器包继续保留。两个入口使用相同的本机 API v1、Agent 协议 1 和用户数据目录。切换版本前先退出已启动的客户端。Core 和已有科研运行无需更新。
- 桌面包未签名，需在 Windows 实机验证。首次试用方法见包内 `README.txt`。

The 0.1.1 Windows x64 desktop archive opens in a dedicated WebView2 window. Extract the whole folder, keep `_runtime` next to the EXE, and use the included terminal or browser launcher if needed. The existing Agent protocol and personal data directory are unchanged. Native Windows validation is pending.

## 2026-12-16 · 工作台试用版

| 模块 | 版本 | 兼容范围 |
|---|---|---|
| Linux Core 与 Agent | 0.2.0+workbench.1 | 原有 CLI，schema 3 和 4，Agent 协议 1 |
| 可选外部生成器适配器 | 0.1.0+workbench.1 | MatterGen、CrystalFlow 各自的独立 Python 环境 |
| 工作台客户端 | 0.1.0 | 本机 API v1，Agent 协议 1 |
| 前端 | 0.1.0 | 与客户端静态资源一起升级 |

- 新增中英文浏览器工作台、独立演示环境、AIRSS 表单、实验模板、只读历史登记和本地数值索引。
- 新增 `cryox agent` 和本机或 SSH 通道。支持独立计算进程、受限 Slurm 提交、按运行身份停止、恢复及重试保护。
- 登录节点与计算节点可分别检查 `libcudart.so` 加载情况，Symmetrix GPU 配置会显示相应提示。
- 增加按组成筛选、焓分布、候选对比、三维结构、轨迹帧、参考匹配、多阶段弛豫和经校验的 ZIP 导出。
- 通过计算端配置登记其他生成器、模型和参考文件。命令行原有入口与计算包基础依赖保持不变。
- 计算端 wheel 增加外部适配器的校验文件。预检会识别适配器缺失或源码不一致，避免在 GPU 作业启动后才发现。离线分发包含单独的适配器 wheel。
- 增加隔离的会话、操作历史、诊断预览、离线包构建脚本和回归检查。
- 候选保留原始失败原因。部分 AP 的 torch_sim 分支缺少明确收敛标记。仓库内提供针对已核验版本的可选独立副本工具，默认不启用，旧记录保持原样。

### 升级提示

原始 0.2.0 不含 Agent。请为试用版新建计算环境，核对 `cryox agent --check`，保留正在执行任务的旧环境。客户端升级前备份用户数据目录，回滚时切回旧版程序、环境和备份。浏览器发行包不含外部科学工具、模型或桌面 WebView 运行时。Windows 便携包仍需在 Windows 实机复核。

### Trial release notes

The original 0.2.0 distribution lacks the agent. Use a separate Core environment and verify `cryox agent --check`. Keep prior environments for queued and running jobs. Back up user data, install the new client side by side and restore the previous client and backup if necessary. The offline browser bundles exclude external scientific tools, weights and native desktop runtimes. The Windows portable package still needs a native Windows run.
