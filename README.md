# 极端高温冲击与企业劳动效率

> 中国 A 股上市公司注册地精细气象暴露与财务报表的实证研究
> 中文写作 · 《经济研究》体例 · LaTeX 源文件 + PDF · 两套独立 Harness 全流程复现

## 1. 研究概览

本文把 A 股上市公司**注册地址**解析至 0.5°×0.5° 经纬度网格，并与 NASA POWER 逐日气象数据匹配，
构建 2010—2024 年 **63,688 个企业—年度观测**（5,148 家企业、279 个地级市、465 个省×年单元）的独特面板。
以"当年 35°C 以上高温日数相对 2000—2009 年历史常态的距平"度量极端高温冲击，
借助**企业固定效应 + 省份×年份固定效应**识别同省同年跨网格气象差异。

主结果：高温距平每增加 10 日，单位薪酬产出 $\ln(\text{营业收入}/\text{职工薪酬现金})$
下降约 **0.6%**（城市聚类稳健 t = 1.87，10% 水平显著）。效应集中于劳动密集型与历史高温地区企业；
营业收入、盈利能力、成本率、经营现金流与投资率均无显著变化，指向劳动投入效率与补偿性薪酬压力渠道。
Shift-Share 工具变量、500 次年内随机置换安慰剂、超前滞后、剔除 2020 与平衡面板检验支持方向性结论。
论文对边缘显著性、IV 精度与排除限制均作审慎披露。

## 2. 数据合规声明

**全部原始数据来自公开接口 / 公开仓库，无任何商业数据库，可完整上传 GitHub：**

| 数据 | 来源 |
|---|---|
| A 股年报三表、公司简介 | 东方财富公开财报接口 `datacenter-web.eastmoney.com` |
| 行政区划经纬度 | GitHub `sfyc23/China-zip-code-latitude-and-longitude` |
| 注册地址解析 | 开源 Python 包 `cpca` |
| 逐日气象 | NASA POWER `temporal/daily/point` 公开 API |

因 NASA API 限流（HTTP 429），最终取得 656/860 个网格，覆盖 **99.75%** 的企业—年度观测；
缺失网格如实记录于 `outputs/logs/fetch_raw.log`，未插值或虚构。两套 Harness 在同一份缓存原始数据上执行。

## 3. 目录结构

```
data_acquisition/fetch_raw.py      # 原始数据抓取（可 --stage 分步执行）
data_acquisition/make_public_data.py  # 生成轻量聚合气象表
harness_a/                        # 配置驱动 pandas + 交替投影去均值（独立管线 A）
harness_b/                        # 标准库 csv 逐行解析 + 稀疏虚拟变量法方程（独立管线 B）
docs/SPEC.md                      # 两套 Harness 共同遵循的数学契约
docs/consistency_check.py         # 逐格一致性核查
docs/consistency_report.md        # 一致性核查结果
docs/ERROR_ANALYSIS.md / .pdf     # 1–2 页 A4 实证结果不一致原因分析（加分项）
docs/expression_dictionary.csv    # 参照 2023 年前中文顶刊构建的主谓宾表达词典
outputs/tables_a/ outputs/tables_b/  # 两套独立生成的 7 张结果表（CSV + JSON）
outputs/logs/                     # 抓取日志、各次运行日志与标准输出
paper/main.tex                    # LaTeX 源（ctexart / xelatex）
paper/main.pdf                    # PDF（本环境由 render_pdf.py 生成，内容与 .tex 一致）
paper/tables/*.tex                # 由实测结果自动生成的 LaTeX 表格
paper/make_tables.py              # 结果 → LaTeX 表格
paper/render_pdf.py               # 无 TeX 环境下的 PDF 渲染（ReportLab + 系统中文字体）
references/                       # 参考文献核验清单、原文 PDF、抓取脚本
```

## 4. 完整复现流程

```bash
pip install pandas numpy scipy statsmodels cpca "setuptools<81" linearmodels reportlab pypdf

# (1) 从公开接口抓取全部原始数据（可重下；已有缓存会自动跳过）
python3 data_acquisition/fetch_raw.py --stage all           # 或分 --stage org/financial/geo/nasa
python3 data_acquisition/make_public_data.py

# (2) 两套独立 Harness 从原始数据完整跑全流程
python3 harness_a/run_harness_a.py
python3 harness_b/run_harness_b.py

# (3) 逐格一致性核查（必须全部 PASS）
python3 docs/consistency_check.py

# (4) 生成论文表格与 PDF
python3 paper/make_tables.py
python3 paper/render_pdf.py       # 无 TeX 时；有 TeX 时用：xelatex paper/main.tex
```

预期输出：`outputs/tables_a/` 与 `outputs/tables_b/` 各 7 张表逐格一致
（绝对容差 1e-8、相对容差 1e-6），500 次安慰剂系数分布逐元素最大绝对差 5.2×10⁻¹⁷。

## 5. 两套 Harness 的架构差异

| | Harness A | Harness B |
|---|---|---|
| 数据解析 | pandas `read_csv` / `merge` / `groupby` | Python 标准库 `csv` 逐行 + 手工字典索引 |
| 固定效应吸收 | `np.bincount` 交替投影去均值（迭代） | 稀疏虚拟变量矩阵 `D`，`(D'D)` SuperLU 分解一次精确投影 |
| 秩的计算 | 并查集求二分图连通分量 `C` | 并查集求连通分量并各丢弃一个虚拟变量 |
| 聚类稳健方差 / 2SLS | pandas/numpy 手工构造 | NumPy 独立实现，同一 SPEC 公式 |
| 配置 | JSON 配置驱动 | 仅读取配置中的公开数值契约，无共享代码 |

两套实现**不共享任何代码模块**，仅共享 `docs/SPEC.md` 的数学定义与 `harness_a/config.json` 的公开参数。
首次运行出现 B 的稀疏矩阵奇异与样本量不一致，按"结果不一致必须重做"的要求全部修正并重跑；
真实错误记录与分析见 `docs/ERROR_ANALYSIS.pdf`。

## 6. 交付清单

- 论文：`paper/main.tex`、`paper/main.pdf`（中文、摘要 ≤300 字、《经济研究》体例）
- 数据：`data/raw/`（原始）、`data/processed/`（面板与聚合数据）
- 代码：`data_acquisition/`、`harness_a/`、`harness_b/`、`paper/`、`docs/`
- 参考文献：`references/SOURCES.md`、`references/originals/*.pdf`、`docs/expression_dictionary.csv`
- 日志与对话记录：`outputs/logs/`；完整会话记录见内部交付包（不上传公开仓库）
- 一致性与错误分析：`docs/consistency_report.md`、`docs/ERROR_ANALYSIS.pdf`

## 7. 已知局限

注册地址不等同于全部生产经营场所；网格气温为再分析产品，无法刻画厂区微气候；
公开财报缺少工时与高温津贴明细，无法严格分离"效率下降"与"补偿性薪酬上升"；
主规格为 10% 水平边缘显著，IV 与部分异质性分组不显著；论文未选择性汇报显著性。
