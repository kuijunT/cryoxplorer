# CryoXplorer Windows 桌面版

[完整中文教程](../docs/workbench.zh-CN.md) · [English guide](../docs/workbench.md) · [验证记录](../docs/validation/workbench.zh-CN.md)

## 第一次双击启动

1. 在 Windows 10 或 11 的 x64 电脑上取得 `CryoXplorer-0.1.12-Windows-x64.zip`。其他构建方式生成的桌面包以 `-windows-desktop-x86_64.zip` 结尾，整合包以 `-complete-x86_64.zip` 结尾。用 PowerShell 的 `Get-FileHash` 对照可信来源的 `SHA256SUMS`。试用包尚未签名，遇到单位的应用限制请联系管理员。
2. 右键 ZIP，选择**全部解压**。打开完整解压的文件夹，双击 **CryoXplorer.exe**。需要桌面图标时，右键给它创建快捷方式。移动软件时请移动整个文件夹，保持 `_runtime` 和 EXE 并排。
3. 首次启动选**连接远程服务器**，填写地址或选择已有 SSH 别名。测试连接后查看节点资源，选择 Linux 计算端和运行方式。想先熟悉操作可点**体验演示环境**。演示数据仅供学习。在**全部实验**中打开一个实验，点**资源监控**查看曲线和用量报告。
4. 关闭窗口即可退出。升级前先关闭旧版，备份 `%LOCALAPPDATA%\CryoXplorer`，将新版解压到新目录。桌面版和浏览器版共用本机设置、模板和实验缓存。请只运行其中一个客户端。

整合包内的 `START-HERE.html` 提供中英文离线指引。Linux 客户端在 `Linux-Client` 中，计算端和生成器连接组件在 `Linux-Core` 中。解压整合包后，服务器上的软件保持原样。请在各自的独立环境中安装配套的生成器连接组件，保留已有作业使用的环境。

工作台默认静默连接上次使用的受信任服务器。顶部绿点表示已连接。若出现「需要登录」，点「登录」并在独立的 SSH 窗口输入密码、私钥口令或验证码。首次连接先向管理员核对完整指纹。如果服务器身份变化，请停止连接并联系管理员。

网络中断后，工作台依次等待 3、10、30 秒尝试恢复。可在顶部取消或手动重连。恢复时保留草稿并同步实验状态。若提交时断线，请先核对计算端实验登记，避免手动重复提交。两个自动连接选项可在**设置 → 远程连接**分别关闭。

双击后会先显示带晶体图标的启动提示。蓝色滑块表示正在启动，主窗口出现时提示自动关闭。首次打开较慢时请等待，避免重复双击。

桌面版内置 Python 和前端资源，无需自行安装 Python 或 Node.js。窗口使用系统的 [Microsoft Edge WebView2 Runtime](https://developer.microsoft.com/microsoft-edge/webview2/) 和 .NET Framework，建议使用 4.8 或以上。离线机器可以事先准备微软提供的 x64 Evergreen 独立安装程序。详见[微软部署说明](https://learn.microsoft.com/en-us/microsoft-edge/webview2/concepts/distribution)。

| 遇到的情况 | 操作 |
|---|---|
| 双击后无法打开窗口 | 检查是否完整解压，确认 WebView2 和 .NET Framework 可用。先用 `CryoXplorer-Browser.cmd` 启动浏览器版也能访问相同的数据 |
| 连接远程 Linux | 启用支持 `SSH_ASKPASS_REQUIRE` 的系统 OpenSSH，在 SSH 弹窗核对主机指纹。自动发现需要远端系统 Python 3.8+，监控新实验需要 Linux 计算端 `0.2.0+workbench.2` 或更新版本，自选目录和文件管理从 `0.2.0+workbench.3` 起可用，完整的[结构生成参数](../docs/workbench.zh-CN.md#选择结构生成方法)需要 `0.2.0+workbench.8`，共享生成器配置需要 `0.2.0+workbench.9`，[项目目录识别](../docs/generator-installation.zh-CN.md)需要 `0.2.0+workbench.10`，自动读取 Slurm 分区、账户和 GPU 需要 `0.2.0+workbench.7` |
| 没有密码或动态验证码输入提示 | 关闭客户端，双击 `CryoXplorer-SSH.cmd`，保留它打开的终端，重新连接。只在 SSH 终端中输入凭据 |
| 在 Windows 上准备使用集群 | 连接远程 Linux 后选择 Slurm，检查计算节点环境。关闭桌面窗口不会取消已经提交的 Slurm 作业 |

## 测量启动速度

关闭客户端，在预编译桌面包的解压目录打开 PowerShell，运行以下命令。测试会自动打开和关闭多个窗口，使用独立的临时演示库，不读取用户实验或连接计算端。

```powershell
& .\_runtime\python.exe -I -B .\_runtime\verify_workbench.py . --startup
```

脚本先测预编译包，再测去掉字节码的临时副本。每组测量空数据目录首次启动、随后重启和超过 10 万个候选的缓存启动。每行 JSON 的 `ms` 以毫秒为单位，`above_target` 列出超过目标的项目。普通启动不会写入计时文件。

- `entry`、`splash`、`server_ready`、`window`、`page_loaded` 和 `interactive` 从外部请求启动 EXE 时开始计时，分别表示进入 Python 入口、首次绘制提示、本地服务就绪、主窗口显示、页面加载和首个可操作控件或演示表格出现。`exe_spawn` 记录系统创建 EXE 进程的调用耗时。手动双击时，资源管理器还可能有额外延迟。
- `api_import`、`app`、`quick_check`、`webview_python` 和 `dotnet_renderer` 是阶段耗时。数据库检查包含在 `app` 中，本地服务和窗口并行初始化，不能直接相加。`webview_first_request` 和 `webview_navigation` 从窗体即将显示时算起，分别到首个请求和导航完成。`splash_dismissal` 是主窗口显示到提示关闭的间隔。
- 测试目标为提示 500 毫秒以内、提示关闭 100 毫秒以内、首次可操作 4 秒以内、重复启动可操作 2 秒以内。测试保留系统缓存，建议在同一台机器上重复比较。

## 打包与测试

从仓库根目录按[构建离线包](../docs/maintenance/workbench.zh-CN.md#构建离线包)准备基础运行时和前端。以下命令为构建人员使用。第一条 Python 命令需要联网获取锁定的额外依赖。已经备好对应文件时可跳过下载。

```bash
source ~/.Structure-search/bin/activate
python desktop/fetch.py .local-build/win/desktop
bash scripts/build_workbench.sh .local-build/win/runtime.zip .local-build/win/wheels .local-build/win/desktop
(cd dist && sha256sum --check SHA256SUMS)
```

提供上述三个 Windows 构建参数时，脚本还会生成 `CryoXplorer-<版本>-complete-x86_64.zip`。如需附带已验证的结构和轨迹，保留本次构建的桌面 ZIP、Linux 压缩包和三个 wheel，在同一工作树运行以下命令。请使用实际的样本归档路径。脚本核对两端的界面资源、SSH 探测文件、计算端和连接组件，并逐个匹配 `docs/validation/samples/samples.json` 中的样本和校验值。

```bash
python scripts/bundle_workbench.py complete --dist dist --samples ~/releases/structure-samples.zip
(cd dist && sha256sum --check SHA256SUMS)
```

Windows 构建使用已校验的嵌入式解释器预编译字节码。Linux 交叉打包时，在构建前将 `CRYOX_PYTHON314` 指向可信的 CPython 3.14 解释器，默认查找 `python3.14`。找不到时脚本会提示并构建仅含源码的兼容包。版本不匹配会停止打包。预编译包的源码和缓存按同一归档交付，启动时不重新校验源码哈希，也不写入安装目录。升级时请解压到新目录。

[打包脚本](../scripts/bundle_workbench.py)将 [distlib 的窗口启动器](https://github.com/pypa/distlib/blob/0.4.2/PC/launcher.c)、相对解释器路径和 [Windows 入口](windows_entry.py)组成 `CryoXplorer.exe`。入口只打开本机客户端，用内置 `pythonw.exe` 启动，不接收自定义网址。客户端复用已有的随机会话、同源 API 和本机数据目录。退出主窗口时会关闭本机服务。桌面版的前端改动仍然在 `frontend/src/` 完成。

Windows 桌面增加的 [8 个归档](../client/locks/windows-desktop-cp314-amd64.txt)按 SHA-256 固定。pywebview 6.2.1 提供窗口，pythonnet 3.2.1、clr_loader 0.3.1、cffi 2.1.1 和 pycparser 3.12 用于原生互操作。另有 bottle 0.13.5、proxy_tools 0.1.0 和用于构建的 distlib 0.4.2。仅提取 proxy_tools 源码包中的模块和元数据，跳过包内的安装脚本。许可和维护说明见[依赖评审](../docs/maintenance/workbench.zh-CN.md)及 [NOTICE.txt](NOTICE.txt)。预编译桌面 ZIP 额外包含只读字节码，不含系统 WebView2 Runtime。

在装有 WebView2 的原生 Windows 测试机上，先在解压后的文件夹里用 PowerShell 验证窗口。此选项会创建临时数据目录，等待五条演示记录加载，关闭测试窗口并返回退出码。成功时退出码为 0。

```powershell
$check = Start-Process -FilePath .\CryoXplorer.exe -ArgumentList '--self-test' -Wait -PassThru
$check.ExitCode
```

仓库中的 Windows CI 从另一目录运行同样的 EXE，并用 `python scripts/verify_workbench.py <解压目录> --startup --previous <旧版目录>` 验证启动和升级回滚。测试机还需人工检查窗口缩放、三维旋转、文件选择、下载位置、密码或动态验证码、关窗续跑与重新连接。当前 Linux 构建机没有原生 Windows 窗口，实际完成的检查见[验证记录](../docs/validation/workbench.zh-CN.md)。

## 其他桌面环境

Linux 离线包使用浏览器。若要自行尝试 `cryox-client --desktop`，先在独立的客户端开发环境准备客户端的 `desktop` 可选依赖和受支持的 GTK WebKit 或 Qt WebEngine，再按 [pywebview 安装说明](https://pywebview.flowrl.com/guide/installation.html)核对系统组件。计算服务器无需安装窗口组件。

## Windows quick start

Extract the complete desktop ZIP on a Windows x64 computer with WebView2 Runtime and .NET Framework. Open **CryoXplorer.exe** and keep the adjacent `_runtime` directory. Create a desktop shortcut for convenience. The EXE connects to the last trusted server in the background. Use the native SSH dialog for authentication. The optional `CryoXplorer-SSH.cmd` launcher keeps a login terminal open. The browser launcher uses the same data directory. Close the current client before switching. This preview is unsigned and awaits native Windows verification.
