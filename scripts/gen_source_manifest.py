#!/usr/bin/env python3
"""扫描知识库全部文档，提取每份文档自述的来源机构/URL/日期，生成来源清单 md。"""
import os, re, glob, datetime

KB = "/Users/shiqile/Desktop/xiecheng/knowledge_base"
OUT = "/Users/shiqile/Desktop/xiecheng/知识库文档来源清单_2026-09-30.md"

URL_MD = re.compile(r"\]\((https?://[^)]+)\)")
URL_RAW = re.compile(r"(?:URL[:：]\s*)?(https?://[^\s，。；）)`>]+)")
SRC = re.compile(r"(?:资料来源|发布机构|发布平台)\**[:：]\s*\**([^；。\n*]+)")
DATE = re.compile(r"(核验日期|查阅日期|来源发布日期|来源更新日期|成文日期)\**[:：\s]+([0-9]{4}-[0-9]{2}-[0-9]{2})")
OFFICIAL_HOSTS = ("shanghai.gov.cn", "nia.gov.cn", "chinatax.gov.cn", "caac.gov.cn",
                  "12306.cn", "shairport.com", "shanghaiairport.com", "shanghaimuseum.cn")


def scan(rel):
    txt = open(os.path.join(KB, rel), encoding="utf-8").read()
    head = txt[:1800]
    urls = URL_MD.findall(txt) + URL_RAW.findall(txt)
    seen, u2 = set(), []
    for u in urls:
        u = u.rstrip(".,。；，")
        if u not in seen:
            seen.add(u); u2.append(u)
    m = SRC.search(head)
    org = m.group(1).strip().strip("*").strip() if m else ""
    dates = {}
    for k, v in DATE.findall(head):
        dates.setdefault(k, v)
    if "二手概述" in head:
        dtype = "二手概述（非官方全文）"
    elif ("事实摘要" in head) or ("依据官方" in head) or ("官方资料整理" in head) \
            or any(any(h in u for h in OFFICIAL_HOSTS) for u in u2):
        dtype = "官方资料事实摘要"
    elif rel.startswith("airport/facilities"):
        dtype = "官网服务设施整理"
    else:
        dtype = "整理摘要"
    return {"rel": rel, "dtype": dtype, "org": org, "urls": u2, "dates": dates}


def date_cell(d):
    v = d.get("核验日期") or d.get("查阅日期") or ""
    extra = []
    for k in ("来源发布日期", "来源更新日期", "成文日期"):
        if d.get(k) and d[k] != v:
            extra.append(f"{k.replace('来源','').replace('日期','')} {d[k]}")
    return (v + ("<br>(" + "；".join(extra) + ")" if extra else "")) or "—"


def esc(s):
    return s.replace("|", "\\|").replace("\n", " ").strip()


def table(rows):
    out = ["| 文档 | 类型 | 来源机构 / 平台 | 来源 URL | 核验/查阅日期 |",
           "| --- | --- | --- | --- | --- |"]
    for r in rows:
        name = os.path.basename(r["rel"]).replace(".md", "")
        urls = "<br>".join(r["urls"]) if r["urls"] else "—（文档未提供具体 URL）"
        out.append("| %s | %s | %s | %s | %s |" % (
            esc(name), r["dtype"], esc(r["org"]) or "—", urls, date_cell(r["dates"])))
    return "\n".join(out)


topics = [scan(os.path.relpath(p, KB)) for p in sorted(glob.glob(f"{KB}/airport/*.md"))]
adds = [scan(os.path.relpath(p, KB)) for p in sorted(glob.glob(f"{KB}/airport/official_additions/*.md"))]
facs = [scan(os.path.relpath(p, KB)) for p in sorted(glob.glob(f"{KB}/airport/facilities/*.md"))]
atts = [scan(os.path.relpath(p, KB)) for p in sorted(glob.glob(f"{KB}/attractions/*.md"))]
pdfs = glob.glob(f"{KB}/airport/*.pdf")

n_url = sum(1 for r in topics + adds + facs + atts if r["urls"])
lines = []
lines.append("# 浦东机场 App 知识库 · 文档准确来源清单\n")
lines.append(f"- 生成日期：{datetime.date.today()}")
lines.append("- 口径：以下来源均为**各文档正文自述**的来源（机构、URL、日期），原样提取、未作外部复核；URL 缺失或仅标注栏目名的，如实标注，不补造。")
lines.append("- 文档类型：**官方资料事实摘要**（政府/机场/机构官方页面整理）、**官网服务设施整理**（上海机场官网服务设施栏目，多数无具体页面 URL）、**二手概述（非官方全文）**（华途·上海景点知识库）。\n")
lines.append("## 数量概览\n")
lines.append(f"- 机场服务库：顶层主题 {len(topics)}、官方新增 {len(adds)}、设施 {len(facs)}、PDF {len(pdfs)}")
lines.append(f"- 市区景点库：{len(atts)}")
lines.append(f"- 合计 Markdown {len(topics)+len(adds)+len(facs)+len(atts)} 份、PDF {len(pdfs)} 份；其中正文给出具体 URL 的 {n_url} 份。\n")

lines.append("## 一、机场服务库 — 顶层主题（%d）\n" % len(topics))
lines.append(table(topics) + "\n")
lines.append("## 二、机场服务库 — 官方新增条目（%d）\n" % len(adds))
lines.append(table(adds) + "\n")
lines.append("## 三、机场服务库 — 设施条目（%d，均来自上海机场官网“服务设施”栏目）\n" % len(facs))
lines.append(table(facs) + "\n")
lines.append("## 四、机场服务库 — PDF 原件\n")
for p in pdfs:
    lines.append(f"- `{os.path.basename(p)}`（{os.path.getsize(p)} 字节）：2024 版上海国际旅客指南。**注意：维护记录显示该文件疑似下载不完整、文本解析失败，不宜视为已成功解析的知识来源，建议重新下载原件。**\n")
lines.append("## 五、市区景点库（%d）\n" % len(atts))
lines.append(table(atts) + "\n")
lines.append("> 说明：市区景点中 69 份为华途·上海景点知识库 v1.0 的二手概述（查阅日期 2026-09-28），营业/票务/预约信息需以各运营机构最新公告为准；上海博物馆东馆、人民广场馆 2 份已替换为博物馆官方资料。")

open(OUT, "w", encoding="utf-8").write("\n".join(lines))
print("saved", OUT)
print("docs:", len(topics)+len(adds)+len(facs)+len(atts), "with url:", n_url)
