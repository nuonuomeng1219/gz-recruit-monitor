#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""V2.3 阶段性交付：对 2027 省考官方职位表 8205 条岗位真实逐行重新分类。

依据《WorkBuddy 二次整改执行单 V2.3》第二/三/四/六节：
  - 工作地点严格核验（L1/L2/L3/L0/OUT），考区绝不作为工作地点证据
  - 广州候选待核实列表（L2/L3），不得显示为已符合报考、不推送
  - 专业匹配统计与最终可报资格分离，即使地点待核实也统计环境工程专业匹配数
  - 公告级文本经 global_conditions 隔离后才参与岗位行判断

产出：
  reports/8205条省考岗位分层统计报告.md
  reports/8205_reclassify_stats.json
  docs/广州候选待核实岗位.xlsx
  docs/8205条省考岗位分层明细.xlsx

用法：python scripts/reclassify_8205.py
"""
import os, sys, json, warnings, collections, datetime as dt
from bs4 import BeautifulSoup

warnings.filterwarnings("ignore")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.chdir(ROOT)
import main as M
import rules as R

CACHE_FILE = "cache/3566d7339cbeb913c07bc37fb401d546.zip.4.xls"
ANN_URL = "https://www.gdzz.gov.cn/gwygz/lypytzgg/content/post_26299.html"
ANN_TITLE = "广东省2027年考试录用公务员公告"
LIST_URL = "https://www.gdzz.gov.cn/gwygz/lypytzgg/index.html"
SRC = {"name": "广东组织工作网-公务员录用公告栏", "url": ANN_URL,
       "official_url": LIST_URL, "list_url": LIST_URL, "type": "公务员",
       "trusted": True, "catalog_version": "GD_CIVIL_2025", "level": "省级"}
PROFILE = M.P
CATALOG = "GD_CIVIL_2025"
LABEL = M.LABEL

# ---- 真实取得公告正文与官方附件链接（失败则如实标注，不编造）----
ann_text, attach_url, attach_name, fetch_note = "", "", "", ""
try:
    html = M.get(ANN_URL)
    soup = BeautifulSoup(html, "html.parser")
    ann_text = soup.get_text(" ", strip=True)
    atts = M.attachments(soup, ANN_URL)
    if atts:
        attach_name, attach_url = atts[0]
    fetch_note = "公告页与附件链接真实获取成功"
except Exception as e:
    fetch_note = f"公告页获取失败（{repr(e)[:120]}）；按无公告级文本处理，附件链接沿用缓存来源记录"
gtext, scope_note = R.global_conditions(ann_text)
print("公告正文字符:", len(ann_text), "|", fetch_note)
print("全局条件句:", gtext[:200] or "（无）", "|", scope_note)
print("官方附件:", attach_name, attach_url)

recs = M.parse_excel(CACHE_FILE)
print("官方职位表解析行数:", len(recs))

STAT = collections.Counter()
buckets = {"main": [], "gz_candidates": [], "other_pending": [], "excluded": []}
detail_rows = []
cross = collections.Counter()          # (证据等级, 专业匹配, 最终资格)
reason_cnt = collections.Counter()     # 待核实/排除细分原因
major_cnt = collections.Counter()
loc_cnt = collections.Counter()
sheet_cnt = collections.Counter()

def add_stat(k, n=1):
    STAT[k] += n

for rec in recs:
    unit, job, code = M.row_identity(rec)
    add_stat("原始解析岗位总数")
    sheet = rec.get("__sheet__", "")
    sheet_cnt[sheet] += 1
    scope = R.target_scope(unit=unit, job=job, title=ANN_TITLE, text=gtext)
    mj, has_col, mixed = R.major_text(rec)

    # 医院/医疗机构整类排除、教师/教学岗位岗位级排除（不计入专业匹配统计）
    excluded_scope = ""
    if scope["status"] == "excluded" and scope["level"] == "announcement":
        excluded_scope = "医院/医疗机构招聘（整类排除）"
        add_stat("医院岗位排除数")
    elif scope["status"] == "excluded" and scope["exclusion_reason"] == "教师/教学岗位（岗位排除）":
        excluded_scope = "教师/教学岗位（岗位排除）"
        add_stat("教师岗位排除数")

    if excluded_scope:
        d = {"list": "excluded", "list_detail": "排除", "level": "none", "major_match_level": "none",
             "employment_status": "", "work_location_status": "", "fresh_status": "",
             "political_status": "", "matched_code": "", "catalog": "", "catalog_version": "",
             "education_match_status": "", "degree_match_status": "",
             "final_eligibility_status": "不符合", "flags": [], "evidence": {},
             "pending_reason": "", "condition_scope_note": "", "exclusion_reason": excluded_scope,
             "location_evidence": {"level": "OUT", "clues": [], "missing_evidence": [],
                                   "evidence_text": "", "evidence_url": "", "evidence_source_type": "",
                                   "review_status": "未核实", "review_note": "", "status": "排除"},
             "gz_candidate": False}
        loc = d["location_evidence"]
    else:
        d = R.judge_position(rec, title=ANN_TITLE, announcement_text=ann_text, src=SRC,
                             profile=PROFILE, catalog=CATALOG, official_position_table=True,
                             source_type="公务员")
        loc = d["location_evidence"]
        # ---- 独立统计（不受最终资格/地点是否确认影响）----
        lv = d["major_match_level"]
        major_cnt[lv] += 1
        loc_cnt[loc["level"]] += 1
        if lv == "exact": add_stat("环境工程精确匹配数")
        if lv == "class": add_stat("环境科学与工程类匹配数")
        if lv == "upper": add_stat("上级学科范围待核实数")
        if lv == "any": add_stat("专业不限岗位数")
        if lv == "none": add_stat("专业不匹配数")
        if lv == "pending": add_stat("专业字段待核实数")
        if loc["level"] == "L1": add_stat("广州地点L1确认数")
        if loc["level"] in ("L2", "L3"): add_stat("广州候选L2/L3数量")
        if loc["level"] == "L0": add_stat("地点完全缺失L0数量")
        if loc["level"] == "OUT": add_stat("明确外地岗位数")
        if d["employment_status"] == "非正式编制": add_stat("非正式编制排除数")
        if d["employment_status"] == "编制待核实": add_stat("编制待核实数")
        if d["employment_status"] in ("公务员", "事业编制已确认"): add_stat("编制已确认数")
        if d["list"] == "main": add_stat("最终正式可报岗位数")

    # 统一记录
    list_name = d["list"]
    detail = d["list_detail"]
    if list_name == "main":
        bucket = "main"
    elif detail == "广州候选待核实":
        bucket = "gz_candidates"
    elif list_name == "pending":
        bucket = "other_pending"
    else:
        bucket = "excluded"
    add_stat("列表_" + bucket)
    cross[(loc["level"], d["major_match_level"], d["final_eligibility_status"])] += 1
    if d.get("pending_reason"):
        reason_cnt[d["pending_reason"]] += 1
    if list_name == "excluded":
        reason_cnt["排除：" + (d.get("exclusion_reason") or "")] += 1

    entry = {"unit": unit, "job": job, "code": code,
             "num": M.pick(rec, r"(招考|招聘|招录|录用)?人数", "人数"),
             "level": d["level"], "flags": d["flags"], "major": mj[:100],
             "employment_status": d["employment_status"],
             "work_location_status": d["work_location_status"],
             "target_scope_status": scope["status"],
             "exclusion_reason": d.get("exclusion_reason", ""),
             "catalog": d["catalog"], "catalog_version": d["catalog_version"],
             "matched_code": d["matched_code"], "fresh_status": d["fresh_status"],
             "political_status": d["political_status"], "evidence": d["evidence"],
             "sheet": sheet, "row": rec.get("__row__", ""),
             "attachment": attach_name or "广东省2027年考试录用公务员公告附件.zip",
             "attach_url": attach_url, "location_evidence_level": loc["level"],
             "location_evidence_text": loc["evidence_text"],
             "location_evidence_url": loc["evidence_url"] or attach_url,
             "location_evidence_source_type": loc["evidence_source_type"],
             "location_clues": "；".join(loc["clues"]),
             "missing_evidence": "；".join(loc["missing_evidence"]),
             "location_review_status": loc["review_status"],
             "location_review_note": loc["review_note"],
             "org_page_url": loc["evidence_url"] or "待补充单位官方地址/组织架构页",
             "major_match_level": d["major_match_level"],
             "education_match_status": d["education_match_status"],
             "degree_match_status": d["degree_match_status"],
             "final_eligibility_status": d["final_eligibility_status"],
             "list_detail": detail, "gz_candidate": d.get("gz_candidate", False),
             "pending_reason": d.get("pending_reason", ""),
             "other_hard_fail": "；".join(d.get("other_hard_fail", [])),
             "condition_scope_note": d.get("condition_scope_note", ""),
             "title": ANN_TITLE, "url": ANN_URL, "year": 2027,
             "source": SRC["name"], "list_bucket": bucket}
    buckets[bucket].append(entry)
    detail_rows.append(entry)

# ---- 候选列表排序：L2 优先、专业精确优先 ----
buckets["gz_candidates"].sort(
    key=lambda j: ({"L2": 0, "L3": 1}.get(j["location_evidence_level"], 2),
                   {"exact": 0, "class": 1, "upper": 2, "any": 3}.get(j["level"], 4),
                   j["code"]))

os.makedirs("reports", exist_ok=True)
os.makedirs("docs", exist_ok=True)

# ---- 产出 1：广州候选待核实岗位 Excel ----
p, n = M.export_candidates(buckets["gz_candidates"], "docs/广州候选待核实岗位.xlsx")
print("候选 Excel:", p, n, "条")

# ---- 产出 2：全量分层明细 Excel ----
DETAIL_COLS = [
    ("分层归属", "list_bucket"), ("最终可报资格", "final_eligibility_status"),
    ("地点证据等级", "location_evidence_level"), ("专业匹配结果", "level"),
    ("岗位代码", "code"), ("招录机关", "unit"), ("岗位名称", "job"), ("招录人数", "num"),
    ("专业要求原文", "major"), ("专业匹配代码", "matched_code"),
    ("学历判断", "education_match_status"), ("学位判断", "degree_match_status"),
    ("编制性质", "employment_status"), ("政治面貌", "political_status"), ("应届身份", "fresh_status"),
    ("现有地点线索", "location_clues"), ("地点证据原文", "location_evidence_text"),
    ("证据来源类型", "location_evidence_source_type"), ("缺少的具体证据", "missing_evidence"),
    ("官方附件", "attachment"), ("附件链接", "attach_url"), ("工作表名", "sheet"), ("行号", "row"),
    ("待核实/排除原因", "pending_reason"), ("排除原因", "exclusion_reason"),
    ("其他硬性条件不符", "other_hard_fail"),
    ("条件适用范围说明", "condition_scope_note"), ("提示", "flags"),
    ("公告标题", "title"), ("公告链接", "url"),
]
import pandas as pd
rows = []
for j in detail_rows:
    r = {}
    for label, key in DETAIL_COLS:
        v = j.get(key, "")
        if isinstance(v, (list, tuple)):
            v = "；".join(str(x) for x in v)
        r[label] = v
    r["专业匹配结果"] = LABEL.get(j.get("level"), j.get("level", ""))
    rows.append(r)
df = pd.DataFrame(rows, columns=[c[0] for c in DETAIL_COLS])
with pd.ExcelWriter("docs/8205条省考岗位分层明细.xlsx", engine="openpyxl") as w:
    df.to_excel(w, sheet_name="全量分层明细", index=False)
    ws = w.sheets["全量分层明细"]
    ws.freeze_panes = "A2"
    for i, c in enumerate([c[0] for c in DETAIL_COLS], 1):
        ws.column_dimensions[ws.cell(row=1, column=i).column_letter].width = 24
print("分层明细 Excel: docs/8205条省考岗位分层明细.xlsx", len(df), "行")

# ---- 产出 3：统计 JSON ----
stat_out = {
    "generated_at": dt.datetime.now().isoformat(timespec="seconds"),
    "project": "广州公务员及正式事业编招聘监测 v2.3（阶段性分类确认稿）",
    "source": {"公告标题": ANN_TITLE, "公告URL": ANN_URL, "官方附件": attach_name,
               "附件URL": attach_url, "缓存职位表": CACHE_FILE,
               "工作表名": list(M.pd.ExcelFile(CACHE_FILE).sheet_names),
               "样本覆盖率": "2027年广东省考县级以上机关等6个工作表全量职位表；非广州全部招聘市场"},
    "公告级条件": {"全局条件句": gtext, "隔离说明": scope_note, "获取说明": fetch_note},
    "统计口径14项": dict(STAT),
    "列表归属": {k: len(v) for k, v in buckets.items()},
    "专业匹配分布": dict(major_cnt),
    "地点证据分布": dict(loc_cnt),
    "工作表分布": dict(sheet_cnt),
    "交叉分布": {f"{a}|{b}|{c}": n for (a, b, c), n in cross.most_common()},
    "待核实排除原因": dict(reason_cnt.most_common(30)),
    "候选样例": [{k: j.get(k) for k in ("code", "unit", "job", "major", "level",
                                      "location_evidence_level", "location_clues", "missing_evidence")}
               for j in buckets["gz_candidates"][:12]],
    "候选中专业精确匹配数": sum(1 for j in buckets["gz_candidates"] if j["level"] == "exact"),
    "候选中专业类匹配数": sum(1 for j in buckets["gz_candidates"] if j["level"] == "class"),
    "候选中专业不限数": sum(1 for j in buckets["gz_candidates"] if j["level"] == "any"),
    "候选中专业不匹配数": sum(1 for j in buckets["gz_candidates"] if j["level"] == "none"),
    "候选中其他硬性条件不符数": sum(1 for j in buckets["gz_candidates"] if j.get("other_hard_fail")),
}
json.dump(stat_out, open("reports/8205_reclassify_stats.json", "w", encoding="utf-8"),
          ensure_ascii=False, indent=2)

# ---- 产出 4：分层统计报告 ----
L = []
L += ["# 8205 条省考岗位重新分类统计报告（V2.3 阶段性确认稿）", "",
      f"- 生成时间：{stat_out['generated_at']}",
      f"- 数据底本：**官方附件**《广东省2027年考试录用公务员公告附件.zip》"
      f"（页面链接文字：{attach_name or '点击查看：附件1-5'}），"
      f"缓存 `{CACHE_FILE}`，工作表：{', '.join(stat_out['source']['工作表名'])}",
      f"- 官方公告：{ANN_TITLE}（<{ANN_URL}>）",
      f"- 官方附件链接：<{attach_url}>（{fetch_note}）",
      "- 分类规则：`rules.judge_position()` + `rules.work_location_evidence()` + `rules.global_conditions()`",
      "- **重要说明：本报告用于确认分类逻辑，不代表完整招聘市场结论；主列表仍严格执行 L1 地点证据要求，不因本报告放宽。**", ""]
L += ["## 一、执行单第四节 14 项统计口径", "",
      "| # | 统计项 | 数量 | 口径说明 |", "|---|---|---|---|"]
DESC = {
    "原始解析岗位总数": "官方职位表逐行解析记录数（含被医院/教师排除的行）",
    "医院岗位排除数": "招聘主体为医院/医疗机构，整类排除，不计入专业匹配统计",
    "教师岗位排除数": "岗位承担教学/教师职责，岗位级排除",
    "非正式编制排除数": "明确编外/合同制/劳务派遣等",
    "编制待核实数": "无充分编制依据",
    "环境工程精确匹配数": "B082602 环境工程，**不受地点是否已确认影响**",
    "环境科学与工程类匹配数": "B0826 专业类，**不受地点是否已确认影响**",
    "上级学科范围待核实数": "工学门类/工学类等上级范围，需按公告目录核验",
    "专业不限岗位数": "专业不限",
    "广州地点L1确认数": "岗位表/公告明确写出广州工作地点，方可用于正式主列表",
    "广州候选L2/L3数量": "官方机关名称/单位层级/岗位职责线索，只进候选列表",
    "地点完全缺失L0数量": "仅有考区或完全无线索，考区不算工作地点",
    "明确外地岗位数": "招录机关名称明确指向外地市（省考表机关即用人单位）或岗位表明确外地工作地点",
    "最终正式可报岗位数": "逐项通过硬性条件且地点为 L1",
}
for i, k in enumerate(["原始解析岗位总数", "医院岗位排除数", "教师岗位排除数", "非正式编制排除数",
                       "编制待核实数", "环境工程精确匹配数", "环境科学与工程类匹配数",
                       "上级学科范围待核实数", "专业不限岗位数", "广州地点L1确认数",
                       "广州候选L2/L3数量", "地点完全缺失L0数量", "明确外地岗位数",
                       "最终正式可报岗位数"], 1):
    L.append(f"| {i} | {k} | **{STAT[k]}** | {DESC[k]} |")
L += ["", "补充口径：专业不匹配 %d、专业字段待核实 %d、编制已确认 %d、专业不匹配与其他原因见明细 Excel。"
      % (STAT["专业不匹配数"], STAT["专业字段待核实数"], STAT["编制已确认数"]), ""]

L += ["## 二、三层列表归属", "",
      "| 列表 | 数量 | 是否可推送 | 说明 |", "|---|---|---|---|",
      f"| 正式可报主列表 | **{len(buckets['main'])}** | 可推送 | 地点 L1 + 逐项硬性条件通过 |",
      f"| 广州候选待核实 | **{len(buckets['gz_candidates'])}** | **不推送** | L2/L3，仅作人工核实线索；"
      "**地点待核实，不代表工作地点在广州，不可直接据此报名** |",
      f"| 其他待核实 | **{len(buckets['other_pending'])}** | 不推送 | 编制/学位/年限/专业目录解释等原因 |",
      f"| 排除 | **{len(buckets['excluded'])}** | 不推送 | 医院/教师/明确外地/硬性条件不符 |", ""]

L += ["### 候选列表口径说明（请重点确认）", "",
      "按执行单 2.2，广州候选待核实列表按**地点证据线索**收录（L2/L3），"
      "并要求每条候选展示专业、学历/学位、政治面貌、应届等条件结果。"
      "因此候选内允许出现专业不匹配或其他硬性条件不符的岗位，这些结果作为条目内字段标注，"
      "不改变候选归属，也不得显示为已符合报考、不得推送。", "",
      f"- 候选 {len(buckets['gz_candidates'])} 条中：专业精确匹配 "
      f"**{stat_out['候选中专业精确匹配数']}**、专业类匹配 {stat_out['候选中专业类匹配数']}、"
      f"专业不限 {stat_out['候选中专业不限数']}、专业不匹配 {stat_out['候选中专业不匹配数']}。",
      f"- 候选中另有 **{stat_out['候选中其他硬性条件不符数']}** 条存在专业/学历/应届/政治面貌等"
      "其他硬性条件不符（Excel 列「其他硬性条件不符」逐条列出），即便日后地点确认也不必然可报。",
      "- 候选排序：L2 优先于 L3；同级按专业精确 → 专业类 → 专业不限 → 专业不匹配排列，便于优先核对高价值岗位。", "",
      "证据等级定义（执行单第三节）：", "",
      "- **L1**：岗位表/公告明确写出广州工作地点 → 唯一可用于正式主列表的地点条件。本表无此列，故为 0。",
      "- **L2**：招录机关名称明确指向广州市或广州某区（官方交叉证据），需人工复核非跨地区派驻/全省统筹。",
      "- **L3**：省直/中央驻穗单位层级、名称线索或岗位职责提及广州，不得自动认定广州。",
      "- **L0**：无地点证据（含仅有考区），保持待核实。",
      "- **OUT**：招录机关名称明确指向外地市或岗位表明确外地工作地点，排除。"
      "考区、笔试地点、报名地区一律不作为工作地点证据。", ""]

L += ["## 三、地点证据等级分布", "",
      "| 等级 | 数量 | 含义 |", "|---|---|---|",
      "| L1 | %d | 明确证据，可确认广州（仅此可进主列表） |" % loc_cnt["L1"],
      "| L2 | %d | 官方交叉证据（招录机关名称指向广州），需人工复核 |" % loc_cnt["L2"],
      "| L3 | %d | 仅单位层级/名称/职责线索，不得自动认定广州 |" % loc_cnt["L3"],
      "| L0 | %d | 无地点证据（含仅有考区），保持待核实 |" % loc_cnt["L0"],
      "| OUT | %d | 明确外地，排除 |" % loc_cnt["OUT"], "",
      "**考区=广州 共 %d 条，全部未作为工作地点证据使用。**" %
      sum(1 for r in recs if R.norm(r.get("考区", "")) == "广州"), ""]

L += ["## 四、专业匹配统计（与最终可报资格分离）", "",
      "| 专业匹配层级 | 数量 |", "|---|---|"]
for k in ("exact", "class", "upper", "any", "none", "pending"):
    L.append(f"| {LABEL.get(k, k)} | {major_cnt[k]} |")
L += ["", f"广州候选中：环境工程精确匹配 **{stat_out['候选中专业精确匹配数']}** 个、"
      f"专业类匹配 **{stat_out['候选中专业类匹配数']}** 个。",
      "即：即使工作地点仍待核实，环境工程专业匹配岗位数量也能被完整统计，不会被截断为 0。", ""]

L += ["## 五、公告级文本污染隔离检查", "",
      f"- 公告正文 {len(ann_text)} 字符；`global_conditions()` 识别到的全局条件句：**{gtext or '（无）'}**",
      f"- 隔离说明：{scope_note}",
      "- V2.2 缺陷实证：旧状态中该公告某岗位的「政治面貌证据」为 "
      "`" + "中共党员 广东省2027年考试录用公务员公告_中共广东省委组织部搜索首页综合要闻中央要闻" + "`，"
      "即整页导航文本被拼进岗位级判断依据。",
      "- V2.3 修复：岗位行判断只使用当前岗位表字段与岗位备注；公告级文本仅在明确声明"
      "「适用于所有岗位」时以全局条件句参与，其余一律隔离；与岗位行冲突时标待核实。", ""]

L += ["## 六、分类交叉分布（证据等级 × 专业匹配 × 最终资格，前 25）", "",
      "| 地点等级 | 专业匹配 | 最终资格 | 数量 |", "|---|---|---|---|"]
for (a, b, c), n in cross.most_common(25):
    L.append(f"| {a} | {LABEL.get(b, b)} | {c} | {n} |")
L += ["", "## 七、主要待核实/排除原因（前 20）", ""]
for k, v in reason_cnt.most_common(20):
    L.append(f"- {k}：{v}")
L += ["", "## 八、广州候选样例（前 12，完整清单见 Excel）", "",
      "| 岗位代码 | 招录机关 | 岗位 | 专业匹配 | 证据等级 | 现有线索 |", "|---|---|---|---|---|---|"]
for j in buckets["gz_candidates"][:12]:
    L.append(f"| {j['code']} | {j['unit'][:24]} | {j['job'][:24]} | {LABEL.get(j['level'], j['level'])} | "
             f"{j['location_evidence_level']} | {('；'.join(j['location_clues'].split('；')[:1]))[:40]} |")
L += ["", "## 九、交付文件", "",
      "- `docs/广州候选待核实岗位.xlsx` —— 广州候选完整清单（含证据等级、缺失证据、附件/工作表/行号、人工核实状态）",
      "- `docs/8205条省考岗位分层明细.xlsx` —— 全量逐行分类结果，便于核对分类逻辑",
      "- `reports/8205_reclassify_stats.json` —— 机器可读统计",
      "- 本报告 `reports/8205条省考岗位分层统计报告.md`", ""]
open("reports/8205条省考岗位分层统计报告.md", "w", encoding="utf-8").write("\n".join(L))

print("\n=== 14 项统计 ===")
for k in ["原始解析岗位总数", "医院岗位排除数", "教师岗位排除数", "非正式编制排除数",
          "编制待核实数", "环境工程精确匹配数", "环境科学与工程类匹配数",
          "上级学科范围待核实数", "专业不限岗位数", "广州地点L1确认数",
          "广州候选L2/L3数量", "地点完全缺失L0数量", "明确外地岗位数", "最终正式可报岗位数"]:
    print(f"  {k:<24} {STAT[k]}")
print("\n=== 列表 ===")
for k, v in buckets.items():
    print(f"  {k:<16} {len(v)}")
print("\n地点分布:", dict(loc_cnt), "| 专业分布:", dict(major_cnt))
