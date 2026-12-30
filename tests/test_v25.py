# V2.5 回归：全部用例来自真实数据中发现的问题
import os, sys, datetime as dt, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import rules as R
import main as M


class TestV25(unittest.TestCase):
    def test_bianzhi_wording_from_2026_notice(self):     # 原正则漏掉“事业单位编制人员”
        self.assertTrue(R.FORMAL_BIANZHI.search("获聘人员为事业单位编制人员"))
        self.assertFalse(R.FORMAL_BIANZHI.search(R.BIANZHI_NEG.sub("", "本岗位不纳入事业单位编制")))

    def test_duty_text_is_not_manual_job(self):          # 市容环境卫生监测岗位曾被判“非正式编制”
        rec = {"招聘单位": "广州市城市管理质量监测与应急保障中心", "岗位职责任务": "从事环卫质量监测工作", "岗位等级": "专业技术岗位十一级"}
        self.assertNotEqual(R.employment_status(title="事业单位集中公开招聘公告", rec=rec)["status"], "非正式编制")
        self.assertEqual(R.employment_status(title="某街道环卫工人招聘公告", rec={})["status"], "非正式编制")

    def test_engineering_category_counts(self):          # 工学(B08) 包含环境工程
        self.assertTrue(R.UPPER_SCOPE.search("工学(B08)"))
        self.assertFalse(R.UPPER_SCOPE.search("机械类(B0802)"))

    def test_exam_area(self):
        self.assertEqual(R.area_location({"考区": "广州"}, "广东省生态环境厅", "科员")[0], "广州")
        self.assertEqual(R.area_location({"考区": "阳江"}, "广东省监狱管理局", "阳江监狱二级警长以下")[0], "阳江")
        self.assertEqual(R.area_location({"考区": "广州"}, "广清经济特别合作区广清产业园管理委员会", "科员")[0], "清远")
        self.assertEqual(R.area_location({"考区": "省直"}, "广东省生态环境厅", "珠海生态环境监测站分析测试室")[0], "珠海")
        self.assertIsNone(R.area_location({"考区": "省直"}, "广东省某某中心", "科员")[0])
        self.assertEqual(R.area_location({}, "湛江海事局后勤管理中心", "")[0], "湛江")
        self.assertIsNone(R.area_location({}, "广州市生态环境局", "")[0])   # 无考区时仍走原属地规则

    def test_prison_site_longest_name_first(self):
        old = R.UNIT_AREA
        R.UNIT_AREA = {"设施:女子监狱": {"city": "广州", "source": "x"}, "设施:第二女子监狱": {"city": "肇庆", "source": "x"}}
        try:
            self.assertEqual(R.area_location({"考区": "省直"}, "广东省监狱管理局", "第二女子监狱二级警长以下")[0], "肇庆")
            self.assertEqual(R.area_location({"考区": "省直"}, "广东省监狱管理局", "女子监狱二级警长以下")[0], "广州")
        finally:
            R.UNIT_AREA = old

    def test_out_of_province(self):
        self.assertEqual(M.out_of_scope("浙江2027年浦江县教育系统公开招聘教师公告", False), "省外公告")
        self.assertIsNone(M.out_of_scope("广东省事业单位2026年集中公开招聘高校毕业生公告", True))
        self.assertIsNone(M.out_of_scope("广州市荔湾区公开招聘事业编制人员公告", False))
        self.assertIsNotNone(M.out_of_scope("某单位2026年公开招聘工作人员公告", False))
        self.assertIsNotNone(M.out_of_scope("嘉禾街公开招聘社区专职工作人员公告", True))

    def test_age(self):
        rec = {"年龄": "18-38周岁"}
        self.assertEqual(R.age_range(rec), (18, 38))
        self.assertEqual(R.profile_age({"birth_date": "2000-05-01"}, dt.date(2026, 12, 27)), 26)
        self.assertNotIn("年龄", R.unknown_conditions(rec, {"birth_date": "2000-05-01"}))
        self.assertIn("年龄", R.unknown_conditions(rec, {}))


if __name__ == "__main__":
    unittest.main()
