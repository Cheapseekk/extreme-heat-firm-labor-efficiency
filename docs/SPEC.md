# 实证规范（两套 Harness 的共同契约）

> 本文件仅规定**数据与估计量的数学定义**，不提供任何共享代码。Harness A 与 Harness B 各自从 `data/raw/` 独立读取原始数据、独立解析与清洗、独立实现估计与标准误，以便交叉验证。

## 1. 原始数据（全部公开、可从零重下）
| 文件 | 来源 | 说明 |
|---|---|---|
| `em_annual/em_{income,balance,cashflow}_annual.csv` | 东方财富公开财报接口 `datacenter-web.eastmoney.com`，`RPT_DMSK_FN_*`，`REPORT_DATE=YYYY-12-31`，2010–2024 | 年度利润表、资产负债表、现金流量表 |
| `em_org_info.csv` | 同上，`RPT_F10_BASIC_ORGINFO` | 公司注册地、员工数、行业、上市日期、实际控制人 |
| `china_region_coords.csv` | GitHub `sfyc23/China-zip-code-latitude-and-longitude` | 省—市—区县经纬度和邮编 |
| `firm_geo_raw.csv` | 由注册地经 `cpca` 解析后与坐标表逐级匹配得到 | 24,830/24,915 家公司匹配成功；网格按 0.5°×0.5° 归集 |
| `nasa_daily/G*.csv` | NASA POWER `temporal/daily/point`，`T2M_MAX,T2M,RH2M,PRECTOTCORR`，2000-01-01 至 2024-12-31 | 860 个 0.5° 网格逐日气象；`-999` 视为缺失 |

## 2. 样本筛选（两套完全一致）
1. 三张财报按 `(SECUCODE, REPORT_DATE)` 内连接；仅保留年报（`REPORT_DATE` 月份=12）。
2. 与 `firm_geo_raw.csv` 按 `SECUCODE` 左连接，剔除 `p_std`、`c_std`、`grid_id` 缺失者。
3. 剔除金融业（`INDUSTRYCSRC1` 以「金融业」开头）。
4. 剔除 `TOTAL_OPERATE_INCOME <= 0`、`TOTAL_ASSETS <= 0`、`PAY_STAFF_CASH <= 0` 或关键变量缺失观测。
5. 对连续变量按**年度**在 1% 与 99% 分位数缩尾（线性插值分位数）。
6. 年份范围 2010–2024。

## 3. 气象暴露变量（按 grid_id × year 聚合）
- `heat35` = 当年 `T2M_MAX >= 35` 的天数（标准高温日）
- `heat37` = 当年 `T2M_MAX >= 37` 的天数
- `heat_gdd` = 当年 `Σ max(T2M_MAX − 35, 0)`（高温强度，℃·日）
- `wet_heat` = 当年 `T2M_MAX >= 33 且 RH2M >= 60` 的天数（湿热复合暴露）
- `tmean`, `rh_mean`, `precip` = 当年 `T2M` 均值、`RH2M` 均值、`PRECTOTCORR` 合计
- 历史常态（baseline）：同一 `grid_id` 在 **2000–2009** 年的均值
- `heat_anom = heat35 − baseline(heat35)`；主解释变量 `heat_anom10 = heat_anom / 10`（每偏离历史常态 10 个高温日）
- `gdd_anom100 = (heat_gdd − baseline(heat_gdd)) / 100`
- `precip_anom = precip − baseline(precip)`
- `heat_bins`：按 `T2M_MAX` 划分区间 `[25,30), [30,33), [33,35), [35,37), [37,+∞)` 的天数，以 `[25,30)` 为基准组

## 4. 企业财务变量
- `labor_eff = ln(TOTAL_OPERATE_INCOME / PAY_STAFF_CASH)`（**主被解释变量**：单位薪酬产出，劳动效率代理）
- `ln_rev = ln(TOTAL_OPERATE_INCOME)`；`ln_emp_rev = ln(TOTAL_OPERATE_INCOME / EMP_NUM)`（稳健性）
- `roa100 = 100 × PARENT_NETPROFIT / TOTAL_ASSETS`
- `cost_ratio = OPERATE_COST / TOTAL_OPERATE_INCOME`
- `ocf_ratio = NETCASH_OPERATE / TOTAL_OPERATE_INCOME`
- `invest_ratio = CONSTRUCT_LONG_ASSET / TOTAL_ASSETS`
- 控制变量：`size = ln(TOTAL_ASSETS)`、`lev = TOTAL_LIABILITIES / TOTAL_ASSETS`、`cash_ratio = MONETARYFUNDS / TOTAL_ASSETS`、`firm_age = ln(year − listing_year + 1)`（下限为 1）、`precip_anom`

## 5. 固定效应与聚类推断
- 主规格：`Y = β·heat_anom10 + γ'X + α_i + δ_{province×year} + ε`
- 其余规格：`α_i + δ_year` 或 `α_i + δ_{province×year}`
- 标准误：默认按**地级市 `c_std`** 聚类；主规格同时报告按 **省份×年份** 聚类。
- 精确聚类稳健协方差（含双向固定效应虚拟变量）：
  `V = (X̃'X̃)^{-1} [ Σ_g s_g s_g' ] (X̃'X̃)^{-1} × G/(G−1) × (N−1)/(N−K_total)`
  其中 `X̃ = M_D X` 为对固定效应虚拟变量矩阵 `D` 残差化后的解释变量，`e = M_D(y − Xβ)` 为残差，`s_g = Σ_{i∈g} X̃_i e_i`，`K_total = rank(D) + k`（含截距）。两套 Harness 必须使用同一有限样本校正。

## 6. 识别策略
1. **省内相对高温距平**：`province×year` 固定效应吸收省级年度经济/政策/宏观天气冲击，识别来自同省同年不同区县网格之间的高温暴露差异；企业固定效应吸收不随时间变化的地理与企业文化特征。
2. **工具变量（Bartik/Shift-Share）**：`IV_{gt} = sd_g(2000–2009 年 heat35) × national_anom_t`，其中 `national_anom_t` 为当年全国网格 `heat35` 相对 2000–2009 均值的平均偏离。一阶段 F 与 2SLS 聚类稳健标准误同时报告。
3. **安慰剂检验**：在每年内随机置换企业所受 `heat_anom10`，重复 500 次，检验系数分布是否以 0 为中心。
4. **超前/滞后检验**：`heat_anom10(t+1)` 作为安慰剂（未来天气不应影响当期经营），`heat_anom10(t−1)` 检验滞后效应。
5. **异质性/适应性**：按劳动密集型（企业平均薪酬/营收高于中位数）、历史高温地区（baseline heat35 高于中位数）、产权性质、制造业分组。

## 7. 输出表格清单（两套必须逐格一致）
- `T1_descriptive`：主要变量描述性统计
- `T2_baseline`：基准回归（5 列，含不同 FE、水平值、不同聚类）
- `T3_outcomes`：其他经营结果（ln_rev、roa100、cost_ratio、ocf_ratio、invest_ratio）
- `T4_intensity`：高温强度、阈值与温度箱、湿热复合暴露
- `T5_heterogeneity`：分组异质性
- `T6_iv`：2SLS 与一阶段
- `T7_robustness`：安慰剂、超前/滞后、剔除 2020、平衡面板

所有表格以 CSV 输出到 `outputs/tables_a/` 与 `outputs/tables_b/`，并附 JSON 精确实测值用于自动比对。
