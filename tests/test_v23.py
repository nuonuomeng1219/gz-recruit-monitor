# -*- coding: utf-8 -*-
"""V2.3 新增功能的验证测试：地点证据等级、公告重处理、条件隔离、统计解耦。

这些用例是为验证 V2.3 实际改动的逻辑而写，不是单纯增加测试数量。
"""
import sys, os, json, tempfile, shutil, unittest
from unittest import mock
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import main as M
import rules as R
from test_main import mk_item


def _rec(**kw):
    d = {"招录机关": "广州市生态环境局", "职位名称": "一级科员", "职位代码": "G01",
         "本科专业名称及代码": "环境工程(B082602)", "学历": "本科"}
    d.update(kw)
    return d


class TestLocationEvidence(unittest.TestCase):
    """执行单第三节：L1/L2/L3/L0/OUT；考区绝不作为工作地点。"""
    def test_explicit_work_location_is_L1(self):
        loc = R.work_location_evidence(_rec(**{"工作地点": "广州市天河区"}))
        self.assertEqual(loc["level"], "L1")
        self.assertIn("工作地点", loc["evidence_text"])

    def test_exam_area_alone_is_L0(self):
        # V2.5 起默认模式下考区参与判定（见 test_v25）；本用例固定验证 strict 旧口径
        loc = R.work_location_evidence({"考区": "广州", "招录机关": "某单位"}, location_mode="strict")
        self.assertEqual(loc["level"], "L0")
        self.assertTrue(any("不是工作地点" in c for c in loc["clues"]))

    def test_gz_org_name_is_L2_not_main(self):
        # V2.4 默认 org_territory；此用例验证 V2.3 严格口径下机关名仅为 L2，显式固定 strict
        loc = R.work_location_evidence(_rec(), location_mode="strict")
        self.assertEqual(loc["level"], "L2")
        self.assertTrue(R.is_gz_candidate(loc))
        d = R.judge_position(_rec(), title="广东省考试录用公务员公告", announcement_text="",
                             src={}, profile=M.P, catalog="GD_CIVIL_2025",
                             official_position_table=True, source_type="公务员",
                             location_mode="strict")
        self.assertEqual(d["list_detail"], "广州候选待核实")
        self.assertNotEqual(d["list"], "main")
        self.assertTrue(d["gz_candidate"])

    def test_provincial_org_is_L3(self):
        loc = R.work_location_evidence(_rec(招录机关="广东省生态环境厅"))
        self.assertEqual(loc["level"], "L3")
        self.assertTrue(R.is_gz_candidate(loc))

    def test_other_city_org_is_OUT(self):
        loc = R.work_location_evidence(_rec(招录机关="深圳市生态环境局"))
        self.assertEqual(loc["level"], "OUT")
        self.assertFalse(R.is_gz_candidate(loc))

    def test_exam_area_with_gz_org_stays_L2(self):
        """L2 依据机关名称，不因新增考区字段升级为 L1（V2.3 严格口径）。"""
        loc = R.work_location_evidence(_rec(**{"考区": "广州"}), location_mode="strict")
        self.assertEqual(loc["level"], "L2")


class TestRebuild(unittest.TestCase):
    """执行单第五节：版本变化不跳过、零发送、状态与人工确认不丢。"""
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.patches = [
            mock.patch.object(M, "DOCS", os.path.join(self.tmp, "docs")),
            mock.patch.object(M, "CACHE", os.path.join(self.tmp, "cache")),
            mock.patch.object(M, "STATE_DIR", os.path.join(self.tmp, "state")),
            mock.patch.object(M, "STATE_F", os.path.join(self.tmp, "state", "state.json")),
            mock.patch.object(M, "REPORT_DIR", os.path.join(self.tmp, "reports")),
        ]
        for p in self.patches:
            p.start()
        for d in (M.DOCS, M.CACHE, M.STATE_DIR, M.REPORT_DIR):
            os.makedirs(d, exist_ok=True)

    def tearDown(self):
        for p in self.patches:
            p.stop()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _state(self, old):
        s = {"ver": M.STATE_VER, "items": {"https://a.gov.cn/1": old},
             "health": {}, "push_queue": []}
        json.dump(s, open(M.STATE_F, "w", encoding="utf-8"), ensure_ascii=False)
        return s

    def test_needs_reprocess(self):
        self.assertTrue(M.needs_reprocess(mk_item("u", "标题")))          # V2.2 无版本标记
        self.assertFalse(M.needs_reprocess({"code_ver": M.CODE_VER}))     # 已按 V2.3 处理
        self.assertFalse(M.needs_reprocess({"skip": True}))

    def test_merge_item_preserves_history(self):
        old = mk_item("u", "旧标题", pushed=True, reminded=[3, 1], cancelled=False,
                      linked=True, link_note="已关联", is_update=True, update_kind="公告更新",
                      manual_location_evidence="官方地址证据")
        new = mk_item("u", "新标题", code_ver=M.CODE_VER, gz_candidates=[{"code": "X"}])
        m = M.merge_item(old, new)
        for k in ("pushed", "reminded", "linked", "link_note", "is_update",
                  "update_kind", "manual_location_evidence"):
            self.assertEqual(m[k], old[k], k)
        self.assertEqual(m["title"], "新标题")
        self.assertEqual(m["gz_candidates"], [{"code": "X"}])
        self.assertEqual(m["reprocess_from_ver"], "V2.2及更早（无版本标记）")

    def test_manual_confirmation_replayed_to_L1_main(self):
        old = mk_item("u", "标题", gz_candidates=[{
            "unit": "广州市生态环境局", "job": "一级科员", "code": "G01",
            "location_review_status": "已人工确认", "location_evidence_url": "https://gov.cn/addr",
            "location_evidence_text": "办公地址：广州市天河区", "location_review_log": [{"by": "用户"}],
            "location_evidence_level": "L2"}])
        new = mk_item("u", "标题", code_ver=M.CODE_VER, gz_candidates=[{
            "unit": "广州市生态环境局", "job": "一级科员", "code": "G01",
            "location_evidence_level": "L2", "employment_status": "公务员",
            "target_scope_status": "in_scope", "other_hard_fail": "",
            "final_eligibility_status": "广州候选待核实"}])
        moved = M.apply_manual_confirmations(old, new)
        self.assertEqual(len(moved), 1)
        e = new["main"][0]
        self.assertEqual(e["location_evidence_level"], "L1")
        self.assertEqual(e["location_evidence_url"], "https://gov.cn/addr")
        self.assertEqual(e["location_review_log"], [{"by": "用户"}])
        self.assertFalse(new["gz_candidates"])
        self.assertEqual(new["stats"]["final_main"], 1)

    def test_run_rebuild_sends_nothing_and_writes_diff(self):
        old = mk_item("https://a.gov.cn/1", "广东省2027年考试录用公务员公告",
                      pending=[{"code": "P1"}], pushed=True, reminded=[3])
        self._state(old)
        new = mk_item("https://a.gov.cn/1", "广东省2027年考试录用公务员公告",
                      code_ver=M.CODE_VER, gz_candidates=[{"code": "P1"}], main=[])
        with mock.patch.object(sys, "argv", ["main.py", "--rebuild"]), \
             mock.patch.object(M, "load_sources", return_value=([], [], {})), \
             mock.patch.object(M, "process", return_value=new) as proc, \
             mock.patch.object(M, "push") as push, \
             mock.patch.object(M, "render_outputs"):
            M.main()
        self.assertEqual(push.call_count, 0)
        self.assertTrue(proc.call_args.kwargs.get("cache_only"))
        st = json.load(open(M.STATE_F, encoding="utf-8"))
        it = st["items"]["https://a.gov.cn/1"]
        self.assertTrue(it["pushed"])
        self.assertEqual(it["reminded"], [3])
        self.assertEqual(it["code_ver"], M.CODE_VER)
        self.assertEqual(len(it["gz_candidates"]), 1)
        self.assertEqual(st["last_rebuild"]["push_sent"], 0)
        self.assertTrue(os.path.exists(os.path.join(M.REPORT_DIR, "重建差异报告.md")))
        d = json.load(open(os.path.join(M.REPORT_DIR, "重建差异报告.json"), encoding="utf-8"))
        self.assertEqual(d["push_sent"], 0)
        self.assertEqual(d["rebuilt"], 1)

    def test_reprocess_pending_sends_nothing(self):
        old = mk_item("https://a.gov.cn/1", "待核实公告", pending=[{"code": "P1"}])
        self._state(old)
        new = mk_item("https://a.gov.cn/1", "待核实公告", code_ver=M.CODE_VER,
                      gz_candidates=[{"code": "P1"}])
        with mock.patch.object(sys, "argv", ["main.py", "--reprocess-pending"]), \
             mock.patch.object(M, "load_sources", return_value=([], [], {})), \
             mock.patch.object(M, "process", return_value=new), \
             mock.patch.object(M, "push") as push, \
             mock.patch.object(M, "render_outputs"):
            M.main()
        self.assertEqual(push.call_count, 0)
        st = json.load(open(M.STATE_F, encoding="utf-8"))
        self.assertEqual(st["last_rebuild"]["mode"], "pending")

    def test_known_url_not_permanently_skipped(self):
        """正常运行时，版本过期的已知 URL 必须按最新代码重新判定。"""
        old = mk_item("https://a.gov.cn/1", "公告", pushed=True)
        self._state(old)
        new = mk_item("https://a.gov.cn/1", "公告", code_ver=M.CODE_VER)
        src = {"name": "测试来源", "url": "https://a.gov.cn/list", "content_type": "html_list",
               "type": "公务员", "trusted": True, "level": "省级", "region": "广东省"}
        with mock.patch.object(sys, "argv", ["main.py", "--baseline"]), \
             mock.patch.object(M, "load_sources", return_value=([src], [], {})), \
             mock.patch.object(M, "get", return_value="<html></html>"), \
             mock.patch.object(M, "list_links", return_value=[("公告", "https://a.gov.cn/1")]), \
             mock.patch.object(M, "process", return_value=new) as proc, \
             mock.patch.object(M, "push") as push, \
             mock.patch.object(M, "render_outputs"):
            M.main()
        self.assertEqual(proc.call_count, 1)
        self.assertEqual(push.call_count, 0)
        st = json.load(open(M.STATE_F, encoding="utf-8"))
        self.assertTrue(st["items"]["https://a.gov.cn/1"]["pushed"])


class TestConditionIsolation(unittest.TestCase):
    """执行单第六节：公告级文本不得污染岗位行。"""
    MIXED = ("本次公开招聘部分岗位为编外聘用，部分岗位为事业编制。"
             "广州市岗位限应届毕业生报考，深圳市岗位不限应届。")

    def test_global_decl_required(self):
        g, note = R.global_conditions(self.MIXED)
        self.assertEqual(g, "")
        self.assertIn("未套用", note)
        g2, _ = R.global_conditions("本公告所有岗位统一要求本科以上学历。部分岗位编外。")
        self.assertIn("所有岗位", g2)

    def test_condition_scope_prefers_row(self):
        cs = R.condition_scope(_rec(), global_text="")
        self.assertIn("环境工程", cs["row_text"])
        self.assertEqual(cs["global_text"], "")

    def test_rows_not_polluted_by_announcement(self):
        a = R.judge_position(_rec(**{"工作地点": "广州市天河区"}),
                             title="公开招聘公告", announcement_text=self.MIXED,
                             src={}, profile=M.P, catalog="GD_CIVIL_2025",
                             official_position_table=False, source_type="事业单位")
        b = R.judge_position(_rec(**{"工作地点": "深圳市福田区"}),
                             title="公开招聘公告", announcement_text=self.MIXED,
                             src={}, profile=M.P, catalog="GD_CIVIL_2025",
                             official_position_table=False, source_type="事业单位")
        # 同一份混合公告，岗位行按各自"工作地点"字段得出不同地点结论
        self.assertEqual(a["location_evidence"]["level"], "L1")
        self.assertEqual(b["location_evidence"]["level"], "OUT")
        self.assertEqual(a["condition_scope_note"], b["condition_scope_note"])
        self.assertNotIn("公告全局", a["pending_reason"])


class TestStatsIndependence(unittest.TestCase):
    """执行单第四节：专业匹配统计不受地点与最终资格影响。"""
    def test_major_stats_survive_missing_location(self):
        """地点未确认（L0）且最终不可报，专业精确匹配仍应被计数。"""
        rec = _rec()
        d = R.judge_position(rec, title="公告", announcement_text="", src={},
                             profile=M.P, catalog="GD_CIVIL_2025",
                             official_position_table=True, source_type="公务员",
                             location_mode="strict")
        self.assertEqual(d["major_match_level"], "exact")
        self.assertNotEqual(d["final_eligibility_status"], "确认符合")
        self.assertNotEqual(d["list"], "main")
        # 统计层使用该字段独立累加，不依赖 eligible
        self.assertEqual(d["level"], "exact")

    def test_trend_carries_major_counts_without_L1(self):
        it = mk_item("u", "公告", kind="silent", parsed=True,
                     stats={"gz": 0, "env": 1, "exact": 3, "class": 2, "upper": 0, "any": 0,
                            "medical": 0, "teacher": 0, "nonformal": 0, "bianzhi_pending": 0,
                            "attach_ok": 1, "attach_failed": 0,
                            "major_exact": 3, "major_class": 2, "loc_L1": 0,
                            "loc_L2": 0, "loc_L3": 0, "loc_L0": 5, "loc_OUT": 0,
                            "final_main": 0})
        view = M.build_view({"u": it})
        self.assertEqual(view["jobs"], [])
        (y, t), a = view["trend"][0]
        self.assertEqual(a["fit"], 5)      # 精确3 + 专业类2
        self.assertEqual(a["gz"], 0)       # 地点 L1 为 0
        self.assertEqual(a["main"], 0)     # 最终可报为 0，但不影响 fit


if __name__ == "__main__":
    unittest.main()
