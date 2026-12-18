CryoXplorer Windows 桌面试用版  |  Windows x64

1. 右键 ZIP，选择“全部解压”，打开解压后的文件夹。
2. 双击 CryoXplorer.exe。看到启动提示后请等待主窗口打开，无需重复双击。首次选择“连接远程服务器”，或点“体验演示环境”查看离线模拟数据。
3. 想放在桌面时，请为 CryoXplorer.exe 创建快捷方式。请保留整个 _runtime 文件夹。
4. 关闭主窗口即可退出客户端。已经提交到 Slurm 的任务继续由集群管理。

右上角的月亮和太阳按钮切换浅色与深色。按 Ctrl + K 可查找当前环境的实验。

首次真实计算
从 SSH 配置选择别名，或填入服务器、用户名和端口。点击“测试连接”并在终端核对主机指纹。
查看连接节点的资源，选择已有的计算环境和运行方式。下次启动可直接点“重新连接”。
如 OpenSSH 需要密码或动态验证码，请留意登录终端。若没有出现输入提示，
关闭主窗口，双击 CryoXplorer-SSH.cmd 以保留交互终端，再重新连接。
不要在网页中输入密码、验证码或私钥。连接集群后请选择 Slurm。
在“实验管理”选中实验，打开“资源监控”查看实时曲线和累计用量，或导出 CSV 报告。
监控新实验需要 Linux 计算端 0.2.0+workbench.2 或更新版本。详细操作见 workbench.zh-CN.md。

结构生成
在新建实验的第二步选择生成方法，点击星号固定常用参数。使用模板时请先确认参数差异。
完整参数需要 Linux 计算端 0.2.0+workbench.4。请为新版本单独准备目录，保留已有作业使用的文件。

查找和保存文件
使用 Linux 计算端 0.2.0+workbench.3 或更新版本，首次使用数据盘请在“计算环境 → 存储位置”授权个人目录。
“新建实验”的保存位置留空会在默认工作区创建独立文件夹。也可点“浏览”选择项目目录。
在“实验管理 → 实验概览 → 数据与文件”复制远程路径，或点“浏览实验文件”预览和下载到本机。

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
Verify the SSH fingerprint in the terminal. Pick an existing Linux environment and execution mode.
Open an experiment's resources tab to inspect usage and export a CSV report.
Choose the generation method in step 2. Star frequent controls or preview changes from a template.
For all parameters use Linux core 0.2.0+workbench.4. Keep older environments intact for active jobs.
With Linux core 0.2.0+workbench.3 or later, authorize a personal folder under Environments → Storage locations.
Leave Save location empty for the default workspace. Open Data and files in the experiment overview
to copy server paths, preview results or download a file to this computer.
Use the sun or moon to switch themes. Press Ctrl + K to search experiments.
Create a shortcut if desired. The desktop client uses WebView2 and the .NET Framework.
Use CryoXplorer-SSH.cmd for a persistent login terminal or CryoXplorer-Browser.cmd for browser mode.
Keep only one client running against your personal data directory. See workbench.md for details.
