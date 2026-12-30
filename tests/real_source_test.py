#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""五类官方来源真实采集测试（执行单阶段6）+ 官方附件解析实测。"""
import sys, os, json, time, datetime as dt
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import main as M
from bs4 import BeautifulSoup

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REPORT_DIR = os.path.join(ROOT, "reports")
os.makedirs(REPORT_DIR, exist_ok=True)

TARGETS = [
    ("省级公务员系统", "广东组织工作网-公务员录用公告栏", "https://www.gdzz.gov.cn/gwygz/lypytzgg/index.html", "公务员"),
    ("市直事业单位栏目", "广州市人社局-事业单位招聘公告栏目", "https://rsj.gz.gov.cn/ywzt/rszdgg/sydwgkzp/sydwzpgg/index.html", "事业单位"),
    ("区级招聘栏目", "黄埔区-招聘公告栏目", "https://www.hp.gov.cn/xwzx/tzgg/zpgg/", "综合"),
    ("省直在穗单位", "广东省生态环境厅-通知公告", "https://gdee.gd.gov.cn/ggtz3126/index.html", "事业单位"),
    ("中央驻穗单位", "广东海事局", "https://www.gd.msa.gov.cn/", "事业单位"),
]


def probe(cat, name, url, typ):
    t0 = time.time()
    rec = {"category": cat, "name": name, "url": url, "type": typ,
           "run_at": dt.datetime.now().isoformat(timespec="seconds"),
           "http": None, "page_title": "", "list_count": 0, "list_sample": [],
           "details": [], "errors": []}
    try:
        html = M.get(url)
        rec["http"] = 200
        soup = BeautifulSoup(html, "html.parser")
        rec["page_title"] = soup.title.get_text(strip=True)[:80] if soup.title else ""
        links = M.list_links(html, url)
        rec["list_count"] = len(links)
        rec["list_sample"] = [x[0][:70] for x in links[:5]]
        src = {"name": name, "type": typ, "trusted": True, "gz": cat in ("市直事业单位栏目", "区级招聘栏目"),
               "content_type": "html_list", "catalog_version": "GD_CIVIL_2025" if typ == "公务员" else None}
        for title, durl in links[:2]:
            d = {"title": title[:70], "url": durl, "attach": [], "errors": []}
            try:
                t1 = time.time()
                it = M.process(durl, title, src)
                d["elapsed_s"] = round(time.time() - t1, 2)
                if it:
                    d["kind"] = it["kind"]
                    d["main"] = len(it["main"]); d["pending"] = len(it["pending"]); d["excluded"] = len(it["excluded"])
                    d["stats"] = it["stats"]
                    d["deadline"] = it.get("deadline")
                    d["attach"] = [{"name": u["name"][:60], "reason": u.get("reason", "")[:100]} for u in it["unparsed"][:5]]
                    d["exclusion_reasons"] = list({e.get("exclusion_reason", "") for e in it["excluded"]})[:5]
                else:
                    d["kind"] = "skip(非广州且无岗位表)"
            except Exception as e:
                d["errors"].append(repr(e)[:200])
            rec["details"].append(d)
    except Exception as e:
        rec["errors"].append(repr(e)[:200])
    rec["elapsed_s"] = round(time.time() - t0, 2)
    return rec


def official_attachments():
    """真实官方附件解析测试（含成功与失败路径）。"""
    base = "C:/Users/Administrator/WorkBuddy/2026-12-17-16-22-23/gz_recruit_radar/data/evidence"
    files = [
        ("官方专业目录xls", os.path.join(base, "gd_2026_major_catalog.xls")),
        ("官方事业单位岗位表xlsx", "C:/Users/Administrator/WorkBuddy/2026-12-17-16-22-23/gz-recruit-monitor/gz-recruit-monitor/cache/bd6bc70adee39840f988314b7c59a81e.xlsx"),
        ("官方文本PDF", os.path.join(base, "test_doc.pdf")),
    ]
    out = []
    for name, p in files:
        e = {"name": name, "path": p, "exists": os.path.exists(p)}
        if e["exists"]:
            try:
                recs, st, note = M.parse_attachment(p)
                e.update(status=st, rows=len(recs), note=note[:200], size=os.path.getsize(p))
            except Exception as ex:
                e.update(status="exception", note=repr(ex)[:200])
        out.append(e)
    # 失败路径：构造损坏文件
    import tempfile
    tmp = tempfile.mkdtemp()
    bad = os.path.join(tmp, "broken.xlsx"); open(bad, "wb").write(b"not an excel")
    recs, st, note = M.parse_attachment(bad)
    out.append({"name": "损坏xlsx(失败路径)", "path": bad, "exists": True, "status": st,
                "rows": len(recs), "note": note[:120]})
    return out


def main():
    print("=== 五类官方来源真实采集测试 ===")
    results = []
    for cat, name, url, typ in TARGETS:
        r = probe(cat, name, url, typ)
        results.append(r)
        print(f"[{cat}] {r['http']} 标题={r['page_title'][:30]} 列表{r['list_count']}条 "
              f"详情{len(r['details'])}条 耗时{r['elapsed_s']}s 错误{len(r['errors'])}")
        for d in r["details"]:
            print(f"    - {d['title'][:44]} | kind={d.get('kind')} main={d.get('main', 0)} "
                  f"pending={d.get('pending', 0)} excluded={d.get('excluded', 0)}")
    print("\n=== 官方附件解析实测 ===")
    att = official_attachments()
    for a in att:
        print(f"  {a['name']}: status={a.get('status')} rows={a.get('rows')} note={a.get('note', '')[:80]}")

    report = {"generated_at": dt.datetime.now().isoformat(timespec="seconds"),
              "standard": "V2.2执行单 阶段6：至少5类官方来源真实测试",
              "source_results": results, "attachment_results": att,
              "summary": {"sources": len(results), "reachable": sum(1 for r in results if r["http"] == 200),
                          "total_links": sum(r["list_count"] for r in results),
                          "details_tested": sum(len(r["details"]) for r in results),
                          "errors": sum(len(r["errors"]) + sum(len(d.get("errors", [])) for d in r["details"]) for r in results)},
              "limitation": "本环境无法进行连续7天运行验证，标记为未验证；真实站点采集为单次实测。"}
    p = os.path.join(REPORT_DIR, "真实来源采集测试报告.json")
    json.dump(report, open(p, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    print("\nSAVED", p)
    return report


if __name__ == "__main__":
    main()
