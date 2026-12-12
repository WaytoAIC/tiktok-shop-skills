# -*- coding: utf-8 -*-
"""产品档案与商品卡：查出处、查数字、查风险词、拼出一张完整的商品卡。只用 Python 自带的库，不联网，不花钱。

  python shangpin.py new     --case 地垫 --name "浴室地垫" --site 美区 --file 评论.csv 商品卡.csv ...
  python shangpin.py check   结果/地垫                      查 档案.json：原话和摘录是不是真的
  python shangpin.py confirm 结果/地垫 F-03 --who 小李 --how "尺子量的，拍了照" [--value "0.6 厘米"] [--report]
  python shangpin.py page    结果/地垫                      查 商品页.json 的每一句，拼出 商品卡.html
  python shangpin.py scan    --file 文案.txt                只扫风险词
"""
import argparse, csv, html, io, json, re, shutil, sys, time, unicodedata
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = HERE if (HERE / "先看这个.md").is_file() else Path.cwd()      # 有 先看这个.md 就存在本文件夹，否则存在你当前的文件夹
STATES = ("已确认", "供应商说", "对标数据", "缺")
SAID = "口述"


def stop(text):
    print("✗ " + text)
    sys.exit(2)


def read(path):
    """记事本、PowerShell、Excel 存出来的编码不一样，都认。"""
    raw = Path(path).read_bytes()
    if raw[:2] in (b"\xff\xfe", b"\xfe\xff"):
        s = raw.decode("utf-16")
    else:
        try:
            s = raw.decode("utf-8-sig")
        except UnicodeDecodeError:
            s = raw.decode("gb18030", "replace")
    return s.replace("\r\n", "\n")                                   # Windows 存出来的换行不一样，统一


def load(path, must=True):
    path = Path(path)
    if not path.is_file():
        if must:
            stop("找不到 %s" % path)
        return None
    try:
        return json.loads(read(path))
    except ValueError as e:
        stop("%s 不是正确的 JSON：%s" % (path.name, e))


def save(path, data):
    Path(path).write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")


def rule():
    return load(HERE / "口径.json")


def folder(case):
    """收「结果/地垫」，Windows 的反斜杠也收。"""
    for p in (Path(case), OUT / "结果" / case, HERE / case):
        if p.is_dir():
            return p
    stop("找不到文件夹 %s，先跑 new" % case)


def new_folder(name):
    if not name.strip() or re.search(r'[\\/:*?"<>|]', name) or name.strip(". ") == "":
        stop('名字里不能有 \\ / : * ? " < > |')
    return OUT / "结果" / name.strip()


def flat(s):
    """比对原话用：不计大小写、空白、弯引号。"""
    s = unicodedata.normalize("NFKC", str(s or "")).lower()
    for a, b in (("’", "'"), ("‘", "'"), ("“", '"'), ("”", '"'), ("—", "-"), ("–", "-")):
        s = s.replace(a, b)
    return re.sub(r"\s+", " ", s).strip()


def source(d, name):
    """材料的正文。CSV 和 JSON 先拆成格子再拼，免得引号转义对不上。"""
    for p in d["材料"]:
        if name and (p == name or Path(p).name == Path(str(name).replace("\\", "/")).name):
            f = Path(p) if Path(p).is_absolute() else HERE / p
            if not f.is_file():
                return None
            t = read(f)
            if f.suffix.lower() == ".csv":
                return flat(" \n ".join(" , ".join(r) for r in csv.reader(io.StringIO(t))))
            if f.suffix.lower() == ".json":
                try:
                    t = json.dumps(json.loads(t), ensure_ascii=False).replace('\\"', '"').replace("\\n", " ")
                except ValueError:
                    pass
            return flat(t)
    return None


def numbers(s):
    return {round(float(x), 3) for x in re.findall(r"\d+(?:\.\d+)?", str(s).replace(",", ""))}


def number_ok(n, have):
    """同一个数，或者厘米 / 毫米和英寸、公斤和磅、克和盎司之间的换算。"""
    for h in have:
        if abs(n - h) < 0.001:
            return True
        for k in (2.54, 25.4, 0.4536, 28.35):
            for v in (h / k, h * k):
                if v and abs(n - v) <= max(0.06, v * 0.015):
                    return True
    return False


def risks(text, d=None):
    """返回 [(类别, 处理, 碰到的词)]。别人的牌子从 档案.json 的「别人的牌子」读。"""
    out = []
    for kind, r in rule()["风险词"].items():
        for w in r["词"]:
            m = re.search(w, str(text), re.I)
            if m:
                out.append((kind, r["处理"], m.group()))
    for b in (d or {}).get("别人的牌子", []):
        if b.strip() and re.search(r"(?<![a-z0-9])" + re.escape(b.strip()) + r"(?![a-z0-9])", str(text), re.I):
            out.append(("别人的牌子", "退回", b))
    return out


def inner(text):
    """写给自己人看的话（供应商说、待核……）混进了给买家看的文字，返回碰到的那个词。"""
    return next((m.group() for m in (re.search(w, str(text), re.I) for w in rule()["内部话"]["词"]) if m), None)


def dossier(case, loud=True):
    """读档案，查一遍，把人的确认并进去。返回 (档案, 问题列表)。"""
    d = load(case / "档案.json")
    yes = load(case / "确认.json", False) or {}
    bad, seen = [], set()
    for x in d.get("事实", []):
        i = x.get("编号", "")
        if not re.fullmatch(r"F-\d+", i) or i in seen:
            bad.append("事实编号「%s」不对或重复，要写成 F-01 这样" % i)
        seen.add(i)
        if x.get("状态") == "已确认" and i not in yes:
            bad.append("%s 写了「已确认」，但没有人确认过。先改回「供应商说」，量过以后用 confirm 记" % i)
            x["状态"] = "供应商说" if x.get("值") else "缺"
        if x.get("状态") not in STATES:
            bad.append("%s 的状态只能是 %s" % (i, " / ".join(STATES)))
            x["状态"] = "缺"
        if not str(x.get("值") or "").strip() and x["状态"] != "缺":
            bad.append("%s 没有值，按「缺」算" % i)
            x["状态"] = "缺"
        if x["状态"] in ("供应商说", "对标数据") and x.get("文件") != SAID:
            t = source(d, x.get("文件"))
            if t is None:
                bad.append("%s 的来源文件「%s」不在材料里" % (i, x.get("文件")))
                x["状态"] = "缺"
            elif not flat(x.get("摘录")) or flat(x.get("摘录")) not in t:
                bad.append("%s 的摘录在「%s」里找不到，要原样抄" % (i, x.get("文件")))
                x["状态"] = "缺"
            elif not all(number_ok(n, numbers(x["摘录"])) for n in numbers(x["值"])):
                bad.append("%s 的值里有摘录没有的数字" % i)
                x["状态"] = "缺"
        if i in yes:
            if flat(yes[i]["值"]) != flat(x.get("值")):
                bad.append("%s 确认以后值被改过（确认时是「%s」），要重新确认" % (i, yes[i]["值"]))
                x["状态"] = "供应商说"
            else:
                x["状态"], x["确认"] = "已确认", yes[i]
    seen, good = set(), []
    for v in d.get("原话", []):
        i, t = v.get("编号", ""), source(d, v.get("文件"))
        if not re.fullmatch(r"V-\d+", i) or i in seen:
            bad.append("原话编号「%s」不对或重复，要写成 V-01 这样" % i)
        elif t is None:
            bad.append("%s 的来源文件「%s」不在材料里" % (i, v.get("文件")))
        elif len(flat(v.get("原文"))) < 8 or flat(v.get("原文")) not in t:
            bad.append("%s 的原文在「%s」里找不到，一个字都不能改" % (i, v.get("文件")))
        else:
            good.append(v)
        seen.add(i)
    d["原话"] = good
    real = []                                                         # 真实价格：同行在卖多少、工厂要多少，每个数都要在来源文件里找得到
    for x in d.get("行情", []):
        t, who = source(d, x.get("文件")), "%s %s" % (x.get("谁"), x.get("款式"))
        if t is None:
            bad.append("行情「%s」的来源文件「%s」不在材料里" % (who, x.get("文件")))
        elif not flat(x.get("摘录")) or flat(x.get("摘录")) not in t:
            bad.append("行情「%s」的摘录在「%s」里找不到，要原样抄" % (who, x.get("文件")))
        elif not numbers(x.get("价格")) or not numbers(x["价格"]) <= numbers(x["摘录"]):
            bad.append("行情「%s」的价格 %s 在摘录里没有" % (who, x.get("价格")))
        elif not x.get("日期"):
            bad.append("行情「%s」没写哪天取的" % who)
        else:
            real.append(x)
    d["行情"] = real
    for item in rule()["必有项目"]:
        if not any(item in str(x.get("项目", "")) for x in d.get("事实", [])):
            bad.append("事实里少了「%s」这一项，没有就写一条状态「缺」" % item)
    d["待办"] = knowledge(case, d, bad)
    if loud:
        n = {s: sum(x["状态"] == s for x in d["事实"]) for s in STATES}
        print("事实：" + "，".join("%s %d 条" % (s, n[s]) for s in STATES) + "；原话 %d 条" % len(good))
        for b in bad:
            print("  ✗ " + b)
        for t in d["待办"]:
            print("  · " + t)
    return d, bad


def knowledge(case, d, bad):
    """知识库的几段：定位、买家问题、关键词、竞品、素材、平台。写错了进 bad，还没做的进待办（待办不算错）。"""
    todo, F, V = [], {x.get("编号") for x in d.get("事实", [])}, {v.get("编号") for v in d.get("原话", [])}
    Q = {q.get("编号") for q in d.get("买家问题", [])}
    lost = lambda refs: [r for r in (refs or []) if r not in F | V | Q]
    pos = d.get("定位") or {}
    names = [c.get("名") for c in pos.get("候选", [])]
    for c in pos.get("候选", []):
        miss = [k for k in ("谁", "在哪", "最怕", "凭什么") if not str(c.get(k) or "").strip()]
        if miss:
            bad.append("定位「%s」少了：%s" % (c.get("名"), "、".join(miss)))
        if not c.get("依据") or lost(c.get("依据")):
            bad.append("定位「%s」的依据要写 F / V / Q 编号，而且要在档案里有%s" % (c.get("名"), "（没找到 %s）" % "、".join(lost(c["依据"])) if c.get("依据") and lost(c["依据"]) else ""))
    if names and not pos.get("选定"):
        todo.append("定位还没圈：候选 %s，要负责人选一个" % "、".join(map(str, names)))
    elif pos.get("选定") and pos["选定"] not in names:
        bad.append("定位选的「%s」不在候选里" % pos["选定"])
    seen = set()
    for q in d.get("买家问题", []):
        i = q.get("编号", "")
        if not re.fullmatch(r"Q-\d+", i) or i in seen:
            bad.append("买家问题编号「%s」不对或重复，要写成 Q-01 这样" % i)
        seen.add(i)
        if q.get("文件") and q.get("文件") != SAID:
            t = source(d, q["文件"])
            if t is None:
                bad.append("%s 的来源文件「%s」不在材料里" % (i, q["文件"]))
            elif q.get("摘录") and flat(q["摘录"]) not in t:
                bad.append("%s 的摘录在「%s」里找不到，要原样抄" % (i, q["文件"]))
        if lost(q.get("依据")):
            bad.append("%s 的依据 %s 在档案里没有" % (i, "、".join(lost(q["依据"]))))
        if not [r for r in q.get("依据") or [] if r in F]:
            todo.append("%s「%s」还没有事实能答，记进「没定的事」去补" % (i, q.get("问题")))
    for k in d.get("关键词", []):
        t = source(d, k.get("文件"))
        if t is None:
            bad.append("关键词「%s」的来源文件「%s」不在材料里" % (k.get("词"), k.get("文件")))
        elif flat(k.get("词")) not in t:
            bad.append("关键词「%s」在「%s」里找不到" % (k.get("词"), k.get("文件")))
        elif k.get("流量") not in (None, "") and str(k["流量"]) not in t:
            bad.append("关键词「%s」的流量 %s 在「%s」里找不到" % (k.get("词"), k["流量"], k.get("文件")))
    for c in d.get("竞品", []):
        if not c.get("谁") or not (c.get("没答的问题") or c.get("被差评打脸的话")):
            bad.append("竞品「%s」要写清是谁，再写它没答的问题或被差评打脸的话" % c.get("谁"))
        if c.get("文件") and source(d, c["文件"]) is None:
            bad.append("竞品「%s」的来源文件「%s」不在材料里" % (c.get("谁"), c["文件"]))
    for m in d.get("素材", []):
        if not (case / str(m.get("文件"))).is_file():
            bad.append("素材「%s」在 %s 里找不到" % (m.get("文件"), case.name))
        if m.get("能不能用") not in ("自有", "只看构图", "不能用"):
            bad.append("素材「%s」的「能不能用」只能写 自有 / 只看构图 / 不能用" % m.get("文件"))
    need = rule().get("平台必备", {})
    for p in d.get("平台", []):
        key = next((k for k in need if not k.startswith("_") and k in p), None)
        if key is None:
            todo.append("平台「%s」没有对应的必备清单，口径.json 里加一条" % p)
            continue
        miss = [n for n in need[key] if not d.get(n)]
        if miss:
            todo.append("要做%s，还缺：%s" % (p, "、".join(miss)))
    return todo


def judge(text, refs, d, also="", photo=False):
    """一句话能不能用 → (结果, 理由)。结果：能用 / 先验证 / 退回。"""
    F, V = {x["编号"]: x for x in d["事实"]}, {v["编号"] for v in d["原话"]}
    refs = refs if isinstance(refs, list) else [refs]
    lost = [r for r in refs if r not in F and r not in V]
    if lost:
        return "退回", "依据 %s 在档案里没有（或者没通过核对）" % "、".join(map(str, lost))
    fs = [F[r] for r in refs if r in F]
    if not fs:
        return "退回", "只有买家原话，没有自己商品的事实撑着"
    for f in fs:
        if f["状态"] == "缺" and photo and not str(text).strip():
            return "先验证", "先量出 %s（%s）再拍" % (f["编号"], f["项目"])
        if f["状态"] == "缺":
            return "退回", "%s（%s）还是空的" % (f["编号"], f["项目"])
        if f["状态"] == "对标数据":
            return "退回", "%s 是同行的数据，不是你这款的" % f["编号"]
    have = set().union(*(numbers(f["值"]) for f in fs))
    odd = [n for n in sorted(numbers(text)) if not number_ok(n, have)]
    if odd:
        return "退回", "数字 %s 在依据里没有" % "、".join("%g" % n for n in odd)
    wait = ["%s %s" % (f["编号"], f["项目"]) for f in fs if f["状态"] != "已确认"]
    hit = risks(str(text) + " " + str(also or ""), d)
    for kind, act, w in hit:
        if act == "退回":
            return "退回", "%s：「%s」" % (kind, w)
    if hit and not any(f.get("确认", {}).get("报告") for f in fs):
        return "先验证", "「%s」要有检测报告才能写" % hit[0][2]
    if wait:
        return "先验证", "先确认 " + "、".join(wait)
    return "能用", ""


CSS = """body{margin:0;background:#f6f8f5;color:#17231f;font:16px/1.65 "Helvetica Neue",Arial,"PingFang SC","Microsoft YaHei",sans-serif}main{max-width:1040px;margin:auto;padding:28px 18px 60px}
h1{color:#00463c;margin:0 0 4px}h2{color:#00463c;margin:34px 0 10px;font-size:20px}.box{background:#fff;border:1px solid #d9e2dc;border-radius:10px;padding:14px 18px;margin:10px 0}.scroll{overflow-x:auto}
table{border-collapse:collapse;width:100%;background:#fff;font-size:14px}th,td{border:1px solid #d9e2dc;padding:8px 10px;text-align:left;vertical-align:top}th{background:#e6f5c8;color:#00463c;white-space:nowrap}
.tag{display:inline-block;border-radius:5px;padding:1px 8px;font-size:13px;white-space:nowrap;background:#e9eeeb}.ok{background:#d5efd9;color:#10562a}.wait{background:#fff0c7;color:#6d4a00}.no{background:#fbdcd8;color:#8a1c10}
.mute{color:#5d6c65;font-size:14px}pre{white-space:pre-wrap;background:#fff;border:1px solid #d9e2dc;border-radius:10px;padding:14px}img,video{max-width:100%;border-radius:6px}"""
E_ = lambda s: html.escape(str(s if s is not None else "")).replace("\n", "<br>")
COLOR = {"能答": "ok", "能用": "ok", "已确认": "ok", "过": "ok", "齐": "ok", "先验证": "wait", "供应商说": "wait", "退回": "no", "缺": "no", "重出": "no"}


def tag(s):
    return '<span class="tag %s">%s</span>' % (COLOR.get(s, ""), E_(s))


class Raw(str):
    pass


def table(head, rows):
    cell = lambda c: c if isinstance(c, Raw) else E_(c)
    return '<div class="scroll"><table><tr>%s</tr>%s</table></div>' % ("".join("<th>%s</th>" % E_(h) for h in head), "".join("<tr>%s</tr>" % "".join("<td>%s</td>" % cell(c) for c in r) for r in rows))


def webpage(path, title, body):
    Path(path).write_text('<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>%s</title><style>%s</style><main>%s</main></html>' % (E_(title), CSS, body), encoding="utf-8")


def market(d):
    """真实价格一张表。自己的售价不在这里，那是计划，不是行情。"""
    return table(["谁", "款式", "价格", "哪天、从哪取的"], [[x.get("谁"), x.get("款式"), Raw("<b>%s</b>" % E_(x["价格"])), "%s　%s" % (x["日期"], x.get("来源") or x["文件"])] for x in d["行情"]]) if d.get("行情") else ""


def dossier_html(d):
    h = ""
    if d.get("平台"):
        need = rule().get("平台必备", {})
        rows = []
        for p in d["平台"]:
            key = next((k for k in need if not k.startswith("_") and k in p), None)
            miss = [n for n in need.get(key, []) if not d.get(n)]
            rows.append([p, Raw(tag("齐") if key and not miss else tag("缺")), "还缺：" + "、".join(miss) if miss else ("口径.json 里没有这个平台的清单" if not key else "")])
        h += "<h2>要卖到哪</h2>" + table(["平台", "齐不齐", "说明"], rows)
    if d.get("待办"):
        h += "<div class='box'><b>还要人做的</b><br>" + "<br>".join(E_(t) for t in d["待办"]) + "</div>"
    pos = d.get("定位") or {}
    if pos.get("候选"):
        h += "<h2>定位</h2>" + ("<p><b>选定：%s</b>　%s</p>" % (E_(pos["选定"]), E_(pos.get("一句话"))) if pos.get("选定") else "<p class='mute'>还没圈，下面是候选。</p>")
        h += table(["候选", "谁", "在哪", "最怕", "凭什么", "依据"], [[c.get("名"), c.get("谁"), c.get("在哪"), c.get("最怕"), c.get("凭什么"), " ".join(c.get("依据") or [])] for c in pos["候选"]])
    return h + dossier_rest(d)


def dossier_rest(d):
    rows = [[x["编号"], x.get("项目"), x.get("值") or "—", Raw(tag(x["状态"])), ("%s：%s（%s）" % (x["确认"]["谁"], x["确认"]["怎么确认的"], x["确认"]["日期"])) if x.get("确认") else "%s　%s" % (x.get("文件") or "", x.get("摘录") or "")] for x in d["事实"]]
    h = "<h2>事实</h2>" + table(["编号", "项目", "值", "状态", "从哪来"], rows)
    h += ("<h2>真实价格</h2>" + market(d)) if d.get("行情") else ""
    h += "<h2>买家原话</h2>" + table(["编号", "在说什么", "原文", "中文", "星级"], [[v["编号"], v.get("说的是"), v["原文"], v.get("中文"), v.get("星级")] for v in d["原话"]])
    if d.get("买家问题"):
        F = {x["编号"]: x for x in d["事实"]}
        h += "<h2>买家会问什么</h2>" + table(["编号", "问题", "从哪来", "能答吗", "在哪答"], [[q.get("编号"), q.get("问题"), q.get("来源") or q.get("文件"), Raw(tag("能答") if any(r in F and F[r]["状态"] == "已确认" for r in q.get("依据") or []) else tag("先验证") if any(r in F and F[r]["状态"] == "供应商说" for r in q.get("依据") or []) else tag("缺")), q.get("在哪答")] for q in d["买家问题"]])
    if d.get("关键词"):
        h += "<h2>关键词</h2>" + table(["词", "流量", "意图", "从哪来"], [[k.get("词"), k.get("流量"), k.get("意图"), "%s　%s" % (k.get("日期") or "", k.get("来源") or k.get("文件"))] for k in d["关键词"]])
    if d.get("竞品"):
        h += "<h2>竞品</h2>" + table(["谁", "在哪卖", "它没答的问题", "被差评打脸的话"], [[c.get("谁"), c.get("平台"), c.get("没答的问题"), c.get("被差评打脸的话")] for c in d["竞品"]])
    if d.get("素材"):
        h += "<h2>素材</h2>" + table(["文件", "是什么", "能不能用"], [[m.get("文件"), m.get("是什么"), Raw(tag({"自有": "能用", "只看构图": "先验证", "不能用": "退回"}.get(m.get("能不能用"), "")) + " " + E_(m.get("能不能用")))] for m in d["素材"]])
    if d.get("没定的事"):
        h += "<h2>没定的事</h2>" + table(["要确认什么", "为什么要紧", "谁、怎么做"], [[x.get("要确认"), x.get("为什么"), x.get("怎么做")] for x in d["没定的事"]])
    return h


def new(a):
    c = new_folder(a.case)
    files = []
    for f in a.file:
        p = next((q for q in (Path(f), HERE / f, HERE.parent / f) if q.is_file()), None)
        if not p:
            stop("找不到材料：%s" % f)
        if p.suffix.lower() not in (".csv", ".txt", ".md", ".json", ".vtt"):
            stop("%s 读不了。表格存成 CSV，网页或聊天记录复制成 txt" % p.name)
        p = p.resolve()
        try:
            rel = "../" + p.relative_to(HERE.parent).as_posix()
        except ValueError:
            rel = str(p)
        files.append(rel)
    if len({Path(f).name for f in files}) != len(files):
        stop("材料里有同名文件，改个名再收")
    old = load(c / "档案.json", False)
    if old:
        old["材料"] += [f for f in files if f not in old["材料"]]
        save(c / "档案.json", old)
        print("这个名字已经有档案，材料并进去了，现在 %d 份。" % len(old["材料"]))
        return
    c.mkdir(parents=True, exist_ok=True)
    save(c / "档案.json", {"品名": a.name, "站点": a.site, "材料": files, "别人的牌子": [], "事实": [{"编号": "F-%02d" % (i + 1), "项目": n, "值": "", "文件": "", "摘录": "", "状态": "缺"} for i, n in enumerate(rule()["必有项目"])], "原话": [], "没定的事": []})
    print("建好了：%s\n材料 %d 份。接下来照 示例/地垫/档案.json 的格式填 档案.json。" % (c / "档案.json", len(files)))


def check(a):
    c = folder(a.case)
    d, bad = dossier(c)
    webpage(c / "产品档案.html", d["品名"] + " · 产品档案", "<h1>%s · 产品档案</h1><p class='mute'>%s。只有「已确认」的，才能直接写上商品页和 Listing。%s</p>%s" % (E_(d["品名"]), E_("、".join(d.get("平台") or [d["站点"]])), "<br>" + E_(d["说明"]) if d.get("说明") else "", dossier_html(d)))
    print("%s：%s" % ("有 %d 处要改" % len(bad) if bad else "✓ 档案核对通过", c / "产品档案.html"))
    sys.exit(1 if bad else 0)


def confirm(a):
    c = folder(a.case)
    d = load(c / "档案.json")
    x = next((x for x in d["事实"] if x.get("编号") == a.id), None)
    if not x:
        stop("档案里没有 %s" % a.id)
    if a.value:
        x["值"] = a.value
    if not str(x.get("值") or "").strip():
        stop("%s 还没有值，加上 --value" % a.id)
    if len(a.how.strip()) < 4:
        stop("写清怎么确认的：量的、称的、数的，还是有什么单据")
    yes = load(c / "确认.json", False) or {}
    yes[a.id] = {"值": x["值"], "谁": a.who, "怎么确认的": a.how, "报告": bool(a.report), "日期": time.strftime("%Y-%m-%d")}
    if a.value and not x.get("文件"):
        x["文件"] = SAID
    if x.get("状态") in ("缺", None) or a.value:
        x["状态"], x["文件"], x["摘录"] = "供应商说", SAID, ""
    save(c / "档案.json", d)
    save(c / "确认.json", yes)
    print("✓ 记下了：%s %s = %s（%s，%s）" % (a.id, x["项目"], x["值"], a.who, a.how))


def pictures(c, p, d):
    """卡上的图：先收「商品图」那个技能出的，再收你自己放进 图片/ 的实拍。返回 [{文件, 用途, 结果, 理由}]。"""
    box, out = c / "图片", []
    src = p.get("商品图") or "../小技能/结果/" + c.resolve().name
    if (c / "图位.json").is_file():                                      # 用 tuwei.py 排过整套图的，就用那一套
        src = "没有"
    src = Path(src) if Path(src).is_absolute() else HERE / src
    j = load(src / "商品图.json", False) or {}
    for f in (list(box.glob("AI_*")) if j else []):
        f.unlink()
    for i, r in enumerate(j.get("图", []), 1):
        f = src / str(r.get("文件") or "")
        if not f.is_file():
            print("  ✗ 商品图里的「%s」找不到，没放上卡" % r.get("文件"))
            continue
        if "不一样" in (r.get("颜色"), r.get("形状和比例"), r.get("边和纹理")):
            print("  ✗ %s和原图不一样，没放上卡" % r.get("用途"))
            continue
        real = r.get("文件") == j.get("原图")
        name = ("原图_%d%s" if real else "AI_%d%s") % (i, f.suffix.lower())
        box.mkdir(exist_ok=True)
        shutil.copyfile(str(f), str(box / name))
        out.append({"文件": name, "用途": r.get("用途"), "结果": "能用" if real else "先验证", "理由": "" if real else "AI 照原图生成的，拿实物比过再用"})
    if box.is_dir():
        for f in sorted(box.iterdir()):
            if f.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp") and f.name not in [x["文件"] for x in out]:
                ai = f.name.startswith("AI_")
                out.append({"文件": f.name, "用途": (re.sub(r"^AI_\d*_?", "", f.stem) or "AI 生成") if ai else f.stem, "结果": "先验证" if ai else "能用", "理由": "AI 照原图生成的，拿实物比过再用" if ai else ""})
    return sorted(out, key=lambda x: x["用途"] != "白底主图")


BLOCKS = ("标题", "图片", "视频", "卖点", "商品详情", "类目和属性", "规格和价格", "包裹")


def page(a):
    c, R = folder(a.case), rule()["平台规则"]
    d, bad = dossier(c)
    p = load(c / "商品页.json")
    F = {x["编号"]: x for x in d["事实"]}
    out = []                                                          # [块, 位置, 文字, 中文或说明, 依据, 结果, 理由]
    empty = [k for k in ("标题", "卖点", "详情", "类目", "属性", "规格") if not p.get(k)]

    def put(block, where, text, zh, refs, got, why):
        if block in ("标题", "卖点", "商品详情", "类目和属性", "规格和价格") and where != "类目" and got != "退回":
            m = inner("%s %s" % (text, zh or ""))
            if m:
                got, why = "退回", "「%s」是内部话，买家会看到。直接写商品，要不要验证由脚本标" % m
        out.append([block, where, text, zh, " ".join(refs or []), got, why])
        return got

    for i, x in enumerate(p.get("标题", []), 1):
        got, why = judge(x.get("文字"), x.get("依据") or [], d, x.get("中文"))
        if R["标题最多字符"] and len(x.get("文字", "")) > R["标题最多字符"]:
            got, why = "退回", "超过 %s 个字符" % R["标题最多字符"]
        x["_"] = put("标题", "标题 %d" % i, x.get("文字"), x.get("中文"), x.get("依据"), got, why)
    for i, x in enumerate(p.get("卖点", []), 1):
        x["_"] = put("卖点", "卖点 %d" % i, x.get("文字"), x.get("中文"), x.get("依据"), *judge(x.get("文字"), x.get("依据") or [], d, x.get("中文")))
    for i, x in enumerate(p.get("详情", []), 1):
        t = "%s\n%s" % (x.get("小标题") or "", x.get("文字") or "")
        x["_"] = put("商品详情", "详情 %d" % i, t.strip(), x.get("中文"), x.get("依据"), *judge(t, x.get("依据") or [], d, x.get("中文")))
    if p.get("类目"):
        put("类目和属性", "类目", p["类目"].get("路径"), p["类目"].get("怎么选的"), [], "先验证", "上架时在后台类目树里选，选不到就挑最近的")
    for x in p.get("属性", []):
        v = str(x.get("值") or "").strip()
        x["_"] = put("类目和属性", "属性 " + str(x.get("中文名") or x.get("名")), "%s: %s" % (x.get("名"), v or "—"), x.get("中文"), x.get("依据"), *(judge(v, x.get("依据") or [], d, x.get("中文")) if v else ("缺", "档案里没有，去问供应商或量实物")))
    for i, x in enumerate(p.get("规格", []), 1):
        t = "%s　%s" % (x.get("款式") or "", x.get("价格") or "没定价")
        got = judge("%s %s" % (x.get("款式"), x.get("价格")), x.get("依据") or [], d, x.get("中文")) if x.get("价格") else ("缺", "还没定价，先算账")
        x["_"] = put("规格和价格", "规格 %d" % i, t, x.get("中文"), x.get("依据"), *got)
    for k in ("包裹重量", "包裹尺寸"):                                  # 这两项直接从档案取，不让 AI 写
        f = next((f for f in d["事实"] if k in str(f.get("项目", ""))), {"编号": "", "状态": "缺"})
        got = {"已确认": "能用", "供应商说": "先验证"}.get(f["状态"], "缺")
        put("包裹", k, f.get("值") or "—", "连包装一起量，算运费用", [f["编号"]] if f["编号"] else [], got, "" if got == "能用" else "打包好再量一次" if got == "先验证" else "档案里没有，打包好称一次、量一次")
    if not (p.get("标题") or p.get("卖点")):
        stop("商品页.json 里没有标题、卖点")

    pics = pictures(c, p, d)
    for i, x in enumerate(pics, 1):
        put("图片", "图片 %d" % i, x["文件"], x["用途"], [], x["结果"], x["理由"])
    film = next((c / n for n in ("商品视频.mp4", "商品视频.mov") if (c / n).is_file()), None)
    put("视频", "商品视频", film.name if film else "—", "", [], *(("先验证", "每个动作拿实物做一遍，做不到的镜头剪掉") if film else ("缺", "照对标的商品视频拍一条，存成 商品视频.mp4")))
    shots = []
    for x in p.get("主图", []):
        got, why = judge(str(x.get("图上的字") or ""), x.get("依据") or [], d, photo=True)
        shots.append(dict(x, 结果=got, 理由=why))
        put("拍摄需求", "拍摄 %s%s" % (x.get("版", ""), x.get("第几张", "")), "%s（%s）%s" % (x.get("画面"), x.get("角度和参照"), " 图上的字：" + x["图上的字"] if x.get("图上的字") else ""), "回答买家：" + str(x.get("回答买家")), x.get("依据"), got, why)
    want = R.get("图片至少几张") or 5
    more = max(0, want - len(pics))
    if more:
        put("图片", "还差的图", "差 %d 张" % more, "", [], "缺", "照「拍摄需求」拍，放进 图片 文件夹再跑一次")

    n = {k: sum(r[5] == k for r in out) for k in ("能用", "先验证", "缺", "退回")}
    with open(c / "商品页.csv", "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["位置", "文字", "中文或说明", "依据", "结果", "理由"])
        w.writerows(r[1:] for r in out)

    titles = [x for x in p.get("标题", []) if x["_"] != "退回"]
    pick = next((x for x in titles if x.get("选用")), titles[0] if titles else None)
    todo = {}                                                         # 先确认哪件事，影响哪几处
    for r in out:
        if r[5] == "先验证" and (r[0] != "标题" or (pick and r[2] == pick.get("文字"))):
            for i in r[4].split():
                if i in F and (F[i]["状态"] != "已确认" or "检测报告" in r[6]):
                    todo.setdefault(i, []).append(r[1])
    state = {}
    for b in BLOCKS:
        rs = [r for r in out if r[0] == b and (b != "标题" or (pick and r[2] == pick.get("文字")))]
        lack, wait = [r for r in rs if r[5] in ("缺", "退回")], [r for r in rs if r[5] == "先验证"]
        state[b] = ("缺", "整块还没写") if not rs else ("缺", "差 %d 张，照空位写的去拍" % more if b == "图片" else "还没有" if b == "视频" else "差 %d 项" % len(lack)) if lack else ("先验证", "%d 项要先确认" % len(wait)) if wait else ("齐", "")

    head = "<h1>%s · 逐句核对</h1><p class='mute'>%s。能用 %d 处，先验证 %d 处，缺 %d 处，退回 %d 处。<a href='商品卡.html'>看商品卡</a></p>" % (E_(d["品名"]), E_(d["站点"]), n["能用"], n["先验证"], n["缺"], n["退回"])
    jobs = table(["先确认这件事", "现在写的是", "影响哪几处"], [[i + " " + F[i]["项目"], F[i]["值"] or "还是空的", "、".join(dict.fromkeys(w))] for i, w in sorted(todo.items())]) if todo else ""
    body = head + ("<h2>上架前先确认这几件</h2>" + jobs if jobs else "")
    for b in BLOCKS + ("拍摄需求",):
        rs = [r for r in out if r[0] == b]
        if rs:
            body += "<h2>%s</h2>" % b + table(["位置", "文字", "中文或说明", "依据", "能不能用"], [[r[1], r[2], r[3], r[4], Raw(tag(r[5]) + " " + E_(r[6]))] for r in rs])
    slots = (load(c / "图位.json", False) or {})
    if slots.get("图"):
        m = slots.get("对标", {})
        body += "<h2>照对标一张一张对</h2><p class='mute'>对标：%s。学的是%s；没搬的是%s。</p>" % (E_(m.get("商品") or "没有，用的是默认骨架"), E_(m.get("学什么") or "图位顺序"), E_(m.get("不搬什么") or "别人的照片、牌子和原句")) + table(["第几张", "买家在问什么", "对标怎么做", "我们怎么做", "图上的字"], [[i, x.get("买家的问题"), x.get("对标怎么做"), x.get("用途"), x.get("标题") or "没有字"] for i, x in enumerate(slots["图"], 1)])
    if p.get("盲测答案"):
        body += "<h2>主图三秒盲测</h2><div class='box'>找 3 个没看过的人，看 3 秒，问「卖什么的、里面有什么」。<br>" + "<br>".join("%s 版标准答案：%s" % (E_(k), E_(v)) for k, v in p["盲测答案"].items()) + "</div>"
    unseen = ("" if R["标题最多字符"] else "平台规则未核对：标题字数、主图规定还没填进 口径.json。<br>") + "图片版权、商标库、这个站点和类目的禁限售清单，都没查。脚本只认词和数字，看不出一句话有没有夸大，要人逐句读。"
    body += "<h2>这次没查的</h2><div class='box'>" + unseen + "</div>"
    webpage(c / "商品页.html", d["品名"] + " · 逐句核对", body + dossier_html(d))
    card(c, d, p, pick, pics, shots[:more], more, state, jobs, unseen, film)

    for r in out:
        if r[5] in ("退回", "缺"):
            print("  %s %s｜%s：%s" % ("✗" if r[5] == "退回" else "…", r[5], r[1], r[6]))
    print("能用 %(能用)d 处，先验证 %(先验证)d 处，缺 %(缺)d 处，退回 %(退回)d 处" % n)
    print("八块：" + "，".join("%s %s" % (b, state[b][0]) for b in BLOCKS))
    if empty:
        print("✗ 商品页.json 还没写：%s" % "、".join(empty))
    if bad:
        print("档案里还有 %d 处没过核对，先跑 check 改掉" % len(bad))
    print("商品卡：%s\n逐句核对：%s" % (c / "商品卡.html", c / "商品页.html"))
    sys.exit(1 if n["退回"] or bad or empty else 0)


CARD = """.two{display:grid;grid-template-columns:390px minmax(0,1fr);gap:32px;align-items:start}@media(max-width:860px){.two{grid-template-columns:minmax(0,1fr)}.phone{margin:auto}}
.phone{box-sizing:border-box;width:100%;max-width:390px;background:#fff;border:1px solid #cfd8d2;border-radius:26px;overflow:hidden;font-size:15px;line-height:1.5}.phone section{padding:14px 16px;border-top:8px solid #f1f4f2}.phone section:first-of-type{border-top:0}
.roll{display:flex;overflow-x:auto;scroll-snap-type:x mandatory}.roll>div{position:relative;flex:0 0 100%;aspect-ratio:1;scroll-snap-align:start;background:#eef2ef}.roll img{width:100%;height:100%;object-fit:cover;border-radius:0;display:block}
.roll video{width:100%;height:100%;object-fit:contain;background:#1d1b19;border-radius:0;display:block}.roll b{position:absolute;left:10px;bottom:10px;background:rgba(0,0,0,.62);color:#fff;border-radius:12px;padding:2px 10px;font-size:12px;font-weight:400}.roll .shot{box-sizing:border-box;display:flex;flex-direction:column;justify-content:center;padding:30px;color:#42514a}
.price{font-size:26px;font-weight:700;color:#17231f}.name{font-size:17px;font-weight:600;margin:4px 0}.phone h3{font-size:15px;margin:0 0 8px;color:#17231f}.phone h4{font-size:15px;margin:14px 0 2px}.phone p{margin:0 0 8px}.zh{display:block;color:#6b7972;font-size:13px}.chip{display:inline-block;border:1px solid #17231f;border-radius:8px;padding:5px 10px;margin:0 6px 6px 0}
.phone table{font-size:14px}.phone td{border:0;border-bottom:1px solid #edf1ee;padding:6px 0}.phone td:first-child{color:#6b7972;width:38%}.w{border-bottom:2px dotted #d59a00}.m{color:#a3271a}#z:not(:checked)~.two .zh{display:none}#v:not(:checked)~.two .w{border-bottom:0}.ctl{margin-right:18px;font-size:14px}.thumbs{display:flex;gap:6px;padding:10px 16px 0;overflow-x:auto}.thumbs img,.thumbs span{box-sizing:border-box;flex:0 0 54px;height:54px;object-fit:cover;border-radius:6px;background:#eef2ef;color:#6b7972;font-size:12px;display:flex;align-items:center;justify-content:center}"""


def card(c, d, p, pick, pics, shots, more, state, jobs, unseen, film=None):
    """拼一张像手机商品页的卡。「退回」的不上卡；「先验证」的上卡，底下有虚线。"""
    t = lambda x, s: "<span%s>%s</span>" % (' class="w"' if x.get("_") == "先验证" else "", E_(s))
    zh = lambda s: '<span class="zh">%s</span>' % E_(s) if s else ""
    ok = lambda k: [x for x in p.get(k, []) if x["_"] != "退回"]
    slides = ['<div><img src="图片/%s" alt="%s"><b>%d · %s</b></div>' % (E_(x["文件"]), E_(x["用途"]), i, E_(x["用途"])) for i, x in enumerate(pics, 1)]
    if film:
        slides.insert(0, '<div><video src="%s" autoplay muted loop playsinline controls></video><b style="bottom:auto;top:10px">商品视频</b></div>' % E_(film.name))
    for i in range(more):
        x = shots[i] if i < len(shots) else {}
        slides.append('<div class="shot"><h3>还差这张，要实拍</h3><p>%s</p><p class="mute">%s</p><p class="mute">%s</p></div>' % (E_(x.get("画面") or "再拍一个买家会问的角度"), E_(x.get("角度和参照")), E_(x.get("回答买家"))))
    thumbs = (["<span>视频</span>"] if film else []) + ['<img src="图片/%s" alt="">' % E_(x["文件"]) for x in pics] + ["<span>待拍</span>"] * more
    sku = ok("规格")
    h = '<div class="roll">%s</div><div class="thumbs">%s</div>' % ("".join(slides), "".join(thumbs))
    h += '<section><div class="price">%s</div><div class="name">%s</div>%s</section>' % (t(sku[0], sku[0]["价格"]) if sku and sku[0].get("价格") else '<span class="m">没定价</span>', t(pick, pick["文字"]) if pick else '<span class="m">标题还没有能用的</span>', zh(pick.get("中文")) if pick else "")
    h += "<section><h3>规格</h3>%s</section>" % ("".join('<span class="chip">%s　%s%s</span>' % (t(x, x.get("款式")), E_(x.get("价格") or "没定价"), zh(x.get("中文"))) for x in sku) or '<span class="m">还没写</span>')
    h += "<section><h3>卖点</h3>%s</section>" % ("".join("<p>%s%s</p>" % (t(x, x.get("文字")), zh(x.get("中文"))) for x in ok("卖点")) or '<span class="m">还没写</span>')
    rows = ["<tr><td>类目</td><td>%s</td></tr>" % (t({"_": "先验证"}, p["类目"].get("路径")) if p.get("类目") else '<span class="m">还没选</span>')]
    for x in ok("属性"):
        rows.append("<tr><td>%s%s</td><td>%s%s</td></tr>" % (E_(x.get("名")), zh(x.get("中文名")), '<span class="m">缺</span>' if x["_"] == "缺" else t(x, x.get("值")), zh(x.get("中文"))))
    h += "<section><h3>商品属性</h3><table>%s</table></section>" % "".join(rows)
    s = ""
    for x in ok("详情"):
        i = x.get("图")
        s += "<h4>%s</h4><p>%s%s</p>" % (t(x, x.get("小标题")), t(x, x.get("文字")), zh(x.get("中文")))
        if isinstance(i, int) and 1 <= i <= len(pics):
            s += '<p><img src="图片/%s" alt=""></p>' % E_(pics[i - 1]["文件"])
    h += "<section><h3>商品详情</h3>%s</section>" % (s or '<span class="m">还没写</span>')
    side = ("<h2 style='margin-top:0'>真实价格</h2>" + market(d) + "<div class='box'>我们的计划售价：%s。还没开卖。</div>" % E_("，".join("%s %s" % (x.get("中文") or x.get("款式"), x["价格"]) for x in sku if x.get("价格")) or "没定")) if d.get("行情") else ""
    side += "<h2%s>八块齐不齐</h2>" % ("" if side else " style='margin-top:0'") + table(["块", "状态", ""], [[b, Raw(tag(state[b][0])), state[b][1]] for b in BLOCKS])
    side += ("<h2>上架前先确认这几件</h2>" + jobs) if jobs else ""
    side += "<h2>只有你能填的</h2><div class='box'>库存、发货仓、运费模板、退货设置。这些不在档案里，上架时在后台填。</div><h2>这次没查的</h2><div class='box'>%s<br><a href='商品页.html'>看每一句的依据</a></div>" % unseen
    webpage(c / "商品卡.html", d["品名"] + " · 商品卡", "<style>%s</style><h1>%s · 商品卡</h1><p class='mute'>%s。图可以左右滑。勾上「标出要先确认的」，没验过的字底下会出虚线。%s</p><input type='checkbox' id='z' checked><label class='ctl' for='z'> 中文对照</label><input type='checkbox' id='v'><label class='ctl' for='v'> 标出要先确认的</label><div class='two' style='margin-top:14px'><div class='phone'>%s</div><div>%s</div></div>" % (CARD, E_(d["品名"]), E_(d["站点"]), "<br>" + E_(d["说明"]) if d.get("说明") else "", h, side))


def scan(a):
    p = Path(a.file)
    if not p.is_file():
        stop("找不到 %s" % a.file)
    n = 0
    text = read(p)
    lines = [" ".join(x for x in r if not re.match(r"https?://\S+$", x.strip())) for r in csv.reader(io.StringIO(text))] if p.suffix.lower() == ".csv" else text.splitlines()
    for i, line in enumerate(lines, 1):
        for kind, act, w in risks(line):
            n += 1
            print("第 %d 行｜%s｜「%s」｜%s" % (i, kind, w, act))
    print("共 %d 处。没扫到不等于能上架。" % n)


def main():
    for s in (sys.stdout, sys.stderr):
        if hasattr(s, "reconfigure"):
            s.reconfigure(encoding="utf-8", errors="replace")
    p = argparse.ArgumentParser(description="产品档案与商品卡")
    s = p.add_subparsers(dest="do", required=True)
    q = s.add_parser("new"); q.add_argument("--case", required=True); q.add_argument("--name", required=True); q.add_argument("--site", default="美区"); q.add_argument("--file", nargs="+", required=True)
    for n in ("check", "page"):
        s.add_parser(n).add_argument("case")
    q = s.add_parser("confirm"); q.add_argument("case"); q.add_argument("id"); q.add_argument("--who", required=True); q.add_argument("--how", required=True); q.add_argument("--value"); q.add_argument("--report", action="store_true")
    s.add_parser("scan").add_argument("--file", required=True)
    a = p.parse_args()
    {"new": new, "check": check, "confirm": confirm, "page": page, "scan": scan}[a.do](a)


if __name__ == "__main__":
    main()
