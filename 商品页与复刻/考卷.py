# -*- coding: utf-8 -*-
"""换了电脑，或者改了 口径.json、脚本以后跑一遍：python 考卷.py。不联网，不花钱，不碰 结果/ 和 示例/。"""
import copy, http.server, json, os, shutil, subprocess, sys, tempfile, threading
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.dont_write_bytecode = True
for s in (sys.stdout, sys.stderr):
    if hasattr(s, "reconfigure"):
        s.reconfigure(encoding="utf-8", errors="replace")
import shangpin as S, fuke as K, tuwei as U  # noqa: E402

bad = []


def ask(name, ok, got=""):
    print(("对  " if ok else "错  ") + name + ("" if ok else "\n     得到：%s" % (got,)))
    if not ok:
        bad.append(name)


class Fake(http.server.BaseHTTPRequestHandler):
    posts, mode = [], "ok"

    def log_message(self, *a):
        pass

    def send(self, data, code=200, kind="application/json"):
        raw = data if isinstance(data, bytes) else json.dumps(data).encode()
        self.send_response(code); self.send_header("Content-Type", kind); self.send_header("Content-Length", str(len(raw))); self.end_headers(); self.wfile.write(raw)

    def do_POST(self):
        Fake.posts.append(json.loads(self.rfile.read(int(self.headers["Content-Length"])).decode("utf-8")))
        if Fake.mode == "断":
            self.connection.close()
            return
        self.send({"task_id": "task_test1"})

    def do_GET(self):
        if self.path.endswith(".mp4"):
            return self.send(b"not a real video", kind="video/mp4")
        self.send({"task": {"status": "succeeded", "content": {"url": "http://127.0.0.1:%d/a.mp4" % self.server.server_address[1]}}})


def main():
    tmp = Path(tempfile.mkdtemp(prefix="考卷 "))
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Fake)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        camp = tmp / "AI Camp"
        w = camp / HERE.name
        shutil.copytree(str(HERE), str(w), ignore=shutil.ignore_patterns("结果", "__pycache__", "key.txt"))
        S.HERE = K.HERE = w  # noqa
        (camp / "资料").mkdir()
        env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONDONTWRITEBYTECODE="1", VIDEO_KEY="sk-test", VIDEO_BASE="http://127.0.0.1:%d" % srv.server_address[1], NO_PROXY="127.0.0.1", no_proxy="127.0.0.1")

        def run(*a):
            p = subprocess.run([sys.executable] + [str(x) for x in a], cwd=str(w), env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
            return p.returncode, p.stdout.decode("utf-8", "replace")

        # 一、档案
        (camp / "资料" / "供应商.txt").write_bytes("硅胶垫，尺寸 50*80 厘米，重 400 克，防霉".encode("gb18030"))
        (camp / "资料" / "评论.csv").write_text('商品,评论原文\nA,"It’s ""way"" too thin for me"\n', encoding="utf-8-sig")
        code, out = run("shangpin.py", "new", "--case", "测", "--name", "垫子", "--file", "资料/供应商.txt", "资料/评论.csv")
        c = w / "结果" / "测"
        ask("收材料，建出档案", code == 0 and (c / "档案.json").is_file(), out)
        D = S.load(c / "档案.json")
        f = lambda i, n, v, e, s="供应商说", src="供应商.txt": {"编号": i, "项目": n, "值": v, "文件": src, "摘录": e, "状态": s}
        good = [f("F-01", "尺寸", "50×80 厘米", "尺寸 50*80 厘米"), f("F-02", "材质", "硅胶", "硅胶垫"), f("F-03", "防霉", "供应商写了防霉", "防霉"), f("F-04", "同行尺寸", "50×80 厘米", "尺寸 50*80", "对标数据")] + [f("F-%02d" % (10 + i), n, "", "", "缺") for i, n in enumerate(S.rule()["必有项目"])]
        D.update({"事实": good, "别人的牌子": ["SampleCo"], "原话": [{"编号": "V-01", "原文": "It's \"way\" too thin for me", "中文": "太薄", "文件": "评论.csv"}]})
        S.save(c / "档案.json", D)
        code, out = run("shangpin.py", "check", "结果/测")
        ask("GBK 的材料能读，弯引号和 CSV 里的双引号对得上", code == 0, out)
        X = copy.deepcopy(D)
        X["事实"][0]["值"] = "60×90 厘米"; X["事实"][1]["状态"] = "已确认"; X["事实"][2]["摘录"] = "十年不发霉"; X["原话"][0]["原文"] = "It is too thin for me"
        S.save(c / "档案.json", X)
        out = run("shangpin.py", "check", "结果/测")[1]
        ask("值里的数字对不上摘录、AI 自己写已确认、编的摘录、改过的原话，四样都退回", all(t in out for t in ("F-01 的值里有摘录没有的数字", "F-02 写了「已确认」", "F-03 的摘录", "V-01 的原文")), out)
        X = copy.deepcopy(D)
        q = {"谁": "工厂", "款式": "50×80", "价格": "¥400", "日期": "2026-12-09", "文件": "供应商.txt", "摘录": "重 400 克"}
        X["行情"] = [q, dict(q, 谁="编的", 价格="¥8.8"), dict(q, 谁="没日期", 日期=""), dict(q, 谁="没摘录", 摘录="")]
        S.save(c / "档案.json", X)
        out = run("shangpin.py", "check", "结果/测")[1]
        ask("真实价格要在来源文件里找得到，编的、没日期、没摘录的都退回", all(x in out for x in ("行情「编的 50×80」的价格", "行情「没日期 50×80」没写哪天", "行情「没摘录 50×80」的摘录")) and "行情「工厂" not in out, out)
        X = copy.deepcopy(D)
        X.update({"平台": ["亚马逊美国"], "定位": {"候选": [{"名": "A", "谁": "租房的人", "在哪": "浴室门口", "最怕": "卡门", "凭什么": "薄", "依据": ["F-01"]}, {"名": "B", "谁": "", "在哪": "", "最怕": "", "凭什么": "", "依据": ["F-88"]}], "选定": ""},
                  "买家问题": [{"编号": "Q-01", "问题": "多大", "依据": ["F-01"]}, {"编号": "Q-02", "问题": "会发霉吗", "依据": []}, {"编号": "Q-03", "问题": "编的", "文件": "供应商.txt", "摘录": "十年不坏", "依据": ["F-99"]}],
                  "关键词": [{"词": "silicone mat", "流量": 100, "文件": "供应商.txt"}], "竞品": [{"谁": "SampleCo"}], "素材": [{"文件": "没有这张.jpg", "能不能用": "随便"}], "原话": []})
        S.save(c / "档案.json", X)
        code, out = run("shangpin.py", "check", "结果/测")
        ask("知识库几段写错的都退回：定位缺项、编的依据、编的摘录、关键词不在材料里、竞品没写看什么、素材不存在", code == 1 and all(t in out for t in ("定位「B」少了", "Q-03 的摘录", "Q-03 的依据 F-99", "关键词「silicone mat」在", "竞品「SampleCo」要写清", "素材「没有这张.jpg」在", "只能写 自有")), out)
        ask("还没做的只提醒不退回：定位没圈、问题没事实能答、平台缺哪段", all(t in out for t in ("定位还没圈", "Q-02「会发霉吗」还没有事实能答", "要做亚马逊美国，还缺：原话")) and "Q-01「多大」还没有" not in out, out)
        S.save(c / "档案.json", D)
        ask("确认不写怎么量的，不收", run("shangpin.py", "confirm", "结果/测", "F-01", "--who", "考官", "--how", "嗯")[0] == 2)
        run("shangpin.py", "confirm", "结果/测", "F-01", "--who", "考官", "--how", "尺子量的")

        # 二、商品页
        d = S.dossier(c, loud=False)[0]
        for name, args, want in [
            ("确认过的事实，能用", ("19.7 x 31.5 in", ["F-01"]), "能用"), ("没确认的，先验证", ("Silicone mat", ["F-02"]), "先验证"),
            ("只有买家原话，退回", ("Not too thin", ["V-01"]), "退回"), ("拿同行的数据当自己的，退回", ("50 x 80 cm", ["F-04"]), "退回"),
            ("空着的事实，退回", ("Gray", ["F-10"]), "退回"), ("编的编号，退回", ("Gray", ["F-99"]), "退回"), ("依据里没有的数字，退回", ("24 x 36 in", ["F-01"]), "退回"),
            ("绝对化用词，退回", ("The best mat, 50 x 80 cm", ["F-01"]), "退回"), ("别人的牌子，退回", ("Better than SampleCo", ["F-01"]), "退回"), ("防霉没有检测报告，先验证", ("Mildew resistant", ["F-01"]), "先验证")]:
            got = S.judge(args[0], args[1], d)
            ask(name, got[0] == want, got)
        ask("空着的事实，拍图可以先排上，写成先验证", S.judge("", ["F-10"], d, photo=True)[0] == "先验证" and S.judge("gray", ["F-10"], d, photo=True)[0] == "退回")
        P = {"标题": [{"文字": "Bath Mat 50 x 80 cm", "中文": "垫子", "依据": ["F-01"]}], "卖点": [{"文字": "Silicone", "中文": "硅胶", "依据": ["F-02"]}], "主图": [{"版": "A", "第几张": 1, "画面": "拍一张侧面", "依据": ["F-01"]}]}
        S.save(c / "商品页.json", P)
        code, out = run("shangpin.py", "page", "结果/测")
        ask("商品卡只写了标题和卖点，说出还差哪几块", code == 1 and "还没写：详情、类目、属性、规格" in out, out)
        P.update({"详情": [{"小标题": "Size", "文字": "50 x 80 cm", "中文": "尺寸", "依据": ["F-01"]}], "类目": {"路径": "Bath Mats", "怎么选的": "同行"}, "属性": [{"名": "Material", "中文名": "材质", "值": "Silicone", "依据": ["F-02"]}, {"名": "Color", "中文名": "颜色", "值": "", "依据": []}], "规格": [{"款式": "50 x 80 cm", "价格": "", "依据": ["F-01"]}]})
        S.save(c / "商品页.json", P)
        code, out = run("shangpin.py", "page", "结果/测")
        h = S.read(c / "商品卡.html")
        ask("没有图、没定价、没量包裹，卡照出，缺的标出来", code == 0 and "退回 0 处" in out and all(t in h for t in ("没定价", "还差这张，要实拍", "拍一张侧面")) and "包裹 缺" in out and "平台规则未核对" in h, out)
        (c / "图片").mkdir()
        (c / "图片" / "实拍.jpg").write_bytes(b"\xff\xd8\xff" + b"0" * 100)
        gen = camp / "小技能" / "结果" / "测"
        gen.mkdir(parents=True)
        for x in ("白.jpg", "错.jpg"):
            (gen / x).write_bytes(b"\xff\xd8\xff" + b"0" * 100)
        S.save(gen / "商品图.json", {"原图": "原.jpg", "图": [{"文件": "错.jpg", "用途": "场景图", "颜色": "不一样"}, {"文件": "白.jpg", "用途": "白底主图", "颜色": "一样"}]})
        Q = copy.deepcopy(P)
        Q["卖点"][0]["文字"] = "The supplier lists it as silicone"
        S.save(c / "商品页.json", Q)
        ask("把「供应商说」写进给买家看的话，退回", "是内部话" in run("shangpin.py", "page", "结果/测")[1])
        P["规格"][0].update(价格="$12", 依据=["F-01"])
        S.save(c / "商品页.json", P)
        code, out = run("shangpin.py", "page", "结果/测")
        h = S.read(c / "商品卡.html")
        ask("价格不在档案里，退回", code == 1 and "数字 12 在依据里没有" in out, out)
        ask("商品图自动上卡，自己拍的也上卡，和原图不一样的不上", "图片/AI_2.jpg" in h and "图片/实拍.jpg" in h and "AI_1" not in h and "差 3 张" in S.read(c / "商品页.html"), out)
        (c / "底图").mkdir()
        (c / "底图" / "a.jpg").write_bytes(b"\xff\xd8\xff" + b"0" * 100)
        W = {"图": [{"用途": "卖点", "版式": "上字下图", "底图": ["底图/a.jpg"], "标题": "50 x 80 cm", "依据": ["F-01"]}]}
        S.save(c / "图位.json", W)
        code, out = run("tuwei.py", "结果/测", "--check")
        ask("图位的字有依据，放行", code == 0 and "退回" not in out, out)
        W["图"][0]["标题"] = "90 x 120 cm"
        S.save(c / "图位.json", W)
        ask("图上写了档案里没有的数字，不给出图", run("tuwei.py", "结果/测")[0] == 2 and not list((c / "图片").glob("AI_01_*")))
        (c / "图位.json").unlink()
        D["事实"][0]["值"] = "80×50 厘米"
        S.save(c / "档案.json", D)
        ask("确认以后改值，确认作废", "要重新确认" in run("shangpin.py", "check", "结果/测")[1])

        # 三、复刻：示例从头到尾
        ex = w / "示例" / "地垫"
        if (HERE.parent / "示例材料").is_dir():                                          # 示例的档案要用到自编材料
            shutil.copytree(str(HERE.parent / "示例材料"), str(camp / "示例材料"))
        try:
            exe = U.browser()
        except SystemExit:
            exe = None
        if exe:
            for x in (ex / "图片").glob("AI_*"):
                x.unlink()
            code, out = run("tuwei.py", "示例/地垫")
            pics = sorted((ex / "图片").glob("AI_*.jpg"))
            ask("有 Chrome 或 Edge：九张商品图能重出", code == 0 and len(pics) == 9 and min(x.stat().st_size for x in pics) > 60000, out)
        else:
            print("略  这台电脑没有 Chrome 或 Edge，排商品图那一题没考")
        code, out = run("shangpin.py", "page", "示例/地垫")
        ask("示例的商品卡能重出，没有退回", code == 0 and "退回 0 处" in out, out)
        ask("示例卡上有同行价、采购价和自己的计划价", all(x in S.read(ex / "商品卡.html") for x in ("真实价格", "$12.49", "¥8.2", "还没开卖")))
        code, out = run("fuke.py", "check", "示例/地垫")
        ask("示例通过核对", code == 0, out)
        old = S.read(ex / "提示词.txt")
        run("fuke.py", "prompt", "示例/地垫")
        ask("示例重新拼一遍，和仓里的一样", S.read(ex / "提示词.txt") == old)
        ask("提示词：声音要求用英文放最前，字幕不进去", old.startswith("AUDIO: one natural voice") and "Not a fluffy mat" not in old and "STAGE DIRECTION:" in old)
        film, L, T, d = (S.load(ex / n) for n in ("片.json", "清单.json", "脚本.json", "档案.json"))
        d = S.dossier(ex, loud=False)[0]

        def script(change):
            t, b = copy.deepcopy(T), []
            change(t)
            K.check_script(film, L, t, d, b)
            return "；".join(b)
        for name, change, want in [
            ("镜头接不上", lambda t: t["镜头"][1].update(起=4), "接不上"), ("口播念不完", lambda t: t["镜头"][0].update(口播="word " * 60), "最多念"),
            ("口播里编数字", lambda t: t["镜头"][0].update(口播="Only 5 left"), "没有的数字"), ("口播没有依据", lambda t: t["镜头"][0].update(依据=["K-01"]), "至少要有一个 R 或 N"),
            ("用了行动卡说不要的词", lambda t: t["镜头"][0].update(口播中文="像踩在云朵脚感上"), "行动卡说不要"), ("没写判退", lambda t: t["镜头"][0].update(判退=""), "没写「判退」"),
            ("超过 15 秒", lambda t: t.update(时长=20), "4 到 15"), ("语言写错", lambda t: t.update(语言="英文"), "语言只能是")]:
            got = script(change)
            ask(name + "，拦住", want in got, got)
        rows = S.load(ex / "拆片.json")
        rows[0]["原话"], rows[1]["画面"] = "I made this up completely", "镜头推近"
        b = []
        K.check_split(film, rows, b)
        ask("拆片表里编原话、没看片却写画面，拦住", any("找不到" in x for x in b) and any("未看片" in x for x in b), b)
        L2, b = copy.deepcopy(L), []
        L2["替换"][0]["依据"] = ["F-13"]
        K.check_list(film, L2, d, b)
        ask("拿同行的事实当卖点，拦住", any("对标数据" in x for x in b), b)

        pic = w / "图.jpg"
        pic.write_bytes(b"\xff\xd8\xff" + b"0" * 100)
        (ex / "提示词.txt").write_bytes(old.replace("\n", "\r\n").encode("utf-8"))
        ask("提示词在 Windows 上存过、换行变了，照样认", run("fuke.py", "quote", "示例/地垫", "--image", pic)[0] == 0)
        run("fuke.py", "prompt", "示例/地垫")
        code, out = run("fuke.py", "quote", "示例/地垫", "--image", pic)
        ask("报价不提交", code == 0 and "$0.66" in out and not Fake.posts, out)
        ask("没加 --yes，不提交", run("fuke.py", "submit", "示例/地垫", "--image", pic)[0] != 0 and not Fake.posts)
        S.save(ex / "清单.json", dict(L, 保留=L["保留"][:1]))
        ask("清单确认以后又改，不给提交", run("fuke.py", "submit", "示例/地垫", "--image", pic, "--yes")[0] == 2 and not Fake.posts)
        S.save(ex / "清单.json", L)
        code, out = run("fuke.py", "submit", "示例/地垫", "--image", pic, "--yes")
        ask("确认了才提交，交的就是拼好的提示词", code == 0 and len(Fake.posts) == 1 and Fake.posts[0]["duration"] == 15 and Fake.posts[0]["content"][0]["text"] == S.read(ex / "提示词.txt").strip(), out)
        ask("同一条不会交两次", run("fuke.py", "submit", "示例/地垫", "--image", pic, "--yes")[0] != 0 and len(Fake.posts) == 1)
        code, out = run("fuke.py", "fetch", "示例/地垫")
        ask("取回成片", code == 0 and len(list(ex.glob("成片_*.mp4"))) == 1, out)
        ask("判重出不写毛病，不收", run("fuke.py", "judge", "示例/地垫", "--judge", "重出", "--who", "考官")[0] == 2)
        run("fuke.py", "judge", "示例/地垫", "--judge", "重出", "--who", "考官", "--note", "第 2 镜硬币变形")
        ask("验收写进复刻单", "第 2 镜硬币变形" in S.read(ex / "复刻单.html"))
        Fake.mode = "断"
        out = run("fuke.py", "submit", "示例/地垫", "--image", pic, "--yes")[1]
        ask("没有回信，提醒不要重交", "不要重复提交" in out, out)

        card = camp / "评论结果"
        card.mkdir()
        S.save(card / "行动卡.json", {"行动卡": [{"id": "C-01", "kind": "产品", "action": "改产品", "title": "", "brief": {}}]})
        (camp / "a.srt").write_text("1\n00:00:00,000 --> 00:00:02,000\nhello there\n", encoding="utf-16")
        ask("判成改产品的卡，不给做视频", run("fuke.py", "new", "--case", "片", "--vtt", "a.srt", "--card", card, "C-01")[0] == 2)
        ask("srt 和 UTF-16 也能读", run("fuke.py", "new", "--case", "片", "--vtt", "a.srt")[0] == 0 and S.load(w / "结果" / "片" / "片.json")["总长"] == 2)
        if K.ffmpeg():
            K.ff("-y", "-f", "lavfi", "-i", "color=red:s=180x320:d=2", "-f", "lavfi", "-i", "color=blue:s=180x320:d=2", "-filter_complex", "[0][1]concat=n=2:v=1", camp / "v.mp4")
            code, out = run("fuke.py", "new", "--case", "看画面", "--video", "v.mp4")
            ask("有 FFmpeg：找到 2 个镜头并截图", "找到 2 个镜头" in out and len(list((w / "结果" / "看画面" / "原片截图").glob("0*.jpg"))) == 2, out)
        else:
            print("略  这台电脑没有 FFmpeg，看画面那一题没考。其他功能不受影响")
    finally:
        srv.shutdown()
        shutil.rmtree(str(tmp), ignore_errors=True)


main()
print("\n%s" % ("全对。" if not bad else "错了 %d 题：%s" % (len(bad), "；".join(bad))))
sys.exit(1 if bad else 0)
