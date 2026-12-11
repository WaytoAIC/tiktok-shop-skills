# -*- coding: utf-8 -*-
"""考卷:改了 口径.json 或 zhuantk.py 之后跑一遍,全过再用。  python 考卷.py"""
import copy, json, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import zhuantk as z

K = z.load(os.path.join(z.HERE, '口径.json'))
MONEY = {'售价_美元': 10, '采购价_人民币': 10, '汇率': 7.2, '头程_人民币每件': 3, '尾程_美元每件': 1.2,
         '平台费率': 0.09, '达人佣金率': 0.1, '退损率': 0.05, '类目常见ROAS': 3.0}
CARD = {'品名': '测试品', '亚马逊': {'售价': 12, '月销': 2000, '去年同月月销': 1800, '来源': '考卷'},
        '三问': {q: '是' for q in z.SANWEN}, '没卖动原因_人判': '未看', '核价': MONEY}
TWO = [{'搜索词': 'a'}, {'搜索词': 'b'}]


def c(i, sales, vids, price=10.0):
    return {'id': 'c%d' % i, 'product_id': str(i), '标题': 't%d' % i, '最低价': price, '近7天销量': sales / 4, '近28天销量': sales,
            '带货视频数': vids, '带货达人数': vids // 2}


def run(cands_labels, card=None, searches=TWO):
    cands = [x for x, _ in cands_labels]
    marks = {x['id']: {'类': l} for x, l in cands_labels if l}
    return z.judge(copy.deepcopy(card or CARD), copy.deepcopy(cands), marks, searches, K)


def card(**kw):
    d = copy.deepcopy(CARD)
    for k, v in kw.items():
        if isinstance(v, dict) and isinstance(d.get(k), dict):
            d[k].update(v)
        else:
            d[k] = v
    return d


HOT = [(c(i, 500, 100), '同形态') for i in range(1, 6)]
EMPTY_WITH_ADJ = [(c(1, 20, 0), '同形态')] + [(c(i, 400, 200), '邻近') for i in range(2, 7)]
EMPTY_NO_ADJ = [(c(1, 20, 0), '同形态')] + [(c(i, 30, 5), '邻近') for i in range(2, 7)]
SHOT_NOT_SOLD = [(c(i, 10, 40), '同形态') for i in range(1, 4)] + [(c(i, 400, 200), '邻近') for i in range(4, 7)]

T = [
    ('漏标一条就停', lambda: run(HOT[:-1] + [(c(9, 1, 1), None)]), lambda r: r['结论'] == '停'),
    ('亚马逊月销不到门槛 → 放弃', lambda: run(HOT, card(亚马逊={'月销': 50})), lambda r: r['结论'] == '放弃'),
    ('亚马逊月销没填 → 补证,不许当 0', lambda: run(HOT, card(亚马逊={'月销': None})), lambda r: r['结论'] == '补证'),
    ('三问有一个否 → 放弃', lambda: run(HOT, card(三问={z.SANWEN[0]: '否'})), lambda r: r['结论'] == '放弃'),
    ('三问没答 → 补证', lambda: run(HOT, card(三问={z.SANWEN[1]: '未答'})), lambda r: r['结论'] == '补证'),
    ('只搜一个词 → 补证', lambda: run(HOT, searches=TWO[:1]), lambda r: r['结论'] == '补证'),
    ('已起量、证据齐 → 推进·跟进改良', lambda: run(HOT), lambda r: (r['结论'], r['路线']) == ('推进', '跟进改良')),
    ('没人拍 + 邻近卖得动 → 推进·内容先手', lambda: run(EMPTY_WITH_ADJ), lambda r: (r['结论'], r['路线'], r['TK状态']) == ('推进', '内容先手', '没人拍')),
    ('没人拍 + 邻近也不动 → 补证,不是放弃', lambda: run(EMPTY_NO_ADJ), lambda r: r['结论'] == '补证' and r['TK状态'] == '没人拍'),
    ('拍了没卖动、人没看视频 → 补证', lambda: run(SHOT_NOT_SOLD), lambda r: r['结论'] == '补证' and r['TK状态'] == '拍了没卖动'),
    ('拍了没卖动、人判需求弱 → 放弃', lambda: run(SHOT_NOT_SOLD, card(没卖动原因_人判='需求弱')), lambda r: r['结论'] == '放弃'),
    ('拍了没卖动、人判内容差 → 推进·先查原因', lambda: run(SHOT_NOT_SOLD, card(没卖动原因_人判='内容差')), lambda r: (r['结论'], r['路线']) == ('推进', '先查原因')),
    ('累计有视频但近 90 天没有 → 按没人拍', lambda: run(SHOT_NOT_SOLD, card(同形态近90天带货视频数=0)), lambda r: r['TK状态'] == '没人拍' and r['结论'] == '推进'),
    ('核价缺一格 → 补证并点名', lambda: run(HOT, card(核价={'尾程_美元每件': None})), lambda r: r['结论'] == '补证' and any('尾程' in x for x in r['缺'])),
    ('达人单亏钱 → 补证', lambda: run(HOT, card(核价={'采购价_人民币': 60})), lambda r: r['结论'] == '补证' and r['核价']['达人单利润'] <= 0),
    ('保本 ROAS 高于类目 → 提醒别投流', lambda: run(HOT, card(核价={'采购价_人民币': 35})), lambda r: r['结论'] == '推进' and r['核价']['广告路走不通'] and any('不要投流' in x for x in r['提醒'])),
    ('无关的销量不算进同形态', lambda: run(HOT[:2] + [(c(i, 9999, 999), '无关') for i in range(6, 9)]), lambda r: r['TK状态'] != '已起量'),
    ('亚马逊在衰退 → 有提醒', lambda: run(HOT, card(亚马逊={'月销': 400, '去年同月月销': 1800})), lambda r: any('衰退' in x for x in r['提醒'])),
    ('商品卡站点和候选站点不一致 → 补证', lambda: run(HOT, card(站点='GB')), lambda r: r['结论'] == '补证' and any('同一个国家' in x for x in r['缺'])),
    ('没校准的站 → 不许推进', lambda: run([(dict(x, 站点='GB', 币种='GBP'), l) for x, l in HOT], card(站点='GB')), lambda r: r['结论'] == '补证' and any('没校准' in x for x in r['缺'])),
    ('币种不同 → 不比价', lambda: run([(dict(x, 币种='GBP'), l) for x, l in HOT]), lambda r: any('币种不同' in x for x in r['提醒'])),
    ('费率写成 9 而不是 0.09 → 拦住', lambda: run(HOT, card(核价={'平台费率': 9})), lambda r: r['结论'] == '补证' and any('小数' in x for x in r['缺'])),
]
bad = 0
for name, fn, ok in T:
    r = fn()
    good = bool(ok(r))
    bad += not good
    print(('过  ' if good else '没过') + ' ' + name + ('' if good else '  → 实际:%s / %s / %s' % (r.get('结论'), r.get('路线'), r.get('TK状态'))))
print('\n%d 题,%d 题没过' % (len(T), bad))
sys.exit(1 if bad else 0)
