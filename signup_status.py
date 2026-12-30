"""V2.4 报名日期修复 + 报名状态推断（独立模块，不依赖 main.py）

解决的真实问题（来自 v2.3 的 state.json）：
  71 条公告中 0 条识别出“报名截止日”。原因：公告写成
  “报名时间2026年11月2日9︰00至6日16︰00”——结束日省略了月份，且用了全角“︰”，
  原 DATE_PAT 必须有“X月X日”，所以只抽到起始日。结果 is_live() 在 deadline 为空时
  按“年份>=今年”判断，2027 省考（报名11月6日已截止）被当成在报名。
"""
import re
import datetime as dt

_RANGE = re.compile(
    r"(?:报名时间|报名日期|网上报名|报名)[:：︰\s]*(?:自)?\s*"
    r"(?:(\d{4})年)?(\d{1,2})月(\d{1,2})日[^至到\-—~～；。]{0,14}?"
    r"(?:至|到|-|—|~|～)\s*(?:(\d{4})年)?(?:(\d{1,2})月)?(\d{1,2})日"
)


def signup_range(text, ref_year=None):
    """返回 (开始日, 截止日, 原文片段)；识别不到返回 (None, None, '')。
    结束日可省略年/月（“至6日”“至11月6日”均可），按开始日补全，跨月自动进位到下月。"""
    t = re.sub(r"\s+", "", text or "")
    m = _RANGE.search(t)
    if not m:
        return None, None, ""
    y1, m1, d1, y2, m2, d2 = m.groups()
    y1 = int(y1) if y1 else (ref_year or dt.date.today().year)
    try:
        start = dt.date(y1, int(m1), int(d1))
        end_y = int(y2) if y2 else y1
        end_m = int(m2) if m2 else start.month
        end = dt.date(end_y, end_m, int(d2))
        if end < start and not m2:  # “28日至3日”：结束日在下个月
            nm = start.month % 12 + 1
            end = dt.date(start.year + (start.month == 12), nm, int(d2))
        if end < start:
            return None, None, m.group(0)[:100]
    except ValueError:
        return None, None, m.group(0)[:100]
    return start, end, m.group(0)[:100]


def signup_status(dates, deadline=None, today=None):
    """推断报名状态。返回 (状态, 说明)。状态：
    报名中 / 未开始 / 已截止 / 已截止(推断) / 截止日未识别
    dates 为 main.py 里 it['dates'] 的结构：{'报名开始': {'date': 'YYYY-MM-DD'}, ...}"""
    today = today or dt.date.today()
    d = {k: v.get("date") for k, v in (dates or {}).items() if v}
    iso = lambda s: dt.date.fromisoformat(s) if s else None
    if deadline:
        dd = iso(deadline)
        return ("已截止", f"报名截止 {deadline}") if dd < today else ("报名中", f"报名截止 {deadline}")
    start = iso(d.get("报名开始"))
    if start and start > today:
        return "未开始", f"报名开始 {start}"
    # 报名截止日缺失：笔试/准考证/资格审核已发生 → 报名必然已结束
    for k in ("笔试日期", "准考证打印", "资格复审"):
        x = iso(d.get(k))
        if x and x <= today:
            return "已截止(推断)", f"{k} {x} 已过，报名必已结束"
    if start:
        return "截止日未识别", f"报名开始 {start}，请到公告核对截止日"
    return "截止日未识别", "公告未识别出报名日期"


def is_open(dates, deadline=None, today=None):
    """替换 main.is_live：只有明确“报名中”才算在报；截止日未识别的不再默认算在报。"""
    return signup_status(dates, deadline, today)[0] == "报名中"


def add_signup_deadline(dates, text, ref_year=None):
    """给 main.extract_dates() 的结果补上“报名截止”（来自“报名时间 X 至 Y”区间）。
    接入方式：extract_dates 末尾 `return add_signup_deadline(out, t)`；
    effective_deadline 里认 d.get('from_range') 为明确证据。已有明确“报名截止”字样的不覆盖。"""
    if "报名截止" in dates:
        return dates
    start, end, ev = signup_range(text, ref_year)
    if end:
        dates["报名截止"] = {"date": str(end), "evidence": ev, "confidence": "中", "from_range": True}
        dates.setdefault("报名开始", {"date": str(start), "evidence": ev, "confidence": "中"})
    return dates
