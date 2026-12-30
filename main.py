#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""广州公务员及正式事业编招聘监测 v2.4

依据《WorkBuddy执行单 V2.2（最终版）》《V2.3 二次整改执行单》《执行单 V2.4：让它真正能用》：
  - 匹配判定统一走 rules.py（P0-1~P0-6）
  - 医院/医疗机构整类排除、教师/教学岗位岗位级排除、学校非教师岗保留继续判断
  - 目录版本隔离、实际工作地点、编制性质、应届/政治面貌、档案待确认字段
  - 附件解析升级(xlsx/xls/docx/pdf文本)、日期证据、推送成功校验、状态隔离、复合键去重
  - V2.3：三层列表、地点证据等级、专业匹配与最终可报资格解耦、公告级文本隔离
  - V2.3：--reprocess-pending / --rebuild 历史公告重处理，不推送、不丢历史
  - V2.4：报名区间截止日识别、机关属地判定(可切回 strict)、新汇总页、
          专业不限岗位只在页面展示，只推送对口岗位

用法：
  python main.py                     正常运行
  python main.py --test              发送一条真实测试推送（帮助文本已明确）
  python main.py --check-push        只做本地配置/连通性检查，不发送任何消息
  python main.py --baseline          全流程不发送任何消息，只初始化状态与网页
  python main.py --reprocess-pending 重处理历史待核实公告；不发送任何消息
  python main.py --rebuild           全量重建所有已知公告；不发送任何消息，输出差异报告
"""
import os, re, sys, json, zipfile, hashlib, warnings, datetime as dt, html as H
from urllib.parse import urljoin
from collections import Counter
import requests, yaml, pandas as pd
from bs4 import BeautifulSoup
import rules as R
from signup_status import add_signup_deadline, is_open, signup_status
from dashboard import render_dashboard

warnings.filterwarnings("ignore")
ROOT = os.path.dirname(os.path.abspath(__file__))
CFG = yaml.safe_load(open(os.path.join(ROOT, "config.yaml"), encoding="utf-8"))
P = CFG.get("profile", {})
# V2.4 overlay：推送等级从 config 读取（默认 exact,class；专业不限只在网页展示）
PUSH_LEVELS = tuple(CFG.get("push", {}).get("levels", ["exact", "class"]))
# 让 rules 模块的全局 location_mode 与 config 对齐，保证不传参的 judge_position 调用一致
R.LOCATION_MODE = CFG.get("location_mode", "org_territory")
R.USE_EXAM_AREA = CFG.get("use_exam_area", True)
if os.environ.get("BIRTH_DATE"):   # 公开仓库里不要写出生日期，用 GitHub Secrets 传入
    P["birth_date"] = os.environ["BIRTH_DATE"]
_UA = os.path.join(ROOT, "unit_area.yaml")
if os.path.exists(_UA):
    R.UNIT_AREA = {R._unit_key(k): v for k, v in (yaml.safe_load(open(_UA, encoding="utf-8")) or {}).items()}
DOCS = os.path.join(ROOT, "docs")
CACHE = os.path.join(ROOT, "cache")
STATE_DIR = os.path.join(ROOT, "state")          # P1-7：内部状态移出公开目录
os.makedirs(DOCS, exist_ok=True); os.makedirs(CACHE, exist_ok=True); os.makedirs(STATE_DIR, exist_ok=True)
STATE_F = os.path.join(STATE_DIR, "state.json")
STATE_VER = 3
# V2.3：代码版本写入每条公告记录，用于判定"代码已更新但历史结果仍是旧的"，
# 避免 URL 一旦进入 state.json 就被永久跳过（执行单第五节）。
CODE_VER = "v2.5"
REPORT_DIR = os.path.join(ROOT, "reports")
os.makedirs(REPORT_DIR, exist_ok=True)
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120 Safari/537.36"}
TODAY = dt.date.today()
LABEL = {"exact": "专业精确对口(B082602)", "class": "专业类符合(B0826)",
         "upper": "上级范围匹配(待核实)", "any": "专业不限",
         "none": "专业不匹配", "pending": "专业字段待核实"}
INC = re.compile(r"(招聘|招考|招录|录用|选聘|招收).{0,40}(公告|简章|通告|启事)|(公告|简章|通告).{0,30}(招聘|招考|招录|录用)|公开招聘|考试录用")
EXC = re.compile(r"政策|法规|招聘会|专栏|专题|指南|解读|问答|常见问题|培训")
# 纯栏目导航链接（不是公告详情页），P1-1：不要把首页/导航可访问当成招聘栏目可采集
NAV_ONLY = re.compile(r"^(事业单位公开招聘|事业单位招聘公告|招聘公告|通知公告|公开招聘|招聘信息|招考信息|"
                      r"招聘政策法规|政策法规|事业单位招聘|公告公示|公示公告|全省招聘岗位信息|本市招聘岗位信息)$")

# P0-5：医院/医疗机构在标题层整类排除；教师/教学交给 rules.target_scope 岗位级判断，
# 不再用旧的粗粒度标题一刀切（避免误删学校非教师岗公告）。
MEDICAL_TITLE = R.MEDICAL_UNIT
NON_FORMAL_TITLE = re.compile(r"编外|聘用制|合同制|临聘|劳务派遣|政府购买服务|政府聘员|政府雇员|聘员|雇员|辅警|协管|环卫|保洁|保安|司机|企业用工|社区专职|公益性岗位|治安联防|社会工作者|社会化工会|党建组织员|经济联合社|办公室文员|辅助人员")
# V2.5：只记录广东省内公告，省外公告既不抓取也不计入基数
GD_WORDS = re.compile("广东|广州|深圳|粤|" + "|".join(R.GD_CITIES))
OTHER_PROV = re.compile("北京|天津|上海|重庆|河北|山西|辽宁|吉林|黑龙江|江苏|浙江|安徽|福建|江西|山东|河南|湖北|湖南|海南|四川|贵州|云南|陕西|甘肃|青海|内蒙古|广西|西藏|宁夏|新疆")


def out_of_scope(title, trusted=True):
    """返回剔除原因；None 表示保留。汇总站(trusted=False)标题没有广东线索的一律不收。"""
    t = title or ""
    if NON_FORMAL_TITLE.search(t):
        return "非正式编制类公告"
    if re.search("广东|广州|深圳|粤", t):
        return None
    if OTHER_PROV.search(t):
        return "省外公告"
    if not trusted and not GD_WORDS.search(t):
        return "汇总站且无广东线索"
    return None
EXTRA_EXC_TITLE = re.compile(CFG.get("exclude_title", "")) if CFG.get("exclude_title") else None

# 流程更新类公告不简单丢弃，但不得进入推荐/趋势（执行单 P0-5 第9条）
FLOW_UPDATE = re.compile(r"拟聘|拟录|公示|成绩|面试|体检|考察|递补|入围|笔试|资格复审")
UPDATE_KIND = re.compile(r"补充公告|更正公告|延期|延长报名|取消岗位|岗位调整|取消招聘|补充通知|更正|补充")

CN = {"一": 1, "二": 2, "两": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9, "十": 10}
MAX_ATTACH_BYTES = int(CFG.get("max_attachment_mb", 40)) * 1024 * 1024

# 可选依赖：缺则明确标注"暂未解析"，不伪装成功
try:
    import docx as _docx
except Exception:
    _docx = None
try:
    import pymupdf as _pymupdf
except Exception:
    try:
        import fitz as _pymupdf
    except Exception:
        _pymupdf = None


# ---------------- 基础 ----------------
def norm_url(u):
    return "https://" + u[7:] if u.startswith("http://") and ".gov.cn" in u else u


def get(url, binary=False, retries=2, backoff=0.6):
    """有限重试 + 指数退避 + 请求间隔（P1-1）。"""
    import time
    cands = [url] + (["http://" + url[8:]] if url.startswith("https://") and ".gov.cn" in url else [])
    last = None
    for u in cands:
        for i in range(retries):
            try:
                r = requests.get(u, headers=UA, timeout=25)
                r.raise_for_status()
                if binary:
                    return r.content
                r.encoding = r.apparent_encoding or "utf-8"
                time.sleep(backoff)
                return r.text
            except Exception as e:
                last = e
                time.sleep(backoff * (2 ** i))
    raise last


def norm(x):
    return R.norm(x)


def g(r, *keys):
    return R.g(r, *keys)


def pick(r, pat, *fallback):
    return R.pick(r, pat, *fallback)


# ---------------- P1-5 日期证据 ----------------
DATE_PAT = r"(?:(\d{4})年)?(\d{1,2})月(\d{1,2})日"
DATE_TYPES = [
    ("报名开始", r"(?:报名开始|开始报名|报名时间[:：]?(?:自|至)?|网上报名[:：]?(?:自|至)?)"),
    ("报名截止", r"(?:报名截止|报名结束|报名时间(?:截止|止|结束)|网上报名(?:截止|结束)|截止报名|报名截至)"),
    ("缴费截止", r"(?:缴费截止|缴费时间截止|网上缴费截止)"),
    ("准考证打印", r"(?:准考证打印|打印准考证)"),
    ("笔试日期", r"(?:笔试时间|笔试日期|笔试定于|公共科目笔试)"),
    ("资格复审", r"(?:资格复审|资格复核|现场资格审查)"),
]


def extract_dates(text):
    """分别提取各类日期，保存原文片段与置信度；只有明确报名截止证据才设报名截止日。"""
    t = norm(text)
    out = {}
    for label, head in DATE_TYPES:
        m = re.search(head + r"[^。；]{0,80}", t)
        if not m:
            continue
        seg = m.group(0)
        ds = re.findall(DATE_PAT, seg)
        if not ds:
            continue
        base = re.search(r"(20\d\d)年", seg)
        base_y = int(base.group(1)) if base else TODAY.year
        yy, mm, dd = ds[0] if label == "报名开始" else ds[-1]
        try:
            y = int(yy) if yy else base_y
            d = dt.date(y, int(mm), int(dd))
            if not yy and not base and d < TODAY - dt.timedelta(days=200):
                d = d.replace(year=d.year + 1)
        except ValueError:
            continue
        out[label] = {"date": str(d), "evidence": seg[:120],
                      "confidence": "高" if label == "报名截止" and re.search(r"报名截止|报名结束|截止报名", seg) else "中"}
    # V2.4 P0-1：补"报名时间 X 至 Y"区间的截止日（结束日可省略年/月、全角冒号）
    return add_signup_deadline(out, t)


def effective_deadline(dates):
    """只有识别到明确'报名截止/报名时间结束'证据或报名区间终点才返回报名截止日。"""
    d = dates.get("报名截止")
    if d and (d.get("from_range") or
              re.search(r"报名截止|报名结束|报名时间(?:截止|止|结束)|截止报名|报名截至", d["evidence"])):
        return d["date"]
    return None


# ---------------- P1-4 附件解析 ----------------
def safe_zip_tables(path):
    """安全解压：拒绝路径穿越、限制大小，返回 (文件列表, 状态, 说明)。"""
    out, notes = [], []
    try:
        with zipfile.ZipFile(path) as zf:
            for i, info in enumerate(zf.infolist()):
                name = info.filename
                if name.startswith("/") or ".." in name.replace("\\", "/").split("/"):
                    notes.append(f"拒绝不安全路径：{name}")
                    continue
                if info.file_size > MAX_ATTACH_BYTES:
                    notes.append(f"跳过超大文件：{name}")
                    continue
                ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
                if ext not in ("xls", "xlsx", "pdf", "docx", "zip"):
                    notes.append(f"暂未解析：{name}")
                    continue
                p = f"{path}.{i}.{ext}"
                open(p, "wb").write(zf.read(info))
                out.append(p)
    except Exception as e:
        return [], "failed", f"ZIP解压失败：{e}"
    return out, "ok", "；".join(notes)


def rows_to_recs(heads, rows):
    """把二维表格转成 dict 记录，合并单元格向下填充，保留工作表行号。"""
    out, last = [], {}
    for ri, row in enumerate(rows):
        rec = {}
        for h, v in zip(heads, row):
            v = norm(v)
            if re.search("单位|部门|工作地", h):
                v = v or last.get(h, "")
                last[h] = v
            rec[h] = v
        if any(rec.values()):
            rec["__row__"] = ri + 1
            out.append(rec)
    return out


def parse_excel(path, sheet=None):
    """xls/xlsx：全部工作表、多行表头、合并单元格填充、保留行号。"""
    out = []
    book = pd.read_excel(path, sheet_name=None, header=None, dtype=str)
    for sn, df in book.items():
        if sheet and sn != sheet:
            continue
        hi = None
        for i in range(min(12, len(df))):
            row = " ".join(norm(x) for x in df.iloc[i].tolist())
            if ("职位" in row or "岗位" in row) and "专业" in row:
                hi = i
                break
        if hi is None:
            continue
        heads = [norm(x) or f"col{j}" for j, x in enumerate(df.iloc[hi])]
        rows = df.iloc[hi + 1:].values.tolist()
        for rec in rows_to_recs(heads, rows):
            rec["__sheet__"] = sn
            out.append(rec)
    return out


def parse_docx(path):
    """docx：读取正文与表格。返回 (记录列表, 状态, 说明)。"""
    if _docx is None:
        return [], "unsupported", "python-docx 未安装，暂未解析"
    try:
        d = _docx.Document(path)
        text = "\n".join(p.text for p in d.paragraphs)
        out = []
        for ti, tb in enumerate(d.tables):
            rows = [[c.text for c in r.cells] for r in tb.rows]
            if len(rows) < 2:
                continue
            heads = [norm(x) or f"col{j}" for j, x in enumerate(rows[0])]
            for rec in rows_to_recs(heads, rows[1:]):
                rec["__sheet__"] = f"docx表{ti + 1}"
                out.append(rec)
        return out, "ok", f"正文{len(text)}字符，表格{len(d.tables)}个"
    except Exception as e:
        return [], "failed", f"docx解析失败：{e}"


def parse_pdf(path):
    """pdf：优先提取文本与表格，保留页码证据；扫描版需OCR，暂标注未解析。"""
    if _pymupdf is None:
        return [], "unsupported", "PyMuPDF 未安装，暂未解析"
    try:
        doc = _pymupdf.open(path)
        chunks, total = [], 0
        for pi, page in enumerate(doc):
            t = page.get_text()
            total += len(t)
            chunks.append(f"[第{pi + 1}页]{t}")
        if total < 80:
            return [], "needs_ocr", f"文本仅{total}字符，疑似扫描版，需OCR；暂未解析"
        text = "\n".join(chunks)
        return [], "text_only", f"已提取{total}字符（{len(doc)}页），未做岗位表结构化；证据：{text[:160]}"
    except Exception as e:
        return [], "failed", f"pdf解析失败：{e}"


def parse_attachment(path):
    """统一入口，返回 (记录列表, 状态, 说明)。状态 ok 才表示解析出岗位行。"""
    size = os.path.getsize(path) if os.path.exists(path) else 0
    if size > MAX_ATTACH_BYTES:
        return [], "failed", "附件超过大小上限"
    ext = path.rsplit(".", 1)[-1].lower()
    if ext == "zip":
        files, st, note = safe_zip_tables(path)
        if st != "ok":
            return [], st, note
        recs, notes = [], [note] if note else []
        for f in files:
            r, s, n = parse_attachment(f)
            recs.extend(r)
            if s != "ok":
                notes.append(f"{os.path.basename(f)}:{s}:{n}")
        return recs, "ok" if recs else "no_rows", "；".join(notes)
    if ext in ("xls", "xlsx"):
        try:
            recs = parse_excel(path)
            return recs, "ok" if recs else "no_rows", f"Excel解析{len(recs)}行"
        except Exception as e:
            return [], "failed", f"Excel解析失败：{e}"
    if ext == "docx":
        return parse_docx(path)
    if ext == "pdf":
        return parse_pdf(path)
    if ext in ("doc", "rar", "7z", "xlsb"):
        return [], "unsupported", f"{ext} 暂未解析"
    return [], "unsupported", f"不支持的类型 {ext}"


def attachments(soup, base):
    return [(a.get_text(strip=True), norm_url(urljoin(base, a["href"]))) for a in soup.find_all("a", href=True)
            if re.search(r"\.(xlsx?|zip|pdf|docx?|rar|7z)(\?|$)", a["href"], re.I)]


# ---------------- P1-2 复合键去重与公告更新 ----------------
def dedup_key(it):
    """基于官方URL/公告ID/单位/年份/批次的复合键，不按标题去重。

    V2.4 T5：dedup_key 故意不按标题去重（防止误删不同批次）；
    同标题同年份的重复只在趋势统计里按（标题去空白+年份）去重，另一来源记入 also_from。
    """
    u = re.sub(r"[?#].*$", "", it.get("url", "") or "")
    unit = it.get("unit", "") or ""
    year = it.get("year") or ""
    batch = re.search(r"第[一二三四五六七八九十\d]+批|第\d+次|上半年|下半年|集中招聘|专项招聘", it.get("title", "") or "")
    return "|".join([u, unit, str(year), batch.group(0) if batch else ""])


def link_update(items, upd):
    """把补充/更正/延期/取消公告关联到原招聘事项，返回 (是否关联成功, 说明)。"""
    t = upd.get("title", "")
    kind = ("延期" if "延期" in t or "延长报名" in t else
            "取消" if "取消" in t else
            "更正" if "更正" in t else "补充")
    # 去掉流程性措辞后取核心标题片段做关联，避免"报名/部分岗位"等插入词导致匹配失败
    stop = re.compile(r"关于|《|》|的|补充公告|更正公告|延期公告|取消岗位|岗位调整|取消招聘|"
                      r"补充通知|更正|补充|延期|延长报名|取消|公告|部分|报名|通知")
    core = stop.sub("", t).strip()
    def common_prefix(a, b):
        n = 0
        for x, y in zip(a, b):
            if x != y:
                break
            n += 1
        return n
    cands = [it for it in items.values() if not it.get("skip")
             and core and (core in it.get("title", "") or it.get("title", "") in t
                           or common_prefix(core, it.get("title", "")) >= 8)]
    if not cands:
        return False, f"未找到可关联的原公告（{kind}），标待人工关联"
    c = cands[0]
    c.setdefault("updates", []).append({"kind": kind, "title": t, "url": upd.get("url", ""), "date": str(TODAY)})
    c["last_updated"] = str(TODAY)
    if kind == "延期":
        d = extract_dates(upd.get("text", ""))
        nd = effective_deadline(d)
        if nd:
            c["deadline"], c["deadline_evidence"] = nd, d["报名截止"]["evidence"]
            c["reminded"] = []
    if kind == "取消":
        c["cancelled"] = True
    return True, f"关联到原公告：{c.get('title', '')[:40]}（{kind}）"


# ---------------- 来源列表 / 公告处理 ----------------
def list_links(html, base):
    soup = BeautifulSoup(html, "html.parser")
    seen, out = set(), []
    for a in soup.find_all("a", href=True):
        t = (a.get("title") or a.get_text(strip=True) or "").strip()
        h = a["href"]
        if len(t) < 8:
            continue
        # V2.4 T4-(a)：部分政务系统把真实公告 URL 藏在 onclick="openLinkWindow('...')"，
        # href 仅为 javascript:; —— 从 onclick 提取 http(s) 绝对地址，避免误判为"JS 渲染 0 条"。
        if h.startswith(("javascript", "#", "mailto")):
            m = re.search(r"https?://[^\s'\"]+", a.get("onclick", "") or "")
            if not m:
                continue
            h = m.group(0).rstrip(");,'\"")
        if not INC.search(t) or EXC.search(t) or NAV_ONLY.search(t):
            continue
        if MEDICAL_TITLE.search(t) or NON_FORMAL_TITLE.search(t):
            continue
        if EXTRA_EXC_TITLE and EXTRA_EXC_TITLE.search(t):
            continue
        u = norm_url(urljoin(base, h))
        if u not in seen:
            seen.add(u)
            out.append((t, u))
    return out


def api_json_links(text, base):
    """V2.4 T4-(a)：列表由 JS 从 JSON 接口渲染时，直接从接口 JSON 取 (标题, 绝对URL)。

    接口形态（海珠区等南方网政务 CMS）：{"category":{...},"articles":[{"title":..,"url":..}]}
    过滤规则与 list_links 完全一致，保证不是"放宽 INC 把导航塞进来"。
    """
    try:
        d = json.loads(text)
    except Exception:
        return []
    arts = d.get("articles") if isinstance(d, dict) else None
    if not isinstance(arts, list):
        return []
    seen, out = set(), []
    for a in arts:
        if not isinstance(a, dict):
            continue
        t = (a.get("title") or a.get("short_title") or "").strip()
        h = a.get("url") or a.get("link") or ""
        if len(t) < 8 or not h:
            continue
        if not INC.search(t) or EXC.search(t) or NAV_ONLY.search(t):
            continue
        if MEDICAL_TITLE.search(t) or NON_FORMAL_TITLE.search(t):
            continue
        if EXTRA_EXC_TITLE and EXTRA_EXC_TITLE.search(t):
            continue
        u = norm_url(urljoin(base, h))
        if u not in seen:
            seen.add(u)
            out.append((t, u))
    return out


def row_identity(rec):
    return (pick(rec, r"(招录|用人|招聘|招考|录用)?(机关|单位|部门)(名称)?", "单位", "部门"),
            pick(rec, r"(职位|岗位)(名称)?", "职位名称", "岗位名称", "职位", "岗位"),
            pick(rec, r"(职位|岗位)代码", "代码"))


def page_cache_path(url):
    """V2.3：详情页 HTML 缓存，重处理时避免重复下载未变化页面。"""
    return os.path.join(CACHE, "page_" + hashlib.md5(url.encode()).hexdigest() + ".html")


def push_candidates(view):
    """V2.4 T3：微信推送池只取专业对口岗位（PUSH_LEVELS，默认 exact/class）。

    专业不限(any)岗位只在网页展示，不进入新增推送与截止提醒；
    jobs 本身（页面展示）不做过滤，避免影响岗位库与趋势统计。
    """
    return [j for j in view["jobs"] if j.get("level") in PUSH_LEVELS]


def announcement_type(title, src=None):
    """V2.4 T5：公告类型先看标题关键词，来源 config 的 type 仅作兜底。

    "考试录用公务员/公务员招考"→公务员；"事业单位/事业编制/教研人员"→事业单位。
    修正"省委党校2027年度公开招聘教研人员公告"被来源 type 误标为公务员的问题。
    """
    src = src or {}
    tc = re.sub(r"\s+", "", title or "")
    if re.search(r"考试录用公务员|录用公务员|公务员招考", tc):
        return "公务员"
    if re.search(r"事业单位|事业编制|教研人员", tc):
        return "事业单位"
    return src.get("type") or ("公务员" if re.search(r"公务员|考试录用", title or "") else
                               "事业单位" if "事业单位" in (title or "") else "其他")


def process(url, title, src, soup=None, text=None, cache_only=False):
    """处理单条公告：返回带 main/gz_candidates/pending/excluded 四类岗位的记录。

    cache_only=True 用于 --reprocess-pending / --rebuild：优先复用本地页面与附件缓存，
    不重复下载未变化的内容（执行单第五节"不重复下载未变化的附件，可使用文件哈希缓存"）。
    """
    if soup is None:
        cp = page_cache_path(url)
        if cache_only and os.path.exists(cp):
            html = open(cp, encoding="utf-8", errors="replace").read()
        else:
            html = get(url)
            try:
                open(cp, "w", encoding="utf-8").write(html)
            except Exception:
                pass
        soup = BeautifulSoup(html, "html.parser")
    text = text if text is not None else soup.get_text("\n", strip=True)
    title = title or (soup.title.get_text(strip=True) if soup.title else url)
    src = src or {}

    # 医院/医疗机构整份公告不进目标岗位库（P0-5 第5条）
    medical_hit = MEDICAL_TITLE.search(title)

    year_m = re.search(r"(20\d\d)\s*年", title) or re.search(r"(20\d\d)\s*年", text[:600])
    year = int(year_m.group(1)) if year_m else None
    typ = announcement_type(title, src)
    dates = extract_dates(text)
    it = {
        "title": title, "url": url, "source": src.get("name", ""),
        "trusted": src.get("trusted", True), "year": year, "type": typ,
        "dates": dates, "deadline": effective_deadline(dates),
        # V2.3 三层列表：正式可报主列表 / 广州候选待核实 / 其他待核实 / 排除
        "main": [], "gz_candidates": [], "pending": [], "excluded": [], "unparsed": [],
        # V2.3 P1-9：每个附件记录下载/哈希/格式/解析状态/行数/失败原因/是否需人工
        "attach_records": [], "code_ver": CODE_VER, "cache_only": bool(cache_only),
        # V2.3 统计口径：专业匹配与地点证据等独立于最终可报资格累加
        "stats": {"gz": 0, "env": 0, "exact": 0, "class": 0, "upper": 0, "any": 0,
                  "medical": 0, "teacher": 0, "nonformal": 0, "bianzhi_pending": 0,
                  "attach_ok": 0, "attach_failed": 0, "attach_cache_hit": 0, "parsed_rows": 0,
                  "major_exact": 0, "major_class": 0, "major_upper": 0, "major_any": 0,
                  "major_none": 0, "major_pending": 0,
                  "loc_L1": 0, "loc_L2": 0, "loc_L3": 0, "loc_L0": 0, "loc_OUT": 0,
                  "gz_candidate": 0, "emp_confirmed": 0, "final_main": 0},
        "first_seen": str(TODAY), "checked": str(TODAY),
        "source_meta": {"level": src.get("level"), "region": src.get("region"),
                        "content_type": src.get("content_type"), "list_url": src.get("list_url")},
    }

    # 流程更新公告：保留并关联，不进推荐/趋势
    if FLOW_UPDATE.search(title) or UPDATE_KIND.search(title):
        it["is_update"] = True
        it["update_kind"] = "流程更新" if FLOW_UPDATE.search(title) else "公告更新"

    emp_title = R.employment_status(title=title, text=text, source_type=typ,
                                    official_position_table=(typ == "公务员" and "职位表" in text))
    if medical_hit:
        it["target_scope_status"] = "excluded"
        it["exclusion_reason"] = "医院/医疗机构招聘（整类排除）"
        it["medical_announcement"] = True
    it["employment_status"] = emp_title["status"]
    it["employment_evidence"] = emp_title["evidence"]

    official_table = bool(src.get("official_position_table")) or (typ == "公务员" and "职位表" in text)
    catalog = src.get("catalog_version") or "GD_CIVIL_2025"
    st = it["stats"]
    parsed_any = False

    for name, link in attachments(soup, url):
        ext = re.search(r"\.(xlsx?|zip|pdf|docx?|rar|7z)(\?|$)", link, re.I)
        if not ext:
            continue
        ext = ext.group(1).lower()
        p = os.path.join(CACHE, hashlib.md5(link.encode()).hexdigest() + "." + ext)
        # V2.3 P1-9：每个附件都留痕，不允许静默丢弃
        arec = {"name": name or link, "url": link, "ext": ext, "bytes": 0, "md5": "",
                "cached": False, "parse_status": "", "rows": 0, "pages": "", "reason": "",
                "needs_manual": True}
        it["attach_records"].append(arec)
        try:
            if cache_only and os.path.exists(p):
                st["attach_cache_hit"] += 1
                arec["cached"] = True
            else:
                content = get(link, True)
                if len(content) > MAX_ATTACH_BYTES:
                    raise ValueError("超过附件大小上限")
                open(p, "wb").write(content)
            arec["bytes"] = os.path.getsize(p)
            arec["md5"] = hashlib.md5(open(p, "rb").read()).hexdigest()
            recs, status, note = parse_attachment(p)
            arec["parse_status"] = status
            arec["reason"] = note[:200]
            arec["rows"] = len(recs)
            if ext == "pdf":
                mpg = re.search(r"(\d+)页", note)
                arec["pages"] = mpg.group(1) if mpg else ""
            arec["needs_manual"] = (status != "ok" or not recs)
            if status != "ok" or not recs:
                it["unparsed"].append({"name": name or link, "url": link, "reason": f"{status}:{note}"})
                st["attach_failed"] += 1
                continue
            parsed_any = True
            st["attach_ok"] += 1
            for rec in recs:
                unit, job, code = row_identity(rec)
                st["parsed_rows"] += 1
                # 公告级文本经隔离后才可参与岗位级范围判断
                scope = R.target_scope(unit=unit, job=job, title=title,
                                       text=R.global_conditions(text)[0])
                mj, has_col, mixed = R.major_text(rec)

                # 医院整份公告/医疗机构主体：整类排除，不进入任何推荐与趋势
                if it.get("medical_announcement") or scope["status"] == "excluded" and scope["level"] == "announcement":
                    st["medical"] += 1
                    it["excluded"].append({"unit": unit, "job": job, "code": code,
                                           "target_scope_status": "excluded",
                                           "exclusion_reason": scope["exclusion_reason"] or "医院/医疗机构招聘（整类排除）"})
                    continue
                if scope["status"] == "excluded" and scope["exclusion_reason"] == "教师/教学岗位（岗位排除）":
                    st["teacher"] += 1
                    it["excluded"].append({"unit": unit, "job": job, "code": code,
                                           "target_scope_status": "excluded",
                                           "exclusion_reason": scope["exclusion_reason"]})
                    continue

                # 公告全文交给规则层做适用范围隔离，禁止直接拼进岗位行
                d = R.judge_position(rec, title=title, announcement_text=text, src=src, profile=P,
                                     catalog=catalog, official_position_table=official_table,
                                     source_type=typ,
                                     location_mode=CFG.get("location_mode", "org_territory"))
                loc = d["location_evidence"]

                # ---- V2.3 独立统计：专业匹配/地点证据不受最终可报资格影响 ----
                lv = d["major_match_level"]
                st["major_" + lv] = st.get("major_" + lv, 0) + 1
                if lv in ("exact", "class", "upper", "any"):
                    st[lv] += 1
                key = "loc_" + loc["level"]
                if key in st:
                    st[key] += 1
                if d["gz_candidate"]:
                    st["gz_candidate"] += 1
                if loc["level"] == "L1":
                    st["gz"] += 1
                if d["employment_status"] in ("公务员", "事业编制已确认"):
                    st["emp_confirmed"] += 1
                if d["employment_status"] == "非正式编制":
                    st["nonformal"] += 1
                elif d["employment_status"] == "编制待核实":
                    st["bianzhi_pending"] += 1
                if re.search("环境|生态", mj + unit + job):
                    st["env"] += 1

                entry = {"unit": unit, "job": job, "code": code,
                         "num": pick(rec, r"(招考|招聘|招录|录用)?人数", "人数"),
                         "level": d["level"], "flags": d["flags"], "major": mj[:100],
                         "employment_status": d["employment_status"],
                         "work_location_status": d["work_location_status"],
                         "target_scope_status": d["target_scope_status"],
                         "exclusion_reason": d["exclusion_reason"],
                         "catalog": d["catalog"], "catalog_version": d["catalog_version"],
                         "matched_code": d["matched_code"], "fresh_status": d["fresh_status"],
                         "political_status": d["political_status"], "evidence": d["evidence"],
                         "sheet": rec.get("__sheet__", ""), "row": rec.get("__row__", ""),
                         # ---- V2.3 候选列表必备证据字段 ----
                         "attachment": name or link, "attach_url": link,
                         "location_evidence_level": loc["level"],
                         "location_evidence_text": loc["evidence_text"],
                         "location_evidence_url": loc["evidence_url"],
                         "location_evidence_source_type": loc["evidence_source_type"],
                         "location_clues": "；".join(loc["clues"]),
                         "missing_evidence": "；".join(loc["missing_evidence"]),
                         "location_review_status": loc["review_status"],
                         "location_review_note": loc["review_note"],
                         "major_match_level": d["major_match_level"],
                         "education_match_status": d["education_match_status"],
                         "degree_match_status": d["degree_match_status"],
                         "final_eligibility_status": d["final_eligibility_status"],
                         "list_detail": d["list_detail"], "gz_candidate": d["gz_candidate"],
                         "pending_reason": d["pending_reason"],
                         "other_hard_fail": "；".join(d.get("other_hard_fail", [])),
                         "condition_scope_note": d["condition_scope_note"]}
                if d["list"] == "main":
                    it["main"].append(entry)
                    st["final_main"] += 1
                elif d["list_detail"] == "广州候选待核实":
                    it["gz_candidates"].append(entry)
                elif d["list"] == "pending":
                    it["pending"].append(entry)
                else:
                    it["excluded"].append(entry)
        except Exception as e:
            arec["parse_status"] = "failed"
            arec["reason"] = repr(e)[:160]
            arec["needs_manual"] = True
            it["unparsed"].append({"name": f"解析失败:{name or link}", "url": link, "reason": repr(e)[:160]})
            st["attach_failed"] += 1
            print("附件解析失败", link, repr(e)[:120])

    if not parsed_any and not src.get("gz") and "广州" not in text:
        return None
    it["kind"] = "match" if it["main"] else ("silent" if parsed_any else "notice")
    it["parsed"] = parsed_any
    return it


# ---------------- 汇总视图 ----------------
def is_live(it):
    """V2.4 P0-1：只有明确'报名中'才算在报；截止日未识别不再默认按年份算在报。"""
    if it.get("cancelled"):
        return False
    return is_open(it.get("dates"), it.get("deadline"))


def build_view(items):
    # V2.4 T5：dedup_key 为复合键，不按标题去重（防止误删不同批次）。
    seen, its = set(), []
    for it in items.values():
        if it.get("skip"):
            continue
        k = dedup_key(it)
        if k not in seen:
            seen.add(k)
            its.append(it)
    jobs = []
    for it in its:
        if it.get("is_update") or it["kind"] != "match" or not is_live(it):
            continue
        for m in it.get("main", []):
            jobs.append({**m, "title": it["title"], "url": it["url"],
                         "deadline": it.get("deadline"), "source": it["source"],
                         "trusted": it["trusted"], "year": it.get("year"), "type": it.get("type")})
    jobs.sort(key=lambda j: ({"exact": 0, "class": 1, "upper": 2, "any": 3}.get(j["level"], 4),
                             j["deadline"] or "9999"))
    # V2.4 P0-2：全部年份进入主列表的岗位（不止在报名期），供岗位库与趋势使用
    main_all = [{**m, "title": it["title"], "url": it["url"], "year": it.get("year"),
                 "source": it.get("source"), "deadline": it.get("deadline")}
                for it in its if not it.get("is_update") and it["kind"] == "match"
                for m in it.get("main", [])]
    _k = {}
    for m in main_all:  # 同一公告多网址：按(年份, 岗位代码)去重
        _k.setdefault((m.get("year"), m.get("code") or (m.get("unit"), m.get("job"))), m)
    main_all = list(_k.values())
    pend = [{**m, "title": it["title"], "url": it["url"]} for it in its for m in it.get("pending", []) if m.get("unit")]  # 过滤空单位占位行
    excl = [{**m, "title": it["title"], "url": it["url"]} for it in its for m in it.get("excluded", [])]
    # V2.3 广州候选待核实列表：只收 L2/L3，绝不显示为已符合报考、不推送
    gz_cand = [{**m, "title": it["title"], "url": it["url"], "year": it.get("year"),
                "source": it.get("source"), "attachment": m.get("attachment", "")}
               for it in its for m in it.get("gz_candidates", [])]
    gz_cand.sort(key=lambda j: ({"L2": 0, "L3": 1}.get(j.get("location_evidence_level"), 2),
                                {"exact": 0, "class": 1, "upper": 2, "any": 3}.get(j.get("level"), 4)))
    agg = {}
    # V2.4 T5：只在趋势统计里按（标题去空白+年份）去重，另一来源记入 also_from；
    # dedup_key 本身保持复合键不变，避免误删不同批次。
    trend_seen = {}
    for it in its:
        if it.get("is_update") or it.get("medical_announcement"):
            continue
        tk = (re.sub(r"\s+", "", it.get("title", "") or ""), it.get("year") or 0)
        if tk in trend_seen:
            other = (it.get("source") or "").strip()
            if other and other not in trend_seen[tk].setdefault("also_from", []):
                trend_seen[tk]["also_from"].append(other)
            continue
        a = agg.setdefault((it.get("year") or 0, it.get("type", "其他")),
                           {"n": 0, "parsed": 0, "gz": 0, "gz_l3": 0, "env": 0, "fit": 0, "upper": 0,
                            "any": 0, "bianzhi": 0, "main": 0, "medical": 0, "teacher": 0,
                            "also_from": []})
        trend_seen[tk] = a
        s = it.get("stats", {})
        a["n"] += 1
        a["parsed"] += 1 if it.get("parsed") else 0
        # V2.4 P0-4：gz 改为 L1+L2（属地线索），L3 单列，不再恒为 0
        a["gz"] += s.get("loc_L1", 0) + s.get("loc_L2", 0)
        a["gz_l3"] += s.get("loc_L3", 0)
        for k_src, k_dst in [("env", "env"), ("upper", "upper"),
                             ("any", "any"), ("medical", "medical"), ("teacher", "teacher"),
                             ("bianzhi_pending", "bianzhi")]:
            a[k_dst] += s.get(k_src, 0)
        a["fit"] += s.get("exact", 0) + s.get("class", 0)
        a["main"] += len(it.get("main", []))
    trend = sorted(agg.items(), key=lambda kv: (-kv[0][0], kv[0][1]))
    return {"its": its, "jobs": jobs, "pending": pend, "excluded": excl,
            "gz_candidates": gz_cand, "trend": trend, "main_all": main_all}


# ---------------- 输出 ----------------
def esc(s):
    return H.escape(str(s))


def job_li(j, with_title=True):
    extra = "；".join(j.get("flags", []))
    dl = f'截止 {j["deadline"]}（{j.get("deadline_evidence", "自动提取，请核对")}）' if j.get("deadline") else "截止日未识别，请核对公告"
    src = "" if j.get("trusted", True) else "｜线索站，未回溯官方原文"
    cat = f'{j.get("catalog", "")} {j.get("catalog_version", "")}'
    code = f'｜匹配代码{j.get("matched_code")}' if j.get("matched_code") else ""
    return (f'<li>{esc(j["unit"])}｜{esc(j["job"])}｜代码{esc(j["code"])}｜{esc(j.get("num") or "?")}人'
            f'<br>{LABEL.get(j["level"], j["level"])}{code}｜{cat}｜{esc(j.get("employment_status", ""))}'
            f'<br>{dl}{src}{"<br>⚠" + esc(extra) if extra else ""}'
            f'<br><a href="{esc(j["url"])}">公告原文</a></li>')


def cand_li(j):
    """V2.3 广州候选待核实岗位条目：显著标注不代表工作地点在广州。"""
    lv = j.get("location_evidence_level", "")
    duty = j.get("condition_scope_note", "")
    return (f'<li><b>{esc(j["unit"])}｜{esc(j["job"])}｜代码{esc(j["code"])}</b>'
            f'<br>⚠ <b>地点待核实（{esc(lv)}），不代表工作地点在广州，不可直接据此报名。</b>'
            f'<br>专业要求：{esc(j.get("major", ""))}｜匹配：{LABEL.get(j.get("level"), j.get("level", ""))}'
            f'｜学历{esc(j.get("education_match_status", ""))}｜学位{esc(j.get("degree_match_status", ""))}'
            f'｜政治面貌{esc(j.get("political_status", ""))}｜应届{esc(j.get("fresh_status", ""))}'
            f'<br>现有地点线索：{esc(j.get("location_clues", "")) or "无"}'
            f'<br>证据类型：{esc(j.get("location_evidence_source_type", ""))}'
            f'｜证据等级：{esc(lv)}｜人工核实：{esc(j.get("location_review_status", "未核实"))}'
            f'<br>缺少证据：{esc(j.get("missing_evidence", "")) or "无"}'
            f'<br>附件：{esc(j.get("attachment", ""))}｜工作表{esc(j.get("sheet", ""))}｜行号{esc(j.get("row", ""))}'
            f'<br>待核实原因：{esc(j.get("pending_reason", ""))}'
            f'{("<br>条件适用范围：" + esc(duty)) if duty else ""}'
            f'<br><a href="{esc(j.get("location_evidence_url") or j["url"])}">官方原始来源</a>'
            f'｜<a href="{esc(j["url"])}">公告原文</a></li>')


CAND_COLS = [
    ("岗位代码", "code"), ("招录机关/用人单位", "unit"), ("岗位名称", "job"), ("招录人数", "num"),
    ("专业要求原文", "major"), ("专业匹配结果", "level"), ("专业匹配代码", "matched_code"),
    ("目录名称", "catalog"), ("目录版本", "catalog_version"),
    ("学历", "education_match_status"), ("学位", "degree_match_status"),
    ("政治面貌", "political_status"), ("应届身份", "fresh_status"), ("编制性质", "employment_status"),
    ("现有地点线索", "location_clues"), ("地点证据等级", "location_evidence_level"),
    ("地点证据原文", "location_evidence_text"), ("证据来源类型", "location_evidence_source_type"),
    ("缺少的具体证据", "missing_evidence"), ("官方原始职位表/来源链接", "location_evidence_url"),
    ("单位地址/组织架构网页链接", "org_page_url"),
    ("附件名", "attachment"), ("官方附件链接", "attach_url"), ("工作表名", "sheet"), ("行号", "row"),
    ("公告标题", "title"), ("公告链接", "url"), ("年份", "year"), ("来源", "source"),
    ("人工核实状态", "location_review_status"), ("人工核实备注", "location_review_note"),
    ("待核实原因", "pending_reason"), ("其他硬性条件不符", "other_hard_fail"),
    ("条件适用范围说明", "condition_scope_note"),
    ("最终可报资格", "final_eligibility_status"), ("其他提示", "flags"),
]


def export_candidates(gz_cand, path=None):
    """导出《广州候选待核实岗位》Excel，首行即显著警示，字段覆盖执行单 2.2 全部要求。"""
    path = path or os.path.join(DOCS, "广州候选待核实岗位.xlsx")
    rows = []
    for j in gz_cand:
        row = {}
        for label, key in CAND_COLS:
            v = j.get(key, "")
            if isinstance(v, (list, tuple)):
                v = "；".join(str(x) for x in v)
            row[label] = v
        row["警示"] = "地点待核实，不代表工作地点在广州，不可直接据此报名"
        row["单位地址/组织架构网页链接"] = j.get("org_page_url") or j.get("location_evidence_url") or "待补充单位官方地址/组织架构页"
        row["专业匹配结果"] = LABEL.get(j.get("level"), j.get("level", ""))
        rows.append(row)
    cols = ["警示"] + [c[0] for c in CAND_COLS]
    df = pd.DataFrame(rows, columns=cols)
    with pd.ExcelWriter(path, engine="openpyxl") as w:
        df.to_excel(w, sheet_name="广州候选待核实", index=False)
        ws = w.sheets["广州候选待核实"]
        ws.freeze_panes = "A2"
        widths = {"警示": 46, "招录机关/用人单位": 34, "岗位名称": 34, "专业要求原文": 46,
                  "现有地点线索": 48, "缺少的具体证据": 52, "公告标题": 42, "公告链接": 46,
                  "官方原始职位表/来源链接": 46, "附件名": 30, "其他提示": 44}
        for i, c in enumerate(cols, 1):
            ws.column_dimensions[ws.cell(row=1, column=i).column_letter].width = widths.get(c, 20)
    return path, len(df)


def export_outputs(view, health):
    """V2.4 P0-5：只负责 Excel 产出；HTML 汇总页改由 dashboard.render_dashboard 生成。"""
    jobs, its, trend = view["jobs"], view["its"], view["trend"]
    gz_cand = view.get("gz_candidates", [])
    try:
        with pd.ExcelWriter(os.path.join(DOCS, "岗位汇总.xlsx")) as w:
            pd.DataFrame([{"单位": j["unit"], "岗位": j["job"], "代码": j["code"], "人数": j["num"],
                           "专业匹配": LABEL.get(j["level"], ""), "目录": j.get("catalog", ""),
                           "目录版本": j.get("catalog_version", ""), "匹配代码": j.get("matched_code", ""),
                           "编制性质": j.get("employment_status", ""), "工作地点": j.get("work_location_status", ""),
                           "截止(带证据)": j.get("deadline"), "提示": "；".join(j.get("flags", [])),
                           "公告": j["title"], "链接": j["url"]} for j in jobs]).to_excel(w, sheet_name="正式编制可报", index=False)
            pd.DataFrame([{"年份": y or "未识别", "类别": t, **a} for (y, t), a in trend]).to_excel(w, sheet_name="样本趋势", index=False)
            pd.DataFrame([{"单位": e.get("unit", ""), "岗位": e.get("job", ""),
                           "排除原因": e.get("exclusion_reason", "")} for e in view["excluded"]]).to_excel(w, sheet_name="排除统计", index=False)
    except Exception as e:
        print("Excel 导出失败", e)
    # V2.3：独立导出广州候选待核实岗位 Excel（完整清单，不受网页展示条数限制）
    try:
        p, n = export_candidates(gz_cand)
        print("广州候选待核实岗位 Excel：", p, n, "条")
    except Exception as e:
        print("候选岗位 Excel 导出失败", repr(e)[:160])


PROFILE_CHIPS = CFG.get("profile_chips") or ["女", "本科·学士", "2022届(往届)", "群众", "环境工程", "2年+工作经验"]


def render_outputs(view, health):
    """V2.4 P0-5：新汇总页 + Excel 产出统一入口（候选明细不再逐条写进网页）。"""
    render_dashboard(view, health, os.path.join(DOCS, "index.html"), profile_chips=PROFILE_CHIPS)
    export_outputs(view, health)


# ---------------- P1-6 推送 ----------------
def push(title, content, *, allow_send=True):
    """HTTPS + 业务码校验；只有确认成功才返回 True。"""
    if not allow_send:
        return False
    tok = os.environ.get("PUSHPLUS_TOKEN") or os.environ.get("WECOM_WEBHOOK") or ""
    # 密钥只从环境变量读取，禁止写死在 config.yaml
    if not tok:
        print("未配置推送密钥（PUSHPLUS_TOKEN / WECOM_WEBHOOK），跳过推送：", title)
        return False
    try:
        if tok.startswith("https://qyapi.weixin.qq.com"):
            r = requests.post(tok, json={"msgtype": "text", "text": {"content": f"{title}\n{re.sub('<[^>]+>', '', content)[:1500]}"}}, timeout=20)
            ok = r.status_code == 200 and '"errcode":0' in r.text.replace(" ", "")
        else:
            r = requests.post("https://www.pushplus.plus/send",
                              json={"token": tok, "title": title, "content": content[:18000], "template": "html"}, timeout=20)
            ok = r.status_code == 200 and ('"code":200' in r.text.replace(" ", "") or '"success":true' in r.text.replace(" ", "").lower())
        print("推送:", r.status_code, r.text[:160], "成功" if ok else "失败")
        return bool(ok)
    except Exception as e:
        print("推送异常", repr(e)[:160])
        return False


def load_sources():
    p = os.path.join(ROOT, "sources.yaml")
    S = yaml.safe_load(open(p, encoding="utf-8")) if os.path.exists(p) else {}
    return (S.get("sources") or []), (S.get("articles") or []), (S.get("catalogs") or {})


# ---------------- V2.3 公告重处理 / 全量重建 ----------------
# 状态字段：重建时一律从旧记录继承，绝不因"代码修好"而丢失推送历史和人工确认。
KEEP_ON_REBUILD = (
    "pushed", "reminded", "cancelled", "cancelled_reason", "linked", "link_note",
    "is_update", "update_kind", "manual_location_evidence", "manual_location_confirmed",
    "location_review_log", "review_history", "reprocess_note",
)
SNAP_STAT_KEYS = ("major_exact", "major_class", "major_upper", "major_any", "major_none",
                  "major_pending", "loc_L1", "loc_L2", "loc_L3", "loc_L0", "loc_OUT",
                  "gz_candidate", "emp_confirmed", "final_main", "attach_cache_hit")


def needs_reprocess(it):
    """V2.3：URL 已在 state 不再等于永久跳过；代码版本变化时按最新规则重新判定。"""
    if it.get("skip"):
        return False
    return it.get("code_ver") != CODE_VER


def merge_item(old, new):
    """用最新解析结果替换判定字段，历史状态字段逐项继承。"""
    merged = dict(new)
    for k in KEEP_ON_REBUILD:
        if k in old:
            merged[k] = old[k]
    merged["first_seen"] = old.get("first_seen") or new.get("first_seen")
    merged["checked"] = str(TODAY)
    merged["reprocessed_at"] = str(dt.datetime.now())
    merged["reprocess_from_ver"] = old.get("code_ver") or "V2.2及更早（无版本标记）"
    return merged


def apply_manual_confirmations(old, new):
    """人工核验过的地点证据属于 L1，重建不得清空；按岗位代码回放到新记录。

    只有存在"已人工确认"且保存了官方证据的条目才会被升级为主列表，
    这不是放宽地点证据要求，而是执行单第三节规定的人工核验升级路径。
    """
    conf = {}
    for key in ("main", "gz_candidates", "pending", "excluded"):
        for e in (old.get(key) or []):
            st = str(e.get("location_review_status", ""))
            if e.get("manual_location_confirmed") or st in ("已人工确认", "已确认在广州", "confirmed"):
                k = e.get("code") or (e.get("unit", ""), e.get("job", ""))
                conf[k] = e
    if not conf:
        return []
    promote, moved = [], []
    for key in ("main", "gz_candidates", "pending", "excluded"):
        kept = []
        for e in (new.get(key) or []):
            k = e.get("code") or (e.get("unit", ""), e.get("job", ""))
            c = conf.get(k)
            if not c:
                kept.append(e)
                continue
            e.update({
                "location_evidence_level": "L1",
                "work_location_status": "广州（L1 人工确认）",
                "location_review_status": c.get("location_review_status") or "已人工确认",
                "location_review_note": c.get("location_review_note", ""),
                "location_evidence_url": c.get("location_evidence_url") or c.get("org_page_url", ""),
                "location_evidence_text": c.get("location_evidence_text", ""),
                "location_evidence_source_type": "人工核验（官方证据）",
                "manual_location_confirmed": True,
                "location_review_log": c.get("location_review_log", []),
                "gz_candidate": False,
                "final_eligibility_status": "人工确认工作地点后可报（其余硬性条件已通过）",
            })
            hard_ok = (not e.get("other_hard_fail")
                       and e.get("target_scope_status") != "excluded"
                       and e.get("employment_status") in ("公务员", "事业编制已确认")
                       and "不符" not in str(c.get("final_eligibility_status", "")))
            if hard_ok and key != "main":
                promote.append(e)
                moved.append(str(k))
            else:
                kept.append(e)
        new[key] = kept
    if promote:
        new["main"].extend(promote)
        st = new.setdefault("stats", {})
        st["final_main"] = len(new["main"])
        st["gz"] = st.get("gz", 0) + len(promote)
    return moved


def source_for(u, it, sources, articles, catalog_default):
    """按公告记录复原来源元数据，保证重建与首次采集使用同一套目录/信任规则。"""
    name = it.get("source", "")
    base = None
    for s in list(sources) + list(articles):
        if s.get("name") == name:
            base = dict(s)
            break
    if base is None:
        meta = it.get("source_meta") or {}
        base = {"name": name, "level": meta.get("level"), "region": meta.get("region"),
                "type": it.get("type"), "trusted": it.get("trusted", True),
                "content_type": meta.get("content_type"), "official": True}
    base.setdefault("catalog_version", catalog_default)
    base.setdefault("trusted", True)
    # gz 是来源地域标记，绝不用于工作地点推断
    base.pop("assume_gz_if_missing", None)
    return base


def item_snapshot(it):
    s = it.get("stats") or {}
    return {"title": it.get("title", ""),
            "main": len(it.get("main") or []), "gz_candidates": len(it.get("gz_candidates") or []),
            "pending": len(it.get("pending") or []), "excluded": len(it.get("excluded") or []),
            "parsed": bool(it.get("parsed")), "code_ver": it.get("code_ver", ""),
            "pushed": bool(it.get("pushed")), "reminded": len(it.get("reminded") or []),
            "cancelled": bool(it.get("cancelled")),
            "stats": {k: s.get(k, 0) for k in SNAP_STAT_KEYS}}


def write_rebuild_diff(mode, records, before_sum, after_sum, cache_hits):
    """输出重建前后差异报告（JSON + Markdown），执行单第五节要求。"""
    ok = sum(1 for r in records if r["status"] == "已重建")
    failed = sum(1 for r in records if r["status"] == "重新处理失败")
    kept = sum(1 for r in records if r["status"] == "保留原记录")
    # V2.4 P0-1 验收：统计识别出报名截止的公告数 / 全部公告数，及报名状态分布
    try:
        st_now = json.load(open(STATE_F, encoding="utf-8"))
        its_now = [i for i in st_now["items"].values() if not i.get("skip")]
        dl_n = sum(1 for i in its_now if i.get("deadline"))
        stc = dict(Counter(signup_status(i.get("dates"), i.get("deadline"))[0] for i in its_now))
    except Exception:
        its_now, dl_n, stc = [], 0, {}
    data = {"mode": mode, "generated_at": dt.datetime.now().isoformat(timespec="seconds"),
            "targets": len(records), "rebuilt": ok, "failed": failed, "kept_old": kept,
            "attach_cache_hits": cache_hits, "before": before_sum, "after": after_sum,
            "push_sent": 0, "records": records,
            "signup_deadline_recognized": dl_n, "announcement_count": len(its_now),
            "signup_status_distribution": stc}
    json.dump(data, open(os.path.join(REPORT_DIR, "重建差异报告.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)
    md = ["# 重建差异报告（V2.4）", "",
          f"- 模式：`--{ 'reprocess-pending' if mode == 'pending' else 'rebuild' }`",
          f"- 时间：{data['generated_at']}",
          f"- 目标公告 {len(records)} 条｜已重建 {ok}｜重建失败 {failed}｜保留原记录 {kept}",
          f"- 附件/页面缓存命中 {cache_hits} 次（未重复下载未变化的附件）",
          "- **本次发送推送 0 条**；`pushed`、`reminded`、取消状态、更新关联、人工地点确认全部继承保留。", "",
          f"- **V2.4 P0-1 验收**：识别出报名截止的公告 {dl_n}/{len(its_now)} 条；"
          f"报名状态分布：{('、'.join(f'{k} {v}' for k, v in stc.items()) or '无')}。", "",
          "## 一、重建前后总量对比", "",
          "| 指标 | 重建前 | 重建后 | 变化 |", "|---|---:|---:|---:|"]
    for k, label in (("main", "正式可报主列表"), ("gz_candidates", "广州候选待核实"),
                     ("pending", "其他待核实"), ("excluded", "排除"), ("major_exact", "专业精确匹配"),
                     ("major_class", "专业类匹配"), ("major_any", "专业不限"),
                     ("loc_L1", "地点L1"), ("loc_L2", "地点L2"), ("loc_L3", "地点L3"),
                     ("loc_L0", "地点L0"), ("loc_OUT", "明确外地"), ("emp_confirmed", "编制已确认")):
        b, a = before_sum.get(k, 0), after_sum.get(k, 0)
        md.append(f"| {label} | {b} | {a} | {a - b:+d} |")
    changed = [r for r in records if r["status"] == "已重建" and r["before"] != r["after"]]
    md += ["", f"## 二、逐条差异（有变化的 {len(changed)} 条，最多展示 100 条）", "",
           "| 公告 | 主列表(前→后) | 候选(前→后) | 待核实(前→后) | 排除(前→后) | 推送状态保留 | 人工确认回放 |",
           "|---|---|---|---|---|---|---|"]
    for r in changed[:100]:
        b, a = r["before"], r["after"]
        md.append(f"| {str(r['title'])[:40]} | {b['main']}→{a['main']} | {b['gz_candidates']}→{a['gz_candidates']} | "
                  f"{b['pending']}→{a['pending']} | {b['excluded']}→{a['excluded']} | "
                  f"{'是' if r.get('push_preserved') else '否'} | {r.get('manual_confirmations_replayed', 0)} |")
    if failed:
        md += ["", "## 三、重建失败明细", ""]
        for r in records:
            if r["status"] == "重新处理失败":
                md.append(f"- {r['title']}：{r.get('reason','')}（{r['url']}）")
    md += ["", "## 四、口径说明", "",
          "- 重处理使用本地页面与附件缓存（按 URL/文件哈希），不重复下载未变化附件；",
          "- 所有岗位判定按最新 `rules.py` / `sources.yaml` / `config.yaml` 重新生成；",
          "- 人工确认的地点证据按岗位代码回放，升级为 L1 后仍需其它硬性条件全部通过才进主列表；",
          "- 若最新规则下不再解析出目标岗位，保留原记录并标注待人工复核，不静默删除历史。", ""]
    open(os.path.join(REPORT_DIR, "重建差异报告.md"), "w", encoding="utf-8").write("\n".join(md))
    return data


def run_rebuild(state, mode, sources, articles, catalog_default):
    """--reprocess-pending / --rebuild：不发送任何推送，不丢失历史状态。"""
    items = state["items"]
    if mode == "pending":
        # 所有"待核实/版本过期"的公告：pending、广州候选待核实、旧版本记录
        targets = [u for u, it in items.items()
                   if (not it.get("skip")) and (
                       it.get("pending") or it.get("gz_candidates") or needs_reprocess(it))]
    else:
        targets = [u for u in items if not items[u].get("skip_reason")]  # V2.5：已剔除的省外/非编制公告不再复活
    before = {u: item_snapshot(items[u]) for u in targets}

    def total(snaps):
        out = {k: sum(s[k] for s in snaps) for k in ("main", "gz_candidates", "pending", "excluded")}
        for k in SNAP_STAT_KEYS:
            out[k] = sum(s["stats"].get(k, 0) for s in snaps)
        return out

    before_sum = total(list(before.values()))
    records, cache_hits = [], 0
    for u in targets:
        old = items[u]
        src = source_for(u, old, sources, articles, catalog_default)
        try:
            new = process(u, old.get("title", ""), src, cache_only=True)
        except Exception as e:
            records.append({"url": u, "title": old.get("title", ""), "status": "重新处理失败",
                            "reason": repr(e)[:200], "before": before[u], "after": before[u]})
            print("重处理失败", u, repr(e)[:120])
            continue
        if not new:
            old["reprocess_note"] = "最新规则下未解析出目标岗位，保留原记录待人工复核"
            old["reprocessed_at"] = str(dt.datetime.now())
            records.append({"url": u, "title": old.get("title", ""), "status": "保留原记录",
                            "reason": old["reprocess_note"], "before": before[u], "after": before[u]})
            continue
        merged = merge_item(old, new)
        moved = apply_manual_confirmations(old, merged)
        items[u] = merged
        hits = (merged.get("stats") or {}).get("attach_cache_hit", 0)
        cache_hits += hits
        records.append({"url": u, "title": merged.get("title", ""), "status": "已重建",
                        "before": before[u], "after": item_snapshot(merged),
                        "push_preserved": bool(merged.get("pushed")) == bool(old.get("pushed")),
                        "reminded_preserved": len(merged.get("reminded") or []) == len(old.get("reminded") or []),
                        "manual_confirmations_replayed": len(moved), "attach_cache_hit": hits})

    after_sum = total([item_snapshot(items[u]) for u in targets])
    state["last_rebuild"] = {"mode": mode, "at": dt.datetime.now().isoformat(timespec="seconds"),
                             "targets": len(targets), "code_ver": CODE_VER, "push_sent": 0}
    # 重建后刷新网页与 Excel，但不走推送分支（本函数不调用 push）
    view = build_view(items)
    render_outputs(view, state.get("health", {}))
    json.dump(state, open(STATE_F, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    write_rebuild_diff(mode, records, before_sum, after_sum, cache_hits)
    print(f"{mode}：目标{len(targets)}条，已重建{sum(1 for r in records if r['status']=='已重建')}条，"
          f"失败{sum(1 for r in records if r['status']=='重新处理失败')}条，缓存命中{cache_hits}次，"
          f"本次推送 0 条；主列表{len(view['jobs'])}个，广州候选{len(view.get('gz_candidates', []))}个")
    return 0


# ---------------- 主流程 ----------------
def main():
    if "--check-push" in sys.argv:
        has = bool(os.environ.get("PUSHPLUS_TOKEN") or os.environ.get("WECOM_WEBHOOK"))
        print("推送配置检查：", "已配置密钥（本地检查，未发送任何消息）" if has else "未配置密钥")
        print("通道：企业微信机器人Webhook（WECOM_WEBHOOK）优先，PushPlus 为可选通道")
        return 0

    allow_send = "--baseline" not in sys.argv
    if "--test" in sys.argv:
        if not allow_send:
            print("--test 与 --baseline 同时出现：不发送任何消息")
            return 0
        ok = push("广州招考监测：测试", "<p>推送通道正常。</p>", allow_send=True)
        print("--test 结果：", "成功" if ok else "未发送或失败")
        return 0 if ok else 1

    state = json.load(open(STATE_F, encoding="utf-8")) if os.path.exists(STATE_F) else {}
    if state.get("ver") != STATE_VER:
        state = {"ver": STATE_VER, "items": {}, "health": {}, "push_queue": []}
    items, health = state["items"], state["health"]
    queue = state.setdefault("push_queue", [])
    sources, articles, catalogs = load_sources()
    for u, it in list(items.items()):  # V2.5：清掉历史状态里的省外/非编制公告，不再计入基数
        why = None if it.get("skip") else out_of_scope(it.get("title"), it.get("trusted", True))
        if why:
            items[u] = {"skip": True, "skip_reason": why, "title": it.get("title", "")}
    catalog_default = (catalogs or {}).get("default", "GD_CIVIL_2025")
    # V2.4 T4：清理 sources.yaml 中已删除来源的 health 残留，避免来源状态页分母虚高
    _cur = {s["name"] for s in sources}
    for _n in list(health.keys()):
        if _n not in _cur:
            health.pop(_n, None)

    # V2.3 第五节：历史公告重处理 / 全量重建（零发送，单独分支）
    if "--rebuild" in sys.argv or "--reprocess-pending" in sys.argv:
        mode = "rebuild" if "--rebuild" in sys.argv else "pending"
        return run_rebuild(state, mode, sources, articles, catalog_default)

    for src in sources:
        h = health.setdefault(src["name"], {"fails": 0, "zero": 0, "last_success": "", "content_type": src.get("content_type", ""),
                                            "http": "", "page_title": "", "list_count": 0, "attach_count": 0, "parsed_count": 0, "error": ""})
        try:
            raw = get(src["url"])
            if src.get("content_type") == "api_json":
                # V2.4 T4-(a)：JS 渲染栏目走官方 JSON 接口取列表
                links = api_json_links(raw, src["url"])[:CFG.get("max_links_per_source", 30)]
                try:
                    _d = json.loads(raw)
                    _pt = ((_d.get("category") or {}).get("name") or "") if isinstance(_d, dict) else ""
                except Exception:
                    _pt = ""
            else:
                links = list_links(raw, src["url"])[:CFG.get("max_links_per_source", 30)]
                soup = BeautifulSoup(raw, "html.parser")
                _pt = soup.title.get_text(strip=True)[:60] if soup and soup.title else ""
            h.update(fails=0, zero=(0 if links else h["zero"] + 1), http="200",
                     page_title=_pt[:60], list_count=len(links),
                     content_type=src.get("content_type", h.get("content_type", "")),
                     last_success=str(dt.datetime.now()), error="")
        except Exception as e:
            h["fails"] += 1
            h["error"] = repr(e)[:160]
            print("来源抓取失败", src["name"], h["error"])
            continue
        for t, u in links:
            if out_of_scope(t, src.get("trusted", True)):
                continue
            # V2.3：URL 已存在不再永久跳过；代码版本变化时按最新规则重新判定
            if u in items and not needs_reprocess(items[u]):
                continue
            old = items.get(u)
            try:
                it = process(u, t, src)
            except Exception as e:
                print("文章处理失败（下次重试）", u, repr(e)[:140])
                continue
            if not it:
                items[u] = {"skip": True}
                continue
            if it.get("is_update") and not (old and old.get("linked")):
                ok, note = link_update(items, {"title": t, "url": u, "text": ""})
                it["link_note"] = note
                it["linked"] = ok
            items[u] = merge_item(old, it) if old and not old.get("skip") else it
            h["attach_count"] += len(it.get("unparsed", [])) + it["stats"]["attach_ok"]
            h["parsed_count"] += it["stats"]["attach_ok"]

    for a in articles:  # 历史来源：detail 直接处理；archive_list 抽详情页
        u = norm_url(a["url"])
        mode = a.get("mode", "detail")
        src = {"name": a.get("name", "历史公告"), "type": a.get("type"), "trusted": True,
               "level": a.get("unit_level"), "region": a.get("region"), "official": a.get("official", True),
               "catalog_version": a.get("catalog_version") or catalog_default,
               "content_type": "html_detail" if mode == "detail" else "paged_html"}
        targets = []
        if mode == "archive_list":
            try:
                targets = list_links(get(u), u)[:CFG.get("max_links_per_source", 30)]
            except Exception as e:
                print("历史列表页抓取失败", u, repr(e)[:120])
        else:
            targets = [(a.get("title", ""), u)]
        for t, d in targets:
            if d in items and not needs_reprocess(items[d]):
                continue
            old = items.get(d)
            try:
                it = process(d, t, src)
                if it:
                    items[d] = merge_item(old, it) if old and not old.get("skip") else it
                else:
                    items[d] = {"skip": True}
            except Exception as e:
                print("历史公告处理失败", d, repr(e)[:140])

    view = build_view(items)
    push_pool = push_candidates(view)
    print(f"推送池：对口岗位 {len(push_pool)} 个；专业不限 {len(view['jobs']) - len(push_pool)} 个仅页面展示，不推送")
    by_url = {u: it for u, it in items.items() if not it.get("skip")}
    new_jobs = [j for j in push_pool if not by_url.get(j["url"], {}).get("pushed")]
    rem = []
    if CFG.get("push", {}).get("deadline_reminders", True):
        for j in push_pool:
            if not j.get("deadline") or j in new_jobs:
                continue
            delta = (dt.date.fromisoformat(j["deadline"]) - TODAY).days
            it = by_url.get(j["url"])
            if it and delta in (3, 1, 0) and delta not in it.setdefault("reminded", []):
                rem.append((delta, j))

    if not allow_send:
        for j in new_jobs:
            by_url[j["url"]]["pushed"] = True
        # V2.3 第五节：仅对当时真正符合主列表的岗位建立基线，pending/候选岗位不得当成已推送
        print(f"baseline：已对 {len(new_jobs)} 个主列表岗位建立基线状态；"
              f"本次不发送任何消息（含来源异常提醒），待核实/候选岗位未标记为已推送。")
    else:
        cap = CFG.get("push", {}).get("max_jobs_per_push", 20)
        body = ""
        if new_jobs:
            body += "<h3>🆕 新发现的正式编制可报岗位</h3><ul>" + "".join(job_li(j) for j in new_jobs[:cap]) + "</ul>"
        if rem:
            body += "<h3>⏰ 报名即将截止</h3><ul>" + "".join(f'<li>还剩{n}天</li>{job_li(j)}' for n, j in rem[:10]) + "</ul>"
        if CFG.get("push", {}).get("page_url"):
            body += f'<p><a href="{esc(CFG["push"]["page_url"])}">查看完整汇总页</a></p>'
        if new_jobs or rem:
            ok = push(f"广州招考：新增{len(new_jobs)}个可报岗位" + (f"，{len(rem)}个临近截止" if rem else ""), body, allow_send=True)
            if ok:
                for j in new_jobs[:cap]:
                    by_url[j["url"]]["pushed"] = True
                for n, j in rem[:10]:
                    by_url[j["url"]]["reminded"].append(n)
            else:
                queue.append({"title": "待重推岗位", "count": len(new_jobs), "date": str(dt.datetime.now())})
                print("推送未成功，已写入待重试队列，岗位未标记已推送")
        # 来源异常提醒：baseline 下不发送
        if CFG.get("push", {}).get("health_alerts", False):
            bad = [f"{n}：连续失败{v.get('fails', 0)}次/无内容{v.get('zero', 0)}次"
                   for n, v in health.items() if v.get("fails", 0) >= 3 or v.get("zero", 0) >= 6]
            if bad and state.get("health_warned") != str(TODAY):
                if push("广州招考：来源异常", "<ul>" + "".join(f"<li>{esc(b)}</li>" for b in bad) + "</ul>", allow_send=True):
                    state["health_warned"] = str(TODAY)

    render_outputs(view, health)
    json.dump(state, open(STATE_F, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(f"完成：公告{len(items)}条，主列表{len(view['jobs'])}个，"
          f"广州候选待核实{len(view.get('gz_candidates', []))}个，"
          f"其他待核实{len(view['pending'])}个，排除{len(view['excluded'])}个")
    return 0


if __name__ == "__main__":
    sys.exit(main())
