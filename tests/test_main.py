# -*- coding: utf-8 -*-
"""V2.2 执行单第六节：主程序层自动化回归测试。"""
import sys, os, json, tempfile, shutil, unittest
from unittest import mock
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import main as M
import pandas as pd


def mk_item(url, title, unit="", year=2024, kind="notice", **kw):
    it = {"title": title, "url": url, "source": "测试来源", "trusted": True, "year": year,
          "type": "公务员", "kind": kind, "main": [], "pending": [], "excluded": [],
          "unparsed": [], "parsed": False, "checked": "2026-12-18", "unit": unit,
          "stats": {"gz": 0, "env": 0, "exact": 0, "class": 0, "upper": 0, "any": 0,
                    "medical": 0, "teacher": 0, "nonformal": 0, "bianzhi_pending": 0,
                    "attach_ok": 0, "attach_failed": 0}}
    it.update(kw)
    return it


class TestDedup(unittest.TestCase):
    """同名公告但不同单位/年份/批次不得错误合并。"""
    def test_same_title_different_url_not_merged(self):
        # V2.4 T5：dedup_key 为复合键，不按标题去重（防止误删不同批次）；
        # 同标题不同官方 URL 的两条公告各自保留，只在趋势统计里按标题+年份去重。
        items = {"u1": mk_item("https://a.gov.cn/1", "公开招聘公告", "甲单位", 2024),
                 "u2": mk_item("https://b.gov.cn/2", "公开招聘公告", "乙单位", 2024)}
        its = M.build_view(items)["its"]
        self.assertEqual(len(its), 2)
        self.assertNotEqual(M.dedup_key(items["u1"]), M.dedup_key(items["u2"]))

    def test_same_title_different_year_not_merged(self):
        items = {"u1": mk_item("https://a.gov.cn/1", "公开招聘公告", "甲单位", 2024),
                 "u2": mk_item("https://a.gov.cn/2", "公开招聘公告", "甲单位", 2025)}
        self.assertEqual(len(M.build_view(items)["its"]), 2)

    def test_dedup_key_differs_by_batch(self):
        a = M.dedup_key({"url": "https://a/x", "unit": "A", "year": 2024, "title": "2024年第一批公开招聘公告"})
        b = M.dedup_key({"url": "https://a/x", "unit": "A", "year": 2024, "title": "2024年第二批公开招聘公告"})
        self.assertNotEqual(a, b)

    def test_same_key_deduped(self):
        a = M.dedup_key({"url": "https://a/x", "unit": "A", "year": 2024, "title": "公开招聘公告"})
        self.assertEqual(a, M.dedup_key({"url": "https://a/x", "unit": "A", "year": 2024, "title": "公开招聘公告"}))


class TestUpdates(unittest.TestCase):
    """报名延期/岗位取消/更正公告必须更新原记录。"""
    def setUp(self):
        self.items = {"u1": mk_item("u1", "广东省2026年考试录用公务员公告", "省考", 2026,
                                    deadline="2026-01-10", reminded=[3])}

    def test_supplement_linked(self):
        ok, note = M.link_update(self.items, {"title": "关于广东省2026年考试录用公务员公告的补充公告", "url": "u2", "text": ""})
        self.assertTrue(ok)
        self.assertEqual(len(self.items["u1"]["updates"]), 1)
        self.assertEqual(self.items["u1"]["updates"][0]["kind"], "补充")

    def test_delay_updates_deadline_and_reminders(self):
        ok, _ = M.link_update(self.items, {"title": "关于广东省2026年考试录用公务员报名延期的公告",
                                           "url": "u3", "text": "报名截止：2026年2月1日"})
        self.assertTrue(ok)
        self.assertEqual(self.items["u1"]["deadline"], "2026-02-01")
        self.assertEqual(self.items["u1"]["reminded"], [])

    def test_cancel_marks_cancelled(self):
        ok, _ = M.link_update(self.items, {"title": "关于取消广东省2026年考试录用公务员部分岗位的公告",
                                           "url": "u4", "text": ""})
        self.assertTrue(ok)
        self.assertTrue(self.items["u1"]["cancelled"])
        self.assertFalse(M.is_live(self.items["u1"]))

    def test_update_kind_detected(self):
        self.assertTrue(M.UPDATE_KIND.search("关于某公告的更正公告"))


class TestDates(unittest.TestCase):
    """日期提取不得把笔试日期误当报名截止日期。"""
    def test_exam_date_not_deadline(self):
        d = M.extract_dates("笔试时间：2026年3月15日。资格复审：2026年4月1日。")
        self.assertIsNone(M.effective_deadline(d))
        self.assertIn("笔试日期", d)

    def test_real_deadline(self):
        d = M.extract_dates("报名截止：2026年2月1日。笔试时间：2026年3月15日。")
        self.assertEqual(M.effective_deadline(d), "2026-02-01")

    def test_registration_range_start_only(self):
        # V2.4 P0-1：报名区间"X 至 Y"的终点即报名截止日，不再只能识别"报名截止"字样
        d = M.extract_dates("报名时间：2026年1月5日至1月10日。")
        self.assertEqual(d["报名开始"]["date"], "2026-01-05")
        self.assertTrue(d["报名截止"]["from_range"])
        self.assertEqual(M.effective_deadline(d), "2026-01-10")

    def test_dates_have_evidence_and_confidence(self):
        d = M.extract_dates("报名截止：2026年2月1日")
        self.assertIn("evidence", d["报名截止"]); self.assertIn("confidence", d["报名截止"])


class TestAttachments(unittest.TestCase):
    """PDF/DOCX/XLSX 附件分别测试成功和失败路径。"""
    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def p(self, name):
        return os.path.join(self.tmp, name)

    def test_xlsx_success(self):
        p = self.p("ok.xlsx")
        pd.DataFrame([["招考单位", "招考职位", "本科专业名称及代码", "工作地点"],
                      ["广州市生态环境局", "一级科员", "环境工程(B082602)", "广州"]]
                     ).to_excel(p, index=False, header=False)
        recs, st, note = M.parse_attachment(p)
        self.assertEqual(st, "ok"); self.assertTrue(recs)
        self.assertIn("本科专业名称及代码", recs[0])

    def test_xlsx_failure(self):
        p = self.p("bad.xlsx"); open(p, "wb").write(b"not an excel file")
        recs, st, note = M.parse_attachment(p)
        self.assertEqual(st, "failed"); self.assertEqual(recs, [])

    def test_docx_success(self):
        import docx
        p = self.p("ok.docx")
        d = docx.Document(); d.add_paragraph("招聘公告正文")
        t = d.add_table(rows=2, cols=3)
        for i, v in enumerate(["单位名称", "岗位名称", "专业要求"]):
            t.cell(0, i).text = v
        for i, v in enumerate(["广州市生态环境局", "一级科员", "环境工程(B082602)"]):
            t.cell(1, i).text = v
        d.save(p)
        recs, st, note = M.parse_attachment(p)
        self.assertEqual(st, "ok"); self.assertTrue(recs)

    def test_docx_failure(self):
        p = self.p("bad.docx"); open(p, "wb").write(b"broken docx")
        recs, st, note = M.parse_attachment(p)
        self.assertNotEqual(st, "ok")

    def test_pdf_text_success(self):
        import pymupdf
        p = self.p("ok.pdf")
        doc = pymupdf.open(); page = doc.new_page()
        page.insert_text((50, 50), "Guangzhou recruitment position table 2026 " * 12)
        doc.save(p); doc.close()
        recs, st, note = M.parse_attachment(p)
        self.assertIn(st, ("text_only", "ok")); self.assertIn("已提取", note)

    def test_pdf_scan_needs_ocr(self):
        import pymupdf
        p = self.p("blank.pdf")
        doc = pymupdf.open(); doc.new_page(); doc.save(p); doc.close()
        recs, st, note = M.parse_attachment(p)
        self.assertEqual(st, "needs_ocr"); self.assertIn("OCR", note)

    def test_pdf_failure(self):
        p = self.p("bad.pdf"); open(p, "wb").write(b"broken pdf")
        recs, st, note = M.parse_attachment(p)
        self.assertEqual(st, "failed")

    def test_unsupported_type_marked(self):
        p = self.p("x.rar"); open(p, "wb").write(b"x")
        recs, st, note = M.parse_attachment(p)
        self.assertEqual(st, "unsupported"); self.assertIn("暂未解析", note)

    def test_zip_path_traversal_rejected(self):
        import zipfile
        p = self.p("evil.zip")
        with zipfile.ZipFile(p, "w") as z:
            z.writestr("../evil.xlsx", b"x")
        files, st, note = M.safe_zip_tables(p)
        self.assertEqual(files, []); self.assertIn("拒绝不安全路径", note)

    def test_zip_with_excel(self):
        import zipfile
        xp = self.p("inner.xlsx")
        pd.DataFrame([["招考单位", "招考职位", "本科专业名称及代码"],
                      ["广州市生态环境局", "一级科员", "环境工程(B082602)"]]
                     ).to_excel(xp, index=False, header=False)
        zp = self.p("bundle.zip")
        with zipfile.ZipFile(zp, "w") as z:
            z.write(xp, "岗位表.xlsx")
        recs, st, note = M.parse_attachment(zp)
        self.assertEqual(st, "ok"); self.assertTrue(recs)


class TestPushAndBaseline(unittest.TestCase):
    """推送失败不能标记已推送；--baseline 全流程不发送消息。"""
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.patches = [
            mock.patch.object(M, "DOCS", os.path.join(self.tmp, "docs")),
            mock.patch.object(M, "CACHE", os.path.join(self.tmp, "cache")),
            mock.patch.object(M, "STATE_DIR", os.path.join(self.tmp, "state")),
            mock.patch.object(M, "STATE_F", os.path.join(self.tmp, "state", "state.json")),
        ]
        for p in self.patches: p.start()
        for d in (M.DOCS, M.CACHE, M.STATE_DIR): os.makedirs(d, exist_ok=True)

    def tearDown(self):
        for p in self.patches: p.stop()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_push_returns_false_on_biz_failure(self):
        with mock.patch.dict(os.environ, {"PUSHPLUS_TOKEN": "dummy"}):
            with mock.patch.object(M.requests, "post") as post:
                post.return_value = mock.Mock(status_code=200, text='{"code":900,"msg":"token error"}')
                self.assertFalse(M.push("t", "c", allow_send=True))

    def test_push_returns_true_on_success(self):
        with mock.patch.dict(os.environ, {"PUSHPLUS_TOKEN": "dummy"}):
            with mock.patch.object(M.requests, "post") as post:
                post.return_value = mock.Mock(status_code=200, text='{"code":200,"msg":"success"}')
                self.assertTrue(M.push("t", "c", allow_send=True))

    def test_push_uses_https(self):
        with mock.patch.dict(os.environ, {"PUSHPLUS_TOKEN": "dummy"}):
            with mock.patch.object(M.requests, "post") as post:
                post.return_value = mock.Mock(status_code=200, text='{"code":200}')
                M.push("t", "c", allow_send=True)
                self.assertTrue(post.call_args[0][0].startswith("https://"))

    def _run_main(self, argv, push_ret=True):
        job = {"unit": "广州市生态环境局", "job": "一级科员", "code": "101", "num": "1",
               "level": "exact", "flags": [], "major": "环境工程(B082602)", "title": "测试公告",
               "url": "https://a.gov.cn/1", "deadline": None, "source": "测试", "trusted": True,
               "year": 2026, "type": "公务员", "employment_status": "公务员",
               "work_location_status": "确认广州", "catalog": "x", "catalog_version": "2025",
               "matched_code": "B082602", "evidence": {}}
        it = mk_item("https://a.gov.cn/1", "测试公告", "甲单位", 2026, kind="match", main=[job])
        items = {"https://a.gov.cn/1": it}
        view = {"its": [it], "jobs": [job], "pending": [], "excluded": [], "trend": []}
        with mock.patch.object(sys, "argv", argv), \
             mock.patch.object(M, "load_sources", return_value=([], [], {})), \
             mock.patch.object(M, "get", return_value="<html></html>"), \
             mock.patch.object(M, "build_view", return_value=view), \
             mock.patch.object(M, "push", return_value=push_ret) as push:
            json.dump({"ver": M.STATE_VER, "items": items, "health": {}, "push_queue": []},
                      open(M.STATE_F, "w", encoding="utf-8"), ensure_ascii=False)
            M.main()
            state = json.load(open(M.STATE_F, encoding="utf-8"))
            return push, state

    def test_baseline_sends_nothing(self):
        push, state = self._run_main(["main.py", "--baseline"])
        self.assertEqual(push.call_count, 0)
        self.assertTrue(state["items"]["https://a.gov.cn/1"]["pushed"])

    def test_push_failure_not_marked(self):
        push, state = self._run_main(["main.py"], push_ret=False)
        self.assertGreater(push.call_count, 0)
        self.assertNotIn("pushed", state["items"]["https://a.gov.cn/1"])
        self.assertTrue(state["push_queue"])

    def test_check_push_sends_nothing(self):
        with mock.patch.object(sys, "argv", ["main.py", "--check-push"]), \
             mock.patch.object(M, "push") as push:
            M.main()
            self.assertEqual(push.call_count, 0)


class TestSourceConfig(unittest.TestCase):
    """来源配置真实性检查。"""
    def test_sources_have_required_fields(self):
        sources, articles, catalogs = M.load_sources()
        need = ["name", "url", "level", "region", "type", "trusted", "content_type", "last_tested", "test_status"]
        for s in sources:
            for k in need:
                self.assertIn(k, s, f"{s.get('name')} 缺 {k}")
        # V2.4 T4：删除 7 个"200 但 0 条且无招聘内容"来源后剩 18 个，均为真实可解析来源
        self.assertGreaterEqual(len(sources), 18)

    def test_no_assume_gz_without_evidence(self):
        for s in M.load_sources()[0]:
            if s.get("assume_gz_if_missing"):
                self.assertTrue(s.get("assume_gz_evidence"))

    def test_untrusted_sources_marked(self):
        self.assertTrue(any(not s["trusted"] for s in M.load_sources()[0]))

    def test_articles_have_mode(self):
        for a in M.load_sources()[1]:
            self.assertIn(a["mode"], ("archive_list", "detail"))
            self.assertTrue(a.get("official"))


class TestV24T4(unittest.TestCase):
    """V2.4 T4(b)/(a)：放宽标题匹配不得放进导航/非正式编制；onclick 链接可解析。"""
    def test_nav_and_nonformal_still_rejected(self):
        # 执行单 T4(b)：不得放进"政策法规、招聘会"等导航或非正式编制
        html = "".join('<a href="/x/%d">%s</a>' % (i, t) for i, t in enumerate([
            "事业单位公开招聘政策法规专栏", "2026年高校毕业生招聘会通知",
            "招聘信息", "通知公告", "公开招聘环卫保洁工作人员的公告",
            "广州市天河区人民政府公开招聘雇员公告", "编外聘用人员招聘公告",
        ]))
        self.assertEqual(M.list_links(html, "https://a.gov.cn/"), [])
        # 正面：真实招聘公告应通过
        html2 = '<a href="/a/1">广东省2027年考试录用公务员公告</a>'
        self.assertEqual(len(M.list_links(html2, "https://a.gov.cn/")), 1)

    def test_onclick_absolute_url_parsed(self):
        # 广东省公务员考试公告列表页真实结构：href=javascript:; + onclick=openLinkWindow('...')
        html = ("<a href=\"javascript:;\" onclick=\"openLinkWindow('https://www.gdzz.gov.cn/tzgg/content/post_26298.html');\">"
                "广东省2027年考试录用公务员公告</a>")
        out = M.list_links(html, "https://ggfw.hrss.gd.gov.cn/gwyks/anouns.do")
        self.assertEqual(len(out), 1)
        self.assertEqual(out[0][1], "https://www.gdzz.gov.cn/tzgg/content/post_26298.html")
        # 纯 javascript:; 且 onclick 无 URL 的仍不得放行
        self.assertEqual(M.list_links('<a href="javascript:;" onclick="alert(1)">广东省2027年考试录用公务员公告</a>',
                                      "https://a.gov.cn/"), [])


class TestV24T5(unittest.TestCase):
    """V2.4 T5：类型先看标题 + 趋势按标题年份去重并记 also_from（2 个回归测试）。"""
    def test_announcement_type_title_first(self):
        # 党校教研人员公告：来源 type 为"公务员"时仍应按标题判为事业单位
        self.assertEqual(M.announcement_type("省委党校2027年度公开招聘教研人员公告",
                                             {"type": "公务员"}), "事业单位")
        self.assertEqual(M.announcement_type("广东省2027年考试录用公务员公告",
                                             {"type": "事业单位"}), "公务员")
        self.assertEqual(M.announcement_type("某单位集中招聘高校毕业生公告",
                                             {"type": "事业单位"}), "事业单位")  # 兜底

    def test_trend_dedup_by_title_year_with_also_from(self):
        # 同标题同年份、不同官方 URL（复合键不同）：公告列表保留 2 条，趋势只算 1 次，
        # 且另一来源记入 also_from；dedup_key 本身不按标题去重。
        ja = {"unit": "广州市生态环境局", "job": "一级科员", "level": "exact"}
        jb = {"unit": "广州市生态环境局", "job": "二级科员", "level": "class"}
        a = mk_item("https://a.gov.cn/1", "广东省2027年考试录用公务员公告", "甲单位", 2027,
                    kind="match", source="来源甲", main=[ja],
                    stats={"loc_L1": 6, "loc_L2": 4, "loc_L3": 1, "exact": 2})
        b = mk_item("https://b.gov.cn/2", "广东省2027年考试录用公务员公告", "乙单位", 2027,
                    kind="match", source="来源乙", main=[jb],
                    stats={"loc_L1": 50, "loc_L2": 49, "loc_L3": 9, "exact": 9})
        self.assertNotEqual(M.dedup_key(a), M.dedup_key(b))
        v = M.build_view({"u1": a, "u2": b})
        self.assertEqual(len(v["its"]), 2)
        tr = [x for (y, t), x in v["trend"] if y == 2027]
        self.assertEqual(len(tr), 1)
        self.assertEqual(tr[0]["n"], 1)
        self.assertEqual(tr[0]["gz"], 10)          # 重复公告未再次累加
        self.assertIn("来源乙", tr[0].get("also_from", []))
        self.assertEqual(len(v["main_all"]), 2)     # 主列表岗位不被标题去重误删


if __name__ == "__main__":
    unittest.main(verbosity=2)
