"""V2.4 汇总页（仪表盘）渲染器：输入 main.build_view() 的结果，输出单文件 docs/index.html。
- 纯 HTML+CSS+内联 SVG，无外部依赖，手机/电脑自适应，自动深色模式。
- 不改变任何筛选/判定逻辑，只负责“怎么展示”。全部明细仍在 Excel 里。
调用（main.py 里替换原 render_page）：
    from dashboard import render_dashboard
    render_dashboard(view, health, out_path=os.path.join(DOCS, "index.html"))
"""
import os, re, html as H, datetime as dt
from collections import Counter, defaultdict
from signup_status import signup_status

DISTRICTS = ["越秀", "海珠", "荔湾", "天河", "白云", "黄埔", "花都", "番禺", "南沙", "从化", "增城"]
LV_LABEL = {"exact": "精确对口", "class": "专业大类", "upper": "上级范围", "any": "专业不限", "none": "不匹配", "pending": "待核实"}
LV_RANK = {"exact": 0, "class": 1, "upper": 2, "any": 3}
LV_COLOR = {"exact": "var(--g)", "class": "var(--b)", "any": "var(--o)", "none": "var(--gr)", "upper": "var(--b)", "pending": "var(--gr)"}
STAGE_ONLY = re.compile(r"成绩|拟聘|公示|资格审核|资格复审|面试|体检|考察|递补|入围")
esc = lambda s: H.escape(str(s if s is not None else ""))


# ---------------- 小工具 ----------------
def hard_fail(c):
    v = c.get("other_hard_fail")
    if isinstance(v, (list, tuple)):
        return [x for x in v if x]
    return [x for x in re.split(r"[；;]", str(v or "")) if x and x != "nan"]


def region(unit):
    u = str(unit or "")
    for d in DISTRICTS:
        if re.search(rf"广州市{d}|{d}区|^{d}", u):
            return d + "区"
    if u.startswith("广州"):
        return "市直"
    if "广东省" in u or u.startswith("省"):
        return "省直"
    return "其他/待判"


def jobkey(c):
    u = re.sub(r"[（(].*?[）)]|广州市|广东省|\s", "", str(c.get("unit") or ""))
    j = re.sub(r"[（(].*?[）)]|[0-9一二三四五六七八九十]|级|\s", "", str(c.get("job") or ""))
    return u + "|" + j


def n_of(x):
    try:
        return int(float(re.sub(r"[^\d.]", "", str(x)) or 0))
    except ValueError:
        return 0


def stars(level, num, n_years):
    s = {"exact": 3, "class": 2, "upper": 1, "any": 1}.get(level, 0)
    s += (num >= 2) + (n_years >= 2)
    return max(1, min(5, s))


def star_str(n):
    return "★" * n + "☆" * (5 - n)



def _build_lib(rows):
    """把逐年候选合并成“岗位库”：同单位同岗位跨年合并，取最优专业等级，计算星级。"""
    lib = defaultdict(lambda: {"unit": "", "job": "", "years": {}, "level": "any", "loc": "", "urls": {}, "major": ""})
    for c in rows:
        e = lib[jobkey(c)]
        e["unit"], e["job"] = str(c.get("unit") or ""), str(c.get("job") or "")
        y = c.get("year")
        e["years"][y] = n_of(c.get("num")) or e["years"].get(y, 0) or 1
        e["urls"][y] = c.get("url")
        if LV_RANK[c["level"]] < LV_RANK[e["level"]]:
            e["level"] = c["level"]
        e["loc"] = c.get("location_evidence_level", e["loc"])
        e["major"] = c.get("major", e["major"])
    for e in lib.values():
        e["stars"] = stars(e["level"], max(e["years"].values() or [1]), len(e["years"]))
    return sorted(lib.values(), key=lambda e: (LV_RANK[e["level"]], -len(e["years"]), -e["stars"], e["unit"]))

# ---------------- 图表组件 ----------------
def bars(rows, color="var(--b)", fmt=lambda v: f"{v:,}"):
    """rows: [(label, value, color|None)] → CSS 横向条形图"""
    if not rows:
        return "<p class=mut>暂无数据</p>"
    mx = max(v for _, v, *_ in rows) or 1
    out = "<div class=bars>"
    for r in rows:
        lab, v = r[0], r[1]
        col = r[2] if len(r) > 2 and r[2] else color
        out += (f'<div class=br><span class=bl>{esc(lab)}</span><span class=bt><i style="width:{max(2, v / mx * 100):.1f}%;background:{col}"></i></span>'
                f'<b class=bv>{fmt(v)}</b></div>')
    return out + "</div>"


def funnel(steps):
    """steps: [(label, value, hint)] ，条宽按平方根缩放，避免小数被压没"""
    mx = max(v for _, v, _ in steps) or 1
    out = "<div class=fn>"
    prev = None
    for i, (lab, v, hint) in enumerate(steps):
        w = max(6, (v / mx) ** 0.5 * 100)
        pct = f'<em>{v / prev * 100:.1f}%</em>' if prev and prev > 0 and i else ""
        out += (f'<div class=fr><div class=fb style="width:{w:.1f}%;opacity:{1 - i * 0.12:.2f}"><span>{esc(lab)}</span></div>'
                f'<div class=fv><b>{v:,}</b>{pct}<small>{esc(hint)}</small></div></div>')
        prev = v
    return out + "</div>"


def stacked_cols(years, series, colors, labels):
    """years: [y]; series: {key:{y:n}}; 返回堆叠柱状 SVG"""
    W, Hh, pad = 340, 170, 28
    totals = {y: sum(series[k].get(y, 0) for k in series) for y in years}
    mx = max(totals.values() or [1]) or 1
    bw = (W - 2 * pad) / max(len(years), 1)
    svg = f'<svg viewBox="0 0 {W} {Hh + 24}" class=chart role=img>'
    for i, y in enumerate(years):
        x = pad + i * bw + bw * 0.18
        w = bw * 0.64
        base = Hh
        for k in series:
            v = series[k].get(y, 0)
            if not v:
                continue
            h = v / mx * (Hh - 24)
            base -= h
            svg += f'<rect x="{x:.1f}" y="{base:.1f}" width="{w:.1f}" height="{h:.1f}" rx="3" fill="{colors[k]}"/>'
        svg += f'<text x="{x + w / 2:.1f}" y="{base - 5:.1f}" text-anchor="middle" class=sv>{totals[y]}</text>'
        svg += f'<text x="{x + w / 2:.1f}" y="{Hh + 16}" text-anchor="middle" class=sx>{y}</text>'
    svg += "</svg>"
    leg = "".join(f'<span class=lg><i style="background:{colors[k]}"></i>{labels[k]}</span>' for k in series)
    return svg + f"<div class=legend>{leg}</div>"


def donut(parts):
    """parts: [(label, value, color)]"""
    tot = sum(v for _, v, _ in parts) or 1
    R, C = 46, 2 * 3.14159 * 46
    off, svg = 0, '<svg viewBox="0 0 120 120" class=donut role=img><g transform="rotate(-90 60 60)">'
    for lab, v, col in parts:
        d = v / tot * C
        svg += f'<circle cx="60" cy="60" r="{R}" fill="none" stroke="{col}" stroke-width="16" stroke-dasharray="{d:.2f} {C - d:.2f}" stroke-dashoffset="{-off:.2f}"/>'
        off += d
    svg += f'</g><text x="60" y="58" text-anchor="middle" class=dv>{tot:,}</text><text x="60" y="74" text-anchor="middle" class=dl>岗位</text></svg>'
    leg = "".join(f'<div class=lgr><i style="background:{c}"></i>{esc(l)}<b>{v:,}</b><em>{v / tot * 100:.1f}%</em></div>' for l, v, c in parts)
    return f'<div class=dn>{svg}<div class=dl2>{leg}</div></div>'


# ---------------- 主渲染 ----------------
def render_dashboard(view, health, out_path, today=None, profile_chips=None, title="广州招考监测"):
    today = today or dt.date.today()
    its, jobs, cands = view.get("its", []), view.get("jobs", []), view.get("gz_candidates", [])
    excluded, pending, trend = view.get("excluded", []), view.get("pending", []), view.get("trend", [])
    it_by_url = {i.get("url"): i for i in its}

    # --- 公告状态 ---
    ann, _seen = [], set()
    for i in its:
        k = (re.sub(r"\s", "", i.get("title", "")), i.get("year"))
        if k in _seen:
            continue
        _seen.add(k)
        st, note = signup_status(i.get("dates"), i.get("deadline"), today)
        stage = bool(STAGE_ONLY.search(i.get("title", "")))
        ann.append({**i, "st": "阶段公告" if stage else st, "st_note": note, "stage": stage})
    recruit = [a for a in ann if not a["stage"]]

    # --- 可报岗位库（“其他硬性条件全部通过”的候选，按岗位去重成逐年表）---
    good = [c for c in cands if not hard_fail(c) and c.get("level") in LV_RANK]
    # main_all：全部年份进入“正式可报主列表”的岗位（地点规则放宽后 L2 会进这里）；没有这个键则只用候选
    main_all = [{**m, "location_evidence_level": "L1"} for m in view.get("main_all", []) if m.get("level") in LV_RANK]
    good_l2 = [c for c in good if c.get("location_evidence_level") == "L2"] + main_all
    good_l3 = [c for c in good if c.get("location_evidence_level") != "L2"]

    libs = _build_lib(good_l2)
    libs3 = _build_lib(good_l3)
    tierA = [e for e in libs if e["level"] in ("exact", "class", "upper")]

    # --- 在报名期岗位 ---
    live = []
    for j in jobs:
        it = it_by_url.get(j.get("url"), {})
        st, note = signup_status(it.get("dates"), j.get("deadline") or it.get("deadline"), today)
        if st in ("报名中", "截止日未识别"):
            live.append({**j, "st": st, "st_note": note})
    n_open = sum(1 for j in live if j["st"] == "报名中")

    # --- 省考节奏（用于“下一批预计”）---
    rhythm = {}
    for a in ann:
        if a.get("type") == "公务员" and re.search(r"考试录用公务员公告$", a.get("title", "")) and a.get("dates", {}).get("报名开始"):
            rhythm[a.get("year")] = a["dates"]["报名开始"]["date"]
    rhy = sorted(rhythm.items())
    nxt = ""
    if rhy:
        last = dt.date.fromisoformat(rhy[-1][1])
        nxt = f"{last.year + 1} 年 {last.month} 月前后"

    # --- 来源状态 ---
    # V2.4 T4 验收：「正常」数量必须等于真正解析出公告的来源数，
    # 不得把"HTTP 200 但 0 条公告"算正常。以 view["its"] 里实际收录的公告按来源计数。
    ann_by_src = Counter((it.get("source") or "").strip() for it in view.get("its", []))
    def hstat(n, h):
        if h.get("fails", 0) >= 3:
            return ("异常", "var(--r)")
        if not ann_by_src.get(n, 0):
            return ("无内容", "var(--o)")
        return ("已解析附件", "var(--g)") if h.get("parsed_count") else ("可访问", "var(--b)")
    hs = {n: hstat(n, h) for n, h in health.items()}
    n_ok = sum(1 for s, _ in hs.values() if s in ("已解析附件", "可访问"))

    # ================= 组装 HTML =================
    chips = "".join(f"<span class=chip>{esc(c)}</span>" for c in (profile_chips or []))
    h = f"""<header><div class=wrap><h1>{esc(title)}</h1>
<p class=mut>更新于 {dt.datetime.now():%Y-%m-%d %H:%M}　{chips}</p></div>
<nav><div class=wrap><a href="#now">现在能报</a><a href="#lib">岗位库</a><a href="#chart">图表分析</a><a href="#rhythm">报名节奏</a><a href="#ann">公告</a><a href="#src">来源</a><a href="#note">口径</a></div></nav></header><main class=wrap>"""

    # 横幅
    if n_open:
        h += f'<div class="banner ok"><b>现在有 {n_open} 个在报名期的可报岗位</b>，往下看“现在能报”。</div>'
    else:
        last_line = ""
        if rhy:
            y, d = rhy[-1]
            last_line = f"最近一批（{y} 年省考）报名自 {d} 起，已过截止。"
        h += (f'<div class="banner wait"><b>当前没有在报名期的可报岗位。</b>{esc(last_line)}'
              f'{"下一批按最近一届推算约在 " + nxt + "（仅供参考，以官方公告为准）。" if nxt else ""}</div>')

    # KPI
    kp = [("在报名期可报", n_open, "个", "var(--g)"),
          ("对口岗位库", len(tierA), "个单位岗位", "var(--b)"),
          ("专业不限岗位库", len(libs) - len(tierA), "个", "var(--o)"),
          ("招聘公告", len(recruit), f"条·来源正常 {n_ok}/{len(hs)}", "var(--gr)")]
    h += "<section class=kpis>" + "".join(
        f'<div class=kpi style="border-top:3px solid {c}"><small>{esc(t)}</small><b>{v}</b><span>{esc(u)}</span></div>' for t, v, u, c in kp) + "</section>"

    # 现在能报
    h += '<section id=now class=card><h2>现在能报</h2>'
    if live:
        h += "<div class=jobs>"
        for j in sorted(live, key=lambda j: (LV_RANK.get(j.get("level"), 9), j.get("deadline") or "9999")):
            h += (f'<div class=job><b class=star>{star_str(stars(j.get("level"), n_of(j.get("num")), 1))}</b>'
                  f'<div><b>{esc(j.get("unit"))}</b>｜{esc(j.get("job"))}<br><span class=mut>代码{esc(j.get("code"))}｜{n_of(j.get("num")) or "?"}人｜'
                  f'{LV_LABEL.get(j.get("level"), "")}｜{esc(j["st"])}：{esc(j["st_note"])}</span><br>'
                  f'<a href="{esc(j.get("url"))}">公告原文</a></div></div>')
        h += "</div>"
    else:
        h += "<p class=mut>暂无。公告一旦进入报名期并有符合你条件的岗位，这里会置顶显示，同时微信推送。</p>"
    h += "</section>"

    # 岗位库
    def lib_rows(rows):
        yrs = sorted({y for e in libs for y in e["years"] if y})
        t = "<div class=tw><table><tr><th>★</th><th>单位 · 岗位</th><th>专业</th>" + "".join(f"<th>{y}</th>" for y in yrs) + "</tr>"
        for e in rows:
            cells = ""
            for y in yrs:
                v = e["years"].get(y)
                cells += (f'<td class="yc on"><a href="{esc(e["urls"].get(y))}">{v}人</a></td>' if v else '<td class=yc>·</td>')
            t += (f'<tr><td class=star>{star_str(e["stars"])}</td><td><b>{esc(e["unit"])}</b><br><span class=mut>{esc(e["job"])}</span></td>'
                  f'<td><span class=tag style="background:{LV_COLOR[e["level"]]}">{LV_LABEL[e["level"]]}</span></td>{cells}</tr>')
        return t + "</table></div>"
    h += (f'<section id=lib class=card><h2>岗位库 <small>按你的条件筛过的往期岗位</small></h2>'
          f'<p class=mut>共 {len(libs)} 个岗位（对口 {len(tierA)}、专业不限 {len(libs) - len(tierA)}）。'
          f'仅含招录机关为“广州市/广州市某区”的岗位，工作地点按属地判定，报名前请核对职位说明。连续多年出现 = 常规编制需求，更值得盯。</p>')
    h += lib_rows(tierA[:15]) if tierA else "<p class=mut>暂无对口岗位。</p>"
    if len(tierA) > 15:
        h += f"<details><summary>查看其余 {len(tierA) - 15} 个对口岗位</summary>{lib_rows(tierA[15:])}</details>"
    rest = [e for e in libs if e["level"] == "any"]
    if rest:
        h += f"<details><summary>专业不限岗位（{len(rest)} 个，竞争面更广）</summary>{lib_rows(rest[:60])}</details>"
    l3a = [e for e in libs3 if e["level"] in ("exact", "class")]
    if libs3:
        h += (f"<details><summary>省直 / 中央驻穗单位（{len(libs3)} 个，其中对口 {len(l3a)} 个）：地点待核实</summary>"
              f"<p class=mut>这些单位机关在广州，但岗位可能分配到全省（如各地监狱），<b>不能当作广州岗位</b>，需在职位说明里确认工作地。</p>"
              f"{lib_rows(l3a[:40])}</details>")
    h += "</section>"

    # 图表
    tot_rows = len(jobs) + len(pending) + len(excluded) + len(cands)
    gz_rows = len(jobs) + len(cands)
    major_ok = len([c for c in cands if c.get("level") in LV_RANK]) + len(jobs)
    steps = [("全部岗位行", tot_rows, "各公告职位表逐行"), ("广州线索", gz_rows, "招录机关属地线索"),
             ("专业符合", major_ok, "精确/大类/不限"), ("其他条件通过", len(good) + len(jobs), "学历·往届·党员·性别等"),
             ("其中专业对口", len([c for c in good if c["level"] in ("exact", "class")]) + len([j for j in jobs if j.get("level") in ("exact", "class")]), "环境工程/环境类"),
             ("在报名期", n_open, "")]
    yrs = sorted({c.get("year") for c in good if c.get("year")})
    ser = {k: Counter(c.get("year") for c in good if c["level"] == k) for k in ("exact", "class", "upper", "any")}
    reasons = Counter()
    for e in excluded:
        reasons[(e.get("exclusion_reason") or "其他")[:14]] += 1
    mcount = Counter(c.get("level") for c in cands)
    reg = Counter(region(e["unit"]) for e in libs)
    h += '<section id=chart class=grid2>'
    h += f'<div class=card><h2>筛选漏斗</h2>{funnel(steps)}</div>'
    h += ('<div class=card><h2>逐年可报岗位 <small>通过全部条件</small></h2>' +
          (stacked_cols(yrs, ser, {"exact": "var(--g)", "class": "var(--b)", "upper": "#8b6fc9", "any": "var(--o)"},
                        {"exact": "精确对口", "class": "专业大类", "upper": "工学门类", "any": "专业不限"}) if yrs else "<p class=mut>暂无</p>") + "</div>")
    h += f'<div class=card><h2>被排除的主要原因</h2>{bars(reasons.most_common(7), "var(--gr)")}</div>'
    h += ('<div class=card><h2>广州线索岗位的专业匹配</h2>' + donut([(LV_LABEL[k], mcount.get(k, 0), LV_COLOR[k]) for k in ("exact", "class", "any", "none") if mcount.get(k)]) + "</div>")
    h += f'<div class=card><h2>岗位库的区域分布</h2>{bars(reg.most_common(10), "var(--b)")}</div>'
    tr = [(f'{y or "未识别"}·{t}', a.get("env", 0)) for (y, t), a in trend if a.get("env")]
    h += f'<div class=card><h2>环境相关岗位数 <small>各年各类公告</small></h2>{bars(tr[:8], "var(--g)")}</div></section>'

    # 报名节奏
    h += '<section id=rhythm class=card><h2>省考报名节奏</h2>'
    if rhy:
        h += "<div class=tl>" + "".join(f'<div class=tp><b>{y}</b><span>{d}</span></div>' for y, d in rhy) + (f'<div class="tp nx"><b>下一批</b><span>约 {esc(nxt)}</span></div>' if nxt else "") + "</div>"
        ms = "、".join(f"{int(d[5:7])}月" for _, d in rhy)
        h += f"<p class=mut>“年”为公告年份，日期为报名开始日；历届报名开始月份依次为 {ms}。预计月份的前一个月起建议每天留意。</p>"
    else:
        h += "<p class=mut>历史报名日期不足，无法推算。</p>"
    h += "</section>"

    # 公告
    tagc = {"报名中": "var(--g)", "未开始": "var(--b)", "已截止": "var(--gr)", "已截止(推断)": "var(--gr)", "截止日未识别": "var(--o)", "阶段公告": "var(--gr)"}
    h += f'<section id=ann class=card><h2>已收录公告 <small>{len(ann)} 条</small></h2><ul class=ann>'
    for a in sorted(ann, key=lambda a: (a.get("year") or 0, a.get("first_seen") or ""), reverse=True)[:25]:
        s = a.get("stats", {})
        h += (f'<li><span class=tag style="background:{tagc.get(a["st"], "var(--gr)")}">{esc(a["st"])}</span>'
              f'<a href="{esc(a.get("url"))}">{esc(a.get("title"))}</a><br><span class=mut>{esc(a.get("source"))}｜{a.get("year") or "年份未识别"}｜{esc(a["st_note"])}</span></li>')
    h += "</ul></section>"

    # 来源
    h += f'<section id=src class=card><h2>来源状态 <small>{n_ok}/{len(hs)} 可用</small></h2><div class=dots>'
    for n, (s, c) in hs.items():
        h += f'<span class=dot title="{esc(n)}：{s}"><i style="background:{c}"></i>{esc(n)}</span>'
    h += "</div></section>"

    # 口径
    h += """<section id=note class=card><h2>口径说明</h2><details><summary>星级怎么算</summary><p>专业精确对口 3 星、大类 2 星、专业不限 1 星；招 2 人及以上 +1；多个年份连续出现 +1；上限 5 星。星级只反映匹配度和岗位稳定性，不代表录取难度。</p></details>
<details><summary>工作地点怎么判定</summary><p>招录机关名称为“广州市/广州市某区”的，按属地判定在广州；省直、中央驻穗单位只能算线索，需看职位说明或单位地址。考区、笔试地点不是工作地点。</p></details>
<details><summary>数据缺口</summary><p>2022、2023 年省考公告未取得；趋势只基于已收录年份。扫描件、PDF、doc/rar 附件未解析，列在公告里需人工查看。</p></details>
<p class=mut>程序判断仅供参考，报名前以官方公告和职位表为准。</p></section></main>"""

    css = """:root{--bg:#f4f6f9;--card:#fff;--tx:#1b2430;--mut:#6a7686;--bd:#e4e9ef;--g:#2a9d6a;--b:#3a82c8;--o:#dd9627;--gr:#97a1af;--r:#d6534f}
@media(prefers-color-scheme:dark){:root{--bg:#0f141a;--card:#171f29;--tx:#e7ecf2;--mut:#93a0ae;--bd:#263140;--g:#3dbf88;--b:#5aa2e6;--o:#efb04a;--gr:#6d7886;--r:#e8756f}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--tx);font:15px/1.6 system-ui,-apple-system,"PingFang SC","Microsoft YaHei",sans-serif}
.wrap{max-width:980px;margin:0 auto;padding:0 14px}h1{font-size:22px;margin:14px 0 2px}h2{font-size:16px;margin:0 0 10px}h2 small{font-weight:400;color:var(--mut);font-size:12px;margin-left:6px}
header{background:var(--card);border-bottom:1px solid var(--bd);position:sticky;top:0;z-index:5}nav .wrap{display:flex;gap:6px;overflow-x:auto;padding-bottom:8px}
nav a{white-space:nowrap;font-size:13px;color:var(--tx);text-decoration:none;background:var(--bg);border:1px solid var(--bd);border-radius:99px;padding:3px 12px}
a{color:var(--b)}.mut{color:var(--mut);font-size:13px}.chip{display:inline-block;font-size:12px;border:1px solid var(--bd);border-radius:99px;padding:0 8px;margin:2px 4px 2px 0}
main{padding-top:12px;padding-bottom:40px}.card,.kpi,.banner{background:var(--card);border:1px solid var(--bd);border-radius:14px;padding:14px;margin-bottom:12px}
.banner{font-size:14px}.banner.ok{border-left:5px solid var(--g)}.banner.wait{border-left:5px solid var(--o)}
.kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:10px;margin-bottom:12px}.kpi{margin:0}.kpi small{color:var(--mut)}.kpi b{display:block;font-size:30px;line-height:1.2}.kpi span{color:var(--mut);font-size:12px}
.grid2{display:grid;grid-template-columns:repeat(auto-fit,minmax(300px,1fr));gap:12px;margin-bottom:12px}.grid2 .card{margin:0}
.job{display:flex;gap:10px;padding:8px 0;border-top:1px solid var(--bd)}.star{color:var(--o);letter-spacing:1px;white-space:nowrap;font-weight:400}
.tw{overflow-x:auto}table{border-collapse:collapse;width:100%;font-size:13px}th,td{padding:6px 8px;border-bottom:1px solid var(--bd);text-align:left;vertical-align:top}th{color:var(--mut);font-weight:500;white-space:nowrap}
td.yc{text-align:center;color:var(--gr);white-space:nowrap}td.on{background:color-mix(in srgb,var(--g) 14%,transparent);font-weight:600}td.on a{text-decoration:none;color:var(--g)}
/* V2.4 T2 手机可读性：岗位库表"单位·岗位"列给最小宽度，避免 375px 下被挤成一字一行（表格容器内横向滚动） */
#lib .tw td:nth-child(2){min-width:168px}#lib .tw td:nth-child(3),#lib .tw td:nth-child(3) .tag{white-space:nowrap}
.tag{display:inline-block;color:#fff;font-size:11px;padding:0 7px;border-radius:99px;margin-right:6px;white-space:nowrap}
.bars .br{display:grid;grid-template-columns:96px 1fr 52px;gap:6px;align-items:center;margin:5px 0;font-size:12px}.bl{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.bt{background:var(--bg);border-radius:6px;height:12px;display:block}.bt i{display:block;height:100%;border-radius:6px}.bv{text-align:right}
.fn .fr{display:grid;grid-template-columns:1fr 112px;gap:8px;align-items:center;margin:6px 0}.fb{background:var(--b);color:#fff;border-radius:8px;padding:5px 9px;font-size:12px;min-width:70px}.fv b{font-size:15px}.fv em{font-style:normal;color:var(--mut);font-size:11px;margin-left:5px}.fv small{display:block;color:var(--mut);font-size:11px;line-height:1.2}
.chart{width:100%;height:auto}.sv{font-size:11px;fill:var(--tx)}.sx{font-size:11px;fill:var(--mut)}.legend{display:flex;gap:12px;flex-wrap:wrap;font-size:12px;color:var(--mut)}.lg i,.lgr i{display:inline-block;width:10px;height:10px;border-radius:3px;margin-right:4px}
.dn{display:flex;align-items:center;gap:12px;flex-wrap:wrap}.donut{width:130px;flex:none}.dv{font-size:15px;font-weight:700;fill:var(--tx)}.dl{font-size:8px;fill:var(--mut)}.dl2{font-size:12px}.lgr b{margin:0 6px 0 8px}.lgr em{font-style:normal;color:var(--mut)}
.tl{display:flex;gap:8px;overflow-x:auto;padding:4px 0}.tp{flex:none;border:1px solid var(--bd);border-radius:10px;padding:6px 12px;text-align:center}.tp b{display:block}.tp span{font-size:12px;color:var(--mut)}.tp.nx{border-style:dashed;border-color:var(--o)}
.ann{list-style:none;padding:0;margin:0}.ann li{padding:7px 0;border-top:1px solid var(--bd);font-size:14px}.dots{display:flex;flex-wrap:wrap;gap:6px 14px;font-size:12px}.dot i{display:inline-block;width:9px;height:9px;border-radius:50%;margin-right:4px}
details{margin:8px 0}summary{cursor:pointer;color:var(--b);font-size:13px}"""
    page = (f"<!doctype html><html lang=zh><head><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'>"
            f"<title>{esc(title)}</title><style>{css}</style></head><body>{h}</body></html>")
    os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(page)
    return {"live": n_open, "library": len(libs), "tierA": len(tierA), "candidates_good": len(good), "bytes": len(page.encode())}
