# -*- coding: utf-8 -*-
"""把 28 个技能挂到 AI 助手的技能文件夹里。先 clone 本仓，再在仓里跑：

  python install.py --target claude            Claude Code
  python install.py --target codex             Codex
  python install.py --target openclaw          OpenClaw
  python install.py --dest 文件夹              挂到别处
  python install.py --target claude --remove   只拿掉本脚本挂上去的

挂的是快捷链接，不是复制：技能之间要共用脚本，本仓装好以后别挪、别删。更新就在仓里 git pull，不用重装。
同名的技能已经有了，不会覆盖，只会告诉你。
"""
import argparse, os, re, subprocess, sys
from pathlib import Path

for s in (sys.stdout, sys.stderr):
    if hasattr(s, "reconfigure"):
        s.reconfigure(encoding="utf-8", errors="replace")
R = Path(__file__).resolve().parent
HOME = {"claude": ("CLAUDE_CONFIG_DIR", ".claude"), "codex": ("CODEX_HOME", ".codex"), "openclaw": ("OPENCLAW_HOME", ".openclaw")}


def link(src, dst):
    try:
        os.symlink(str(src), str(dst), target_is_directory=True)
    except OSError:
        if os.name != "nt":
            raise
        subprocess.run(["cmd", "/c", "mklink", "/J", str(dst), str(src)], check=True, stdout=subprocess.DEVNULL)      # Windows 没有管理员权限时用目录联接


def unlink(p):
    try:
        os.unlink(str(p))
    except OSError:
        os.rmdir(str(p))                                                # Windows 的目录联接：只去掉联接，不动里面的文件


def main():
    a = argparse.ArgumentParser(description="把 28 个技能挂到 AI 助手的技能文件夹里")
    a.add_argument("--target", choices=list(HOME), default="claude")
    a.add_argument("--dest")
    a.add_argument("--remove", action="store_true")
    a = a.parse_args()
    env, sub = HOME[a.target]
    box = Path(a.dest).expanduser() if a.dest else Path(os.environ.get(env) or Path.home() / sub) / "skills"
    box.mkdir(parents=True, exist_ok=True)
    done, same, clash = 0, 0, []
    for f in sorted(R.rglob("SKILL.md")):
        src = f.parent
        name = re.search(r"^name: (\S+)", f.read_text(encoding="utf-8"), re.M).group(1)
        dst = box / name
        mine = dst.exists() and dst.resolve() == src.resolve()
        if a.remove:
            if mine:
                unlink(dst)
                done += 1
        elif mine:
            same += 1
        elif os.path.lexists(str(dst)):
            clash.append(name)
        else:
            link(src, dst)
            done += 1
    if a.remove:
        print("拿掉了 %d 个：%s" % (done, box))
        return
    print("新挂上 %d 个，原来就有 %d 个：%s" % (done, same, box))
    if clash:
        print("这几个名字已经有别的技能了，没有动：" + "、".join(clash))
    print("重启一次 AI 助手就能用。")


if __name__ == "__main__":
    main()
