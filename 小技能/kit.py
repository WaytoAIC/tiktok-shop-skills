# -*- coding: utf-8 -*-
"""小技能的检查脚本，17 个技能共用。只用 Python 自带的库，不联网，不花钱。

  python 小技能/kit.py <技能> <名字>          读 结果/<名字>/<技能>.json，检查、计算、出网页
  python 小技能/kit.py 截图 <名字> <视频>     发片前体检用：抽帧、量尺寸
  python 小技能/kit.py list                   列出 17 个技能
"""
import csv, io, json, re, sys, struct
from pathlib import Path

HERE = Path(__file__).resolve().parent
CAMP = HERE.parent
sys.path.insert(0, str(CAMP / "商品页与复刻"))
sys.dont_write_bytecode = True
try:
    import shangpin as S
    import fuke
except ImportError:
    print("✗ 找不到 商品页与复刻。整个仓要放在一起，不能只拷一个文件夹。")
    sys.exit(2)
from shangpin import E_, Raw, flat, number_ok, numbers, read, stop, table, tag

S.COLOR.update({"优先": "ok", "留": "ok", "先试": "ok", "过线": "ok", "合格": "ok", "没看到": "wait", "看不出": "wait", "要问": "wait", "补证据": "wait", "待选": "wait", "改": "no", "砍": "no", "必须转人": "no", "看到了": "no", "不合格": "no", "人看过再发": "ok", "补证": "wait", "放弃": "no", "可做": "ok", "打开看了": "ok", "没打开，要人去点": "wait", "有": "no", "没查完": "wait", "没查到": "wait"})
CJK = re.compile(r"[㐀-鿿]")


def K(name):
    return S.load(HERE / "口径.json")[name]


class Job:
    """一次检查：读 JSON，收集「要改的」和「要人办的」，最后出网页。"""

    def __init__(self, skill, name):
        self.skill, self.dir = skill, HERE / "结果" / name
        if not self.dir.is_dir():
            self.dir = HERE / "示例" / name
        self.d = S.load(self.dir / (skill + ".json"))
        if not isinstance(self.d, dict):
            stop("%s.json 最外层要是 { }" % skill)
        self.bad, self.todo, self.body, self.unseen = [], [], "", []
        self.dos = None
        if self.d.get("档案"):
            p = self.path(self.d["档案"])
            if p and p.is_file():
                p = p.parent
            if not p or not (p / "档案.json").is_file():
                stop("找不到产品档案：%s" % self.d["档案"])
            self.dos, worse = S.dossier(p, loud=False)
            self.bad += ["档案：" + x for x in worse if not x.startswith("事实里少了")]
            fake = [x for x in self.dos["事实"] if re.search("假设|示例|没有真", str((x.get("确认") or {}).get("怎么确认的")))]
            for x in fake:
                x["状态"] = "供应商说"
            if fake:
                self.todo.append("这份档案是示例，%s 的确认是假设的。练手可以，真要发出去，换成自己量过的" % "、".join(x["编号"] for x in fake))
        self.facts = {x["编号"]: x for x in (self.dos or {}).get("事实", [])}
        self.voices = {x["编号"]: x for x in (self.dos or {}).get("原话", [])}

    def path(self, p):
        p = str(p).replace("\\", "/")
        return next((q for q in (self.dir / p, CAMP / p, HERE / p, Path(p)) if q.exists()), None)

    def text(self, name):
        """材料正文。表格拆成格子再拼，免得引号转义对不上。"""
        p = self.path(name) or next((self.path(m) for m in self.d.get("材料") or [] if Path(str(m).replace("\\", "/")).name == Path(str(name).replace("\\", "/")).name), None)
        if not p or not p.is_file():
            return None
        t = read(p)
        if p.suffix.lower() == ".csv":
            t = " \n ".join(" , ".join(r) for r in csv.reader(io.StringIO(t)))
        return flat(t)

    def quote(self, q, where, need=True):
        """q = {"原文","文件"}，原文必须在文件里。"""
        if not q:
            if need:
                self.bad.append("%s 没有原话" % where)
            return False
        if not isinstance(q, dict):
            self.bad.append("%s 的原话要写成 {\"原文\": …, \"文件\": …}" % where)
            return False
        t = self.text(q.get("文件") or "")
        if t is None:
            self.bad.append("%s：找不到文件「%s」" % (where, q.get("文件")))
        elif len(flat(q.get("原文"))) < 2 or flat(q.get("原文")) not in t:
            self.bad.append("%s：「%s」在 %s 里找不到，要原样抄" % (where, str(q.get("原文"))[:40], q.get("文件")))
        else:
            return True
        return False

    def rows(self, key, cols, least=1, most=99):
        """查必填、可选值、数字。cols: {列: 类型}；类型 str 必填 / "?" 可空 / [可选值] / float / list。"""
        rs = self.d.get(key)
        if not isinstance(rs, list) or not rs:
            stop("%s.json 里没有「%s」" % (self.skill, key))
        if not least <= len(rs) <= most:
            self.bad.append("「%s」要 %d 到 %d 行，现在 %d 行" % (key, least, most, len(rs)))
        for i, r in enumerate(rs, 1):
            for c, k in cols.items():
                v = r.get(c)
                if k == "?":
                    continue
                if isinstance(k, list):
                    if v not in k:
                        self.bad.append("「%s」第 %d 行的「%s」只能是 %s" % (key, i, c, " / ".join(k)))
                elif k is float:
                    if not isinstance(v, (int, float)) or isinstance(v, bool):
                        self.bad.append("「%s」第 %d 行的「%s」要是数字" % (key, i, c))
                elif k is list:
                    if not isinstance(v, list) or not v:
                        self.bad.append("「%s」第 %d 行的「%s」是空的" % (key, i, c))
                elif not str(v if v is not None else "").strip():
                    self.bad.append("「%s」第 %d 行没写「%s」" % (key, i, c))
        return rs

    def fields(self, *names):
        for n in names:
            if self.d.get(n) in (None, "", [], {}):
                self.bad.append("没写「%s」" % n)

    def claim(self, text, refs, where, also="", unlock=True):
        """对外的一句话：有档案就按档案判，返回 能用 / 先验证 / 退回。"""
        got, why = S.judge(text, refs or [], self.dos or {"事实": [], "原话": []}, also)
        if got == "退回":
            self.bad.append("%s：%s" % (where, why))
        elif got == "先验证":
            self.todo.append("%s：%s" % (where, why))
        return got

    def risk(self, text, where, extra=()):
        """碰到风险词、口径里列的词，记成要改。"""
        for kind, _a, w in S.risks(text, self.dos or {"别人的牌子": self.d.get("别人的牌子") or []}):
            self.bad.append("%s 碰到「%s」：%s" % (where, w, kind))
        for name in extra:
            for w in K(name):
                m = re.search(w, str(text), re.I)
                if m:
                    self.bad.append("%s 碰到「%s」：%s" % (where, m.group(), name))

    def speed(self, text, lang, sec, where):
        L = S.rule()["视频"]["语言"].get(lang)
        if not L:
            self.bad.append("语言只能是 " + " / ".join(S.rule()["视频"]["语言"]))
            return
        n = len(str(text).split()) if L["按"] == "词" else len(re.sub(r"[\W_]", "", str(text)))
        if n > L["每秒"] * sec + 0.5:
            self.bad.append("%s 有 %d %s，%g 秒里最多念 %d %s" % (where, n, L["按"], sec, L["每秒"] * sec, L["按"]))

    def h(self, title, inner):
        self.body += "<h2>%s</h2>%s" % (E_(title), inner)

    def finish(self, title, lead, ask):
        top = "<h1>%s</h1><p class='mute'>%s</p>" % (E_(title), E_(lead))
        if self.bad:
            top += "<h2>还有 %d 处要改</h2><div class='box'>%s</div>" % (len(self.bad), "<br>".join(map(E_, self.bad)))
        top += "<h2>你来定</h2><div class='box'>%s</div>" % E_(ask)
        if self.todo:
            top += "<h2>要先办的事</h2><div class='box'>%s</div>" % "<br>".join("□ " + E_(x) for x in dict.fromkeys(self.todo))
        if self.unseen:
            self.h("这次没查的", "<div class='box'>%s</div>" % "<br>".join(map(E_, self.unseen)))
        out = self.dir / (self.skill + ".html")
        S.webpage(out, title, top + self.body)
        for b in self.bad:
            print("  ✗ " + b)
        for t in dict.fromkeys(self.todo):
            print("  □ " + t)
        print(lead)
        print("%s\n网页：%s" % ("有 %d 处要改，改好再跑一次" % len(self.bad) if self.bad else "✓ 通过", out))
        sys.exit(1 if self.bad else 0)


def refs(x):
    return " ".join(r if isinstance(r, str) else "%s：%s" % (r.get("文件"), r.get("摘录") or r.get("原文")) for r in x or [])


def said(q):
    return "“%s”" % q["原文"] if isinstance(q, dict) and q.get("原文") else ""


# ───────── 找品拿货 ─────────

def zhaopin(j):
    k = K("找品")
    j.fields("手上有什么", "工序或资源")
    yn = ["是", "否", "不确定"]
    rs = j.rows("小件", {"名称": str, "谁在什么场景用": str, "三秒动作": str, "用到的工序": list, "工序都做得了": ["是", "不确定"], "尺寸_厘米": list, "净重_克": float, "一份几件": float, "重量怎么估的": str, "带电": yn, "用了别人的牌子或形象": yn, "碰食品儿童皮肤": yn, "最大风险": str, "英文搜索词": str}, k["至少几个"], 15)
    have = j.d.get("工序或资源") or []
    for r in rs:
        why, ask, s = [], [], r.get("尺寸_厘米")
        for w in r.get("用到的工序") or []:
            if w not in have:
                j.bad.append("%s 用到「%s」，不在你写的工序或资源里" % (r.get("名称"), w))
        if not isinstance(s, list) or len(s) != 3 or not all(isinstance(x, (int, float)) and x > 0 for x in s) or not isinstance(r.get("净重_克"), (int, float)) or r["净重_克"] <= 0:
            j.bad.append("%s 的尺寸要写 [长, 宽, 高] 三个数，净重要大于 0；不准也要给个估计，写清怎么估的" % r.get("名称"))
            r["_"] = ("要问", "尺寸重量没写全", 0)
            continue
        if not numbers(r.get("重量怎么估的")):
            j.bad.append("%s 的「重量怎么估的」要写出算式" % r.get("名称"))
        box = [x + k["包装加边_厘米"] for x in s]
        bill = max(r["净重_克"] + k["包装加重_克"], box[0] * box[1] * box[2] / k["体积重除数"] * 1000)
        if bill > k["中_克"]:
            why.append("计费重约 %.0f 克，超过 %d" % (bill, k["中_克"]))
        if max(box) > k["最长边_厘米"]:
            why.append("最长边 %.0f 厘米" % max(box))
        if r.get("带电") == "是":
            why.append("带电")
        if r.get("用了别人的牌子或形象") == "是":
            why.append("用了别人的牌子或形象")
        for c in ("带电", "用了别人的牌子或形象"):
            if r.get(c) == "不确定":
                ask.append(c)
        if r.get("工序都做得了") == "不确定":
            ask.append("工厂做不做得了")
        if r.get("碰食品儿童皮肤") != "否":
            ask.append("碰食品、儿童或皮肤，要什么检测（先跑「侵权禁售初筛」，再问供应商要报告）")
        r["_"] = ("砍", "；".join(why), bill) if why else ("要问", "先问清：" + "、".join(ask), bill) if ask else ("留", "轻小件" if bill <= k["轻_克"] else "中等重量", bill)
    order = {"优先": 0, "留": 0, "要问": 1, "砍": 2}
    rs.sort(key=lambda r: order[r["_"][0]])                                # 同一档里保持 AI 给的顺序：最好拍的在前
    keep = [r for r in rs if r["_"][0] == "留"]
    for r in keep[:k["留几个"]]:
        r["_"] = ("优先", r["_"][1], r["_"][2])
    cell = lambda r: [Raw("<b>%s</b>" % E_(r.get("名称"))), Raw(tag(r["_"][0]) + " " + E_(r["_"][1])), r.get("谁在什么场景用"), r.get("三秒动作"), "、".join(r.get("用到的工序") or []), "一份 %s 件\n%s 厘米，净重 %s 克\n计费重约 %.0f 克\n%s" % (r.get("一份几件"), "×".join(map(str, r.get("尺寸_厘米") or [])), r.get("净重_克"), r["_"][2], r.get("重量怎么估的")), r.get("最大风险"), r.get("英文搜索词")]
    j.h("小件想法，能留的排前面", table(["小件", "结果", "谁用", "3 秒动作", "工序", "大小和重量（估计）", "最大风险", "去 TikTok Shop 搜"], [cell(r) for r in rs]))
    j.todo += ["拿「%s」去 TikTok Shop 搜 %s，看有没有人在卖、卖多少" % (r["名称"], r["英文搜索词"]) for r in keep[:k["留几个"]]]
    j.unseen = ["有没有人买，没查。这里只筛「能不能做、好不好寄」，需求要拿搜索词去看，或用「抄竞品」「亚马逊品转TK」。", "尺寸重量全是估的，打样以后称一次再算账。", "专利没查，用「侵权禁售初筛」。"]
    j.finish("手上资源找品 · " + str(j.d.get("手上有什么")), "%d 个想法：按估的大小算，做得出又好寄的 %d（前几个标了优先），要问 %d，砍 %d" % (len(rs), len(keep), sum(r["_"][0] == "要问" for r in rs), sum(r["_"][0] == "砍" for r in rs)), "先搜上面这几个词，看有没有人在卖。从搜过的里面挑最多 3 个打样；想做别的，先搜再说。")


def weigailiang(j):
    k = K("微改良")
    j.fields("品名")
    rs = j.rows("改法", {"改什么": str, "哪一类": ["换规格", "加配件", "组合装", "改包装", "改说明", "改材质", "改结构"], "买家原话": list, "要开模": ["是", "否", "不确定"], "供应商说能做": ["是", "还没问"], "别人多久能抄": str, "加多少成本": str, "拿样怎么验": str, "先问供应商": str}, 3, 6)
    for i, r in enumerate(rs, 1):
        ok = {flat(q["原文"]) for q in r.get("买家原话") or [] if j.quote(q, "第 %d 条改法" % i)}
        r["n"] = len(ok)
        r["_"] = "补证据" if r["n"] < k["至少几位买家"] else "要问" if r.get("要开模") != "否" or r.get("供应商说能做") != "是" else "先试"
        if numbers(r.get("加多少成本")) and not r.get("成本出处"):
            j.bad.append("第 %d 条写了成本数字，没写「成本出处」；不知道就写「要问」" % i)
    rs.sort(key=lambda r: ({"先试": 0, "要问": 1, "补证据": 2}[r["_"]], ["否", "不确定", "是"].index(r["要开模"]) if r.get("要开模") in ("否", "不确定", "是") else 3, -r["n"]))
    j.h("改法", table(["改什么", "结果", "买家怎么说", "要开模", "别人多久能抄", "加多少成本", "拿样怎么验", "先问供应商"], [[Raw("<b>%s</b>%s" % (E_(r.get("改什么")), "<br>" + tag(r.get("哪一类")))), Raw(tag(r["_"]) + " %d 条原话" % r["n"]), "\n".join(said(q) for q in r.get("买家原话") or []), r.get("要开模"), r.get("别人多久能抄"), r.get("加多少成本"), r.get("拿样怎么验"), r.get("先问供应商")] for r in rs]))
    j.todo += ["问供应商：" + str(r.get("先问供应商")) for r in rs if r["_"] != "补证据"][:3]
    j.unseen = ["按不同的原话数，评论表里没有买家身份，同一个人评两次的认不出来。", "改了以后卖不卖得动，没法在这里知道，小批试。", "改结构、改外观之前先查专利。"]
    n, m = (sum(r["_"] == x for r in rs) for x in ("先试", "要问"))
    j.finish("微改良方案 · " + str(j.d.get("品名")), "%d 条改法：%d 条现在就能试，%d 条先问供应商能不能做，%d 条证据还不够（不到 %d 条原话）" % (len(rs), n, m, len(rs) - n - m, k["至少几位买家"]), "先问排第一的那条，能做就拿样。先试一条，别几条一起改。改了哪条，就拿哪条去做内容。")


def jingpin(j):
    j.fields("竞品", "一句话结论")
    rs = j.rows("他说的", {"他的说法": dict, "中文": str, "他拿什么证明": ["有实测画面或数字", "只有一句话", "看不出"], "买家怎么说": ["买家认", "买家不认", "没人提"], "我怎么切": str}, 3, 8)
    for i, r in enumerate(rs, 1):
        j.quote(r.get("他的说法"), "第 %d 行的说法" % i)
        if r.get("买家怎么说") != "没人提":
            j.quote(r.get("买家原话"), "第 %d 行的买家原话" % i)
    rs.sort(key=lambda r: ["买家不认", "没人提", "买家认"].index(r["买家怎么说"]) if r.get("买家怎么说") in ("买家不认", "没人提", "买家认") else 3)
    j.h("他说的，和买家说的", table(["他说", "他拿什么证明", "买家", "买家原话", "我怎么切"], [["%s\n%s" % (said(r.get("他的说法")), r.get("中文")), r.get("他拿什么证明"), Raw(tag(r.get("买家怎么说"))), said(r.get("买家原话")), r.get("我怎么切")] for r in rs]))
    j.risk(" ".join(str(r.get("我怎么切")) for r in rs), "我怎么切", ("催单假话",))
    j.todo.append("「我怎么切」写的事，自己的货真能做到吗？拿样试过再说")
    j.unseen = ["只看了给的材料，没看他的视频和图。", "几条评论不代表全部买家，别拿来算占比。", "文案里不点名、不贬低他，只讲自己的。"]
    j.finish("竞品一页拆解 · " + str(j.d.get("竞品")), str(j.d.get("一句话结论")), "从「买家不认」的里面挑一条切进去。只挑一条。")


def xunjia(j):
    j.fields("我要的")
    need = j.d.get("我要的") or {}
    qty = need.get("数量")
    if not isinstance(qty, (int, float)) or qty <= 0 or not need.get("规格"):
        stop("「我要的」里要有 规格 和 数量")
    num = ("单价", "包装费_每件", "运费_整单", "税点_百分")
    rs = j.rows("供应商", {"名字": str, "规格对得上": ["是", "否", "没说"], "数": dict, "追问": str}, 2, 6)
    for r in rs:
        D, miss = r.get("数") or {}, []
        if r.get("规格对得上") == "没说":
            miss.append("规格")
        for c in num:
            x = D.get(c)
            if c == "税点_百分" and x == "不开票":
                D[c] = {"数": 0, "原文": "不开票"}
                j.todo.append("%s 不开票。你要票的话，这家不能选" % r.get("名字"))
            elif x in (None, "", "缺"):
                miss.append(c.split("_")[0])
                D[c] = None
            elif not isinstance(x, dict) or not isinstance(x.get("数"), (int, float)):
                j.bad.append("%s 的「%s」要写成 {\"数\":…, \"原文\":…, \"文件\":…}，没说就写「缺」" % (r.get("名字"), c))
                D[c] = None
            elif re.search("大概|大约|左右|估计|差不多|约|起(?!订)", str(x.get("原文"))):
                j.quote(x, "%s 的%s" % (r.get("名字"), c))
                miss.append("%s（只说了“%s”，不是准数）" % (c.split("_")[0], x.get("原文")))
                D[c] = None
            elif j.quote(x, "%s 的%s" % (r.get("名字"), c)) and x["数"] and not number_ok(x["数"], numbers(x["原文"])):
                j.bad.append("%s 的「%s」写 %g，原文里没有这个数" % (r.get("名字"), c, x["数"]))
        g = lambda c: D[c]["数"] if isinstance(D.get(c), dict) else None
        r["miss"], r["goods"] = miss, None if g("单价") is None or g("包装费_每件") is None else (g("单价") + g("包装费_每件")) * qty
        r["all"] = None if miss or r["goods"] is None or r.get("规格对得上") != "是" else (r["goods"] + g("运费_整单")) * (1 + g("税点_百分") / 100)
        if isinstance(D.get("税点_百分"), dict) and D["税点_百分"]["数"] and not re.search("运费", str(D["税点_百分"].get("原文"))):
            j.todo.append("问 %s：开票加的点，运费算不算在里面%s" % (r.get("名字"), "。下面先按算在里面算" if not miss and r.get("规格对得上") == "是" else ""))
        if r.get("规格对得上") == "否":
            r["miss"] = ["规格不一样，不能比"]
    good = sorted((r for r in rs if r["all"] is not None), key=lambda r: r["all"])
    show = lambda r, c: "缺" if not isinstance(r["数"].get(c), dict) else "不开票" if r["数"][c]["原文"] == "不开票" else "%g　%s" % (r["数"][c]["数"], said(r["数"][c]))
    money = lambda x: "算不了" if x is None else "%.2f 元" % x
    j.h("同一口径比", table(["项目"] + [r.get("名字") for r in rs], [["规格对得上"] + [r.get("规格对得上") for r in rs]] + [[c.replace("_", "，")] + [show(r, c) for r in rs] for c in num] + [["货款加包装（%g 件）" % qty] + [money(r["goods"]) for r in rs], ["到手总价"] + [money(r["all"]) for r in rs], ["到手每件"] + [money(r["all"] / qty if r["all"] is not None else None) for r in rs], ["还缺"] + ["、".join(r["miss"]) or "不缺" for r in rs], ["交期、售后"] + [str(r.get("交期和售后") or "缺") for r in rs]]))
    j.h("可以直接发的追问", "".join("<div class='box'><b>%s</b><br>%s</div>" % (E_(r.get("名字")), E_(r.get("追问"))) for r in rs))
    for r in rs:
        if r["miss"]:
            j.todo.append("问 %s：%s" % (r.get("名字"), "、".join(r["miss"])))
    j.unseen = ["页面「起」价和客服口头价都不算数，以同规格的书面报价为准。", "供应商靠不靠谱、货好不好，没查，先拿样。"]
    lead = "能比的 %d 家，最低 %s，到手每件 %.2f 元" % (len(good), good[0]["名字"], good[0]["all"] / qty) if len(good) > 1 else "现在还不能下结论谁便宜：%d 家里只有 %d 家报全了" % (len(rs), len(good))
    j.finish("1688 询价比价 · %s × %g" % (need["规格"], qty), lead, "追问发不发、发给谁。两家都报全以前，不要先付定金。")


def yanhuo(j):
    k = K("验货")
    j.fields("品名")
    rs = j.rows("项目", {"查什么": str, "怎么测": str, "多少算过": str, "这条线哪来的": ["供应商标的", "我自己定的", "平台或检测要求"], "拍什么": str, "不过怎么办": ["换样", "换一家", "改说明", "不做了"]}, 4, k["最多几项"])
    for i, r in enumerate(rs, 1):
        qs = r.get("买家原话") or []
        r["n"] = sum(j.quote(q, "第 %d 项" % i) for q in qs)
        if re.search(r"^\s*(缺|待定|合格|正常|没问题)", str(r.get("多少算过"))) or not (numbers(r.get("多少算过")) or re.search(r"没有|不|看不到|无|都|一致|能", str(r.get("多少算过")))):
            j.bad.append("第 %d 项的「多少算过」判不了。写一个数，或者一句能回答是 / 不是的话" % i)
        if r.get("这条线哪来的") == "供应商标的" and not j.quote(r.get("标的原文"), "第 %d 项的「标的原文」" % i):
            pass
    rs.sort(key=lambda r: -r["n"])
    blank = Raw("<br><br>")
    j.h("验货单，打印出来勾", table(["", "查什么", "怎么测", "多少算过", "这条线哪来的", "拍什么", "实测", "过？", "不过怎么办"], [[i, "%s%s" % (r.get("查什么"), "\n（至少 %d 条差评提到）" % r["n"] if r["n"] else ""), r.get("怎么测"), r.get("多少算过"), r.get("这条线哪来的"), r.get("拍什么"), blank, blank, r.get("不过怎么办")] for i, r in enumerate(rs, 1)]))
    j.h("买家怎么骂的", table(["查什么", "原话"], [[r.get("查什么"), "\n".join(said(q) for q in r.get("买家原话") or [])] for r in rs if r["n"]]))
    j.todo.append("「我自己定的」%d 条线，你认不认？不认现在改" % sum(r.get("这条线哪来的") == "我自己定的" for r in rs))
    j.unseen = ["用久了会不会变差，一次测不出来。", "家里测只能挑出明显的毛病，代替不了检测报告。", "一件样品好，不等于大货都好，大货要抽检。"]
    j.finish("拿样验货单 · " + str(j.d.get("品名")), "%d 项，差评提得多的排前面。样品到手照着测，录一遍视频" % len(rs), "每条「多少算过」你认不认。测完把实测数写进产品档案。")


def qinquan(j):
    kinds = K("侵权禁售八类")
    j.fields("品名", "看了什么")
    rs = j.rows("检查", {"类别": list(kinds), "结果": ["看到了", "没看到", "看不出"], "看到什么": str, "去查什么词": str}, 1, 16)
    for c in kinds:
        if c not in [r.get("类别") for r in rs]:
            j.bad.append("少查了一类：" + c)
    for r in rs:
        if r.get("结果") == "看到了" and len(str(r.get("看到什么"))) < 4:
            j.bad.append("「%s」写了看到了，要写清在哪、是什么" % r.get("类别"))
        if re.search(r"(没有|无|不存在|不会).{0,4}(侵权|风险|问题)|可以(卖|上架|放心)|安全", str(r.get("看到什么"))):
            j.bad.append("「%s」不许下「没风险」的结论，只写看到什么、没看到什么" % r.get("类别"))
    rs.sort(key=lambda r: ["看到了", "看不出", "没看到"].index(r["结果"]) if r.get("结果") in ("看到了", "看不出", "没看到") else 3)
    link = lambda c: Raw("<br>".join('<a href="%s" target="_blank">%s</a>' % (E_(u), E_(u.split("/")[2])) if u.startswith("http") else E_(u) for u in kinds.get(c, [])))
    j.h("八类逐条", table(["类别", "结果", "看到什么", "去哪查", "查这个词，或问这句话"], [[r.get("类别"), Raw(tag(r.get("结果"))), r.get("看到什么"), link(r.get("类别")), r.get("去查什么词")] for r in rs]))
    hit = [r for r in rs if r.get("结果") == "看到了"]
    j.todo += ["先停：%s。%s" % (r["类别"], r["看到什么"]) for r in hit] + ["去查 %s：%s" % (r["类别"], r["去查什么词"]) for r in rs if r.get("结果") == "看不出"]
    j.unseen = ["这是看图看字的初筛，没有进任何数据库查。「没看到」不等于没有。", "外观专利看图认不出来，卖得好、长得特别的款一定要自己查。", "拿不准的，问专业的知识产权律师。"]
    j.finish("侵权禁售初筛 · " + str(j.d.get("品名")), "八类里：看到了 %d，看不出 %d，没看到 %d" % tuple(sum(r.get("结果") == x for r in rs) for x in ("看到了", "看不出", "没看到")), "有「看到了」的，查清楚以前不拿货。要不要继续，你定。")


def host(u):
    h = re.sub(r"^[a-z]+://", "", str(u or "").strip().lower()).split("/")[0].split("?")[0].split("#")[0]
    return h[4:] if h.startswith("www.") else h


def zhuanli(j):
    k, kinds, d = K("专利查询"), K("侵权禁售八类"), j.d
    j.fields("品名", "站点", "类目", "外观要点")
    pics = d.get("图") or []
    pics = [pics] if isinstance(pics, str) else pics
    if not pics:
        stop("没有商品图。外观专利要拿图比，只看文字查不了。先找用户要一张图（自己的、供应商的都行），存进 结果/<名字>/ 再跑")
    site = d.get("站点")
    if site not in k["站点"]:
        j.bad.append("「站点」只能是 " + " / ".join(k["站点"]))
    libs = {n: x for n, x in k["库"].items() if x["站点"] == "全部" or site in x["站点"]}
    imgs = []
    for i, p in enumerate(pics, 1):
        if j.path(p) and j.path(p).is_file():
            imgs.append(picture(j, p, "图 %d" % i, least=300))
        else:
            j.bad.append("找不到图「%s」：把图存进 结果/<名字>/，这里写文件名" % p)
    NO = r"(不会|没有|并无|无|不存在|不)侵权|(没有|不存在|无)(相关)?(专利|商标)(?![号书])|可以(卖|上架|放心)|放心(卖|做)|安全|没有风险|无风险"

    # 第 1 步：粗筛，只当线索
    rs = j.rows("粗筛", {"类别": list(kinds), "结果": ["看到了", "看不出", "没看到"], "为什么可能有风险": str}, 8, 16)
    for c in kinds:
        if c not in [r.get("类别") for r in rs]:
            j.bad.append("粗筛少了一类：" + c)
    for r in rs:
        if re.search(NO, str(r.get("为什么可能有风险"))):
            j.bad.append("粗筛「%s」不许下「没风险」的结论，只写看到什么、为什么可能有事" % r.get("类别"))

    # 第 2 步：免费的官方库，没打开的不许写命中
    want = ["外观专利", "功能专利", "商标"]
    qs = j.rows("检索", {"查什么": want, "库": list(k["库"]), "检索式": str, "链接": str, "打开了没": ["打开看了", "没打开，要人去点"]}, 3, 20)
    for w in want:
        if w not in [q.get("查什么") for q in qs]:
            j.bad.append("少查了：" + w)
    gov = ("gov.vn", "go.th", "gov.my", "go.id", "gov.ph", "gov.sg")
    hits, shut = [], []
    for i, q in enumerate(qs, 1):
        w, lib = "检索第 %d 行" % i, k["库"].get(q.get("库"))
        if lib:
            if q["库"] not in libs:
                j.bad.append("%s：%s 不是查%s的库，换成：%s" % (w, q["库"], site, "、".join(n for n, x in libs.items() if q.get("查什么") in x["查"])))
            if q.get("查什么") in want and q["查什么"] not in lib["查"]:
                j.bad.append("%s：%s 查不了%s" % (w, q["库"], q["查什么"]))
            if host(q.get("链接")) != host(lib["网址"]):
                j.bad.append("%s 的链接不是 %s 的官方网址（%s）。别的网站查到的不算" % (w, q["库"], lib["网址"]))
        got = q.get("命中") or []
        if not isinstance(got, list):
            j.bad.append(w + " 的「命中」要写成 [ ]，没有就写 []")
            got = []
        if q.get("打开了没") != "打开看了":
            shut.append(q)
            if got:
                j.bad.append("%s 没打开库，却写了命中（%s）。没亲眼看到的号一个都不许写" % (w, "、".join(str(h.get("号") if isinstance(h, dict) else h) for h in got)))
            continue
        if not numbers(q.get("日期")):
            j.bad.append(w + " 写了打开看了，要写哪天查的")
        base = host(lib["网址"]) if lib else ""
        base = base if base.count(".") < 2 or base.split(".", 1)[1] in gov else base.split(".", 1)[1]
        for h in got:
            if not isinstance(h, dict):
                j.bad.append(w + " 的命中要写成 {\"号\":…, \"名称\":…, \"相似点\":…, \"链接\":…}")
                continue
            for c in ("号", "名称", "相似点", "链接"):
                if not str(h.get(c) or "").strip():
                    j.bad.append("%s 的命中「%s」没写「%s」" % (w, h.get("号") or h.get("名称"), c))
            n = re.sub(r"\D", "", str(h.get("号") or ""))
            if len(n) < 4 or n not in re.sub(r"\D", "", str(h.get("链接") or "")):
                j.bad.append("%s：命中的号「%s」和链接对不上。号照库里抄，链接要能打开这一条" % (w, h.get("号")))
            elif base and not (host(h["链接"]) == base or host(h["链接"]).endswith("." + base)):
                j.bad.append("%s：命中的链接不在 %s 的网站上" % (w, q["库"]))
            hits.append(dict(h, 库=q.get("库"), 查什么=q.get("查什么"), 日期=q.get("日期")))

    # 第 3 步：付费库，可以没有
    pay = d.get("付费比对") or {"用了没": "没用"}
    pay = pay if isinstance(pay, dict) else {"用了没": pay}
    used = pay.get("用了没") == "用了"
    if pay.get("用了没") not in ("用了", "没用"):
        j.bad.append("「付费比对」的「用了没」只能是 用了 / 没用；没有付费库就写 没用")
    if used:
        for c in ("用的什么", "日期", "结果"):
            if not str(pay.get(c) or "").strip():
                j.bad.append("付费比对用了，没写「%s」" % c)
        if pay.get("看到相近的") not in ("有", "没有"):
            j.bad.append("付费比对用了，「看到相近的」只能是 有 / 没有")
    m = re.search(r"\b(?:sk|pk|ak|key|token)[-_][A-Za-z0-9]{12,}|\b[A-Za-z0-9]{32,}\b", json.dumps(d, ensure_ascii=False))
    if m:
        j.bad.append("「%s…」像是一把 key。key 只放在环境变量里（例如 TROHUB_API_KEY），不写进任何文件" % m.group()[:4])

    # 第 4 步：结论
    ip = [r for r in rs if r.get("类别") in ("别人的牌子", "卡通影视名人", "外观专利", "功能专利")]
    near = bool(hits) or (used and pay.get("看到相近的") == "有")
    seen = [r["类别"] for r in ip if r.get("结果") == "看到了"]
    risk = "有" if near or seen else "没查完" if shut else "没查到"
    line = k["毛利门槛"]["无风险" if risk == "没查到" else "有风险"]
    end, why, pro, gm = d.get("结论"), d.get("依据"), d.get("交给专业的人"), d.get("广告前毛利率")
    if end not in ("可做", "补证", "放弃"):
        j.bad.append("「结论」只能是 可做 / 补证 / 放弃")
    if not isinstance(why, list) or not why:
        j.bad.append("「依据」要写成 [ ]，一条一句：查了什么、看到什么")
        why = []
    if re.search(NO, " ".join(map(str, why))):
        j.bad.append("依据里不许下「不侵权」「没有专利」这种结论，只写查了什么、看到什么")
    if not isinstance(pro, list) or not pro:
        j.bad.append("「交给专业的人」至少写一条")
        pro = []
    if gm is not None and (not isinstance(gm, (int, float)) or isinstance(gm, bool) or not -1 < gm < 1):
        j.bad.append("「广告前毛利率」是比例，27.7% 写 0.277；没算过就写 null")
        gm = None
    if end == "可做":
        if shut:
            j.bad.append("还有 %d 个库没打开，结论不能是「可做」，先写「补证」" % len(shut))
        if near:
            j.bad.append("查到了相近的号，AI 不能判可做。写「补证」，把号交给专业代理人看")
        if seen:
            j.bad.append("粗筛看到了%s，结论不能是「可做」" % "、".join(seen))
        if gm is not None and gm < line:
            j.bad.append("广告前毛利率 %.1f%% 不到门槛 %d%%，结论不能是「可做」" % (gm * 100, round(line * 100)))
    pct = "%d%%" % round(line * 100)
    money = "跑「算一单」，看「不投广告的利润率」够不够 %s；或者打开 算一单/计算器.html，打开「专利风险」开关" % pct if gm is None else "广告前毛利率 %.1f%% 不到门槛 %s：要么提价，要么压进价，在「算一单」里看「进价最高」" % (gm * 100, pct) if gm < line else ""

    # 网页
    link = lambda u, t="打开": Raw('<a href="%s" target="_blank">%s</a>' % (E_(u), E_(t))) if str(u).startswith(("http://", "https://")) else str(u or "")
    j.h("商品图", "<div class='box'>%s<br>外观要点：%s<br>站点：%s　类目：%s</div>" % ("　".join(imgs), E_(d.get("外观要点")), E_(site), E_(d.get("类目"))))
    rs.sort(key=lambda r: ["看到了", "看不出", "没看到"].index(r["结果"]) if r.get("结果") in ("看到了", "看不出", "没看到") else 3)
    j.h("第 1 步　粗筛（只当线索）", table(["类别", "结果", "为什么可能有风险"], [[r.get("类别"), Raw(tag(r.get("结果"))), r.get("为什么可能有风险")] for r in rs]))
    j.h("第 2 步　去哪查（%s，免费的官方库）" % site, table(["库", "查什么", "网址"], [[n, "、".join(x["查"]), link(x["网址"], x["网址"])] for n, x in libs.items()]) + "<p class='mute'>%s</p>" % E_(k["库的说明"]))
    cell = lambda q: Raw("<br><br>".join("<b>%s</b> %s<br>像的地方：%s%s<br>%s" % (E_(h.get("号")), E_(h.get("名称")), E_(h.get("相似点")), "<br>不同的地方：" + E_(h["不同点"]) if h.get("不同点") else "", link(h.get("链接"))) for h in q.get("命中") or [] if isinstance(h, dict)) or ("没看到相近的" if q.get("打开了没") == "打开看了" else "—"))
    j.h("证据表", table(["查什么", "库", "检索式（贴进搜索框）", "链接", "打开了没", "命中"], [[q.get("查什么"), q.get("库"), q.get("检索式"), link(q.get("链接")), Raw(tag(q.get("打开了没")) + ("<br>" + E_(q.get("日期")) if q.get("日期") else "")), cell(q)] for q in qs]))
    skip = "跳过：%s。没有付费库不算错，第 2 步的免费库照样要查" % (pay.get("为什么") or "没有付费库")
    j.h("第 3 步　付费库拿图比对（可选）", "<div class='box'>%s</div>" % ("用的：%s（%s）<br>看到相近的：%s<br>%s" % tuple(E_(pay.get(c)) for c in ("用的什么", "日期", "看到相近的", "结果")) if used else E_(skip)))
    if not used:
        print("第 3 步" + skip)
    say = {"有": "有：查到了相近的号，或者粗筛看到了别人的牌子、形象", "没查完": "没查完：还有库没打开，先按有风险算", "没查到": "没查到：三样都查了，没看到相近的。不等于没有"}[risk]
    j.h("第 4 步　结论", table(["算什么", "结果", "怎么来的"], [["结论", Raw(tag(end)), "AI 起草，你定"], ["专利风险", Raw(tag(risk)), say], [Raw("<b>毛利门槛</b>"), Raw("<b>%s</b>" % pct), "没专利风险 %d%%，有风险（或没查完）%d%%。经验值，不是官方规定" % (round(k["毛利门槛"]["无风险"] * 100), round(k["毛利门槛"]["有风险"] * 100))], ["广告前毛利率", "没填" if gm is None else Raw("%.1f%% %s" % (gm * 100, tag("过线" if gm >= line else "不合格"))), "算一单的「不投广告的利润率」"]])
        + "<div class='box'><b>依据</b><br>%s</div>" % "<br>".join(E_("· " + str(x)) for x in why))
    ask_sup = k["问供应商"] + [x for x in d.get("问供应商") or [] if x not in k["问供应商"]]
    j.h("问 1688 供应商（要书面回复，截图存好）", "<div class='box'>%s</div>" % "<br>".join("□ " + E_(x) for x in ask_sup))
    j.h("交给专业的人", "<div class='box'>%s</div>" % "<br>".join("□ " + E_(x) for x in pro))
    j.todo += ["去点开 %s，搜「%s」：%s" % (q.get("库"), q.get("检索式"), q.get("链接")) for q in shut]
    j.todo += ["把 %s（%s，%s）和商品图一起发给专业代理人，问会不会落进保护范围" % (h.get("号"), h.get("库"), h.get("查什么")) for h in hits]
    j.todo += ["问供应商上面 %d 个问题，要书面回复" % len(ask_sup)] + ([money] if money else [])
    j.unseen = ["这不是法律意见。AI 只有历史知识，专利每个月都在更新，这里的结论只当线索。要拿货、要备大货，找专业的知识产权代理人。", "还没公开的申请，免费库查不到（美国的外观专利要等授权才公开）。「没查到」不等于没有。", "版权（别人的图、包装上的画）和照抄别人商品页，这里没查。"]

    md = j.dir / "专利.md"
    if j.bad:
        if md.exists():
            md.unlink()
    else:
        c = lambda s: re.sub(r"\s*\n\s*", "<br>", str(s if s is not None else "")).replace("|", "\\|")
        out = ["# 专利与侵权查询 · %s" % d.get("品名"), "", "站点：%s　类目：%s" % (site, d.get("类目")), "", "外观要点：%s" % d.get("外观要点"), "",
               "**结论：%s**　专利风险：%s　毛利门槛：%s" % (end, risk, pct), "", "## 证据表", "", "| 查什么 | 库 | 检索式 | 链接 | 打开了没 | 命中 |", "|---|---|---|---|---|---|"]
        out += ["| %s |" % " | ".join(c(x) for x in (q["查什么"], q["库"], q["检索式"], q["链接"], q["打开了没"] + (" " + str(q["日期"]) if q.get("日期") else ""), "；".join("%s %s（像：%s）%s" % (h["号"], h["名称"], h["相似点"], h["链接"]) for h in q.get("命中") or []) or ("没看到相近的" if q["打开了没"] == "打开看了" else "—"))) for q in qs]
        out += ["", "## 付费库比对", "", ("%s，%s：%s（看到相近的：%s）" % (pay["用的什么"], pay["日期"], pay["结果"], pay["看到相近的"])) if used else skip, "", "## 依据", ""] + ["- " + str(x) for x in why]
        out += ["", "## 要问供应商", ""] + ["- " + x for x in ask_sup] + ["", "## 要交给专业的人", ""] + ["- " + str(x) for x in pro] + ["", "> " + j.unseen[0], ""]
        md.write_text("\n".join(out), encoding="utf-8")
        print("转给代理人的：%s" % md)
    j.finish("专利与侵权查询 · " + str(d.get("品名")), "结论：%s。专利风险：%s。毛利门槛按 %s。检索 %d 行，%d 行要你去点开，命中 %d 条" % (end, risk, pct, len(qs), len(shut), len(hits)),
             {"放弃": "AI 建议放弃。你同意就换品；不同意，把命中的号交给专业代理人再定。", "可做": "三样都查了，没看到相近的。拿不拿货你定；要备大货，先请代理人看一眼。"}.get(end, "先把「要先办的事」做完：没打开的库去点开，供应商的问题要到书面回复，有命中的交给专业代理人。做完再定拿不拿货。"))


def suanyidan(j):
    k = K("算一单")
    d = j.d
    P, cur, rate = d.get("实收售价"), d.get("币种"), d.get("汇率_人民币每单位")
    j.fields("品名", "币种")
    if not isinstance(P, (int, float)) or P <= 0:
        stop("「实收售价」要是大于 0 的数：扣完折扣以后买家付的钱")
    kinds = ["占售价", "每单_当地币", "每单_人民币", "每公斤_人民币", "占采购"]
    rs = j.rows("费用", {"项目": str, "怎么收": kinds, "来源": str}, 3, 20)
    miss = [r.get("项目") for r in rs if not isinstance(r.get("数"), (int, float)) or isinstance(r.get("数"), bool)]
    cn = any(r.get("怎么收") in kinds[2:] for r in rs)
    if cn and (not isinstance(rate, (int, float)) or rate <= 0):
        miss.append("汇率_人民币每单位")
    kg = d.get("带包装重量_公斤")
    if any(r.get("怎么收") == "每公斤_人民币" for r in rs) and (not isinstance(kg, (int, float)) or kg <= 0):
        miss.append("带包装重量_公斤")
    names = [str(r.get("项目")) for r in rs]
    if sum("采购" in n for n in names) != 1:
        j.bad.append("费用里要有一行、也只有一行项目名带「采购」")
    for want in ("佣金", "退货"):
        if not any(want in n for n in names):
            j.bad.append("少了「%s」这一项；真的没有就写 0，来源写清为什么" % want)
    if not any(re.search("尾程|履约|配送|派送|末端", n) for n in names):
        j.bad.append("少了「尾程配送」这一项：从当地仓送到买家手上的钱谁出？你出（包括平台从回款里代扣）就填实际金额，买家出就写 0；不知道就写 null")
    for r in rs:
        if r.get("怎么收") in ("占售价", "占采购") and isinstance(r.get("数"), (int, float)) and not 0 <= r["数"] < 1:
            j.bad.append("%s 是比例，6%% 写 0.06" % r.get("项目"))
        elif isinstance(r.get("数"), (int, float)) and r["数"] < 0:
            j.bad.append("%s 不能是负数" % r.get("项目"))
        if re.search("广告|投流", str(r.get("项目"))):
            j.bad.append("广告费不要写进费用，脚本倒算它最多能花多少")
    if miss or j.bad:
        j.h("已经有的", table(["项目", "怎么收", "数", "来源"], [[r.get("项目"), r.get("怎么收"), r.get("数") if r.get("数") is not None else "缺", r.get("来源")] for r in rs]))
        j.todo += ["补上：" + str(x) for x in miss]
        j.finish("算一单 · " + str(d.get("品名")), "缺 %d 格，不算。缺的不能当 0" % len(miss) if miss else "先改掉上面几处", "去把缺的问到。")
    buy = next(r for r in rs if "采购" in str(r["项目"]))

    def cost(r, up=1.0, who=None):
        x = r["数"] * (up if who is r else 1)
        b = buy["数"] * (up if who is buy else 1) / (rate if buy["怎么收"] == "每单_人民币" else 1)
        return {"占售价": P * x, "每单_当地币": x, "每单_人民币": x / (rate or 1), "每公斤_人民币": x * (kg or 0) / (rate or 1), "占采购": b * x}[r["怎么收"]]
    left = P - sum(cost(r) for r in rs)
    goal = d["想留的利润"] if isinstance(d.get("想留的利润"), (int, float)) else P * k["目标净利率"]
    ads, gm = left - goal, left / P
    add = sum(r["数"] for r in rs if r["怎么收"] == "占采购")
    cap = (cost(buy) * (1 + add) + ads) / (1 + add) * (rate if buy["怎么收"] == "每单_人民币" else 1)
    M = lambda x: "{:,.2f}".format(round(x, 2) + 0.0) if P < 1000 else "{:,.0f}".format(round(x) + 0.0)  # + 0.0：不显示「-0」
    j.h("结果", table(["算什么", "数", "怎么来的"], [["不投广告，一单剩", "%s %s" % (M(left), cur), "售价减掉下面所有费用"], ["不投广告的利润率", "%.1f%%" % (gm * 100), "剩的 ÷ 售价"], ["想留的利润", M(goal), "你填的" if isinstance(d.get("想留的利润"), (int, float)) else "按售价的 %d%%" % (k["目标净利率"] * 100)], [Raw("<b>一单最多花多少广告费</b>"), Raw("<b>%s</b>" % (M(ads) if ads > 0 else "没有空间")), "一单剩的 减 想留的"], ["保本 ROI", "%.2f" % (1 / gm) if gm > 0 else "投多少亏多少", "1 ÷ 不投广告的利润率"], ["留够利润，ROI 至少要到", "%.2f" % (P / ads) if ads > 0 else "到不了", "售价 ÷ 最多能花的广告费。后台的目标 ROI 往这个数上设"], ["进价最高", ("%.2f 元" % cap if buy["怎么收"] == "每单_人民币" else M(cap) + " " + str(cur)) if cap > 0 else "白送也不够", "一分广告不投，还能留住想留的利润"]]))
    rows = [[r["项目"], M(cost(r)), "%.1f%%" % (cost(r) / P * 100), M(sum(cost(x) for x in rs) - sum(cost(x, 1.2, r) for x in rs)), "%s %g" % (r["怎么收"].replace("_", "，"), r["数"]), r["来源"]] for r in rs]
    j.h("每一块钱去哪了", table(["项目", "一单多少（%s）" % cur, "占售价", "它涨两成，一单少赚", "怎么收", "来源"], sorted(rows, key=lambda x: -float(x[1].replace(",", "")))))
    for r in rs:
        if re.search("假设|估|猜|大概", str(r["来源"])):
            j.todo.append("%s 是估的（%s），问到真数再算一次" % (r["项目"], r["来源"]))
    j.unseen = ["房租、工资、软件费没算进来。", "活动叠券以后售价会变，变了要重算。"]
    v = "不投广告都在亏" if left <= 0 else "剩 %s，不够你想留的利润" % M(left) if ads <= 0 else "一单最多能花 %s %s 广告费，保本 ROI %.2f" % (M(ads), cur, 1 / gm)
    rate_src = str(d.get("汇率来源") or "")
    if cn and (not rate_src or re.search("假设|估|猜|大概", rate_src)):
        j.todo.append("汇率 %g 是%s，按当天的再算一次" % (rate, "估的" if rate_src else "哪来的没写"))
    guess = sum(bool(re.search("假设|估|猜|大概", str(r["来源"]))) for r in rs) + bool(cn and re.search("假设|估|猜|大概", rate_src))
    if guess:
        v = "试算（%d 项是估的）：" % guess + v
    print("不投广告一单剩 %s，利润率 %.1f%%" % (M(left), gm * 100))
    j.finish("算一单 · " + str(d["品名"]), v, "这个价能不能做。最怕「涨两成少赚最多」的那一项，先去把它问准。")


def kuisun(j):
    k, d = K("亏损线"), j.d
    need = ["能动用的钱", "最多能亏", "一次性支出", "每月固定支出", "押金和冻结款", "一款拿样", "一款首批货和运费", "一款广告测试"]
    miss = [n for n in need if not isinstance(d.get(n), (int, float)) or isinstance(d.get(n), bool) or d[n] < 0]
    src = d.get("来源") or {}
    for n in need:
        if n not in miss and not str(src.get(n) or "").strip():
            j.bad.append("「%s」没写来源：谁说的、哪天的" % n)
    if miss or j.bad:
        j.todo += ["问清：" + n for n in miss]
        j.finish("起步亏损线", "还缺 %d 个数，先不算" % len(miss) if miss else "先补来源", "缺的不能当 0。")
    m = k["固定支出备几个月"]
    fixed = d["一次性支出"] + d["每月固定支出"] * m
    if d["最多能亏"] > d["能动用的钱"]:
        j.bad.append("最多能亏的钱，比能动用的钱还多")
    per = d["一款拿样"] + d["一款首批货和运费"] + d["一款广告测试"]
    if per <= 0:
        stop("一款的测试费用是 0，不对")
    cash, lose = d["能动用的钱"] - fixed - d["押金和冻结款"], d["最多能亏"] - fixed
    room = min(cash, lose)
    n = max(0, int(room // per))
    v = "照这笔钱，最多能测 %d 款" % n if n >= k["至少测几款"] else "只够测 %d 款，一款没成就没有第二次机会，先把单款成本降下来" % n if n else "这笔钱不够测一款。先降单款成本，或者先不动"
    f = lambda x: "{:,.0f} 元".format(x)
    j.h("算出来的", table(["算什么", "数", "怎么来的"], [["先要备的现金", f(fixed + d["押金和冻结款"]), "一次性 + %d 个月固定 + 押金" % m], ["剩下能测品的钱", f(room), "取小的：手上的钱减掉要备的现金 = %s；能亏的钱减掉一次性和固定 = %s（押金按能退算）" % (f(cash), f(lose))], ["测一款最多亏", f(per), "拿样 + 首批货和运费 + 广告，按全亏算"], [Raw("<b>能测几款</b>"), Raw("<b>%d 款</b>" % n), "剩下的 ÷ 一款"], [Raw("<b>总的停手线</b>"), Raw("<b>再投一款就会亏过 %s，就别投</b>" % f(d["最多能亏"])), "你自己定的。每次投之前先算，不是亏到了才停"]]))
    cut = [["首批货减一半", d["一款首批货和运费"] / 2], ["广告测试减一半", d["一款广告测试"] / 2], ["首批不备货，先拿样拍片试", d["一款首批货和运费"]]]
    j.h("想多测几款，动哪一项", table(["怎么改", "一款省下", "能测几款"], [[a, f(b), "%d 款" % max(0, int(room // (per - b))) if per > b else "—"] for a, b in cut]))
    j.h("你给的数", table(["项目", "数", "来源"], [[x, f(d[x]), src.get(x)] for x in need]))
    if d["押金和冻结款"]:
        m2 = max(0, int(min(cash, lose - d["押金和冻结款"]) // per))
        j.todo.append("核实押金 %s 什么条件能退。万一退不回来，最多测 %d 款" % (f(d["押金和冻结款"]), m2))
    days = d.get("回款天数")
    if isinstance(days, (int, float)):
        j.todo.append("卖出去的钱约 %g 天后才到账（%s），出单后补货的钱要另外留" % (days, src.get("回款天数") or "没写来源，去后台核实"))
    else:
        j.todo.append("问清多少天回款")
    j.unseen = ["这里按「测一款亏一款」算，是最坏的情况，不是预测。", "没算你自己的时间。", "不构成投资建议。生活费和借来的钱不要放进来。"]
    j.finish("起步亏损线", v, "停手线写下来，给家里人或合伙人看一眼。到线就停，不临时加钱。")


# ───────── 做图做片 ─────────

def size(p):
    """PNG / JPEG 的宽高，不用装别的库。"""
    b = Path(p).read_bytes()
    if b[:8] == b"\x89PNG\r\n\x1a\n":
        return struct.unpack(">II", b[16:24])
    if b[:2] == b"\xff\xd8":
        i = 2
        while i + 9 < len(b):
            if b[i] != 0xFF:
                i += 1
                continue
            if 0xC0 <= b[i + 1] <= 0xCF and b[i + 1] not in (0xC4, 0xC8, 0xCC):
                h, w = struct.unpack(">HH", b[i + 5:i + 9])
                return w, h
            if b[i + 1] in (0xFF, 0x01) or 0xD0 <= b[i + 1] <= 0xD9:
                i += 1 if b[i + 1] == 0xFF else 2
                continue
            i += 2 + struct.unpack(">H", b[i + 2:i + 4])[0]
    return None


def picture(j, name, where, ratio=None, least=800):
    p = j.path(name) if name else None
    if not p or not p.is_file():
        j.bad.append("%s：找不到图「%s」，生成以后要存到这个文件夹里" % (where, name))
        return Raw("")
    s = size(p)
    if not s:
        j.bad.append("%s：%s 读不出尺寸，存成 jpg 或 png" % (where, name))
    else:
        if min(s) < least:
            j.bad.append("%s：%d×%d 太小，短边至少 %d" % (where, s[0], s[1], least))
        if ratio and abs(s[0] / s[1] - ratio[0] / ratio[1]) > 0.04:
            j.bad.append("%s：%d×%d 不是 %d:%d" % (where, s[0], s[1], ratio[0], ratio[1]))
    try:
        src = p.resolve().relative_to(j.dir.resolve()).as_posix()
    except ValueError:
        import shutil
        shutil.copy(str(p), str(j.dir / p.name))
        src = p.name
    return Raw('<img style="width:230px" src="%s" alt=""><br>%s' % (E_(src), "%d×%d" % s if s else ""))


def shangpintu(j):
    j.fields("品名", "原图", "不能变的")
    src = picture(j, j.d.get("原图"), "原图", least=300)
    yn = ["一样", "不一样", "看不清"]
    rs = j.rows("图", {"文件": str, "用途": ["白底主图", "场景图", "大小参照图", "细节图"], "提示词": str, "颜色": yn, "形状和比例": yn, "边和纹理": yn + ["细微差别"], "多出来或少掉的东西": str, "重出过几次": float}, 1, 8)
    out = []
    for i, r in enumerate(rs, 1):
        if r.get("用途") == "白底主图" and r.get("文件") == j.d.get("原图"):
            r["重出过几次"] = 0
        im = picture(j, r.get("文件"), "第 %d 张" % i)
        diff = [c for c in ("颜色", "形状和比例", "边和纹理") if r.get(c) == "不一样"]
        state = "能用"
        if diff and (r.get("重出过几次") or 0) < 1:
            j.bad.append("第 %d 张的%s和原图不一样，重出一次" % (i, "、".join(diff)))
            state = "重出"
        elif diff:
            state = "只能看看，别上架"
            j.todo.append("第 %d 张重出过还是不一样（%s），别上架。换一张更清楚的原图，或者直接实拍" % (i, "、".join(diff)))
        elif r.get("边和纹理") == "细微差别":
            state = "先验证"
            j.todo.append("第 %d 张的纹理有细微差别，拿实物比一眼再用" % i)
        if any(r.get(c) == "看不清" for c in ("颜色", "形状和比例", "边和纹理")):
            j.todo.append("第 %d 张有看不清的地方，放大和实物对一遍" % i)
        out.append([im, r.get("用途"), Raw(tag(state)), "颜色%s，形状%s，边和纹理%s" % (r.get("颜色"), r.get("形状和比例"), r.get("边和纹理")), r.get("多出来或少掉的东西"), r.get("提示词")])
    j.h("原图", "<div class='box'>%s<br>不能变的：%s</div>" % (src, E_(j.d.get("不能变的"))))
    j.h("生成的", table(["图", "用途", "能不能用", "和原图比", "多出来或少掉的", "提示词"], out))
    j.todo.append("拿实物对着看：买家收到的和图上一样吗？大小参照准不准？")
    j.unseen = ["图是 AI 生成的，场景里的大小比例可能不准，有尺寸的图要用实拍。", "平台对主图的文字、边框、AI 标注有要求，上传前看一眼最新规则。"]
    j.finish("商品图 · " + str(j.d.get("品名")), "%d 张图，AI 自己比过一遍。放大看边和纹理，再拿实物比" % len(rs), "哪几张能用。和实物有一点不一样，就不用。")


def lunbo(j):
    k = K("轮播")
    j.fields("品名", "语言", "配文")
    roles = ["钩子", "痛点", "证据", "怎么用", "规格", "打消顾虑", "下一步"]
    rs = j.rows("页", {"作用": roles, "图上的字": str, "中文": str, "画面": str, "依据": list, "图": "?"}, *k["几页"])
    if rs[0].get("作用") not in ("钩子", "痛点"):
        j.bad.append("第 1 页要是钩子或痛点")
    if rs[-1].get("作用") != "下一步":
        j.bad.append("最后一页要是「下一步」，告诉人去哪看")
    out = []
    for i, r in enumerate(rs, 1):
        t = str(r.get("图上的字") or "")
        if j.d.get("语言") != "中文" and CJK.search(t):
            j.bad.append("第 %d 页图上的字里有中文" % i)
        if len(t.split()) > k["每页最多几个词"]:
            j.bad.append("第 %d 页 %d 个词，最多 %d 个" % (i, len(t.split()), k["每页最多几个词"]))
        if re.search(r"supplier|according to|unconfirmed|not verified|listed as", t, re.I):
            j.bad.append("第 %d 页写了「供应商说」这类内部的话，没确认的就不要放上图" % i)
        got = j.claim(t, r.get("依据"), "第 %d 页" % i, r.get("中文"))
        out.append([i, r.get("作用"), picture(j, r["图"], "第 %d 页" % i, (9, 16)) if r.get("图") else "还没出图", t, r.get("中文"), r.get("画面"), refs(r.get("依据")), Raw(tag(got))])
    j.risk(j.d.get("配文"), "配文", ("催单假话",))
    j.h("一页一张", table(["页", "作用", "图", "图上的字", "中文", "画面", "依据", "能不能用"], out))
    j.h("配文", "<div class='box'>%s</div>" % E_(j.d.get("配文")))
    n = sum(bool(r.get("图")) for r in rs)
    j.unseen = ["图上的字有没有拼错，自己逐个字母看。", "背景音乐要在 TikTok 里选能商用的。"]
    j.finish("图文轮播 · " + str(j.d.get("品名")), "%d 页，出了 %d 张图" % (len(rs), n), "先看第 1 页：划到这里会不会停？不会就先改第 1 页" + ("。" if n == len(rs) else "，别急着出后面的图。"))


def kaitou(j):
    k = K("开头")
    types = ["痛点现场", "触感特写", "实测", "对比", "买家原话"]
    j.fields("品名", "只讲哪件事", "语言")
    rs = j.rows("开头", {"哪一种": types, "动作": str, "机位": str, "口播": str, "中文": str, "屏幕字": "?", "判退": str, "依据": list}, k["几个"], k["几个"])
    if len({r.get("哪一种") for r in rs}) < len(types):
        j.bad.append("五种各写一个：" + "、".join(types))
    out = []
    for r in rs:
        w = "「%s」" % r.get("哪一种")
        j.speed(r.get("口播"), j.d.get("语言"), k["最长_秒"], w)
        if r.get("哪一种") == "买家原话":
            j.quote(r.get("原话"), w)
            if isinstance(r.get("原话"), dict) and flat(r["原话"].get("原文")).strip(".!") not in flat(r.get("口播")) and flat(r.get("口播")).strip(".!") not in flat(r["原话"].get("原文")):
                j.bad.append("「买家原话」的口播要照原话念，可以只取一段")
        if r.get("哪一种") == "买家原话":
            got = j.claim(r.get("屏幕字") or "", r.get("依据"), w) if any(str(x).startswith("F") for x in r.get("依据") or []) else "能用"
        else:
            got = j.claim(" ".join(str(r.get(c) or "") for c in ("口播", "屏幕字")), r.get("依据"), w, r.get("中文"))
        out.append([r.get("哪一种"), r.get("动作"), r.get("机位"), "%s\n%s" % (r.get("口播"), r.get("中文")), r.get("屏幕字"), r.get("判退"), Raw(tag(got)), "□ 拍了　□ 发了"])
    j.h("五个开头，中段和结尾不动", table(["哪一种", "动作", "机位", "口播", "屏幕字", "判退", "能不能用", ""], out))
    j.todo.append("五条用同一段中段和结尾，只换开头，这样才知道是哪个开头管用。中段里的尺寸、数字也要先核实")
    j.unseen = ["哪个开头好，现在谁也不知道，发出去看前 3 秒的留存。", "借买家原话时，别露出对方名字和头像，也别说是自己的买家。"]
    j.finish("换 5 个开头 · " + str(j.d.get("品名")), "只讲一件事：%s" % j.d.get("只讲哪件事"), "先拍哪两个。拿不准，先拍「实测」和「痛点现场」。")


def jietu(name, video):
    c = HERE / "结果" / name
    v = next((p for p in (Path(video), CAMP / video, c / video) if p.is_file()), None)
    if not v:
        stop("找不到视频：%s" % video)
    if not fuke.ffmpeg():
        stop("这台电脑没有 FFmpeg。先运行 pip install imageio-ffmpeg，再来一次")
    log = fuke.ff("-i", v)[1]
    total = fuke.length(v)
    m = re.search(r"Video:.*?(\d{2,5})x(\d{2,5})", log)
    if not total or not m:
        stop("%s 打不开" % v.name)
    w, h = int(m.group(1)), int(m.group(2))
    r = re.search(r"rotat\w*\D+(-?\d+)", log)
    if r and abs(int(r.group(1))) % 180 == 90:
        w, h = h, w
    box = c / "体检截图"
    box.mkdir(parents=True, exist_ok=True)
    for f in box.glob("*.jpg"):
        f.unlink()
    at = [0.0, 0.5, 1.0, 2.0, 3.0]
    step = max(1.0, (total - 3) / 7)
    while at[-1] + step < total - 0.15 and len(at) < 13:
        at.append(round(at[-1] + step, 1))
    at.append(round(total - 0.15, 2))
    at = [t for t in at if t < total]
    safe = "drawbox=x=iw*0.82:y=ih*0.35:w=iw*0.18:h=ih*0.42:color=red@0.22:t=fill,drawbox=x=0:y=ih*0.78:w=iw:h=ih*0.22:color=red@0.22:t=fill"
    for t in at:
        fuke.ff("-y", "-ss", "%.2f" % t, "-i", v, "-frames:v", "1", "-vf", "scale=-2:640," + safe, "-q:v", "4", box / ("%05.1f秒.jpg" % t))
    S.save(c / "视频信息.json", {"文件": v.name, "时长_秒": total, "宽": w, "高": h, "有声音": "Audio:" in log, "MB": round(v.stat().st_size / 1e6, 1), "截图": [f.name for f in sorted(box.glob("*.jpg"))]})
    n = len(list(box.glob("*.jpg")))
    print("时长 %.1f 秒，%d×%d，%s声音\n%d 张截图在 %s\n红色是手机上大概会被按钮、文案挡住的地方。一张一张看，再写 体检.json。" % (total, w, h, "有" if "Audio:" in log else "没有", n, box))


def tijian(j):
    info = S.load(j.dir / "视频信息.json")
    if j.d.get("片子是谁的") not in ("自己拍的", "AI 生成的", "达人拍的", "别人的", "没说"):
        j.bad.append("「片子是谁的」只能是 自己拍的 / AI 生成的 / 达人拍的 / 别人的 / 没说")
    items = ["前3秒看得出卖什么", "有看得见的证据", "商品从头到尾一个样", "字和商品没被挡住", "没有画面穿帮", "效果买家也做得到", "结尾说了下一步"]
    rs = j.rows("检查", {"查什么": items, "结果": ["过", "改", "看不出"], "第几秒": str, "看到什么": str, "怎么改": "?"}, 7, 7)
    for x in items:
        if x not in [r.get("查什么") for r in rs]:
            j.bad.append("少查了：" + x)
    shots = " ".join(info["截图"])
    for r in rs:
        if r.get("结果") == "改" and not str(r.get("怎么改") or "").strip():
            j.bad.append("「%s」要写怎么改" % r.get("查什么"))
        if r.get("结果") != "看不出" and not numbers(r.get("第几秒")):
            j.bad.append("「%s」要写第几秒看到的" % r.get("查什么"))
        elif any(n > info["时长_秒"] + 0.1 for n in numbers(r.get("第几秒"))):
            j.bad.append("「%s」写的秒数超过片长" % r.get("查什么"))
    hard = []
    if abs(info["宽"] / info["高"] - 9 / 16) > 0.03:
        hard.append("%d×%d，不是 9:16 竖屏" % (info["宽"], info["高"]))
    if min(info["宽"], info["高"]) < 540:
        hard.append("画面太小，短边只有 %d" % min(info["宽"], info["高"]))
    if not info["有声音"]:
        hard.append("没有声音")
    if info["时长_秒"] < 5:
        hard.append("只有 %.1f 秒" % info["时长_秒"])
    words = " ".join(str(j.d.get(c) or "") for c in ("屏幕上的字", "配文", "口播"))
    hits = ["%s：「%s」" % (a, w) for a, _b, w in S.risks(words, {"别人的牌子": j.d.get("别人的牌子") or []})]
    for w in K("催单假话"):
        m = re.search(w, words, re.I)
        if m:
            hits.append("催单的话要有依据：「%s」" % m.group())
    fix = [r for r in rs if r.get("结果") == "改"]
    j.h("硬指标", "<div class='box'>%.1f 秒，%d×%d，%s声音，%s MB<br>%s</div>" % (info["时长_秒"], info["宽"], info["高"], "有" if info["有声音"] else "没有", info["MB"], "<br>".join(map(E_, hard + hits)) or "没发现问题"))
    rs.sort(key=lambda r: ["改", "看不出", "过"].index(r["结果"]) if r.get("结果") in ("改", "看不出", "过") else 3)
    j.h("七条逐项", table(["查什么", "结果", "第几秒", "看到什么", "怎么改"], [[r.get("查什么"), Raw(tag(r.get("结果"))), r.get("第几秒"), r.get("看到什么"), r.get("怎么改")] for r in rs]))
    j.h("截图", "<div class='scroll' style='white-space:nowrap'>%s</div><p class='mute'>红色是手机上大概会被按钮、文案挡住的地方，不同手机不一样。</p>" % "".join('<span style="display:inline-block;margin-right:8px"><img style="width:150px" src="体检截图/%s" alt=""><br>%s</span>' % (E_(s), E_(s[:-4].lstrip("0") or "0")) for s in info["截图"]))
    j.todo += ["改 %s：%s" % (r["查什么"], r.get("怎么改")) for r in fix] + ["发之前核实 %s：%s" % (r["查什么"], r.get("怎么改") or r.get("看到什么")) for r in rs if r.get("结果") == "看不出"] + hard + hits + ["戴耳机听一遍：AI 听不到声音" + ("" if j.d.get("口播") else "。口播稿没给，口播里的风险词也没查")]
    if j.d.get("片子是谁的") == "AI 生成的":
        j.todo += ["发的时候打开「AI 生成内容」标注", "AI 演示的效果不算证据：拿实物照着做一遍，做得到才发"]
    if j.d.get("片子是谁的") in ("达人拍的", "别人的", "没说"):
        j.todo.insert(0, "先确认这条片你有权发：画面、人脸、音乐。没有授权就先不发")
    j.unseen = ["声音没听。", "音乐版权、肖像授权没查。", "会不会火，体检看不出来。"]
    n = len(fix) + len(hard) + len(hits)
    j.finish("发片前体检 · " + info["文件"], "有 %d 处建议改" % n if n else "七条都没发现要改的，还剩耳朵听", "改不改、发不发。" + ("先改：%s。" % min(fix, key=lambda r: items.index(r["查什么"]))["查什么"] if fix else ""))


def duoyu(j):
    j.fields("原文文件", "原文语言")
    langs = [x for x in S.rule()["视频"]["语言"]]
    rs = j.rows("句子", {"原句": str, "译文": dict, "回译": dict, "保持不变的": "?", "要先核实": "?"}, 1, 40)
    src = j.text(j.d.get("原文文件") or "")
    if src is None:
        stop("找不到原文文件：%s" % j.d.get("原文文件"))
    want = j.d.get("翻成") or []
    for x in want:
        if x not in langs:
            j.bad.append("语言只能是 " + " / ".join(langs))
    if not want:
        j.bad.append("没写「翻成」哪几种语言")
    for i, r in enumerate(rs, 1):
        if flat(r.get("原句")) not in src:
            j.bad.append("第 %d 句的原句在原文里找不到" % i)
        if str(r.get("要先核实") or "").strip():
            j.todo.append("第 %d 句先别发：%s" % (i, r["要先核实"]))
        for lang in want:
            t, b = (r.get("译文") or {}).get(lang), (r.get("回译") or {}).get(lang)
            if not t or not b:
                j.bad.append("第 %d 句少了%s的译文或回译" % (i, lang))
                continue
            have = numbers(r["原句"])
            # 越南语、印尼语用逗号当小数点：两种读法都算
            got = numbers(t) | numbers(re.sub(r"(?<=\d),(?=\d{1,2}(?!\d))", ".", t.replace(".", ""))) | numbers(re.sub(r"(?<=\d),(?=\d{1,2}(?!\d))", ".", t))
            lost = [n for n in have if not number_ok(n, got)]
            if lost:
                j.bad.append("第 %d 句%s：原句的 %s 不见了或变了" % (i, lang, "、".join("%g" % n for n in lost)))
            if lang != "中文" and CJK.search(t):
                j.bad.append("第 %d 句%s译文里夹着中文" % (i, lang))
            for w in [x for x in str(r.get("保持不变的") or "").split("；") if x.strip()]:
                if flat(w) not in flat(t):
                    j.bad.append("第 %d 句%s：「%s」说好不翻，译文里没有" % (i, lang, w))
            j.risk(t, "第 %d 句%s" % (i, lang))
    for lang in want:
        j.h(lang, table(["原句", lang, "直译回来", "母语的人看过？"], [[Raw(E_(r.get("原句")) + ("<br>" + tag("先验证") if str(r.get("要先核实") or "").strip() else "")), (r.get("译文") or {}).get(lang), (r.get("回译") or {}).get(lang), "□"] for r in rs]))
    j.todo.append("找一位懂当地话的人看一遍，问他：这像当地人说的吗？")
    j.unseen = ["译文地不地道，没人看过。回译对得上，只说明意思没跑。"]
    j.finish("多语言改写", "%d 句，翻成%s。数字对过了，意思对不对看回译" % (len(rs), "、".join(want)), "看回译那一列，哪句意思跑了就说哪句。没经过懂当地话的人看，先别发。")


def zhibo(j):
    k = K("直播")
    j.fields("品名", "语言", "答不了时说", "答不了时说_中文")
    segs = ["开场", "演示", "答疑", "催单"]
    rs = j.rows("提词", {"段": segs, "秒": float, "口播": str, "中文": str, "手上做什么": str, "依据": "?"}, 4, 24)
    for x in segs:
        if x not in [r.get("段") for r in rs]:
            j.bad.append("少了「%s」" % x)
    qa = j.rows("常问", {"问": str, "问_中文": str, "能答吗": ["能答", "先去问"], "答": "?", "答_中文": "?"}, 5, 12)
    out, total = [], 0
    for i, r in enumerate(rs, 1):
        sec = r["秒"] if isinstance(r.get("秒"), (int, float)) else 0
        total += sec
        j.speed(r.get("口播"), j.d.get("语言"), sec, "第 %d 段" % i)
        j.risk(r.get("口播"), "第 %d 段" % i, ("催单假话",))
        if re.search(r"supplier|unconfirmed|not (?:been )?(?:verified|confirmed|tested)", str(r.get("口播")), re.I):
            j.bad.append("第 %d 段对着观众念了「没确认」，没确认的整句不要放进提词" % i)
        got = j.claim(r.get("口播"), r.get("依据"), "第 %d 段" % i, r.get("中文")) if r.get("依据") else "不涉及商品"
        if not r.get("依据") and numbers(r.get("口播")):
            j.bad.append("第 %d 段有数字，没写依据" % i)
        out.append([r.get("段"), "%g 秒" % sec, r.get("口播"), r.get("中文"), r.get("手上做什么"), Raw(tag(got))])
    if not k["时长_秒"][0] <= total <= k["时长_秒"][1]:
        j.bad.append("一轮 %g 秒，要在 %d 到 %d 秒之间" % (total, k["时长_秒"][0], k["时长_秒"][1]))
    for i, q in enumerate(qa, 1):
        if q.get("能答吗") == "能答":
            if not q.get("答") or not q.get("答_中文"):
                j.bad.append("常问第 %d 条没写答案" % i)
            else:
                j.claim(q.get("答"), q.get("依据"), "常问第 %d 条" % i, q.get("答_中文"))
        else:
            j.todo.append("开播前搞清楚：" + str(q.get("问_中文")))
    j.h("提词，照着循环", table(["段", "多久", "口播", "中文", "手上做什么", "能不能用"], out))
    j.h("观众会问", table(["问", "答"], [["%s\n%s" % (q.get("问"), q.get("问_中文")), "%s\n%s" % (q.get("答"), q.get("答_中文")) if q.get("能答吗") == "能答" else "开播前要问清。被问到就说：%s\n%s" % (j.d.get("答不了时说"), j.d.get("答不了时说_中文"))] for q in qa]))
    j.unseen = ["平台直播规则、当地语言地不地道，没查。"]
    wait = [x for x in j.todo if "先确认" in x or "档案是示例" in x]
    j.finish("直播提词卡 · " + str(j.d.get("品名")) + ("（仅供彩排）" if wait else ""), ("有没核实的事实，现在只能彩排。" if wait else "") + "一轮 %d 分 %d 秒，%d 个常问，其中 %d 个开播前要先问清" % (total // 60, total % 60, len(qa), sum(q.get("能答吗") == "先去问" for q in qa)), "先对着手机练一轮，念着别扭的那句告诉它改。")


# ───────── 回话 ─────────

def kefu(j):
    j.fields("品名")
    what = ["退货退款", "质量问题", "受伤或安全", "物流", "怎么用", "和描述不符", "骂人", "夸奖", "其他"]
    rs = j.rows("消息", {"原话": dict, "中文": str, "什么事": what, "谁来": ["人看过再发", "必须转人"], "为什么": str, "回复": str, "回复_中文": str, "还差什么信息": "?"}, 1, 60)
    out = []
    for i, r in enumerate(rs, 1):
        w = "第 %d 条" % i
        j.quote(r.get("原话"), w)
        t = str((r.get("原话") or {}).get("原文") if isinstance(r.get("原话"), dict) else "")
        danger = re.search(r"\b(hurt|injur\w*|bleed\w*|burn(?:ed|t)?|hospital|allerg\w*|rash|lawyer|sue|lawsuit|unsafe|shock(?:ed)?|fire|fell|slipped)\b|受伤|过敏|起火|律师|医院|漏电", t, re.I)
        if (danger or r.get("什么事") == "受伤或安全") and r.get("谁来") != "必须转人":
            j.bad.append("%s 说到受伤、安全或法律，必须转人" % w)
        if re.search(r"[\w.]+@[\w.]+|\b\d{10,}\b", t):
            j.todo.append("%s 的原话里有邮箱或长号码，截图、转发前先遮掉" % w)
        j.risk(r.get("回复"), w + "的回复", ("承诺词", "改评词"))
        if r.get("依据"):
            j.claim(r.get("回复"), r.get("依据"), w + "的回复", r.get("回复_中文"))
        elif numbers(r.get("回复")):
            j.bad.append("%s 的回复里有数字，没写依据" % w)
        out.append([i, "%s\n%s" % (said(r.get("原话")), r.get("中文")), r.get("什么事"), Raw(tag(r.get("谁来")) + "<br>" + E_(r.get("为什么"))), "%s\n\n%s" % (r.get("回复"), r.get("回复_中文")), r.get("还差什么信息")])
    out.sort(key=lambda x: "必须转人" not in x[3])
    j.h("逐条", table(["", "买家说", "什么事", "谁来", "回复草稿", "还差什么"], out))
    n = sum(r.get("谁来") == "必须转人" for r in rs)
    j.unseen = ["一条都没有发出去。", "退不退、赔不赔，按你店铺的规则定，草稿里没有替你答应。"]
    j.finish("客服和差评回复 · " + str(j.d.get("品名")), "%d 条，%d 条必须转人" % (len(rs), n), "先看「必须转人」的。其他的改顺了再发，别原样群发。")


def daren(j):
    j.fields("品名")
    mode = j.d.get("做什么")
    if mode not in ("首信", "回信"):
        stop("「做什么」只能是 首信 或 回信")
    ok = j.d.get("我答应过的") or ""
    out = []

    def promise(t, w):
        odd = [n for n in numbers(t) if not number_ok(n, numbers(ok)) and not any(number_ok(n, numbers(f["值"])) for f in j.facts.values())]
        if odd:
            j.bad.append("%s 里的数字 %s，你没答应过，档案里也没有" % (w, "、".join("%g" % n for n in odd)))
        for word, name in ((r"commission|佣金", "佣金"), (r"free sample|send you (?:a|one)|样品", "寄样"), (r"spark ads?|authori[sz]|授权", "授权")):
            if re.search(word, t, re.I) and not re.search(name, ok):
                j.bad.append("%s 提到%s，「我答应过的」里没有" % (w, name))
    cnt = lambda t: len([x for x in re.split(r"(?<=[.!?。！？])\s+", t.strip()) if x])
    if mode == "首信":
        rs = j.rows("信", {"达人": str, "为什么找ta": dict, "为什么_白话": str, "信": str, "中文": str}, 1, 20)
        for r in rs:
            w = str(r.get("达人"))
            j.quote(r.get("为什么找ta"), w + " 的依据")
            t = str(r.get("信") or "")
            if cnt(t) > K("首信")["最多几句"]:
                j.bad.append("%s 的信有 %d 句，最多 %d 句" % (w, cnt(t), K("首信")["最多几句"]))
            if t.count("?") + t.count("？") != 1:
                j.bad.append("%s 的信要正好问一个问题" % w)
            if not re.search(r"【[^】]*】", t) and not r.get("看过的作品"):
                j.bad.append("%s：没看过 ta 的作品，信里要留一个【看完 ta 最近一条挂车视频后填】" % w)
            if r.get("看过的作品"):
                j.quote(r["看过的作品"], w + " 看过的作品")
            promise(re.sub(r"【[^】]*】|@[\w.]+", "", t).replace(w.strip("@"), ""), w + " 的信")
            j.risk(t, w + " 的信")
            out.append([w, "%s\n表里：%s" % (r.get("为什么_白话"), said(r.get("为什么找ta"))), t, r.get("中文"), "□ 看了 ta 的视频　□ 填了空　□ 发了"])
        base = [set(re.findall(r"\w+", re.sub(r"【[^】]*】", "", str(r.get("信"))).lower())) for r in rs]
        for a in range(len(rs)):
            for b in range(a):
                if base[a] and len(base[a] & base[b]) / len(base[a] | base[b]) > 0.7:
                    j.bad.append("%s 和 %s 的信太像，遮住名字分不出是发给谁的" % (rs[a].get("达人"), rs[b].get("达人")))
        j.h("首信草稿", table(["达人", "为什么找 ta", "信", "中文", "发之前"], out))
        j.todo.append("每人先去看一条挂车视频，把【】填上再发")
        j.finish("达人首信 · " + str(j.d["品名"]), "%d 封草稿，都没发" % len(rs), "发给谁，由你一封一封发。【】没填的不许发。")
    asks = ["问规格", "要报价", "要样品", "谈授权", "要付费合作", "答应了", "婉拒", "催进度", "看不明白"]
    rs = j.rows("来信", {"原话": dict, "中文": str, "ta要什么": list, "回信": str, "回信_中文": str, "要你定的": "?"}, 1, 30)
    for i, r in enumerate(rs, 1):
        w = "第 %d 封" % i
        j.quote(r.get("原话"), w)
        promise(str(r.get("回信") or ""), w + "回信")
        j.risk(r.get("回信"), w + "回信")
        if r.get("依据"):
            j.claim(r.get("回信"), r.get("依据"), w + "回信", r.get("回信_中文"))
        want = r.get("ta要什么") if isinstance(r.get("ta要什么"), list) else []
        for x in want:
            if x not in asks:
                j.bad.append("%s 的「ta要什么」只能从这里选：%s" % (w, " / ".join(asks)))
        deal = [x for x, k in (("要报价", "佣金"), ("要样品", "寄样"), ("谈授权", "授权"), ("要付费合作", "付费")) if x in want and not re.search(k, ok)]
        if deal and not str(r.get("要你定的") or "").strip():
            j.bad.append("%s 在%s，你还没答应过，要写清哪件事等人定" % (w, "、".join(deal)))
        if r.get("要你定的"):
            j.todo.append("%s：%s" % (w, r["要你定的"]))
        out.append([i, "%s\n%s" % (said(r.get("原话")), r.get("中文")), "、".join(want), "%s\n\n%s" % (r.get("回信"), r.get("回信_中文")), r.get("要你定的")])
    j.h("逐封", table(["", "ta 说", "ta 要什么", "回信草稿", "要你定的"], out))
    j.finish("达人回信 · " + str(j.d["品名"]), "%d 封草稿，都没发" % len(rs), "；".join(str(r["要你定的"]) for r in rs if r.get("要你定的")) or "草稿顺不顺，顺了你自己发。")


SKILLS = {"找品": ("手上资源找品", zhaopin), "微改良": ("微改良方案", weigailiang), "竞品": ("竞品一页拆解", jingpin), "询价": ("1688询价比价", xunjia), "验货": ("拿样验货单", yanhuo), "初筛": ("侵权禁售初筛", qinquan), "专利": ("专利与侵权查询", zhuanli), "算账": ("算一单", suanyidan), "亏损线": ("起步亏损线", kuisun),
          "商品图": ("商品图", shangpintu), "轮播": ("图文轮播", lunbo), "开头": ("换五个开头", kaitou), "体检": ("发片前体检", tijian), "多语": ("多语言改写", duoyu), "直播": ("直播提词卡", zhibo), "客服": ("客服差评回复", kefu), "达人": ("达人首信回信", daren)}


def main():
    for s in (sys.stdout, sys.stderr):
        if hasattr(s, "reconfigure"):
            s.reconfigure(encoding="utf-8", errors="replace")
    a = sys.argv[1:]
    if not a or a[0] in ("list", "-h", "--help"):
        print(__doc__)
        for k, (n, _f) in SKILLS.items():
            print("  %s　→　%s/SKILL.md" % (k, n))
        return
    if a[0] == "截图" and len(a) == 3:
        return jietu(a[1], a[2])
    if a[0] not in SKILLS or len(a) != 2:
        stop("用法：python 小技能/kit.py <技能> <名字>。技能有：" + " ".join(SKILLS))
    SKILLS[a[0]][1](Job(a[0], a[1]))


if __name__ == "__main__":
    main()
