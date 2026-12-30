# -*- coding: utf-8 -*-
"""T4：对 11 个"可访问但 0 条"来源抓原始 HTML，判断原因 (a)JS/接口 (b)INC正则 (c)无内容。"""
import os, sys, json, re, hashlib
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import main as M
from bs4 import BeautifulSoup
from urllib.parse import urljoin

SRC = [
    ("广东省人事考试局-公务员考试栏目", "https://rsks.gd.gov.cn/wsbs/gwyks/index.html"),
    ("广东省人社厅-通知公告", "https://hrss.gd.gov.cn/zwgk/gsgg/index.html"),
    ("广东省生态环境厅-通知公告", "https://gdee.gd.gov.cn/ggtz3126/index.html"),
    ("广州市人民政府", "https://www.gz.gov.cn/"),
    ("海珠区-通知公告", "https://www.haizhu.gov.cn/hzdt/tzgg/index.html"),
    ("荔湾区-通知公告", "https://www.lw.gov.cn/ywdt/tzgg/index.html"),
    ("天河区-通知公告", "https://www.thnet.gov.cn/thdt/tzgg/index.html"),
    ("花都区-通知公告", "https://www.huadu.gov.cn/hdzx/tzgg/index.html"),
    ("全国事业单位招聘网", "https://www.qgsydw.com/"),
    ("广东省公务员考试录用管理系统", "https://ggfw.hrss.gd.gov.cn/gwyks/index.do"),
    ("广东省公务员考试公告列表", "https://ggfw.hrss.gd.gov.cn/gwyks/anouns.do"),
]
KW = re.compile(r"招聘|招考|招录|录用|选聘|公告|简章|通告|启事|工作人员")
EVID = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "reports", "t4_html")
os.makedirs(EVID, exist_ok=True)
out = []
for name, url in SRC:
    rec = {"name": name, "url": url}
    html = None
    cp = M.page_cache_path(url)
    if os.path.exists(cp):
        html = open(cp, encoding="utf-8", errors="replace").read()
        rec["source"] = "本地缓存"
    else:
        try:
            html = M.get(url)
            rec["source"] = "实时抓取"
            open(os.path.join(EVID, hashlib.md5(url.encode()).hexdigest() + ".html"),
                 "w", encoding="utf-8").write(html)
        except Exception as e:
            rec.update(http="FAIL", error=repr(e)[:180], conclusion="抓取失败")
            out.append(rec)
            print(name, "→ 抓取失败", repr(e)[:100])
            continue
    rec["http"] = 200
    rec["bytes"] = len(html.encode("utf-8"))
    soup = BeautifulSoup(html, "html.parser")
    rec["title"] = (soup.title.get_text(strip=True) if soup.title else "")[:60]
    links = []
    for a in soup.find_all("a", href=True):
        t = (a.get("title") or a.get_text(strip=True) or "").strip()
        if len(t) >= 8 and not a["href"].startswith(("javascript", "#", "mailto")):
            links.append((t, a["href"]))
    rec["a_total"] = len(links)
    rec["kw_links"] = sum(1 for t, h in links if KW.search(t))
    # 统计被各过滤条件拒掉的数量（有招聘关键词的链接中）
    kw = [(t, h) for t, h in links if KW.search(t)]
    rec["inc_pass"] = sum(1 for t, h in kw if M.INC.search(t))
    rec["exc_reject"] = sum(1 for t, h in kw if M.EXC.search(t))
    rec["nav_reject"] = sum(1 for t, h in kw if M.NAV_ONLY.search(t))
    rec["final_links"] = len(M.list_links(html, url))
    rec["sample_titles"] = [t[:45] for t, h in links[:12]]
    rec["kw_sample"] = [t[:45] for t, h in kw[:10]]
    # 是否 JS/接口渲染
    low = html.lower()
    rec["has_script_src"] = bool(re.search(r"<script[^>]+src=", html, re.I))
    rec["has_api_hint"] = bool(re.search(r"ajax|\.do\?|/api/|jsonp|getjson|axios|fetch\(", html, re.I))
    rec["empty_container"] = bool(re.search(r"id=[\"']?(list|content|news)[^\"'>]*[\"']?[^>]*>\s*</", html, re.I))
    rec["few_links"] = len(links) < 8
    # 三选一判定
    if rec["has_api_hint"] or rec["empty_container"] or (rec["few_links"] and rec["has_script_src"]):
        rec["category"] = "a"   # JS/接口渲染
    elif rec["kw_links"] > 0 and rec["final_links"] == 0:
        rec["category"] = "b"   # INC 正则拒
    else:
        rec["category"] = "c"   # 无招聘内容
    rec["conclusion"] = {"a": "列表由 JS/接口渲染", "b": "静态页但标题被 INC 正则拒掉",
                         "c": "栏目无招聘内容"}[rec["category"]]
    out.append(rec)
    print("%-28s http=%s bytes=%-7s a=%-3d kw=%-3d inc=%-3d final=%-3d → %s" %
          (name, rec["http"], rec["bytes"], rec["a_total"], rec["kw_links"],
           rec["inc_pass"], rec["final_links"], rec["conclusion"]))

json.dump(out, open(os.path.join(os.path.dirname(EVID), "t4_diagnose.json"), "w", encoding="utf-8"),
          ensure_ascii=False, indent=1)
print("\n明细已写 reports/t4_diagnose.json")
