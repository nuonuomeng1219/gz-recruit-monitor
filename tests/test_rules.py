# -*- coding: utf-8 -*-
"""V2.2 执行单第六节：规则层自动化回归测试。"""
import sys, os, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import rules as R

PROFILE = {"education": "本科", "graduation_year": 2022, "fresh_graduate": False,
           "political_status": "群众",
           "confirmed_fields": ["education", "graduation_year", "political_status", "fresh_graduate"]}


def base_rec(**kw):
    rec = {"招考单位": "广州市生态环境局", "招考职位": "花都环境监测站一级科员",
           "职位代码": "1010333", "本科专业名称及代码": "环境工程(B082602)",
           "研究生专业名称及代码": "环境科学与工程(A0830)",
           "学历": "本科以上", "学位": "不限", "考区": "广州", "工作地点": "广州市花都区",
           "是否限应届毕业生报考": "否", "其他要求": ""}
    rec.update(kw)
    return rec


class TestMajorCatalog(unittest.TestCase):
    """专业代码测试：目录版本+代码体系隔离。"""
    def test_gd_B082602_exact(self):
        m = R.match_major("B082602", "GD_CIVIL_2025")
        self.assertEqual(m["level"], "exact"); self.assertEqual(m["code"], "B082602")
        self.assertIn("2025", m["version"])

    def test_gd_B0826_class(self):
        m = R.match_major("B0826", "GD_CIVIL_2025")
        self.assertEqual(m["level"], "class"); self.assertEqual(m["code"], "B0826")

    def test_moe_082502_exact(self):
        m = R.match_major("082502", "MOE_2025")
        self.assertEqual(m["level"], "exact"); self.assertEqual(m["code"], "082502")

    def test_moe_0825_class(self):
        m = R.match_major("0825", "MOE_2025")
        self.assertEqual(m["level"], "class"); self.assertEqual(m["code"], "0825")

    def test_moe_0826_not_env(self):
        for t in ["0826", "082602T", "生物医学工程类(0826)"]:
            m = R.match_major(t, "MOE_2025")
            self.assertNotIn(m["level"], ("exact", "class"), f"{t} 被误判为环境工程")

    def test_no_bare_082602_cross_catalog(self):
        # 严禁把裸 0826/082602 无条件视为环境工程
        self.assertNotIn(R.match_major("082602", "GD_CIVIL_2025")["level"], ("exact", "class"))
        self.assertNotIn(R.match_major("B082602", "MOE_2025")["level"], ("exact", "class"))
        self.assertNotIn(R.match_major("082502", "GD_CIVIL_2025")["level"], ("exact", "class"))

    def test_graduate_A_code_not_hit(self):
        m = R.match_major("环境科学与工程(A0830),环境工程硕士（专业硕士）(A084201)", "GD_CIVIL_2025")
        self.assertNotEqual(m["level"], "exact")
        self.assertIn(m["level"], ("pending", "none"))

    def test_gongxue_upper_scope(self):
        m = R.match_major("工学类", "GD_CIVIL_2025")
        self.assertEqual(m["level"], "upper")
        self.assertIn("需按公告目录核验", m["note"])

    def test_name_exact_but_not_graduate(self):
        self.assertEqual(R.match_major("环境工程", "GD_CIVIL_2025")["level"], "exact")
        self.assertNotEqual(R.match_major("环境工程硕士(A084201)", "GD_CIVIL_2025")["level"], "exact")


class TestFreshGraduate(unittest.TestCase):
    """毕业年份与应届测试。"""
    def test_limit_2022_not_excluded_by_year(self):
        s = R.fresh_status("限2022届毕业生", profile=PROFILE)
        self.assertNotEqual(s["status"], "不符合")
        self.assertIn("不因年份本身排除", s["note"])
        self.assertTrue(s["evidence"])

    def test_limit_2026_excluded(self):
        self.assertEqual(R.fresh_status("限2026届", profile=PROFILE)["status"], "不符合")

    def test_limit_fresh_excluded(self):
        self.assertEqual(R.fresh_status("限应届毕业生", profile=PROFILE)["status"], "不符合")

    def test_no_limit_not_excluded(self):
        for t in ["不限应届", "应届及往届均可", ""]:
            self.assertEqual(R.fresh_status(t, profile=PROFILE)["status"], "符合", t)

    def test_probation_period_pending(self):
        s = R.fresh_status("2022届及择业期内毕业生", profile=PROFILE)
        self.assertEqual(s["status"], "待核实")
        self.assertTrue(s["evidence"])

    def test_fresh_column_no(self):
        s = R.fresh_status("", rec={"是否限应届毕业生报考": "否"}, profile=PROFILE)
        self.assertEqual(s["status"], "符合")


class TestPolitical(unittest.TestCase):
    """政治面貌测试。"""
    def test_ccp_member_excluded(self):
        self.assertEqual(R.political_status({"政治面貌": "中共党员"}, PROFILE)["status"], "不符合")

    def test_member_preferred_not_excluded(self):
        self.assertEqual(R.political_status({"其他要求": "中共党员优先"}, PROFILE)["status"], "符合")

    def test_mass_or_member_ok(self):
        self.assertEqual(R.political_status({"政治面貌": "群众或中共党员"}, PROFILE)["status"], "符合")

    def test_unlimited_ok(self):
        self.assertEqual(R.political_status({"政治面貌": "不限"}, PROFILE)["status"], "符合")
        self.assertEqual(R.political_status({}, PROFILE)["status"], "符合")

    def test_complex_remark_keeps_evidence(self):
        s = R.political_status({"备注": "限中共党员（含预备党员）"}, PROFILE)
        self.assertEqual(s["status"], "不符合")
        self.assertIn("党员", s["evidence"])


class TestWorkLocation(unittest.TestCase):
    """地点测试：绝不使用考区。"""
    def test_gz_ok(self):
        self.assertEqual(R.work_location_status({"工作地点": "广州市天河区"})["status"], "确认广州")

    def test_foshan_with_gz_exam_area_excluded(self):
        self.assertEqual(R.work_location_status({"工作地点": "佛山", "考区": "广州"})["status"], "排除")

    def test_only_exam_area_pending(self):
        self.assertEqual(R.work_location_status({"考区": "广州"})["status"], "待核实")

    def test_provincial_hq_elsewhere_but_job_in_gz(self):
        self.assertEqual(R.work_location_status({"单位": "广东省生态环境厅（总部广州）", "工作地点": "广州"})["status"], "确认广州")

    def test_unit_in_gz_but_dispatched_outside(self):
        self.assertEqual(R.work_location_status({"单位": "广州市某局", "派驻地点": "深圳"})["status"], "排除")

    def test_assume_gz_requires_evidence(self):
        self.assertEqual(R.work_location_status({}, {"assume_gz_if_missing": True})["status"], "待核实")
        self.assertEqual(R.work_location_status({}, {"assume_gz_if_missing": True, "assume_gz_evidence": "已核实该栏目全部岗位在广州"})["status"], "确认广州")


class TestEmployment(unittest.TestCase):
    """编制测试。"""
    def test_confirmed_bianzhi(self):
        for t in ["纳入事业单位编制管理", "招聘事业编制人员"]:
            self.assertEqual(R.employment_status(text=t)["status"], "事业编制已确认", t)

    def test_non_formal(self):
        for t in ["编外人员招聘", "合同制", "劳务派遣", "政府聘员", "政府购买服务"]:
            self.assertEqual(R.employment_status(text=t)["status"], "非正式编制", t)

    def test_vague_pending(self):
        s = R.employment_status(text="公开招聘事业单位工作人员")
        self.assertEqual(s["status"], "编制待核实")

    def test_civil_service_position_table(self):
        s = R.employment_status(title="广东省2026年考试录用公务员公告", official_position_table=True)
        self.assertEqual(s["status"], "公务员")


class TestTargetScope(unittest.TestCase):
    """医院/教师排除测试（执行单 P0-5，用户重点强调）。"""
    def test_hospital_all_roles_excluded(self):
        for job in ["行政岗", "科研岗", "医技岗", "后勤管理岗", "护士"]:
            s = R.target_scope(unit="广州市第一人民医院", job=job, title="公开招聘公告")
            self.assertEqual(s["status"], "excluded", job)
            self.assertEqual(s["exclusion_reason"], "医院/医疗机构招聘（整类排除）")
            self.assertEqual(s["level"], "announcement")

    def test_medical_institutions_by_title(self):
        for u in ["某附属医院", "妇幼保健院", "社区卫生服务中心", "卫生院"]:
            self.assertEqual(R.target_scope(unit=u, job="办公室科员")["status"], "excluded")

    def test_teacher_positions_excluded(self):
        for u, j in [("广州大学", "专任教师"), ("某中学", "学科教师"), ("某幼儿园", "幼儿教师"), ("某高校", "讲师")]:
            s = R.target_scope(unit=u, job=j, title="公开招聘公告")
            self.assertEqual(s["status"], "excluded", j)
            self.assertEqual(s["exclusion_reason"], "教师/教学岗位（岗位排除）")

    def test_school_non_teacher_kept(self):
        for j in ["实验技术岗", "工程技术岗", "行政管理岗", "独立科研技术岗"]:
            s = R.target_scope(unit="广州大学", job=j, title="公开招聘公告")
            self.assertEqual(s["status"], "in_scope", j)
            self.assertTrue(s["needs_duty_check"])

    def test_research_institute_not_excluded_by_affiliation(self):
        s = R.target_scope(unit="省生态环境监测中心", job="监测技术岗",
                           title="（与某高校共建）公开招聘公告")
        self.assertEqual(s["status"], "in_scope")

    def test_judge_position_hospital_goes_to_excluded(self):
        d = R.judge_position(base_rec(招考单位="广州市第一人民医院", 招考职位="行政岗"),
                             title="公开招聘公告", profile=PROFILE, catalog="GD_CIVIL_2025",
                             official_position_table=True)
        self.assertFalse(d["eligible"]); self.assertEqual(d["list"], "excluded")
        self.assertEqual(d["exclusion_reason"], "医院/医疗机构招聘（整类排除）")

    def test_judge_position_school_teacher_excluded(self):
        d = R.judge_position(base_rec(招考单位="广州大学", 招考职位="专任教师"),
                             title="公开招聘公告", profile=PROFILE, catalog="GD_CIVIL_2025")
        self.assertFalse(d["eligible"])
        self.assertEqual(d["exclusion_reason"], "教师/教学岗位（岗位排除）")

    def test_judge_position_school_tech_continues(self):
        d = R.judge_position(base_rec(招考单位="广州大学", 招考职位="实验技术岗", 学位="不限"),
                             title="公开招聘公告", profile=PROFILE, catalog="GD_CIVIL_2025",
                             official_position_table=True)
        self.assertEqual(d["target_scope_status"], "in_scope")
        self.assertTrue(d["eligible"])


class TestJudgePosition(unittest.TestCase):
    """综合判定：只把逐项通过的岗位放入主列表。"""
    def test_full_pass(self):
        d = R.judge_position(base_rec(), title="广东省2026年考试录用公务员公告",
                             profile=PROFILE, catalog="GD_CIVIL_2025", official_position_table=True)
        self.assertTrue(d["eligible"]); self.assertEqual(d["list"], "main")
        self.assertEqual(d["level"], "exact"); self.assertEqual(d["employment_status"], "公务员")
        self.assertEqual(d["work_location_status"], "确认广州")

    def test_missing_work_location_pending(self):
        # V2.4 默认 org_territory；此用例验证 V2.3 严格口径，显式固定 strict
        rec = base_rec(); rec.pop("工作地点")
        d = R.judge_position(rec, profile=PROFILE, catalog="GD_CIVIL_2025",
                             official_position_table=True, location_mode="strict")
        self.assertFalse(d["eligible"]); self.assertEqual(d["list"], "pending")

    def test_bianzhi_pending_not_in_main(self):
        d = R.judge_position(base_rec(), title="事业单位公开招聘工作人员公告",
                             text="公开招聘工作人员", profile=PROFILE,
                             catalog="GD_CIVIL_2025", official_position_table=False)
        self.assertFalse(d["eligible"]); self.assertEqual(d["employment_status"], "编制待核实")

    def test_unknown_work_years_pending(self):
        rec = base_rec(**{"工作经历": "3年以上工作经验"})
        d = R.judge_position(rec, profile=PROFILE, catalog="GD_CIVIL_2025", official_position_table=True)
        self.assertFalse(d["eligible"]); self.assertEqual(d["list"], "pending")
        self.assertTrue(any("待核实" in f for f in d["flags"]))

    def test_bachelor_degree_pending(self):
        rec = base_rec(学位="学士")
        d = R.judge_position(rec, profile=PROFILE, catalog="GD_CIVIL_2025", official_position_table=True)
        self.assertFalse(d["eligible"]); self.assertEqual(d["list"], "pending")


if __name__ == "__main__":
    unittest.main(verbosity=2)
