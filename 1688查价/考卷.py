# -*- coding: utf-8 -*-
"""换了电脑，或者改了 chajia.py 以后跑一遍：python 考卷.py。不联网，不花钱，不碰 查价结果/。"""
import contextlib, io, json, os, sys, tempfile
from types import SimpleNamespace as NS

sys.dont_write_bytecode = True
os.environ.pop("SORFTIME_SK", None)
import chajia as C

bad = []


def ask(name, ok, got=""):
    print(("对  " if ok else "错  ") + name + ("" if ok else "   得到：%s" % (got,)))
    if not ok:
        bad.append(name)


def quiet(f, *a):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        r = f(*a)
    return r, out.getvalue()


v = lambda a, b="一致", c="不适用", d="一致": {"款": a, "规格": b, "型号": c, "件数": d}
ask("四项都对上 → 通过", C.verdict_of(v("一致")) == "通过")
ask("规格没写 → 还是通过，人看", C.verdict_of(v("一致", "缺失")) == "通过")
ask("有一项矛盾 → 不通过", C.verdict_of(v("一致", "矛盾")) == "不通过")
ask("款看不出 → 待人核", C.verdict_of(v("缺失")) == "待人核")
ask("要型号却没写 → 待人核", C.verdict_of(v("一致", c="缺失")) == "待人核")
ask("漏判 → 不通过", C.verdict_of(None) == "不通过")
T = [{"Price": "8.6", "PurchaseQuantity": "1-99"}, {"Price": "7.9", "PurchaseQuantity": "100-499"}, {"Price": "7.2", "PurchaseQuantity": "≥500"}]
ask("买 100 件取 7.9 那一档", C.tier_price(T, 100) == 7.9)
ask("买 50 件取 8.6 那一档", C.tier_price(T, 50) == 8.6)
ask("没找到货就用区间上限估，并说清楚", C.purchase_cost(None, 10, "轻小低客单配件", 1, 7.0)[0] == 14.0 and "没有核对通过" in C.purchase_cost(None, 10, "轻小低客单配件", 1, 7.0)[2][0])
ASK = "询盘先核一套几件"                                                                          # 下面的价格、件数都是自编的
r = C.purchase_cost(15, 20, "多件套批量包", 12, 7.0)
ask("12 件装、单件 ¥15、售价 ¥140：不许把 ¥15 当整套价，用区间上限估，提醒先核一套几件", r[:2] == (39.2, "推算(区间上限·多件套批量包)") and ASK in r[2][0], r)
r = C.purchase_cost(75, 25, "大件重货", 2, 7.0)
ask("乘出来超过售价 80%、还在区间里：按乘出来的记，照样提醒", r[:2] == (150, "1688单件×2件装") and ASK in r[2][0], r)
r = C.purchase_cost(2, 20, "多件套批量包", 12, 7.0)
ask("乘出来没超过售价 80%：照旧乘件数，不提醒", r == (24, "1688单件×12件装", []), r)

with tempfile.TemporaryDirectory() as tmp:
    C.RUNS, C.key = tmp, lambda: ""
    run, out = quiet(C.cmd_search, NS(kw="浴室 地垫 吸水 防滑", image=None, name="地垫", qty=100))
    n = len(C.rd(os.path.join(run, "candidates.json")))
    ask("离线样例能搜出 8 条", n == 8, out)
    judge = [dict(v("一致"), id="c1", 理由="薄款软垫"), dict(v("一致", "缺失"), id="c2", 理由="没写尺寸")] + [dict(v("矛盾"), id="c%d" % i, 理由="不是同一种") for i in range(3, n)]
    C.wr(os.path.join(run, "judge.json"), {"q": judge})                                          # 故意漏判最后一条
    C.wr(os.path.join(run, "facts.json"), {"X": {"material": "混合", "size_class": "中大件", "powered": False, "fragile": False, "kit": False, "pack_count": 1}})
    _r, out = quiet(C.cmd_decide, NS(run=run, detail=3, qty=None, price=4.0, fx=7.0))
    res = C.rd(os.path.join(run, "result.json"))
    ask("8 条里通过 2、不通过 6，漏判的也算不通过", "通过 2 / 待人核 0 / 不通过 6" in out, out)
    ask("首单价取阶梯价里 100 件那一档", res["结果"][0]["首单档价"] == 7.9, res["结果"][0])
    ask("采购成本按 1688 实价算", res["采购成本"]["采购成本(元)"] == 7.9 and res["采购成本"]["来源"] == "1688实价", res["采购成本"])
    C.wr(os.path.join(run, "facts.json"), {"X": {"material": "混合", "size_class": "中大件", "powered": False, "fragile": False, "kit": False, "pack_count": 4}})
    _r, out = quiet(C.cmd_decide, NS(run=run, detail=3, qty=None, price=4.0, fx=7.0))
    res = C.rd(os.path.join(run, "result.json"))
    ask("同一家改成 4 件装：成本不许记成一件的价，提醒打印出来、也写进结果", res["采购成本"]["采购成本(元)"] == 14.0 and ASK in out and ASK in res["采购成本"]["说明"][0], res["采购成本"])
    try:
        quiet(C.cmd_search, NS(kw="离线包里没有的词", image=None, name=None, qty=100))
        ask("没有的词会说清楚", False)
    except C.DataError as e:
        ask("没有的词会说清楚", "离线数据包里没有" in str(e))
    raw = C.base64.b64encode(C.gzip.compress(json.dumps({"Code": 0}).encode())).decode()
    ask("压缩过的返回能解开", C._decode(raw) == {"Code": 0})
print("\n%s" % ("全对。" if not bad else "错了 %d 题：%s" % (len(bad), "；".join(bad))))
sys.exit(1 if bad else 0)
