"""Write the interpretation before laying out slides; all tables come from saved statistics."""
from pathlib import Path
import json
import pandas as pd

HERE=Path(__file__).resolve().parent
f=pd.read_csv(HERE/'formula_features.csv')
r=pd.read_csv(HERE/'feature_match_rates.csv')
a=pd.read_csv(HERE/'feature_associations.csv')
c=pd.read_csv(HERE/'candidate_summary.csv')
s=json.loads((HERE/'symmetry_sensitivity.json').read_text())
lines=['# Structural Characteristics and Statistical Analysis','',
'分析对象为实际存在的 L1、L3、L5、L8 四个等级。先完成数据统计及图表，再据此设计第五部分的四页内容。','',
'## 主要发现','',
'1. **原胞原子数是本数据中最稳定的区分指标。** 弛豫成功与原胞原子数总体秩相关为−0.768，同等级内为−0.557（分层置换检验、10项探索性检验BH校正q=0.002）。2–4原子任务弛豫后成功42/43，13–24原子已评价任务0/43，另1个未知。这个样本中的分界不是物理定律，也不证明大晶胞必然无法预测。',
'2. **高等级包含更大的原胞和更多独立位点。** 四等级N中位数4、6、10、14.5；I中位数2、3、4、5；元素种类中位数2、3、4、4。分级分数本就包含规模、元素和对称性，不能用“分级分数逐级上升”独立证明它导致成功率下降。',
'3. **“高对称性一定容易”得不到完整支持。** Generation同等级内点群操作数与成功弱正相关r=0.176、q=0.034；Relaxation则为r=−0.094、q=0.315，没有稳定正关联。参考晶系的总体差异混合了原子数、等级和组成差异。',
'4. **弛豫扩展了中小原胞任务的成功范围。** 新增40个formula，参考原胞N中位数5，而直接命中为4、仍未命中为12。5–8原子贡献22个新增，四方晶系贡献19个新增，两者可重叠。新增组和失败组的点群操作中位数同为16，不能单靠该对称性指标区分。',
'5. **收敛机会也随等级变化。** 每个formula都有1000个初始候选，已收敛可评价终态数中位数为439、271、129、92。因此等级差异既伴随目标结构规模变化，也伴随更少的终态评价机会；不能只归因某一个晶体指标。','',
'## 数据、单位与匹配口径','',
'- 数据源：`../../matching/20261103-104209-L1-L3-L5-L8-both/` 的四个`matches.csv`、formula_summary.csv、输入CSV快照及参考散列清单。结果与PPT第3、4页一致，未重新执行匹配。',
'- 178个formula各对应一个MP参考，共178000个generation候选、45008个已收敛relax终态。成功候选分别140和1521个；成功formula分别35和75个。这是两个不同统计层次。',
'- formula成功：同一阶段任一候选命中参考。Direct=初始已成功35个；New after relax=初始失败、弛豫后成功40个；Unmatched=已评价终态全部失败102个；Unknown=无已收敛候选1个（CeCu3Mn4O12，L8）。原有成功全部保留。',
'- 整体成功率沿用前页分母178，Relaxation为75/178。**特征条件成功率及关联分析**排除未知，Relaxation为177个已评价formula；图中直接标出k/n。因此条件图的分母与前页整体分母在含未知的分组中不同，已明确标注。',
'- 同一CLI RMS匹配口径：StructureMatcher，ltol=0.2、stol=0.3、angle_tolerance=5°，允许原胞处理、缩放及超胞尝试。不要混用旧fit()报告的结果，也不纳入未收敛终态。',
'- MP参考特征按formula计一次：调用项目已有`csp_formula_report.reference_features`重新读取178个CIF。N=对称性标准原胞原子数；I=参考结构对称不等价位点数；元素种类=组成中元素数；对称性操作数=点群旋转操作数，**不是含平移的空间群操作数**。空间群编号仅为类别标识，不把编号大小当对称性高低。',
'- 对称性：参考和候选主要用symprec=0.01 Å、角容差5°；0.10 Å用于敏感性对照。参考N在178个样本中均不变，但3个参考的空间群编号改变。',
'- 候选晶胞原子数为实际输入/终态文件的原子数，不强称其为原胞。候选特征复用旧分析的几何缓存，**不复用旧匹配标签**；以等级、formula、candidate_id、stage和实际文件路径逐条连接当前匹配结果。223008条均有对应特征，原子数/两种容差空间群/独立位点均无缺失，参考特征错误为0。',
'- 特征缓存、匹配CSV、参考CIF均记录SHA256。另用`verify_sources.py`核对178组当前提交记录与缓存record_set_sha256，再核对当前223008个候选/终态文件字节与提交的SHA256，保存独立核查记录。','',
'## 1. 四个等级的结构复杂度','',
'| 等级 | formula数 | N中位数 [范围] | I中位数 | 元素种类中位数 | 点群操作中位数 | 自定义C中位数 | 已收敛候选中位数 |',
'|---|---:|---|---:|---:|---:|---:|---:|']
for l,g in f.groupby('level',sort=False):
 lines.append(f'| {l} | {len(g)} | {g.primitive_atoms.median():g} [{g.primitive_atoms.min():g}–{g.primitive_atoms.max():g}] | {g.inequivalent_sites.median():g} | {g.elements.median():g} | {g.symmetry_operations.median():g} | {g.complexity_score.median():.3f} | {g.relax_candidates.median():g} |')
lines += ['', '![等级结构特征](figures/01_level_complexity.png)', '',
'箱线图显示中位数、四分位区间、1.5IQR须和离群点；不是均值及标准差。难度分级使用C=log₂(N_cell+1)+1.5E+2log₂(I+1)+P；N_cell是输入参考晶胞原子数，与本节重新标准化的N_primitive不同。分数及权重是项目预定义指标，非MP官方复杂度。', '',
'可见分级有实际结构分布依据，但L1/L3/L5的点群操作中位数24/24/20并非巨大落差；L8为8。尤其L5依然有19/44个立方参考，故“高等级都是低对称性”不符合数据。L1/L3/L5/L8分别有19/45、19/45、19/44、5/44个立方参考。', '',
'## 2. 原子数与成功率：总体趋势和等级内检验','',
'| 原胞原子数 | Generation 成功/已知 | Relaxation 成功/已知 | Relax未知 | 新增成功 |',
'|---|---|---|---:|---:|']
for cat in ['2–4','5–8','9–12','13–24']:
 g=r[(r.feature=='atom_bin')&(r.category==cat)].set_index('stage')
 x,y=g.loc['generation'],g.loc['relax']
 lines.append(f"| {cat} | {x.successful}/{x.known_n} ({x.rate_pct:.2f}%) | {y.successful}/{y.known_n} ({y.rate_pct:.2f}%) | {y.unknown_n} | {y.successful-x.successful} |")
lines += ['', '![原子数与关联](figures/02_atoms_and_associations.png)', '',
'误差线为Wilson 95%区间，是基于二项抽样的描述性不确定性，并不使这个固定benchmark成为随机总体样本。13–24原子已知任务0/43的区间上限约8.2%，不能外推总体概率必为零。', '',
'为了减弱等级混杂，将各指标的全样本平均秩和二元成功变量分别减去同等级均值，再求Pearson相关；称为“等级内秩相关”，不是多变量因果效应，也不等于每个等级都具有相同趋势。按等级保持成功数量进行4999次随机置换，seed=20261103；p=(1+至少同样极端的置换数)/5000。对5指标×2阶段共10项探索检验作BH校正。','',
'| 阶段 | 指标 | 已知n | 总体Spearman | 等级内秩相关 | 置换p | BH q |',
'|---|---|---:|---:|---:|---:|---:|']
for row in a.itertuples():
 lines.append(f'| {row.stage} | {row.feature} | {row.n} | {row.pooled_spearman:.3f} | {row.within_level_rank_correlation:.3f} | {row.stratified_permutation_p:.4f} | {row.bh_q_all_10_tests:.4f} |')
lines += ['',
'原胞原子数在总体与等级内均保持较强负关联。独立位点数的总体负关联（Relaxation −0.651）在等级内仅−0.079、q=0.383，说明其总体区分能力很大程度与分级共同变化。元素种类数总体−0.472、等级内却为+0.172、q=0.047；这个弱反向关系不支持“元素越多越难”的简单规律，也不足以据此声称增加元素能提高成功率。C的等级内负关联较弱（−0.165、q=0.047），不能与原子数指标当作独立贡献相加。','',
'具体等级内计数见`atom_rates_within_level.csv`。例如L1原胞2–4原子31/31成功、5–8原子11/12成功；L3分别11/11和11/16；L5的2–4原子只有1个任务且失败，因此不应宣称所有等级每个分箱都严格单调。','',
'## 3. 对称性：参考晶系差异与终态容差效应','',
'![参考晶系与候选P1敏感性](figures/03_symmetry.png)','',
'| MP参考晶系 | Generation 成功/已知 | Relaxation 成功/已知 |',
'|---|---|---|']
for cat in ['cubic','hexagonal','trigonal','tetragonal','orthorhombic','monoclinic','triclinic']:
 g=r[(r.feature=='crystal_system')&(r.category==cat)].set_index('stage')
 x,y=g.loc['generation'],g.loc['relax']
 lines.append(f'| {cat} | {x.successful}/{x.known_n} ({x.rate_pct:.2f}%) | {y.successful}/{y.known_n} ({y.rate_pct:.2f}%) |')
lines += ['',
'初始成功集中于立方和六方参考，但弛豫后四方成功22/41与六方14/26相近，均略高于立方30/61；不能把晶系排成普适的成功难度顺序。单斜1/12、三斜0/2样本少，尤其三斜无法可靠外推。', '',
'参考点群操作≤8的已知任务弛豫成功6/43（14.0%），12–24为48/92（52.2%），48为21/42（50.0%）。这不是严格单调关系；等级内关联消失，不能仅凭总体比较把高对称性当独立致因。', '',
'右图为**structure级**，不是formula级。Generation命中140个候选，P1比例0.7%，未命中177860个为25.2%；Relaxation命中1521个终态在0.01 Å下24.6%被识别为P1，在0.10 Å下仅3.2%，而未命中43487个从14.1%降到9.5%。这种现象说明匹配允许的局部畸变与严格空间群识别并不等价；不能将P1终态简单认定为预测失败，也不能说所有命中结构都恢复了参考空间群。改变的只是描述符识别容差，没有改匹配标签。', '',
'223008条候选阶段记录中11114条空间群识别随容差改变。候选来自同一formula内重复搜索，不能当作223008个独立材料；候选图仅作描述，不在此层面计算独立样本显著性。逐空间群编号分组结果见`spacegroup_match_rates.csv`，小组样本少，未把大量编号柱图塞入PPT。','',
'## 4. 弛豫新增匹配的共同特征','',
'![直接成功与新增成功对照](figures/04_relaxation_groups.png)','',
'| 互斥formula组 | n | 参考原胞N中位数 | 独立位点中位数 | 元素数中位数 | 点群操作中位数 | C中位数 |',
'|---|---:|---:|---:|---:|---:|---:|']
for name in ['Direct','New after relax','Unmatched','Unknown']:
 g=f[f.outcome_group==name]
 lines.append(f'| {name} | {len(g)} | {g.primitive_atoms.median():g} | {g.inequivalent_sites.median():g} | {g.elements.median():g} | {g.symmetry_operations.median():g} | {g.complexity_score.median():.3f} |')
lines += ['',
'新增组参考N范围3–12、独立位点中位数3，较直接命中组N=4、I=2有所扩大，说明弛豫把部分初始偏离参考的中小结构带入了当前几何匹配范围；但它没有在本数据中突破N>12的已评价任务。新增组与未命中组的点群操作中位数都为16，因此更有区分力的是规模和独立位点，而非仅有对称性标签。组别的等级构成不同，这些中位数比较不是弛豫作用的因果估计。', '',
'实际候选晶胞也有描述性规模差异：Generation命中/未命中原子数中位数3/12；Relaxation为3/5。因两阶段候选资格不同，不能将12→5解释为弛豫使每个结构原子数减少。对同一formula内部，35个Generation成功任务的命中候选原子数中位数减去该formula未命中候选中位数，再在formula间取中位为−4；Relaxation的75个成功任务此差值中位为0，说明终态总体3/5差异也包含组成/任务混杂。详见`within_formula_candidate_comparison.csv`。','',
'## 结论与改进方向','',
'- 优先把大原胞任务作为后续瓶颈诊断对象，分别检查候选覆盖、收敛数量和已收敛终态的相结构，而不是只增加一个笼统“难度”标签。现有数据支持规模关联，但尚不能区分搜索空间增大、势模型误差、特定化学体系或初始分布的独立影响。',
'- 保留对称性两种容差的报告；把几何匹配与空间群识别分开。对偏离参考的命中终态可以进一步检查位移、体积和力收敛，不能凭低空间群标签直接否定成功。',
'- 后续做受控比较：同一组成/原胞规模控制候选预算、已收敛数量、模型和优化参数，再比较生成策略。这里已知每formula1000初始候选，但弛豫收敛机会不等。',
'- 不提供跨formula总能量大小的难度解释：不同组成的总能量没有直接可比性，MP与机器学习势能量基准也不同；当前数据不能给出可靠跨体系ΔE机制归因。','',
'## 图表选择、PPT安排与复现','',
'先完成178参考与223008候选阶段记录的分析，再选出四幅最有解释价值的图：等级结构分布、原子数与控制等级的关联、对称性与容差、弛豫新增组。第五部分对应4页（第5–8页），每页一个核心问题；不重复第3、4页的整张成功率汇总表。', '',
'```bash',
'MPLCONFIGDIR=/tmp/csp-matplotlib /home/taokuijun/.Structure-search/bin/python reports/csp-analysis-20261103/structural-analysis/analyze.py',
'/home/taokuijun/.Structure-search/bin/python reports/csp-analysis-20261103/structural-analysis/verify_sources.py',
'/home/taokuijun/.Structure-search/bin/python reports/csp-analysis-20261103/structural-analysis/write_report.py',
'/home/taokuijun/.Structure-search/bin/python reports/csp-analysis-20261103/structural-analysis/build_slides.py',
'```','',
'统计中间表为本目录CSV，完整候选特征为`candidate_features.csv.gz`；4幅图同时保存PNG与PDF。`analysis_manifest.json`记录输入散列和方法，`source_verification.json`记录原始字节与提交核验，`ppt_validation.json`记录前四页保持不变及包结构检查。`issues.csv`记录特征异常，不将异常计入未匹配；本次特征异常0。', '',
'PPT中文使用微软雅黑，西文字体声明Times New Roman；独立科学图使用环境已有的Times兼容Nimbus Roman并在PDF嵌入。没有安装新依赖。图表已直接查看检查；当前环境没有Office渲染器，未进行整份PPT的原生视觉渲染。','']
(HERE/'report.md').write_text('\n'.join(lines))
print(HERE/'report.md')
