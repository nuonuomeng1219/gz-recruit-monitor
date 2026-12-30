#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""推送通道与 --baseline 测试（执行单 P1-6 及第六节）。"""
import sys, os, json, tempfile, shutil, datetime as dt
from unittest import mock
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import main as M

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REPORT_DIR = os.path.join(ROOT, "reports")
os.makedirs(REPORT_DIR, exist_ok=True)
results = []


def record(name, ok, detail):
    results.append({"case": name, "result": "通过" if ok else "失败", "detail": detail})
    print(f"  [{'通过' if ok else '失败'}] {name} — {detail}")


def main():
    tmp = tempfile.mkdtemp()
    patches = [mock.patch.object(M, "DOCS", os.path.join(tmp, "docs")),
               mock.patch.object(M, "CACHE", os.path.join(tmp, "cache")),
               mock.patch.object(M, "STATE_DIR", os.path.join(tmp, "state")),
               mock.patch.object(M, "STATE_F", os.path.join(tmp, "state", "state.json"))]
    for p in patches: p.start()
    for d in (M.DOCS, M.CACHE, M.STATE_DIR): os.makedirs(d, exist_ok=True)
    try:
        # 1 --check-push 不发送
        with mock.patch.object(sys, "argv", ["main.py", "--check-push"]), mock.patch.object(M, "push") as push:
            M.main()
            record("--check-push 仅本地检查不发送", push.call_count == 0, f"push调用{push.call_count}次")

        # 2 无密钥时 push 返回 False
        env = {k: v for k, v in os.environ.items() if k not in ("PUSHPLUS_TOKEN", "WECOM_WEBHOOK")}
        with mock.patch.dict(os.environ, env, clear=True), mock.patch.object(M.requests, "post") as post:
            ok = M.push("t", "c", allow_send=True)
            record("未配置密钥时不发送", ok is False and post.call_count == 0, f"返回{ok}，HTTP调用{post.call_count}次")

        # 3 业务码失败不标记成功
        with mock.patch.dict(os.environ, {"PUSHPLUS_TOKEN": "dummy"}), mock.patch.object(M.requests, "post") as post:
            post.return_value = mock.Mock(status_code=200, text='{"code":900,"msg":"token error"}')
            record("PushPlus业务码失败返回False", M.push("t", "c", allow_send=True) is False, "业务码900被识别为失败")

        # 4 业务码成功返回True且HTTPS
        with mock.patch.dict(os.environ, {"PUSHPLUS_TOKEN": "dummy"}), mock.patch.object(M.requests, "post") as post:
            post.return_value = mock.Mock(status_code=200, text='{"code":200,"msg":"ok"}')
            ok = M.push("t", "c", allow_send=True)
            url = post.call_args[0][0]
            record("PushPlus成功返回True且使用HTTPS", ok is True and url.startswith("https://"), f"url={url}")

        # 5 企业微信机器人适配器
        with mock.patch.dict(os.environ, {"WECOM_WEBHOOK": "https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=x"}), \
             mock.patch.object(M.requests, "post") as post:
            post.return_value = mock.Mock(status_code=200, text='{"errcode":0,"errmsg":"ok"}')
            ok = M.push("t", "c", allow_send=True)
            record("企业微信机器人Webhook通道", ok is True, "errcode=0 识别成功")

        # 6 --baseline 全流程不发送任何消息（含来源异常提醒）
        job = {"unit": "广州市生态环境局", "job": "一级科员", "code": "101", "num": "1",
               "level": "exact", "flags": [], "title": "测试公告", "url": "https://a.gov.cn/1",
               "deadline": None, "source": "测试", "trusted": True, "year": 2026, "type": "公务员",
               "employment_status": "公务员", "work_location_status": "确认广州",
               "catalog": "x", "catalog_version": "2025", "matched_code": "B082602", "evidence": {}}
        it = {"url": "https://a.gov.cn/1", "title": "测试公告", "source": "测试", "trusted": True,
              "year": 2026, "type": "公务员", "kind": "match", "main": [job], "pending": [], "excluded": [],
              "unparsed": [], "parsed": True, "checked": str(dt.date.today()), "stats": {}}
        view = {"its": [it], "jobs": [job], "pending": [], "excluded": [], "trend": []}
        json.dump({"ver": M.STATE_VER, "items": {"https://a.gov.cn/1": it}, "health": {}, "push_queue": []},
                  open(M.STATE_F, "w", encoding="utf-8"), ensure_ascii=False)
        cfg_health = mock.patch.dict(M.CFG["push"], {"health_alerts": True})
        with cfg_health, mock.patch.object(sys, "argv", ["main.py", "--baseline"]), \
             mock.patch.object(M, "load_sources", return_value=([], [], {})), \
             mock.patch.object(M, "get", return_value="<html></html>"), \
             mock.patch.object(M, "build_view", return_value=view), \
             mock.patch.object(M, "push") as push:
            M.main()
            state = json.load(open(M.STATE_F, encoding="utf-8"))
            ok = push.call_count == 0 and state["items"]["https://a.gov.cn/1"].get("pushed") is True
            record("--baseline 全流程零发送（含来源异常提醒）", ok,
                   f"push调用{push.call_count}次，岗位已标记已推送")
            record("--baseline 生成网页与内部状态", os.path.exists(os.path.join(M.DOCS, "index.html")) and os.path.exists(M.STATE_F),
                   "docs/index.html 与 state/state.json 均已生成")

        # 7 推送失败不标记已推送（集成）
        json.dump({"ver": M.STATE_VER, "items": {"https://a.gov.cn/1": it}, "health": {}, "push_queue": []},
                  open(M.STATE_F, "w", encoding="utf-8"), ensure_ascii=False)
        with mock.patch.object(sys, "argv", ["main.py"]), \
             mock.patch.object(M, "load_sources", return_value=([], [], {})), \
             mock.patch.object(M, "get", return_value="<html></html>"), \
             mock.patch.object(M, "build_view", return_value=view), \
             mock.patch.object(M, "push", return_value=False):
            M.main()
            state = json.load(open(M.STATE_F, encoding="utf-8"))
            ok = "pushed" not in state["items"]["https://a.gov.cn/1"] and len(state["push_queue"]) > 0
            record("推送失败时岗位不标记已推送且写入待重试", ok,
                   f"push_queue={len(state['push_queue'])}")
    finally:
        for p in patches: p.stop()
        shutil.rmtree(tmp, ignore_errors=True)

    total, passed = len(results), sum(1 for r in results if r["result"] == "通过")
    report = {"generated_at": dt.datetime.now().isoformat(timespec="seconds"),
              "standard": "V2.2执行单 P1-6 / 第六节：推送测试与baseline测试",
              "total": total, "passed": passed, "failed": total - passed, "cases": results,
              "note": "未配置真实推送密钥，未向任何真实通道发送测试消息；业务码校验用mock验证。"}
    json.dump(report, open(os.path.join(REPORT_DIR, "推送与baseline测试报告.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=2)
    md = ["# 推送与 baseline 测试报告", "", f"- 生成时间：{report['generated_at']}",
          f"- **总数 {total}｜通过 {passed}｜失败 {total - passed}**", "",
          report["note"], "", "| 用例 | 结果 | 说明 |", "|---|---|---|"]
    md += [f"| {r['case']} | {r['result']} | {r['detail']} |" for r in results]
    open(os.path.join(REPORT_DIR, "推送与baseline测试报告.md"), "w", encoding="utf-8").write("\n".join(md) + "\n")
    print(f"\n=== 总数{total} 通过{passed} 失败{total - passed} ===")
    return 0 if passed == total else 1


if __name__ == "__main__":
    sys.exit(main())
