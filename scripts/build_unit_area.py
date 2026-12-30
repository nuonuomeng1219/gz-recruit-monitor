"""从缓存的省考职位表生成 unit_area.yaml 的自动部分：
某省直单位在历年职位表里出现过的城市考区全部是“广州”，则它标为“省直”考区的岗位也按广州计。
出现过任何其他城市考区的单位（如监狱管理局）不写入。手工核实的条目放在“# 手工核实”之后，不会被覆盖。
用法：python scripts/build_unit_area.py"""
import os, re, glob, collections, pandas as pd, yaml
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROV = re.compile(r"^广东省|^中共广东省|^中国人民政治协商会议广东省|^中国共产主义青年团广东省")
areas = collections.defaultdict(set)
sites = collections.defaultdict(set)   # 监狱/戒毒所 -> 历年出现过的城市考区
for f in glob.glob(os.path.join(ROOT, "cache", "*.xls*")):
    try:
        book = pd.read_excel(f, sheet_name=None, header=None, dtype=str)
    except Exception as e:
        print("跳过", os.path.basename(f), str(e)[:60]); continue
    for df in book.values():
        hdr = None
        for _, row in df.iterrows():
            c = [re.sub(r"\s+", "", x) if isinstance(x, str) else "" for x in row.tolist()]
            if hdr is None:
                if "考区" in c and "招考单位" in c: hdr = c
                continue
            d = dict(zip(hdr, c))
            u, a = d.get("招考单位", ""), d.get("考区", "").rstrip("市")
            if PROV.search(u) and a and a != "省直":
                areas[u].add(a)
            m = re.match(r"(?:广东省)?([\u4e00-\u9fa5]{2,6}?(?:监狱|戒毒所))", d.get("招考职位", ""))
            if m and re.search("监狱管理局|戒毒管理局", u) and a and a != "省直":
                sites[m.group(1)].add(a)
auto = {u: {"city": "广州", "source": "历年省考职位表中该单位考区均为广州"} for u, a in sorted(areas.items()) if a == {"广州"}}
auto.update({"设施:" + k: {"city": next(iter(v)), "source": f"历年省考职位表中“{k}”职位的考区"}
             for k, v in sorted(sites.items()) if len(v) == 1})
path = os.path.join(ROOT, "unit_area.yaml")
manual = ""
if os.path.exists(path):
    s = open(path, encoding="utf-8").read()
    if "# 手工核实" in s: manual = s[s.index("# 手工核实"):]
with open(path, "w", encoding="utf-8") as w:
    w.write("# 单位驻地表：单位名 -> {city, source}。自动部分由 scripts/build_unit_area.py 生成。\n")
    yaml.safe_dump(auto, w, allow_unicode=True, sort_keys=False)
    w.write("\n" + (manual or "# 手工核实（每条必须附官方网址）\n"))
print("自动写入", len(auto), "条（含监狱/戒毒所设施）")
