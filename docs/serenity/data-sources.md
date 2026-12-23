# 数据来源与许可口径

本文说明 `pyfa-src/eve.db` 里每一张表的数据从哪来、用的什么版本、哪些字段是降级兜底、以及为了跑起来对上游 pyfa 做了哪八处最小修改（M1–M8）。

- 产物：`pyfa-src/eve.db`，89,862,144 字节，sha256 `294af1f9618bec508198d38e16d54afcd1a1999d03f51ef5c69c48ab1c267dcb`
- 交付 exe：`deliverables/pyfa-serenity-2.71.0-win/pyfa.exe`，17,502,880 字节，sha256 `f9eaf619cf94a68533ac28e3d68943ce2fe25cd90b92056d72210bd633ae7c40`；整包 zip 126,108,457 字节 / 5,225 条，sha256 `14c59934557ce4175760495a173415732016a20b5cc5fa04634de0666f17e0b8`
- `metadata`：`client_build = 3866423`、`schema_version = 4`、`dump_time = 1797944197`（2026-12-22 12:56:37 UTC）
- 2026-12-15 更新：按用户三原则（国服有欧服无→国服；两边都有→国服用国服版本；国服无欧服有→欧服）并入欧服 TQ SDE build 3820848 的国服缺口，详见 §1.5
- 2026-12-16 更新：加成文案重建（§4 M5 / `stage_traits.py`）、元分级三列补齐（`stage_types.py`）、ESI 导出/导入 flag 修复（§4 M6）
- 2026-12-17 更新：locale `.name` 误用修复（§4 M7，5 处）—— 本轮只动源码，eve.db 与全部数据表未变
- 2026-12-17 二次更新：遗留 10 类 locale 缺陷全修 + 增效剂入口（§4 M8）—— 仍只动源码与 `lang.po`（补 11 条译文），eve.db 未变
- 2026-12-22 更新：国服新版本 3866423（ESI 全量重采 + OLA 出谷 3866423 包）—— eve.db 重建
- pyfa 版本：v2.71.0（`eos.db.GAMEDATA_SCHEMA_VERSION = 4`，与本库一致，启动不触发重算）

## 1. 三类数据源

### A · 网易 ESI（晨曦公开 API）— 数值与全量主体

路径 `serenity-raw/esi/`（79 MB）。端点根 `https://ali-esi.evepc.163.com/latest/`，全部为无需认证的公开 GET。

| 文件 | 行/条数 | 上游端点 | 进入的表 |
|---|---|---|---|
| `types.jsonl` | 56,700 | `/universe/types/?page=N`（57 页）+ `/universe/types/{id}/?language=zh` 逐 ID 取全（含 `dogma_attributes` / `dogma_effects`） | `invtypes`、`dgmtypeattribs`、`dgmtypeeffects` |
| `types_en.jsonl` | 56,700 | 同上，`?language=en` | `invtypes.typeName`（英文列） |
| `groups.json` | 1,651 | `/universe/groups/` | `invgroups` |
| `categories.json` | 49 | `/universe/categories/` | `invcategories` |
| `attributes.json` | 3,046 | `/dogma/attributes/` | `dgmattribs` |
| `effects.json` | 3,756 | `/dogma/effects/` | `dgmeffects` |
| `*_ids.json`（5 个） | 56,700 / 1,651 / 49 / 3,046 / 3,756 | 上述列表端点 | 只做采集期翻页对账，不入库 |

采集一致性：`types.jsonl` 引用的 `attribute_id` 与 `effect_id` 在 `attributes.json` / `effects.json` 中 **100% 命中，零缺失**；`published = True` 的 type 共 29,385 条（与国服客户端 SDE 的 items 数一致）；含 dogma_attributes 的 29,848 条、含 dogma_effects 的 18,439 条。

### B · 晨曦客户端 SDE（OLA 出谷，build 3866423）— 舰船字段与加成文本

路径 `serenity-raw/ola/jsonl/`（20 MB），13 个 jsonl。来源为社区发布的本地 SDE 解包，版本 **3866423**，与 A 的 `server_version` 完全一致（两源同版本，无跨版本混用）。

| 文件 | 行数 | 提供字段 | 进入的表 |
|---|---|---|---|
| `items_output.jsonl` | 29,385 | 全 published 物品的中文名、groupID/groupName、categoryID/categoryName、published | `invtypes` 中文名交叉校验、`invgroups`/`invcategories` 中文名 |
| `ships_output.jsonl` | 450 | 舰船的 `attributes{}`、`requiredSkills[]`、`skillBonuses[]`/`roleBonuses[]`、`techLevel`、`metaGroupID`、`raceID`、`factionID`、`basePrice`、`marketGroupID` | `invtypes` 舰船字段；`invtraits` 只取 `requiredSkills`（合成兜底用） |
| `blueprints_output.jsonl` | 5,186 | 蓝图产出关系 | 本版未入表（`invtypes` 无对应列），仅留档 |
| `races` / `factions` / `categories` | 14 / 29 / 49 | 种族、势力、分类名 | 本版未入表，留作后续 |
| `mapRegions` / `mapConstellations` / `mapSolarSystems` / `mapSolarSystemJumps` | 116 / 1,194 / 8,590 / 13,980 | 地理与跳跃 | 本版未入表 |
| `docking_rules` / `docking_structures` / `jump_fatigue_ships` | 28 / 66 / 66 | 停靠与跳跃疲劳 | 本版未入表 |

### W · 晨曦官方 WIKI《船体加成》— 加成浮窗人类文案（2026-12-16 新增；2026-12-22 起退为 TQ 的兜底）

路径 `serenity-raw/wiki/hull_bonus.json`。来源为 bilibili 晨曦 WIKI 的 `MediaWiki:船体加成.json` 数据页，
最后修订 **2025-12-04T06:10:09Z**（revision 570）。这是**唯一**由官方人员手写、面向玩家的加成文案源。

| 文件 | 条数 | 覆盖 | 进入的表 |
|---|---|---|---|
| `hull_bonus.json` | 675 条（611 条有文案 / 64 条空壳骨架） | TQ 没有的 47 个 type（2026-12-22 起退为兜底） | `invtraits.traitText_zh` 兜底 |

**关键性**：OLA 的 `skillBonuses[].bonuses[].description` 是机器从 dogma 派生的摘要（`-6.0% / 级`、`op=2 val=0.0`），
不是人类文案；早期版本直接用它写 `traitText`，导致鼠标悬停浮窗全是 dogma 数字串。详见 §1.6。

### 1.6 · 加成文案的四层口径（2026-12-16，浮窗 bug 修复）

浮窗链路 `shipBrowser.py` → `ship.traits.display` → `re.sub("<.*?>", " ", …)` → `wx.ToolTip` **本身没有 bug**，
错的是 DB 里的文案。渲染格式以 `pyfa-src/db_update.py:340-410 processTraits` 为准：
section = `<b>{header}</b>` + 每条 `{number} {text}`，section 内 `<br />\n`、section 组间 `<br />\n<br />\n`，
顺序 = skills（按 header 排序）→ role（特有加成）→ misc（其它加成）。

| 层 | 源 | 口径 |
|---|---|---|
| 主源 | TQ SDE `traits.0.json` 的 `zh` 段（704 条，2026-12-22 用户拍板「以 TQ zh 为准」） | TQ zh 文案优先；已跟上 3866423 的数值调整（wiki 快照停在 2025-12-04） |
| 贴近度切换 | W `hull_bonus.json`（13 艘，2026-12-23 用户拍板「按国服 dogma 找更贴近的文案」） | 用国服 dogma 支持集判定：wiki 的「不支持数字」比 TQ 少 → 整船切 wiki |
| 兜底 | W `hull_bonus.json`（47 个 TQ 没有的 type） | TQ 没收录的 type 整条用 wiki 人类文案 |
| 合成 | A dogma + `stage_traits._SYNTH_RULES` | 两个源都没有的国服独有船（91901 / 98842）。系数与技能归属**实时读 dogma**，模板只管措辞 |

> 2026-12-22 切换：此前主源是 wiki（611 条）+ TQ 补（140）+ 合成 2 = 753；
> 切 TQ zh 主源后 = TQ 704 + wiki 兜底 47 + 合成 2 = 753，行数不变。
> 切换后 TQ 路径**不做** `_correct_numbers` 跨源数字校正（用户拍板 TQ zh 为准）。
> 全量 753 行中 330 行 trait 文本变化、其中 155 行有数字变化：按 dogma 系数集衡量，
> TQ 更贴近 24 行、wiki 更贴近 14 行（TQ 文案落后于国服 dogma 的个案，接受）、其余数字等价。

> **2026-12-23 更新（v9）**：用户推翻「TQ zh 全盘为准」为「**按国服 dogma 找更贴近的文案**」。
> 判据 = `_Dogma.support_set(tid)`（modifier 的 `modifying_attribute_id` 对应属性值取绝对值；
> 0<a≤1 的小数换算成 `a*100` 与 `(1-a)*100`），比较 TQ / wiki 两侧「数字不在支持集」的行数，
> wiki 更少 → 整船切 wiki（`skip_misc=True` 跳过 sort_key≥901 的 misc 段，模式装备加成不在船体 dogma）。
> 结果：542 艘可比船里 **13 艘**切 wiki（627 / 3756 / 11999 / 12021 / 16233 / 42685 / 45593 /
> 45602 / 45625 / 45627 / 45628 / 47466 / 77114），其余 TQ 更贴近或打平；
> 13 艘的不支持数字 17 → 0，全库百分比数字支持率 9.64% → 9.14%。
> 同时新增 `tools/serenity/name_align.py`：TQ 译名 → 国服译名对照表（151 对，单义 + 类别受限 + 长度≥3），
> `invtraits` 命中 22 处、`invtypes` 欧服独有 type 命中 4 处（见 06 报告 §附 v9）。

**skill 段 / role 段的 TQ 补行必须在国服系数集内**（防止引入欧服过期数值）；**misc 段不过滤**——
战术模式加成挂在配套装备（group 1306）上、船体 dogma 里根本没有对应系数，按船体过滤会把整段模式说明误删。

实测（2026-12-16，build 日志 `invtraits rows=753 wiki文案=611 wiki空壳=64 tq补type=140 dogma合成=2 数值校正=10 TQ补行=988(wiki船)+…`）：

- 覆盖：`invtraits` 753 行；国服已发布舰船 450 艘 **100% 有词条**（校验项 C3）。
- 数值校正 10 处（22466 阿施塔特级、642 灾难级 `7.5%→10%` 最佳射程、17728 万王宝座级海军型、73795 海燕级海军型、
  28606 逆戟鲸级、4302 预言级、33397 克雷默斯级、78333 梅库巴级、17922 阿什姆级、17926 凝血级）。
- 2 艘国服独有且 wiki 快照早于上线的船由 dogma 合成（校验项 C4）：
  **91901 抹香鲸级**（巨像，2026-06-25 上线）、**98842 ★弥米尔级**（重型突击巡洋舰）。
- `en` 列：有 TQ 官方 `en-us` 就用它，否则回落中文（国服独有船没有英文文案）。

**合成词的边界（宁缺勿错）**：91901 上 `861 canJump`、`979 maxJumpClones`（克隆舱）、`1234/1235` 扫描器距离、
`2583-2588 industrialCoreBonus*`、`3265 activationRequiresActiveIndustrialCore` **全部不存在** →
「可以装配工业核心」「可以装配克隆舱」「测量扫描器距离加成」这些词条**不补**；长须鲸级有这些是它自己的属性。
`3266/3268` 为 None → 只出护盾扩展装置一条；`3204` 为 None → 工业核心燃料消耗那条不出。
能从 dogma 读出的两条已补入：`435 maxGangModules` + effect `2251 commandshipMultiRelayEffect` → 「可以装配指挥脉冲波装备」（2.0+1=3）；
`1971 jumpFatigueMultiplier=0.5` → 「50%减少跳跃距离对产生跳跃疲劳的影响」（孪生船 0.1 → 官方文案 90%，91901 系数不同故照读）。
91901 的 group 4622（巨像）另有 4 艘兄弟巨像，各自只列**专属**装备（四联800mm频射加农炮 / 快速鱼雷发射器 /
斯特利亚模块 / 四联超级脉冲激光器），互不相同、无先例可循 → 91901 不补 group 限制词条。

**合成词的段归属判据（2026-12-16 复核修正）**：判据是 **`tq-sde/typeBonus.jsonl`**——官方把每条加成放在
`roleBonuses` 还是 `types[skillID].bonuses` 里，**不是** modifier 的 `func` 字段。
32209 弥米尔级的 5 组 effect 里 `func` 与官方文案有 4 组矛盾：
`shipMTMaxRangeBonusATC`/`shipMTFalloffBonusATC`（4474/4475）的 `func=LocationRequiredSkillModifier`（看着像每级递增）
但官方放在 **roleBonuses**；`shipArmor*ResistanceMC2`（3335/3336/3339/3340）的 `func=ItemModifier`（看着像固定加成）
但官方放在 **skill 3333**。首版按 `func` 推段归属，4 条错了 3 条。

按 coeff attr 在全库反查，官方段归属高度一致：

| coeff attr | 官方归属 | 覆盖 |
|---|---|---|
| 489 `shipBonusMC` | skill 3333 米玛塔尔巡洋舰操作 | 22 艘 |
| 659 `shipBonusMC2` | skill 3333 米玛塔尔巡洋舰操作 | 27 艘 |
| 1574 `shipBonusATC1` | **ROLE** | 4/4 艘全 ROLE |
| 1575 `shipBonusATC2` | **ROLE** | 4/4 艘全 ROLE |
| 692 `eliteBonusHeavyGunship1` | skill 16591 重型突击巡洋舰操作 | 13/13 艘 |
| 693 `eliteBonusHeavyGunship2` | skill 16591 重型突击巡洋舰操作 | 12/12 艘，**从无 ROLE** |

措辞取官方同范式先例：659 改 8 项抗性（4 装甲 + 4 护盾）→ 12015 缪宁级官方「护盾和装甲抗性加成」；
693 改 `2115 stasisWebifierResistance` → 85086/85087 官方「舰船停滞缠绕抗性加成」。

**group 限制装配类词条（判据在装备侧）**：98842 首版漏了「可以装配突击损伤控制装备」。
这类限制的判据**不在船体 dogma 里**——任何 HAC 船体都没有 `canFitShip*` 标记（32209 也没有）——
而在装备侧：7 个突击损伤控制装备（47254/47255/47256/47257/47258/52230/84961）的
`canFitShipGroup01/02 = 358`（重型突击巡洋舰组），98842 的 `group_id` 正是 358 → 能装。
官方 15 艘重型突击巡洋舰每艘都列这一条，98842 漏不得。现由 `_SYNTH_GROUPFIT` 按 group_id 判定。

### TQ · 宁静服结构表（兜底）— 只借结构，不借数值

路径 `tq-struct/`（8 MB）。来源为 TQ 客户端 SDE 解包，`tq-struct/phobos/metadata.0.json` 记录 `client_build = 3798390`、`dump_time = 1796740075`。

| 文件 | 行数 | 进入的表 | 用途 |
|---|---|---|---|
| `fsd_built/marketgroups.0.json` | 2,127 | `invmarketgroups` | 市场树（晨曦 ESI 完全不提供） |
| `fsd_built/metagroups.0.json` | 15 | `invmetagroups` | T1/T2/势力/死亡等元分级名 |
| `fsd_built/dogmaunits.0.json` | 60 | `dgmunits` | 属性单位（%、km/s、s） |
| `fsd_lite/clonegrades.0.json` | 4 | `alphaClones` / `alphaCloneSkills`（1 条 / 175 条） | Alpha 克隆技能上限 |
| `fsd_built/groups.0.json` | 1,634 | `invgroups.name` / `name_zh` | 晨曦 ESI 的 `groups.json.name` 实测是英文，中文名只能从 TQ `groupName['zh']` 取 |
| `fsd_built/categories.0.json` | 48 | `invcategories.name` / `name_zh` | 同上，`categoryName['zh']` |
| `fsd_built/{dogmaattributes,dogmaeffects,requiredskillsfortypes,dynamicitemattributes}.0.json` | 2,938 / 3,515 / 9,762 / 441 | 未入表 | 仅作构建期推断的 oracle（`requiredskillsfortypes` 用于交叉校验 reqskills 推断，见 §5） |

**只用结构，不用数值**：TQ 与晨曦同 typeID 不同数值（等级/伤害/速度均不同），任何 `dgmtypeattribs` / `dgmtypeeffects` 数值一律来自 A，TQ 数据从不进属性值列。

### 1.5 · 三原则合并（2026-12-15，国服优先 + 欧服补缺）

用户拍板（2026-12-15）：**1）国服有数据欧服没有 → 建立国服数据；2）国服有数据欧服也有 → 用国服数据的版本；3）国服没有数据欧服有 → 用欧服数据。** 落到具体做法：

| 表 | 国服来源 | 欧服独有补缺（规则 3） | 总计 |
|---|---|---|---|
| `invtypes` | ESI types.jsonl/en（56,700 闭集，规则 2：shared id 以国服字段为准，英文名也取国服 types_en） | TQ SDE `types.jsonl` 中 836 个国服没有的 type（含 7 艘 published 舰船：Oracle Navy Issue / Naga Navy Issue / Talos Navy Issue / Tornado Fleet Issue / Akoman / Herald / Penitence） | **57,536**（published 29,857 = 国服 29,385 + 欧服 472） |
| `invgroups` | ESI groups_zh/en 语言包（1,651，含原 groups.json 英文名修正为 zh：如 4622 = 「巨像」） | TQ SDE `groups.jsonl` 中 23 个 group（如 5140 改装件同步器、5272 反应式护盾增强器、5151 势力战争先锋运载舰） | **1,674** |
| `invcategories` | ESI categories_zh/en（49） | 0（欧服无独有 category） | 49 |
| `dgmattribs` | ESI attributes.json（3,046） | TQ SDE `dogmaAttributes.jsonl` 66 个（含 displayName zh / unit / category） | **3,112** |
| `dgmtypeattribs` | ESI types 的 dogma_attributes（835,825） | 欧服独有 type 的 `typeDogma.jsonl` 属性（12,267） | **845,679** |
| `dgmeffects` | ESI effects.json（3,756） | TQ SDE `dogmaEffects.jsonl` 82 个（含 description en / published / isAssistance / isOffensive） | **3,838** |
| `dgmtypeeffects` | ESI types 的 dogma_effects（62,694） | 欧服独有 type 的 `typeDogma.jsonl` 效果（1,435） | **63,869** |
| `invmarketgroups` | ESI 市场树 2,164 节点（`markets/groups/*?language=zh|en` 重采；parent/name/desc 国服优先） | TQ SDE `marketGroups.jsonl` 13 个国服没有的节点 | **2,177** |
| `invtraits` | W 国服官方 wiki《船体加成》611 条人类文案（规则 2）+ 国服 dogma 合成 2 艘（规则 1） | TQ phobos `traits.0.json` 补 140 个 wiki 没收录的 type + wiki 船缺失的单行（数值须在国服系数集内；misc 段不过滤） | **753** |
| `mutaplasmids` 三表 | 国服无来源 | TQ SDE `dynamicItemAttributes.jsonl` 整表：441 个 mutaplasmid、2,308 条属性区间、6,030 个适用物品（全部 FK 闭合） | 441 / 2,308 / 6,030 |
| `alphaClones` | TQ 结构兜底（规则 1 无国服来源） | cloneGrades 4 族一致，取 ID=1 的 175 个技能（国服 types 中全部存在） | 1 / 175 |
| `implantsets` | ESI types_en 英文名正则（56 套） | — | 56 |

数据源文件（2026-12-15 新增）：

- `tq-sde/`：欧服 TQ SDE build 3820848（20261211T110725Z）全量关注表，经 `sde.evetech.net/tranquility/...` 拉取：
  `types.jsonl`(54,142) / `groups.jsonl`(1,634) / `categories.jsonl`(48) / `dogmaAttributes.jsonl`(2,938) / `dogmaEffects.jsonl`(3,515) / `dogmaUnits.jsonl`(60) / `marketGroups.jsonl`(2,127) / `metaGroups.jsonl`(15) / `cloneGrades.jsonl`(4) / `dynamicItemAttributes.jsonl`(441) / `typeDogma.jsonl`(27,386) / `typeBonus.jsonl`(704) / `traits.0.json`(704，pyfa phobos traits) / `blueprints/factions/races/icons` 等留档。
  版本：`buildNumber = 3820848`，`release = 20261211T110725Z`。
- `serenity-raw/esi/` 新增 6 个语言包（`?language=zh/en` 重采，修正旧 `groups.json`/`categories.json` 名称为英文的问题）：
  `groups_zh.json` / `groups_en.json`（1,650）、`categories_zh.json` / `categories_en.json`（49）、`marketgroups_zh.json` / `marketgroups_en.json`（2,156）、`market_group_ids.json`(2,156)。
- 中文名归一：`Colossal` / `Colossus` 的 zh 名统一为「**巨像**」（用户指定，覆盖 4622 组、3545/3574 市场组；`invgroups.name_zh` 已由旧 `Colossus` 修正为 `巨像`）。

**只用国服版本**：所有两边都有的 typeID 的数值、名称、发布状态、市场组、分组全部取国服 ESI/OLA（规则 2），
欧服 SDE 只进入规则 3 的国服缺口（836 个 type 及其 typeDogma 属性/效果、23 个 group、66 个 attribute、82 个 effect、13 个 marketgroup、52 个 traits）。

### 1.7 · 元分级三列：衍生型号菜单的取值口径（2026-12-16）

右键装备的「Variations」衍生型号菜单链路：
`gui/builtinContextMenus/itemVariationChange.py:38` → `Market.getVariationsByItems` → `eos/db/gamedata/queries.py:399`
用 `items_table.c.variationParentTypeID == itemid` 查变体；`display()` 第 40-41 行
`if len(self.mainVariations) < 2: return False` → 变体不足 2 个菜单直接不出现。
`getSubMenu()` 再用 `getMetaGroupByItem` 分组、`metaLevel` 组内排序 —— `metaGroupID` 空则全归「Tech I」。

**修复前**：`tools/serenity/stage_types.py:486` 在国服侧 `_build()` 里写死 `"variationParentTypeID": None`，
库里仅 48 行（全是欧服独有 type）有值 → 菜单整体消失，而 A/B/C 三组 23 项断言对这列一个字都没管。

**取值口径**（与 `stage_types.py` 文件头注释同源）：

| 列 | 优先级 | 依据 |
|---|---|---|
| `variationParentTypeID` | 欧服 `types.jsonl` 列（唯一源） | 国服 ESI / OLA 均无此字段 |
| `metaGroupID` | 欧服列 > OLA `metaGroupID`（船）> 国服 dogma 1692 | 见下 |
| `metaLevel` | 欧服列 > OLA `attributes[633]` > 国服 dogma 633 | 见下 |

**为何不用 dogma 优先**（实测，国服∩欧服 52,822 个共有 type）：

| 对比 | 一致 | 冲突 |
|---|---|---|
| 国服 dogma 1692 vs **欧服 dogma** 1692 | 2,997 | **0** |
| 国服 dogma 633 vs **欧服 dogma** 633 | 7,394 | 1 |
| 欧服**列** vs 欧服自己的 dogma 1692 | — | 193 |
| 欧服**列** vs 欧服自己的 dogma 633 | — | 174 |

国服 dogma 与欧服 dogma 同源，**两者之间不存在版本差**；冲突全部来自「列 vs dogma 属性」这个字段级差异。
欧服列与自己的 dogma 就有 193 处矛盾：1195 电容回充器 I 列=1(Tech I) dogma=0、
45544 屹立图克尔件 列=52(势力建筑) dogma=4(势力)。dogma 1692 全库仅 3,255 行有值、列有 13,789 行 ——
dogma 属性是稀疏遗留字段，0 表示「未设置」，**列才是现行权威，也是原版 pyfa 实际读的字段**：
`pyfa-src/db_update.py:163-208 processEveTypes()` 把 `fsd_built/types` 整行 `setattr` 进 `Item`，三列全取表列；
同文件 484-485 行的 `633` / `1692` 只是 replacements 查找时「比较属性时忽略」的黑名单，与数据来源无关。

**落库实测**：`variationParentTypeID` 4,836 行（闭合失败 0、自指 0）| `metaGroupID` 14,472 行
（欧服列 13,789 + OLA 23 + 国服 dogma 237，非法 0）| `metaLevel` 欧服列 8,204 + OLA 24 + 国服 dogma 613。
已发布模块（category 7）metaGroupID 覆盖率 4,012 / 4,283 = 93.7%（其余为 Tech I 基型，pyfa 归入「Tech I」组）。

**已知不足**：国服独有 type 3,390 个无欧服行可补，`variationParentTypeID` 必然缺失，
其衍生链无法还原（国服独有 type 里仅 1 个名称像变体：61908「原型火箭发射器II」）。

## 2. 中英双列的写入口径

pyfa 的 ORM 用 `eos.config.lang` 决定列名后缀（`translation_mapping`：`en → ""`、`zh → "_zh"`、`fr/_ja/_ko/_ru` 同理）。

| 列名 | 语言 | 本库数据来源 |
|---|---|---|
| 无后缀（`typeName` / `name` / `marketGroupName` / `metaGroupName`） | 英文 | A 的 `types_en.jsonl`、TQ 的 `name['en-us']` |
| `_zh`（`typeName_zh` / `name_zh` / …） | 中文 | A 的 `types.jsonl`（`?language=zh`）、B 的 `items_output`、TQ 的 `name['zh']` |
| `_fr` / `_ja` / `_ko` / `_ru` | 其他 | 全部 NULL（本版无来源，pyfa 回落英文） |

- `Item.name` 在 zh locale 下是 `synonym("typeName_zh")`，所以界面显示中文；`Item.typeName` 恒指英文列（代码里 `getPublicityByItem` 等按英文名匹配硬编码表，必须保留英文）。
- `Group.displayName` / `Category.displayName` 同理：`displayName` 走 locale 列（中文），`Group.name` 恒英文。
- 校验结果：`distinct typeName_zh` 非空 53,727 条（国服 52,543 + 欧服独有新名 1,184），与源并集 `distinct` 完全相等（差 0）；`typeName` 与 `typeName_zh` 空值各 0 行。
- 中文重名 3,669 行分布在 2,356 组内（涂装/变体/蓝图天然同名），属源数据固有，非损坏。

## 3. 已知降级项与 2026-12-15 修复项

| 项 | 实测量 | 影响 | 处置 |
|---|---|---|---|
| 市场分类名 | `invmarketgroups` 2,177 节点（22 个根；`hasTypes=1` 1,724 个） | 已从「宁静整表照搬」改为 **国服 ESI 市场树(2,156) + 欧服独有 21 节点**，中文分类名来自国服 `markets/groups` zh 接口 | 2026-12-15 修复；悬空 `parentGroupID` 0 |
| 突变质体 | `mutaplasmids` 441 / `mutaplasmidAttributes` 2,308 / `mutaplasmidItems` 6,030 | **已启用**（国服无来源，按规则 3 用欧服 `dynamicItemAttributes`），FK 全闭合 | 2026-12-15 修复 |
| 植入体套装 | `implantsets` 56 组 | 常用套装齐全 | 按 `processImplantSets` 同口径（组 300/1730 + published）聚合，Genolution 走特例 |
| 舰船加成 | `invtraits` 753 行 | **2026-12-23 起 = TQ zh（691）+ wiki 贴近切换（13）+ wiki 兜底（47）+ dogma 合成（2）**；国服已发布舰船 450 艘 100% 有词条 | **2026-12-16 修复浮窗 bug**（旧实现用 OLA 机器派生文案，浮窗全是 `-6.0% / 级` / `op=2 val=0.0`）；2026-12-22 主源切 TQ zh（wiki 快照停在 2025-12-04，跟不 3866423 的数值调整）；**2026-12-23 按国服 dogma 贴近度把 13 艘切回 wiki + 译名对齐 22 处**；校验项 C1–C4 守文案质量 |
| `iconID` / `graphicID` | iconID 非空 26236 / graphicID 非空 19962（共 57,536）| 图标缺，UI 走占位图；日志出 `Missing icon file: renders/*.png` WARNING | 资源包不随库分发，属预期 |
| `raceID` / `factionID` | raceID 非空 716 / factionID 非空 470 | 只有舰船/无人机等有 | 库中按源填写 |
| `metaLevel` / `metaGroupID` | metaLevel>0 6,651 行 / metaGroupID 非空 14,472 行 | — | **2026-12-16 修复**（见 §1.7）：欧服列为主源，OLA / 国服 dogma 兜底 |
| `variationParentTypeID` | 非空 4,836 行（闭合失败 0、自指 0） | 修复前国服侧全 NULL，右键「Variations」菜单整体消失 | **2026-12-16 修复**（见 §1.7） |
| `replacements` | 0 行 | — | 无来源 NULL |
| `dgmeffects` 的 modifiers | 不入库 | 无损失 | pyfa 按 `effectID` 硬编码 `EffectXXXX` 类算，从不读 modifiers（ADR-8） |
| 其他语言列 | `_fr/_ja/_ko/_ru` 全 NULL | 切到法语/日语/韩语/俄语会回落英文 | 本版只做中英双语 |
| Colossal/Colossus 中文名 | 组 4622「Colossus」→`巨像`；市场组 3545/3574→`巨像` | 已按用户要求统一 | 2026-12-15 修复 |

## 4. 对上游 pyfa 的修正清单（8 处 + 1 新增文件 + spec）

M1–M6 全部带 `PYFA-SERENITY` / `pyfa-serenity` 注释标记，可用 `grep -rn "PYFA-SERENITY\|pyfa-serenity" pyfa-src/` 一次列全（实测命中 7 个文件：config.py / configforced.py / eos/db/gamedata/queries.py / gui/mainFrame.py / pyfa.py / service/market.py / service/settings.py）。M7 走的是另一套标记 —— 改动行的注释直接写明根因（`# name 是 typeName_zh 的 synonym，zh 下与英文串比较恒为 False` 等），按行号定位即可。

### M1 · `pyfa-src/service/market.py:336-338` — 赛事船 `None` 崩溃

```python
# 原
grp.addItems = [self.getItem(i) for i in itemNames]
# 改
grp.addItems = [i for i in (self.getItem(i) for i in itemNames) if i is not None]
```

原因：`ITEMS_FORCEGROUP` 硬编码 53 个英文名（30 余艘 AT 赛事船 + 各类纪念船），`getItem` 按英文名精确匹配 `typeName`。实测 53 个名字里 **51 个命中、2 个零命中：`Herald`、`Penitence`**（AT22 奖励船，晨曦未发布）→ 返回 `None` → `grp.addItems` 含 None → `getItemsByGroup` 调 `getPublicityByItem(item)` 时 `item.typeName` 抛 `AttributeError: 'NoneType' object has no attribute 'typeName'`（`service/market.py:839`），调用链 `gui/shipBrowser.py:173 → service/market.py:749`，`shipBrowser.stage1` 直接崩，**整个 GUI 起不来**。这是本版唯一一个「不修就白屏」的改动。

`service/market.py:762` 的 `baseitms.update(i for i in forceditms if i is not None)` 是同类防护，作用于 `ITEMS_FORCEDMARKETGROUP`，与 M1 互补。

### M2 · `pyfa-src/eos/db/gamedata/queries.py:332-336` 与 `:361-365` — 中英双搜

```python
# searchItems：token 命中「中文名 OR 英文名」
nameMatch = or_(Item.name.like(token_safe, escape="\\"),
                items_table.c.typeName.like(token_safe, escape="\\"))
# searchItemsRegex：同一逻辑的正则版
tokenMatch = or_(Item.name.op('regexp')(token),
                 items_table.c.typeName.op('regexp')(token))
```

原因：zh locale 下 `Item.name` 是 `typeName_zh` 的同义词，原实现只查这一列 → 搜 `Rifter` 零结果、搜 `裂谷` 正常，中英不对称。加 `items_table.c.typeName`（英文列）OR 分支后双向都能命中。实测 `searchItems('Rifter')` 与 `searchItems('裂谷')` 各命中 100 条（`limit(100)`）。

注意 `getItem(str)` **未改**，仍按 `Item.typeName`（英文列）精确匹配 —— 这是上游设计，因为调用方（`ITEMS_FORCEPUBLISHED`、`ITEMS_FORCEGROUP`、EFT 导入）全部用英文名作 key。所以 `getItem('裂谷级')` 返回 `None` 是预期行为，中文入口是 `searchItems`。

### M3 · `pyfa-src/service/settings.py:565` 与 `:387` — 默认语言与服务器

```python
# LocaleSettings，原 "en_US"
DEFAULT = "zh_CN"
# EsiSettings.defaults，原 "Tranquility"
"server": "Serenity",
```

原因：默认值决定**首次启动**的界面语言与 ESI 服务器。`config.py:224` 的 `language = language or localeSettings.get('locale')` → `config.py:227` 的 `eos.config.set_lang(...)`，链路上唯一可控点就是 `LocaleSettings` 的 `locale` 默认值。`server` 决定 `cevemarket.py` 打 `login.evepc.163.com` 还是 `login.eve.ccpgames.com`。

> **旧配置覆盖（已修）**：默认值只对「没有任何用户配置」的首次启动生效。已有 `%USERPROFILE%\.pyfa\settings\localeSettings` 的用户里可能存着旧值 `en_US`（本机实测就是），会把默认值吃掉。为此新增 **M4**：`configforced.forceLanguage = "zh_CN"` + `config.py` 里 `forcedLanguage = getattr(configforced, "forceLanguage", None)`（`config.py:224`），在 `language` 为空时覆盖保存值，并让 `eos.config.set_lang` 跟随同一值（`config.py:232-235`）。优先级：命令行 `-i/--language` > `forceLanguage` > 保存值 > 默认值。实测已有旧配置的 `~/.pyfa` 启动后日志为 `Setting language to: zh_CN`。

> **版本不符的后果（实测澄清）**：`db_update.db_needs_update()` 先读 `staticdata/phobos/metadata.0.json` 拿源版本，读不到直接 `return None`（`db_update.py:48-56`），`pyfa.py:125` 的 `if db_needs_update() is True` 就不触发 `update_db()`。交付包里没有 `staticdata/` 目录，所以**自动重算被天然短路，`eve.db` 不会被 pyfa 覆盖**。`client_build` 写对的意义是 About 页版本号正确（`eos/db/__init__.py:81-86` 读它填 `config.gamedata_version`），不是防重算。

### M4 · `pyfa-src/configforced.py`（新增）+ `pyfa-src/config.py:223-235` — 强制中文语言

```python
# configforced.py
forceLanguage = "zh_CN"
# config.py（language 为空时覆盖保存值，eos 跟随同一值）
forcedLanguage = getattr(configforced, "forceLanguage", None)
if language is None and forcedLanguage:
    language = forcedLanguage
...
if forcedLanguage and language == forcedLanguage:
    eos.config.set_lang(forcedLanguage.split("_")[0])
```

原因：旧版 pyfa 残留的 saveddata 里 `localeSettings.locale = en_US`，会让新默认值失效（界面英文）。强制后开箱中文，`--language` 仍优先。同一文件还负责冻结态 `gameDB` 指向 exe 同级 `eve.db`（ADR-6）。

### M5 · `pyfa-src/pyfa.py:142-144` 与 `pyfa-src/gui/mainFrame.py:417-418` — 标题与关于页标识

- `pyfa.py`：默认窗口标题改为 `pyfa <version> - Python Fitting Assistant（晨曦数据版）`。
- `gui/mainFrame.py`：About 对话框 `info.Version` 追加一行 `数据来源: EVE 晨曦 (Serenity) ESI + 出谷 OLA + TQ 结构兜底`。

### M6 · `pyfa-src/service/port/esi.py` + `service/esiAccess.py` + `gui/esiFittings.py` — 导出装配到游戏 HTTP 500（2026-12-16）

**症状**：pyfa 里「Export fit to EVE」发出去，国服 ESI 返回 `HTTP 500`，状态栏只有一句 `HTTP 500 - Internal error`，无从判断原因。

**根因**：ESI 的 fittings 端点（GET 与 POST 都是）把 `flag` 定义成 **string enum**，pyfa 却一直发整数。

官方 spec（两服 enum 完全一致，43 项，GET/POST 同表）：

```
Cargo DroneBay FighterBay Invalid
HiSlot0..7  LoSlot0..7  MedSlot0..7
RigSlot0..2  ServiceSlot0..7  SubSystemSlot0..3
```

pyfa 用的整数（`INV_FLAGS` 11/19/27/92/125/164 + 5/87/158）是 EVE `invFlags` 的历史编号。**欧服服务端对整数宽容，国服不宽容** —— 上游 pyfa master 至今没改，所以这个 bug 只在国服炸。

真机实测（账号 90535116，逐个变量控制）：

| 请求体 | 结果 |
|---|---|
| `{"flag": 27}` + `data=`（pyfa 现状） | **500** `{"error":"Internal error","request_id":...,"sentry_id":...}` |
| `{"flag": "HiSlot0"}` + `data=` | **201** `{"fitting_id":20373396}` |
| `{"flag": 27}` + `json=` | **500** |

`data=` 还是 `json=`、有没有 `Content-Type` 都无关 —— **唯一变量是 flag 类型**。8 种 flag 字符串（`LoSlot0`/`MedSlot0`/`HiSlot0`/`RigSlot0`/`Cargo`/`DroneBay`/`SubSystemSlot0`/`ServiceSlot0`）逐个实测全部 201。

**同一 bug 的另一半（导入侧）**：国服 GET 返回的 flag 100% 是字符串（实测真实账号 158 条装配、3,000+ 个 item，无一例外），而 `importESI` 拿整数比较 —— `'Cargo' != 5`，货舱/无人机/舰载机全落进 `else` 分支去 `Module(item)` 然后被丢弃。日志里那几条 `Item can't be added to any slot (unknown item or just charge)` 就是它。

同一份真实 payload（`Roaming`，奥内罗斯级，5 Cargo + 2 DroneBay）跑修复前后对比：

| | 模块 | 货舱 | 无人机 |
|---|---|---|---|
| 修复前 | 15 | **0** | **0** |
| 修复后 | 15 | **5** | **2** |

也就是说**从游戏导入的装配一直缺货舱和无人机**，用户大概率以为那是正常行为。

**改动**：

1. `service/port/esi.py` 新增 flag 双向映射（`FLAG_ID_TO_NAME` / `FLAG_NAME_TO_ID` / `VALID_FLAG_NAMES` + `flagToName()` / `flagToId()` / `subsystemFlagName()` / `subsystemFlagId()`），与两服 spec enum **43/43 完全一致**（脚本校验过，差集为空）。
2. `exportESI` 全部 flag 改走 `flagToName()`；越界槽位（`flagToName` 返回 None）**跳过该条并记 warning**，而不是整单 500；`quantity <= 0` 的条目剔除（服务端会 520 `InvalidFittingDataInvalidQuantity`）。
3. `importESI` 先用 `flagToId()` 把字符串/整数**归一**再分派，`'Invalid'` 与未知 flag 按 spec 语义（"Entries placed in 'Invalid' will be discarded"）跳过；排序改用归一后的整数 —— 原来 `items.sort(key=lambda k: k['flag'])` 在 str/int 混排时会 `TypeError`。
4. `service/esiAccess.py`：`APIException.__str__` 补 `error` 键分支（原来只认 `error_description`/`message`，国服 500 的响应体走 `error` 键，结果日志里只剩裸 `HTTP Error 500`）；新增 `APIException.error` property 供调用方安全访问；`_after_request` 的 `resp.json()` 加 try/except（网关 502/504 常返 HTML，直接 `resp.json()` 会 ValueError 把状态码盖掉）；`post()` 显式声明 `Content-Type: application/json`。
5. `gui/esiFittings.py`：三处 `ex.response["error"]` 硬下标改走 `ex.error`（响应体无 `error` 键时原来会 KeyError 掩盖真因）；`ESIExceptionHandler` 新增 5xx 分支弹「Server Error」窗（原来 500 走 `else: raise ex` 冒给全局错误处理器，用户只看到崩溃）；出错时把实际 payload 记进日志。

**子系统槽的坑**：`subSystemSlot` 属性是 **1366**（不是直觉上的 1380 —— 1380 是 `fitsToShipType`），值域实测 125..129，映射 `SubSystemSlot{值-125}`。但 enum 里只有 `SubSystemSlot0..3`，**129 只被 16 个 "OLD …" 老子系统占用**（现行 T3 子系统值域是 125..128）。原代码 `int(module.getModifiedItemAttr("subSystemSlot"))` 直接当 flag 用，遇到老子系统会发 `SubSystemSlot4` → 服务端 500。`subsystemFlagName()` 把索引夹到 3 以内。

**越界 flag 也是 500**（与 int flag 同一个错误响应，容易混淆）：实测 `HiSlot8` / `LoSlot8` / `SubSystemSlot4` 全部 500。

**name / description 截断不是 bug**：`name[:47]+'...'`（len>50 才截）结果恒 ≤ 50、`notes[:397]+'...'`（len>400 才截）恒 ≤ 500，脚本验过 1..100 / 1..600 全区间合法，与 spec 的 `maxLength` 50 / 500 一致。

**验证**：新增 `tmp/gui_smoke_esi.py`（37 项断言，全过）—— E1 映射表 == 两服 spec enum、E2 双向转换与非法值、E3 子系统槽含 129 夹取、E4 真实国服 payload 走 `importESI`（货舱 5 / 无人机 2 非空）、E5 槽位递增映射、E6 越界拦截。既有 `smoke_check.py` 11/11、`gui_smoke_traits.py` 8/8 无回归。

**已知残留**：验证时在账号上建的 4 条测试装配（`vfy_normal` / `vfy_t3` / `vfy_old129` / `vfy_desc`，fitting_id 20373416–20373419）**删不掉** —— 国服 v1 DELETE 恒返 `500 Unhandled internal error`，而同一次会话里新建的装配（含 3 item 的）全部 204。差别是那 4 条由一个**已过期的 access token** 创建。需要在游戏内手动删除。

### M7 · `eos/effects.py:18627` / `:29671` + `eos/saveddata/fit.py:1698` / `:1745` + `eos/saveddata/module.py:317` — locale `.name` 误用（2026-12-17）

**症状**：辅助装甲维修器装填纳米体修复粘合剂后装甲维修只有 1 倍（应 3 倍）；脉冲波投射器最大射程没扣舰船 radius。

**根因**：`eos/db/gamedata/item.py:60` 的 `"name": synonym("typeName{}".format(eos.config.lang))` 让 `Item.name` 在中文版（`lang="_zh"`，本项目 `configforced.py` 强制 `zh_CN`）下返回 `invtypes.typeName_zh`（中文），而逻辑代码拿它与英文字面量比较 —— 恒为 `False`，分支永不进入。

**改动**（5 处 + 3 处中文注释）：

| 文件 | 行 | 改动 |
|---|---|---|
| `eos/effects.py` | 18626-18628 | `Effect5275` `fueledArmorRepair`：`module.charge.name` → `.typeName`；硬编码 `multiplier = 3` → `module.getModifiedItemAttr('chargedArmorDamageMultiplier') or 1` |
| `eos/effects.py` | 29670-29672 | `Effect6651` `shipModuleAncillaryRemoteArmorRepairer`（远程款）：同上 |
| `eos/saveddata/fit.py` | 1698 / 1745 | `afflictor.charge.name` → `.typeName` |
| `eos/saveddata/module.py` | 317 | `'burst projector' in self.item.name.lower()` → `self.item.typeName.lower()` |

倍率改读属性 `chargedArmorDamageMultiplier`（attr 1886）而不再写死 3 —— 深渊突变款（`mutaplasmid` 路径改写该属性）能跟着走，`or 1` 兜住属性缺失/为 0。脉冲波投射器**不能**改用 group 判定：40700 / 41350 / 47068 三个超武同属该 group 且同样带 `maxRange`，但不该扣 radius。

**验证**：新增 `tmp/gui_smoke_ancillary.py`（11 节 102 项，失败 0）。脚本 STDOUT 只输出 `typeName`、不含任何 locale 字段，故 **zh 跑与 en 跑 stdout 字节级一致**（两侧均 9,065 B / 148 行 / sha256 `a8538036febd04699e66630a668b7456ed8de89171658d271c7155bf70a9c3d9`）—— 这个一致性就是修复 locale 无关的证据；locale 相关的根因证据写 STDERR。节 0 preflight 守护「当前 locale 环境是否真实生效」（坏 import 顺序下 `set_lang` 成 no-op、`deliverables/07` 那 10 类 `.name` 缺陷被掩盖），不是守护「本轮修复是否正确」—— 5 处修复读恒定英文列 `typeName`，结构上不依赖 import 顺序。既有 `smoke_check.py` 11/11、`gui_smoke_esi.py` 37/37、`gui_smoke_traits.py` 8/8、`gui_smoke_variations.py` 5 件全过、`validate_db.py` 27/27 无回归。

**包内核验**：PyInstaller `CArchiveReader` → `PYZ.pyz`（2,092 模块）解出 code object，`dis` 逐函数查 —— 四个改动函数全部命中 `Nanite Repair Paste` / `chargedArmorDamageMultiplier` / `burst projector` / `typeName`，且 `LOAD_ATTR` 清单已无 `name`。

**本轮未修的同源缺陷**（本轮 5 处已修完验证通过，**不在遗留清单里**）。遗留按影响排三档：

**#1 · `eos/saveddata/module.py:318` + `:353`** —— detached module 读 `maxRange` 的类级别既有脆弱性。
`:318` 是 `maxRange` property 内的 `self.owner.ship.getModifiedItemAttr("radius")`，`:353` 是
`missileMaxRangeData` 内的同源解引用（**本轮未碰**）。**已定案维持现状、不加防御**，三条依据：
① en 下 ORIG 与 FIXED 都抛 `AttributeError`，加 `if self.owner and self.owner.ship:` 会让 en
从抛异常变成**返回未扣减的错值**（行为净变化、方向往静默错值）；
② `gui/builtinViewColumns/maxRange.py:61` 用 `hasattr`（Python 3 只吞 `AttributeError`），
detached 27678 实测 `hasattr=False` / fallback `500000.0` —— GUI 视图列这条路原本就已经是静默错值，
加防御只会把 `graphs/`、`efs.py` 那些不用 `hasattr` 的调用方也变成静默错值；
③ `None` 语义无正确答案（返回未扣减值 = 复刻已判定为错的错值；返回 `None` = 让
`graphs/data/fitEwarStats/getter.py` 那 **15 处** `mod.maxRange or 0` 静默变 0）。
性质是**类级别既有脆弱性，非本轮回归**（`:353` 导弹发射器 8027 在 zh / en 下**都**抛，行为一致、不依赖 locale）。
受影响面精确 **15 个模块**：实测 30 个 `typeName` 匹配项里 15 个可构造成 `Module`
（9 款 T1/T2 + 6 款 Standup），另 15 个是蓝图/技能，**在构造函数阶段**就被
`ValueError: Passed item is not a Module` 拦掉（比 `if maxRange:` 守卫早一道）；
「可构造但无 `maxRange`」这一档实测**为空**，无中间态。

**#2 · import-order 隐性前提** —— `eos/config.py` 的 `set_lang` 必须先于 `import eos.db`，
`item.py:60` 的 `name` synonym 在 import 时就绑定到 `typeName{lang}` 列，进程内后续改 lang 不会重新绑定。
`pyfa-src/tests/` 下**无任何守护这条顺序的测试**（`tests/test_locale/` 是文件系统编码测试，与此无关），
`tmp/` 下探针都不进 CI —— 纯人工约定。真实 app 流程安全（`defPaths()` 之前四条 import 逐条走查全部干净）。
**后果不是「修复失效」而是「掩盖」**：5 处修复读 `Item.typeName`（English 列，结构上不依赖 lang），
坏顺序下数值仍全对；真实影响是**显示层静默退回英文 + `deliverables/07` 那 10 类已知缺陷集体不可复现**
（坏顺序下 `.name` 返英文，所有 `.name == '<英文字面量>'` 的缺陷开始正常工作，
下一个人若顺序写错去验证遗留清单会得到「全部正常」的假结论）。
**正面结论**：修复方向本身鲁棒 —— 将来按同一口径把别的 `.name` 缺陷改成 `.typeName`，同样免疫 import 顺序。

**#3 · `deliverables/07-locale-name缺陷分析.md` 已列的 10 类**（含 2 个 P0：`projectedView.py:170`
装配含投射无人机即崩 `ValueError`；`service/port/xml.py` 12 处 XML 往返断裂）+ 本轮实测补到的三处：

| 位置 | 现象 |
|---|---|
| `gui/builtinContextMenus/envEffectAdd.py:157` | zh 下「Metaliminal Storm」子菜单全空，4 个 pattern 对中文信标名 0 命中（Electrical/Plasma 的 `msgstr` 为空，Exotic/Gamma 译名与实际信标名不匹配）—— 翻译数据缺失，补 `lang.po` 而非改代码 |
| `graphs/data/fitApplicationProfile/calc/launcher.py:404` | zh 下 1039/1039 弹药 `getDominantDamageType` 恒返 `'unknown'`，导弹伤害类型 tie-break 完全退化 |
| `eos/saveddata/ship.py:129` | zh 下蛇鹈级（89807）拿不到三个战术模式 —— **已在 07 报告 §2.2.8，不单列第 4 条**。守卫入口是 **`__getModeItems`**（`ship.py:123-129`，走 `_Ship__getModeItems`），不是 `validateModeItem`（`:103`，签名 `(self, item, owner=None)`，只消费 `__modeItems`）。实测 zh 下 `group!=TD=True` / `name!=Anhinga=True` → 恒 return None；`lang=''` 下返回 3 个 mode；34317 忏悔者级 / 89808 贼鸥级走 `group.name` 分支不受影响。`ship.py` 与上游 `tmp/orig_check/Pyfa-master/eos/saveddata/ship.py` 逐字节相同，非本轮回归 |

**顺带一条 locale-safe 结论**：`eos/` 下 `.group.name` / `.category.name` 共 **572 处**
（549 + 23，去注释与字符串后按 token 精确计数）**全部安全**，不是隐患面 ——
`eos/db/gamedata/group.py:36-41` 的 synonym 挂在 `displayName` 上
（`"displayName": synonym("name{}".format(eos.config.lang))`），`name` 是普通 Column。


### M8 · 遗留 10 类 locale 缺陷 + detached maxRange + 增效剂入口（2026-12-17）

v6 遗留的 10 类 `.name` 误用（07 报告 §2.2）全部换 `typeName` / `marketGroupName`，另加 detached
module 崩溃守卫与市场「加到增效剂」入口。逐处：

| 文件 | 行 | 改动 |
|---|---|---|
| `gui/builtinAdditionPanes/projectedView.py` | 165-175 | `droneSort`：`marketGroup.name` → `marketGroupName`；不在 `DRONE_ORDER` 的排最后（复合无人机不再抛 `ValueError`）；`metaGroup` 为 None 时不访问 `parent` |
| `service/port/xml.py` | 292/293/325/347/357-360/366/376/380-382 | 导出侧 8 处 `.name` → `.typeName`（ship/module/charge/drone/fighter/cargo/mutant base/mutaplasmid）；XML 往返恢复 |
| `gui/builtinContextMenus/fitPilotSecurity.py` | 25 | `fit.ship.name` → `fit.ship.item.typeName` |
| `gui/builtinContextMenus/cargoAddAmmo.py` | 28/37 | `marketGroup.name` → `marketGroupName`（探针加货 8 恢复） |
| `graphs/data/fitApplicationProfile/calc/charges.py` | 94/98/102 | `charge.name` → `charge.typeName`（navy 档不再丢弹药） |
| `service/market.py` | 371/601/602/618/619/644/645/697/698/686/687/711 | 强制元分组/市场分组/parent/反向表/植入体限流器全换 `typeName` |
| `eos/saveddata/ship.py` | 129/136 | 蛇鹈级守卫与 `startswith` 换 `typeName`（模式项恢复 3 个） |
| `service/ammo.py` | 153/155/159/161/163 | 采矿晶体排序换 `charge.typeName`（字面量仍上游 `' A '` / `' B '` / `' C '`） |
| `eos/db/gamedata/queries.py` | 380-392 | `searchSkills` 加 `or_` 双列（`Item.name` + `typeName`），英文关键词可搜技能 |
| `graphs/data/fitApplicationProfile/calc/launcher.py` | 404 | `getDominantDamageType(charge.name)` → `charge.typeName` |
| `eos/saveddata/module.py` | 315-320 / 350-355 | `maxRange` 与 `missileMaxRangeData` 加 `owner is not None and owner.ship is not None` 守卫 |
| `gui/builtinContextMenus/boosterAdd.py` | 新建 | 市场上下文右键增效剂 → 「添加…到增效剂」，提交 `GuiAddBoosterCommand` |
| `gui/builtinContextMenus/__init__.py` | 35 | 注册 `boosterAdd` |
| `locale/zh_CN/LC_MESSAGES/lang.po` | 901-963/2431 | 补 11 条译文：ProjectedEffectManipulation 的 9 个 pattern + Metaliminal Storm + Add {} to Boosters（`lang.mo` 重编译 56,163 B） |

**环境效果子菜单（envEffectAdd）属翻译数据缺失，未改代码**：`getEffectBeacons` 用 `_t()` 的 pattern
`re.search` 中文信标名；原 zh.po 的 4 个 pattern 为空或译名对不上。补译文后 `超阈限风暴` 子菜单
出 4 个子组 × 2 项 = 8 个金属风暴信标。

**验证**：`tmp/gui_smoke_locale_cleanup.py` 14 节 33 项全绿（zh/en 双跑 exit 0）；全部既有 smoke 回归绿。

### 其他源码改动（非行为修正）

- `pyfa-src/pyfa.spec`（改）：`configforced` 列入 hiddenimports；`eve.db` 作为 datas 拷进包后再由 `build_exe.py` 外置到 exe 同级。
- `pyfa-src/locale/*/LC_MESSAGES/lang.mo`：构建产物（9 个），由 `build_exe.py` 打包前调 `scripts/compile_lang.py` 生成；仓库只带 `.po`。

## 5. 采集与重建命令

### 现状：原始数据已离线落盘

`serenity-raw/esi/`、`serenity-raw/ola/jsonl/`、`tq-struct/`、`tq-sde/` 四份输入均已在仓库，**本版不需要联网**。`tools/serenity/fetch_serenity.py` 未随本版提供（方案里列为可选升级通道），重采需自行实现。

### 重采配方（自行实现时照此拉）

```bash
# A · ESI 列表（翻页到空页为止）
curl -s "https://ali-esi.evepc.163.com/latest/universe/types/?page=1"       # 57 页 × 1000
curl -s "https://ali-esi.evepc.163.com/latest/universe/groups/"             # 1,650
curl -s "https://ali-esi.evepc.163.com/latest/universe/categories/"         # 49
curl -s "https://ali-esi.evepc.163.com/latest/dogma/attributes/"            # 3,039
curl -s "https://ali-esi.evepc.163.com/latest/dogma/effects/"               # 3,738
# A · 逐 type 详情（dogma_attributes / dogma_effects 只在这里，列表端点没有）
curl -s "https://ali-esi.evepc.163.com/latest/universe/types/587/?language=zh"   # 中文字段
curl -s "https://ali-esi.evepc.163.com/latest/universe/types/587/?language=en"   # 英文字段
```

注意事项（都是踩过的坑）：

1. `types` 列表端点**不含** `dogma_attributes`/`dogma_effects`，必须逐 ID 打详情端点，否则 `dgmtypeattribs` 少 80 万行。
2. 中文名必须带 `?language=zh`，不带时返回英文。
3. `groups.json` / `categories.json` 的 `name` 字段即便带 `?language=zh` 也可能是英文（本版实测如此）→ 中文名从 TQ `name['zh']` 取。
4. 落盘格式：一行一个完整对象（jsonl，UTF-8），`types.jsonl` / `types_en.jsonl` 按 `type_id` 升序，便于 B9 断言对账。
5. B 与 TQ 用来源方原始导出，保持文件名与目录结构不变，`build_serenity_db.py` 按固定名读取。

### 重建三步

```bash
python tools/serenity/build_serenity_db.py --esi-dir serenity-raw/esi --ola-dir serenity-raw/ola/jsonl --tq-dir tq-struct --tq-sde-dir tq-sde --wiki-dir serenity-raw/wiki --out pyfa-src/eve.db --pyfa-src pyfa-src
python tools/serenity/validate_db.py --db pyfa-src/eve.db --pyfa-src pyfa-src --report deliverables/validation-report.md --esi-dir serenity-raw/esi --ola-dir serenity-raw/ola/jsonl --tq-dir tq-struct --wiki-dir serenity-raw/wiki --log tools/serenity/build.log
python tools/serenity/smoke_check.py --db pyfa-src/eve.db --pyfa-src pyfa-src --exe-dir deliverables/pyfa-serenity-2.71.0-win --report deliverables/smoke-report.txt
python tools/serenity/build_exe.py --pyfa-src pyfa-src --db pyfa-src/eve.db --out-dir deliverables --name pyfa-serenity-2.71.0-win --clean
```

`--wiki-dir` 可省（缺省 = `--esi-dir` 的兄弟目录 `wiki`）。`invtraits` 阶段实现在 `tools/serenity/stage_traits.py`，
取代已删除的 `stage_struct.stage_invtraits`（旧实现把 OLA 机器派生文案写进 `traitText`）。
校验已扩到 A1–A7 + B1–B12 + **C1–C4**（C 组为 2026-12-16 新增的加成文案质量断言，
旧 19 项对文案内容一个字都没管，这是 bug 能一路全绿的原因）。

换数据版本时改三处版本号：`tools/serenity/build_serenity_db.py` 的 `CLIENT_BUILD`、本文档 §1 的 build 号、`deliverables/README.txt` 的版本行。

## 6. 许可与合规

- **ESI（A）**：网易晨曦公开 API，无需认证的只读端点，按 CCP/网易公开数据使用惯例取用，本项目不重分发原始响应以外的内容。
- **客户端 SDE（B）**：CCP 客户端随附静态数据（`eve_local_sde` 解包）。数据版权归 CCP hf；本项目仅将其转换为 pyfa 可消费的 SQLite 结构，用于个人装配模拟，不对外售卖。
- **TQ 结构表**：同上，仅借用结构（市场树/单位/元分级名称），不参与数值计算。
- **晨曦 WIKI（W）**：bilibili 晨曦 WIKI `MediaWiki:船体加成.json` 的公开数据页，取用其加成文案作为 `invtraits` 人类文案主源。
- **pyfa 本体**：LGPL-2.1（`pyfa-src/LICENSE`），本版为修改分发，修改点已在 §4 全部列出，可据此回溯。
- `eve.db` 内不含任何账号、角色、资产数据 —— 只有静态物品定义。
