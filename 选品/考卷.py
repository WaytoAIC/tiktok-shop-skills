# -*- coding: utf-8 -*-
"""改了 口径.json 或 xuanpin.py 以后跑一遍:python 考卷.py  全过再用。"""
import contextlib
import copy
import io
import json
import os
import shutil
import sys
import tempfile
from unittest.mock import patch

sys.dont_write_bytecode = True
import xuanpin as x

K = x.load(os.path.join(x.HERE, '口径.json'))
BAD = []
N = [0]


def t(name, ok):
    N[0] += 1
    if not ok:
        BAD.append(name)
    print(('过  ' if ok else '没过 ') + name)


def row(**k):
    r = {'product_id': '1', '标题': 'Phone mount for Tesla Model Y', '近7天销量': 300, '近28天销量': 1000, '近28天销售额': 20000,
         '最低价': 20, '带货达人数': 50, '带货视频数': 40, '全托管': False}
    r.update(k)
    return r


def why(method, r, words=()):
    out, fn = x.screen(method, [r], K, words)
    return '' if out else list(fn['刷掉'])[0]


def run(*argv):
    buf = io.StringIO()
    code = 0
    with contextlib.redirect_stdout(buf):
        try:
            x.main(list(argv))
        except SystemExit as e:
            code = e.code or 0
    return code, buf.getvalue()


C, P = '抄竞品', '大单品配件'
t('正常的品能过数', why(C, row()) == '')
t('全托管刷掉', '全托管' in why(C, row(全托管=True)))
t('最近 7 天在掉的刷掉', '在掉' in why(C, row(近7天销量=100)))
t('均价用成交额算,不用标价', '均价' in why(C, row(近28天销售额=9000, 最低价=20)))
t('达人超过 500 刷掉', '达人' in why(C, row(带货达人数=501)))
t('没人拍却卖很多的链接刷掉', '视频' in why(C, row(带货视频数=0)))
t('销量缺数不当成过', why(C, row(近28天销量=None)) != '')
t('配件:标题没提大单品就刷掉', '没提到' in why(P, row(标题='Phone mount'), ['tesla']))
t('配件:不到 200 件且已有内容供给则刷掉', '200' in why(P, row(近28天销量=199, 近7天销量=60), ['tesla']))
t('配件:视频数缺失不能当没人拍', '200' in why(P, row(近28天销量=100, 带货视频数=None), ['tesla']))
t('配件:销量缺失不能当低销量', '200' in why(P, row(近28天销量=None, 带货视频数=0), ['tesla']))
content_rows, content_fn = x.screen(P, [row(近28天销量=100, 近7天销量=30, 带货视频数=8)], K, ['tesla'])
t('配件:低销量和少量视频进内容候选', len(content_rows) == 1 and content_rows[0]['内容小测候选']
  and content_fn['过数'] == 0 and content_fn['内容初筛'] == 1)
with patch.object(x, 'fetch_pages', return_value=[]) as fetch, patch.object(x, 'start'):
    t('配件在线分开搜成交款和低销量款', run('peijian', '--host', 'Tesla', '--online')[0] == 0
      and [c.args[0]['filter']['day28_units_sold_range'] for c in fetch.call_args_list]
      == [{'min': 200}, {'min': 200}, {'max': 199}, {'max': 199}])

M = {'类': '通用款', '季节': '全年', '带电': '否', '好拍': '是'}
c = x.derive(row(id='p1'))
j = lambda **k: x.judge(C, c, dict(M, **k), K)[0]
t('标签干净 → 能跟', j() == '能跟')
t('侵权 → 不跟', j(类='侵权风险') == '不跟')
t('安全合规 → 不跟', j(类='安全合规') == '不跟')
t('季节品 → 不跟', j(季节='季节品') == '不跟')
t('带电 → 待核', j(带电='是') == '待核')
t('看不出能拍什么 → 待核', j(好拍='看不出') == '待核')
t('侵权又带电 → 不跟优先', j(类='侵权风险', 带电='是') == '不跟')
Q = {'类': '配件', '配件类型': '保护', '卖家': '第三方', '型号': '写清了', '风险': '没看到', '带电': '否'}
jp = lambda cc=c, **k: x.judge(P, cc, dict(Q, **k), K)
t('配件干净 → 能跟', jp()[0] == '能跟')
t('内容初筛过关后仍检查侵权和安全', jp(content_rows[0], 风险='侵权')[0] == '不跟'
  and jp(content_rows[0], 风险='安全合规')[0] == '不跟')
t('配件:低销量内容候选保留待核事项', jp(content_rows[0], 型号='没写清')[0] == x.CONTENT_CANDIDATE
  and '型号没写清' in str(jp(content_rows[0], 型号='没写清')[1]))
summary_data = {'方法': P, '候选': [dict(c, id='p1'), dict(c, id='p2', product_id='2'),
                               dict(content_rows[0], id='p3', product_id='3')]}
summary_marks = {'p1': Q, 'p2': dict(Q, 风险='侵权'), 'p3': Q}
summary = x.accessory_summary(x.decide(summary_data, summary_marks, K), K[P])
t('有成交与值得跟分开计数', all(v in summary for v in ('有成交 3 个', '值得跟 1 个', '内容小测候选 1 个')))
t('不是它的配件 → 不跟', jp(类='无关')[0] == '不跟')
t('品牌官方 → 不跟', jp(卖家='品牌官方')[0] == '不跟')
t('有安全问题 → 不跟', jp(风险='安全合规')[0] == '不跟')
t('型号没写清 → 待核', jp(型号='没写清')[0] == '待核')
low = x.derive(row(id='p1', 近28天销售额=10000))
t('低于 18 美元 → 待核,不是淘汰', jp(low)[0] == '待核' and '组合装' in jp(low)[1][0])
t('漏打标签会被抓出来', x.check_marks(C, [{'id': 'p1'}, {'id': 'p2'}], {'p1': M}) == ['p2 没打标签'])
t('乱写标签会被抓出来', len(x.check_marks(C, [{'id': 'p1'}], {'p1': dict(M, 类='爆款')})) == 1)

card = x.load(os.path.join(x.HERE, '示例', '算账_腰靠枕.json'))
r = x.suan(card, K)
t('腰靠枕净利 40.7%、合格', r['结论'] == '合格' and abs(r['净利率'] - 0.407) < 0.001)
back = x.suan(dict(card, 采购价_人民币=r['最高进价_人民币']), K)
t('按最高进价拿货,净利正好 15%', abs(back['净利率'] - 0.15) < 0.001)
t('缺一格就停', x.suan(dict(card, 履约费_美元每件=None), K) == {'结论': '停', '缺': ['履约费_美元每件']})
t('佣金写成 6 会被抓出来', x.suan(dict(card, 平台佣金率=6), K)['结论'] == '停')
t('进价写 0 会被抓出来', x.suan(dict(card, 采购价_人民币=0), K)['结论'] == '停')

old = x.OUT
tmp = tempfile.mkdtemp()
try:
    x.OUT = tmp
    t('离线:家纺样例 24 → 12', '看了 24 个 → 过数 12 个 → 取前 12' in run('chao', '--cat', '家纺')[1])
    t('没打标签不出结论', run('decide', '抄竞品_家纺')[0] == 2)
    shutil.copy(os.path.join(x.HERE, '示例', '抄竞品_家纺', '标注.json'), os.path.join(tmp, '抄竞品_家纺'))
    code, out = run('decide', '抄竞品_家纺')
    t('家纺:能跟 6、待核 3、不跟 3', code == 0 and all(s in out for s in ('能跟 6 个', '待核 3 个', '不跟 3 个')))
    page = open(os.path.join(tmp, '抄竞品_家纺', '选品报告.html'), encoding='utf-8').read()
    t('样例没有图,报告照样出', page.count('没有图') == 12)
    pack, x.PACK = x.PACK, tmp
    os.makedirs(os.path.join(tmp, '图'))
    open(os.path.join(tmp, '图', '1.jpg'), 'wb').write(b'jpg')
    t('本地有图就嵌进报告', x.img_src({'product_id': '1'}).startswith('data:image/jpeg'))
    x.PACK = pack
    t('重跑筛数会把旧标注挪开', run('chao', '--cat', '家纺')[0] == 0 and not os.path.exists(os.path.join(tmp, '抄竞品_家纺', '标注.json')))
    run('peijian', '--host', 'tesla')
    folder = os.path.join(tmp, '大单品配件_tesla')
    data = x.load(os.path.join(folder, '候选.json'))
    marks = x.load(os.path.join(x.HERE, '示例', '大单品配件_Tesla', '标注.json'))
    # 用户旧样例只为成交款标了标签。上面另测新增内容候选。
    data['候选'] = [r for r in data['候选'] if r['id'] in marks]
    data['漏斗']['给AI标注'] = len(data['候选'])
    x.dump(os.path.join(folder, '标注.json'), marks)
    x.dump(os.path.join(folder, '候选.json'), data)
    code, out = run('decide', '大单品配件_tesla')
    t('Tesla:能跟 4、待核 4、不跟 3', code == 0 and all(s in out for s in ('能跟 4 个', '待核 4 个', '不跟 3 个')))
    t('Tesla 单独披露有成交和值得跟', '有成交 11 个' in out and '值得跟 4 个' in out)
    t('Tesla 钥匙卡收纳进入内容小测', '内容小测候选 1 个' in out and '首批 10 件' in out and '合计至少 5 个支付单' in out)
    t('没有的类目会报能查哪些', run('chao', '--cat', '飞机')[0] == 2)
    t('每个离线包都跑得出候选', all(run('chao', '--cat', k)[0] == 0 for k, v in x.packs('类目_').items() if x.load(v)['商品']) and all(run('peijian', '--host', k)[0] == 0 for k in x.packs('大单品_')))
    evil = copy.deepcopy(x.load(os.path.join(tmp, '抄竞品_家纺', '候选.json')))
    evil['候选'] = [dict(evil['候选'][0], 标题='<script>alert(1)</script>', 链接='javascript:alert(1)')]
    h = x.report(evil, x.decide(evil, {'p1': M}, K))
    t('标题里的代码不会在报告里运行', '<script>' not in h and 'javascript:' not in h)
finally:
    x.OUT = old
    shutil.rmtree(tmp, ignore_errors=True)

print('%d 题,%d 题没过' % (N[0], len(BAD)))
sys.exit(1 if BAD else 0)
