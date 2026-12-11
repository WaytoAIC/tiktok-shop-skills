# -*- coding: utf-8 -*-
"""爆款复刻：拆片 → 定保留和替换 → 15 秒脚本 → 拼提示词 → 报价 → 提交 → 收片验收。
除了 quote（不花钱）、submit（花钱）、fetch，其他都不联网。

  python fuke.py new     --case 地垫 --vtt 字幕.vtt [--video 参考片.mp4] [--link 网址] [--why "472 单"] [--card 评论闭环的结果夹 C-01]
  python fuke.py check   结果/地垫                     查 拆片.json、清单.json、脚本.json，写到哪查到哪
  python fuke.py confirm 结果/地垫 --who 小李          人看过三栏清单以后才跑
  python fuke.py prompt  结果/地垫                     拼出 提示词.txt
  python fuke.py quote   结果/地垫 --image 商品图.jpg  报价，不花钱
  python fuke.py submit  结果/地垫 --image 商品图.jpg --yes
  python fuke.py fetch   结果/地垫                     取片，并按镜头截图
  python fuke.py judge   结果/地垫 --judge 过 --who 小李 [--note ...]
"""
import argparse, hashlib, json, os, re, shutil, subprocess, sys, time
from pathlib import Path
import shangpin as S
from shangpin import E_, Raw, HERE, folder, flat, load, read, save, stop, table, tag

ROLES = ("钩子", "卖点", "证据", "打消顾虑", "品牌背书", "促单", "过渡")
UNSEEN, UNHEARD = "未看片", "未听"


def V():
    return S.rule()["视频"]


def ffmpeg():
    p = shutil.which("ffmpeg")
    if not p:
        try:
            import imageio_ffmpeg
            p = imageio_ffmpeg.get_ffmpeg_exe()
        except Exception:
            return None
    return p


def ff(*a):
    r = subprocess.run([ffmpeg(), "-hide_banner", "-nostdin"] + [str(x) for x in a], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    return r.returncode, r.stderr.decode("utf-8", "replace")


def length(video):
    m = re.search(r"Duration: (\d+):(\d+):([\d.]+)", ff("-i", video)[1])
    return round(int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3)), 2) if m else 0


def strip(video, a, b, out):
    """一段抽开头、中间、结尾三帧，横着拼成一张。"""
    n = b - a
    parts = []
    for k, t in enumerate((a + min(0.08, n / 4), a + n / 2, max(a, b - min(0.12, n / 4)))):
        f = out.with_name("_%d.jpg" % k)
        ff("-y", "-ss", "%.3f" % t, "-i", video, "-frames:v", "1", "-vf", "scale=-2:480", "-q:v", "4", f)
        if f.is_file():
            parts.append(f)
    if len(parts) == 3:
        ff("-y", *sum((["-i", p] for p in parts), []), "-filter_complex", "hstack=inputs=3", "-q:v", "4", out)
    elif parts:
        shutil.copy(str(parts[0]), str(out))
    for p in parts:
        p.unlink()
    return out.is_file()


def cuts(video, total):
    log = ff("-i", video, "-vf", "scale=320:-2,select='gt(scene,%s)',showinfo" % V()["找剪辑点的门槛"], "-an", "-f", "null", "-")[1]
    at = [0.0]
    for t in (float(x) for x in re.findall(r"pts_time:([\d.]+)", log)):
        if t - at[-1] >= 0.25 and total - t >= 0.25:
            at.append(round(t, 2))
    return list(zip(at, at[1:] + [total]))


def clock(s):
    p = [float(x) for x in s.replace(",", ".").split(":")]
    return round(sum(x * 60 ** i for i, x in enumerate(reversed(p))), 2)


def subtitles(path):
    out = []
    for block in re.split(r"\n\s*\n", read(path).replace("\r", "")):
        m = re.search(r"((?:\d+:)?\d+:\d+[.,]\d+)\s*-->\s*((?:\d+:)?\d+:\d+[.,]\d+)[^\n]*\n(.+)", block, re.S)
        if m:
            out.append({"起": clock(m.group(1)), "止": clock(m.group(2)), "话": re.sub(r"<[^>]+>", "", " ".join(m.group(3).split()))})
    return out


def find(path):
    for q in (Path(path), HERE / path, HERE.parent / path):
        if q.exists():
            return q
    stop("找不到：%s" % path)


def new(a):
    if not a.vtt and not a.video:
        stop("至少给一样：带时间码的字幕（vtt 或 srt），或者视频文件")
    vtt, video = a.vtt and find(a.vtt), a.video and find(a.video)
    card = None
    if a.card:
        src = load(find(a.card[0]) / "行动卡.json")
        card = next((c for c in src["行动卡"] if c["id"] == a.card[1]), None)
        if not card:
            stop("那个文件夹里没有 %s" % a.card[1])
        if card.get("kind") != "内容":
            stop("%s 判的是「%s」，不是做内容的卡。真毛病不能靠拍视频盖过去。" % (a.card[1], card.get("action")))
        card = {"编号": card["id"], "标题": card["title"], "要讲": card["brief"]["要讲"], "必须拍到": card["brief"]["必须拍到"], "不要": card["brief"]["不要"]}
    c = S.new_folder(a.case)
    if (c / "片.json").is_file():
        stop("「%s」已经拆过一条片。换一条片就换个名字，例如「%s_2」" % (a.case, a.case))
    lines = subtitles(vtt) if vtt else []
    if vtt and not lines:
        stop("%s 里没读到带时间码的字幕" % vtt.name)
    c.mkdir(parents=True, exist_ok=True)
    total, shots = (lines[-1]["止"] if lines else 0), []
    if video and ffmpeg():
        total = length(video)
        if not total:
            stop("%s 打不开" % video.name)
        (c / "原片截图").mkdir(exist_ok=True)
        for i, (x, y) in enumerate(cuts(video, total), 1):
            f = c / "原片截图" / ("%02d.jpg" % i)
            if strip(video, x, y, f):
                shots.append({"段": i, "起": x, "止": y, "截图": "原片截图/" + f.name})
    elif video:
        print("！这台电脑没有 FFmpeg，看不了画面。想让 AI 看画面，先运行 pip install imageio-ffmpeg，再重来一次。")
        if not lines:
            shutil.rmtree(str(c)) if not any(c.iterdir()) else None
            stop("没有字幕也看不了画面，拆不了")
    save(c / "片.json", {"名字": a.case, "来源": a.link or (video or vtt).name, "为什么选它": a.why or "", "总长": total, "字幕": lines, "镜头": shots, "行动卡": card})
    print("建好了：%s\n总长 %.1f 秒，字幕 %d 句，%s" % (c, total, len(lines), "找到 %d 个镜头，截图在 原片截图/" % len(shots) if shots else "没有画面：拆片表的「画面」一律写「%s」" % UNSEEN))
    if not a.why:
        print("！没写为什么选它。播放高不等于卖得动，最好选有出单记录的片。")


def spans(rows, total, name, bad, gap=0.6):
    """一段接一段，不重叠，不漏。"""
    at = 0.0
    for i, r in enumerate(rows, 1):
        try:
            x, y = float(r["起"]), float(r["止"])
        except (KeyError, TypeError, ValueError):
            bad.append("%s第 %d 行没写起止秒数" % (name, i))
            return
        if y <= x:
            bad.append("%s第 %d 行的止不大于起" % (name, i))
        if abs(x - at) > gap:
            bad.append("%s第 %d 行从 %.1f 秒开始，和上一行接不上（应该是 %.1f）" % (name, i, x, at))
        at = y
    if abs(at - total) > gap:
        bad.append("%s停在 %.1f 秒，没有到 %.1f 秒" % (name, at, total))


def check_split(film, rows, bad):
    if not 1 <= len(rows) <= 30:
        bad.append("拆片表要有 1 到 30 行")
        return
    spans(rows, film["总长"], "拆片表", bad, 1.2)
    for i, r in enumerate(rows, 1):
        if r.get("作用") not in ROLES:
            bad.append("拆片表第 %d 行的作用只能是 %s" % (i, " / ".join(ROLES)))
        said = flat(r.get("原话"))
        if film["字幕"]:
            near = flat(" ".join(l["话"] for l in film["字幕"] if l["止"] >= float(r.get("起", 0)) - 1.5 and l["起"] <= float(r.get("止", 0)) + 1.5))
            if said and said not in near:
                bad.append("拆片表第 %d 行的原话，在这个秒段的字幕里找不到" % i)
        elif said != flat(UNHEARD):
            bad.append("没有字幕，拆片表第 %d 行的原话要写「%s」" % (i, UNHEARD))
        if not film["镜头"] and r.get("画面") != UNSEEN:
            bad.append("没有画面可看，拆片表第 %d 行的画面要写「%s」" % (i, UNSEEN))
        if film["镜头"] and not str(r.get("画面") or "").strip():
            bad.append("拆片表第 %d 行没写画面" % i)


def check_list(film, L, d, bad):
    F = {x["编号"]: x for x in d["事实"]}
    ok = {v["编号"] for v in d["原话"]} | ({film["行动卡"]["编号"]} if film.get("行动卡") else set())
    seen = set()
    for part, head in (("保留", "K"), ("替换", "R"), ("不能改", "N")):
        if not L.get(part):
            bad.append("清单少了「%s」这一栏" % part)
        for r in L.get(part) or []:
            i = str(r.get("编号", ""))
            if not re.fullmatch(head + r"-\d+", i) or i in seen:
                bad.append("「%s」里的编号 %s 不对或重复，要写成 %s-01 这样" % (part, i, head))
            seen.add(i)
            if part == "保留":
                continue
            refs = r.get("依据") or []
            if not any(x in F for x in refs):
                bad.append("%s 没有商品事实撑着，放进「待确认」" % i)
            for x in refs:
                if x in F and F[x]["状态"] in ("缺", "对标数据"):
                    bad.append("%s 用的 %s 是「%s」，不能当自己的卖点" % (i, x, F[x]["状态"]))
                elif x not in F and x not in ok:
                    bad.append("%s 的依据 %s 找不到" % (i, x))
            text = r.get("换成") if part == "替换" else r.get("外观")
            have = set().union(set(), *(S.numbers(F[x]["值"]) for x in refs if x in F))
            if not text:
                bad.append("%s 没写内容" % i)
            if any(not S.number_ok(n, have) for n in S.numbers(text)):
                bad.append("%s 里有依据没有的数字" % i)


def stamp(L, d):
    """清单和它用到的事实一起算指纹：哪个改了，确认都作废。"""
    use = sorted({x for p in ("替换", "不能改") for r in L.get(p) or [] for x in r.get("依据") or []})
    facts = [[x["编号"], x.get("值")] for x in d["事实"] if x["编号"] in use]
    return hashlib.sha256(json.dumps([L.get("保留"), L.get("替换"), L.get("不能改"), facts], ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()[:16]


def taboo(film):
    """行动卡「不要」里用「」圈出来的词，口播和字幕都不许出现。"""
    return [w for t in (film.get("行动卡") or {}).get("不要", []) for w in re.findall("「([^」]+)」", t)]


def check_script(film, L, T, d, bad):
    R, total = V(), T.get("时长")
    if not isinstance(total, int) or not R["时长"][0] <= total <= R["时长"][1]:
        bad.append("脚本的时长要是 %d 到 %d 的整数" % tuple(R["时长"]))
        return
    rows = T.get("镜头") or []
    if not R["镜头数"][0] <= len(rows) <= R["镜头数"][1]:
        bad.append("镜头数要在 %d 到 %d 之间" % tuple(R["镜头数"]))
        return
    spans(rows, total, "脚本", bad, 0.05)
    lang = R["语言"].get(T.get("语言"))
    if not lang:
        bad.append("语言只能是 " + " / ".join(R["语言"]))
        return
    known = {r["编号"]: r for p in ("保留", "替换", "不能改") for r in L.get(p) or []}
    F = {x["编号"]: x for x in d["事实"]}
    size = lambda s: len(s.split()) if lang["按"] == "词" else len(re.sub(r"[\W_]", "", s))
    said = 0
    for i, r in enumerate(rows, 1):
        for k in ("动作", "机位", "不变量", "判退"):
            if not str(r.get(k) or "").strip():
                bad.append("第 %d 镜没写「%s」" % (i, k))
        words = " ".join(str(r.get(k) or "") for k in ("口播", "口播中文", "字幕"))
        refs = r.get("依据") or []
        if any(x not in known for x in refs):
            bad.append("第 %d 镜的依据要写清单里的编号（K / R / N）" % i)
        if words.strip() and not any(str(x).startswith(("R", "N")) for x in refs):
            bad.append("第 %d 镜有口播或字幕，依据里至少要有一个 R 或 N" % i)
        if r.get("口播") and not r.get("口播中文"):
            bad.append("第 %d 镜的口播没有中文回译" % i)
        have = set().union(set(), *(S.numbers(F[f]["值"]) for x in refs if x in known for f in known[x].get("依据") or [] if f in F))
        if any(not S.number_ok(n, have) for n in S.numbers(words)):
            bad.append("第 %d 镜的口播或字幕里有依据没有的数字" % i)
        for kind, _act, w in S.risks(words, d):
            bad.append("第 %d 镜碰到「%s」：%s" % (i, w, kind))
        for w in taboo(film):
            if flat(w) in flat(words):
                bad.append("第 %d 镜用了行动卡说不要的词「%s」" % (i, w))
        n = size(str(r.get("口播") or ""))
        said += n
    if said > lang["每秒"] * total:
        bad.append("口播 %d %s，%s在 %d 秒里最多念 %d %s，要删" % (said, lang["按"], T["语言"], total, lang["每秒"] * total, lang["按"]))


def state(c):
    """把这个文件夹的东西都读出来查一遍。"""
    film, bad = load(c / "片.json"), []
    rows, L, T = load(c / "拆片.json", False), load(c / "清单.json", False), load(c / "脚本.json", False)
    d = None
    if rows is not None:
        check_split(film, rows, bad)
    if L is not None:
        if not (c / "档案.json").is_file():
            stop("这个文件夹里没有 档案.json。先用「产品档案与商品页」建档案，名字用同一个；已经在别的名字里建过，就把 档案.json 和 确认.json 拷过来。")
        d, worse = S.dossier(c, loud=False)
        bad += ["档案：" + x for x in worse if not x.startswith("事实里少了")]
        check_list(film, L, d, bad)
    ok = load(c / "清单确认.json", False)
    yes = bool(ok and L is not None and ok["指纹"] == stamp(L, d))
    if T is not None:
        if L is None:
            bad.append("还没有清单就写了脚本，先补 清单.json")
        else:
            if not yes:
                bad.append("三栏清单还没人确认（或者确认以后又改过），脚本先不算数")
            check_script(film, L, T, d, bad)
    return film, rows, L, T, d, bad, ok if yes else None


def check(a):
    c = folder(a.case)
    film, rows, L, T, d, bad, ok = state(c)
    report(c)
    for b in bad:
        print("  ✗ " + b)
    step = "写 拆片.json" if rows is None else "写 清单.json" if L is None else "请人确认清单，再跑 confirm" if not ok else "写 脚本.json" if T is None else "跑 prompt 拼提示词"
    print("有 %d 处要改" % len(bad) if bad else "✓ 通过。下一步：%s\n报告：%s" % (step, c / "复刻单.html"))
    sys.exit(1 if bad else 0)


def confirm(a):
    c = folder(a.case)
    film, rows, L, T, d, bad, ok = state(c)
    if rows is None or L is None:
        stop("拆片.json 和 清单.json 都要有")
    left = [b for b in bad if not b.startswith(("三栏清单", "第 ", "脚本", "口播", "语言", "镜头数"))]
    if left:
        stop("清单还没通过核对：\n  " + "\n  ".join(left))
    save(c / "清单确认.json", {"谁": a.who, "日期": time.strftime("%Y-%m-%d %H:%M"), "指纹": stamp(L, d)})
    report(c)
    print("✓ %s 确认了三栏清单。清单或用到的事实再改，要重新确认。" % a.who)


def ready(c):
    film, rows, L, T, d, bad, ok = state(c)
    if T is None:
        stop("还没有 脚本.json")
    if bad:
        stop("脚本还没通过核对：\n  " + "\n  ".join(bad))
    return film, L, T, d


def build(L, T, d, pics):
    say = " ".join(str(r["口播"]).strip() for r in T["镜头"] if r.get("口播"))
    if say:
        head = ('AUDIO: one natural voice says this line exactly once, word for word, in %s, every word and tone pronounced correctly: "%s" If a face is visible the lips match the line; otherwise it is a voice-over. '
                'Nothing else is spoken: everything below is silent stage direction and must never be read aloud. No music.') % (V()["语言"][T["语言"]]["提示词写法"], say.replace('"', "'"))
    else:
        head = "AUDIO: natural room sound only. Nobody speaks, no voice-over, no music. Everything below is silent stage direction."
    out = [head, "STAGE DIRECTION:"]
    for i, what in enumerate(pics, 1):
        out.append("参考图 %d 是%s。" % (i, what))
    out.append("要卖的商品：颜色、形状、材质、比例必须和参考图 1 完全一样。" + "；".join(r["外观"] for r in L["不能改"]) + "。")
    out.append("整段画面：" + T.get("场景", "").strip())
    for r in T["镜头"]:
        out.append("%.1f–%.1f 秒：%s（%s）" % (r["起"], r["止"], r["动作"], r["机位"]))
    out.append("手机实拍质感，手指数量正常，不要字幕、水印和标志。没写到的功效和效果不要加。")
    return "\n".join(out)


def prompt(a):
    c = folder(a.case)
    film, L, T, d = ready(c)
    if not str(T.get("场景") or "").strip():
        stop("脚本.json 里没写「场景」：在哪、谁、什么光线")
    text = build(L, T, d, T.get("参考图") or ["要卖的商品"])
    if len(text) > 7000:
        stop("提示词 %d 个字，超过 7000，动作写短一点" % len(text))
    (c / "提示词.txt").write_bytes(text.encode("utf-8"))
    report(c)
    wait = sorted({f for p in ("替换", "不能改") for r in L[p] for f in r["依据"] if f.startswith("F") and next(x for x in d["事实"] if x["编号"] == f)["状态"] != "已确认"})
    print("✓ 拼好了：%s（%d 字）" % (c / "提示词.txt", len(text)))
    if wait:
        print("！%s 还没人确认过。可以先生成看效果，发布前必须拿实物核对。" % "、".join(wait))


class Say:
    """make_video.py 的提示里，命令名换成这里的。"""
    def __init__(self, out):
        self.out = out

    def write(self, s):
        self.out.write(s.replace("python make_video.py fetch", "python fuke.py fetch <文件夹>").replace("把 quote 换成 submit，最后加上 --yes", "用 submit，最后加上 --yes"))

    def __getattr__(self, k):
        return getattr(self.out, k)


def maker(c):
    import make_video as M
    M.OUT, M.LOG = c, c / "生成任务记录.json"
    return M


def small(c, pics):
    """图压到长边 1280 的 JPEG：很多人的网往外传很慢，大图会超时。"""
    out = []
    for i, p in enumerate(pics, 1):
        p = find(p)
        if ffmpeg():
            f = c / ("参考图_%d.jpg" % i)
            if p.resolve() != f.resolve():
                ff("-y", "-i", p, "-vf", "scale='if(gt(iw,ih),min(1280,iw),-2)':'if(gt(iw,ih),-2,min(1280,ih))'", "-frames:v", "1", "-q:v", "3", f)
            p = f if f.is_file() else p
        elif p.stat().st_size > 700000:
            print("！%s 有 %.1f MB，网慢的话会超时，最好先压到 500 KB 以内。" % (p.name, p.stat().st_size / 1e6))
        out.append(str(p))
    return out


def make(a):
    c = folder(a.case)
    film, L, T, d = ready(c)
    want = T.get("参考图") or ["要卖的商品"]
    if len(a.image) != len(want):
        stop("脚本里写了 %d 张参考图，给了 %d 张，要对上，顺序也要一样" % (len(want), len(a.image)))
    f = c / "提示词.txt"
    if not f.is_file() or read(f).strip() != build(L, T, d, want).strip():
        stop("提示词不是照现在的脚本拼的，先跑一次 prompt")
    tip = V()["语言"][T["语言"]].get("标准档提醒")
    if a.tier == "standard" and tip and any(r.get("口播") for r in T["镜头"]):
        print("！" + tip)
    a.prompt, a.seconds = str(f), T["时长"]
    M = maker(c)
    a.image = small(c, a.image)
    M.make(a)
    report(c)


def fetch(a):
    c = folder(a.case)
    M = maker(c)
    M.fetch(a)
    T = load(c / "脚本.json")
    for r in M.book():
        if r.get("file") and (c / r["file"]).is_file() and not r.get("截图") and ffmpeg():
            box = c / ("成片截图_" + Path(r["file"]).stem[-4:])
            box.mkdir(exist_ok=True)
            for i, s in enumerate(T["镜头"], 1):
                strip(c / r["file"], float(s["起"]), min(float(s["止"]), r["seconds"]), box / ("%02d.jpg" % i))
            rows = M.book()
            next(x for x in rows if x.get("id") == r["id"])["截图"] = box.name
            M.keep(rows)
            print("按镜头截好图了：%s。照每一镜的「判退」逐条看。" % box)
    report(c)


def judge(a):
    c = folder(a.case)
    done = [r["file"] for r in load(c / "生成任务记录.json", False) or [] if r.get("file")]
    f = a.file or (done[-1] if done else None)
    if not f or not (c / f).is_file():
        stop("文件夹里没有成片。自己剪的成片放进这个文件夹，用 --file 写文件名")
    if a.judge != "过" and len((a.note or "").strip()) < 4:
        stop("写清是哪一镜、什么毛病")
    log = load(c / "验收.json", False) or []
    log.append({"成片": f, "判": a.judge, "谁": a.who, "话": a.note or "", "日期": time.strftime("%Y-%m-%d %H:%M")})
    save(c / "验收.json", log)
    report(c)
    print("✓ 记下了：%s → %s" % (f, a.judge))
    if a.judge == "重出":
        print("只改出错那一镜的「动作」或「机位」，再跑 check、prompt、quote。")


def report(c):
    film, rows, L, T, d, bad, ok = state(c)
    img = lambda p: Raw('<img style="width:260px" src="%s" alt="">' % E_(p)) if (c / p).is_file() else ""
    h = "<h1>%s · 复刻单</h1><p class='mute'>原片：%s　%s　总长 %.1f 秒</p>" % (E_(film["名字"]), E_(film["来源"]), E_(film["为什么选它"]), film["总长"])
    if bad:
        h += "<h2>还有 %d 处要改</h2><div class='box'>%s</div>" % (len(bad), "<br>".join(E_(b) for b in bad))
    jobs = load(c / "生成任务记录.json", False) or []
    seen = load(c / "验收.json", False) or []
    names = list(dict.fromkeys([j["file"] for j in jobs if j.get("file")] + [s["成片"] for s in seen]))
    if names:
        h += "<h2>成片</h2>"
        for f in names:
            v = [s for s in seen if s["成片"] == f]
            h += "<div class='box'><video controls playsinline style='max-height:520px' src='%s'></video><br>%s</div>" % (E_(f), "<br>".join(tag(s["判"]) + " " + E_("%s，%s　%s" % (s["谁"], s["日期"], s["话"])) for s in v) or "还没有人验收")
            box = next((j.get("截图") for j in jobs if j.get("file") == f), None)
            if box and T:
                h += table(["镜", "画面（头、中、尾）", "判退条件"], [[i, img("%s/%02d.jpg" % (box, i)), s.get("判退")] for i, s in enumerate(T["镜头"], 1)])
    if jobs:
        h += "<h2>花了多少</h2>" + table(["时间", "模型", "秒", "预计美元", "状态"], [[j["at"], j["model"], j["seconds"], j["usd"], j["status"]] for j in jobs])
    if T:
        h += "<h2>%s 秒脚本 · %s</h2>" % (E_(T.get("时长")), E_(T.get("语言"))) + table(["镜", "秒", "动作", "机位", "口播", "屏幕字幕", "不变量", "判退", "依据"], [[i, "%s–%s" % (s.get("起"), s.get("止")), s.get("动作"), s.get("机位"), "%s\n%s" % (s.get("口播") or "（不说话）", s.get("口播中文") or ""), s.get("字幕"), s.get("不变量"), s.get("判退"), " ".join(s.get("依据") or [])] for i, s in enumerate(T.get("镜头") or [], 1)])
        h += "<p class='mute'>屏幕字幕不交给模型生成，导进剪映再加。当地语言的口播，发布前要请懂的人听。</p>"
    if L:
        h += "<h2>三栏清单</h2><p class='mute'>%s</p>" % E_("%s 于 %s 确认" % (ok["谁"], ok["日期"]) if ok else "还没有人确认")
        h += table(["必须保留的结构", "来自原片哪里"], [[r.get("编号", "") + " " + str(r.get("结构")), r.get("来自")] for r in L.get("保留") or []])
        h += "<br>" + table(["原片讲的", "换成我的", "依据"], [[r.get("原来"), r.get("编号", "") + " " + str(r.get("换成")), " ".join(r.get("依据") or [])] for r in L.get("替换") or []])
        h += "<br>" + table(["不能改的外观和规格", "依据"], [[r.get("编号", "") + " " + str(r.get("外观")), " ".join(r.get("依据") or [])] for r in L.get("不能改") or []])
        if L.get("待确认"):
            h += "<div class='box'>待确认：<br>" + "<br>".join(E_(x) for x in L["待确认"]) + "</div>"
    if film.get("行动卡"):
        k = film["行动卡"]
        h += "<h2>接的行动卡 %s</h2><div class='box'>%s<br>必须拍到：%s<br>不要：%s</div>" % (E_(k["编号"]), E_(k["标题"]), E_("；".join(k["必须拍到"])), E_("；".join(k["不要"])))
    if rows:
        shot = lambda r: next((img(s["截图"]) for s in film["镜头"] if s["起"] - 0.3 <= float(r.get("起") or 0) < s["止"] - 0.05), "")
        h += "<h2>拆片表</h2>" + table(["秒", "截图", "画面", "原话", "中文", "作用", "留下什么", "换掉什么"], [["%s–%s" % (r.get("起"), r.get("止")), shot(r), r.get("画面"), r.get("原话"), r.get("中文"), r.get("作用"), r.get("留下"), r.get("换掉")] for r in rows])
    if (c / "提示词.txt").is_file():
        h += "<h2>交给模型的提示词</h2><pre>%s</pre>" % html_text(read(c / "提示词.txt"))
    S.webpage(c / "复刻单.html", film["名字"] + " · 复刻单", h)


def html_text(s):
    return s.replace("&", "&amp;").replace("<", "&lt;")


def main():
    for s in (sys.stdout, sys.stderr):
        if hasattr(s, "reconfigure"):
            s.reconfigure(encoding="utf-8", errors="replace")
    sys.stdout = Say(sys.stdout)
    p = argparse.ArgumentParser(description="爆款复刻")
    s = p.add_subparsers(dest="do", required=True)
    q = s.add_parser("new"); q.add_argument("--case", required=True); q.add_argument("--vtt"); q.add_argument("--video"); q.add_argument("--link"); q.add_argument("--why"); q.add_argument("--card", nargs=2, metavar=("文件夹", "卡号"))
    for n in ("check", "prompt", "fetch"):
        s.add_parser(n).add_argument("case")
    q = s.add_parser("confirm"); q.add_argument("case"); q.add_argument("--who", required=True)
    for n in ("quote", "submit"):
        q = s.add_parser(n); q.add_argument("case"); q.add_argument("--image", nargs="+", required=True); q.add_argument("--tier", choices=["cheap", "standard"], default="cheap"); q.add_argument("--yes", action="store_true")
    q = s.add_parser("judge"); q.add_argument("case"); q.add_argument("--judge", required=True, choices=["过", "重出", "只换声音"]); q.add_argument("--who", required=True); q.add_argument("--note"); q.add_argument("--file")
    a = p.parse_args()
    {"new": new, "check": check, "confirm": confirm, "prompt": prompt, "quote": make, "submit": make, "fetch": fetch, "judge": judge}[a.do](a)


if __name__ == "__main__":
    main()
