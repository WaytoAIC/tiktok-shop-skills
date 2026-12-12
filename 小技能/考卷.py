# -*- coding: utf-8 -*-
"""换了电脑，或者改了 口径.json、kit.py 以后跑一遍：python 考卷.py。不联网，不花钱，不碰 结果/。"""
import contextlib, copy, io, json, re, shutil, sys, tempfile
from pathlib import Path

sys.dont_write_bytecode = True
for s in (sys.stdout, sys.stderr):
    if hasattr(s, "reconfigure"):
        s.reconfigure(encoding="utf-8", errors="replace")
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import kit  # noqa: E402

bad, count = [], 0
TMP = Path(tempfile.mkdtemp(prefix="考卷 "))
MAT = "商品页与复刻/示例/地垫"
VOC = "地垫低星评论_自编.csv"
Q = lambda t, f=VOC: {"原文": t, "文件": f}


def ask(name, ok, got=""):
    global count
    count += 1
    if not ok:
        bad.append(name)
        print("错  %s\n     得到：%s" % (name, got))


def run(skill, d, files=None):
    """在临时文件夹里跑一次，返回 (退出码, 屏幕上的字, 网页)。"""
    c = TMP / "结果" / "测"
    c.mkdir(parents=True, exist_ok=True)
    for f, t in (files or {}).items():
        (c / f).write_bytes(t if isinstance(t, bytes) else t.encode("utf-8"))
    kit.S.save(c / (skill + ".json"), d)
    page, out, code = c / (skill + ".html"), io.StringIO(), 0
    if page.exists():
        page.unlink()
    real, kit.HERE = kit.HERE, TMP
    try:
        with contextlib.redirect_stdout(out):
            kit.SKILLS[skill][1](kit.Job(skill, "测"))
    except SystemExit as e:
        code = e.code
    finally:
        kit.HERE = real
    return code, out.getvalue(), page.read_text(encoding="utf-8") if page.exists() else ""


def change(d, f):
    d = copy.deepcopy(d)
    f(d)
    return d


def png(w, h):
    import struct, zlib
    ch = lambda t, b: struct.pack(">I", len(b)) + t + b + struct.pack(">I", zlib.crc32(t + b) & 0xFFFFFFFF)
    return b"\x89PNG\r\n\x1a\n" + ch(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 0, 0, 0, 0)) + ch(b"IDAT", zlib.compress((b"\0" + b"\xff" * w) * h)) + ch(b"IEND", b"")


def check(skill, good, wrong, files=None, expect=""):
    """good 要过；wrong 里每一条改坏一处，要退回并说出原因。"""
    code, out, page = run(skill, good, files)
    ask("%s：好的答卷能过" % skill, code == 0 and "<h1>" in page and expect in out, out)
    for name, f, want in wrong:
        code, out, _p = run(skill, change(good, f), files)
        ask("%s：%s，拦住" % (skill, name), code != 0 and want in out, out)


def main():
    shutil.copy(str(HERE / "口径.json"), str(TMP / "口径.json"))
    for k, (n, _f) in kit.SKILLS.items():                             # 说明里的 JSON 样例要能读，命令要写对
        t = (HERE / n / "SKILL.md").read_text(encoding="utf-8")
        blocks = re.findall(r"```json\n(.*?)```", t, re.S)
        try:
            [json.loads(b) for b in blocks]
            ok = bool(blocks) and ("kit.py %s <名字>" % k) in t and t.startswith("---\nname: " + n + "\n")
        except ValueError as e:
            ok = str(e)
        ask("%s 的说明：样例能读、命令没写错" % n, ok is True, ok)

    item = lambda i, **k: dict({"名称": "小件%d" % i, "谁在什么场景用": "a", "三秒动作": "b", "用到的工序": ["打孔"], "工序都做得了": "是", "尺寸_厘米": [10, 5, 2], "净重_克": 80, "一份几件": 1, "重量怎么估的": "10×5×2×0.7=70", "带电": "否", "用了别人的牌子或形象": "否", "碰食品儿童皮肤": "否", "最大风险": "c", "英文搜索词": "pen block"}, **k)
    z = {"手上有什么": "柜厂", "工序或资源": ["打孔"], "小件": [item(i) for i in range(6)] + [item(6, 净重_克=1500), item(7, 带电="是"), item(8, 尺寸_厘米=[40, 30, 20], 净重_克=300), item(9, 碰食品儿童皮肤="是")]}
    check("找品", z, [("重量没写", lambda d: d["小件"][0].update(净重_克="缺"), "要是数字"), ("用了工厂没有的工序", lambda d: d["小件"][0].update(用到的工序=["喷漆"]), "不在你写的工序"), ("没写算式", lambda d: d["小件"][0].update(重量怎么估的="凭感觉"), "算式")], expect="又好寄的 6（前几个标了优先），要问 1，砍 3")

    g = {"品名": "地垫", "材料": ["示例材料/" + VOC], "改法": [{"改什么": "大尺寸", "哪一类": "换规格", "买家原话": [Q("Much smaller than I pictured"), Q("Tiny next to my tub"), Q("Only reaches halfway along the bathtub")], "要开模": "否", "供应商说能做": "是", "别人多久能抄": "几天", "加多少成本": "要问", "拿样怎么验": "量", "先问供应商": "有现货吗"}] * 3}
    if kit.flat("Much smaller than I pictured") not in kit.flat(kit.read(kit.CAMP / "示例材料" / VOC)):
        g["改法"] = [dict(x, 买家原话=[Q("Way thinner than I pictured"), Q("Tiny next to my tub"), Q("Only reaches halfway along the bathtub")]) for x in g["改法"]]
    check("微改良", g, [("编买家原话", lambda d: d["改法"][0].update(买家原话=[Q("I want a pink one with cats")]), "找不到"), ("成本数字没出处", lambda d: d["改法"][0].update(加多少成本="加 2 元"), "成本出处")], expect="3 条现在就能试")
    ask("微改良：供应商还没答应，不叫人直接试", "0 条现在就能试" in run("微改良", change(g, lambda d: [x.update(供应商说能做="还没问") for x in d["改法"]]))[1])

    row = {"他的说法": Q("Ultra-Absorbent", "对标商品卡_自编.csv"), "中文": "超吸水", "他拿什么证明": "只有一句话", "买家怎么说": "买家不认", "买家原话": Q("Water just sat on top of it"), "我怎么切": "倒水实拍"}
    check("竞品", {"竞品": "S", "材料": ["示例材料/对标商品卡_自编.csv", "示例材料/" + VOC], "别人的牌子": ["DemoMat"], "一句话结论": "x", "他说的": [row] * 3}, [("编他的说法", lambda d: d["他说的"][0].update(他的说法=Q("World's softest", "对标商品卡_自编.csv")), "找不到"), ("切法里点名", lambda d: d["他说的"][0].update(我怎么切="说 DemoMat 是骗人的"), "别人的牌子")])

    rep = "甲：100 件 7.9，含独立包装，运费 60，不含税，开票加 6 个点\n乙：5.5 起，量大从优，包装另算 0.6"
    n = lambda x, t: {"数": x, "原文": t, "文件": "回复.txt"}
    sup = {"我要的": {"规格": "50×80", "数量": 100}, "供应商": [{"名字": "甲", "规格对得上": "是", "数": {"单价": n(7.9, "100 件 7.9"), "包装费_每件": n(0, "含独立包装"), "运费_整单": n(60, "运费 60"), "税点_百分": n(6, "开票加 6 个点")}, "追问": "x"}, {"名字": "乙", "规格对得上": "没说", "数": {"单价": "缺", "包装费_每件": n(0.6, "包装另算 0.6"), "运费_整单": "缺", "税点_百分": "缺"}, "追问": "y"}]}
    check("询价", sup, [("数和原文对不上", lambda d: d["供应商"][0]["数"].update(单价=n(6.9, "100 件 7.9")), "原文里没有这个数"), ("编原文", lambda d: d["供应商"][1]["数"].update(运费_整单=n(0, "包邮")), "找不到")], {"回复.txt": rep}, "现在还不能下结论谁便宜")
    ask("询价：“大概 60”不算准数", "不是准数" in run("询价", change(sup, lambda d: d["供应商"][0]["数"].update(运费_整单=n(60, "运费大概 60"))), {"回复.txt": rep.replace("运费 60", "运费大概 60")})[1])
    both = change(sup, lambda d: d["供应商"].__setitem__(1, dict(copy.deepcopy(d["供应商"][0]), 名字="丙")))
    ask("询价：到手每件 = (7.9×100+60)×1.06÷100 = 9.01", "到手每件 9.01 元" in run("询价", both, {"回复.txt": rep})[1])

    y = {"品名": "地垫", "材料": ["示例材料/" + VOC], "项目": [{"查什么": "漏不漏", "买家原话": [Q("the floor under it was soaking wet")], "怎么测": "倒水", "多少算过": "纸巾上没有湿印", "这条线哪来的": "我自己定的", "拍什么": "x", "不过怎么办": "换一家"}] * 4}
    check("验货", y, [("标准判不了", lambda d: d["项目"][0].update(多少算过="合格"), "判不了"), ("写供应商标的却没原文", lambda d: d["项目"][0].update(这条线哪来的="供应商标的"), "标的原文")])

    q = {"品名": "x", "看了什么": "图", "检查": [{"类别": c, "结果": "没看到", "看到什么": "正面、背面都看过", "去查什么词": "bath mat"} for c in kit.K("侵权禁售八类")]}
    check("初筛", q, [("少一类", lambda d: d["检查"].pop(), "少查了一类"), ("下没风险的结论", lambda d: d["检查"][0].update(看到什么="没有侵权风险"), "不许下")])

    gp = "https://patents.google.com/?q=bath+mat"
    look = lambda what, lib, url, **k: dict({"查什么": what, "库": lib, "检索式": "bath mat", "链接": url, "打开了没": "没打开，要人去点", "日期": "", "命中": []}, **k)
    zl = {"品名": "地垫", "站点": "美国", "类目": "浴室地垫", "图": ["图.png"], "外观要点": "灰色长方形，浅灰宽边", "粗筛": [{"类别": c, "结果": "看不出", "为什么可能有风险": "看图判断不了"} for c in kit.K("侵权禁售八类")],
          "检索": [look("外观专利", "Google Patents", gp), look("功能专利", "Google Patents", gp), look("商标", "USPTO 商标检索", "https://tmsearch.uspto.gov/")], "结论": "补证", "依据": ["库还没打开"], "交给专业的人": ["查到相近的发给代理人"]}
    hit = {"号": "US D912,345 S", "名称": "Bath mat", "相似点": "宽边", "链接": "https://patents.google.com/patent/USD912345S/en"}
    opened = lambda d: [x.update(打开了没="打开看了", 日期="2026-12-12") for x in d["检索"]]
    pic = {"图.png": png(1000, 1000)}
    check("专利", zl, [("没给图", lambda d: d.update(图=[]), "没有商品图"), ("没打开库却写了命中（编专利号）", lambda d: d["检索"][0].update(命中=[hit]), "没亲眼看到"),
                      ("号和链接对不上", lambda d: (opened(d), d["检索"][0].update(命中=[dict(hit, 号="US D999,999 S")])), "对不上"), ("链接不是官方库", lambda d: d["检索"][0].update(链接="https://example.com/?q=bath+mat"), "官方网址"),
                      ("少查商标", lambda d: d["检索"].pop(), "少查了：商标"), ("美国站用了越南的库", lambda d: d["检索"][2].update(库="越南知识产权局", 链接="https://ipvietnam.gov.vn/"), "不是查美国的库"),
                      ("没查完就说可做", lambda d: d.update(结论="可做"), "不能是「可做」"), ("依据里说不侵权", lambda d: d.update(依据=["这个款不会侵权"]), "不许下"),
                      ("把 key 写进文件", lambda d: d.update(付费比对={"用了没": "用了", "用的什么": "TROHUB", "日期": "2026-12-12", "结果": "x", "看到相近的": "没有", "key": "sk-" + "a1B2c3D4" * 4}), "像是一把 key")], pic, "毛利门槛按 60%")
    code, out, _p = run("专利", change(zl, lambda d: d.update(付费比对={"用了没": "没用", "为什么": "没有 TROHUB_API_KEY"})), pic)
    ask("专利：没有付费库的 key，跳过第 3 步，不报错", code == 0 and "第 3 步跳过" in out, out)
    code, out, _p = run("专利", change(zl, lambda d: (opened(d), d["检索"][0].update(命中=[hit]))), pic)
    ask("专利：查到相近的号，按有风险，毛利门槛 60%", code == 0 and "专利风险：有" in out and "毛利门槛按 60%" in out, out)
    md = TMP / "结果" / "测" / "专利.md"
    if md.exists():
        md.unlink()
    code, out, _p = run("专利", change(zl, lambda d: (opened(d), d.update(结论="可做", 广告前毛利率=0.45))), pic)
    ask("专利：三样都查了没看到，门槛回到 40%，可做，出转给代理人的 md", code == 0 and "毛利门槛按 40%" in out and md.is_file(), out)
    code, out, _p = run("专利", change(zl, lambda d: (opened(d), d.update(结论="可做", 广告前毛利率=0.30))), pic)
    ask("专利：毛利不到门槛，不许写可做", code != 0 and "不到门槛 40%" in out, out)
    calc = (HERE / "算一单" / "计算器.html").read_text(encoding="utf-8")
    want = kit.K("专利查询")["毛利门槛"]
    got = re.search(r"const K = (\{.*?\});", calc)
    got = json.loads(got.group(1)) if got else {}
    ask("计算器：目标净利率和专利毛利门槛，跟 口径.json 一样", got == {"目标净利率": kit.K("算一单")["目标净利率"], "无风险": want["无风险"], "有风险": want["有风险"]}, got)

    fee = lambda n, how, x, s="表": {"项目": n, "怎么收": how, "数": x, "来源": s}
    vn = {"品名": "越南实单", "币种": "越南盾", "实收售价": 174242, "想留的利润": 20000, "费用": [fee("平台佣金和各项扣费", "每单_当地币", 61667), fee("采购和账单外成本", "每单_当地币", 70000), fee("尾程配送", "每单_当地币", 0, "账单列示为零"), fee("退货", "占售价", 0, "本单没有退货")]}
    check("算账", vn, [("比例写成 6", lambda d: d["费用"].append(fee("达人佣金", "占售价", 6)), "6% 写 0.06"), ("把广告写进费用", lambda d: d["费用"].append(fee("广告", "占售价", 0.1)), "广告费不要写"), ("少了退货", lambda d: d["费用"].pop(), "少了「退货」"), ("没写尾程谁出", lambda d: d["费用"].pop(2), "尾程配送")], expect="22,575")
    code, out, _p = run("算账", change(vn, lambda d: d["费用"][0].update(数=None)))
    ask("算账：缺一格就不算", "缺 1 格，不算" in out and "广告费，保本" not in out, out)
    us = {"品名": "腰靠枕", "币种": "美元", "实收售价": 29.9, "汇率_人民币每单位": 7.0, "带包装重量_公斤": 0.25, "费用": [fee("采购", "每单_人民币", 22), fee("增值税和资金占用", "占采购", 0.132), fee("头程", "每公斤_人民币", 20), fee("尾程履约", "每单_当地币", 4.79), fee("平台佣金", "占售价", 0.06), fee("退货货损", "占售价", 0.08), fee("达人佣金", "占售价", 0.15)]}
    out = run("算账", us)[1]
    ask("算账：和 选品 的算账脚本一致（利润率 40.7%，进价最高 69.5 元）", "利润率 40.7%" in out and "69.5" in run("算账", us)[2], out)

    ks = {"能动用的钱": 50000, "最多能亏": 20000, "一次性支出": 3000, "每月固定支出": 500, "押金和冻结款": 3500, "一款拿样": 300, "一款首批货和运费": 2500, "一款广告测试": 1500, "回款天数": 15}
    ks["来源"] = {k: "本人说的" for k in ks}
    check("亏损线", ks, [("没写来源", lambda d: d["来源"].pop("押金和冻结款"), "没写来源"), ("能亏的比手上的还多", lambda d: d.update(最多能亏=90000), "还多")], expect="最多能测 3 款")
    ask("亏损线：缺一个数就不算", "先不算" in run("亏损线", change(ks, lambda d: d.update(一款广告测试=None)))[1])
    ask("亏损线：钱不够就直说", "不够测一款" in run("亏损线", change(ks, lambda d: d.update(最多能亏=5000)))[1])

    pics = {"原图.png": png(1000, 1000), "白底.png": png(1000, 1000), "竖.png": png(1080, 1920), "小.png": png(200, 200)}
    im = {"品名": "地垫", "原图": "原图.png", "不能变的": "灰", "图": [{"文件": "白底.png", "用途": "白底主图", "提示词": "x", "颜色": "一样", "形状和比例": "一样", "边和纹理": "细微差别", "多出来或少掉的东西": "没有", "重出过几次": 0}]}
    check("商品图", im, [("颜色变了", lambda d: d["图"][0].update(颜色="不一样"), "重出"), ("图不存在", lambda d: d["图"][0].update(文件="无.png"), "找不到图"), ("图太小", lambda d: d["图"][0].update(文件="小.png"), "太小")], pics)

    ask("商品图：重出过还不一样，就标别上架", "别上架" in run("商品图", change(im, lambda d: d["图"][0].update(颜色="不一样", 重出过几次=1)), pics)[1])
    pg = lambda r, t, **k: dict({"作用": r, "图上的字": t, "中文": "薄", "画面": "x", "依据": ["F-10"], "图": ""}, **k)
    lb = {"品名": "地垫", "语言": "美国英语", "档案": MAT, "配文": "Thin mat", "页": [pg("钩子", "This mat is thin on purpose.", 图="竖.png"), pg("证据", "0.16 in thin"), pg("规格", "19.7 x 31.5 in", 依据=["F-03"]), pg("下一步", "Tap to see the size.", 依据=["F-03"])]}
    check("轮播", lb, [("图上有中文", lambda d: d["页"][1].update(图上的字="很薄 thin"), "有中文"), ("写了供应商说", lambda d: d["页"][1].update(图上的字="Supplier lists it thin"), "内部的话"), ("编数字", lambda d: d["页"][1].update(图上的字="0.5 in thin"), "没有"), ("图不是竖的", lambda d: d["页"][0].update(图="白底.png"), "不是 9:16"), ("没有下一步", lambda d: d["页"].__setitem__(3, pg("证据", "thin")), "下一步")], pics)

    kt = {"品名": "地垫", "只讲哪件事": "薄", "语言": "美国英语", "档案": MAT, "材料": ["示例材料/" + VOC], "开头": [{"哪一种": t, "动作": "a", "机位": "b", "口播": "How thin? Let's measure.", "中文": "多薄", "屏幕字": "", "判退": "c", "依据": ["F-10"]} for t in ("痛点现场", "触感特写", "实测", "对比")] + [{"哪一种": "买家原话", "动作": "a", "机位": "b", "口播": "Way thinner than I pictured.", "中文": "太薄", "判退": "c", "依据": ["V-01"], "原话": Q("Way thinner than I pictured")}]}
    check("开头", kt, [("念不完", lambda d: d["开头"][0].update(口播="word " * 14), "最多念"), ("改了买家原话", lambda d: d["开头"][4].update(口播="This mat is amazing"), "照原话念"), ("两个同一种", lambda d: d["开头"][0].update(哪一种="实测"), "五种各写一个")])

    dy = {"原文文件": "原文.txt", "原文语言": "中文", "翻成": ["越南语"], "句子": [{"原句": "薄款地垫，50×80 厘米，厚 0.4 厘米", "译文": {"越南语": "Thảm mỏng, 50 x 80 cm, dày 0,4 cm"}, "回译": {"越南语": "薄地垫，50×80 厘米，厚 0.4 厘米"}, "保持不变的": ""}]}
    check("多语", dy, [("数字变了", lambda d: d["句子"][0]["译文"].update(越南语="Thảm mỏng, 50 x 90 cm, dày 0,4 cm"), "不见了或变了"), ("夹着中文", lambda d: d["句子"][0]["译文"].update(越南语="Thảm 薄 50 x 80 cm 0,4"), "夹着中文"), ("少回译", lambda d: d["句子"][0].update(回译={}), "回译")], {"原文.txt": "薄款地垫，50×80 厘米，厚 0.4 厘米\n"})

    ask("多语：没证据的效果句，列进先别发", "先别发" in run("多语", change(dy, lambda d: d["句子"][0].update(要先核实="要实测")), {"原文.txt": "薄款地垫，50×80 厘米，厚 0.4 厘米\n"})[1])
    ask("假设的确认，不当真", "档案是示例" in run("开头", kt)[1])
    zb = {"品名": "地垫", "语言": "美国英语", "答不了时说": "Let me check.", "答不了时说_中文": "我去确认", "档案": MAT, "提词": [{"段": s, "秒": 20, "口播": "Come take a look at this one.", "中文": "来看", "手上做什么": "举起来", "依据": []} for s in ("开场", "演示", "答疑", "催单")], "常问": [{"问": "Washable?", "问_中文": "能洗吗", "能答吗": "先去问", "答": "", "答_中文": ""}] * 5}
    check("直播", zb, [("假催单", lambda d: d["提词"][3].update(口播="Only 3 left, hurry"), "催单假话"), ("对观众念没确认", lambda d: d["提词"][1].update(口播="The washing is unconfirmed"), "没确认"), ("念不完", lambda d: d["提词"][0].update(口播="word " * 80), "最多念")], expect="5 个开播前要先问清")

    msg = "Is it machine washable?\nI slipped on it and hurt my knee.\n"
    kf = {"品名": "地垫", "档案": MAT, "消息": [{"原话": Q("I slipped on it and hurt my knee.", "消息.txt"), "中文": "滑倒", "什么事": "受伤或安全", "谁来": "必须转人", "为什么": "受伤", "回复": "I'm so sorry. Please stop using it. I'm passing this to our team now.", "回复_中文": "抱歉"}]}
    check("客服", kf, [("受伤没转人", lambda d: d["消息"][0].update(谁来="人看过再发"), "必须转人"), ("答应退款", lambda d: d["消息"][0].update(回复="We will refund you today."), "承诺词"), ("请人改评价", lambda d: d["消息"][0].update(回复="Could you change your review?"), "改评词")], {"消息.txt": msg})

    why = Q("812", "达人表_自编.csv")
    dr = {"品名": "地垫", "做什么": "首信", "材料": ["示例材料/达人表_自编.csv"], "我答应过的": "", "信": [{"达人": "a", "为什么找ta": why, "为什么_白话": "拍得勤", "看过的作品": None, "信": "Hi, 【看完再填】. I have a thin bath mat. Do you film bathrooms?", "中文": "x"}]}
    check("达人", dr, [("没留空又没看过作品", lambda d: d["信"][0].update(信="Loved your video. Do you film bathrooms?"), "留一个【"), ("先答应佣金", lambda d: d["信"][0].update(信="【填】 I can offer 20% commission. Interested?"), "没答应过"), ("两个问题", lambda d: d["信"][0].update(信="【填】 Do you film? Are you free?"), "正好问一个"), ("群发", lambda d: d["信"].append(dict(d["信"][0], 达人="b")), "太像")])
    hx = {"品名": "地垫", "做什么": "回信", "我答应过的": "佣金 15%", "来信": [{"原话": Q("What's the commission?", "来信.txt"), "中文": "佣金", "ta要什么": ["要报价"], "回信": "It's 15% commission.", "回信_中文": "15%", "要你定的": ""}]}
    check("达人", hx, [("报了没答应的数", lambda d: d["来信"][0].update(回信="It's 25% commission."), "没答应过"), ("没答应过的没说要人定", lambda d: d["来信"][0].update(ta要什么=["要样品"]), "等人定")], {"来信.txt": "What's the commission?"})

    if kit.fuke.ffmpeg():
        kit.fuke.ff("-y", "-f", "lavfi", "-i", "color=red:s=720x1280:d=6", TMP / "v.mp4")
        real, kit.HERE, out = kit.HERE, TMP, io.StringIO()
        with contextlib.redirect_stdout(out):
            kit.jietu("测", str(TMP / "v.mp4"))
        kit.HERE = real
        names = ["前3秒看得出卖什么", "有看得见的证据", "商品从头到尾一个样", "字和商品没被挡住", "没有画面穿帮", "效果买家也做得到", "结尾说了下一步"]
        tj = {"片子是谁的": "没说", "屏幕上的字": "", "配文": "", "口播": "", "检查": [{"查什么": x, "结果": "过", "第几秒": "1 秒", "看到什么": "红", "怎么改": ""} for x in names]}
        check("体检", tj, [("少查一条", lambda d: d["检查"].pop(), "少查了"), ("秒数超过片长", lambda d: d["检查"][0].update(第几秒="40 秒"), "超过片长"), ("要改没写怎么改", lambda d: d["检查"][0].update(结果="改"), "怎么改")], expect="有 1 处建议改")
    else:
        print("略  这台电脑没有 FFmpeg，「发片前体检」没考。其他 16 个不受影响")


try:
    main()
finally:
    shutil.rmtree(str(TMP), ignore_errors=True)
print("\n%s" % ("%d 题，全对。" % count if not bad else "错了 %d 题：%s" % (len(bad), "；".join(bad))))
sys.exit(1 if bad else 0)
