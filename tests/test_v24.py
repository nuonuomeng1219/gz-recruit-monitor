# -*- coding: utf-8 -*-
"""V2.4 回归测试（unittest 风格，会被 run_tests.py 自动发现）"""
import os, sys, tempfile, datetime as dt, unittest
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import rules as R
import main as M
from signup_status import signup_range, signup_status, is_open, add_signup_deadline
import dashboard as D

d = dt.date
PROFILE = dict(confirmed_fields=["education", "graduation_year", "political_status", "fresh_graduate",
                                 "gender", "degree", "has_bachelor_degree", "work_years"],
               education="本科", graduation_year=2022, political_status="群众", fresh_graduate=False,
               gender="女", degree="学士", has_bachelor_degree=True, work_years=2)


def rec(unit, **kw):
    r = {"职位代码": "1", "招录机关": unit, "职位名称": "一级科员", "招考人数": "1", "学历": "本科及以上",
         "学位": "学士", "本科专业名称及代码": "环境工程(B082602)", "政治面貌": "不限", "是否限应届毕业生": "否",
         "工作经历": "无", "性别": "不限"}
    r.update(kw)
    return r


def judge(r):
    return R.judge_position(r, title="广东省2027年考试录用公务员公告", announcement_text="", src={}, profile=PROFILE,
                            official_position_table=True)


class TestSignup(unittest.TestCase):
    def test_range_real_evidence(self):
        s, e, _ = signup_range("报名时间2026年11月2日9︰00至6日16︰00")
        self.assertEqual((s, e), (d(2026, 11, 2), d(2026, 11, 6)))

    def test_range_variants(self):
        self.assertEqual(signup_range("报名时间：2026年10月28日至11月3日")[1], d(2026, 11, 3))
        self.assertEqual(signup_range("报名时间2026年12月28日至2027年1月3日")[1], d(2027, 1, 3))
        self.assertEqual(signup_range("报名时间2026年11月28日至3日")[1], d(2026, 12, 3))
        self.assertIsNone(signup_range("报名时间2026年11月8日至11月6日")[1])

    def test_status_and_is_open(self):
        dates = {"报名开始": {"date": "2026-11-02"}, "笔试日期": {"date": "2026-12-06"}}
        self.assertEqual(signup_status(dates, None, d(2026, 12, 18))[0], "已截止(推断)")
        self.assertEqual(signup_status(dates, "2026-12-20", d(2026, 12, 18))[0], "报名中")
        self.assertFalse(is_open({"报名开始": {"date": "2026-12-10"}}, None, d(2026, 12, 18)))

    def test_main_extract_dates_real(self):          # 接入 main.extract_dates 后能得到报名截止
        out = M.extract_dates("二、报名时间2026年11月2日9︰00至6日16︰00。三、笔试时间2026年12月6日14∶00—15∶30")
        self.assertEqual(out["报名截止"]["date"], "2026-11-06")
        self.assertEqual(M.effective_deadline(out), "2026-11-06")

    def test_is_live_2027_province_closed(self):
        it = {"year": 2027, "deadline": None, "dates": {"报名开始": {"date": "2026-11-02"}, "笔试日期": {"date": "2026-12-06"}}}
        M.TODAY = d(2026, 12, 18)
        self.assertFalse(M.is_live(it))


class TestTerritory(unittest.TestCase):
    def setUp(self):
        R.LOCATION_MODE = "org_territory"

    def test_gz_city_org_is_L1_and_main(self):
        r = judge(rec("广州市生态环境局"))
        self.assertEqual(r["location_evidence"]["level"], "L1")
        self.assertEqual(r["list"], "main", r.get("pending_reasons"))
        self.assertTrue(any("属地判定" in f for f in r["flags"]))

    def test_gz_district_org_is_L1(self):
        self.assertEqual(judge(rec("广州市从化区城市管理和综合执法局"))["location_evidence"]["level"], "L1")

    def test_provincial_and_central_stay_candidate(self):
        for u in ("广东省监狱管理局", "广东省水利厅", "广州海关"):
            r = judge(rec(u))
            self.assertIn(r["location_evidence"]["level"], ("L3", "L0"), u)
            self.assertNotEqual(r["list"], "main", u)

    def test_other_city_out(self):
        self.assertEqual(judge(rec("深圳市南山区住房和建设局"))["location_evidence"]["level"], "OUT")

    def test_strict_mode_reverts(self):
        R.LOCATION_MODE = "strict"
        try:
            r = judge(rec("广州市生态环境局"))
            self.assertEqual(r["location_evidence"]["level"], "L2")
            self.assertNotEqual(r["list"], "main")
        finally:
            R.LOCATION_MODE = "org_territory"


class TestProfile(unittest.TestCase):
    def test_work_years_confirmed(self):
        R.LOCATION_MODE = "org_territory"
        self.assertEqual(judge(rec("广州市生态环境局", 工作经历="2年以上"))["list"], "main")
        r3 = judge(rec("广州市生态环境局", 工作经历="3年以上"))
        self.assertIn("工作年限不符", r3["other_hard_fail"] + [r3.get("reason", "")])
        self.assertNotEqual(r3["list"], "main")

    def test_fresh_only_excluded_for_2022(self):
        r = judge(rec("广州市生态环境局", **{"是否限应届毕业生": "限2027届高校毕业生"}))
        self.assertNotEqual(r["list"], "main")

    def test_party_member_excluded(self):
        r = judge(rec("广州市生态环境局", 政治面貌="中共党员"))
        self.assertNotEqual(r["list"], "main")


class TestPushAndDashboard(unittest.TestCase):
    def test_push_levels_default(self):
        self.assertEqual(set(M.PUSH_LEVELS), {"exact", "class"})

    def test_build_view_has_main_all(self):
        it = {"title": "t", "url": "u", "kind": "match", "year": 2026, "main": [{"unit": "广州市生态环境局", "job": "x", "level": "exact"}],
              "gz_candidates": [], "pending": [], "excluded": [], "stats": {}, "dates": {}}
        v = M.build_view({"u": it})
        self.assertEqual(len(v["main_all"]), 1)

    def test_dashboard_l3_not_ranked(self):
        c = lambda unit, loc, y: dict(unit=unit, job="一级科员", num=1, level="exact", location_evidence_level=loc,
                                      other_hard_fail="", year=y, url="u", title="t")
        view = dict(its=[], jobs=[], pending=[], excluded=[], trend=[],
                    gz_candidates=[c("广州市生态环境局", "L2", 2026), c("广东省监狱管理局", "L3", 2026)])
        out = os.path.join(tempfile.mkdtemp(), "i.html")
        info = D.render_dashboard(view, {}, out, today=d(2026, 12, 18))
        self.assertEqual(info["library"], 1)
        self.assertIn("地点待核实", open(out, encoding="utf-8").read())

    def test_dashboard_main_all(self):
        m = dict(unit="广州市生态环境局", job="番禺环境监测站一级科员", num=1, level="exact", year=2026, url="u")
        view = dict(its=[], jobs=[], pending=[], excluded=[], trend=[], gz_candidates=[], main_all=[m, {**m, "year": 2027}])
        out = os.path.join(tempfile.mkdtemp(), "i.html")
        info = D.render_dashboard(view, {}, out, today=d(2026, 12, 18))
        self.assertEqual((info["library"], info["tierA"]), (1, 1))


if __name__ == "__main__":
    unittest.main()
