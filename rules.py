#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""V2.2 规则模块：纯逻辑、无网络依赖，供 main.py 与 tests/ 共同调用。

依据《WorkBuddy执行单 V2.2（最终版）》实现：
  P0-1 正式编制性质硬过滤
  P0-2 专业目录版本+代码体系隔离
  P0-3 毕业年份/应届身份
  P0-4 广州按实际工作地点
  P0-5 医院/教师岗位排除（医院整类、教师岗位级、学校非教师岗保留）
  P0-6 个人档案已确认/待确认字段隔离
所有判断均返回可追溯的状态与证据原文，不把"待核实"写成"符合"。
"""
import re
import datetime as _dt

# ---------------------------------------------------------------- 目录版本
CATALOGS = {
    "GD_CIVIL_2025": {
        "name": "广东省2025年考试录用公务员专业参考目录",
        "version": "2025",
        "authority": "广东省公务员主管部门",
        "class_code": "B0826",
        "class_name": "环境科学与工程类",
        "exact_code": "B082602",
        "exact_name": "环境工程",
        "url": "https://www.gdhf.gov.cn/attachment/0/73/73127/1161654.pdf",
        "note": "B0826/B082602 只在本目录语境下成立",
    },
    "MOE_2025": {
        "name": "教育部《普通高等学校本科专业目录（2025年）》",
        "version": "2025",
        "authority": "教育部",
        "class_code": "0825",
        "class_name": "环境科学与工程类",
        "exact_code": "082502",
        "exact_name": "环境工程",
        "url": "https://www.moe.gov.cn/srcsite/A08/moe_1034/s4930/202504/W020250422312780837078.pdf",
        "note": "本目录中 0826 是生物医学工程类、082602T 是假肢矫形工程，均非环境工程",
    },
}
CATALOG_ALIAS = {
    "广东省考": "GD_CIVIL_2025", "粤考": "GD_CIVIL_2025", "广东公务员": "GD_CIVIL_2025",
    "教育部": "MOE_2025", "本科目录": "MOE_2025",
}

# 上级范围：单独标记，不与专业类精确匹配混算
UPPER_SCOPE = re.compile(r"工学门类|工学类|^工学$|学科门类|门类不限|工学[（(](?:B08|08)[）)]|(?<![0-9A-Za-z])B08(?!\d)")
# 明显属于别的学科（防止宽泛词误判）
NON_ENV_TRAP = re.compile(r"生物医学工程类|假肢矫形工程|082602T")

DISTRICTS = ["越秀", "海珠", "荔湾", "天河", "白云", "黄埔", "花都", "番禺", "南沙", "从化", "增城"]
OTHER_CITIES = ["佛山", "东莞", "深圳", "珠海", "中山", "惠州", "肇庆", "江门", "清远", "韶关", "汕头", "湛江", "茂名", "梅州", "汕尾", "河源", "阳江", "潮州", "揭阳", "云浮", "北京", "上海", "省外"]

# 医疗机构主体关键词（按"招聘主体"判断，不按合作/共建关系）
# V2.3 P1：疾控中心/血站/急救中心不等同医院，不再自动按医疗机构整类排除；
# 医院、妇幼保健院、社区卫生服务中心、卫生院、诊所等实际医疗机构仍整类排除。
MEDICAL_UNIT = re.compile(
    r"医院|附属医院|专科医院|妇幼保健院|社区卫生服务中心|卫生院|医疗卫生机构|医疗机构|"
    r"门诊部|诊所")
# 疾控/公共卫生/检测技术机构：仅提示需确认，不自动排除（V2.3 P1）
PUBLIC_HEALTH_UNIT = re.compile(r"疾病预防控制中心|疾控中心|血站|急救中心|妇幼保健计划生育服务中心|"
                                r"公共卫生|卫生监督|职业病防治|健康教育所|计划生育服务中心")
# 教师/教学岗位关键词（岗位级判断）
# V2.3 P1：辅导员、教研不自动等同教师岗位；优先按岗位职责中的明确教学职责判断。
TEACHING_JOB = re.compile(
    r"教师|专任教师|讲师|助教|教授|副教授|教学岗|教学工作|学科教师|幼儿教师|"
    r"任教|授课|实验教师|实训教师|指导教师|教员|教研室主任|教务")
# 仅提示需按岗位职责确认，不自动按教师排除（V2.3 P1）
TEACHING_DUTY_HINT = re.compile(r"辅导员|教研|班主任|导师")
# 学校主体（仅用于提示"需确认实际职责"，绝不据此自动排除）
SCHOOL_UNIT = re.compile(r"大学|学院|学校|中小学|幼儿园|中职|技工学校|职业技术学院|党校|行政学院")

# ---- V2.3 工作地点证据等级 ----
# 明确"工作地点"类字段（考区/笔试地点/报名地区绝不列入）
LOC_KEYS = ("工作地点", "工作地", "岗位所在地", "服务区域", "派驻地点", "办公地点", "实际工作地")
EXAM_AREA_KEYS = ("考区", "笔试地点", "面试地点", "报名地区", "报名地点", "考试地点")
# 招录机关名称明确指向广州市/广州某区（L2 官方交叉证据）
GZ_ORG_NAME = re.compile(r"^广州市|中共广州市|广州市(?:越秀|海珠|荔湾|天河|白云|黄埔|花都|番禺|南沙|从化|增城)区|"
                         r"广州(?:市)?(?:越秀|海珠|荔湾|天河|白云|黄埔|花都|番禺|南沙|从化|增城)区")
# V2.4 overlay：location_mode 全局开关（默认 org_territory）。
# main.py 启动时用 config.yaml 的 location_mode 覆盖；测试可直接设置 R.LOCATION_MODE。
# 函数级 location_mode 参数优先于该全局值（保留本地参数化实现）。
LOCATION_MODE = "org_territory"
# 省直/中央驻穗单位层级线索（L3，不自动认定广州）
PROVINCIAL_ORG = re.compile(r"^广东省|^中共广东省委|^中国人民政治协商会议广东省|^广东省人民政府|"
                            r"省级机关|省直属|省直")
CENTRAL_GZ_ORG = re.compile(r"海关|海事局|税务局|调查总队|统计局调查队|民用航空|铁路|邮政管理局|"
                            r"中国科学院|中国环境科学|中央驻穗|广州海关|广东海事")
# 招录机关名称明确指向外地市（省考职位表机关即用人单位，可作为明确外地线索）
OTHER_CITY_ORG = re.compile(
    r"^(?:" + "|".join(OTHER_CITIES) + r")(?:市|县|区|地区|自治州)|"
    r"^中共(?:" + "|".join(OTHER_CITIES) + r")(?:市|县|区)")
GZ_PLACE = re.compile(r"广州|越秀|海珠|荔湾|天河|白云|黄埔|花都|番禺|南沙|从化|增城")
# 公告级"适用于所有岗位"的明确声明（V2.3 P0-4 条件污染隔离）
GLOBAL_DECL = re.compile(
    r"适用于本公告(?:所有|全部)|本(?:次|公告)(?:招聘|招录)?(?:所有|全部|各|全体)(?:岗位|职位|报考人员|考生)"
    r"(?:统一|均|一律|都|须|应|均须|均需|统一执行)|(?:所有|全部|各|全体)(?:岗位|职位)(?:统一|均|一律|都)"
    r"|全体(?:考生|报考人员)(?:统一|均|须|应)")

# 岗位级明确工作地点/派驻广州的措辞（可构成 L1，需显式地点词）
EXPLICIT_GZ_WORK = re.compile(
    r"(?:工作地点|岗位所在地|办公地点|实际工作地|派驻地点|驻)[：:\s]*"
    r"([^，。；、\s]{0,12}(?:广州|越秀|海珠|荔湾|天河|白云|黄埔|花都|番禺|南沙|从化|增城)[^，。；、\s]{0,12})")

NON_FORMAL = re.compile(r"编外|聘用制|合同制|临聘|临时聘用|劳务派遣|政府购买服务|购买服务|政府聘员|政府雇员|聘员|雇员|企业用工|辅助人员|辅警|项目聘用")
FORMAL_BIANZHI = re.compile(r"纳入事业单位编制管理|使用事业编制|事业编制人员|事业单位编制内|列入事业编制|事业编制|编制内|纳入编制管理|聘用为事业单位编制人员|正式事业编制|事业单位编制(?!外)")
BIANZHI_NEG = re.compile(r"(?:不纳入|不属于|不占用?|非)[^，。；]{0,6}编制")
# 工种类词只在“没有岗位等级”时、且只看标题/单位/岗位名称（不看岗位职责），避免“市容环境卫生监测”类岗位被误杀
MANUAL_WORDS = re.compile(r"协管|环卫|保洁|保安|司机")
BIANZHI_VAGUE = re.compile(r"事业单位工作人员|公开招聘工作人员|事业单位公开招聘")

GRAD_ENTRY = re.compile(r"[^，,；;、\s]*[（(]\s*A\d{4,6}\s*[）)]")
GRAD_WORD = re.compile(r"硕士|研究生|博士")


def norm(x):
    s = "" if x is None else str(x)
    return "" if s == "nan" else re.sub(r"\s+", "", s)


def g(r, *keys):
    """按 keys 优先顺序，返回第一个表头含该关键字的单元格。"""
    r = r or {}
    for k in keys:
        for h, v in r.items():
            if k in h:
                return norm(v)
    return ""


def pick(r, pat, *fallback):
    for h, v in (r or {}).items():
        if re.fullmatch(pat, h):
            return norm(v)
    return g(r, *fallback)


def evidence_snip(text, pat, width=60):
    m = re.search(pat, text or "")
    if not m:
        return ""
    return (text[max(0, m.start() - 12): m.end() + width]).strip()


def resolve_catalog(hint=None):
    if not hint:
        return "GD_CIVIL_2025"
    if hint in CATALOGS:
        return hint
    return CATALOG_ALIAS.get(hint, "GD_CIVIL_2025")


# ---------------------------------------------------------------- P0-2 专业目录
def strip_graduate(text):
    """去掉含研究生 A 类代码的条目，避免'环境工程硕士(A084201)'误命中本科规则。"""
    return GRAD_ENTRY.sub("", text or "")


def match_major(text, catalog="GD_CIVIL_2025", major_column=True):
    """按指定目录版本匹配专业要求。

    返回 dict：level(exact/class/upper/none/pending)、catalog、version、
    code、matched_name、evidence、note。
    严禁把裸 0826 / 082602 无条件视为环境工程；目录不同代码体系不混用。
    """
    c = CATALOGS[resolve_catalog(catalog)]
    raw = norm(text)
    cleaned = strip_graduate(raw)
    out = {"level": "none", "catalog": c["name"], "version": c["version"],
           "code": "", "matched_name": "", "evidence": raw[:200], "note": "",
           "catalog_id": resolve_catalog(catalog)}

    # 研究生专业字段 / 混合字段：本科不得据此命中
    if not major_column and GRAD_WORD.search(raw) and not re.search(r"B\d{4,6}|082502|0825", cleaned):
        out.update(level="pending", note="疑似研究生专业字段或混合字段，需拆分学历层次或标记待核实")
        return out
    # 去掉 A 类代码后无本科专业内容：绝不能当作"专业不限"
    if not cleaned and GRAD_ENTRY.search(raw):
        out.update(level="pending", note="专业字段仅含研究生A类代码，本科专业规则不得误命中；需拆分学历层次或标记待核实")
        return out

    # 目录陷阱：教育部的 0826=生物医学工程类、082602T=假肢矫形工程
    if out["catalog_id"] == "MOE_2025" and NON_ENV_TRAP.search(cleaned):
        # 若同一字段里另有合法环境代码仍可命中，否则明确不匹配
        if not (re.search(r"(?<![0-9A-Za-z])082502(?![0-9A-Za-z])", cleaned)
                or re.search(r"(?<![0-9A-Za-z])0825(?!\d)", cleaned)
                or "环境科学与工程类" in cleaned or "环境工程" in cleaned and "硕士" not in cleaned):
            out["note"] = "0826/082602T 属生物医学工程类/假肢矫形工程，非环境工程"
            return out

    # 精确匹配：优先于专业类，防止 B082602 被 B0826 先命中
    exact_pat = (r"(?<![0-9A-Za-z])" + c["exact_code"] + r"(?![0-9A-Za-z])"
                 if c["exact_code"][0].isdigit() else re.escape(c["exact_code"]) + r"(?!\d)")
    class_pat = (r"(?<![0-9A-Za-z])" + c["class_code"] + r"(?!\d)"
                 if c["class_code"][0].isdigit() else re.escape(c["class_code"]) + r"(?!\d)")

    if re.search(exact_pat, cleaned) or (c["exact_name"] in cleaned and "硕士" not in cleaned):
        out.update(level="exact", code=c["exact_code"], matched_name=c["exact_name"],
                   note=f"{c['name']}：{c['exact_name']}={c['exact_code']}（精确匹配）")
        return out
    if c["class_name"] in cleaned or re.search(class_pat, cleaned):
        out.update(level="class", code=c["class_code"], matched_name=c["class_name"],
                   note=f"{c['name']}：{c['class_name']}={c['class_code']}（专业类匹配）")
        return out
    if UPPER_SCOPE.search(cleaned):
        out.update(level="upper", note="上级范围匹配（工学门类/工学类），需按公告目录核验，不与专业类混算")
        return out
    if not cleaned or re.search(r"^不限|专业不限|^无$", cleaned):
        out.update(level="any", note="专业不限")
        return out
    out["note"] = "未匹配到本人专业、专业类或上级范围"
    return out


def major_text(r):
    """优先本科专业列；返回 (文本, 是否有该列, 是否混合/研究生字段)。"""
    r = r or {}
    for h, v in r.items():
        if "本科" in h and "专业" in h:
            return norm(v), True, False
    for h, v in r.items():
        if "专业" in h and not re.search("研究生|大专|专科|目录|科目", h):
            return norm(v), True, False
    for h, v in r.items():
        if "专业" in h and re.search("研究生", h):
            return norm(v), True, True
    return "", False, False


# ---------------------------------------------------------------- V2.5 考区 / 单位驻地
GD_CITIES = "广州 深圳 珠海 汕头 佛山 韶关 河源 梅州 惠州 汕尾 东莞 中山 江门 阳江 湛江 茂名 肇庆 清远 潮州 揭阳 云浮".split()
USE_EXAM_AREA = True
UNIT_AREA = {}          # {单位名: {"city": .., "source": ..}}，main.py 从 unit_area.yaml 载入


def _unit_key(s):
    return re.sub(r"[（(].*?[）)]|\s", "", norm(s))


def area_location(rec, org, job):
    """返回 (城市|None, 证据, 来源类型)。依据顺序：考区为城市 > 名称带地市 > 单位驻地表。
    考区在四年省考职位表里与单位/职位名中的城市逐一核对过：考区为城市时 40906/40906 一致。"""
    area = ""
    for h, v in (rec or {}).items():
        if norm(h) == "考区":
            area = norm(v).rstrip("市")
    if area == "广州" and re.search(r"广清|英德|佛冈", norm(org) + norm(job)):  # 广清经济特别合作区在清远，考区却写广州
        return "清远", f"单位名称={norm(org)[:30]}（广清合作区位于清远）", "名称明示地市"
    if area in GD_CITIES:
        return area, f"职位表考区={area}", "官方职位表考区列"
    if area not in ("省直", "中央驻粤", ""):
        return None, "", ""
    name = norm(org) + (norm(job) if area else "")   # 没有考区列时只看单位名
    for k in sorted((k for k in UNIT_AREA if k.startswith("设施:")), key=len, reverse=True):
        if k[3:] in norm(job):  # 监狱/戒毒所：长名优先（第二女子监狱 先于 女子监狱）
            return UNIT_AREA[k]["city"], UNIT_AREA[k]["source"], "历年考区对照"
    for c in GD_CITIES:  # “清远监狱”“湛江海事局”“湛江地质调查中心”；不把“中山大学”当中山
        if c != "广州" and re.search(c + r"(?:市|监狱|戒毒|海事|地质|监狱分中心|调查队|监管分局|生态环境监测)", name):
            return c, f"单位/职位名称={name[:40]}", "名称明示地市"
    u = UNIT_AREA.get(_unit_key(org))
    if u:
        return u["city"], u.get("source", "单位驻地表"), "单位驻地表"
    if area and re.search(r"广州(?:市|监狱|女子监狱|花都监狱|新华监狱)|广州花都|广州新华|广州女子", name) and "海关" not in name:
        return "广州", f"单位/职位名称={name[:40]}", "名称明示广州"
    return None, "", ""


# ---------------------------------------------------------------- P0-1 编制性质
def employment_status(title="", text="", rec=None, source_type=None,
                      official_position_table=False):
    """返回 {status, evidence, note}。status ∈ 公务员/事业编制已确认/非正式编制/编制待核实。"""
    blob = " ".join([norm(title), norm(text), " ".join(norm(v) for v in (rec or {}).values())])
    if official_position_table or (source_type == "公务员") or re.search(r"公务员考试录用|考试录用公务员|公务员招录", blob):
        return {"status": "公务员", "evidence": evidence_snip(blob, r"公务员考试录用|考试录用公务员|公务员招录|职位表"),
                "note": "来源/公告确认为公务员考试录用，岗位来自对应官方职位表"}
    r = rec or {}
    if not any("岗位等级" in h and norm(v) for h, v in r.items()):
        named = " ".join([norm(title)] + [norm(v) for h, v in r.items() if re.search(r"单位|岗位名称|职位名称", h)])
        if MANUAL_WORDS.search(named):
            return {"status": "非正式编制", "evidence": evidence_snip(named, MANUAL_WORDS.pattern),
                    "note": "岗位名称/单位为协管、环卫工、保安、司机等"}
    if NON_FORMAL.search(blob):
        return {"status": "非正式编制", "evidence": evidence_snip(blob, NON_FORMAL.pattern),
                "note": "明确出现编外/合同制/劳务派遣/政府购买服务/政府聘员/临聘/企业用工等"}
    m = FORMAL_BIANZHI.search(BIANZHI_NEG.sub("", blob))
    if m:
        return {"status": "事业编制已确认", "evidence": evidence_snip(blob, FORMAL_BIANZHI.pattern),
                "note": "公告或岗位表明确写明使用事业编制/纳入事业单位编制管理"}
    if BIANZHI_VAGUE.search(blob):
        return {"status": "编制待核实", "evidence": evidence_snip(blob, BIANZHI_VAGUE.pattern),
                "note": "只写事业单位工作人员/公开招聘工作人员，无足够证据证明正式编制"}
    return {"status": "编制待核实", "evidence": "", "note": "未发现编制性质依据，需人工核实"}


# ---------------------------------------------------------------- P0-5 医院/教师排除
def target_scope(unit="", job="", title="", text=""):
    """按执行单 P0-5 判断目标范围。

    返回 {status, exclusion_reason, level, note, needs_duty_check}
      status: in_scope | excluded | manual_classification
      level : announcement（整份公告） | position（岗位级） | ""
    规则：
      1 招聘主体属医院/医疗机构 → 整份公告排除（含行政/科研/医技/后勤岗）
      2 岗位属教师/教学 → 岗位级排除
      3 学校非教师岗不因校名自动排除，需确认实际职责后继续资格判断
      4 独立科研院所/监测中心/技术中心不因合作共建关系排除
    """
    u, j, t = norm(unit), norm(job), norm(title)
    blob = " ".join([u, j, t, norm(text)[:400]])
    base = {"status": "in_scope", "exclusion_reason": "", "level": "",
            "note": "", "needs_duty_check": False}

    # 1 医疗机构主体：整类排除（优先级最高，不因岗位是行政/科研而保留）
    if MEDICAL_UNIT.search(u) or (MEDICAL_UNIT.search(t) and not SCHOOL_UNIT.search(u)):
        base.update(status="excluded", level="announcement",
                    exclusion_reason="医院/医疗机构招聘（整类排除）",
                    note="招聘主体属医院/医疗机构，其行政、科研、医技、后勤等岗位一并排除")
        return base

    # 2 教师/教学岗位：岗位级排除
    if TEACHING_JOB.search(j):
        base.update(status="excluded", level="position",
                    exclusion_reason="教师/教学岗位（岗位排除）",
                    note="岗位承担教学/教师职责")
        return base
    # 岗位缺失但公告标题明确为教师招聘 → 标待人工分类，绝不混入推荐
    if not j and TEACHING_JOB.search(t) and re.search(r"招聘|招考|公开招聘", t):
        base.update(status="manual_classification", level="position",
                    exclusion_reason="教师/教学岗位（岗位排除）",
                    note="公告标题指向教师招聘但未能拆分到岗位级，标待人工分类")
        return base

    # 2b V2.4：公告标题明确为教师招聘、岗位名仅为编号/代码（如"29-10"）时按岗位级排除，
    # 防止代码型岗位漏过关键词判断；岗位名有明确中文职责的仍走"学校非教师岗继续判断"。
    if j and re.fullmatch(r"[\d\-—/A-Za-z\s]{1,20}", j) and TEACHING_JOB.search(t) \
            and re.search(r"招聘|招考|公开招聘", t):
        base.update(status="excluded", level="position",
                    exclusion_reason="教师/教学岗位（岗位排除）",
                    note="公告标题明确为教师招聘，岗位名为编号/代码，按教学岗位排除")
        return base
    # 3 V2.3 P1：辅导员/教研类仅提示需按岗位职责确认，不自动按教师排除
    if TEACHING_DUTY_HINT.search(j) and not TEACHING_JOB.search(j):
        base.update(needs_duty_check=True,
                    note="岗位含辅导员/教研等措辞但未出现明确教学职责，默认不按教师排除；需按岗位职责确认")
        return base
    # 4 V2.3 P1：疾控/公共卫生/检测技术机构不等同医院，保留继续判断
    if PUBLIC_HEALTH_UNIT.search(u) and not MEDICAL_UNIT.search(u):
        base.update(needs_duty_check=True,
                    note="疾控/公共卫生机构不等同医疗机构，不自动整类排除；需确认岗位性质后继续判断")
        return base
    # 5 学校非教师岗：不因校名自动排除，只提示需确认实际职责
    if SCHOOL_UNIT.search(u):
        base.update(needs_duty_check=True,
                    note="学校/高校主体但岗位非教学岗，需确认实际职责后继续其他资格判断")
    return base


# ---------------------------------------------------------------- P0-3 应届/毕业年份
def fresh_status(text="", rec=None, profile=None):
    """返回 {status: 符合/不符合/待核实, evidence, note}。"""
    profile = profile or {}
    gy = profile.get("graduation_year")
    fresh = bool(profile.get("fresh_graduate", False))
    blob = " ".join([norm(text), " ".join(f"{h}:{norm(v)}" for h, v in (rec or {}).items()
                                          if re.search("应届|届|择业|毕业生", h))])
    fr_col = g(rec, "应届", "届高校", "届毕业")
    joined = blob + " " + fr_col

    # 优先读取"是否限应届毕业生报考"等专门列的取值；列名本身含"限应届"不代表存在限制
    for h, v in (rec or {}).items():
        if re.search("应届|届高校|届毕业", h) and re.search("是否|限", h):
            val = norm(v)
            if val in ("否", "不限", "无", "不限应届", "否（不限）"):
                return {"status": "符合", "evidence": f"{h}={val}", "note": "该列明确为否/不限，不设应届限制"}
            if val in ("是", "限应届", "限应届毕业生"):
                return {"status": "不符合" if not fresh else "符合", "evidence": f"{h}={val}",
                        "note": "该列明确限制应届" if not fresh else "本人为应届"}

    # "不限应届"/"应届及往届均可"：明确不误排
    if re.search(r"不限应届|应届及往届均可|不限应往届|应往届均可|否|不限", joined) and not re.search(r"(?<!不)限(?:20\d\d届|应届)|限应届毕业生|择业期", joined):
        return {"status": "符合", "evidence": evidence_snip(joined, r"不限应届|应届及往届均可|不限应往届|应往届均可|否|不限"),
                "note": "明确不限应届身份"}
    # 择业期措辞：不可自行推定，标待核实
    if re.search(r"择业期|未落实工作单位|就业协议|档案", joined):
        return {"status": "待核实", "evidence": evidence_snip(joined, r"择业期|未落实工作单位|就业协议|档案"),
                "note": "涉及择业期/未落实工作单位/档案等条件，需逐项核验公告定义"}
    # 限具体年份届
    m = re.search(r"限\s*(20\d\d)\s*届", joined)
    if m:
        y = int(m.group(1))
        if gy is not None and y == int(gy):
            return {"status": "待核实", "evidence": evidence_snip(joined, r"限\s*20\d\d\s*届"),
                    "note": f"限{y}届与本人毕业年份{gy}一致，不因年份本身排除；其余附加条件继续核验"}
        return {"status": "不符合", "evidence": evidence_snip(joined, r"限\s*20\d\d\s*届"),
                "note": f"限{y}届，本人毕业年份{gy}不符"}
    # 限应届
    if re.search(r"限应届毕业生|限应届|应届毕业生方可|仅面向应届毕业生", joined):
        if fresh:
            return {"status": "符合", "evidence": evidence_snip(joined, r"限应届毕业生|限应届|应届毕业生方可|仅面向应届毕业生"),
                    "note": "本人为应届"}
        return {"status": "不符合", "evidence": evidence_snip(joined, r"限应届毕业生|限应届|应届毕业生方可|仅面向应届毕业生"),
                "note": "限应届毕业生，本人非应届；除非公告对择业期有明确扩展且本人符合"}
    return {"status": "符合", "evidence": "", "note": "公告未明确应届限制，不凭毕业年份自动排除"}


# ---------------------------------------------------------------- P0-4 实际工作地点
def work_location_status(rec=None, src=None, text=""):
    """返回 {status: 确认广州/排除/待核实, evidence, field}。绝不使用'考区'。"""
    rec, src = rec or {}, src or {}
    LOC_KEYS = ("工作地点", "工作地", "岗位所在地", "服务区域", "派驻地点", "办公地点", "实际工作地", "工作地点/岗位所在地")
    loc, field = "", ""
    for h, v in rec.items():
        if any(k in h for k in LOC_KEYS) and "考区" not in h:
            if norm(v):
                loc, field = norm(v), h
                break
    if not loc:
        m = re.search(r"(?:工作地点|岗位所在地|服务区域|派驻地点)[：:\s]*([^\s，。；]{2,30})", norm(text))
        if m:
            loc, field = m.group(1), "公告正文"
    if loc:
        if "广州" in loc or any(d in loc for d in DISTRICTS):
            return {"status": "确认广州", "evidence": f"{field}={loc}", "field": field}
        if any(c in loc for c in OTHER_CITIES):
            return {"status": "排除", "evidence": f"{field}={loc}", "field": field}
        return {"status": "待核实", "evidence": f"{field}={loc}", "field": field}
    if src.get("assume_gz_if_missing") and src.get("assume_gz_evidence"):
        return {"status": "确认广州", "evidence": f"来源级依据：{src['assume_gz_evidence']}", "field": "来源级假设"}
    return {"status": "待核实", "evidence": "", "field": ""}


# ---------------------------------------------------------------- V2.3 条件适用范围隔离
def global_conditions(text):
    """只返回公告中明确声明"适用于所有岗位"的全局条件句，其余一律不套用到岗位行。

    返回 (全局条件文本, 说明)。公告级文本若未出现明确全局声明，则整体不参与岗位级判断，
    避免一份混合公告里的某个条件污染所有岗位（执行单 P0-4）。
    """
    t = norm(text)
    if not t:
        return "", "无公告级文本"
    sents = [s for s in re.split(r"[。；;！!\n]", t) if s]
    hit = [s for s in sents if GLOBAL_DECL.search(s)]
    if not hit:
        return "", "公告级文本未声明适用于所有岗位，未套用到任何岗位行"
    return "。".join(hit), f"识别到{len(hit)}条明确适用于所有岗位的公告级条件"


def condition_scope(rec, global_text=""):
    """区分四类条件来源：公告全局 / 岗位行字段 / 岗位备注 / 无法确认适用范围。

    返回 {global_text, row_text, note_text, unknown_scope, note}
    """
    rec = rec or {}
    row = {h: v for h, v in rec.items()
           if not re.search("其他|备注|条件|简介|说明", h) and not h.startswith("__")}
    note = {h: v for h, v in rec.items() if re.search("其他|备注|条件|简介|说明", h)}
    return {
        "global_text": norm(global_text),
        "row_text": " ".join(f"{h}:{norm(v)}" for h, v in row.items() if norm(v)),
        "note_text": " ".join(f"{h}:{norm(v)}" for h, v in note.items() if norm(v)),
        "unknown_scope": "",  # 由 global_conditions 的 note 提供，未确认文本不进入判断
        "note": "岗位行字段与岗位备注优先；公告级文本仅在明确声明适用于所有岗位时套用",
    }


# ---------------------------------------------------------------- V2.3 工作地点证据等级
def work_location_evidence(rec=None, src=None, announcement_text="", unit="", job="",
                           location_mode=None):
    """按执行单第三节判定 L1/L2/L3/L0（OUT=明确外地），绝不使用考区作为工作地点证据。

    返回 {level, status, evidence_text, evidence_url, evidence_source_type,
          clues, missing_evidence, field, review_status, review_note, note}
    level: L1(可确认广州) / L2(官方交叉证据,需人工复核) / L3(仅单位层级或职责线索)
           / L0(无地点证据) / OUT(明确外地,排除)
    """
    if location_mode is None:
        location_mode = LOCATION_MODE
    rec, src = rec or {}, src or {}
    url = src.get("official_url") or src.get("list_url") or src.get("url") or ""
    gtext, scope_note = global_conditions(announcement_text)
    out = {"level": "L0", "status": "待核实", "evidence_text": "", "evidence_url": url,
           "evidence_source_type": "", "clues": [], "missing_evidence": [],
           "field": "", "review_status": "未核实", "review_note": "", "note": scope_note}

    # 1) 岗位表明确"工作地点"类字段（L1 唯一可靠来源；考区列严禁参与）
    loc, field = "", ""
    for h, v in rec.items():
        if any(k in h for k in LOC_KEYS) and not any(k in h for k in EXAM_AREA_KEYS):
            if norm(v):
                loc, field = norm(v), h
                break
    # 公告级全局条件中明确的工作地点表述，也可构成 L1
    if not loc and gtext:
        m = EXPLICIT_GZ_WORK.search(gtext)
        if m:
            loc, field = m.group(1), "公告全局条件"
    if loc:
        out["field"] = field
        out["evidence_text"] = f"{field}={loc}"
        out["evidence_source_type"] = "岗位表字段/公告全局条件"
        out["clues"] = [f"{field}={loc}"]
        # 明确外地优先
        if not GZ_PLACE.search(loc) and any(c in loc for c in OTHER_CITIES):
            out.update(level="OUT", status="明确外地",
                       evidence_source_type="岗位表明确外地工作地点",
                       missing_evidence=[], note="岗位表明确写明外地工作地点，排除")
            return out
        if GZ_PLACE.search(loc):
            # 含"全省/派驻/统筹/分配"等模糊措辞时不得直接 L1
            if re.search(r"全省|全省范围|统筹|分配|派驻|异地|分支机构|不定", loc):
                out.update(level="L2", status="广州候选待核实",
                           evidence_source_type="岗位表地点字段含全省/派驻/统筹措辞",
                           missing_evidence=["需确认岗位实际分配地点，排除跨地区派驻、全省统筹或基层分配"],
                           note="地点字段指向广州但含全省/派驻/统筹措辞，按L2候选处理，不得直接确认")
            else:
                out.update(level="L1", status="确认广州",
                           missing_evidence=[], note="岗位表或公告全局条件明确写出广州工作地点（L1）")
            return out
        out["missing_evidence"] = ["地点字段未指向广州，需确认具体工作城市"]
        return out

    org = norm(unit) or pick(rec, r"(招录|用人|招聘|招考|录用)?(机关|单位|部门)(名称)?", "单位", "部门")
    # 1b) V2.5 考区 / 单位驻地（解决省直、中央驻粤岗位无法判定工作地）
    if USE_EXAM_AREA and location_mode != "strict":   # strict 保持 V2.3 口径：考区不参与
        city, ev, stype = area_location(rec, org, job)
        if city == "广州":
            out.update(level="L1", status="确认广州（考区/驻地）", evidence_text=ev, evidence_source_type=stype,
                       clues=[ev], missing_evidence=[], note=f"依据{stype}判定在广州；报名前请核对职位简介有无派驻")
            return out
        if city:
            out.update(level="OUT", status="明确外地", evidence_text=ev, evidence_source_type=stype,
                       clues=[ev], missing_evidence=[], note=f"依据{stype}工作地为{city}")
            return out
    # 2) L2：招录机关名称明确指向广州市或广州某区（官方交叉证据）
    if GZ_ORG_NAME.search(org):
        # V2.4 P0-2 属地判定（对齐 overlay 权威口径）：机关名称命中 GZ_ORG_NAME
        # （^广州市 / 中共广州市 / 广州市某区 / 广州某区，含各区/街道/镇）视为广州岗位。
        # 保留本地更严格的省直/中央驻穗/派驻/全省统筹排除，绝不因"机关在广州"提升 L3。
        loc_fields = " ".join(norm(v) for h, v in rec.items()
                              if any(k in h for k in LOC_KEYS) and not any(k in h for k in EXAM_AREA_KEYS))
        if (location_mode == "org_territory" and GZ_ORG_NAME.search(org)
                and not re.search(r"全省|统筹|派驻|分配|异地|分支机构", loc_fields)
                and not re.search(r"广东省|省直|中央驻穗|海关|海事局|税务局|铁路|邮政管理局", org)):
            out.update(level="L1", status="确认广州（机关属地）",
                       evidence_text=f"招录机关名称={org}",
                       evidence_source_type="招录机关属地",
                       clues=[f"招录机关名称指向广州市属/区属：{org}（含各区/街道/镇）"],
                       missing_evidence=[],
                       note="按属地判定模式：招录机关名称指向广州市属/区属，视为广州岗位；"
                            "个别岗位实际工作地可能与机关属地不同，报名前须核对职位说明")
            return out
        out.update(level="L2", status="广州候选待核实",
                   evidence_text=f"招录机关名称={org}",
                   evidence_source_type="官方职位表招录机关名称（官方交叉证据）",
                   clues=[f"招录机关名称明确指向广州：{org}"],
                   missing_evidence=[
                       "缺岗位实际工作地点字段或岗位分配/派驻说明",
                       "需确认该岗位不是跨地区派驻、基层分配或全省统筹岗位",
                       "需单位官方地址或组织架构网页作为辅助证据"],
                   note="招录机关名称是官方证据，但按地点判定原则3只能作为候选线索（L2），不得自动视为最终工作地点")
        return out

    # 2b) OUT：招录机关名称明确指向外地市（收紧，不属于广州候选）
    if OTHER_CITY_ORG.search(org):
        out.update(level="OUT", status="明确外地",
                   evidence_text=f"招录机关名称={org}",
                   evidence_source_type="官方职位表招录机关名称（明确外地线索）",
                   clues=[f"招录机关名称明确指向外地：{org}"],
                   missing_evidence=["如公告另有派驻/分配说明，需人工复核是否跨地区用工"],
                   note="省考职位表中招录机关即用人单位，机关名明确指向外地市，按明确外地线索排除")
        return out

    # 3) L3：单位层级/名称线索、岗位职责或服务区域提及广州（不得自动认定）
    clues3 = []
    if PROVINCIAL_ORG.search(org):
        clues3.append(f"省直单位层级：{org}（机关在广州办公，但岗位可能全省分配）")
    if CENTRAL_GZ_ORG.search(org):
        clues3.append(f"中央/垂直管理系统单位：{org}（驻穗机构岗位仍需核实实际工作地点）")
    duty = " ".join(norm(v) for h, v in rec.items() if re.search("简介|职责|服务|派驻|工作范围|说明", h))
    if GZ_PLACE.search(duty):
        clues3.append("岗位职责/职位简介或服务区域提及广州地名：" + duty[:100])
    if GZ_PLACE.search(norm(job)):
        clues3.append("岗位名称含广州地名：" + norm(job)[:60])
    if clues3:
        out.update(level="L3", status="广州候选待核实",
                   evidence_text="；".join(clues3)[:300],
                   evidence_source_type="单位层级/名称线索、岗位职责文本",
                   clues=clues3,
                   missing_evidence=["缺岗位实际工作地点字段",
                                     "需确认岗位不是全省统筹、跨地区派驻或下属异地机构岗位",
                                     "需单位官方地址/组织架构网页及岗位分配说明"],
                   note="仅单位层级或名称/职责线索（L3），按原则3~5不得自动认定广州")
        return out

    # 4) L0：只有考区、报名地区等，或无任何可定位线索
    exam = " ".join(norm(v) for h, v in rec.items() if any(k in h for k in EXAM_AREA_KEYS))
    if exam:
        out["clues"] = [f"仅有考区/考试地点信息（{exam}），按原则1不是工作地点"]
    out["evidence_source_type"] = "无地点证据"
    out["missing_evidence"] = ["缺岗位实际工作地点字段与招录机关广州归属证据",
                               "需官方岗位分配说明或单位地址/组织架构网页"]
    out["note"] = scope_note + "；" + out["note"] if out["note"] else scope_note
    return out


def is_gz_candidate(loc):
    """L2/L3 才进入广州候选待核实列表，绝不作为正式可报岗位。"""
    return isinstance(loc, dict) and loc.get("level") in ("L2", "L3")


# ---------------------------------------------------------------- 政治面貌 / 档案
def political_status(rec=None, profile=None, text=""):
    """返回 {status: 符合/不符合/待核实, evidence, note}。"""
    profile = profile or {}
    me = profile.get("political_status", "群众")
    pol = g(rec, "政治面貌")
    oth = " ".join(norm(v) for h, v in (rec or {}).items()
                   if re.search("其他|备注|条件", h) and not re.search("专业|学历|学位", h))
    blob = " ".join([pol, oth, norm(text)[:300]])
    ev = evidence_snip(blob, r"党员|团员|群众|政治面貌", 40)
    if me != "群众":
        return {"status": "待核实", "evidence": ev, "note": "本人政治面貌非群众，需单独核验"}
    if not re.search(r"党员|团员|政治面貌|群众", blob):
        return {"status": "符合", "evidence": "", "note": "未限定政治面貌"}
    # 明确包含群众
    if re.search(r"群众或中共党员|群众、党员|群众及党员|不限政治面貌|政治面貌不限|群众", blob) and not re.search(r"限中共党员|须为中共党员", blob):
        return {"status": "符合", "evidence": ev, "note": "明确包含群众或未设限制"}
    # 党员优先不排除
    if re.search(r"(?:党员|团员)[^，。；]{0,6}优先", blob) and not re.search(r"限中共党员|须为中共党员|中共党员（含预备党员）", blob):
        return {"status": "符合", "evidence": ev, "note": "仅为优先条件，群众不自动排除"}
    if re.search(r"党员|团员", blob):
        return {"status": "不符合", "evidence": ev, "note": "要求党员/团员，本人群众不符合"}
    return {"status": "待核实", "evidence": ev, "note": "政治面貌表述复杂，需按语义核实"}


CONFIRMABLE = ("education", "degree", "gender", "work_years", "birth_date", "age",
               "hukou", "birthplace", "grassroots_years", "certificates", "has_bachelor_degree")


def profile_age(profile, today=None):
    """按出生日期算周岁；没填返回 None（不猜）。"""
    b = (profile or {}).get("birth_date")
    if not b:
        a = (profile or {}).get("age")
        return int(a) if a else None
    b = b if isinstance(b, _dt.date) else _dt.date.fromisoformat(str(b))
    t = today or _dt.date.today()
    return t.year - b.year - ((t.month, t.day) < (b.month, b.day))


def age_range(rec):
    """读岗位表“年龄”列，如“18-38周岁”“35周岁以下”。"""
    for h, v in (rec or {}).items():
        if norm(h) == "年龄":
            m = re.search(r"(\d{2})[-—–~至](\d{2})周岁", norm(v))
            if m:
                return int(m.group(1)), int(m.group(2))
            m = re.search(r"(\d{2})周岁(?:及)?以下", norm(v))
            if m:
                return 18, int(m.group(1))
    return None


def unknown_conditions(rec=None, profile=None):
    """列出档案中'资料不足'但公告有相应限制的字段，不擅自认定符合。"""
    profile = profile or {}
    confirmed = set(profile.get("confirmed_fields") or [])
    blob = " ".join(norm(v) for v in (rec or {}).values())
    checks = {"学位": r"学位", "年龄": r"年龄|出生年月|\d{2}周岁", "户籍": r"户籍|生源地",
              "工作年限": r"工作年限|\d+年以上工作", "资格证书": r"资格证|职业资格|职称",
              "基层经历": r"基层工作经历|基层经历", "性别": r"性别"}
    out = []
    for name, pat in checks.items():
        if re.search(pat, blob):
            key = {"学位": "has_bachelor_degree", "年龄": "age", "户籍": "hukou",
                   "工作年限": "work_start_date", "资格证书": "certificates",
                   "基层经历": "grassroots_years", "性别": "gender"}[name]
            # V2.4 P0-3：已确认 work_years（2 年下限）时，"工作年限"不再算资料不足
            if name == "工作年限" and "work_years" in confirmed:
                continue
            if name == "年龄" and profile_age(profile) is not None:
                continue
            if key not in confirmed:
                out.append(name)
    return out


def years(t):
    import re as _re
    CN = {"一": 1, "二": 2, "两": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9, "十": 10}
    m = _re.search(r"(\d+|[一二两三四五六七八九十])年(?:及)?以上", t or "")
    if not m:
        return None
    v = m.group(1)
    return int(v) if v.isdigit() else CN[v]


# ---------------------------------------------------------------- 综合判定
def judge_position(rec=None, *, title="", text="", announcement_text=None, src=None,
                   profile=None, catalog=None, official_position_table=False, source_type=None,
                   location_mode=None):
    """V2.3 综合判定。

    与 V2.2 的三点结构性差异：
    1) 所有条件字段（含专业匹配）先独立计算并保存，最后才决定列表归属，
       专业匹配统计不再被"地点待核实"提前截断（执行单第四节）。
    2) 公告级文本只有明确声明"适用于所有岗位"才可参与岗位行判断，
       其余一律隔离，避免混合公告条件污染（执行单第六节）。
    3) 工作地点改为证据分级 L1/L2/L3/L0/OUT，L2/L3 进入"广州候选待核实"，
       只有 L1 才可作为正式主列表的地点条件（执行单第二、三节）。
    """
    if location_mode is None:
        location_mode = LOCATION_MODE
    rec, src, profile = rec or {}, src or {}, profile or {}
    unit = pick(rec, r"(招录|用人|招聘|招考|录用)?(机关|单位|部门)(名称)?", "单位", "部门")
    job = pick(rec, r"(职位|岗位)(名称)?", "职位名称", "岗位名称", "职位", "岗位")
    cat = resolve_catalog(catalog or src.get("catalog_version"))

    # --- 条件适用范围隔离：公告全文只保留明确"所有岗位统一"的全局条件句 ---
    ann = announcement_text if announcement_text is not None else text
    gtext, scope_note = global_conditions(ann)
    cs = condition_scope(rec, gtext)

    emp = employment_status(title=title, text=gtext, rec=rec, source_type=source_type,
                            official_position_table=official_position_table)
    if (emp["status"] == "编制待核实" and any("岗位等级" in h and norm(v) for h, v in rec.items())):
        clean = BIANZHI_NEG.sub("", norm(ann or ""))
        if FORMAL_BIANZHI.search(clean):
            emp = {"status": "事业编制已确认", "evidence": evidence_snip(clean, FORMAL_BIANZHI.pattern),
                   "note": "公告写明事业单位编制，且岗位表列有事业单位岗位等级"}
    scope = target_scope(unit=unit, job=job, title=title, text=gtext)
    loc = work_location_evidence(rec=rec, src=src, announcement_text=ann, unit=unit, job=job,
                                 location_mode=location_mode)
    fr = fresh_status(text=gtext, rec=rec, profile=profile)
    pol = political_status(rec=rec, profile=profile, text=gtext)
    mj, has_col, mixed = major_text(rec)
    mm = match_major(mj, catalog=cat, major_column=has_col and not mixed)

    flags = []
    if loc.get("evidence_source_type") == "招录机关属地":
        flags.append("按属地判定，报名前核对职位说明")
    evidence = {"编制证据": emp["evidence"], "工作地点证据": loc["evidence_text"],
                "专业要求原文": mm["evidence"], "应届证据": fr["evidence"],
                "政治面貌证据": pol["evidence"]}
    hard_fail, pending_reasons = [], []
    edu_status, deg_status = "不适用/未限定", "不适用/未限定"

    # 硬性：目标范围（医院整类、教师岗位级）
    if scope["status"] == "excluded":
        hard_fail.append(scope["exclusion_reason"])
        flags.append(scope["exclusion_reason"])
    if scope["status"] == "manual_classification":
        pending_reasons.append("待人工分类")
        flags.append("待人工分类，不得混入推荐列表")
    if scope["needs_duty_check"]:
        flags.append("需按岗位职责确认非教师/教学岗位：" + scope["note"])

    # 硬性：编制
    if emp["status"] == "非正式编制":
        hard_fail.append("非正式编制")
    elif emp["status"] == "编制待核实":
        pending_reasons.append("编制待核实")
        flags.append("编制待核实，不可标注为有编制")

    # 硬性：工作地点证据等级（严格，考区绝不参与）
    if loc["level"] == "OUT":
        hard_fail.append("工作地点非广州（明确外地）")
    elif loc["level"] != "L1":
        pending_reasons.append(f"工作地点待核实（{loc['level']}）")

    # 硬性：应届/政治面貌
    if fr["status"] == "不符合":
        hard_fail.append("应届/毕业年份不符")
    elif fr["status"] == "待核实":
        pending_reasons.append("应届身份待核实")
        flags.append("应届身份待核实：" + fr["note"])
    if pol["status"] == "不符合":
        hard_fail.append("政治面貌不符")
    elif pol["status"] == "待核实":
        pending_reasons.append("政治面貌待核实")
        flags.append("政治面貌待核实")

    # 学历/学位（已确认字段才作硬判断）
    edu, deg = g(rec, "学历"), g(rec, "学位")
    confirmed = set(profile.get("confirmed_fields") or [])
    if edu:
        edu_status = "符合" if (re.search("本科|不限|无要求", edu) or
                               (re.search("大专|专科", edu) and "以上" in edu)) else "不符合"
        if edu_status == "不符合":
            hard_fail.append("学历不符")
    if deg:
        if re.search("硕士|博士", deg) and not re.search("学士|不限|相应|无", deg):
            deg_status = "不符合"; hard_fail.append("学位不符")
        elif re.search("学士", deg) and "has_bachelor_degree" not in confirmed:
            deg_status = "待确认"
            pending_reasons.append("学士学位待确认")
            flags.append("学士学位待确认：需确认已取得学位证")
        else:
            deg_status = "符合"

    # 工作年限：无真实起止日期不得静默排除
    ex = g(rec, "工作经历", "工作经验", "基层")
    y = years(ex)
    wy = profile.get("work_years")
    if y is not None:
        if "work_years" in confirmed and wy is not None:
            # V2.4 P0-3：已确认 2 年以上工作经验，以 2 年为下限；要求 3 年以上按不符处理
            if y > wy:
                hard_fail.append("工作年限不符")
        elif "work_start_date" in confirmed:
            pass  # 有真实起止日期时按报名截止日精算（保留原能力）
        else:
            pending_reasons.append("工作年限待核实")
            flags.append(f"要求{y}年以上工作经历，档案无工作起止日期，标记待核实")
    if re.search(r"基层工作|基层经历|基层经验", ex):
        flags.append("需自行核对'基层工作经历'口径")

    # 全局声明生效时：与岗位行专门列冲突不得静默采信任一方，标待核实
    if gtext:
        g_fr = fresh_status(text=gtext, profile=profile)
        g_pol = political_status(rec={}, profile=profile, text=gtext)
        if g_fr["status"] in ("不符合", "待核实") and g_fr["status"] != fr["status"]:
            pending_reasons.append("公告全局应届条件与岗位行字段冲突")
            flags.append("公告全局应届条件与岗位行字段冲突，需人工核实适用范围：" + gtext[:100])
        if g_pol["status"] in ("不符合", "待核实") and g_pol["status"] != pol["status"]:
            pending_reasons.append("公告全局政治面貌条件与岗位行字段冲突")
            flags.append("公告全局政治面貌条件与岗位行字段冲突，需人工核实适用范围：" + gtext[:100])

    # 专业：目录版本隔离（此处仅为最终资格判断，统计层独立累加 major_match_level）
    if mm["level"] == "none":
        hard_fail.append("专业不匹配")
    elif mm["level"] == "pending":
        pending_reasons.append("专业字段待核实")
    elif mm["level"] == "upper":
        flags.append("上级范围匹配，需按公告目录核验，不与专业类精确匹配混算")
    age, rng = profile_age(profile), age_range(rec)
    if age is not None and rng and not rng[0] <= age <= rng[1]:
        hard_fail.append("年龄不符")
    unk = unknown_conditions(rec, profile)
    if unk:
        pending_reasons.append("资料不足：" + "、".join(unk))
        flags.append("资料不足：" + "、".join(unk))

    # --- 统一决策 ---
    # 医院/教师整类排除、非正式编制、明确外地优先；L2/L3 只进"广州候选待核实"，
    # 该列表按执行单 2.2 展示每条岗位的专业/学历/政治面貌等条件结果，
    # 因此专业不符等硬性条件作为条目内结果标注，不改变候选归属，也不得进入主列表。
    gz_cand = is_gz_candidate(loc)
    if scope["status"] == "excluded" or "非正式编制" in hard_fail or "工作地点非广州（明确外地）" in hard_fail:
        list_name = "excluded"
        reason = hard_fail[0] if hard_fail else scope["exclusion_reason"]
        detail, final_status = "排除", "不符合"
    elif gz_cand:
        list_name = "pending"
        reason = pending_reasons[0] if pending_reasons else "工作地点待核实"
        detail, final_status = "广州候选待核实", "广州候选待核实"
    elif hard_fail:
        list_name, reason, detail, final_status = "excluded", hard_fail[0], "排除", "不符合"
    elif pending_reasons:
        list_name, reason = "pending", pending_reasons[0]
        detail, final_status = "其他待核实", "其他待核实"
    else:
        list_name, reason, detail = "main", "", "正式可报主列表"
        final_status = "确认符合"

    return _result(list_name == "main", list_name, mm, emp, scope, loc, fr, pol,
                   flags, evidence, reason=reason,
                   gz_candidate=gz_cand, list_detail=detail,
                   pending_reasons=pending_reasons, condition_scope_note=scope_note,
                   final_eligibility_status=final_status,
                   other_hard_fail=[x for x in hard_fail if x not in ("非正式编制", "工作地点非广州（明确外地）")],
                   edu_status=edu_status, deg_status=deg_status)


def _result(eligible, list_name, mm, emp, scope, loc, fr, pol, flags, evidence, reason="",
            *, gz_candidate=False, list_detail="", pending_reasons=None,
            condition_scope_note="", final_eligibility_status="", other_hard_fail=None,
            edu_status="不适用/未限定", deg_status="不适用/未限定"):
    return {
        # ---- V2.2 既有字段（保持兼容）----
        "eligible": bool(eligible), "list": list_name, "level": mm["level"],
        "catalog": mm["catalog"], "catalog_version": mm["version"],
        "catalog_id": mm["catalog_id"], "matched_code": mm["code"],
        "matched_name": mm["matched_name"], "major_note": mm["note"],
        "employment_status": emp["status"], "employment_note": emp["note"],
        "target_scope_status": scope["status"], "exclusion_reason": scope["exclusion_reason"] or reason,
        "work_location_status": loc["status"], "fresh_status": fr["status"],
        "political_status": pol["status"], "flags": flags, "evidence": evidence,
        "reason": reason,
        # ---- V2.3 新增：独立条件字段（统计层据此独立累加，不受最终资格影响）----
        "major_match_level": mm["level"],
        "education_match_status": edu_status,
        "degree_match_status": deg_status,
        "political_match_status": pol["status"],
        "final_eligibility_status": final_eligibility_status or ("确认符合" if eligible else "待核实"),
        "location_evidence": loc,
        "gz_candidate": bool(gz_candidate),
        "list_detail": list_detail,
        "pending_reason": "；".join(pending_reasons or []),
        "pending_reasons": pending_reasons or [],
        "other_hard_fail": other_hard_fail or [],
        "condition_scope_note": condition_scope_note,
    }
