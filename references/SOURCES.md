# 参考文献与原文清单

本目录提供论文 `paper/main.tex` 全部 10 条参考文献的**核验记录**与**可合法公开获取的原文 PDF**。
所有条目均经网络检索核对作者、刊物、卷期与页码；未使用任何未经核实的文献。

## 一、已附原文 PDF（`originals/`）

| 文件 | 对应文献 | 版本性质 | 来源 |
|---|---|---|---|
| `burke_hsiang_miguel_2015_nature.pdf` | Burke, Hsiang & Miguel (2015), *Nature* 527: 235–239 | 开放获取作者存档版（55 页，含附录） | UC eScholarship |
| `dell_jones_olken_2014_jel.pdf` | Dell, Jones & Olken (2014), *JEL* 52(3): 740–798 | 期刊正式版 | MIT Economics 公开页 |
| `graffzivin_neidell_2014_jle.pdf` | Graff Zivin & Neidell (2014), *JLE* 32(1): 1–26 | 期刊正式版 | UCSD GPS 教师主页 |
| `yang_shi_chen_2020_ceq.pdf` | 北京大学国家发展研究院工作论文（中文，2020） | 中文工作论文 PDF（字体为自定义编码，文本不可提取） | nsd.pku.edu.cn |
| `somanathan_etal_2021_jpe_wp.pdf` | Somanathan et al. (2021), *JPE* 129(6): 1797–1827 | 作者机构库工作论文版（RWI Economic Papers） | rwi-essen.de |
| `addoum_ng_ortizbobea_2020_rfs.pdf` | Addoum, Ng & Ortiz-Bobea (2020), *RFS* 33(3): 1331–1366 | 作者主页公开版 | Cornell Dyson |

> 注：中文工作论文 PDF 因内嵌自定义字体编码，机器抽取文本为字形编号；该文件仅作原文留存，
> 未被论文引用为参考文献，列此仅供核查数据可得性的背景材料。

## 二、正式版受订阅限制、提供核验地址与书目信息

| 文献 | 核验来源 | DOI / 正式出处 |
|---|---|---|
| Deschênes & Greenstone (2007), *AER* 97(1): 354–385 | AEA / RePEc 书目记录 | 10.1257/aer.97.1.354 |
| Zhang, Deschenes, Meng & Zhang (2018), *JEEM* 88: 1–17 | IDEAS/RePEc `eee:jeeman:v:88:y:2018:i:c:p:1-17` | 10.1016/j.jeem.2017.11.001 |
| Li, Cong, Gu & Zhang (2021), *China Economic Review* 69: 101647 | 期刊书目记录（ScienceDirect） | 10.1016/j.chieco.2021.101647 |
| Somanathan et al. (2021), *JPE* 129(6): 1797–1827 | Scopus / JPE 书目记录 | 10.1086/713733 |
| Addoum et al. (2020), *RFS* 33(3): 1331–1366 | 期刊书目记录 | 10.1093/rfs/hhz126 |
| 陈诗一、陈登科（2018），《经济研究》第2期 | 复旦大学经济学院、南开大学中国经济研究中心书目页 | 中文期刊正式版（订阅获取） |
| 李承政、李旭辉、顾海英（2019），《城市与环境研究》第1期 | 暨南大学经济与社会研究院教师简历页所列发表记录 | 中文期刊正式版 |

## 三、中文顶刊表达词典

`docs/expression_dictionary.csv` 为参照 2023 年前中文顶级经济期刊常用句式构建的
**主谓宾表达词典**（30 条），字段包括主语、谓语、宾语/补语、完整句式模板、功能位置、
参照来源与用法说明，供写作一致性检查与 RAG 检索参考。参照来源主要为
《经济研究》2018 年第 2 期（陈诗一、陈登科）及中文顶刊通用实证写作范式；
词典为句式归纳而非原文逐字引用。

## 四、原文抓取脚本

`references/fetch_originals.py` 记录上述 PDF 的公开下载地址，可在联网环境重新抓取；
脚本对已存在且以 `%PDF` 开头的文件自动跳过，避免重复请求。
