# -*- coding: utf-8 -*-
"""图位：把没有字的底图，排成一套能上架的商品图。字、尺寸线、步骤号都由这里贴，不让模型写。只用 Python 自带的库，排版用电脑上的 Chrome 或 Edge。

  python tuwei.py 结果/地垫            查每个图位的字有没有依据，再出图，存进 图片/
  python tuwei.py 结果/地垫 --only 6    只重出第 6 张
"""
import argparse, os, shutil, subprocess, sys, tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import shangpin as S  # noqa: E402

E = S.E_
SIZE = 1600
KINDS = ("整图", "上字下图", "特写", "四格", "三步", "尺寸", "对比", "变化")


def browser():
    """Windows 自带 Edge，Mac 一般有 Chrome。"""
    pf = [os.environ.get(k, "") for k in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA")]
    for p in [os.environ.get("BROWSER_EXE", ""), "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome", "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge"] + [os.path.join(x, *y) for x in pf if x for y in (("Google", "Chrome", "Application", "chrome.exe"), ("Microsoft", "Edge", "Application", "msedge.exe"))] + [shutil.which(x) or "" for x in ("google-chrome", "chromium", "msedge")]:
        if p and os.path.isfile(p):
            return p
    S.stop("没找到 Chrome 或 Edge，装一个再来")


CSS = """*{box-sizing:border-box;margin:0}html,body{width:1600px;height:1600px;overflow:hidden}body{background:var(--bg);color:var(--ink);font-family:"Avenir Next","Segoe UI",Arial,sans-serif;position:relative}
.h{font-family:Didot,"Bodoni MT",Georgia,serif;font-weight:500;font-size:132px;line-height:1.02;letter-spacing:-1px}.k{font-size:31px;font-weight:700;letter-spacing:8px;text-transform:uppercase;color:var(--hi);margin-bottom:22px}.s{font-size:46px;line-height:1.32;font-weight:500;color:var(--soft);margin-top:26px}
.f{position:absolute;inset:0;width:100%;height:100%;object-fit:cover}.p{border-radius:34px;background-size:cover;background-position:center}.top{position:absolute;left:96px;right:96px;top:92px}.t{font-size:44px;font-weight:600;line-height:1.2}.t small{display:block;font-size:34px;font-weight:500;color:var(--soft);margin-top:6px}
.n{display:inline-flex;align-items:center;justify-content:center;width:66px;height:66px;border-radius:50%;background:var(--hi);color:#fff;font-size:34px;font-weight:700;margin-right:20px;flex:none}.row{display:flex;align-items:center}
.dim{position:absolute;background:var(--hi)}.d{position:absolute;font-size:44px;font-weight:700;white-space:nowrap}.mult{mix-blend-mode:multiply}"""


def pic(src, style="", cls="p"):
    return '<div class="%s" style="background-image:url(\'%s\');%s"></div>' % (cls, src, style)


def words(x, style=""):
    return '<div class="top" style="%s">%s<div class="h">%s</div>%s</div>' % (style, '<div class="k">%s</div>' % E(x["小字"]) if x.get("小字") else "", E(x.get("标题")), '<div class="s">%s</div>' % E(x["说明"]) if x.get("说明") else "")


def draw(x, url):
    """一个图位 → 一页网页。"""
    b, kind, tags = [url(f) for f in x.get("底图", [])], x["版式"], x.get("格子", [])
    at = x.get("对准", "center")
    zoom = "background-position:%s;background-size:%s" % (at, x.get("放大", "cover"))
    if kind == "整图":
        return '<img class="f" src="%s">' % b[0]
    if kind == "上字下图":
        return words(x) + pic(b[0], "position:absolute;left:0;right:0;bottom:0;height:%dpx;border-radius:0;%s" % (x.get("图高", 1010), zoom))
    if kind == "特写":
        side = "left:0;right:0;top:0;height:700px;background:linear-gradient(var(--bg) 55%,transparent)"
        z = '<div style="position:absolute;left:96px;bottom:96px;width:520px;height:520px;border-radius:50%%;border:12px solid #fff;box-shadow:0 18px 50px rgba(0,0,0,.28);background:url(\'%s\') center/cover"></div>' % b[1] if len(b) > 1 else ""
        return pic(b[0], "position:absolute;inset:250px 0 0 0;border-radius:0;background-position:%s" % at) + '<div style="position:absolute;%s"></div>' % side + words(x) + z
    if kind == "四格":
        h = "".join('<div>%s<div class="t" style="margin-top:20px">%s</div></div>' % (pic(b[i], "height:540px"), E(t)) for i, t in enumerate(tags[:4]))
        return words(x, "top:76px") + '<div style="position:absolute;left:96px;right:96px;bottom:60px;display:grid;grid-template-columns:1fr 1fr;gap:34px 40px">%s</div>' % h
    if kind == "三步":
        h = "".join('<div>%s<div class="row t" style="margin-top:30px"><span class="n">%d</span>%s</div></div>' % (pic(b[i], "height:900px;" + zoom), i + 1, E(t)) for i, t in enumerate(tags[:3]))
        return words(x) + '<div style="position:absolute;left:72px;right:72px;bottom:120px;display:grid;grid-template-columns:1fr 1fr 1fr;gap:32px">%s</div>' % h
    if kind == "变化":
        h = "".join('<div>%s<div class="t" style="margin-top:30px;text-align:center">%s</div></div>' % (pic(b[i], "height:900px;" + zoom), E(t)) for i, t in enumerate(tags[:3]))
        return words(x) + '<div style="position:absolute;left:72px;right:72px;bottom:150px;display:grid;grid-template-columns:1fr 1fr 1fr;gap:32px">%s</div>' % h
    if kind == "对比":
        rows = "".join('<tr>%s</tr>' % "".join('<td>%s</td>' % E(c) for c in r) for r in x.get("表", []))
        return words(x, "top:76px") + pic(b[0], "position:absolute;left:0;right:0;top:%dpx;height:%dpx;border-radius:0;%s" % (1050 - x.get("图高", 700), x.get("图高", 700), zoom)) + '<style>table{position:absolute;left:96px;right:96px;bottom:64px;width:1408px;border-collapse:collapse;font-size:42px}td{padding:21px 10px;border-top:2px solid var(--line);width:36%%;font-weight:600}td:first-child{width:28%%;color:var(--soft);font-weight:500}tr:first-child td{border:0;color:var(--hi);font-weight:700}</style><table>%s</table>' % rows
    # 尺寸：按真实厘米数画，大小比例不会错。底图 = [垫子正上方白底图, 参照物白底图, 背景]
    out = '<img class="f" src="%s">' % b[2] if len(b) > 2 else ""
    out += words(x, "top:76px")
    sizes, ref = x["尺寸"], x.get("参照物厘米") or [0, 0]
    k = min(960 / max(s["长"] for s in sizes), (1600 - 290 - 130 * len(sizes)) / sum(s["宽"] for s in sizes))
    y = 280 + (1600 - 290 - 130 * len(sizes) - sum(s["宽"] * k for s in sizes)) / 2
    corner = x.get("圆角厘米")                                        # 平的东西（垫子、毯子）填圆角，按形状裁；立体的不填，白底自动融进背景
    for s in sizes:
        w, h = s["长"] * k, s["宽"] * k
        x0 = 96
        if corner is None:
            out += '<img class="mult" src="%s" style="position:absolute;left:%dpx;top:%dpx;width:%dpx;height:%dpx">' % (b[0], x0, y, w, h)
        else:
            out += '<img src="%s" style="position:absolute;left:%dpx;top:%dpx;width:%dpx;height:%dpx;border-radius:%dpx;box-shadow:0 14px 34px rgba(70,50,30,.30)">' % (b[0], x0, y, w, h, corner * k)
        if len(b) > 1 and ref[1]:
            out += '<img src="%s" style="position:absolute;left:%dpx;top:%dpx;height:%dpx">' % (b[1], x0 + 5 * k, y + (h - ref[1] * k) / 2, ref[1] * k)
        yy, xx = y + h + 30, x0 + w + 44
        out += '<i class="dim" style="left:%dpx;top:%dpx;width:%dpx;height:4px"></i><i class="dim" style="left:%dpx;top:%dpx;width:4px;height:28px"></i><i class="dim" style="left:%dpx;top:%dpx;width:4px;height:28px"></i>' % (x0, yy, w, x0, yy - 12, x0 + w - 4, yy - 12)
        out += '<i class="dim" style="left:%dpx;top:%dpx;width:4px;height:%dpx"></i><i class="dim" style="left:%dpx;top:%dpx;width:28px;height:4px"></i><i class="dim" style="left:%dpx;top:%dpx;width:28px;height:4px"></i>' % (xx, y, h, xx - 12, y, xx - 12, y + h - 4)
        out += '<span class="d" style="left:%dpx;top:%dpx;width:%dpx;text-align:center">%s</span><span class="d" style="left:%dpx;top:%dpx">%s</span>' % (x0, yy + 16, w, E(s["长写作"]), xx + 34, y + h / 2 - 30, E(s["宽写作"]))
        if s.get("名字"):
            out += '<span class="h" style="position:absolute;left:%dpx;top:%dpx;font-size:84px">%s</span>' % (xx + 34, y + h / 2 - 128, E(s["名字"]))
        y += h + 130
    return out


def text_of(x):
    t = [x.get("小字"), x.get("标题"), x.get("说明")] + list(x.get("格子", [])) + [c for r in x.get("表", []) for c in r] + [s[k] for s in x.get("尺寸", []) for k in ("长写作", "宽写作", "名字") if s.get(k)]
    return " ".join(str(v) for v in t if v)


def shoot(exe, page, out):
    """用浏览器截图，再由浏览器自己转成 jpg（不用装别的库）。"""
    with tempfile.TemporaryDirectory() as tmp:
        png = Path(tmp) / "a.png"
        base = [exe, "--headless=new", "--disable-gpu", "--hide-scrollbars", "--allow-file-access-from-files", "--no-first-run", "--user-data-dir=" + str(Path(tmp) / "u")]
        subprocess.run(base + ["--window-size=%d,%d" % (SIZE, SIZE), "--virtual-time-budget=4000", "--screenshot=" + str(png), page.as_uri()], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=120)
        if not png.is_file():
            S.stop("浏览器没出图，关掉所有浏览器窗口再试一次")
        conv = Path(tmp) / "c.html"
        conv.write_text("<script>let i=new Image;i.onload=()=>{let c=document.createElement('canvas');c.width=i.width;c.height=i.height;c.getContext('2d').drawImage(i,0,0);document.title='ok';document.body.textContent=c.toDataURL('image/jpeg',.9)};i.src='a.png'</script><body></body>", encoding="utf-8")
        r = subprocess.run(base + ["--virtual-time-budget=8000", "--dump-dom", conv.as_uri()], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=120)
        html = r.stdout.decode("utf-8", "replace")
        if "data:image/jpeg;base64," in html:
            import base64
            out.write_bytes(base64.b64decode(html.split("data:image/jpeg;base64,")[1].split("<")[0]))
        else:
            shutil.copyfile(str(png), str(out.with_suffix(".png")))


def main():
    for s in (sys.stdout, sys.stderr):
        if hasattr(s, "reconfigure"):
            s.reconfigure(encoding="utf-8", errors="replace")
    p = argparse.ArgumentParser(description="图位排版")
    p.add_argument("case"); p.add_argument("--only", type=int); p.add_argument("--check", action="store_true")
    a = p.parse_args()
    c = S.folder(a.case)
    d, _ = S.dossier(c, loud=False)
    T = S.load(c / "图位.json")
    bad = 0
    for i, x in enumerate(T["图"], 1):
        if x.get("版式") not in KINDS:
            S.stop("第 %d 张的版式只能是 %s" % (i, " / ".join(KINDS)))
        for f in x.get("底图", []):
            if not (c / f).is_file():
                S.stop("第 %d 张的底图 %s 找不到" % (i, f))
        t = text_of(x)
        got, why = S.judge(t, x.get("依据") or [], d) if t.strip() else ("能用", "")
        hit = S.inner(t)
        if hit:
            got, why = "退回", "「%s」是内部话，买家会看到" % hit
        if got == "能用":
            got, why = "先验证", "AI 照原图生成的，拿实物比过再用"
        x["_"], bad = (got, why), bad + (got == "退回")
        print("%s %s｜第 %d 张 %s：%s" % ("✗" if got == "退回" else "·", got, i, x.get("用途"), why))
    if bad:
        S.stop("有 %d 张的字没有依据，改了再出图" % bad)
    if a.check:
        return
    exe, box = browser(), c / "图片"
    box.mkdir(exist_ok=True)
    st = dict({"底": "#F3EDE4", "字": "#2E2925", "淡字": "#76695D", "点缀": "#A2682F", "线": "#D9CDBE"}, **T.get("颜色", {}))
    for i, x in enumerate(T["图"], 1):
        if a.only and a.only != i:
            continue
        page = (c / "_排版.html").resolve()
        page.write_text('<!doctype html><meta charset="utf-8"><style>:root{--bg:%s;--ink:%s;--soft:%s;--hi:%s;--line:%s}%s</style><body>%s</body>' % (st["底"], st["字"], st["淡字"], st["点缀"], st["线"], CSS, draw(x, lambda f: (c / f).resolve().as_uri())), encoding="utf-8")
        for old in box.glob("AI_%02d_*" % i):
            old.unlink()
        shoot(exe, page, box / ("AI_%02d_%s.jpg" % (i, x.get("用途"))))
        page.unlink()
    print("✓ 出好了，在 %s" % box)


if __name__ == "__main__":
    main()
