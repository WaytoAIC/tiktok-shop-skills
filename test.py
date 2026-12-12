# -*- coding: utf-8 -*-
"""把整个仓查一遍：技能说明齐不齐、样例 JSON 读不读得了、六份考卷全不全对。python test.py。不联网，不花钱。"""
import json, os, re, subprocess, sys
from pathlib import Path

for s in (sys.stdout, sys.stderr):
    if hasattr(s, "reconfigure"):
        s.reconfigure(encoding="utf-8", errors="replace")
R = Path(__file__).resolve().parent
bad = []
skills = sorted(p for p in R.rglob("SKILL.md") if ".git" not in p.parts)
names = []
for p in skills:
    t = p.read_text(encoding="utf-8")
    m = re.match(r"---\nname: (\S+)\ndescription: (.+)\n---\n", t)
    if not m:
        bad.append("%s 开头的 name、description 写法不对" % p.relative_to(R))
        continue
    names.append(m.group(1))
    if len(m.group(2)) > 1024:
        bad.append("%s 的 description 超过 1024 个字" % p.relative_to(R))
    for f in re.findall(r"(?:示例材料|小技能|商品页与复刻|选品|评论闭环|亚马逊品转TK)/[^\s`\"，。）<*]+\.(?:csv|py|md|vtt)", t):
        if "结果/" not in f and not (R / f).is_file():
            bad.append("%s 里写的 %s 不存在" % (p.relative_to(R), f))
if len(names) != 27 or len(set(names)) != 27:
    bad.append("应该有 27 个不重名的技能，现在 %d 个" % len(set(names)))
for p in R.rglob("*.json"):
    if ".git" not in p.parts and "结果" not in p.parts:
        try:
            json.loads(p.read_text(encoding="utf-8-sig"))
        except ValueError as e:
            bad.append("%s 读不了：%s" % (p.relative_to(R), e))
rows = [json.loads(x) for x in (R / "tiktok-data-channels/references/catalog.jsonl").read_text(encoding="utf-8").splitlines() if x.strip()]
if len(rows) != 437:
    bad.append("接口目录应该有 437 行，现在 %d 行" % len(rows))
print("技能 %d 个，接口目录 %d 行，说明和样例%s\n" % (len(names), len(rows), "没问题" if not bad else "有 %d 处问题" % len(bad)))
for d in ("1688查价", "亚马逊品转TK", "选品", "评论闭环", "商品页与复刻", "小技能"):
    p = subprocess.run([sys.executable, "-B", "考卷.py"], cwd=str(R / d), stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1"))
    out = p.stdout.decode("utf-8", "replace").strip()
    print("%s %s：%s" % ("过  " if p.returncode == 0 else "没过", d, out.splitlines()[-1] if out else ""))
    for x in out.splitlines():
        if x.startswith("略"):
            print("       " + x)
    if p.returncode:
        bad.append(d + " 的考卷没过")
        print(out)
print("\n" + ("全部通过。" if not bad else "要改：\n  " + "\n  ".join(bad)))
sys.exit(1 if bad else 0)
