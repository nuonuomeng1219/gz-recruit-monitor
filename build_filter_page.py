"""生成 site/index.html：全量收录广州岗位（L1/L2/L3、全年份），自填条件在访问者浏览器端筛选。"""
import os,sys,re,json,glob,hashlib,pandas as pd
R0=os.path.dirname(os.path.dirname(os.path.abspath(__file__)));sys.path.insert(0,R0);os.chdir(R0)
import main as M, rules as R
n=lambda x:re.sub(r"\s","",x) if isinstance(x,str) else ""
state=json.load(open("state/state.json",encoding="utf-8"));S="data/positions_seed.json"
rows,ann={},{}
for it in state["items"].values():
    if it.get("skip"): continue
    y=it.get("year")
    if not y:
        m=re.search(r"20\d\d",((it.get("dates") or {}).get("报名开始") or {}).get("date","") or it.get("title",""))
        if not m: continue
        y=int(m.group())
    y=int(y)
    ann[it["url"]]={"t":it["title"],"y":y,"d":it.get("dates"),"e":it.get("deadline")}
    for a in it.get("attach_records",[]):
        for f in glob.glob("cache/"+hashlib.md5(a["url"].encode()).hexdigest()+"*"):
            if not re.search(r"\.xlsx?$",f): continue
            try: book=pd.read_excel(f,sheet_name=None,header=None,dtype=str)
            except Exception as e: print("跳过",f,str(e)[:50]);continue
            for df in book.values():
                h=None
                for v in df.values.tolist():
                    c=[n(x) for x in v]
                    if h is None:
                        s="".join(c)
                        if "专业" in s and "学历" in s and "姓名" not in s and len([x for x in c if x])>5: h=c
                        continue
                    d={k:x for k,x in zip(h,c) if k}
                    def g(p): return "；".join(x for k,x in d.items() if re.search(p,k) and x)
                    unit=g("^(招考单位|招聘单位|招聘单位名称|单位名称|单位|招录机关|工作单位)$");job=g("^(招考职位|招聘岗位|岗位名称)$")
                    code=g("^(职位代码|岗位代码)$")
                    if not unit or not g("专业"): continue
                    info=R.work_location_evidence(d,unit=unit,job=job)
                    ev=info["level"]
                    if ev not in ("L1","L2","L3"): continue
                    # 只收工作地点指向广州的岗位：明确外地机关/外地线索一律排除
                    if R.OTHER_CITY_ORG.search(unit) or info["status"]=="明确外地": continue
                    bk=g("本科.*专业|专业.*本科");ys=g("研究生.*专业|专业.*研究生");dz=g("大专.*专业|专业.*大专")
                    gen="" if (bk or ys or dz) else g("专业")
                    rows["|".join(map(str,(y,code,unit,job)))]=[y,unit,job,code,g("人数"),g("^学历(要求)?$|学历学位|学历专业"),g("学位"),bk or gen,ys or gen,dz or gen,
                        g("政治面貌|其他|备注"),g("应届|考生类别|招聘对象|招聘人员类型"),g("经历|年限"),g("^年龄(要求)?$"),it["url"],ev]
os.makedirs("data",exist_ok=True);os.makedirs("site",exist_ok=True)
json.dump({"r":rows,"a":ann},open(S,"w",encoding="utf-8"),ensure_ascii=False,separators=(",",":"))
from signup_status import signup_status
import datetime as dt
keys=list(ann);u=[[k,ann[k]["t"],ann[k]["y"],signup_status(ann[k]["d"],ann[k]["e"])[0],((ann[k]["d"] or {}).get("报名开始") or {}).get("date","")] for k in keys]
hl=[[k,0 if v.get("fails",0)>=3 else 2 if v.get("list_count") else 1] for k,v in state.get("health",{}).items()]
at=(dt.datetime.utcnow()+dt.timedelta(hours=8)).strftime("%Y-%m-%d %H:%M")
data=json.dumps({"at":at,"h":hl,"u":u,"r":[r[:14]+[keys.index(r[14])]+[r[15]] for r in rows.values()]},ensure_ascii=False,separators=(",",":")).replace("</","<\\/")
tpl=open("scripts/filter_template.html",encoding="utf-8").read()
open("site/index.html","w",encoding="utf-8").write(tpl.replace("__CSS__",re.search(r'css = """(.*?)"""',open("dashboard.py",encoding="utf-8").read(),re.S).group(1)).replace("__DATA__",data))
print("岗位",len(rows),"大小",os.path.getsize("site/index.html"))
