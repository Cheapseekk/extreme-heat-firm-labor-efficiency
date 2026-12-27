#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""从 outputs/tables_a 的实测结果生成 LaTeX 表格（保证论文数字与代码输出严格一致）。"""
import csv
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "outputs" / "tables_a"
DST = Path(__file__).parent / "tables"
DST.mkdir(parents=True, exist_ok=True)


def load(name):
    with open(SRC / f"{name}.csv", encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def fnum(v, nd=4):
    try:
        return f"{float(v):.{nd}f}"
    except (TypeError, ValueError):
        return ""


def stars(t):
    try:
        a = abs(float(t))
    except (TypeError, ValueError):
        return ""
    return "***" if a >= 2.576 else ("**" if a >= 1.96 else ("*" if a >= 1.645 else ""))


def bse(beta, se, t, nd=4):
    return f"{fnum(beta, nd)}{stars(t)} & ({fnum(se, nd)})"


def wrap(body, label, caption, notes, spec="lcccc"):
    return (f"\\begin{{table}}[htbp]\\centering\n"
            f"\\caption{{{caption}}}\n\\label{{{label}}}\n"
            f"\\footnotesize\\begin{{tabular}}{{{spec}}}\n{body}\n\\end{{tabular}}\n"
            f"\\vspace{{4pt}}\n"
            f"\\parbox{{\\textwidth}}{{\\footnotesize {notes}}}\n"
            f"\\end{{table}}\n")


def t1():
    r = load("T1_descriptive")
    body = r"\toprule 变量 & 观测值 & 均值 & 标准差 & 1\% 分位 & 中位数 & 99\% 分位 \\" + "\n\\midrule\n"
    name = {"labor_eff": "单位薪酬产出（对数）", "heat_anom10": "高温距平（10 日）",
            "heat35": "高温日数（35$^{\\circ}$C 以上）", "heat37": "极端高温日数（37$^{\\circ}$C 以上）",
            "wet_heat": "湿热复合日数", "ln_rev": "营业收入（对数）", "roa100": "总资产收益率（\\%）",
            "cost_ratio": "营业成本率", "ocf_ratio": "经营现金流/营收", "invest_ratio": "投资率",
            "size": "企业规模（对数资产）", "lev": "资产负债率"}
    for x in r:
        body += (f"{name.get(x['var'], x['var'])} & {x['N']} & {fnum(x['mean'],3)} & "
                 f"{fnum(x['sd'],3)} & {fnum(x['p1'],3)} & {fnum(x['p50'],3)} & {fnum(x['p99'],3)} \\\\\n")
    body += r"\bottomrule"
    return wrap(body, "tab:desc", "主要变量描述性统计",
                "注：样本为 2010--2024 年 A 股非金融类上市公司年度观测；连续变量按年度在 1\\% 与 99\\% 分位缩尾。"
                "高温变量由 NASA POWER 逐日 0.5$^{\\circ}$ 网格聚合至企业注册地所在网格。",
                "lcccccc")


def t2():
    r = load("T2_baseline")
    n = len(r)
    body = r"\toprule" + " & " + " & ".join(f"({i+1})" for i in range(n)) + r" \\" + "\n\\midrule\n"
    body += "高温距平（10 日） & " + " & ".join(fnum(x["beta"]) + stars(x["t"]) for x in r) + r" \\" + "\n"
    body += " & " + " & ".join(f"({fnum(x['se'])})" for x in r) + r" \\" + "\n"
    body += "t 值 & " + " & ".join(fnum(x["t"], 2) for x in r) + r" \\" + "\n\\midrule" + "\n"
    body += "企业固定效应 & " + " & ".join(["是"] * n) + r" \\" + "\n"
    body += "省份$\\times$年份固定效应 & " + " & ".join(
        "是" if "prov_year" in x["fe"] else "否" for x in r) + r" \\" + "\n"
    body += "年份固定效应 & " + " & ".join(
        "是" if "year_fe" in x["fe"] else "否" for x in r) + r" \\" + "\n"
    body += "控制变量 & " + " & ".join("是" if x["controls"] == "True" else "否" for x in r) + r" \\" + "\n"
    body += "聚类层级 & " + " & ".join("城市" if x["cluster"] == "city" else "省$\\times$年" for x in r) + r" \\" + "\n"
    body += "聚类数 & " + " & ".join(x["clusters"] for x in r) + r" \\" + "\n"
    body += "观测值 & " + " & ".join(x["N"] for x in r) + r" \\" + "\n\\bottomrule"
    return wrap(body, "tab:baseline", "基准回归：极端高温冲击与单位薪酬产出",
                "注：被解释变量为 $\\ln($营业收入$/$支付给职工的现金$)$。第 (4) 列解释变量为高温日数水平值（除以 10），"
                "其余列为相对 2000--2009 年历史常态的距平（除以 10）。括号内为按地级市（第 (5) 列为省份$\\times$年份）"
                "聚类的稳健标准误；$^{***}$、$^{**}$、$^{*}$ 分别表示 1\\%、5\\%、10\\% 显著性水平。",
                "l" + "c" * n)


def t3():
    r = load("T3_outcomes")
    body = r"\toprule 被解释变量 & 系数 & 标准误 & t 值 & 观测值 \\" + "\n\\midrule\n"
    nm = {"labor_eff": "单位薪酬产出（对数）", "ln_rev": "营业收入（对数）",
          "ln_emp_rev": "人均营业收入（对数）", "roa100": "总资产收益率",
          "cost_ratio": "营业成本率", "ocf_ratio": "经营现金流/营收", "invest_ratio": "投资率"}
    for x in r:
        body += (f"{nm[x['y']]} & {fnum(x['beta'])}{stars(x['t'])} & ({fnum(x['se'])}) & "
                 f"{fnum(x['t'],2)} & {x['N']} \\\\\n")
    body += r"\bottomrule"
    return wrap(body, "tab:outcomes", "高温距平对其他经营结果的影响",
                "注：各行均为独立回归，解释变量为高温距平（10 日），包含企业固定效应、省份$\\times$年份固定效应与控制变量，"
                "按地级市聚类。",
                "lcccc")


def t4():
    r = load("T4_intensity")
    body = r"\toprule 解释变量 & 系数 & 标准误 & t 值 & 观测值 \\" + "\n\\midrule\n"
    nm = {"heat_anom10": "高温距平（10 日）", "heat35_10": "高温日数水平值（10 日）",
          "heat37_10": "37$^{\\circ}$C 以上日数（10 日）", "gdd_anom100": "高温强度距平（100$^{\\circ}$C$\\cdot$日）",
          "wet_heat_10": "湿热复合日数（10 日）", "bin_1": "温度箱 [30,33)（日）",
          "bin_2": "温度箱 [33,35)（日）", "bin_3": "温度箱 [35,37)（日）",
          "bin_4": "温度箱 [37,$+\\infty$)（日）"}
    for x in r:
        key = x["x"] if x["spec"] == "temperature_bins" else x["spec"]
        body += (f"{nm.get(key,key)} & {fnum(x['beta'])}{stars(x['t'])} & ({fnum(x['se'])}) & "
                 f"{fnum(x['t'],2)} & {x['N']} \\\\\n")
    body += r"\bottomrule"
    return wrap(body, "tab:intensity", "高温强度、阈值与温度箱",
                "注：被解释变量为单位薪酬产出（对数）。温度箱回归以 [25,30) 为基准组，同时纳入五个温度箱天数、"
                "控制变量、企业固定效应与省份$\\times$年份固定效应，按地级市聚类。",
                "lcccc")


def t5():
    r = load("T5_heterogeneity")
    body = r"\toprule 分组 & 系数 & 标准误 & t 值 & 观测值 \\" + "\n\\midrule\n"
    for x in r:
        body += (f"{x['group']} & {fnum(x['beta'])}{stars(x['t'])} & ({fnum(x['se'])}) & "
                 f"{fnum(x['t'],2)} & {x['N']} \\\\\n")
    body += r"\bottomrule"
    return wrap(body, "tab:hetero", "异质性分析",
                "注：各行为分组回归，解释变量为高温距平（10 日），设定与主规格一致，按地级市聚类。"
                "劳动密集型按企业平均薪酬/营收是否高于中位数划分；历史高温地区按 2000--2009 年网格高温日数均值是否高于中位数划分。",
                "lcccc")


def t6():
    x = load("T6_iv")[0]
    body = (r"\toprule 项目 & 估计值 \\" + "\n\\midrule\n"
            f"2SLS 系数 & {fnum(x['beta'])}{stars(x['t'])} \\\\\n"
            f" & ({fnum(x['se'])}) \\\\\n"
            f"一阶段系数 $\\pi$ & {fnum(x['first_pi'])} \\\\\n"
            f" & ({fnum(x['first_se'])}) \\\\\n"
            f"一阶段 F 统计量 & {fnum(x['first_f'],2)} \\\\\n"
            f"观测值 & {x['N']} \\\\\n"
            f"聚类数 & {x['clusters']} \\\\\n" + r"\bottomrule")
    return wrap(body, "tab:iv", "工具变量估计（Shift-Share 设计）",
                "注：工具变量为 $sd_g(2000\\!-\\!2009) \\times$ 当年全国高温距平均值，"
                "其中 $sd_g$ 为网格历史高温日数标准差。括号内为按地级市聚类的稳健标准误；"
                "设定含企业固定效应、省份$\\times$年份固定效应与控制变量。",
                "lc")


def t7():
    r = load("T7_robustness")
    body = r"\toprule 检验 & 系数 & 标准误 & t 值 & 观测值 \\" + "\n\\midrule\n"
    nm = {"heat_lead1": "超前一期高温距平", "heat_lag1": "滞后一期高温距平",
          "剔除2020年": "剔除 2020 年", "平衡面板": "平衡面板",
          "安慰剂均值(500次)": "安慰剂检验（500 次）均值"}
    for x in r:
        t = "" if x["spec"].startswith("安慰剂") else fnum(x["t"], 2)
        st = "" if x["spec"].startswith("安慰剂") else stars(x["t"])
        body += (f"{nm.get(x['spec'],x['spec'])} & {fnum(x['beta'])}{st} & ({fnum(x['se'])}) & "
                 f"{t} & {x['N']} \\\\\n")
    body += r"\bottomrule"
    return wrap(body, "tab:robust", "稳健性、超前滞后与安慰剂检验",
                "注：安慰剂检验在每年内随机置换企业所受高温距平并重复 500 次，报告系数分布均值与标准差，"
                "不报告 t 统计量；正文中给出 |安慰剂系数| $\\geq$ |基准系数| 的比例。其余各行设定与主规格一致。",
                "lcccc")


def main():
    for name, fn in [("T1_descriptive", t1), ("T2_baseline", t2), ("T3_outcomes", t3),
                     ("T4_intensity", t4), ("T5_heterogeneity", t5),
                     ("T6_iv", t6), ("T7_robustness", t7)]:
        (DST / f"{name}.tex").write_text(fn(), encoding="utf-8")
        print("wrote", name)


if __name__ == "__main__":
    main()
