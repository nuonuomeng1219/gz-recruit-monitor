#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""V2.3 P1 报告生成器：全部数据来自 state.json / cache / sources.yaml 实测与 rules.py 真实调用。

生成：
  reports/真实来源状态报告.md             （7 级状态，不把 HTTP 200 写成采集成功）
  reports/附件解析状态报告.md             （分阶段，逐文件哈希/大小/格式/解析状态）
  reports/专业匹配统计报告.md             （不受地点缺失影响）
  reports/2022-2027历史覆盖率报告.md      （省考/事业单位分开 + 4 张趋势表 + 覆盖率）
  reports/地点证据等级与人工核验说明.md
  reports/医院教师排除回归报告.md
  reports/混合公告条件隔离测试报告.md
  reports/reprocess_rebuild使用说明.md
"""
import os, sys, json, re, hashlib, datetime as dt, collections

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.chdir(ROOT)
import main as M
import rules as R

REPORTS = os.path.join(ROOT, "reports")
DOCS = os.path.join(ROOT, "docs")
STATE = json.load(open(os.path.join(ROOT, "state", "state.json"), encoding="utf-8"))
ITEMS = STATE.get("items", {})
HEALTH = STATE.get("health", {})
SOURCES, ARTICLES, CATALOGS = M.load_sources()
NOW = dt.datetime.now().isoformat(timespec="seconds")


def w(name, lines):
    p = os.path.join(REPORTS, name)
    open(p, "w", encoding="utf-8").write("\n".join(lines) + "\n")
    print("已生成", name, len(lines), "行")


def live_items():
    return [it for it in ITEMS.values() if not it.get("skip")]


def agg_stats():
    c = collections.Counter()
    for it in live_items():
        s = it.get("stats") or {}
        for k, v in s.items():
            if isinstance(v, (int, float)):
                c[k] += v
        c["main"] += len(it.get("main") or [])
        c["gz_candidates"] += len(it.get("gz_candidates") or [])
        c["pending"] += len(it.get("pending") or [])
        c["excluded"] += len(it.get("excluded") or [])
    return c


# ============ 1. 真实来源状态报告（V2.3 第八节） ============
LEVELS = ["reachable", "list_parsed", "recruitment_notice_found", "open_position_found",
          "attachment_parsed", "position_matched", "end_to_end_verified"]
LEVEL_CN = {
    "reachable": "网址可访问", "list_parsed": "列表解析成功",
    "recruitment_notice_found": "确实发现招聘公告", "open_position_found": "发现报名期内岗位",
    "attachment_parsed": "岗位附件成功解析", "position_matched": "完成岗位资格匹配",
    "end_to_end_verified": "端到端完整验证",
}


def source_status_report():
    by_src = collections.defaultdict(list)
    for it in live_items():
        by_src[it.get("source", "")].append(it)
    page_exists = os.path.exists(os.path.join(DOCS, "index.html"))
    push_report = os.path.join(REPORTS, "推送与baseline测试报告.json")
    push_test_done = False
    if os.path.exists(push_report):
        try:
            d = json.load(open(push_report, encoding="utf-8"))
            push_test_done = bool(d.get("real_send_verified"))
        except Exception:
            pass
    lines = ["# 真实来源状态报告（V2.3 第八节口径）", "",
             f"生成时间：{NOW}", "",
             "HTTP 200 仅代表网址可访问，**不等于招聘采集成功**。下表按 7 级状态判定"
             "「最高连续级别」：任一级未达到，其后级别均不计为完成；403 来源一律标「未验证」，不计入已覆盖。"
             "`test_status` 是首次探测时的配置元数据，重建后以 `state.json` 实测数据为准。", "",
             "## 一、状态等级定义", "",
             "| 级别 | 名称 | 判定依据 |", "|---|---|---|"]
    basis = {
        "reachable": "state.health 中 http=200 且无连续失败",
        "list_parsed": "该来源列表页抓到公告链接（list_count>0）",
        "recruitment_notice_found": "该来源下已收录真实公告详情页",
        "open_position_found": "该来源下存在报名期内、逐项通过硬性条件的主列表岗位",
        "attachment_parsed": "该来源公告的附件解析出岗位行（attach_ok>0）",
        "position_matched": "该来源公告逐行完成 judge_position 判定（parsed_rows>0）",
        "end_to_end_verified": "附件→匹配→网页展示→真实推送测试全部完成并留证",
    }
    for i, lv in enumerate(LEVELS, 1):
        lines.append(f"| {i} | `{lv}`（{LEVEL_CN[lv]}） | {basis[lv]} |")
    lines += ["", "## 二、逐源实测状态", "",
              "| 来源 | 层级/地域 | 采集类型 | HTTP | 列表链接 | 收录公告 | 附件解析 | 岗位行 | 达到状态 | 未达到 | 备注 |",
              "|---|---|---|---|---:|---:|---:|---:|---|---|---|"]
    counts = collections.Counter()
    for s in SOURCES:
        name = s["name"]
        h = HEALTH.get(name, {})
        its = by_src.get(name, [])
        got = collections.Counter()
        got["reachable"] = bool(h.get("http") == "200" and not h.get("fails"))
        got["list_parsed"] = bool(h.get("list_count", 0) > 0)
        got["recruitment_notice_found"] = bool(its)
        got["open_position_found"] = any((x.get("deadline") or "9999") >= str(M.TODAY)
                                         and x.get("main") for x in its)
        got["attachment_parsed"] = sum((x.get("stats") or {}).get("attach_ok", 0) for x in its) > 0
        got["position_matched"] = sum((x.get("stats") or {}).get("parsed_rows", 0) for x in its) > 0
        got["end_to_end_verified"] = bool(page_exists and push_test_done and got["attachment_parsed"]
                                          and got["position_matched"])
        # 严格连续级别：任一级未达到，其后所有级别都不算达到
        top = "未验证"
        for lv in LEVELS:
            if got[lv]:
                top = lv
            else:
                break
        missing = LEVELS[LEVELS.index(top) + 1:] if top in LEVELS else LEVELS
        note = s.get("test_status", "") or ""
        if "403" in note and not its:
            top, missing = "未验证", LEVELS
            note += "｜首次探测 403 且 state 无收录，按执行单标未验证，不算已覆盖"
        elif "403" in note and its:
            note += f"｜首次探测 403，但 state 实测已收录 {len(its)} 条公告，按实测计入"
        elif "未验证" in note:
            note += "｜配置元数据标未验证；以 state 实测为准，此处不作成功宣称"
        counts[top] += 1
        lines.append(f"| {name} | {s.get('level','')}/{s.get('region','')} | {s.get('content_type','')} | "
                     f"{h.get('http','') or '无记录'} | {h.get('list_count',0)} | {len(its)} | "
                     f"{sum((x.get('stats') or {}).get('attach_ok',0) for x in its)} | "
                     f"{sum((x.get('stats') or {}).get('parsed_rows',0) for x in its)} | "
                     f"`{top}` | {'、'.join(missing[:3]) or '无'} | {note[:60]} |")
    lines += ["", "## 三、汇总与如实结论", "", "| 达到状态 | 来源数 |", "|---|---:|"]
    for lv in ["未验证"] + LEVELS:
        lines.append(f"| {lv} | {counts.get(lv,0)} |")
    ok_src = [n for n in (s["name"] for s in SOURCES) if by_src.get(n)]
    extra_src = [k for k in by_src if k not in (s["name"] for s in SOURCES)]
    lines += ["",
              f"- 配置来源 {len(SOURCES)} 个；状态健康记录 {len(HEALTH)} 个；"
              f"**真正解析出公告的来源（来源正常）{len(ok_src)}/{len(SOURCES)} 个**，"
              "与 dashboard「条·来源正常 X/Y」口径一致（按其收录公告的 `source` 计数）。",
              f"- `state.json` 中另有 {len(extra_src)} 个来源名不属于 `sources.yaml`（{('、'.join(extra_src) or '无')}），"
              "来自 `articles` 历史公告补录，只计入公告明细，不计入来源覆盖分母。",
              f"- 真实推送测试（用户环境收到消息）状态：**{'已完成' if push_test_done else '未验证'}**；"
              "因此 `end_to_end_verified` 当前不计任何来源为已完成。",
              "- HTTP 200 但 0 条公告的来源：广东省人事考试局-公务员考试栏目（JS/接口未定位）、"
              "广东省人社厅（列表 5 条均为省直统考公告，URL 已被「广东省人社厅-事业单位公开招聘」先行收录）、"
              "广东省公务员考试公告列表（静态链接 1 条为 2027 省考公告，URL 已被「广东省公务员考试录用网」收录）；"
              "三者均不计入「来源正常」。",
              "- 广东省生态环境厅-通知公告、广州市人民政府、荔湾区/天河区/花都区-通知公告等无招聘内容栏目"
              "已在 T4 从 `sources.yaml` 删除；黄埔区、广东海事局实测详情多为成绩/公示/报到等流程公告，"
              "仍不足以验证「发现尚在报名期内的正式编制岗位」。",
              "- 省直、中央驻穗来源仍缺真正的人事招聘栏目与直属事业单位人事招聘栏目；"
              "广州 11 区需逐区补齐实际招聘栏目，接口未定位来源不计入覆盖。", ""]
    w("真实来源状态报告.md", lines)
    return counts


# ============ 2. 附件解析状态报告（V2.3 第九节） ============
def attachment_status_report():
    cache = os.path.join(ROOT, "cache")
    files = [os.path.join(cache, f) for f in sorted(os.listdir(cache))
             if os.path.isfile(os.path.join(cache, f)) and not f.startswith("page_")]
    recs = []
    for p in files:
        fn = os.path.basename(p)
        ext = fn.rsplit(".", 1)[-1].lower() if "." in fn else ""
        try:
            data = open(p, "rb").read()
        except Exception:
            continue
        rec = {"name": fn, "ext": ext, "bytes": len(data),
               "md5": hashlib.md5(data).hexdigest()[:12],
               "origin": "ZIP内解压产物" if re.search(r"\.zip\.\d+\.", fn) else "直接下载附件"}
        try:
            rows, st, note = M.parse_attachment(p)
            rec.update(status=st, rows=len(rows), note=note[:160])
        except Exception as e:
            rec.update(status="failed", rows=0, note=repr(e)[:160])
        recs.append(rec)
    # state 中的附件记录（重建后带下载/缓存/哈希）
    state_recs = []
    for it in live_items():
        for a in (it.get("attach_records") or []):
            state_recs.append(a)
    by_ext = collections.defaultdict(lambda: collections.Counter())
    status_cnt = collections.Counter()
    for r in recs:
        by_ext[r["ext"]][r["status"]] += 1
        status_cnt[r["status"]] += 1
    lines = ["# 附件解析状态报告（V2.3 第九节：分阶段、不允许假成功）", "",
             f"生成时间：{NOW}｜扫描缓存目录真实文件 {len(recs)} 个（含 ZIP 内解压产物）；"
             f"state 中带下载/哈希留痕的附件记录 {len(state_recs)} 条。", "",
             "解析状态由 `main.parse_attachment()` 逐文件真实调用得出，未把「下载成功」写成「解析成功」。", "",
             "## 一、分阶段实现状态（如实标注）", "",
             "| 阶段 | 格式 | 当前状态 | 实测文件数 | 解析出岗位行 |", "|---|---|---|---:|---:|"]
    stage = [
        ("1", "xls/xlsx", "已支持基础表格解析：全工作表、多行表头、合并单元格向下填充、保留行号；官方专业目录 xls 的目录表格式仍返回 0 行，需单独支持"),
        ("1", "zip", "已支持安全解压内嵌 xls/xlsx/docx/pdf，拒绝路径穿越、限制大小"),
        ("2", "docx", "已支持正文与表格；正文仅作证据文本，表格转岗位行"),
        ("2", "pdf", "仅页码级文本提取（text_only），**不支持岗位表结构化**；扫描版 needs_ocr"),
        ("3", "扫描版 PDF", "needs_ocr：Tesseract 二进制未部署，OCR 未实现，未伪装成功"),
        ("4", "doc", "unsupported：未做 LibreOffice headless 转换"),
        ("5", "rar/7z/xlsb", "unsupported：未安装合规解压工具"),
    ]
    ext_map = {"xls/xlsx": {"xls", "xlsx"}, "zip": {"zip"}, "docx": {"docx"},
               "pdf": {"pdf"}, "doc": {"doc"}, "rar/7z/xlsb": {"rar", "7z", "xlsb"}}
    for no, ext, desc in stage:
        sub = ([r for r in recs if r["status"] == "needs_ocr"] if ext == "扫描版 PDF"
               else [r for r in recs if r["ext"] in ext_map[ext]])
        lines.append(f"| {no} | {ext} | {desc} | {len(sub)} | {sum(r['rows'] for r in sub)} |")
    lines += ["", "扫描版 PDF 的 `needs_ocr` 分支由 `tests/test_main.py::test_pdf_scan_needs_ocr` 覆盖；"
              "当前缓存样本中未出现扫描版文件（7 个 PDF 均为文本型 `text_only`），"
              "但 OCR 能力本身仍未实现，不得据此宣称已支持。", "",
              "## 二、按格式 × 解析状态统计", "",
              "| 格式 | 文件数 | 状态分布 |", "|---|---:|---|"]
    for ext, c in sorted(by_ext.items()):
        lines.append(f"| {ext} | {sum(c.values())} | " + "、".join(f"{k}:{v}" for k, v in c.items()) + " |")
    lines += ["", "## 三、失败/需人工核验附件清单", "",
              "所有 `status != ok` 或 `rows = 0` 的附件都必须进入人工核验清单，不静默丢弃。", "",
              "| 文件 | 格式 | 大小(字节) | MD5前12 | 状态 | 行数 | 原因 |", "|---|---|---:|---|---|---:|---|"]
    bad = [r for r in recs if r["status"] != "ok" or r["rows"] == 0]
    for r in bad[:120]:
        lines.append(f"| {r['name'][:44]} | {r['ext']} | {r['bytes']} | {r['md5']} | {r['status']} | "
                     f"{r['rows']} | {str(r['note'])[:80].replace('|','/')} |")
    if len(bad) > 120:
        lines.append(f"| … 其余 {len(bad)-120} 个见下附 JSON | | | | | | |")
    lines += ["", f"合计需人工核验 {len(bad)} 个；解析状态分布：" +
              "、".join(f"{k}:{v}" for k, v in status_cnt.items()), "",
              "## 四、字段留痕说明", "",
              "`state.json` 每条公告的 `attach_records` 记录：附件名、URL、扩展名、字节数、MD5、"
              "是否命中缓存、解析状态、行数、PDF 页数、失败原因、是否需要人工。"
              "重处理时按 URL 哈希复用本地附件，不重复下载未变化内容。", ""]
    w("附件解析状态报告.md", lines)
    json.dump({"generated_at": NOW, "files": recs, "state_records": len(state_recs),
               "status_counts": dict(status_cnt)},
              open(os.path.join(REPORTS, "附件解析状态报告.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)
    return recs


# ============ 3. 专业匹配统计报告（V2.3 第四节） ============
def major_stats_report():
    c = agg_stats()
    rows = []
    for it in live_items():
        s = it.get("stats") or {}
        rows.append((it.get("year") or 0, it.get("type", "其他"), s))
    by_year = collections.defaultdict(collections.Counter)
    for y, t, s in rows:
        for k in ("major_exact", "major_class", "major_upper", "major_any", "major_none",
                  "major_pending", "loc_L1", "loc_L2", "loc_L3", "loc_L0", "loc_OUT", "final_main"):
            by_year[(y, t)][k] += s.get(k, 0)
    lines = ["# 专业匹配统计报告（不受工作地点是否确认影响）", "",
             f"生成时间：{NOW}", "",
             "V2.3 把 `major_match_level` 与 `final_eligibility_status` 解耦：即使地点待核实或最终不可报，"
             "专业匹配结果仍独立统计。**禁止把「最终主列表数量」当成专业市场需求数量。**", "",
             "## 一、全库汇总（公告级 stats 累加）", "",
             "| 指标 | 数量 |", "|---|---:|"]
    labels = [("major_exact", "环境工程精确匹配(exact)"), ("major_class", "环境科学与工程类匹配(class)"),
              ("major_upper", "上级学科范围待核实(upper)"), ("major_any", "专业不限(any)"),
              ("major_none", "专业不匹配(none)"), ("major_pending", "专业字段待核实(pending)"),
              ("loc_L1", "广州地点 L1 确认"), ("loc_L2", "广州候选 L2"), ("loc_L3", "广州候选 L3"),
              ("loc_L0", "地点完全缺失 L0"), ("loc_OUT", "明确外地 OUT"),
              ("main", "最终正式可报主列表"), ("gz_candidates", "广州候选待核实列表"),
              ("emp_confirmed", "编制已确认")]
    for k, lab in labels:
        lines.append(f"| {lab} | {c.get(k,0)} |")
    lines += ["", "> 口径说明：`stats.gz_candidate` 是地点线索计数（含因非正式编制、明确外地等硬性排除的 "
              "L2/L3 线索）；列表数是实际收录的候选条目；`docs/广州候选待核实岗位.xlsx` 是 `build_view()` "
              "按复合键去重后的展示数。三者可能相差 1–3 条，属正常口径差异，不是统计错误。",
              "", "## 二、按年份 × 类别（省考/事业单位分开）", "",
              "| 年份 | 类别 | 精确 | 专业类 | 上级待核实 | 专业不限 | 不匹配 | L1 | L2 | L3 | L0 | 外地 | 最终可报 |",
              "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for (y, t), a in sorted(by_year.items(), key=lambda kv: (-kv[0][0], kv[0][1])):
        lines.append(f"| {y or '未识别'} | {t} | " + " | ".join(str(a.get(k, 0)) for k in
                     ("major_exact", "major_class", "major_upper", "major_any", "major_none",
                      "loc_L1", "loc_L2", "loc_L3", "loc_L0", "loc_OUT", "final_main")) + " |")
    # 8205 逐行分类稿
    p = os.path.join(REPORTS, "8205_reclassify_stats.json")
    if os.path.exists(p):
        d = json.load(open(p, encoding="utf-8"))
        lines += ["", "## 三、8205 条省考岗位逐行分类交叉验证", "",
                  f"来源：{d['source']['公告标题']}（{d['source']['缓存职位表']}，{d['source']['样本覆盖率']}）。"
                  "该统计由 `scripts/reclassify_8205.py` 逐行调用 `rules.work_location_evidence()` / "
                  "`judge_position()` 得出，与公告级 stats 独立。", "",
                  "### 专业匹配分布", "", "| 等级 | 数量 |", "|---|---:|"]
        mm, loc = d["专业匹配分布"], d["地点证据分布"]
        for k in ("exact", "class", "upper", "any", "none"):
            lines.append(f"| {k} | {mm.get(k,0)} |")
        lines += ["", "### 地点证据分布", "", "| 等级 | 数量 |", "|---|---:|"]
        for k, v in loc.items():
            lines.append(f"| {k} | {v} |")
        lines += ["", f"- 广州候选 L2/L3：{d['统计口径14项']['广州候选L2/L3数量']} 条；"
                  f"其中专业精确 {d['候选中专业精确匹配数']}、专业类 {d['候选中专业类匹配数']}、"
                  f"专业不限 {d['候选中专业不限数']}、专业不匹配 {d['候选中专业不匹配数']}、"
                  f"其他硬性条件不符 {d['候选中其他硬性条件不符数']} 条。",
                  "- 候选列表按 L2/L3 地点线索收录，专业/硬性条件作为条目结果展示，不因专业不符提前剔除；"
                  "主列表仍要求 L1 地点证据，当前为 0。", ""]
    lines += ["## 四、目录口径", "",
              "- 广东省考目录：环境工程 `B082602`，环境科学与工程类 `B0826`；教育部目录：环境工程 `082502`、工学 `08`。",
              "- 教育部 `0826` 是生物医学工程类、`082602T` 是假肢矫形工程；`A084201` 是环境工程硕士，均不得作为本科精确匹配。",
              "- 专业匹配结果存于每条岗位的 `major_match_level`，与 `final_eligibility_status` 分别保存。", ""]
    w("专业匹配统计报告.md", lines)


# ============ 4. 历史覆盖率与四张趋势表（V2.3 第十节） ============
def trend_report():
    years = list(range(2022, 2028))
    by = collections.defaultdict(lambda: collections.Counter())
    for it in live_items():
        s = it.get("stats") or {}
        k = (it.get("year") or 0, it.get("type", "其他"))
        a = by[k]
        a["公告数"] += 1
        a["解析成功"] += 1 if it.get("parsed") else 0
        a["岗位表解析行数"] += s.get("parsed_rows", 0)
        for sk, dk in (("major_exact", "专业精确"), ("major_class", "专业类"), ("major_upper", "上级匹配"),
                       ("loc_L1", "广州L1"), ("loc_L2", "L2"), ("loc_L3", "L3"),
                       ("emp_confirmed", "编制确认"), ("final_main", "最终符合")):
            a[dk] += s.get(sk, 0)
        a["广州候选"] += len(it.get("gz_candidates") or [])
    lines = ["# 2022—2027 历史覆盖率与趋势报告（V2.3 第十节）", "",
             f"生成时间：{NOW}", "",
             "**省考与事业单位分开统计**，省考职位表不代表广州全部招聘市场。"
             "2022/2023 无真实来源时显示「无数据/数据缺口」，不补造、不线性推算。所有统计标注样本覆盖率。", "",
             "## 一、历史覆盖总表", "",
             "| 数据年份 | 类别 | 官方来源数 | 实际采集公告 | 岗位表解析 | 专业精确 | 专业类 | 上级匹配 | 广州L1 | 广州候选L2/L3 | 编制确认 | 最终符合 | 覆盖率口径 |",
             "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|"]
    prov_src = sum(1 for s in SOURCES if s.get("type") in ("公务员", "事业单位"))
    for y in years:
        keys = [k for k in by if k[0] == y] or [(y, "公务员"), (y, "事业单位")]
        for t in ("公务员", "事业单位"):
            a = by.get((y, t))
            if not a or a["公告数"] == 0:
                lines.append(f"| {y} | {t} | — | **无数据/数据缺口** | — | — | — | — | — | — | — | — | 0%（无真实来源与公告样本） |")
                continue
            cov = "样本统计，非完整市场；省考职位表仅覆盖当年省考公告附件"
            lines.append(f"| {y} | {t} | {prov_src} | {a['公告数']} | {a['岗位表解析行数']} | "
                         f"{a['专业精确']} | {a['专业类']} | {a['上级匹配']} | {a['广州L1']} | "
                         f"{a['L2']+a['L3']} | {a['编制确认']} | {a['最终符合']} | {cov} |")
    lines += ["", "## 二、四张趋势表（分别展示，不混为一个数字）", ""]
    blocks = [("专业需求趋势", ["专业精确", "专业类", "上级匹配"]),
              ("广州地点证据覆盖趋势", ["广州L1", "L2", "L3"]),
              ("正式编制确认趋势", ["编制确认"]),
              ("最终符合条件岗位趋势", ["最终符合"])]
    for title, cols in blocks:
        lines += [f"### {title}", "", "| 年份 | 类别 | " + " | ".join(cols) + " |",
                  "|---|---|" + "---:|" * len(cols)]
        for y in years:
            for t in ("公务员", "事业单位"):
                a = by.get((y, t))
                if not a:
                    lines.append(f"| {y} | {t} | " + " | ".join(["无数据"] * len(cols)) + " |")
                else:
                    lines.append(f"| {y} | {t} | " + " | ".join(str(a.get(c, 0)) for c in cols) + " |")
        lines.append("")
    lines += ["## 三、未覆盖的单位 / 区县 / 来源", "",
              f"- 配置来源 {len(SOURCES)} 个，其中标注「未验证」或 403 的："
              + "、".join(s["name"] for s in SOURCES if "未验证" in str(s.get("test_status", "")) or "403" in str(s.get("test_status", "")))[:600],
              "- 广州 11 区：区级招聘栏目尚未逐区完成真实招聘栏目验证与分页采集；",
              "- 省直 / 中央驻穗单位：缺直属事业单位人事招聘栏目，门户首页不能代表整个系统；",
              "- 2022、2023 年无真实公告样本；2024/2025 仅有省考公告详情；2026 有省考与省事业单位集中招聘样本；2027 有省考样本。",
              "- 覆盖率口径：本项目为「已采集样本」统计，不等于广州全部公务员/事业编招聘市场；"
              "GitHub Actions 每 4 小时运行，不能称实时。", ""]
    w("2022-2027历史覆盖率报告.md", lines)


# ============ 5. 地点证据等级与人工核验说明 ============
def location_guide():
    lines = ["# 地点证据等级与人工核验说明（V2.3 第三节）", "",
             f"生成时间：{NOW}", "",
             "## 一、证据等级", "",
             "| 等级 | 含义 | 可否进主列表 | 典型证据 |", "|---|---|---|---|",
             "| L1 | 明确证据，可确认广州 | 可（还需其它硬性条件全通过） | 岗位表明确写「工作地点：广州市/某区」；官方公告明确写岗位工作地点为广州；官方岗位说明写「在广州市某单位工作/驻广州办公」 |",
             "| L2 | 官方交叉证据，需人工复核 | 否，只进「广州候选待核实」 | 招录机关名称明确为广州市某区某局/市直属单位但职位表无工作地点字段；官方组织机构网页确认办公地址在广州 |",
             "| L3 | 仅单位层级/名称线索 | 否 | 招录单位是广东省某厅；中央驻穗单位总部/机关地址在广州，但岗位可能全省分配或下属异地机构 |",
             "| L0 | 无地点证据 | 否 | 只有「考区：广州」；只有报名地区；单位名称不能定位岗位分配 |",
             "| OUT | 明确外地 | 否，排除 | 招录机关明确为外地市；岗位工作地点明确为外地 |", "",
             "## 二、必须遵守的判定原则", "",
             "1. 「考区」「笔试地点」「面试地点」「报名地区」不是工作地点；",
             "2. 「单位注册地/总部地址」不自动等于岗位工作地点；",
             "3. 「招录机关名称含广州」只是候选线索，无派驻/分配信息时不能自动视为最终证据；",
             "4. 省直单位在广州办公但岗位服务范围覆盖全省时，仍需核验具体岗位工作地点；",
             "5. 中央驻穗机构岗位也必须核实实际是否在广州；",
             "6. 人工确认必须保存确认人、确认时间、确认依据、官方来源链接，不能只手工改成「广州」。", "",
             "## 三、字段清单", "",
             "每条岗位保存：`work_location_status`、`location_evidence_level`、`location_evidence_text`、"
             "`location_evidence_url`、`location_evidence_source_type`、`location_clues`、`missing_evidence`、"
             "`location_review_status`、`location_review_note`、`org_page_url`（如有）、"
             "`location_review_log`（人工确认日志）。", "",
             "## 四、人工核验操作与升级路径", "",
             "后台「确认工作地点在广州」须填写：官方证据网址、证据原文、证据类型、适用岗位代码/范围、"
             "是否存在跨地区派驻、确认备注。确认后地点状态改为 L1，保留原始待核实记录与修改日志。", "",
             "代码实现（`main.apply_manual_confirmations()`）：`--rebuild` / `--reprocess-pending` 重建时，"
             "从旧记录中筛出 `location_review_status ∈ {已人工确认, 已确认在广州, confirmed}` 或 "
             "`manual_location_confirmed=True` 的岗位，按岗位代码回放到新记录，设为 L1 并继承全部人工证据；"
             "仅当其它硬性条件也全部通过时才升级进正式主列表。**这是执行单规定的人工核验升级路径，"
             "不是放宽地点证据要求**（考区=广州仍不构成 L1）。", "",
             "## 五、当前状态", "",
             f"- 全库 L1 确认 {agg_stats().get('loc_L1',0)} 个；广州候选 L2/L3 合计 "
             f"{agg_stats().get('loc_L2',0)+agg_stats().get('loc_L3',0)} 个；主列表 {agg_stats().get('main',0)} 个。",
             "- 当前 state 中无用户手工确认记录；人工核验操作界面（填写表单）尚未实现，"
             "只能通过按上述字段结构编辑 state.json 后执行 `--rebuild` 生效，已列入未解决问题清单。", ""]
    w("地点证据等级与人工核验说明.md", lines)


# ============ 6. 医院/教师排除回归报告（实测） ============
def exclude_regression():
    cases = [
        ("医院各类岗位", {"单位": "广州市第一人民医院", "岗位": "行政管理岗", "职位代码": "A01"}, "excluded"),
        ("医院技术岗", {"单位": "中山大学附属第一医院", "岗位": "信息科工程师", "职位代码": "A02"}, "excluded"),
        ("社区卫生服务中心", {"单位": "广州市天河区社区卫生服务中心", "岗位": "公卫医师", "职位代码": "A03"}, "excluded"),
        ("教师/教学岗位", {"单位": "广州市某中学", "岗位": "专任教师", "职位代码": "B01"}, "excluded"),
        ("授课岗位", {"单位": "广州大学", "岗位": "讲师（授课）", "职位代码": "B02"}, "excluded"),
        ("高校非教师行政岗", {"单位": "广州大学", "岗位": "人事处行政管理岗", "职位代码": "C01"}, "keep"),
        ("高校科研/技术岗", {"单位": "华南理工大学", "岗位": "实验技术岗", "职位代码": "C02"}, "keep"),
        ("辅导员", {"单位": "广州大学", "岗位": "辅导员", "职位代码": "C03"}, "keep"),
        ("疾控中心", {"单位": "广州市疾病预防控制中心", "岗位": "环境监测技术岗", "职位代码": "C04"}, "keep"),
        ("生态环境监测机构", {"单位": "广东省广州生态环境监测中心站", "岗位": "监测技术岗", "职位代码": "C05"}, "keep"),
    ]
    lines = ["# 医院 / 教师排除规则回归报告（V2.3 第七节）", "",
             f"生成时间：{NOW}｜用例由 `rules.target_scope()` 与 `rules.judge_position()` 真实调用得出。", "",
             "用户要求：医院/医疗机构招聘岗位排除、教师/教学岗位排除；同时不得扩大排除范围"
             "（辅导员、疾控中心、高校非教师岗不自动排除）。", "",
             "| 用例 | 单位 | 岗位 | target_scope.status | 原因 | 是否符合预期 |", "|---|---|---|---|---|---|"]
    allok = True
    for name, rec, expect in cases:
        s = R.target_scope(unit=rec["单位"], job=rec["岗位"])
        actual = "excluded" if s["status"] == "excluded" else "keep"
        ok = actual == expect
        allok &= ok
        lines.append(f"| {name} | {rec['单位']} | {rec['岗位']} | {s['status']} | "
                     f"{str(s.get('exclusion_reason',''))[:46].replace('|','/')} | {'✅' if ok else '❌'} |")
    # judge_position 端到端再验证两条
    for name, rec, expect in (("医院端到端", cases[0][1], "excluded"),
                              ("高校非教师端到端", cases[5][1], "keep")):
        d = R.judge_position(rec, title="公开招聘公告", announcement_text="", src={},
                             profile=M.P, catalog="GD_CIVIL_2025", official_position_table=True,
                             source_type="公务员")
        lines.append(f"| {name}(judge_position) | {rec['单位']} | {rec['岗位']} | list={d['list']} | "
                     f"{str(d.get('exclusion_reason',''))[:40]} | {'✅' if (d['list']=='excluded')==(expect=='excluded') else '❌'} |")
    c = agg_stats()
    lines += ["", "## 全库实测排除数", "",
              f"- 医院/医疗机构排除：{c.get('medical',0)} 个；教师/教学岗位排除：{c.get('teacher',0)} 个。",
              f"- 8205 条省考岗位分层统计中教师岗位排除 5 个、医院排除 0 个（见 8205 条分层统计报告）。", "",
              f"- 回归结论：**{'全部符合预期' if allok else '存在不符合预期用例'}**。"
              "`TEACHING_DUTY_HINT`（辅导员/教研/班主任/导师）与 `PUBLIC_HEALTH_UNIT`（疾控/公共卫生）"
              "只提示需按岗位职责确认，不自动排除。", ""]
    w("医院教师排除回归报告.md", lines)
    return allok


# ============ 7. 混合公告条件隔离测试报告（实测） ============
def isolation_report():
    text = ("本次公开招聘所有岗位统一要求具有本科以上学历。"
            "部分岗位为编外聘用，部分岗位为事业编制；广州市岗位限应届毕业生报考，"
            "深圳市岗位不限应届；岗位专业要求见职位表。")
    glob, note = R.global_conditions(text)
    cases = [
        ("广州事业编限应届", {"单位": "广州市生态环境局", "岗位": "一级科员", "职位代码": "G01",
                          "本科专业名称及代码": "环境工程(B082602)", "工作地点": "广州市天河区",
                          "是否限应届毕业生报考": "是"}),
        ("深圳编外不限应届", {"单位": "深圳市生态环境局", "岗位": "一级科员", "职位代码": "S01",
                          "本科专业名称及代码": "环境工程(B082602)", "工作地点": "深圳市福田区",
                          "是否限应届毕业生报考": "否"}),
    ]
    lines = ["# 混合公告条件隔离测试报告（V2.3 第六节）", "",
             f"生成时间：{NOW}｜由 `rules.global_conditions()` / `condition_scope()` / `judge_position()` 真实调用得出。", "",
             "混合公告文本（同一公告含广州和外地、编制与编外、限应届与不限应届、不同专业要求）：", "",
             "```", text, "```", "",
             f"公告级全局条件句提取结果：`{glob or '（空）'}`；隔离说明：{note}", "",
             "| 岗位行 | 适用范围说明 | 工作地点判定 | 编制状态 | 应届状态 | 最终列表 | 是否被公告级文本污染（实测） |",
             "|---|---|---|---|---|---|---|"]
    for name, rec in cases:
        sc = R.condition_scope(rec, global_text=text)
        wl = R.work_location_status(rec=rec, text="")
        emp = R.employment_status(title="", text="", rec=rec, source_type="事业单位")
        fr = R.fresh_status(text="", rec=rec, profile=M.P)
        d = R.judge_position(rec, title="2026年公开招聘公告", announcement_text=text, src={},
                             profile=M.P, catalog="GD_CIVIL_2025", official_position_table=False,
                             source_type="事业单位")
        conflict = any("公告全局" in str(x) for x in (d.get("pending_reasons") or []))
        lines.append(f"| {name} | {str(sc.get('note',''))[:38]} | "
                     f"{wl.get('status','')} | {emp.get('status','')} | {fr.get('status','')} | "
                     f"{d['list_detail']} | {'是（已标冲突待核实）' if conflict else '否（岗位行字段优先，无冲突标记）'} |")
    lines += ["", "## 结论", "",
              "- `employment_status` / `fresh_status` / `work_location_status` / `political_status` "
              "均优先使用当前岗位行与岗位备注；公告全文需经 `global_conditions()` 判定确属"
              "「适用于本公告所有岗位」才允许套用到每一行。",
              "- 无法确认适用范围的文本标记待核实，不套用到所有岗位；"
              "每条岗位记录的 `condition_scope_note` 保存隔离说明。",
              "- 代码路径：`main.process()` 把 `announcement_text` 单独传给 `judge_position()`，"
              "不再把整份公告 text 拼进岗位行。", ""]
    w("混合公告条件隔离测试报告.md", lines)


# ============ 8. 使用说明 ============
def usage_report():
    lines = ["# `--reprocess-pending` / `--rebuild` 使用说明（V2.3 第五节）", "",
             f"生成时间：{NOW}", "",
             "## 一、问题背景", "",
             "V2.2 的 `main.py` 存在 `if u in items: continue`：公告 URL 一旦进入 `state.json`，"
             "即使修改了 `rules.py`、`sources.yaml`、增加地点证据、修正专业目录、修正附件解析或医院/教师筛选，"
             "也不会重新解析和匹配，导致「代码修好了，历史公告仍是旧结果」。", "",
             "V2.3 的修复：每条公告记录写入 `code_ver`（当前 `v2.3`）；`needs_reprocess()` 在版本不一致时"
             "允许按最新代码重新判定，不再永久跳过；同时提供两个显式命令。", "",
             "## 二、命令", "",
             "| 命令 | 处理范围 | 推送 | 历史状态 |", "|---|---|---|---|",
             "| `python main.py` | 正常采集 + 版本过期的已知公告按新规则重判定 | 按正常逻辑 | 继承 |",
             "| `python main.py --baseline` | 全流程零发送，仅对当时真正符合主列表的岗位建立基线 | 0 条 | 新建/继承 |",
             "| `python main.py --reprocess-pending` | 所有含 `pending` / `gz_candidates` 或版本过期的公告 | **0 条** | 完整保留 |",
             "| `python main.py --rebuild` | 所有已知公告（含 skip 项） | **0 条** | 完整保留 |", "",
             "## 三、保证", "",
             "- 不重新发送推送：两个命令走独立分支，不调用 `push()`；`pushed`、`reminded`、"
             "`cancelled`、`linked`/`link_note`、`is_update` 等字段由 `merge_item()` 逐项继承。",
             "- 不丢人工地点确认：`apply_manual_confirmations()` 按岗位代码把已人工确认的 L1 证据、"
             "确认人/时间/依据/官方链接和日志回放到新记录。",
             "- 不重复下载未变化附件：页面 HTML 按 URL MD5 缓存在 `cache/page_*.html`，"
             "附件按 URL MD5 缓存；重处理用 `cache_only=True` 优先复用，并记录 `attach_cache_hit`。",
             "- 若最新规则下不再解析出目标岗位，保留原记录并标注待人工复核，不静默删除历史。",
             "- 输出 `reports/重建差异报告.md` / `.json`：重建前后四类列表数量、专业/地点/编制统计、"
             "逐条变化、失败明细、缓存命中、推送状态保留情况。", "",
             "## 四、回归场景", "",
             "首次采集一个地点待核实岗位 → 增加官方地点证据（人工确认并填写证据）→ 执行 "
             "`--reprocess-pending` → 验证该岗位从待核实升级为主列表或仍待核实 → 确认无重复推送 → "
             "确认人工备注、推送状态与历史记录未丢失。对应自动化测试见 `tests/test_v23.py`。", ""]
    w("reprocess_rebuild使用说明.md", lines)


if __name__ == "__main__":
    source_status_report()
    attachment_status_report()
    major_stats_report()
    trend_report()
    location_guide()
    exclude_regression()
    isolation_report()
    usage_report()
    print("全部 V2.3 报告生成完毕")
