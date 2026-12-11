#!/usr/bin/env python3
"""提交生成任务：先报价，你确认了才花钱；提交以后可以合上电脑，回来再取片。
只用 Python 自带的库，Windows 和 Mac 一样。

  python make_video.py check                      看 key 能不能用、还剩多少额度，不花钱
  python make_video.py quote  --image 商品图.jpg --prompt 提示词.txt --seconds 8 --tier cheap
  python make_video.py submit --image 商品图.jpg --prompt 提示词.txt --seconds 8 --tier cheap --yes
  python make_video.py fetch

--tier   cheap 省钱档 / standard 标准档
--image  最多 3 张，用空格隔开；第 1 张放商品白底图，后面可以放场景图。不要放有真人脸的图，会被拒收
key      放在同一个文件夹的 key.txt 里（一行），或者设环境变量 VIDEO_KEY。不要发到群里，不要贴进对话。
"""
import argparse, base64, json, mimetypes, os, random, sys, time, urllib.error, urllib.request
from pathlib import Path
HERE = Path(__file__).resolve().parent
OUT = HERE.parent / '我的产出'
LOG = OUT / '生成任务记录.json'
BASE = os.environ.get('VIDEO_BASE', 'https://api.openlux.ai').rstrip('/')
# 每秒多少美元：2026-12-10 在 OpenLux 实际扣费折算，720p、带声音。价格会变，以后台扣费为准。
TIERS = {'cheap': ('MiniMax-H3', 0.044, 'MiniMax H3'), 'standard': ('doubao-seedance-2-5-flash-261115', 0.115, 'Seedance 2.5 Flash')}


def ask(model, seed, seconds, text, pics):
    """两家的提交格式不一样，这里各写一份。"""
    content = [{'type': 'text', 'text': text}] + [{'type': 'image_url', 'role': 'reference_image', 'image_url': {'url': u}} for u in pics]
    if model == 'MiniMax-H3': return '/minimax/v2/video_generation', {'model': model, 'duration': seconds, 'resolution': '768P', 'ratio': '9:16', 'content': content}
    return '/api/v3/contents/generations/tasks', {'model': model, 'seed': seed, 'duration': seconds, 'resolution': '720p', 'ratio': '9:16', 'generate_audio': True, 'watermark': False, 'content': content}


def look(row):
    """查一条任务，统一成（状态，视频地址，失败原因）。"""
    if row['model'] == 'MiniMax-H3':
        t = call('/minimax/v2/query/video_generation/' + row['id']).get('task') or {}; c = t.get('content') or {}
        return t.get('status'), c.get('url') or c.get('video_url'), (t.get('error') or {}).get('message', '')
    t = call('/api/v3/contents/generations/tasks/' + row['id'])
    return t.get('status'), (t.get('content') or {}).get('video_url'), (t.get('error') or {}).get('message', '')


def stop(text): print('✗ ' + text); sys.exit(1)


def words(path):
    """Windows 上记事本和 PowerShell 存出来的编码不一样，这里都认。"""
    raw = Path(path).read_bytes()
    if raw[:2] in (b'\xff\xfe', b'\xfe\xff'): return raw.decode('utf-16').strip()
    try: return raw.decode('utf-8-sig').strip()
    except UnicodeDecodeError: return raw.decode('gbk', 'replace').strip()


def key():
    k = os.environ.get('VIDEO_KEY', '').strip()
    f = HERE / 'key.txt'
    if not k and f.is_file(): k = words(f)
    if not k: stop(f'没有 key。把你的 key 存成 {f}，只放一行。')
    if not k.isascii() or len(k.split()) != 1: stop('key.txt 里只能放 key 这一行，不要带别的字。')
    return k


def call(path, body=None, wait=120, silent=False):
    data = json.dumps(body).encode('utf-8') if body is not None else None
    req = urllib.request.Request(BASE + path, data=data, headers={'Authorization': 'Bearer ' + key(), 'Content-Type': 'application/json', 'User-Agent': 'tiktok-shop-skills/1'})
    try:
        with urllib.request.urlopen(req, timeout=wait) as r: return json.loads(r.read().decode('utf-8'))
    except urllib.error.HTTPError as e:
        text = e.read().decode('utf-8', 'replace')[:300]
        if e.code == 401: stop('key 不对或者已经作废，去服务商后台换一把。')
        if e.code in (402, 403): stop('余额不够或没有权限，去服务商后台看。' + text)
        if 'real person' in text: stop('图里有真人的脸，这个模型不收。换一张只有商品的图再交，这次没有扣钱。')
        if silent and e.code >= 500: return None
        stop(f'服务器拒绝了（{e.code}）：{text}')
    except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
        if silent: return None
        stop(f'连不上 {BASE}，检查网络后再试一次：{e}')


def check(a):
    t = call('/api/usage/token').get('data') or {}
    have = {m['id'] for m in call('/v1/models').get('data', [])}
    off = [name for model, _, name in TIERS.values() if model not in have]
    if t.get('unlimited_quota'): print('！这把 key 没有设花费上限，建议到服务商后台设一个。')
    end = time.strftime('%m-%d %H:%M', time.localtime(t['expires_at'])) if t.get('expires_at') else '没有设'
    left = t.get('total_available', 0) / 500000  # 这家的 50 万点 = 1 美元
    print(f'✓ key 能用｜还剩 ${left:.2f}｜到期：{end}' + (f'\n这把 key 用不了：{"、".join(off)}' if off else ''))


def picture(path):
    p = Path(path)
    if not p.is_file(): stop(f'找不到图片：{path}')
    if p.suffix.lower() not in ('.jpg', '.jpeg', '.png', '.webp'): stop(f'图片要用 jpg、png 或 webp：{p.name}')
    if p.stat().st_size > 8_000_000: stop(f'{p.name} 超过 8 MB，先压小一点。')
    return f'data:{mimetypes.guess_type(p.name)[0] or "image/jpeg"};base64,' + base64.b64encode(p.read_bytes()).decode()


def book(): return json.loads(LOG.read_text(encoding='utf-8')) if LOG.is_file() else []


def keep(rows):
    OUT.mkdir(parents=True, exist_ok=True); LOG.write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding='utf-8')


def make(a):
    model, rate, name = TIERS[a.tier]
    prompt = Path(a.prompt)
    if not prompt.is_file(): stop(f'找不到提示词文件：{a.prompt}')
    text = words(prompt)
    if len(text) < 20: stop('提示词太短，先把脚本写进去。')
    if not 4 <= a.seconds <= 15: stop('秒数要在 4 到 15 之间。')
    if len(a.image) > 3: stop('最多 3 张图。')
    pics = [picture(p) for p in a.image]
    print(f'模型：{name}｜{a.seconds} 秒｜竖屏｜带声音｜{len(pics)} 张参考图\n预计花费：约 ${rate * a.seconds:.2f}')
    if a.do == 'quote': print('这一步没有花钱。没问题就把 quote 换成 submit，最后加上 --yes。'); return
    if not a.yes: stop('还没有提交。确认要花这笔钱，就在最后加上 --yes。')
    same = [r for r in book() if r['status'] == '生成中' and r['prompt'] == text and r['model'] == model]
    if same: stop('同样的任务已经在生成了，不用再交一次。运行 fetch 取片。')
    seed = random.randint(1, 2_000_000_000)  # 也当暗号用：万一提交后没收到回信，靠它在任务列表里认出自己那条
    row = {'id': None, 'seed': seed, 'model': model, 'seconds': a.seconds, 'usd': round(rate * a.seconds, 2), 'prompt': text, 'status': '生成中', 'at': time.strftime('%m-%d %H:%M'), 'ts': int(time.time())}
    keep(book() + [row]); print('正在提交，最多等 5 分钟，不要关窗口……')
    path, body = ask(model, seed, a.seconds, text, pics)
    try: answer = call(path, body, wait=300, silent=True)
    except SystemExit:  # 服务器明确拒绝，没建任务；记成失败，换了 key 或图以后才能再交
        rows = book(); next(r for r in rows if r.get('seed') == seed)['status'] = '失败'; keep(rows); raise
    rows = book(); mine = next(r for r in rows if r.get('seed') == seed)
    if answer is None:
        if model == 'MiniMax-H3': mine['status'] = '没有回信'; keep(rows); stop('服务器没有回信，任务可能已经建好、已经扣费。不要重复提交，先到服务商后台看一眼。')
        print('服务器没有回信，但任务可能已经建好、已经扣费。不要重复提交，过几分钟运行 fetch，它会去找。'); return
    answer['id'] = answer.get('id') or answer.get('task_id')
    if not answer['id']: mine['status'] = '失败'; keep(rows); stop('没有提交成功：' + json.dumps(answer, ensure_ascii=False)[:300])
    mine['id'] = answer['id']; keep(rows)
    print(f'✓ 已提交，任务号 {answer["id"]}\n一般 2 到 6 分钟。可以先去吃饭，回来运行：python make_video.py fetch')


def fetch(a):
    rows = book(); left = [r for r in rows if r['status'] == '生成中']
    if not left: print('没有在生成的任务。'); return
    for r in [r for r in left if not r['id'] and r['model'] == 'MiniMax-H3']:  # 这家没有任务列表可查
        r['status'] = '没有回信'; keep(rows); left.remove(r); print(f'？ {r["at"]} 那条提交时断了，不知道建没建成。先别重交，先到服务商后台看一眼。')
    if any(not r['id'] for r in left):  # 提交时没收到回信的，按暗号去列表里找
        seen = {x.get('seed'): x.get('id') for x in call('/api/v3/contents/generations/tasks?page_num=1&page_size=100').get('items', [])}
        for r in left: r['id'] = r['id'] or seen.get(r.get('seed'))
        keep(rows)
    for r in left:
        if not r['id']:  # 还在生成的任务，列表里不带暗号，要等它跑完才认得出来
            if time.time() - r.get('ts', 0) < 1200: print(f'… {r["at"]} 那条还认不出来，可能正在生成。不要重新提交，过几分钟再运行一次 fetch。')
            else: r['status'] = '没建成'; keep(rows); print(f'？ {r["at"]} 那条过了 20 分钟还是找不到，没有建成，可以重新提交。')
            continue
        state, url, why = look(r)
        if state == 'succeeded' and url:
            f = OUT / f'成片_{r["at"].replace(" ", "_").replace(":", "")}_{r["id"][-4:]}.mp4'
            with urllib.request.urlopen(urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'}), timeout=300) as v: f.write_bytes(v.read())
            r.update(status='完成', file=f.name); print(f'✓ 好了：{f}')
        elif state in ('failed', 'expired', 'cancelled'): r.update(status='失败', reason=str(why)[:200]); print(f'✗ 这条没成功，一般不扣钱：{r["reason"]}\n  原样再交一次；还不行就改提示词或换图。')
        else: print(f'… 还在生成（{r["at"]} 提交的）。过两分钟再运行一次 fetch。')
        keep(rows)


def main():
    for s in (sys.stdout, sys.stderr):
        if hasattr(s, 'reconfigure'): s.reconfigure(encoding='utf-8', errors='replace')
    p = argparse.ArgumentParser(description='先报价，确认了才花钱；提交以后回来取片。'); sub = p.add_subparsers(dest='do', required=True)
    for n in ('quote', 'submit'):
        q = sub.add_parser(n); q.add_argument('--image', nargs='+', required=True); q.add_argument('--prompt', required=True)
        q.add_argument('--seconds', type=int, default=8); q.add_argument('--tier', choices=list(TIERS), default='cheap'); q.add_argument('--yes', action='store_true')
    sub.add_parser('fetch'); sub.add_parser('check'); a = p.parse_args(); {'fetch': fetch, 'check': check}.get(a.do, make)(a)


if __name__ == '__main__': main()
