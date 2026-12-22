CryoXplorer Windows 桌面试用版  |  Windows x64

1. 右键 ZIP，选择“全部解压”，打开解压后的文件夹。
2. 双击 CryoXplorer.exe。看到启动提示后请等待主窗口打开，无需重复双击。首次选择“连接远程服务器”，或点“体验演示环境”查看离线模拟数据。
3. 想放在桌面时，请为 CryoXplorer.exe 创建快捷方式。请保留整个 _runtime 文件夹。
4. 关闭主窗口即可退出客户端。已经提交到 Slurm 的任务继续由集群管理。

右上角的月亮和太阳按钮切换浅色与深色。按 Ctrl + K 可查找当前环境的实验。

首次真实计算
从 SSH 配置选择别名，或填入服务器、用户名和端口。点击“测试连接”，在 SSH 弹窗中核对完整指纹。
若服务器身份变化，请联系管理员。选好计算环境和运行方式后，下次启动会在后台连接已信任的服务器。
顶部显示“需要登录”时请点“登录”。密码、私钥口令和验证码只在原生 SSH 弹窗中输入。
断线后依次等待 3、10、30 秒重试。只同步状态，不重新提交实验。可在“设置 → 远程连接”中关闭。
若系统 OpenSSH 不支持图形提示，关闭主窗口，双击 CryoXplorer-SSH.cmd 使用交互终端。
不要在网页中输入密码、验证码或私钥。连接集群后请选择 Slurm。
在“全部实验”选中实验，打开“资源监控”查看实时曲线和累计用量，或导出 CSV 报告。
监控新实验需要 Linux 计算端 0.2.0+workbench.2 或更新版本。详细操作见 workbench.zh-CN.md。

结构生成
点“新建实验”，从“生成方法”菜单选择算法。打开“生成参数”后可用星号固定常用项。使用模板时请先确认参数差异。
在同一页设置结构弛豫、计算资源和保存位置。点“检查并预览”，核对后再点“确认并提交”。
在「计算环境 → 结构搜索」展开生成器。选独立 Python 环境和项目目录，点「检查安装情况」。MatterGen 和 CrystalFlow 各配置一次。详见 generator-installation.zh-CN.md。
补齐模型后点「重新识别」。新实验会按目标匹配模型配置。无条件扩散生成默认使用 mattergen_base，也可以选择 mp_20_base。
材料性质、采样轨迹和三维位点设置见 generation-controls.zh-CN.md，使用计算端 0.2.0+workbench.10 和外部适配器 0.1.0+workbench.3。
自动读取 Slurm 分区、账户和 GPU 需要 Linux 计算端 0.2.0+workbench.7。请为新版本单独准备目录，保留已有作业使用的文件。
完整发行包内的 Linux-Core 文件夹含计算端与生成器连接组件的安装包和 SHA256SUMS。按安装助手说明将需要的文件上传到 Linux 服务器。

查找和保存文件
使用 Linux 计算端 0.2.0+workbench.3 或更新版本，首次使用数据盘请在“计算环境 → 公共配置 → 存储位置”授权个人目录。
“新建实验”的保存位置留空会在默认工作区创建独立文件夹。也可点“浏览”选择项目目录。
在“全部实验 → 实验名称 → 数据与文件”复制远程路径，或点“浏览实验文件”预览和下载到本机。

运行条件
Windows 10/11 x64，Microsoft Edge WebView2 Runtime，建议使用 .NET Framework 4.8 或以上。
桌面版自带 Python，无需安装 Node.js。缺少 WebView2 时可从微软官网下载 Evergreen 独立安装程序，
或使用同目录的 CryoXplorer-Browser.cmd。请使用受信任的安装包并核对 SHA256SUMS。
https://developer.microsoft.com/microsoft-edge/webview2/
该试用版未签名。用户数据保存在 %LOCALAPPDATA%\CryoXplorer。
升级时请解压到新文件夹，先关闭旧版本，保留原目录以便切回。

Quick start
Extract the entire ZIP. Double-click CryoXplorer.exe and keep _runtime beside it.
Wait for the splash screen to close and the main window to appear.
Choose Connect to a server or Explore demo mode. The demo uses synthetic data.
Verify the fingerprint in the native SSH dialog. Pick an existing Linux environment and execution mode.
The EXE connects silently to the last trusted server. Choose Sign in when prompted.
Settings → Remote connections controls startup and recovery. Retries never resubmit experiments.
Select a run in All experiments. Open Resources to inspect usage and export a CSV report.
In New experiment, choose a Generation method. Star frequent controls or preview changes from a template.
Check Relaxation, Compute resources and Save location on the same page. Select Check & preview, review the settings and choose Confirm and submit.
In Environments > Structure search, select the Python environment and project folder for each generator. Choose Check installation. See generator-installation.md.
Verify and save once, then rescan after adding weights. Unconditional diffusion defaults to mattergen_base and also supports mp_20_base.
For property targets, sampling trajectories and 3D sites use Core 0.2.0+workbench.10 and adapter 0.1.0+workbench.3. See generation-controls.md.
For Slurm partition, account and GPU lists use Linux core 0.2.0+workbench.7. Keep older environments intact for active jobs.
Full releases include the Linux wheels and SHA256SUMS under Linux-Core. Follow the installation assistant to transfer these files to your server.
With Linux core 0.2.0+workbench.3 or later, authorize a personal folder under Environments → Shared settings → Storage locations.
Leave Save location empty for the default workspace. Open Data & files in the experiment
to copy server paths, preview results or download a file to this computer.
Use the sun or moon to switch themes. Press Ctrl + K to search experiments.
Create a shortcut if desired. The desktop client uses WebView2 and the .NET Framework.
Use CryoXplorer-SSH.cmd for a persistent login terminal or CryoXplorer-Browser.cmd for browser mode.
Keep only one client running against your personal data directory. See workbench.md for details.
