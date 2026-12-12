# -*- coding: utf-8 -*-
"""亚马逊品转 TK 验证 (Windows / Mac,Codex 或 WorkBuddy)

回答一个问题:一个亚马逊上已经卖得动的品,搬到 TikTok Shop 值不值得小量试。

分工:AI 只记事实、给候选打标签;结论和算钱由本脚本按「口径.json」做;最后拍板是人。

两种取数模式(自动选):
  在线:本机装了 fastmoss 且已登录 → 真查,每次 1 点,结果同时存进「离线数据包」
  离线:没有 fastmoss,或加了 --offline → 只读「离线数据包」里预先查好的词

用法(在本文件夹里):
  python zhuantk.py list
  python zhuantk.py search --case 地垫 --kw "bath mat" [--region US] [--offline]
  python zhuantk.py decide 结果/地垫
只用 Python 3.8+ 标准库。
"""
import argparse
import csv
import json
import os
import re
import shutil
import statistics
import subprocess
import sys
import tempfile
from datetime import date, datetime

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding='utf-8', errors='replace')
    except Exception:
        pass

HERE = os.path.dirname(os.path.abspath(__file__))
PACK = os.path.join(HERE, '离线数据包')
OUT = os.path.join(HERE, '结果')
LABELS = ('同形态', '邻近', '无关')
SANWEN = ('前3秒能用样品演清效果', '能写出5种拍法', '视频演的和挂车SKU是同一件')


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
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)


def slug(kw):
    return re.sub(r'[^0-9A-Za-z一-鿿]+', '_', kw.strip().lower()).strip('_')


def pack_file(kw, region):
    return os.path.join(PACK, 'kw_%s_%s.json' % (slug(kw), region))


# ---------- 取数 ----------

def fetch_online(kw, region):
    exe = shutil.which('fastmoss')
    if not exe:
        return None, '本机没有 fastmoss 命令'
    args = {'filter': {'keywords': kw, 'region': region},
            'orderby': [{'field': 'day28_units_sold', 'order': 'desc'}], 'pagesize': 10}
    fd, tmp = tempfile.mkstemp(suffix='.json')
    with os.fdopen(fd, 'w', encoding='utf-8') as f:
        json.dump(args, f)
    try:
        r = subprocess.run([exe, 'call', '--tool', 'product_search', '--args-file', tmp],
                           capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=90)
    except Exception as e:
        return None, 'fastmoss 调用失败:%s' % e
    finally:
        os.remove(tmp)
    try:
        d = json.loads(r.stdout)
    except Exception:
        return None, 'fastmoss 没返回数据(可能没登录或点数用完):' + (r.stdout or r.stderr)[:200].strip()
    if not isinstance(d, dict) or 'list' not in d:
        return None, 'fastmoss 返回里没有商品列表:' + json.dumps(d, ensure_ascii=False)[:200]
    return d, None


def flat(item, kw):
    p, s, ds = item.get('product', {}), item.get('sales_summary', {}), item.get('distribution_summary', {})
    cat = (p.get('category') or {}).get('l3') or {}
    return {
        'product_id': str(p.get('product_id', '')), '标题': p.get('title', ''),
        '最低价': p.get('floor_price'), '最高价': p.get('ceiling_price'),
        '近7天销量': s.get('last_7d_units_sold'), '近28天销量': s.get('last_28d_units_sold'),
        '近90天销量': s.get('last_90d_units_sold'), '累计销量': s.get('total_units_sold'),
        '带货达人数': ds.get('linked_creator_count'), '带货视频数': ds.get('linked_video_count'),
        '佣金率%': p.get('commission_rate_percent'), '评分': p.get('product_rating'),
        '上架日期': p.get('launch_date'), '店铺': (item.get('shop') or {}).get('shop_name', ''),
        '站点': p.get('region', ''), '币种': p.get('currency_code', ''), '三级类目': cat.get('name', ''), '链接': p.get('tiktok_product_url', ''), '搜索词': kw,
    }


def cmd_list(_a):
    names = sorted(f for f in os.listdir(PACK) if f.startswith('kw_')) if os.path.isdir(PACK) else []
    print('模式:%s' % ('本机装了 fastmoss。search 后面加 --offline 就只读离线数据包、不花点数;不加才会在线查(每个词 1 点)' if shutil.which('fastmoss') else '离线(只能查下面这些词)'))
    print('离线数据包里的搜索词:')
    for n in names:
        m = re.match(r'kw_(.+)_([A-Z]{2})\.json$', n)
        if m:
            print('  %s  站点 %s' % (m.group(1).replace('_', ' '), m.group(2)))


def cmd_search(a):
    case = os.path.join(OUT, a.case)
    src, data = '离线数据包', None
    if not a.offline:
        data, err = fetch_online(a.kw, a.region)
        if data is not None:
            src = 'FastMoss 在线(1 点)'
            dump(pack_file(a.kw, a.region), data)
        else:
            print('在线没取到:%s → 改读离线数据包' % err)
    if data is None:
        data = load(pack_file(a.kw, a.region))
    if data is None:
        print('离线数据包里没有「%s」(%s)。运行 python zhuantk.py list 看能查哪些词。' % (a.kw, a.region))
        sys.exit(2)
    if not data.get('list'):
        print('「%s」在 %s 站一条商品都没搜到。两种可能:这个站 TikTok Shop 还没开(没开的站这个流程验不了);或者搜索词不对(非英语站要用当地语言的词)。' % (a.kw, a.region))
        sys.exit(2)
    cand_path = os.path.join(case, 'tk_候选.json')
    cands = load(cand_path, [])
    seen = {c['product_id'] for c in cands}
    added = 0
    for it in data.get('list', []):
        row = flat(it, a.kw)
        if row['product_id'] and row['product_id'] not in seen:
            row['id'] = 'c%d' % (len(cands) + 1)
            cands.append(row)
            seen.add(row['product_id'])
            added += 1
    dump(cand_path, cands)
    log = load(os.path.join(case, '搜索记录.json'), [])
    log.append({'时间': datetime.now().strftime('%Y-%m-%d %H:%M'), '搜索词': a.kw, '站点': a.region,
                '来源': src, '返回条数': len(data.get('list', [])), '新增条数': added})
    dump(os.path.join(case, '搜索记录.json'), log)
    write_csv(os.path.join(case, 'tk_候选.csv'), cands)
    print('搜索词「%s」(%s),来源:%s,返回 %d 条,新增 %d 条,候选共 %d 条' % (a.kw, a.region, src, len(data.get('list', [])), added, len(cands)))
    print('结果文件夹:%s' % case)
    print('下一步:按 标注规则.md 给每条候选打标签,写进 %s' % os.path.join(case, '标注.json'))


def write_csv(path, rows):
    if not rows:
        return
    cols = ['id'] + [k for k in rows[0] if k != 'id']
    extra = [k for r in rows for k in r if k not in cols]
    cols += list(dict.fromkeys(extra))
    with open(path, 'w', encoding='utf-8-sig', newline='') as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        w.writerows(rows)


# ---------- 下结论 ----------

def num(x):
    return x if isinstance(x, (int, float)) and not isinstance(x, bool) else 0


def judge(card, cands, marks, searches, K, today=None):
    """纯函数:输入事实,输出结论。考卷直接测它。"""
    today = today or date.today()
    R = {'缺': [], '提醒': [], '依据': []}

    # 0 标注齐不齐
    missing = [c['id'] for c in cands if marks.get(c['id'], {}).get('类') not in LABELS]
    if missing:
        R['结论'], R['路线'] = '停', '—'
        R['缺'].append('这些候选还没打标签(同形态/邻近/无关):' + '、'.join(missing))
        return R
    for c in cands:
        c['类'] = marks[c['id']]['类']
        c['理由'] = marks[c['id']].get('理由', '')
    same = [c for c in cands if c['类'] == '同形态']
    adj = [c for c in cands if c['类'] == '邻近']
    junk = [c for c in cands if c['类'] == '无关']

    # 0.5 站点
    site = card.get('站点') or 'US'
    sites = K.get('站点') or {}
    tk_sites = {c.get('站点') or 'US' for c in cands}
    tk_cur = {c.get('币种') or 'USD' for c in cands}
    alias = {'UK': 'GB'}
    if {alias.get(x, x) for x in tk_sites} != {alias.get(site, site)}:
        R['缺'].append('商品卡写的站点是 %s,搜回来的候选是 %s 站的:亚马逊和 TikTok 必须是同一个国家,重搜或改商品卡' % (site, '、'.join(sorted(tk_sites))))
    if not (sites.get(alias.get(site, site)) or {}).get('已校准'):
        R['缺'].append('口径.json 里的门槛是按美区销量定的,%s 站还没校准(各站体量差很多),这次只能看数、不能下推进结论。要用就在 口径.json「站点」里给这个站定门槛' % site)
    line_site = (sites.get(alias.get(site, site)) or {}).get('单款28天销量至少')

    # 1 亚马逊侧
    az = card.get('亚马逊') or {}
    kz = K['亚马逊已验证']
    sales = az.get('月销')
    if not isinstance(sales, (int, float)):
        R['缺'].append('商品卡里没有亚马逊月销(填数字,并写来源)')
        az_ok = None
    else:
        az_ok = sales >= kz['同款月销至少']
        R['依据'].append('亚马逊月销 %s 件(门槛 %s),来源:%s' % (sales, kz['同款月销至少'], az.get('来源', '未写')))
        ly = az.get('去年同月月销')
        if isinstance(ly, (int, float)) and ly > 0:
            if sales < ly * kz['衰退线_当前月销低于去年同月的比例']:
                R['提醒'].append('亚马逊侧在衰退:当前月销 %s,去年同月 %s。先弄清为什么掉,再决定要不要转。' % (sales, ly))
        else:
            R['提醒'].append('没有去年同月销量,亚马逊侧是涨是跌没验证(季节品尤其要补)。')

    # 2 取数质量
    kq = K['取数质量']
    n_kw = len({s['搜索词'] for s in searches})
    valid = len(same) + len(adj)
    noisy = bool(cands) and len(junk) / len(cands) > kq['噪音大_无关占比超过']
    data_ok = n_kw >= kq['最少搜索词数'] and valid >= kq['有效候选至少']
    R['依据'].append('TK 取数:搜了 %d 个词,候选 %d 条,其中同形态 %d、邻近 %d、无关 %d' % (n_kw, len(cands), len(same), len(adj), len(junk)))
    if n_kw < kq['最少搜索词数']:
        R['缺'].append('只搜了 %d 个词,至少换一个词再搜一次(门槛 %d 个)' % (n_kw, kq['最少搜索词数']))
    if valid < kq['有效候选至少']:
        R['缺'].append('有效候选(同形态+邻近)只有 %d 条,不到 %d 条。空白结论要靠「搜对了词」才成立' % (valid, kq['有效候选至少']))
    if noisy:
        R['提醒'].append('搜索词太松:无关候选占 %d%%。下面的数只算了同形态和邻近,没算无关的。' % round(100 * len(junk) / len(cands)))

    # 3 TK 状态
    kt, kc = K['TK持续出单'], K['内容供给']
    line = line_site or kt['单款28天销量至少']
    act = [c for c in same if num(c['近28天销量']) >= line]
    act_adj = [c for c in adj if num(c['近28天销量']) >= line]
    vids = sum(num(c['带货视频数']) for c in same)
    S = {'同形态款数': len(same), '同形态持续出单款数': len(act), '同形态28天销量合计': sum(num(c['近28天销量']) for c in same),
         '同形态带货视频合计': vids, '同形态带货达人合计': sum(num(c['带货达人数']) for c in same),
         '邻近持续出单款数': len(act_adj), '邻近28天销量合计': sum(num(c['近28天销量']) for c in adj)}
    if len(act) >= kt['已起量需要几款']:
        state = '已起量'
    elif vids >= kc['有人拍_同形态带货视频合计至少'] and not act:
        state = '拍了没卖动'
    elif vids < kc['没人拍_同形态带货视频合计少于']:
        state = '没人拍'
    else:
        state = '起步中'
    recent = card.get('同形态近90天带货视频数')
    if state == '拍了没卖动' and isinstance(recent, (int, float)) and not isinstance(recent, bool) \
            and recent < kc['没人拍_同形态带货视频合计少于']:
        state = '没人拍'
        R['提醒'].append('同形态累计有 %d 条带货视频,但近 90 天只有 %d 条:是以前有人拍过、现在没人拍了。按「没人拍」处理,小测前先看看当时为什么停。' % (vids, recent))
    R['TK状态'], R['统计'] = state, S
    R['依据'].append('TK 同形态 %d 款,其中 %d 款近 28 天销量达到 %d 件;带货视频合计 %d 条;邻近形态 %d 款持续出单 → 状态:%s'
                   % (len(same), len(act), line, vids, len(act_adj), state))

    # 4 热度、货架口径、价格带(只做提醒)
    kh, kg = K['热度'], K['货架口径']
    if same:
        top = max(same, key=lambda c: num(c['近28天销量']))
        d28, d7 = num(top['近28天销量']) / 28.0, num(top['近7天销量']) / 7.0
        if d28 > 0:
            ratio = d7 / d28
            tag = '降温' if ratio < kh['降温_近7天日均低于28天日均的比例'] else ('升温' if ratio > kh['升温_近7天日均高于28天日均的比例'] else '平稳')
            R['依据'].append('同形态销量第一(%s):近 7 天日均是 28 天日均的 %.0f%% → %s' % (top['id'], ratio * 100, tag))
            if tag == '降温':
                R['提醒'].append('头部款在降温,先查是大促回落还是需求在退。')
        crowded = [c['id'] for c in act if num(c['带货达人数']) > kg['带货达人不超过']]
        if act and len(crowded) == len(act):
            R['提醒'].append('在卖的同形态款带货达人都超过 %d 个,达人这条路已经很挤。' % kg['带货达人不超过'])
    ref = same or adj
    prices = [c['最低价'] for c in ref if isinstance(c.get('最低价'), (int, float)) and c['最低价'] > 0]
    az_price = az.get('售价')
    az_cur = az.get('币种') or 'USD'
    if prices and isinstance(az_price, (int, float)) and tk_cur != {az_cur}:
        R['提醒'].append('亚马逊售价是 %s,TK 候选是 %s,币种不同,没有比价。' % (az_cur, '、'.join(sorted(tk_cur))))
    elif prices and isinstance(az_price, (int, float)):
        med = statistics.median(prices)
        S['TK参考价中位'] = round(med, 2)
        R['依据'].append('价格:亚马逊 $%s,TK %s最低价中位 $%.2f' % (az_price, '同形态' if same else '邻近形态', med))
        if az_price > med * K['价格带']['亚马逊价高于TK中位价的倍数报警']:
            R['提醒'].append('亚马逊售价比 TK 参考价高出 %.1f 倍以上:照亚马逊的规格和定价搬过去卖不动,要先定 TK 版的规格和价。' % K['价格带']['亚马逊价高于TK中位价的倍数报警'])

    # 5 能不能拍(人答)
    sw = card.get('三问') or {}
    no = [q for q in SANWEN if sw.get(q) == '否']
    blank = [q for q in SANWEN if sw.get(q) not in ('是', '否')]
    if blank:
        R['缺'].append('可拍三问还没答(只能人答,填 是/否):' + '、'.join(blank))

    # 6 算账
    money = calc_money(card.get('核价') or {}, K)
    R['核价'] = money
    if money['缺']:
        R['缺'].append('核价缺这几格,不能算(不许当 0):' + '、'.join(money['缺']))

    # 7 结论
    if az_ok is False:
        R['结论'], R['路线'] = '放弃', '—'
        R['一句话'] = '亚马逊侧月销没到门槛,「亚马逊已验证」这个前提不成立,不是转 TK 的候选。'
        return R
    if no:
        R['结论'], R['路线'] = '放弃', '—'
        R['一句话'] = '拍不出来:' + '、'.join(no) + ' 答了「否」。TikTok 上拍不出来的货不做。'
        return R
    route = {'已起量': '跟进改良', '起步中': '抢位', '没人拍': '内容先手', '拍了没卖动': '先查原因'}[state]
    R['路线'] = route
    why = card.get('没卖动原因_人判', '未看')
    if state == '拍了没卖动':
        if why == '需求弱':
            R['结论'] = '放弃'
            R['一句话'] = '已经有人拍过 %d 条视频,没有一款卖起来,人看过后判断是需求弱。这是真的阴性证据。' % vids
            return R
        if why in ('内容差', '价格高', '货不对'):
            R['提醒'].append('人看过没卖动的视频,判断原因是「%s」:这是你能改的地方,小测就改这一处。' % why)
        else:
            R['缺'].append('同形态累计有 %d 条带货视频却没有一款在持续出单(视频数是累计的,可能是很久以前拍的):先查这些视频(FastMoss product_video_list,time_range_days 填 90,1 点),把近 90 天的条数填进商品卡「同形态近90天带货视频数」;近 90 天确实有人在拍,就看完视频在「没卖动原因_人判」填 内容差/价格高/货不对/需求弱' % vids)
    if state == '没人拍' and not act_adj:
        R['缺'].append('同形态没人拍,邻近形态也没有持续出单的款:这个需求有没有到 TikTok 还不知道。先找一个同需求、不同形态、在 TK 卖得动的款来佐证,找不到就换品')
    if R['缺'] or az_ok is None or not data_ok:
        R['结论'] = '补证'
        R['一句话'] = '证据还不够,先补下面这几样;补证不等于淘汰。'
        return R
    if money['达人单利润'] is not None and money['达人单利润'] <= 0:
        R['结论'] = '补证'
        R['一句话'] = '达人单算下来不赚钱(每单 $%.2f):先谈采购价或换规格,谈不下来就放弃。' % money['达人单利润']
        return R
    R['结论'] = '推进'
    R['一句话'] = {
        '跟进改良': 'TK 上已经有 %d 款同形态在持续出单:需求不用再证明,要回答的是你比它们好在哪(从差评里挑一个能改、能拍的点)。' % len(act),
        '抢位': 'TK 上刚有人开始卖和拍:需求在迁移、位置还没坐满,拼的是谁先把内容拍对。',
        '内容先手': '亚马逊卖得动,TK 上同形态几乎没人拍,而同需求的邻近形态卖得动:机会在「第一个把它拍出来」。同形态还没被任何内容验证过,所以只做小测,不备货。',
        '先查原因': '有人拍过没卖动,但原因是你能改的:小测只改这一处。',
    }[route]
    if money['广告路走不通']:
        R['提醒'].append('广告单保本 ROAS 要 %.2f,高于类目常见的 %.2f:这款只能靠达人和自然流卖,不要投流。' % (money['保本ROAS'], money['类目常见ROAS']))
    return R


def calc_money(m, K):
    out = {'缺': [k for k in K['核价']['必填'] if not isinstance(m.get(k), (int, float)) or isinstance(m.get(k), bool)],
           '自然单利润': None, '达人单利润': None, '保本ROAS': None, '广告单利润': None, '类目常见ROAS': m.get('类目常见ROAS'), '广告路走不通': False}
    for k in ('平台费率', '达人佣金率', '退损率'):
        if k not in out['缺'] and not 0 <= m[k] < 1:
            out['缺'].append('%s(要写成小数,10%% 写 0.1,现在是 %s)' % (k, m[k]))
    for k in ('售价_美元', '汇率', '类目常见ROAS'):
        if k not in out['缺'] and m[k] <= 0:
            out['缺'].append('%s(必须大于 0,现在是 %s)' % (k, m[k]))
    if out['缺']:
        return out
    p = m['售价_美元']
    cost = (m['采购价_人民币'] + m['头程_人民币每件']) / m['汇率'] + m['尾程_美元每件']
    nat = p - cost - p * m['平台费率'] - p * m['退损率']
    out['自然单利润'] = round(nat, 2)
    out['达人单利润'] = round(nat - p * m['达人佣金率'], 2)
    if nat > 0:
        out['保本ROAS'] = round(p / nat, 2)
        out['广告单利润'] = round(nat - p / m['类目常见ROAS'], 2)
        out['广告路走不通'] = out['保本ROAS'] > m['类目常见ROAS']
    else:
        out['广告路走不通'] = True
    return out


def small_test_steps(K):
    t = K['小测']
    return ['首批 %d 件,围绕一个卖点拍 %d 条视频,跑 %d 天。' % (t['首批件数'], t['视频条数'], t['天数']),
          '通过:%d 天内至少 %d 个不同日期出单,合计至少 %d 个支付单。' % (t['天数'], t['通过_不同出单日至少'], t['通过_支付单至少']),
          '商品卡满 %d 次曝光后看点击率:高于 %d%% 继续测;%d%%–%d%% 查首图和到手价;低于 %d%% 先查是不是挂错链接或缺货。'
          % (t['判点击率的最少曝光'], t['点击率_继续测高于'] * 100, t['点击率_先查链接低于'] * 100, t['点击率_继续测高于'] * 100, t['点击率_先查链接低于'] * 100),
          '停:开始前先写下最多亏多少钱,到了就停;或者连续两版视频各满 %d 次曝光、点击率都低于 %d%% 且零订单,也停。两条满足一条就停。'
          % (t['判点击率的最少曝光'], t['点击率_先查链接低于'] * 100)]


def report(card, cands, R, K, searches):
    L = ['# 亚马逊品转 TK 验证:%s(%s)' % (card.get('品名', '未命名'), card.get('站点', 'US')), '',
         '生成 %s ｜ 结论由脚本按 口径.json 得出,AI 没有改动' % datetime.now().strftime('%Y-%m-%d %H:%M'), '',
         '## 结论:%s' % R['结论'] + ('' if R['路线'] in ('—', None) else ' ｜ 路线:%s' % R['路线']), '']
    if R.get('一句话'):
        L += [R['一句话'], '']
    if R['缺']:
        L += ['## 还缺什么(补齐后重新运行)', ''] + ['- ' + x for x in R['缺']] + ['']
    if R['提醒']:
        L += ['## 提醒', ''] + ['- ' + x for x in R['提醒']] + ['']
    if R['依据']:
        L += ['## 依据', ''] + ['- ' + x for x in R['依据']] + ['']
    m = R.get('核价') or {}
    if m and not m.get('缺'):
        L += ['## 三条路径分开算(每单,美元)', '', '| 路径 | 每单利润 |', '|---|---|',
              '| 自然单 | %s |' % m['自然单利润'], '| 达人单 | %s |' % m['达人单利润'],
              '| 广告单(按类目常见 ROAS %s) | %s |' % (m['类目常见ROAS'], m['广告单利润']),
              '', '广告保本 ROAS:%s(%s)。费率是你填的数,以平台官方费率为准。' % (m['保本ROAS'], K['核价']['保本ROAS公式']), '']
    if R['结论'] == '推进':
        L += ['## 小测怎么做(经验参考值,不是平台规则)', ''] + ['- ' + step for step in small_test_steps(K)] + ['']
    L += ['## 这份结论能用到哪一步', '',
          '这是「数据级」证据:能决定下一步查什么、要不要拿样。拿货和上架必须有实测:样品实物、书面报价、带包装称重、你自己店铺的订单。',
          '所有数字都只基于本次搜到的 %d 条候选(%s),不是 TikTok 全站。' % (len(cands), '、'.join('「%s」' % s['搜索词'] for s in searches)), '',
          '## 候选明细', '', '| id | 标签 | 标题 | 最低价 | 近28天销量 | 带货视频 | 带货达人 | 标签理由 |', '|---|---|---|---|---|---|---|---|']
    for c in sorted(cands, key=lambda c: (LABELS.index(c.get('类', '无关')), -num(c['近28天销量']))):
        L.append('| %s | %s | %s | %s | %s | %s | %s | %s |' % (c['id'], c.get('类', ''), c['标题'][:40].replace('|', '/'), c['最低价'], c['近28天销量'], c['带货视频数'], c['带货达人数'], c.get('理由', '').replace('|', '/')))
    return '\n'.join(L) + '\n'


def cmd_decide(a):
    case = a.folder
    K = load(os.path.join(HERE, '口径.json'))
    cands = load(os.path.join(case, 'tk_候选.json'))
    if not cands:
        print('这个文件夹里没有 tk_候选.json,先运行 search。')
        sys.exit(2)
    card = load(os.path.join(case, '商品卡.json'))
    if card is None:
        print('缺 商品卡.json。照 示例/地垫/商品卡.json 的格式写一份放进 %s' % case)
        sys.exit(2)
    marks = load(os.path.join(case, '标注.json'), {})
    searches = load(os.path.join(case, '搜索记录.json'), [])
    R = judge(card, cands, marks, searches, K)
    if R['结论'] == '停':
        print('停:' + ';'.join(R['缺']))
        sys.exit(2)
    md = report(card, cands, R, K, searches)
    with open(os.path.join(case, '结论.md'), 'w', encoding='utf-8-sig') as f:
        f.write(md)
    write_csv(os.path.join(case, 'tk_候选_标注后.csv'), cands)
    print('结论:%s ｜ 路线:%s ｜ TK 状态:%s' % (R['结论'], R['路线'], R.get('TK状态', '—')))
    print(R.get('一句话', ''))
    for x in R['缺']:
        print('  还缺:' + x)
    for x in R['提醒']:
        print('  提醒:' + x)
    print('完整报告:%s' % os.path.join(case, '结论.md'))


def main():
    ap = argparse.ArgumentParser(description='亚马逊品转 TK 验证')
    sub = ap.add_subparsers(dest='cmd')
    sub.add_parser('list').add_argument('--offline', action='store_true')
    s = sub.add_parser('search')
    s.add_argument('--case', required=True, help='这次验证的名字,如 地垫')
    s.add_argument('--kw', required=True, help='英文搜索词')
    s.add_argument('--region', default='US')
    s.add_argument('--offline', action='store_true')
    d = sub.add_parser('decide')
    d.add_argument('folder')
    a = ap.parse_args()
    if a.cmd == 'list':
        cmd_list(a)
    elif a.cmd == 'search':
        cmd_search(a)
    elif a.cmd == 'decide':
        cmd_decide(a)
    else:
        ap.print_help()


if __name__ == '__main__':
    main()
