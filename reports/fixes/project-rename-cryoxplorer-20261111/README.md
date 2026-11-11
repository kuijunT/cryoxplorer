# CryoXplorer工作目录切换：交付记录

2026-11-11。新的日常开发目录为/home/taokuijun/cryoxplorer；.Structure-search的editable已切换到该目录，分发版本0.2.0。命令仍是cryox，源码包仍是cryoxplorer。

## 已完成

- 建立独立Git工作副本，保留原HEAD、索引/refs和当前未提交代码。复制454项（含1个已删除文件状态），453个实际文件逐一哈希核验；实验运行目录不搬迁。
- 保留未跟踪源码/测试和包数据；选择复制静态模型、离线参考数据和现有测试基线。6553个未跟踪归档文件留在旧根，不属于新代码副本。
- 默认旧根/home/taokuijun/airss-benchmark保留原位。原453项文件及2808个历史JSON在切换后校验全部未变；42个Python核心模块新旧字节完全一致。
- scripts/run_local.sh及L5/L8重放脚本按自身位置定位根；重放读取历史真实候选目录，只向新根输出结果/控制记录，不恢复旧run。
- pyproject包数据增加*.cell，修复隔离wheel漏AIRSS ref_seed.cell问题；保留包名、入口、yaml、许可证及所有科学模块。
- README、配置示例、AGENTS与相关架构/变更/故障文档只在新工作副本同步。
- .Structure-search只更新本项目editable：cryoxplorer 0.1.0→0.2.0；其他分发版本无变化，无AIRSSpy/Symmetrix补丁安装。

## 验证结果

| 验证 | 结果 |
|---|---|
| 修改前主程序/执行/匹配/记录基线 | 149 passed |
| 新工作副本完整单元回归 | 364 passed，1条已有物种替换警告 |
| 新增启动脚本隔离测试 | 5 passed；没有调用真实任务 |
| 隔离wheel、包外运行 | 13个关键模块导入，CLI/module入口和AIRSS seed通过 |
| 新根真实AIRSS Si / TCSP SrTiO3 | 各1候选，2步FIRE、有效RES/原子提交、哈希与重复恢复通过 |
| 实际安装后包外启动与匹配 | import来自新根，版本0.2.0，默认模型/seed存在；Si生成自参考匹配命中 |
| 原历史记录及工作文件保护 | 2808个JSON、453个原文件均未变；源码42个.py新旧相同 |

真实优化刻意只运行2步，均为NONCONVERGED，这是流程测试，不是收敛成功率结论；relax匹配仍按既有规则排除未收敛结果。没有运行大规模生成/弛豫，没有修改原任务。

完整unit回归在新增脚本测试文件加入前完成，两组364和5不重叠；修改前149与后续组有重叠，不应全部相加。

## GitHub尚未完成

当前连接账号正确，但可访问仓库列表为空，旧/新仓库查询404；本机HTTPS Git需要认证，且无GitHub CLI或令牌。连接器也未提供仓库改名接口。因此未改GitHub，也未把origin提前指向未经确认的目标。

新工作副本origin暂时仍为https://github.com/kuijunT/airss-benchmark。需先在有管理员权限的GitHub会话中将原仓库名改为cryoxplorer；确认远端后再执行：

```bash
git -C /home/taokuijun/cryoxplorer remote set-url origin https://github.com/kuijunT/cryoxplorer.git
```

这一步不能用本地改URL替代真正远端改名。没有自动提交、推送或另建空仓库。

## 后续使用

```bash
cd /home/taokuijun/cryoxplorer
source /home/taokuijun/.Structure-search/bin/activate
cryox --version
```

后续开发、启动任务和编辑器工作区请使用新目录；旧目录只作归档。默认模型/数据路径依赖当前代码根，新根已补齐必要资源；其他旧实验输入请显式引用原真实目录，不使用软链接绕过校验。
