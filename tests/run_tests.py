#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""V2.2 自动化回归测试统一入口：输出测试总数、通过数、失败数及失败用例详情。"""
import sys, os, json, io, unittest, datetime as dt

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.chdir(ROOT)
REPORT_DIR = os.path.join(ROOT, "reports")
os.makedirs(REPORT_DIR, exist_ok=True)

stream = io.StringIO()
suite = unittest.defaultTestLoader.discover(os.path.join(ROOT, "tests"), pattern="test_*.py")
result = unittest.TextTestRunner(stream=stream, verbosity=2).run(suite)
out = stream.getvalue()
print(out)

failures = [{"case": str(t), "type": "failure", "detail": d[:1200]} for t, d in result.failures]
errors = [{"case": str(t), "type": "error", "detail": d[:1200]} for t, d in result.errors]
skipped = [{"case": str(t), "reason": r} for t, r in result.skipped]
total = result.testsRun
passed = total - len(failures) - len(errors) - len(skipped)

report = {
    "generated_at": dt.datetime.now().isoformat(timespec="seconds"),
    "project": "广州公务员及正式事业编招聘监测 v2.3",
    "standard": "V2.2执行单 第六节 + V2.3二次整改执行单 第十一节 自动化回归测试",
    "total": total, "passed": passed,
    "failed": len(failures) + len(errors), "skipped": len(skipped),
    "success": result.wasSuccessful(),
    "failures": failures + errors, "skipped_cases": skipped,
    "console_output_tail": out[-3000:],
}
p = os.path.join(REPORT_DIR, "automation_test_report.json")
json.dump(report, open(p, "w", encoding="utf-8"), ensure_ascii=False, indent=2)

md = [f"# 自动化测试报告", "",
      f"- 生成时间：{report['generated_at']}",
      f"- 依据：{report['standard']}",
      f"- **测试总数 {total}｜通过 {passed}｜失败 {report['failed']}｜跳过 {len(skipped)}**",
      f"- 结果：{'全部通过' if report['success'] else '存在失败用例'}", ""]
if report["failures"]:
    md += ["## 失败用例详情", ""]
    for f in report["failures"]:
        md += [f"### {f['case']}（{f['type']}）", "```", f["detail"], "```", ""]
else:
    md += ["## 失败用例详情", "", "无失败用例。", ""]
md += ["## 控制台输出（尾部）", "```", out[-2500:], "```"]
open(os.path.join(REPORT_DIR, "自动化测试报告.md"), "w", encoding="utf-8").write("\n".join(md))
print(f"\n=== 汇总：总数{total} 通过{passed} 失败{report['failed']} 跳过{len(skipped)} ===")
print("报告：", p)
sys.exit(0 if result.wasSuccessful() else 1)
