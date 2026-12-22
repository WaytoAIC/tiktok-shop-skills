# Changelog

## v0.3.2 - 2026-12-22

- 「tiktok-data-channels」的紫鸟部分改用 `ziniao-cli`（1.3 或以上），并写明先建任务会话、每条命令带 `--session`。旧命令 `zn-open-eco` 已被紫鸟官方并入，升级后就没有了。
- The Ziniao part of tiktok-data-channels now uses `ziniao-cli` 1.3 or later with task sessions. The old `zn-open-eco` command was merged into it.
- 修「1688查价」定采购成本：不再把单件价当成整套价。以前「单件价 × 件数」超过售价 80% 时，就认为货盘价已经是整套的价、只记一个单价，越贵的品越像便宜货。现在多件装一律按「单件价 × 件数」算：在成本档区间里就用，出了区间改用区间上限、来源写「推算」。例（多件套批量包）：12 件装、单件 ¥15、售价 ¥140，一套要 ¥180；以前记成 ¥15，现在记区间上限 ¥39.2、写「推算」。
- 「1688查价」：乘出来超过售价 80% 时，说明里提醒「可能是整套价，询盘先核一套几件」。真按整套标价的货会算贵，先问清楚再定成本。
- 以前存的查价结果有两种要重算：来源写着「1688按整套价」的；成本档是大件重货、来源写着「推算」的多件装（其中少数会变）。其他成本不变。
- Fixed: 1688 costing no longer records a unit price as the price of a whole pack when unit price × pack count passes 80% of the selling price. Packs are always unit price × count, with a note to ask the supplier how many pieces are in a set. Recalculate saved results whose source is `1688按整套价`, and heavy-goods (`大件重货`) packs marked `推算`.

## v0.3.1 - 2026-12-12

- 「算一单」和计算器：四舍五入成 0 的金额不再显示「-0」「-0.00」，两边显示一致（Python 3.12 上自动对数没过）。

## v0.3.0 - 2026-12-12

- 新增「专利与侵权查询」：接在「侵权禁售初筛」后面，去 Google Patents、WIPO、USPTO、TMview / DesignView 和东南亚各国知识产权局这些免费官方库查外观专利、功能专利和商标，摆出检索式、命中的号和链接；没打开的库不许写命中，号要和链接对得上；付费库比对可选；有专利风险的毛利门槛从 40% 提到 60%（经验值）。不是法律意见。
- 「算一单」加离线计算器 `小技能/算一单/计算器.html`：双击就开，算法和 kit.py 一样，带倒推最高进价和专利风险开关。
- 自动测试里装技能的个数改成 28（v0.2.0 时还写着 26，那次自动测试没过）。
- New: patent and infringement check skill (free official databases, evidence table, no invented patent numbers). Offline cost calculator page for 算一单, same formulas as kit.py.

## v0.2.0 - 2026-12-12

- 新增「产品知识库」：一个品建一份，亚马逊和 TikTok 共用，脚本核对出处并列出各平台还缺什么。真实案例（地垫、香水分装瓶）在 WaytoAIC/tiktok-product-card。
- 大单品配件：低销量、少视频的配件进「内容小测候选」，在线分开搜成交款和低销量款；亚马逊品转 TK 的小测步骤收成一处。
- New: product knowledge base skill shared by Amazon and TikTok. Accessory sourcing adds a content-test candidate tier.

## v0.1.0 - 2026-12-11

- 首版：26 个 TikTok Shop 技能，从选品、核价、商品页、内容到评论复盘。示例全部自编，自带测试。
- First version: 26 TikTok Shop agent skills covering sourcing, costing, listings, content and review follow-up. All samples are made up. Tests included.
