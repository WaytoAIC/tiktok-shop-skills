# -*- coding: utf-8 -*-
"""1688 查价 (Windows + Codex 桌面版 / WorkBuddy)

和 github.com/WaytoAIC/1688-price-finder 的五步、判定规则、成本档一致,改了三处,让 Windows 上也能直接跑:
  1. 不再调 Node 版 sorftime CLI:直接用 Python 标准库发 HTTP 请求(没有 Node、没有 .cmd 引号问题)
  2. 不再调 `claude -p`:读标题、写搜索词、逐条核货这三步交给你正在用的 Codex/WorkBuddy 来做,
     脚本只负责取数和「按固定规则下结论、算钱」
  3. 全部文件按 UTF-8 读写,CSV 带 BOM(Excel/WPS 直接打开不乱码)

两种数据模式(自动选):
  在线:同目录有 sorftime_key.txt(一行 Account-SK)或设了环境变量 SORFTIME_SK → 真查,每次响应同时存进离线数据包
  离线:没有 key → 只读「离线数据包」。仓里只带一个自编样例,用来试流程

用法(在 1688查价 文件夹里):
  python chajia.py search --kw "浴室 地垫 吸水" [--image <图片URL>] [--name 地垫]
  python chajia.py decide <结果文件夹> [--detail 3] [--qty 100] [--price 19.99] [--fx 7.2]
  python chajia.py offer <1688链接或offerId>
  python chajia.py list            # 看离线数据包里有哪些词可以查
只用 Python 3.8+ 标准库。
"""
import argparse
import base64
import csv
import gzip
import json
import os
import re
import sys
import urllib.error
import urllib.request
import zlib
from datetime import datetime

# Windows 中文系统控制台默认 GBK,打印 ¥ ✓ 等字符会崩;统一改成 UTF-8,改不了就替换掉
for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding='utf-8', errors='replace')
    except Exception:
        pass

HERE = os.path.dirname(os.path.abspath(__file__))
PACK = os.environ.get('CHAJIA_PACK') or os.path.join(HERE, '离线数据包')
RUNS = os.path.join(HERE, '查价结果')
API = 'https://cli.sorftime.com/api/'
QUOTA = {'ProductSearchFromName': 2, 'ProductSearchFromImage': 2, 'ProductRequest': 1, 'ProductVariations': 1}


def rd(path):
    with open(path, encoding='utf-8-sig') as fp:
        return json.load(fp)


def wr(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', encoding='utf-8') as fp:
        json.dump(obj, fp, ensure_ascii=False, indent=1, default=str)


def slug(s):
    return re.sub(r'[^\w一-龥-]+', '_', str(s or '')).strip('_')[:30] or 'x'


# ---------------- 取数:在线 / 离线 ----------------

def key():
    k = os.environ.get('SORFTIME_SK', '').strip()
    p = os.path.join(HERE, 'sorftime_key.txt')
    if not k and os.path.exists(p):
        with open(p, encoding='utf-8-sig') as fp:
            k = fp.read().strip()
    return k


class DataError(RuntimeError):
    pass


def _decode(text):
    """sorftime 返回 base64(gzip/zlib/raw deflate) 或直接 JSON,两种都认。"""
    try:
        raw = base64.b64decode(text, validate=True)
        for f in (gzip.decompress, zlib.decompress, lambda b: zlib.decompress(b, -15)):
            try:
                return json.loads(f(raw).decode('utf-8'))
            except Exception:
                continue
    except Exception:
        pass
    return json.loads(text)


def _live(api, payload):
    req = urllib.request.Request(API + api + '?domain=601', method='POST',
                                 data=json.dumps(payload, ensure_ascii=False).encode('utf-8'),
                                 headers={'Content-Type': 'application/json', 'Authorization': 'BasicAuth ' + key(),
                                          'Browser': 'Cli'})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return _decode(r.read().decode('utf-8'))
    except urllib.error.HTTPError as e:
        raise DataError(f'{api} 网络报错 HTTP {e.code}:{e.read()[:200]!r}')
    except urllib.error.URLError as e:
        raise DataError(f'{api} 连不上 sorftime:{e.reason}。断网就删掉 sorftime_key.txt 走离线数据包')


def fetch(api, payload, pack_file, run_dir, run_file):
    """在线就真查并存进离线包;离线就从包里读。原始响应都在本次结果文件夹里留一份。"""
    pf = os.path.join(PACK, pack_file)
    if key():
        d = _live(api, payload)
        wr(pf, d)
    elif os.path.exists(pf):
        d = rd(pf)
    else:
        raise DataError(f'离线数据包里没有这一项({pack_file})。先跑 `python chajia.py list` 看有哪些可查,'
                        f'没有 key 时只能查离线数据包里有的词和商品。')
    wr(os.path.join(run_dir, run_file), d)
    code = d.get('Code', d.get('code')) if isinstance(d, dict) else None
    if code not in (0, None):
        raise DataError(f"{api} 失败(code={code}):{d.get('Message') or d.get('message')}")
    return d.get('Data') if isinstance(d, dict) else d


def _f(x):
    try:
        return float(str(x).replace('¥', '').strip())
    except (TypeError, ValueError):
        return None


def tier_price(tiers, qty):
    """阶梯价 → 买 qty 件那一档单价(同原版)。"""
    best = None
    for t in tiers or []:
        p = _f(t.get('Price'))
        nums = re.findall(r'\d+', str(t.get('PurchaseQuantity') or ''))
        lo = int(nums[0]) if nums else 1
        if p and p > 0 and lo <= qty and (best is None or lo > best[0]):
            best = (lo, p)
    if best:
        return best[1]
    ps = [_f(t.get('Price')) for t in tiers or [] if (_f(t.get('Price')) or 0) > 0]
    return ps[0] if ps else None


def normalize(items, source, qty):
    out = []
    for it in items if isinstance(items, list) else []:
        tiers = it.get('WholesalePriceRange') or []
        p = tier_price(tiers, qty) or _f(it.get('Price'))
        if not p or p <= 0:
            continue
        m = re.search(r'/offer/(\d+)', str(it.get('Url') or ''))
        out.append({'来源': source, 'offerId': m.group(1) if m else str(it.get('ProductId') or ''),
                    '标题': it.get('Title') or '', '价格': p,
                    '阶梯价': '; '.join(f"{t.get('Price')}@{t.get('PurchaseQuantity')}" for t in tiers),
                    '起订量': it.get('MinOrderQuantity'), '近30天销量': it.get('SalesOf30d'),
                    '供应商': it.get('StoreName') or '', '发货地': it.get('ShippingOrigin') or '',
                    '链接': it.get('Url') or '', '图片': it.get('Photo') or ''})
    return out


def detail(oid, run_dir, qty):
    pr = fetch('ProductRequest', {'ProductId': oid}, f'offers/{oid}/detail.json', run_dir,
               f'offers/{oid}/detail.json') or {}
    try:
        pv = fetch('ProductVariations', {'ProductId': oid}, f'offers/{oid}/variations.json', run_dir,
                   f'offers/{oid}/variations.json') or []
    except DataError:
        pv = []
    tiers = pr.get('WholesalePriceRange') or []
    skus = [s for s in pv if isinstance(s, dict)]
    sp = [_f(s.get('Price')) for s in skus if (_f(s.get('Price')) or 0) > 0]
    first = next((s for s in skus if s.get('Length')), {})
    return {'offerId': oid, '标题': pr.get('Title'), '链接': f'https://detail.1688.com/offer/{oid}.html',
            '供应商': pr.get('StoreName'), '发货地': pr.get('ShippingOrigin'), '首单档价': tier_price(tiers, qty),
            '阶梯价': '; '.join(f"{t.get('Price')}@{t.get('PurchaseQuantity')}" for t in tiers),
            '起订量': pr.get('MinOrderQuantity'), '近30天销量': pr.get('SalesOf30d'),
            'SKU价区间': f'{min(sp)}~{max(sp)}' if sp else None,
            '包装cm': f"{first.get('Length')}×{first.get('Width')}×{first.get('Height')}" if first else None,
            '重量kg': first.get('Weight')}


# ---------------- 判定规则(和原版 core.py 一字不差的逻辑) ----------------

def verdict_of(v):
    """任一项矛盾=不通过;款不是一致、或要求型号却缺失=待人核;其余=通过。"""
    if not isinstance(v, dict):
        return '不通过'
    four = [v.get(x) for x in ('款', '规格', '型号', '件数')]
    if '矛盾' in four:
        return '不通过'
    if v.get('款') != '一致' or v.get('型号') == '缺失':
        return '待人核'
    return '通过'


HOME_CATS = ('Home & Kitchen', 'Tools', 'Office', '家居', '收纳', '五金')


def tier_from_facts(f, category=''):
    if f.get('size_class') in ('中大件', '大件重货'):
        return f['size_class']
    if f.get('material') == '纺织布料':
        return '纺织布料床品'
    if f.get('powered'):
        return '带电小电子'
    if f.get('fragile') or f.get('material') == '玻璃陶瓷':
        return '玻璃陶瓷易碎'
    if int(f.get('pack_count') or 1) > 1 or f.get('kit'):
        return '多件套批量包'
    if any(c in (category or '') for c in HOME_CATS):
        return '小件家居收纳五金'
    return '轻小低客单配件'


def purchase_cost(pick, price_usd, tier, pack, fx):
    """一个报价买到几件没核过,多件装一律按单件价×件数算。乘出来再贵也不许反过来猜「这是整套价」、只记一个单价(那样越贵的品越像便宜货);
    超过售价 80% 时多写一句提醒。算出来占售价出了 [下限×0.5, 上限×1.5] 就改用区间上限,来源写「推算」。"""
    bands = rd(os.path.join(HERE, 'cost_tiers.json'))['tiers']
    rev = price_usd * fx
    lo, hi = bands[tier]['band']
    notes = []
    if pick:
        cost, src = pick * pack, (f'1688单件×{pack}件装' if pack > 1 else '1688实价')
        if pack > 1 and cost > rev * 0.8:
            notes.append(f'一个报价买到几件没核过,按单件¥{pick:g}×{pack}=¥{cost:g}算,超过售价80%;可能是整套价,询盘先核一套几件')
        share = cost / rev if rev else 0
        if lo * 0.5 <= share <= hi * 1.5:
            return round(cost, 2), src, notes
        notes.append(f'1688价占售价{share:.0%},超出「{tier}」区间[{lo:.0%}-{hi:.0%}]±50%:多半搜错规格/件数,改用区间上限')
    else:
        notes.append('没有核对通过的1688价,用区间上限估')
    return round(rev * hi, 2), f'推算(区间上限·{tier})', notes


# ---------------- 命令 ----------------

def save_csv(path, rows, cols):
    with open(path, 'w', encoding='utf-8-sig', newline='') as fp:
        w = csv.DictWriter(fp, fieldnames=cols, extrasaction='ignore')
        w.writeheader()
        w.writerows(rows)


def cmd_search(a):
    run = os.path.join(RUNS, f'{datetime.now():%m%d-%H%M%S}-{slug(a.name or a.kw)}')
    os.makedirs(run, exist_ok=True)
    img = []
    if a.image:
        img = normalize(fetch('ProductSearchFromImage', {'ImageUrl': a.image}, f'image_{slug(a.name or a.kw)}.json',
                              run, 'image-results.json'), '图搜', a.qty)
    txt = normalize(fetch('ProductSearchFromName', {'name': a.kw}, f'kw_{slug(a.kw)}.json', run,
                          'keyword-results.json'), '文字搜', a.qty)
    cands, seen = [], set()
    for lst in (img[:10], txt[:10]):
        for c in lst:
            if c['offerId'] in seen:
                continue
            seen.add(c['offerId'])
            cands.append(dict(c, id=f'c{len(cands) + 1}'))
    wr(os.path.join(run, 'candidates.json'), cands)
    save_csv(os.path.join(run, 'candidates.csv'), cands,
             ['id', '来源', '价格', '起订量', '近30天销量', '供应商', '发货地', '标题', '链接'])
    wr(os.path.join(run, 'query.json'), {'搜索词': a.kw, '图片': a.image, 'qty': a.qty, '模式': '在线' if key() else '离线'})
    print(f'【第③步完成】候选 {len(cands)} 条 → {run}')
    print('下一步(第④步逐条核货):请 AI 按 prompts/judge.md 判 candidates.json,结果写成同一文件夹的 judge.json,'
          '然后运行:python chajia.py decide "' + run + '"')
    return run


def cmd_decide(a):
    run = a.run
    cands = rd(os.path.join(run, 'candidates.json'))
    jp = os.path.join(run, 'judge.json')
    if not os.path.exists(jp):
        sys.exit('✗ 还没有 judge.json:先让 AI 按 prompts/judge.md 逐条核货,写进 ' + jp)
    j = rd(jp)
    rows = j if isinstance(j, list) else next((v for v in j.values() if isinstance(v, list)), [])
    got = {str(v.get('id')): v for v in rows if isinstance(v, dict)}
    for c in cands:
        v = got.get(c['id'])
        c['核对'] = verdict_of(v)
        c['核对理由'] = (v or {}).get('理由') or ('AI 漏判,按不通过' if not v else '')
        for x in ('款', '规格', '型号', '件数'):
            c[x] = (v or {}).get(x)
    state = '通过' if any(c['核对'] == '通过' for c in cands) else (
        '待人核' if any(c['核对'] == '待人核' for c in cands) else '未找到现货')
    qty = a.qty or rd(os.path.join(run, 'query.json')).get('qty', 100)
    res_rows = []
    for c in [c for c in cands if c['核对'] == '通过'][:a.detail]:
        try:
            d = detail(c['offerId'], run, qty)
        except DataError as e:
            print(f'  ⚠ {c["offerId"]} 没有详情数据,先用搜索列表价({str(e)[:40]}…)')
            d = {'offerId': c['offerId'], '链接': c['链接'], '阶梯价': c.get('阶梯价')}
        if d.get('首单档价'):
            d['价格来源'] = f'详情阶梯价(买{qty}件那一档)'
        else:
            d['首单档价'], d['价格来源'] = c['价格'], '列表价(详情无报价)'
        for k in ('标题', '供应商', '发货地', '起订量'):
            d[k] = d.get(k) or c.get(k)
        d.update({'核对': c['核对'], '核对理由': c['核对理由'], '召回来源': c['来源']})
        res_rows.append(d)
    cost = None
    fp = os.path.join(run, 'facts.json')
    if a.price and os.path.exists(fp):
        f = rd(fp)
        f = f.get('X', f) if isinstance(f, dict) else {}
        tier, pack = tier_from_facts(f, f.get('category', '')), max(int(f.get('pack_count') or 1), 1)
        pick = res_rows[0]['首单档价'] if res_rows else None
        c, src, notes = purchase_cost(pick, a.price, tier, pack, a.fx)
        cost = {'采购成本(元)': c, '来源': src, '说明': notes, '成本档': tier, '件数': pack,
                '占售价': round(c / (a.price * a.fx), 3)}
    elif a.price:
        print('  ⚠ 给了售价但没有 facts.json(第①步读标题),跳过第⑤步定采购成本')
    save_csv(os.path.join(run, 'candidates_核对后.csv'), cands,
             ['id', '核对', '款', '规格', '型号', '件数', '核对理由', '价格', '起订量', '供应商', '标题', '链接'])
    save_csv(os.path.join(run, 'result.csv'), res_rows,
             ['核对', '首单档价', '价格来源', '阶梯价', '起订量', 'SKU价区间', '包装cm', '重量kg', '供应商', '发货地',
              '近30天销量', '召回来源', '核对理由', '链接', '标题'])
    wr(os.path.join(run, 'result.json'), {'寻源状态': state, '采购成本': cost, '结果': res_rows,
                                          '价格口径': f'首单档价=阶梯价按买{qty}件取档;1688面价,不含定制/打样/运费'})
    n = {k: sum(c['核对'] == k for c in cands) for k in ('通过', '待人核', '不通过')}
    print(f'寻源状态:{state} | 候选 {len(cands)}:通过 {n["通过"]} / 待人核 {n["待人核"]} / 不通过 {n["不通过"]}')
    for i, r in enumerate(res_rows, 1):
        print(f"  {i}. ¥{r.get('首单档价')}({r.get('价格来源')}) 起订{r.get('起订量')} {str(r.get('供应商') or '')[:14]}"
              f" | {str(r.get('标题') or '')[:26]}")
    if cost:
        print(f"⑤ 采购成本:¥{cost['采购成本(元)']}({cost['来源']},占售价{cost['占售价']:.0%})"
              + (';' + ';'.join(cost['说明']) if cost['说明'] else ''))
    if state != '通过':
        print('  → 没有一家完全对上:多半要定制或规格小众,下一步是询盘,不是放宽规则')
    print('结果表:' + os.path.join(run, 'result.csv') + '(价格是 1688 面价,下单前必须人看)')


def cmd_offer(a):
    m = re.search(r'/offer/(\d+)', a.target) or re.search(r'(\d{6,})', a.target)
    if not m:
        sys.exit('✗ 认不出 offerId:给 detail.1688.com/offer/<数字>.html 或纯数字')
    run = os.path.join(RUNS, f'{datetime.now():%m%d-%H%M%S}-offer-{m.group(1)}')
    d = detail(m.group(1), run, a.qty)
    wr(os.path.join(run, 'result.json'), d)
    print(json.dumps(d, ensure_ascii=False, indent=1))


def cmd_list(a):
    if not os.path.isdir(PACK):
        sys.exit('离线数据包不存在:' + PACK)
    kws = sorted(f[3:-5] for f in os.listdir(PACK) if f.startswith('kw_'))
    offers = sorted(os.listdir(os.path.join(PACK, 'offers'))) if os.path.isdir(os.path.join(PACK, 'offers')) else []
    print('模式:' + ('在线(有 key,会真查并扣 sorftime 配额)' if key() else '离线(只读预存数据)'))
    print('可查搜索词(下划线=空格):' + (' | '.join(kws) or '无'))
    print(f'已预存详情的商品:{len(offers)} 个')


def main():
    ap = argparse.ArgumentParser(description='1688 查价 ')
    sub = ap.add_subparsers(dest='cmd', required=True)
    s = sub.add_parser('search', help='第③步:文字搜(+可选图搜)出候选')
    s.add_argument('--kw', required=True, help='1688 中文搜索词,3~5 个词空格分开')
    s.add_argument('--image', help='主图公网 URL(≤1MB)')
    s.add_argument('--name', help='给这次查询起个名')
    s.add_argument('--qty', type=int, default=100, help='首单量,决定取哪档阶梯价')
    d = sub.add_parser('decide', help='第④⑤步:读 judge.json 按规则定结论,拉详情,算采购成本')
    d.add_argument('run')
    d.add_argument('--detail', type=int, default=3)
    d.add_argument('--qty', type=int)
    d.add_argument('--price', type=float, help='计划售价 USD')
    d.add_argument('--fx', type=float, default=7.2)
    o = sub.add_parser('offer', help='已有 1688 链接:看阶梯价和 SKU')
    o.add_argument('target')
    o.add_argument('--qty', type=int, default=100)
    sub.add_parser('list', help='看离线数据包里有什么')
    a = ap.parse_args()
    try:
        {'search': cmd_search, 'decide': cmd_decide, 'offer': cmd_offer, 'list': cmd_list}[a.cmd](a)
    except DataError as e:
        sys.exit('✗ ' + str(e))


if __name__ == '__main__':
    main()
