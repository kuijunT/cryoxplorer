请先分析当前项目架构，并根据当前实现与目标需求进行差异分析和重新设计。

注意：当前阶段只进行架构分析和方案设计，不修改代码，不生成
patch，不直接实现功能。请先理解现有代码结构、模块职责和数据流，再提出方案。

背景： 当前项目已有 Materials Project
数据获取功能、download_mp_references.py、CSV输入处理、reference
CIF管理以及matching模块。

目标： 重新定义 datasets 模块，将其设计为整个项目的 Input Data
Layer（输入数据层）。datasets 不负责具体计算，而负责： 1. 数据获取（Data
Acquisition） 2. 数据标准化（Data Standardization） 3. 数据补全（Data
Enrichment） 4. 数据验证（Data Validation） 5. 数据组织（Data
Organization）

目标是保证进入后续模块（如matching）的输入数据完整、规范，matching不需要关心数据来源、MP查询、CIF生成、字段缺失等问题。

## 一、目标功能

### 1. 标准化 dataset CSV 构建

支持输入简单CSV或者直接在MP数据库中随机抽取结构，例如：

``` csv
formula
Li3PS4
Li7La3Zr2O12
```

datasets根据formula： - 查询Materials Project -
获取material_id、composition、structure等信息 - 生成标准化dataset.csv

例如：

``` csv
formula,material_id,composition,structure,reference_cif
```

该文件可直接供后续模块调用。

### 2. reference CIF管理

支持两种模式：

#### 模式A：用户提供CIF

输入：

    references/
    ├── ref_Li3PS4.cif
    ├── ref_Li7La3Zr2O12.cif

规则：

    ref_{formula}.cif

datasets自动： - 扫描reference目录 - 从文件名解析formula -
与CSV中的formula匹配 - 将路径写入dataset.csv中的reference_cif字段

#### 模式B：自动从MP获取CIF

如果用户没有提供CIF： - 根据formula查询MP - 获取reference structure -
生成CIF - 保存为ref\_{formula}.cif - 自动填充reference_cif字段

最终输出：

    dataset/
    ├── dataset.csv
    └── references/
        └── ref_Li3PS4.cif

dataset.csv至少包含：

    formula
    material_id
    composition
    structure
    reference_cif
    metadata

## 二、请分析当前项目

### 1. 项目架构分析

检查： - 项目目录结构 - CLI入口 - datasets模块 - matching模块 -
当前数据流

说明： - 数据从哪里进入系统 - 如何流向matching - CSV在哪里读取 -
reference CIF在哪里读取

要求说明函数级调用关系，而不是只列文件名。

### 2. datasets当前功能分析

分析： - 当前datasets有哪些模块 - 每个模块职责 - 是否符合Input Data
Layer定位 - 是否已有： - MP查询 - dataset生成 - CIF管理 - 数据验证

指出： 哪些功能应该保留、重构、新增。

### 3. download_mp_references.py分析

分析： - 输入 - 输出 - MP查询流程 - CIF生成流程 - CSV更新流程

指出： 哪些逻辑应该迁移到datasets。

## 三、当前实现与目标设计差异分析

请生成：

  功能                当前实现   目标需求   缺失   建议
  ------------------- ---------- ---------- ------ ------
  MP查询                                           
  dataset生成                                      
  reference CIF管理                                
  CIF匹配                                          
  数据验证                                         
  缓存机制                                         
  错误处理                                         

## 四、重新设计datasets架构

请重新设计推荐模块，例如：

    src/datasets/
        builder.py       # dataset构建入口
        mp_client.py     # Materials Project查询
        reference.py     # CIF管理
        validator.py     # 数据验证
        schema.py        # 数据格式定义
        loader.py        # dataset读取

说明： - 每个模块职责 - 模块之间调用关系

## 五、设计完整数据流程

请设计：

输入formula CSV

↓

dataset builder

↓

查询MP / 匹配reference CIF

↓

生成标准dataset

↓

数据验证

↓

输出dataset.csv + reference CIF

## 六、CLI设计

设计datasets相关命令，例如：

``` bash
cryox dataset build input.csv
```

支持：

    --reference-dir
    --from-mp

说明： - CLI结构 - command组织方式 - CLI调用哪些Python API

## 七、Python API设计

设计核心接口，例如：

``` python
build_dataset()
query_mp_structures()
prepare_reference_cifs()
validate_dataset()
```

说明： - 输入 - 输出 - 职责 - 调用关系

## 八、matching接口设计

重新定义模块关系：

datasets：

    raw input
    ↓
    standardized dataset

matching：

    dataset.csv
    ↓
    matching计算

分析： - matching是否需要修改 - 如何保持兼容

## 九、工程考虑

分析：

1.  缓存机制： 是否需要cache避免重复查询MP？

2.  多候选结构： MP返回多个material_id时如何选择、排序、保存？

3.  异常处理： 包括：

-   formula不存在
-   MP查询失败
-   CIF损坏
-   reference缺失
-   CSV格式错误

4.  测试方案： 设计：

-   dataset builder测试
-   MP查询测试
-   CIF匹配测试
-   CLI测试
-   matching集成测试

## 最终输出格式

请按照：

1.  当前项目架构分析
2.  当前数据流分析
3.  datasets当前功能分析
4.  download_mp_references.py分析
5.  当前实现与目标差异
6.  datasets重新设计方案
7.  模块结构设计
8.  数据流程设计
9.  CLI设计
10. API设计
11. matching接口设计
12. 测试方案
13. 风险分析
14. 实施步骤

输出一个.md文件。

再次强调： 当前只进行分析和设计，不修改代码。
