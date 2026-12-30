# -*- coding: utf-8 -*-
"""T1 真实取证：只读 state.json 与 docs 产物，逐项输出执行单要求的真实数据。"""
import json, os, random, collections, datetime as dt, sys, re
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import main as M
from signup_status import signup_status, is_open
import yaml

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
st = json.load(open(os.path.join(ROOT, "state", "state.json"), encoding="utf-8"))
its_all = [i for i in st["items"].values() if not i.get("skip")]
view = M.build_view(st["items"])
its = view["its"]
CFG = yaml.safe_load(open(os.path.join(ROOT, "config.yaml"), encoding="utf-8"))
TODAY = dt.date.today()

print("=" * 70)
print("T1 真实取证  生成时间", dt.datetime.now().isoformat(timespec="seconds"), " TODAY", TODAY)
print("=" * 70)

# 检查 1：报名截止日识别数 / 总数 + 空值原因分类
dl = [i for i in its if i.get("deadline")]
print("\n【1】识别出报名截止日：%d / %d 条公告" % (len(dl), len(its)))
empty = [i for i in its if not i.get("deadline")]
c = collections.Counter()
for i in empty:
    t = i.get("title", "") or ""
    txt = " ".join(str(x) for x in (i.get("dates") or {}).keys())
    if re.search(r"补充|更正|延期|取消|拟聘用|公示|成绩|资格复审|体检|考察", t):
        c["阶段/流程性公告（无报名期）"] += 1
    elif "报名开始" in (i.get("dates") or {}):
        c["有报名开始但无明确截止/区间"] += 1
    else:
        c["无报名日期（正文仅有笔试/其他日期或无日期）"] += 1
print("  未识别截止日分类：", dict(c))
print("  状态分布：", dict(collections.Counter(signup_status(i.get("dates"), i.get("deadline"))[0] for i in its)))

# 检查 2：2027 省考
print("\n【2】2027 省考公告状态")
for i in its:
    if "2027" in (i.get("title") or "") and "考试录用公务员" in (i.get("title") or ""):
        print("  标题:", i["title"][:60])
        print("  deadline:", i.get("deadline"), " status:", signup_status(i.get("dates"), i.get("deadline"))[0],
              " is_open:", is_open(i.get("dates"), i.get("deadline")))
        in_jobs = [j for j in view["jobs"] if j["url"] == i["url"]]
        print("  是否出现在在报名期岗位：", len(in_jobs))
        break

# 检查 3：main_all 岗位数、对口数
mall = view["main_all"]
exact = [j for j in mall if j.get("level") == "exact"]
cls = [j for j in mall if j.get("level") == "class"]
print("\n【3】主列表 main_all：%d 个；对口（exact+class）%d（exact %d / class %d）；专业不限/其他 %d"
      % (len(mall), len(exact) + len(cls), len(exact), len(cls), len(mall) - len(exact) - len(cls)))
print("  参考值：L1=217、对口≈80（对全库候选1342个单位名重新判定的参考）")

# 检查 4：番禺/从化环境监测站 三年
print("\n【4】番禺/从化环境监测站")
for kw in ("番禺环境监测", "从化环境监测"):
    hit = [j for j in mall if kw in (j.get("job") or "") or kw in (j.get("unit") or "")]
    print("  %s：%d 条，年份 %s，等级 %s" % (kw, len(hit), sorted({j.get("year") for j in hit}),
                                        dict(collections.Counter(j.get("level") for j in hit))))

# 检查 5：省直/中央驻穗不得进主列表
print("\n【5】省直/中央驻穗是否误入主列表")
bad = [j for j in mall if any(k in (j.get("unit") or "") for k in
                             ("省监狱管理局", "省戒毒管理局", "海事局", "广东省", "海关", "税务局"))]
print("  误入主列表条数：", len(bad))
for u in ("广东省监狱管理局", "广东省戒毒管理局", "广东海事局", "广州海事局"):
    cand = [j for j in view["gz_candidates"] if u in (j.get("unit") or "")]
    print("  候选区 %s：%d 条，证据等级 %s" % (u, len(cand), dict(collections.Counter(j.get("location_evidence_level") for j in cand))))

# 检查 6：趋势 gz
print("\n【6】样本趋势表（年份/类别/gz/gz_l3/main/对口fit/n）")
for (y, t), a in view["trend"]:
    print("  %s %s  n=%d parsed=%d gz=%d gz_l3=%d fit=%d main=%d" %
          (y, t, a["n"], a["parsed"], a["gz"], a["gz_l3"], a["fit"], a["main"]))

# 检查 7：页面
print("\n【7】docs/index.html")
p = os.path.join(ROOT, "docs", "index.html")
s = open(p, encoding="utf-8").read()
sz = os.path.getsize(p)
print("  大小 %d 字节 (<150KB: %s)" % (sz, sz < 150000))
print("  七区块：", all(x in s for x in ["现在能报", "岗位库", "图表分析", "报名节奏", "已收录公告", "来源状态", "口径说明"]))
print("  含'当前没有在报名期'：", "当前没有在报名期" in s)

# 检查 8：在报名期可报岗位数
print("\n【8】在报名期可报岗位数：", len(view["jobs"]))
print("  推送池（对口）：", len([j for j in view["jobs"] if j.get("level") in M.PUSH_LEVELS]))

# 检查 9：推送（从 rebuild/baseline 日志读取）
print("\n【9】推送数（读日志）")
for f in ("reports/v24_t1_rebuild.log", "reports/v24_t1_baseline.log"):
    fp = os.path.join(ROOT, f)
    if os.path.exists(fp):
        txt = open(fp, encoding="utf-8", errors="replace").read()
        keys = [l.strip() for l in txt.splitlines() if "推送" in l or "发送" in l or "baseline" in l]
        print(" ", f, "→", keys[-4:] if keys else "(无推送相关行)")

# 反向抽查 10 条
import re
print("\n" + "=" * 70)
print("反向抽查：主列表随机 10 条逐条核验")
print("=" * 70)
random.seed(20261218)
sample = random.sample(mall, min(10, len(mall)))
for n, j in enumerate(sample, 1):
    print("\n[%d] 单位=%s ｜ 岗位=%s ｜ 年份=%s ｜ 等级=%s" %
          (n, j.get("unit"), j.get("job"), j.get("year"), j.get("level")))
    for k in ("专业要求原文", "专业匹配", "major_match_level", "location_evidence",
              "location_evidence_level", "evidence_source_type", "employment_status",
              "fresh_status", "political_status", "education_match_status", "degree_match_status",
              "other_hard_fail", "pending_reasons", "flags", "deadline"):
        v = j.get(k)
        if v not in (None, "", [], {}):
            print("     %s: %s" % (k, str(v)[:220]))
print("\n本人条件：女 / 本科学士 / 2022届往届 / 群众 / 环境工程 / 2年以上工作经验且交过社保")
