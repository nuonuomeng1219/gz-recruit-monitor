# -*- coding: utf-8 -*-
"""T2：375px 手机宽度检查 docs/index.html，截图并给出真实测量值。"""
import os, sys, json
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PAGE = os.path.join(ROOT, "docs", "index.html")
OUT = os.path.join(ROOT, "reports", "t2_mobile")
os.makedirs(OUT, exist_ok=True)
from playwright.sync_api import sync_playwright

url = "file:///" + PAGE.replace("\\", "/")
res = {"viewport": 375, "page": PAGE}
with sync_playwright() as p:
    b = p.chromium.launch()
    for scheme in ("light", "dark"):
        ctx = b.new_context(viewport={"width": 375, "height": 812},
                            device_scale_factor=1, color_scheme=scheme)
        pg = ctx.new_page()
        pg.goto(url, wait_until="load")
        m = pg.evaluate("""() => {
          const de=document.documentElement;
          const over=[...document.querySelectorAll('body *')].filter(e=>{
             const r=e.getBoundingClientRect();
             return r.right > de.clientWidth+1 && getComputedStyle(e).position!=='fixed';
          }).slice(0,8).map(e=>({tag:e.tagName,cls:e.className,id:e.id,right:Math.round(e.getBoundingClientRect().right)}));
          const tw=[...document.querySelectorAll('.tw')].map(e=>({sw:e.scrollWidth,cw:e.clientWidth}));
          return {clientWidth:de.clientWidth, scrollWidth:de.scrollWidth, bodyScroll:document.body.scrollWidth,
                  overflowEls:over, tableWraps:tw,
                  sections:[...document.querySelectorAll('section[id]')].map(e=>e.id),
                  svgCount:document.querySelectorAll('svg').length,
                  svgRects:document.querySelectorAll('svg rect').length,
                  bg:getComputedStyle(document.body).backgroundColor,
                  rows:document.querySelectorAll('table tbody tr').length};
        }""")
        res[scheme] = m
        pg.screenshot(path=os.path.join(OUT, f"mobile_{scheme}.png"), full_page=True)
        print(f"[{scheme}] clientWidth={m['clientWidth']} scrollWidth={m['scrollWidth']} "
              f"bodyScroll={m['bodyScroll']} 溢出元素={len(m['overflowEls'])} "
              f"表格容器={m['tableWraps']} 区块={m['sections']} SVG={m['svgCount']} "
              f"SVG矩形={m['svgRects']} 表格行={m['rows']} bg={m['bg']}")
        if m["overflowEls"]:
            print("   溢出元素明细:", m["overflowEls"])
        ctx.close()
    b.close()

json.dump(res, open(os.path.join(OUT, "t2_result.json"), "w", encoding="utf-8"),
          ensure_ascii=False, indent=1)
print("\n截图:", [os.path.join(OUT, f"mobile_{s}.png") for s in ("light", "dark")])
