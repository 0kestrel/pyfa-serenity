# validation-report

- 生成时间: 2026-12-23 07:01:27
- DB 路径: `C:\Users\Administrator\WorkBuddy\2026-12-14-22-18-11\pyfa-src\eve.db`
- DB 大小: 89858048 字节 (85.70 MiB)
- 耗时: 16.31s
- Python: 3.13.14
- pyfa-src 版本: v2.71.0（C:\Users\Administrator\WorkBuddy\2026-12-14-22-18-11\pyfa-src）
- ESI 目录: `C:\Users\Administrator\WorkBuddy\2026-12-14-22-18-11\serenity-raw\esi`
- OLA 目录: `C:\Users\Administrator\WorkBuddy\2026-12-14-22-18-11\serenity-raw\ola\jsonl`
- TQ 目录: `C:\Users\Administrator\WorkBuddy\2026-12-14-22-18-11\tq-struct`

## 实现口径

- **三原则合并（2026-12-15 用户拍板）**：1) 国服有、欧服没有 → 国服；2) 两边都有 → 用国服版本；3) 国服没有、欧服有 → 欧服（TQ SDE build 3820848）。诸表行数为 国服 + 欧服独有 的并集：invtypes 57,536（国服 56,700 + 欧服独有 836）、invgroups 1,674（1,651 + 23）、dgmattribs 3,112（3,046 + 66）、dgmeffects 3,838（3,756 + 82）、invmarketgroups 2,177（2,164 + 13）、dgmtypeattribs 845,679、dgmtypeeffects 63,869、invtraits 753、mutaplasmids 441（国服无此数据，整表来自欧服）。
- **B7/B8**：任务卡字面是「DB 行数 == Σ len(dogma_attributes)」。`dgmtypeattribs` / `dgmtypeeffects` 主键为 `(typeID, attributeID)` / `(typeID, effectID)`，重复条目会被去重，字面口径必然不等。故按「DB 行数 == Σ 去重后的 distinct 对数（国服 + 欧服独有 typeDogma）」判定，同时把 Σ 与重复对数列在备注里。
- **A5**：`reqskills` 是 JSON 文本、key 为字符串，SQLite JSON 函数不可靠 → Python 解 JSON 求 skillID 并集后与 `invtypes.typeID` 取差集；解析失败的行计入 `parse_error` 计数但不判失败。
- **B9**：源派生断言——`DB distinct typeName_zh 非空 == 并集（国服 + 欧服独有新增）distinct 非空 zh 名`（差 0 才 PASS）。欧服独有 type 的 zh 名缺失时回退英文名；英文名恰为 Colossal/Colossus 时统一译为「巨像」（用户指定）。
- **A7**：任务卡 A7 为附加项，合并四路悬空（dgmtypeattribs / dgmtypeeffects / invtraits 的 typeID，以及 invmarketgroups 自引用父节点），四项之和 > 0 即 FAIL，分项值写在备注。
- **B10**：`typeName` 与 `typeName_zh` 各自独立计数，两条都必须为 0；空值判定含 NULL 与 `''`。
- **B11**：任务卡要「无重名」。构建期对重名 effect 做加后缀改名（见构建日志），校验只断言最终库无重名。
- **C 组（2026-12-15 补）**：加成浮窗 bug 修复后的文案质量断言。旧实现（`stage_struct.stage_invtraits`）让国服 OLA 的机器派生文案覆盖官方人类文案，浮窗里全是 `-6.0% / 级`、`op=2 val=0.0` 这类 dogma 摘要，而 A/B 两组 19 项断言对文案内容一个字都没管，所以 bug 能一路全绿。现改由 `stage_traits.py` 重建：主源 = 国服官方 wiki《船体加成》人类文案，补源 = 欧服 TQ traits，数值以国服 ESI dogma 为权威校正；wiki 与 TQ 都没有的国服独有船按 dogma 合成词条。
- **C1**：机器串指纹 `op=` / `val=` / `/ 级` / `bonusCoeff` / `modifying_attribute`，zh 与 en 两列都查。
- **C3**：源派生断言——以 OLA `ships_output.jsonl` 的国服已发布舰船为分母，`invtraits` 必须全覆盖。
- **C4**：91901 抹香鲸级 / 98842 ★弥米尔级 是国服独有且 wiki 快照（2025-12-04）早于上线的船，官方文案页未收录，词条由国服 dogma（effect modifier 的 `modifying_attribute_id` → 船体属性值）合成。
- **D 组（2026-12-16 补）**：右键「Variations」衍生型号菜单依赖的元分级三列。`eos/db/gamedata/queries.py:getVariations` 靠 `variationParentTypeID == itemid` 查变体，`gui/builtinContextMenus/itemVariationChange.py:38-41` 拿不到 2 个以上变体直接 `return False`，菜单整体不出现；`getSubMenu` 又靠 `getMetaGroupByItem` 分组，metaGroupID 空则全归「Tech I」。修复前 `stage_types.py` 把 `variationParentTypeID` 写死 `None`，库里只有 48 行（全是欧服独有 type）有值，而 A/B/C 三组 23 项断言对这列一个字都没管 —— 与 C 组是同一类漏检。
- **D 组取值口径**：原版 pyfa 的 `processEveTypes()`（`pyfa-src/db_update.py:163-208`）把 `fsd_built/types` 整行 `setattr` 进 `Item`，三列**全部取 types 表列**；`db_update.py:484-485` 的 `633`/`1692` 只是 replacements 查找时「比较属性时忽略」的黑名单，与数据来源无关。国服 ESI 的 types 端点不含这三列，故按规则 3 用欧服列补，优先级 = 欧服列 > OLA `metaGroupID`（国服独有船唯一来源）> 国服 dogma 兜底。
- **D 组为何不用 dogma 优先**：实测国服 dogma 1692 与**欧服 dogma** 1692 是 2,997 同 / **0 异**，633 是 7,394 同 / 1 异 —— 国服 dogma 与欧服 dogma 同源，不存在版本差；而欧服**列**与欧服自己的 dogma 有 193 处（1692）/ 174 处（633）矛盾（1195 电容回充器 I 列=1 dogma=0、45544 屹立图克尔件 列=52 势力建筑 dogma=4 势力）。dogma 1692 全库仅 3,255 行有值、列有 13,789 行 —— dogma 属性是稀疏遗留字段，0 表示「未设置」，列才是现行权威。按 dogma 优先会把 45544 这类结构件错判成普通势力件。

## 数据源

| 文件 | 行数 | 实际路径 |
|---|---|---|
| `types.jsonl` | 56700 | `C:\Users\Administrator\WorkBuddy\2026-12-14-22-18-11\serenity-raw\esi\types.jsonl` |
| `types_en.jsonl` | 56700 | `C:\Users\Administrator\WorkBuddy\2026-12-14-22-18-11\serenity-raw\esi\types_en.jsonl` |
| `groups.json` | 1651 | `C:\Users\Administrator\WorkBuddy\2026-12-14-22-18-11\serenity-raw\esi\groups.json` |
| `categories.json` | 49 | `C:\Users\Administrator\WorkBuddy\2026-12-14-22-18-11\serenity-raw\esi\categories.json` |
| `attributes.json` | 3046 | `C:\Users\Administrator\WorkBuddy\2026-12-14-22-18-11\serenity-raw\esi\attributes.json` |
| `effects.json` | 3756 | `C:\Users\Administrator\WorkBuddy\2026-12-14-22-18-11\serenity-raw\esi\effects.json` |
| `ships_output.jsonl` | 450 | `C:\Users\Administrator\WorkBuddy\2026-12-14-22-18-11\serenity-raw\ola\jsonl\ships_output.jsonl` |
| `items_output.jsonl` | 29385 | `C:\Users\Administrator\WorkBuddy\2026-12-14-22-18-11\serenity-raw\ola\jsonl\items_output.jsonl` |
| `groups.0.json` | 1634 | `C:\Users\Administrator\WorkBuddy\2026-12-14-22-18-11\tq-struct\fsd_built\groups.0.json` |
| `categories.0.json` | 48 | `C:\Users\Administrator\WorkBuddy\2026-12-14-22-18-11\tq-struct\fsd_built\categories.0.json` |
| `marketgroups.0.json` | 2127 | `C:\Users\Administrator\WorkBuddy\2026-12-14-22-18-11\tq-struct\fsd_built\marketgroups.0.json` |
| `metagroups.0.json` | 15 | `C:\Users\Administrator\WorkBuddy\2026-12-14-22-18-11\tq-struct\fsd_built\metagroups.0.json` |
| `dogmaunits.0.json` | 60 | `C:\Users\Administrator\WorkBuddy\2026-12-14-22-18-11\tq-struct\fsd_built\dogmaunits.0.json` |
| `dogmaattributes.0.json` | 2938 | `C:\Users\Administrator\WorkBuddy\2026-12-14-22-18-11\tq-struct\fsd_built\dogmaattributes.0.json` |
| `dogmaeffects.0.json` | 3515 | `C:\Users\Administrator\WorkBuddy\2026-12-14-22-18-11\tq-struct\fsd_built\dogmaeffects.0.json` |
| `clonegrades.0.json` | 4 | `C:\Users\Administrator\WorkBuddy\2026-12-14-22-18-11\tq-struct\fsd_lite\clonegrades.0.json` |
| `groups_zh.json` | 1651 | `C:\Users\Administrator\WorkBuddy\2026-12-14-22-18-11\serenity-raw\esi\groups_zh.json` |
| `groups_en.json` | 1651 | `C:\Users\Administrator\WorkBuddy\2026-12-14-22-18-11\serenity-raw\esi\groups_en.json` |
| `categories_zh.json` | 49 | `C:\Users\Administrator\WorkBuddy\2026-12-14-22-18-11\serenity-raw\esi\categories_zh.json` |
| `categories_en.json` | 49 | `C:\Users\Administrator\WorkBuddy\2026-12-14-22-18-11\serenity-raw\esi\categories_en.json` |
| `marketgroups_zh.json` | 2164 | `C:\Users\Administrator\WorkBuddy\2026-12-14-22-18-11\serenity-raw\esi\marketgroups_zh.json` |
| `marketgroups_en.json` | 2164 | `C:\Users\Administrator\WorkBuddy\2026-12-14-22-18-11\serenity-raw\esi\marketgroups_en.json` |
| `tq-sde/types.jsonl` | 54142 | `C:\Users\Administrator\WorkBuddy\2026-12-14-22-18-11\tq-sde\types.jsonl` |
| `tq-sde/typeDogma.jsonl` | 27386 | `C:\Users\Administrator\WorkBuddy\2026-12-14-22-18-11\tq-sde\typeDogma.jsonl` |
| `tq-sde/dogmaAttributes.jsonl` | 2938 | `C:\Users\Administrator\WorkBuddy\2026-12-14-22-18-11\tq-sde\dogmaAttributes.jsonl` |
| `tq-sde/dogmaEffects.jsonl` | 3515 | `C:\Users\Administrator\WorkBuddy\2026-12-14-22-18-11\tq-sde\dogmaEffects.jsonl` |
| `tq-sde/marketGroups.jsonl` | 2127 | `C:\Users\Administrator\WorkBuddy\2026-12-14-22-18-11\tq-sde\marketGroups.jsonl` |
| `tq-sde/traits.0.json` | 704 | `C:\Users\Administrator\WorkBuddy\2026-12-14-22-18-11\tq-sde\traits.0.json` |
| `tq-sde/dynamicItemAttributes.jsonl` | 441 | `C:\Users\Administrator\WorkBuddy\2026-12-14-22-18-11\tq-sde\dynamicItemAttributes.jsonl` |
| `wiki/hull_bonus.json` | 675 | `C:\Users\Administrator\WorkBuddy\2026-12-14-22-18-11\serenity-raw\wiki\hull_bonus.json` |

## A 组 · 引用闭合

| 编号 | 断言 | 期望 | 实测 | 结果 | 备注 |
|---|---|---|---|---|---|
| A1 | invtypes.groupID 非空 ∈ invgroups | 0 | 0 | PASS |  |
| A2 | invtypes.marketGroupID 非空 ∈ invmarketgroups | 0 | 0 | PASS |  |
| A3 | dgmtypeattribs.attributeID ∈ dgmattribs | 0 | 0 | PASS |  |
| A4 | dgmtypeeffects.effectID ∈ dgmeffects | 0 | 0 | PASS |  |
| A5 | invtypes.reqskills 的 skillID ∈ invtypes | 0 | 0 | PASS | 含 reqskills 行 10939 / distinct skill 481 / parse_error 0（不计失败） |
| A6 | dgmattribs.unitID 非空 ∈ dgmunits | 0 | 0 | PASS |  |
| A7 | 子表 typeID / marketgroups.parentGroupID 闭合 | 0 | 0 | PASS | dgmtypeattribs=0 dgmtypeeffects=0 invtraits=0 invmarketgroups=0 |

## B 组 · 数量与质量

| 编号 | 断言 | 期望 | 实测 | 结果 | 备注 |
|---|---|---|---|---|---|
| B1 | invtypes 行数 | 57536 | 57536 | PASS | 国服 56700 + 欧服独有 836（规则 3） |
| B2 | invtypes.published=1 | 29857 | 29857 | PASS | 国服 29385 + 欧服独有 published 472 |
| B3 | dgmattribs 行数 | 3112 | 3112 | PASS | 国服 3046 + 欧服独有 66 |
| B4 | dgmeffects 行数 | 3838 | 3838 | PASS | 国服 3756 + 欧服独有 82 |
| B5 | invgroups 行数 | 1674 | 1674 | PASS | 国服 1651 + 欧服独有 23 |
| B6 | invcategories 行数 | 49 | 49 | PASS |  |
| B7 | dgmtypeattribs = Σ ESI dogma_attributes(去重对) | 845679 | 845679 | PASS | 并集 Σ=845679（国服+欧服独有 836 个 type），去重对数=845679，重复对=0，DB=845679；实现口径：(typeID,id) 主键去重 |
| B8 | dgmtypeeffects = Σ ESI dogma_effects(去重对) | 63869 | 63869 | PASS | 并集 Σ=63869（国服+欧服独有 836 个 type），去重对数=63869，重复对=0，DB=63869；实现口径：(typeID,id) 主键去重 |
| B9 | distinct typeName_zh 非空 | 53733 | 53733 | PASS | 并集 distinct zh 名=53733（含 Colossal/Colossus→巨像 归一）；DB=53733，差=0 |
| B10 | typeName / typeName_zh 空名数 | 0 / 0 | 0 / 0 | PASS | 顺序：typeName / typeName_zh（空含 NULL 与 ''） |
| B11 | dgmeffects.effectName 重名 | 0 行 | 0 | PASS |  |
| B12 | metadata 三键 + schema_version | 三键齐全 & schema_version=4 | 4 | PASS | 三键齐全，schema_version=4 |

## C 组 · 加成文案质量

| 编号 | 断言 | 期望 | 实测 | 结果 | 备注 |
|---|---|---|---|---|---|
| C1 | invtraits 无 dogma 机器串（op= / val= / / 级） | 0 处 | 0 | PASS | 浮窗文案来源已核：wiki 人类文案主源 + TQ 官方 traits 补 + dogma 合成 |
| C2 | invtraits.traitText_zh 非空 | 0 行 | 0 | PASS | invtraits 共 753 行 |
| C3 | 国服已发布舰船加成覆盖率 | 100%（450） | 450 / 450 | PASS | 国服已发布舰船 450 艘全部有加成词条 |
| C4 | 国服独有船加成词条（91901 / 98842） | 2 / 2 | 2 / 2 | PASS | 91901 抹香鲸级 / 98842 ★弥米尔级 词条由国服 dogma 合成（wiki 快照早于上线，官方文案页未收录） |

## D 组 · 衍生型号元分级

| 编号 | 断言 | 期望 | 实测 | 结果 | 备注 |
|---|---|---|---|---|---|
| D1 | variationParentTypeID 闭合且不自指 | 0 | 0 | PASS | 无悬空、无自指 |
| D2 | variationParentTypeID 源派生覆盖率 | 4797 | 4797 / 4797 | PASS | 国服∩欧服共有 type 里 4797 个有父节点的行全部落库；库内合计 4836 行有父 |
| D3 | metaGroupID ∈ invmetagroups | 0 | 0 | PASS |  |
| D4 | 已发布模块 metaGroupID 覆盖率 >= 90% | >= 90% | 4012 / 4284 = 93.7% | PASS | 已发布模块 4284 个，其中 4012 个有元分组（其余为 Tech I 基型，pyfa 菜单归入「Tech I」组） |

## 构建期丢弃统计

来源：`tools/serenity/build.log` 最后一次 run。

```text
[2026-12-23 06:59:59] run start out=C:\Users\Administrator\WorkBuddy\2026-12-14-22-18-11\pyfa-src\eve.db stages=init,dgmunits,invmetagroups,invmarketgroups,invcategories,invgroups,invtypes,dgmattribs,dgmtypeattribs,dgmeffects,dgmtypeeffects,invtraits,alphaclones,implantsets,muta,metadata
[2026-12-23 07:00:03] dgmunits rows=60 src=C:\Users\Administrator\WorkBuddy\2026-12-14-22-18-11\tq-struct\fsd_built\dogmaunits.0.json（description 无 ORM 列，已丢弃）
[2026-12-23 07:00:03] invmetagroups rows=15 src=C:\Users\Administrator\WorkBuddy\2026-12-14-22-18-11\tq-struct\fsd_built\metagroups.0.json（description/iconID/color 无 ORM 列，已丢弃）
[2026-12-23 07:00:09] invmarketgroups rows=2177 国服=2164 欧服独有新增=13 悬空父节点置 NULL=0 [] hasTypes=1724
[2026-12-23 07:00:09] stage_invcategories rows=49 src=49 en_fallback=[] names_src=esi_zh/en
[2026-12-23 07:00:09] stage_invgroups rows=1674 src=1674 tq_only_added=23 en_fallback=0 bad_category=0 names_src=esi_zh/en
[2026-12-23 07:00:20] stage_invtypes rows=57536 src_zh=56700 src_en=56700 tq_only=836(tq_pub=472) ships=450 reqskills=10939 requiredfor=481 mg_null=35992 group_null=0 placeholder_groups=0 meta_null=42532 race_null=10 faction_null=4 clamped=0 bad_skill=0 empty_name=0
[2026-12-23 07:00:25] stage_dgmtypeattribs rows=845679 dropped=0
[2026-12-23 07:00:25] stage_dgmeffects rows=3838 src=3756 tq_only_added=82 renamed=6 [(8141, 'droneMaxVelocityBonus', 'droneMaxVelocityBonus_8141'), (8147, 'droneMaxRangeBonus', 'droneMaxRangeBonus_8147'), (8148, 'droneMaxRangeBonus', 'droneMaxRangeBonus_8148'), (8349, 'booster62126Bonus', 'booster62126Bonus_8349'), (11062, 'battlecruiserSkillLevelPreMulShipBonusCBC3Ship', 'battlecruiserSkillLevelPreMulShipBonusCBC3Ship_11062'), (12798, 'shipModeMissileVelocityPostDiv', 'shipModeMissileVelocityPostDiv_12798')]
[2026-12-23 07:00:27] stage_dgmtypeeffects rows=63869 dropped=0
[2026-12-23 07:00:30] alphaclones clone(1)=1 skills=175 丢弃(不在 types.jsonl)=0 src=C:\Users\Administrator\WorkBuddy\2026-12-14-22-18-11\tq-struct\fsd_lite\clonegrades.0.json 明细=[]
[2026-12-23 07:00:33] implantsets rows=56（单件丢弃 0）组=None|Genolution, High-grade|Amulet, High-grade|Ascendancy, High-grade|Asklepian, High-grade|Crystal, High-grade|Grail, High-grade|Halo, High-grade|Hydra src=C:\Users\Administrator\WorkBuddy\2026-12-14-22-18-11\serenity-raw\esi\types.jsonl/C:\Users\Administrator\WorkBuddy\2026-12-14-22-18-11\serenity-raw\esi\types_en.jsonl
[2026-12-23 07:00:33] muta rows: mutaplasmids=441 attrs=2308 items=6030 丢弃={} src=欧服 tq-sde/dynamicItemAttributes.jsonl
```

## 结论

**PASS** — 27 项断言全部通过（A 组 7 / B 组 12 / C 组 4 / D 组 4）。
