# -*- coding: utf-8 -*-
"""T4：按三选一结论处理 11 个"200 但 0 条"来源，逐条改 sources.yaml 并输出一行结论。"""
import os, sys, json, datetime as dt
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import yaml

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
P = os.path.join(ROOT, "sources.yaml")
S = yaml.safe_load(open(P, encoding="utf-8"))
srcs = S["sources"]
by = {s["name"]: s for s in srcs}
today = dt.date.today().isoformat()

# (名称, 类别, 原因, 处理)
DEC = [
    ("广东省人事考试局-公务员考试栏目", "a-接口未定位",
     "NFCMS 站点（SITE_ID=200 CAT_ID=13521），页面仅剩备案号链接，列表由 JS/接口渲染；发现 search.gd.gov.cn/search/local/200 与 ExamPlanIndex.aspx 线索但非可直接取公告的 JSON 接口",
     "保留来源并如实标注 test_status=接口未定位/未验证，不计入正常"),
    ("广东省人社厅-通知公告", "c-无招聘内容",
     "静态页 65 条链接，含招聘语义仅 3 条（报废资产处置、创业伴飞驿站征集、选调优秀大学毕业生公告），无事业单位/公务员招聘公告；实测放宽 INC 只新增误放行 1 条(遴选评价机构通知)",
     "从 sources.yaml 删除"),
    ("广东省生态环境厅-通知公告", "c-无招聘内容",
     "静态页 11 条含公告关键词链接全为市场调研/询价/中标/征求意见/考核通告，无人员招聘",
     "从 sources.yaml 删除"),
    ("广州市人民政府", "c-无招聘内容",
     "首页 179 条链接，8 条含公告关键词均为控规公示/考试安排/征求意见/接访安排，非招聘栏目且 list_url 为空",
     "从 sources.yaml 删除"),
    ("海珠区-通知公告", "a-已接入接口",
     "695 字节 JS 跳转壳；/postmeta/i/3148.json 返回 5 个子栏目，'招聘信息'(id=3151, pub_point=hzdt/tzgg/zpxx) 为真实数据源；静态页 zpxx/index.html 实测 list_links=0 条（列表由 JS 拉接口渲染）",
     "改接官方 JSON 接口 postmeta/i/3151.json：main.py 增加 api_json_links + main() 按 content_type=api_json 分流；api_json_links 原始 INC 通过 72 条，按 max_links_per_source=30 收录 30 条"),
    ("荔湾区-通知公告", "c-无招聘内容",
     "静态页 10 条含公告关键词链接全为劳动仲裁裁决送达/征求意见/送达公告，无人员招聘",
     "从 sources.yaml 删除"),
    ("天河区-通知公告", "c-无招聘内容",
     "静态页 15 条含公告关键词链接；唯一 INC 通过项为'公开招聘环卫保洁工作人员的公告'，被 NON_FORMAL_TITLE 正确拦截（非正式编制）",
     "从 sources.yaml 删除"),
    ("花都区-通知公告", "c-无招聘内容",
     "静态页 9 条含公告关键词链接全为征求意见/名单公示/听证会/送达公告，无人员招聘",
     "从 sources.yaml 删除"),
    ("全国事业单位招聘网", "a-已接入跳转目标",
     "首页 1046 字节为 meta refresh 跳转壳；真实列表 /qgsydw/recruit/insrecruit/index.html 实测 23 条 INC 通过（多为外省公告，trusted=false 不自动认定广州）",
     "url/list_url 改为 https://www.qgsydw.com/qgsydw/recruit/insrecruit/index.html；trusted=false 保持（全国汇总非广州专属）"),
    ("广东省公务员考试录用管理系统", "c-无招聘内容",
     "8769 字节考生报名系统首页，0 条链接，为报名入口而非公告列表",
     "从 sources.yaml 删除"),
    ("广东省公务员考试公告列表", "a-已接入 onclick",
     "静态页已含'广东省2027年考试录用公务员公告'，但 URL 藏在 onclick=openLinkWindow('...')，href=javascript:; 被旧过滤丢弃",
     "list_links 增加 onclick 绝对 URL 解析；实测 0→1 条；content_type 改 html_list"),
]

log = []
for name, cat, reason, action in DEC:
    s = by.get(name)
    if not s:
        log.append((name, cat, reason, action, "来源已不存在"))
        continue
    done = ""
    if action.startswith("从 sources.yaml 删除"):
        srcs.remove(s)
        done = "已删除"
    elif "海珠区" in name:
        s["url"] = s["list_url"] = "https://www.haizhu.gov.cn/postmeta/i/3151.json"
        s["content_type"] = "api_json"
        s["test_status"] = "T4(a)：静态页 zpxx/index.html 实测 0 条（JS 拉取接口），改接官方 JSON 接口 postmeta/i/3151.json（招聘信息栏目），api_json_links 实测 72 条"
        s["last_tested"] = today
        done = "已改 JSON 接口并接入 api_json_links"
    elif "全国事业单位" in name:
        s["url"] = s["list_url"] = "https://www.qgsydw.com/qgsydw/recruit/insrecruit/index.html"
        s["content_type"] = "html_list"
        s["test_status"] = "T4实测：meta refresh→真实招聘公告列表，INC通过23条（trusted=false，全国汇总）"
        s["last_tested"] = today
        done = "已改 url/list_url"
    elif "公务员考试公告列表" in name:
        s["content_type"] = "html_list"
        s["test_status"] = "T4实测：onclick=openLinkWindow 静态链接，INC通过1条"
        s["last_tested"] = today
        done = "已改 content_type；list_links 已支持 onclick"
    elif "人事考试局" in name:
        s["test_status"] = "T4实测：JS/接口渲染，接口未定位，未验证（不计入正常）"
        s["last_tested"] = today
        done = "已如实标注"
    log.append((name, cat, reason, action, done))
    print("%-28s [%s] %s → %s" % (name, cat, action[:60], done))

open(P, "w", encoding="utf-8").write(yaml.safe_dump(S, allow_unicode=True, sort_keys=False))
json.dump([{"name": a, "category": b, "reason": c, "action": d, "result": e} for a, b, c, d, e in log],
          open(os.path.join(ROOT, "reports", "t4_decisions.json"), "w", encoding="utf-8"),
          ensure_ascii=False, indent=1)
print("\n剩余来源数", len(srcs))
