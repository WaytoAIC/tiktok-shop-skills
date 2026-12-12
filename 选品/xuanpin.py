# -*- coding: utf-8 -*-
"""选品第一关 (Windows / Mac,Codex 或 WorkBuddy)

两个方法,给一个大类或一个大单品,跑出一批候选,一个品一行:
  抄竞品      在一个类目里找「卖得动、拍的人还不多」的品
  大单品配件  先锁定一个很多人已经买了的大件,再找它的配件

分工:脚本筛数和下结论;AI 只看标题和图打标签;要不要做由人定。

用法(在本文件夹里):
  python xuanpin.py list
  python xuanpin.py chao --cat 家纺
  python xuanpin.py peijian --host Tesla
  python xuanpin.py decide 结果/抄竞品_家纺
  python xuanpin.py suan 示例/算账_腰靠枕.json
离线数据包只有自编样例,用来试流程。真选品要加 --online,用本机的 fastmoss 查(每页 1 点)。
只用 Python 3.8+ 标准库。
"""
import argparse
import base64
import csv
import html
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from datetime import date

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding='utf-8', errors='replace')
    except Exception:
        pass

HERE = os.path.dirname(os.path.abspath(__file__))
PACK = os.path.join(HERE, '离线数据包')
OUT = os.path.join(HERE, '结果')
CONTENT_DIR = os.path.join(os.path.dirname(HERE), '亚马逊品转TK')
CONTENT_CANDIDATE = '内容小测候选'
VERDICTS = ('能跟', CONTENT_CANDIDATE, '待核', '不跟')

TAGS = {
    '抄竞品': {'类': ('通用款', '品牌款', '侵权风险', '安全合规', '看不懂'), '季节': ('全年', '季节品'),
               '带电': ('是', '否'), '好拍': ('是', '否', '看不出')},
    '大单品配件': {'类': ('配件', '大单品本体', '无关'), '卖家': ('第三方', '品牌官方', '看不出'),
                   '型号': ('写清了', '没写清', '不需要'), '风险': ('没看到', '侵权', '安全合规'), '带电': ('是', '否')},
}
KINDS = ('保护', '替换耗材', '收纳', '安装固定', '装饰', '功能增强')


def load(path, default=None):
    if not os.path.exists(path):
        return default
    try:
        with open(path, encoding='utf-8-sig') as f:
            return json.load(f)
    except ValueError as e:
        print('文件格式坏了,读不了:%s\n  %s\n  多半是少了逗号、引号,或者用了中文引号。改好再运行。' % (path, e))
        sys.exit(2)


def dump(path, obj):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)


def is_num(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool)


def num(x):
    return x if is_num(x) else 0


def safe(name):
    return re.sub(r'[\\/:*?"<>|\s]+', '_', name.strip()).strip('_') or '未命名'


# ---------- 取数 ----------

def flat(it):
    """FastMoss 的一条搜索结果 → 一行。"""
    p, s, d = it.get('product') or {}, it.get('sales_summary') or {}, it.get('distribution_summary') or {}
    cat = p.get('category') or {}
    return {
        'product_id': str(p.get('product_id', '')), '标题': p.get('title', ''),
        '近7天销量': s.get('last_7d_units_sold'), '近28天销量': s.get('last_28d_units_sold'),
        '近28天销售额': s.get('last_28d_gmv'), '最低价': p.get('floor_price'), '最高价': p.get('ceiling_price'),
        '带货达人数': d.get('linked_creator_count'), '带货视频数': d.get('linked_video_count'),
        '上架日期': p.get('launch_date'), '评分': p.get('product_rating'),
        '跨境店': p.get('is_cross_border'), '全托管': p.get('is_fully_managed'),
        '类目': ' > '.join(x['name'] for x in (cat.get('l1'), cat.get('l2'), cat.get('l3')) if x and x.get('name')),
        '店铺': (it.get('shop') or {}).get('shop_name', ''), '图': p.get('cover_url', ''),
        '链接': (p.get('tiktok_product_url') or '').split('?')[0],
    }


def fetch(args):
    exe = shutil.which('fastmoss')
    if not exe:
        return None, '本机没有 fastmoss 命令'
    fd, tmp = tempfile.mkstemp(suffix='.json')
    with os.fdopen(fd, 'w', encoding='utf-8') as f:
        json.dump(args, f)
    try:
        r = subprocess.run([exe, 'call', '--tool', 'product_search', '--args-file', tmp],
                           capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=90)
        d = json.loads(r.stdout)
    except Exception as e:
        return None, 'fastmoss 没返回数据(可能没登录或点数用完):%s' % str(e)[:120]
    finally:
        os.remove(tmp)
    if not isinstance(d, dict) or 'list' not in d:
        return None, 'fastmoss 返回里没有商品列表:' + json.dumps(d, ensure_ascii=False)[:160]
    return d['list'] or [], None


def fetch_pages(args, pages, required=True):
    rows = {}
    for n in range(1, pages + 1):
        got, err = fetch(dict(args, page=n, pagesize=10))
        if err:
            if not rows and not required:
                print('低销量补查没有返回结果，本次只有已取得的样本：%s' % err)
                break
            if not rows:
                print('在线没取到:%s\n去掉 --online 就能用离线数据包。' % err)
                sys.exit(2)
            print('第 %d 页没取到,先用前面几页:%s' % (n, err))
            break
        for it in got:
            r = flat(it)
            rows.setdefault(r['product_id'], r)
        if len(got) < 10:
            break
    return list(rows.values())


# ---------- 第一道:脚本筛数 ----------

def derive(r):
    u28, v = num(r.get('近28天销量')), num(r.get('带货视频数'))
    r['均价'] = round(num(r.get('近28天销售额')) / u28, 2) if u28 and num(r.get('近28天销售额')) else r.get('最低价')
    r['近7天占比'] = round(num(r.get('近7天销量')) / u28, 2) if u28 else 0
    r['每条视频带几件'] = round(u28 / v, 1) if v else None
    return r


def gate_chao(r, K):
    lo, hi = K['均价_美元']
    a, b = K['近28天销量']
    if r.get('全托管'):
        return '全托管店(平台自己定价,跟不了价)'
    if not a <= num(r.get('近28天销量')) <= b:
        return '近 28 天销量不在 %d–%d' % (a, b)
    if r['近7天占比'] < K['近7天占近28天至少']:
        return '最近 7 天在掉'
    if not lo <= num(r['均价']) <= hi:
        return '均价不在 %d–%d 美元' % (lo, hi)
    if num(r.get('带货达人数')) > K['带货达人不超过']:
        return '带货达人超过 %d,挤了' % K['带货达人不超过']
    if num(r.get('带货视频数')) < K['带货视频至少']:
        return '带货视频不到 %d 条(多半是直播间或补差价链接)' % K['带货视频至少']
    return None


def content_config():
    return load(os.path.join(CONTENT_DIR, '口径.json'))


def can_screen_for_content(r, sales_floor, video_ceiling):
    units = r.get('近28天销量')
    videos = r.get('带货视频数')
    return (video_ceiling is not None and is_num(units) and 0 <= units < sales_floor
            and is_num(videos) and 0 <= videos < video_ceiling)


def gate_peijian(r, K, words=(), video_ceiling=None):
    t = str(r.get('标题', '')).lower()
    if words and not any(w.lower() in t for w in words):
        return '标题里没提到这个大单品'
    if r.get('全托管'):
        return '全托管店(平台自己定价,跟不了价)'
    if num(r.get('近28天销量')) < K['近28天销量至少']:
        if can_screen_for_content(r, K['近28天销量至少'], video_ceiling):
            return None
        return '近 28 天不到 %d 件,未达到内容候选条件' % K['近28天销量至少']
    if r['近7天占比'] < K['近7天占近28天至少']:
        return '最近 7 天在掉'
    return None


def screen(method, rows, K, words=()):
    """返回 (留下的候选, 漏斗)。纯函数,考卷直接测它。"""
    k = K[method]
    is_accessory = method == '大单品配件'
    tk = content_config() if is_accessory else None
    video_ceiling = tk['内容供给']['没人拍_同形态带货视频合计少于'] if tk else None
    out, content, why = [], [], {}
    for r in rows:
        r = derive(dict(r))
        w = gate_peijian(r, k, words, video_ceiling) if is_accessory else gate_chao(r, k)
        if w:
            why[w] = why.get(w, 0) + 1
        elif is_accessory and r['近28天销量'] < k['近28天销量至少']:
            r['内容小测候选'] = True
            content.append(r)
        else:
            out.append(r)
    key = (lambda r: -(r['每条视频带几件'] or 0)) if method == '抄竞品' else (lambda r: -num(r['近28天销量']))
    out.sort(key=lambda r: (key(r), r['product_id']))
    funnel = {'看了': len(rows), '过数': len(out), '刷掉': why}
    cap = k['给AI标注的条数']
    out = out[:cap]
    if content:
        content.sort(key=lambda r: (r['带货视频数'], key(r), r['product_id']))
        funnel['内容初筛'] = len(content)
        out.extend(content[:cap])
    for i, r in enumerate(out, 1):
        r['id'] = 'p%d' % i
    funnel['给AI标注'] = len(out)
    return out, funnel


def start(method, name, rows, src, case, words=()):
    K = load(os.path.join(HERE, '口径.json'))
    cands, fn = screen(method, rows, K, words)
    folder = os.path.join(OUT, safe(case or '%s_%s' % (method, name)))
    if not cands:
        print('看了 %d 个,一个都没过数。换一个%s再试。' % (len(rows), '类目' if method == '抄竞品' else '大单品'))
        for w, n in sorted(fn['刷掉'].items(), key=lambda x: -x[1]):
            print('  刷掉 %d 个:%s' % (n, w))
        sys.exit(2)
    dump(os.path.join(folder, '候选.json'), {'方法': method, '名字': name, '来源': src, '漏斗': fn, '候选': cands})
    old = os.path.join(folder, '标注.json')
    if os.path.exists(old):
        os.replace(old, os.path.join(folder, '标注_旧.json'))
        print('原来的标注改名成 标注_旧.json 了:候选重新编过号,要重新打标签。')
    print('%s · %s(%s)' % (method, name, src))
    show_funnel(fn)
    for w, n in sorted(fn['刷掉'].items(), key=lambda x: -x[1]):
        print('  刷掉 %d 个:%s' % (n, w))
    print('候选:%s' % os.path.join(folder, '候选.json'))
    print('下一步:照 %s/SKILL.md 给每条打标签,写进 %s' % (method, os.path.join(folder, '标注.json')))


def show_funnel(fn):
    if fn.get('内容初筛'):
        print('看了 %d 个 → 成交筛选 %d 个、内容初筛 %d 个 → 取 %d 个给 AI 看'
              % (fn['看了'], fn['过数'], fn['内容初筛'], fn['给AI标注']))
    else:
        print('看了 %d 个 → 过数 %d 个 → 取前 %d 个给 AI 看' % (fn['看了'], fn['过数'], fn['给AI标注']))


def packs(prefix):
    if not os.path.isdir(PACK):
        return {}
    return {f[len(prefix):-5]: os.path.join(PACK, f) for f in sorted(os.listdir(PACK)) if f.startswith(prefix) and f.endswith('.json')}


def pick(prefix, name):
    for k, v in packs(prefix).items():
        if k.lower().replace(' ', '') == name.lower().replace(' ', ''):
            return load(v)
    return None


def cmd_list(a):
    print('Python %s 能用' % sys.version.split()[0])
    print('fastmoss:%s' % ('本机装了(加 --online 才会查)' if shutil.which('fastmoss') else '没装,用离线包就行'))
    print('抄竞品,离线能查的类目:' + '、'.join('%s(%d 个)' % (k, len(load(v)['商品'])) for k, v in packs('类目_').items() if load(v)['商品']))
    print('抄竞品,加 --online 能查的类目:' + '、'.join(packs('类目_')))
    print('大单品配件,离线能查的大单品:' + '、'.join('%s(%d 个)' % (k, len(load(v)['商品'])) for k, v in packs('大单品_').items()))


def cmd_chao(a):
    d = pick('类目_', a.cat)
    if a.online:
        if not d or not d.get('类目编号'):
            print('在线模式只支持这些类目:' + '、'.join(packs('类目_')))
            sys.exit(2)
        k = load(os.path.join(HERE, '口径.json'))['抄竞品']
        args = {'filter': {'region': 'US', 'is_cross_border': True, 'is_fully_managed': False, 'listing_status': 'on_sale',
                           'category_path': d['类目编号'],
                           'floor_price_range': {'min': k['均价_美元'][0], 'max': k['均价_美元'][1]},
                           'day28_units_sold_range': {'min': k['近28天销量'][0], 'max': k['近28天销量'][1]}},
                'orderby': [{'field': 'day7_units_sold', 'order': 'desc'}]}
        rows, src = fetch_pages(args, a.pages), 'FastMoss 在线 %s' % date.today()
    elif d and d['商品']:
        rows, src = d['商品'], d['来源']
    else:
        print('离线数据包里没有「%s」。离线能查:%s。其他类目加 --online。' % (a.cat, '、'.join(k for k, v in packs('类目_').items() if load(v)['商品'])))
        sys.exit(2)
    start('抄竞品', a.cat, rows, src, a.case)


def cmd_peijian(a):
    if a.online:
        rows = {}
        floor = load(os.path.join(HERE, '口径.json'))['大单品配件']['近28天销量至少']
        for sales_range in ({'min': floor}, {'max': floor - 1}):
            for kw in (a.host, 'for ' + a.host):
                args = {'keywords': kw, 'filter': {'region': 'US', 'day28_units_sold_range': sales_range},
                        'orderby': [{'field': 'day28_units_sold', 'order': 'desc'}]}
                for r in fetch_pages(args, a.pages, required='min' in sales_range):
                    rows.setdefault(r['product_id'], r)
        rows, src, words = list(rows.values()), 'FastMoss 在线 %s' % date.today(), [a.host]
    else:
        d = pick('大单品_', a.host)
        if not d:
            print('离线数据包里没有「%s」。能查的大单品:%s' % (a.host, '、'.join(packs('大单品_'))))
            sys.exit(2)
        rows, src, words = d['商品'], d['来源'], d['标题要提到']
    start('大单品配件', a.host, rows, src, a.case, words)


# ---------- 第二道:按标签下结论 ----------

def check_marks(method, cands, marks):
    bad = []
    for c in cands:
        m = marks.get(c['id']) if isinstance(marks, dict) else None
        if not isinstance(m, dict):
            bad.append('%s 没打标签' % c['id'])
            continue
        if method == '大单品配件' and m.get('类') in ('大单品本体', '无关'):
            continue
        for k, opts in TAGS[method].items():
            if m.get(k) not in opts:
                bad.append('%s 的「%s」要从这几个里选:%s' % (c['id'], k, ' / '.join(opts)))
        if method == '大单品配件' and m.get('配件类型') not in KINDS:
            bad.append('%s 的「配件类型」要从这几个里选:%s' % (c['id'], ' / '.join(KINDS)))
    return bad


def judge(method, c, m, K):
    """一条候选 → (结论, 理由列表)。"""
    no, ask = [], []
    if method == '抄竞品':
        if m['类'] == '品牌款':
            no.append('品牌自己的货,跟不了')
        if m['类'] == '侵权风险':
            no.append('图案或外形有侵权风险')
        if m['类'] == '安全合规':
            no.append('有安全或合规问题,这种钱不赚')
        if m['季节'] == '季节品':
            no.append('季节品,等货到了季节过了')
        if m['类'] == '看不懂':
            ask.append('看不懂卖的是什么,点开链接看')
        if m['带电'] == '是':
            ask.append('带电,先问认证和运输')
        if m['好拍'] != '是':
            ask.append('没看出视频里能演什么' if m['好拍'] == '看不出' else '不好拍,只能靠商品卡卖')
    else:
        if m['类'] == '大单品本体':
            return '不跟', ['这是大单品本身,不是配件']
        if m['类'] == '无关':
            return '不跟', ['不是这个大单品的配件']
        if m['卖家'] == '品牌官方':
            no.append('品牌官方自己卖的')
        if m['风险'] == '侵权':
            no.append('用了别人的商标图案或外形')
        if m['风险'] == '安全合规':
            no.append('有安全或合规问题,这种钱不赚')
        if m['卖家'] == '看不出':
            ask.append('看不出是不是品牌官方卖的,查店铺')
        if m['型号'] == '没写清':
            ask.append('适配型号没写清,先查兼容表')
        if m['带电'] == '是':
            ask.append('带电,先问认证和运输')
        if num(c['均价']) < K[method]['均价至少_美元']:
            ask.append('均价低于 %d 美元,履约费占比高,看能不能做组合装' % K[method]['均价至少_美元'])
    if no:
        return '不跟', no + ask
    if method == '大单品配件' and c.get('内容小测候选'):
        if m['卖家'] == '第三方':
            return CONTENT_CANDIDATE, ['本款成交低、带货视频少,先查同形态视频和邻近需求'] + ask
        return '待核', ask
    if ask:
        return '待核', ask
    return '能跟', ['过数、标签都没问题,下一步去 1688 找货算账']


def decide(data, marks, K):
    method = data['方法']
    rows = []
    for c in data['候选']:
        m = marks[c['id']]
        v, why = judge(method, c, m, K)
        rows.append(dict(c, 结论=v, 理由=';'.join(why), 标签=m, 选出方法=method))
    rows.sort(key=lambda r: VERDICTS.index(r['结论']))
    return rows


def accessory_summary(rows, k):
    third_party = {r['product_id']: r for r in rows
                   if r['标签'].get('类') == '配件' and r['标签'].get('卖家') == '第三方'}
    sold = sum(num(r['近28天销量']) > 0 for r in third_party.values())
    floor = k['近28天销量至少']
    passed_floor = sum(num(r['近28天销量']) >= floor for r in third_party.values())
    worth = sum(r['结论'] == '能跟' for r in third_party.values())
    content = sum(r['结论'] == CONTENT_CANDIDATE for r in third_party.values())
    least = k['第三方配件至少几个才值得做']
    return ('本次已标注第三方配件：有成交 %d 个（近 28 天至少 %d 件的有 %d 个）｜值得跟 %d 个｜内容小测候选 %d 个。'
            '原成交线要求至少 %d 个达标，本次%s。'
            % (sold, floor, passed_floor, worth, content, least, '已达到' if passed_floor >= least else '未达到'))


def content_handoff():
    tk = content_config()
    if tk is None:
        return ['找不到 亚马逊品转TK 的口径。把两个技能放回同一个套件，再生成小测计划。']
    spec = importlib.util.spec_from_file_location('zhuantk', os.path.join(CONTENT_DIR, 'zhuantk.py'))
    tk_skill = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(tk_skill)
    videos = tk['内容供给']['没人拍_同形态带货视频合计少于']
    units = tk['站点']['US']['单款28天销量至少']
    return [
        '候选待核。先查同形态带货视频合计是否少于 %d 条，并找同需求、不同形态的邻近商品，佐证其近 28 天销量至少 %d 件。' % (videos, units),
        '人答可拍三问：' + ' / '.join(tk_skill.SANWEN) + '。补齐实物适配、样品和核价后再决定开测。',
        *tk_skill.small_test_steps(tk),
    ]


CSV_COLS = ['id', '结论', '理由', '选出方法', '标题', '均价', '近28天销量', '近7天销量', '带货视频数', '带货达人数',
            '每条视频带几件', '上架日期', '店铺', '类目', '链接']


def img_src(r):
    p = os.path.join(PACK, '图', r['product_id'] + '.jpg')
    if os.path.exists(p):
        with open(p, 'rb') as f:
            return 'data:image/jpeg;base64,' + base64.b64encode(f.read()).decode()
    return r.get('图') if str(r.get('图', '')).startswith('https://') else ''


def report(data, rows):
    e = lambda x: html.escape(str(x if x is not None else '—'), quote=True)
    cnt = {v: sum(r['结论'] == v for r in rows) for v in VERDICTS}
    fn = data['漏斗']
    extra = []
    if data['方法'] == '大单品配件':
        k = load(os.path.join(HERE, '口径.json'))['大单品配件']
        extra.append('<p>%s</p>' % e(accessory_summary(rows, k)))
        if cnt[CONTENT_CANDIDATE]:
            extra.append('<h2>内容小测</h2><ul>%s</ul>' % ''.join('<li>%s</li>' % e(x) for x in content_handoff()))
    body = []
    for r in rows:
        m = r['标签']
        note = m.get('能演的动作') or m.get('配件类型') or ''
        src = img_src(r)
        link = r['链接'] if str(r.get('链接', '')).startswith('https://') else ''
        body.append(
            '<tr class="%s"><td>%s</td><td><b class="v">%s</b><br><small>%s</small></td><td>%s<br><small>%s</small>%s</td>'
            '<td class="n">$%s</td><td class="n">%s</td><td class="n">%s / %s</td><td class="n">%s</td><td>%s</td></tr>' % (
                {'能跟': 'ok', CONTENT_CANDIDATE: 'ask', '待核': 'ask', '不跟': 'no'}[r['结论']],
                '<img src="%s" alt="">' % e(src) if src else '没有图', e(r['结论']), e(r['理由']),
                e(r['标题'][:110]), e(r['店铺']), ' · <a href="%s" target="_blank" rel="noopener">看竞品</a>' % e(link) if link else '',
                e(r['均价']), e(r['近28天销量']), e(r['带货视频数']), e(r['带货达人数']), e(r['每条视频带几件']), e(note)))
    return ('<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            '<title>%s · %s</title><style>body{font:15px/1.6 -apple-system,"PingFang SC","Microsoft YaHei",sans-serif;margin:0;background:#f6f4ef;color:#22201a}'
            'main{max-width:1180px;margin:auto;padding:28px 20px 60px}h1{font-size:26px;margin:0 0 6px}p{margin:6px 0;color:#5d574a}'
            '.w{overflow-x:auto;background:#fff;border:1px solid #e2ddd0;border-radius:8px;margin-top:18px}table{border-collapse:collapse;width:100%%;min-width:980px}'
            'th,td{padding:10px 12px;text-align:left;vertical-align:top;border-top:1px solid #eee9dd}th{border:0;background:#faf8f3;font-size:13px;color:#5d574a;white-space:nowrap}'
            '.n{white-space:nowrap;font-variant-numeric:tabular-nums}img{width:84px;height:84px;object-fit:cover;border-radius:6px;display:block}small{color:#6d6759}'
            '.ok .v{color:#17683c}.ask .v{color:#8a5a00}.no .v{color:#8b8577}.no img{opacity:.45}a{color:#17683c}</style><main>'
            '<h1>%s · %s</h1><p>看了 %s 个,过数 %s 个,AI 看了 %s 个:<b>能跟 %d</b>、待核 %d、不跟 %d。</p><p>数据:%s。「能跟」只代表值得去找货算账,不代表能赚钱。</p>%s'
            '<div class="w"><table><tr><th>图</th><th>结论</th><th>竞品</th><th>均价</th><th>28 天件数</th><th>视频 / 达人</th><th>每条视频带几件</th><th>%s</th></tr>%s</table></div></main></html>') % (
        e(data['方法']), e(data['名字']), e(data['方法']), e(data['名字']), fn['看了'], fn['过数'], fn['给AI标注'],
        cnt['能跟'], cnt['待核'], cnt['不跟'], e(data['来源']), ''.join(extra), '视频里演什么' if data['方法'] == '抄竞品' else '配件类型', ''.join(body))


def find_case(p):
    for x in (p, os.path.join(HERE, p), os.path.join(OUT, p)):
        if os.path.isfile(os.path.join(x, '候选.json')):
            return x
    print('没找到 %s 里的 候选.json。先运行 chao 或 peijian。' % p)
    sys.exit(2)


def cmd_decide(a):
    folder = find_case(a.folder)
    data = load(os.path.join(folder, '候选.json'))
    marks = load(os.path.join(folder, '标注.json'))
    if marks is None:
        print('还没有 标注.json。照 SKILL.md 给每条候选打完标签再运行。')
        sys.exit(2)
    bad = check_marks(data['方法'], data['候选'], marks)
    if bad:
        print('标签没打完,不出结论。要改的:')
        for b in bad[:30]:
            print('  ' + b)
        sys.exit(2)
    K = load(os.path.join(HERE, '口径.json'))
    rows = decide(data, marks, K)
    with open(os.path.join(folder, '选品表.csv'), 'w', encoding='utf-8-sig', newline='') as f:
        w = csv.DictWriter(f, fieldnames=CSV_COLS, extrasaction='ignore')
        w.writeheader()
        w.writerows(rows)
    with open(os.path.join(folder, '选品报告.html'), 'w', encoding='utf-8') as f:
        f.write(report(data, rows))
    fn = data['漏斗']
    print('%s · %s' % (data['方法'], data['名字']))
    show_funnel(fn)
    verdicts = VERDICTS if data['方法'] == '大单品配件' else ('能跟', '待核', '不跟')
    for v in verdicts:
        g = [r for r in rows if r['结论'] == v]
        print('%s %d 个' % (v, len(g)))
        for r in g:
            print('  %s  $%s  28天 %s 件  %s\n      %s' % (r['id'], r['均价'], r['近28天销量'], r['标题'][:60], r['理由']))
    if data['方法'] == '大单品配件':
        print(accessory_summary(rows, K['大单品配件']))
        if any(r['结论'] == CONTENT_CANDIDATE for r in rows):
            for item in content_handoff():
                print('  ' + item)
    print('报告(双击打开):%s' % os.path.abspath(os.path.join(folder, '选品报告.html')))


# ---------- 算账 ----------

def suan(card, K):
    """缺一格就不算。返回 dict。"""
    k = K['算账']
    miss = [x for x in k['必填'] if not is_num(card.get(x))]
    if miss:
        return {'结论': '停', '缺': miss}
    wrong = [x for x in ('售价_美元', '采购价_人民币', '带包装重量_公斤', '汇率') if card[x] <= 0]
    if wrong:
        return {'结论': '停', '缺': [x + '(不能是 0 或负数)' for x in wrong]}
    wrong = [x for x in ('平台佣金率', '退货货损率', '流量成本占售价') if not 0 <= card[x] < 1]
    if wrong:
        return {'结论': '停', '缺': [x + '(要写成小数,6% 写 0.06)' for x in wrong]}
    P = card['售价_美元']
    cost = {
        '采购': card['采购价_人民币'] * k['采购附加系数'] / card['汇率'],
        '头程': card['带包装重量_公斤'] * card['头程_人民币每公斤'] / card['汇率'],
        '履约': card['履约费_美元每件'],
        '平台佣金': P * card['平台佣金率'],
        '退货货损': P * card['退货货损率'],
        '流量': P * card['流量成本占售价'],
    }
    net = P - sum(cost.values())
    rate = net / P
    v = '合格' if rate >= k['合格_净利至少'] - 1e-9 else '待选' if rate >= k['待选_净利至少'] - 1e-9 else '淘汰'
    fixed = sum(v2 for n, v2 in cost.items() if n != '采购')
    cap = (P * (1 - k['合格_净利至少']) - fixed) * card['汇率'] / k['采购附加系数']
    return {'结论': v, '每单剩_美元': round(net, 2), '净利率': round(rate, 4), '明细_美元': {n: round(x, 2) for n, x in cost.items()},
            '最高进价_人民币': round(cap, 1)}


def cmd_suan(a):
    path = a.card if os.path.exists(a.card) else os.path.join(HERE, a.card)
    card = load(path)
    if card is None:
        print('没找到 %s' % a.card)
        sys.exit(2)
    r = suan(card, load(os.path.join(HERE, '口径.json')))
    if r['结论'] == '停':
        print('还缺这几格,不能算(不许当 0,也不许估):')
        for x in r['缺']:
            print('  ' + x)
        sys.exit(2)
    print('%s:%s' % (card.get('品名', '这个品'), r['结论']))
    print('卖 %.2f 美元,一单剩 %.2f 美元,净利 %.1f%%' % (card['售价_美元'], r['每单剩_美元'], r['净利率'] * 100))
    for n, x in r['明细_美元'].items():
        print('  %s %.2f 美元(占 %.0f%%)' % (n, x, x / card['售价_美元'] * 100))
    if r['最高进价_人民币'] > 0:
        print('想留住 15%% 净利,进价最高 %.1f 元' % r['最高进价_人民币'])
    else:
        print('就算货白送,也留不住 15% 净利。先看售价和履约费。')


def main(argv=None):
    ap = argparse.ArgumentParser()
    sp = ap.add_subparsers(dest='cmd')
    sp.add_parser('list').set_defaults(f=cmd_list)
    for name, key, fn in (('chao', '--cat', cmd_chao), ('peijian', '--host', cmd_peijian)):
        q = sp.add_parser(name)
        q.add_argument(key, required=True)
        q.add_argument('--case')
        q.add_argument('--online', action='store_true')
        q.add_argument('--pages', type=int, default=3, choices=range(1, 7))
        q.set_defaults(f=fn)
    q = sp.add_parser('decide')
    q.add_argument('folder')
    q.set_defaults(f=cmd_decide)
    q = sp.add_parser('suan')
    q.add_argument('card')
    q.set_defaults(f=cmd_suan)
    a = ap.parse_args(argv)
    if not a.cmd:
        ap.print_help()
        sys.exit(2)
    a.f(a)


if __name__ == '__main__':
    main()
