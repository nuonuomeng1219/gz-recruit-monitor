# -*- coding: utf-8 -*-
"""T3：构造 1 个对口岗位 + 1 个专业不限岗位，断言推送内容只含前者。"""
import os, sys, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import main as M


def job(level, unit, name):
    return {"level": level, "unit": unit, "job": name, "url": "u-" + name,
            "title": "测试公告", "deadline": None, "source": "测试来源",
            "trusted": True, "year": 2026, "type": "公务员", "num": 1, "code": "1"}


class TestPushOnlyMatch(unittest.TestCase):
    def test_only_matching_levels_in_push_pool(self):
        view = {"jobs": [job("exact", "广州市生态环境局", "番禺环境监测站一级科员"),
                         job("any", "广州市天河区人民政府", "一级主任科员以下")]}
        pool = M.push_candidates(view)
        self.assertEqual(len(pool), 1)
        self.assertEqual(pool[0]["level"], "exact")
        self.assertIn("番禺环境监测站", pool[0]["job"])
        # 页面展示不受影响
        self.assertEqual(len(view["jobs"]), 2)

    def test_push_body_contains_only_matching(self):
        view = {"jobs": [job("class", "广州市生态环境局", "环境监测一级科员"),
                         job("any", "广州市越秀区", "街道办二级主办以下")]}
        pool = M.push_candidates(view)
        body = "<ul>" + "".join(M.job_li(j) for j in pool) + "</ul>"
        self.assertIn("环境监测一级科员", body)
        self.assertNotIn("街道办二级主办以下", body)

    def test_levels_default_and_config(self):
        self.assertEqual(set(M.PUSH_LEVELS), {"exact", "class"})
        self.assertNotIn("any", M.PUSH_LEVELS)
        self.assertNotIn("upper", M.PUSH_LEVELS)


if __name__ == "__main__":
    r = unittest.TextTestRunner(verbosity=2).run(
        unittest.defaultTestLoader.loadTestsFromTestCase(TestPushOnlyMatch))
    print("\nT3 小测试：总数%d 通过%d 失败%d" %
          (r.testsRun, r.testsRun - len(r.failures) - len(r.errors), len(r.failures) + len(r.errors)))
    sys.exit(0 if r.wasSuccessful() else 1)
