# 07 · gamedata 对象 `.name` 本地化缺陷分析报告

- 角色：需求分析师（许清楚）
- 任务性质：**只读分析**，本次未修改任何源码文件
- 工作目录：`C:\Users\Administrator\WorkBuddy\2026-12-14-22-18-11`
- 源码根：`pyfa-src/`　数据库：`pyfa-src/eve.db`
- 标注约定：**【实测】** = 本次运行 Python / sqlite 探针直接验证；**【推断】** = 由源码与数据推导，未直接跑通该路径

---

## 0. 结论摘要

用户报「辅助装甲维修器装填纳米体时，装甲维修数值有问题」，根因已由主理人锁定：`eos/db/gamedata/item.py:60` 的
`"name": synonym("typeName{}".format(eos.config.lang))` 在本项目强制 `zh_CN`（`configforced.py:15` `forceLanguage = "zh_CN"`）
下使 `Item.name` 指向 `invtypes.typeName_zh` 返回中文，而逻辑代码拿它与英文字符串比较，恒为 False。

本次分析在主理人给出的 5 处已知 bug 之外，**新发现 10 类同源缺陷**，其中 3 项影响面超出预期：

| 级别 | 发现 | 位置 | 后果 |
|---|---|---|---|
| **P0-崩溃** | 投射无人机列表排序崩溃 | `gui/builtinAdditionPanes/projectedView.py:170` | 【实测】抛 `ValueError`，无 try/except，装配里有投射无人机即崩 |
| **P0-往返断裂** | XML 导出写中文名、导入按英文查 | `service/port/xml.py:292/293/325/347/357/358/360/366/376/380/381/382` | 【实测】导出再导入找不到物品 |
| **P1-功能消失** | 势力舰「Pilot Security Status」右键菜单永不出现 | `gui/builtinContextMenus/fitPilotSecurity.py:25` | 恒 return |
| **P1-数据错** | 探针加货数量 8 → 1000 | `gui/builtinContextMenus/cargoAddAmmo.py:28/37` | 【实测】恒走 1000 分支 |
| **P1-静默丢数据** | navy 品质档丢弃全部海军/海盗弹药 | `graphs/data/fitApplicationProfile/calc/charges.py:94/98/102` | 静默 |
| **P1-静默漏判** | 强制元分组/市场分组表全失效 | `service/market.py:601/618/644/697/698` | 9 个物品落错分组 |
| **P1-静默漏判** | 植入体变体限流器全失效 | `service/market.py:686/687/711` | 【实测】3615 植入体 zh 命中 0 / en 命中 463 |
| **P1-功能消失** | Anhinga 模式切换项恒 None | `eos/saveddata/ship.py:129` | 【实测】 |
| **P2-排序退化** | 采矿晶体型号判定恒 '0' | `service/ammo.py:153/155/159/161/163` | 【实测】techLvl 侥幸正确，type 恒 '0' |
| **P2-搜索失效** | 英文关键词搜不到技能 | `eos/db/gamedata/queries.py:383/385` | 只搜 `Item.name`（中文） |

**另外补齐了两类主理人清单外的受影响对象**：`MarketGroup.name` 与 `MetaGroup.name` 同样是 synonym，同样受 locale 影响。

---

## 1. 四类对象 name 语义表

### 1.1 受 locale 影响的判定规则

只有显式声明 `synonym("...{}".format(eos.config.lang))` 的属性受 locale 影响。
`eos/config.py:17` `lang = ""`；`eos/config.py:20-28` `translation_mapping = {"en": "", "fr": "_fr", "ja": "_ja", "ko": "_ko", "ru": "_ru", "zh": "_zh"}`；
`eos/config.py:30-32` `set_lang()` 写入全局 `lang`。本项目 `configforced.py:15` 强制 `zh_CN` → `lang = "_zh"`。

### 1.2 完整语义表

| 对象 | 属性 | 指向 | locale | 源码位置 |
|---|---|---|---|---|
| **Item** | **`name`** | **`invtypes.typeName_zh`** | **受影响** | `eos/db/gamedata/item.py:60` |
| Item | `typeName` | `invtypes.typeName`（裸列） | 无关 | `item.py` Table 定义 |
| Item | `description` | `invtypes.typeDescription_zh` | 受影响 | `item.py:61` |
| **Group** | **`name`** | **`invgroups.name`（无 synonym）** | **无关** | `eos/db/gamedata/group.py` |
| Group | `displayName` | `invgroups.name_zh` | 受影响 | `group.py:39` |
| **Category** | **`name`** | **`invcategories.name`（无 synonym）** | **无关** | `eos/db/gamedata/category.py` |
| Category | `displayName` | `invcategories.name_zh` | 受影响 | `category.py:37` |
| **Effect** | **`name`** | **`dgmeffects.effectName`（表无语言后缀列）** | **无关** | `eos/db/gamedata/effect.py:42` |
| AttributeInfo | `name` | `dgmattribs.attributeName` | 无关 | `attribute.py` |
| Attribute / AttributeInfo | `displayName` | `dgmattribs.displayName_zh` | 受影响 | `attribute.py` |
| Unit | `name` | `dgmunits.unitName` | 无关 | `unit.py` |
| Unit | `displayName` | `dgmunits.displayName_zh` | 受影响 | `unit.py` |
| **MarketGroup** | **`name`** | **`invmarketgroups.marketGroupName_zh`** | **受影响（新发现）** | `eos/db/gamedata/marketGroup.py:40` |
| MarketGroup | `marketGroupName` | 裸英文列 | 无关 | `marketGroup.py` |
| **MetaGroup** | **`name`** | **`invmetagroups.metaGroupName_zh`** | **受影响（新发现）** | `eos/db/gamedata/metaGroup.py:39` |
| MetaGroup | `metaGroupName` | 裸英文列 | 无关 | `metaGroup.py` |
| Traits | `display` | `invtraits.traitText_zh` | 受影响 | `traits.py:19` |

### 1.3 【实测】运行时输出

```
Item.name       = '纳米体修复粘合剂'   | Item.typeName      = 'Nanite Repair Paste'
Group.name      = 'Nanite Repair Paste' | Group.displayName  = '纳米体修复粘合剂'
Category.name   = 'Charge'             | Category.displayName = '弹药'
Effect.name     = 'fueledArmorRepair'
MarketGroup.name = '轻型侦察无人机'     | marketGroupName    = 'Light Scout Drones'
MetaGroup.name  = '深渊'               | metaGroupName      = 'Abyssal'
```

**关键推论**：`Group.name` / `Category.name` / `Effect.name` 全部安全。这就是为什么 `eos/effects.py` 4.5 万行里
几百处 `mod.item.group.name == '...'` / `category.name == '...'` 全部工作正常——它们压根不受影响。

### 1.4 命名陷阱（务必区分）

- `Item.name` ≠ `Item.typeName`：**前者中文、后者英文**
- `Group.name`（英文）≠ `Group.displayName`（中文）：与 Item 的方向**相反**
- `MarketGroup.name`（中文）≠ `MarketGroup.marketGroupName`（英文）：与 Group 的方向**又相反**

三套对象三种方向，靠直觉判断必然出错。**修复前必须逐个确认。**

---

## 2. 逻辑比较点全量清单

判定标准：拿 gamedata 对象 `.name` 与英文字符串做**逻辑比较**（if / in / startswith / endswith / 排序 key / 过滤条件）才算 bug。
仅用于日志、报错文案、`__repr__`、界面显示的不算。

### 2.1 P0 —— 数值计算 bug（主理人已知 5 处，全部复核确认）

| # | 文件:行 | 代码 | zh 下行为 | 判定 |
|---|---|---|---|---|
| 1 | `eos/effects.py:18626` | `if module.charge and module.charge.name == 'Nanite Repair Paste':` | 【实测】`'纳米体修复粘合剂' != 'Nanite Repair Paste'` → False | **bug**（Effect5275 `fueledArmorRepair`，本地维修） |
| 2 | `eos/effects.py:29669` | 同上 | 同上 | **bug**（Effect6651 `shipModuleAncillaryRemoteArmorRepairer`，投射维修） |
| 3 | `eos/saveddata/fit.py:1698` | `if afflictor.charge.name == "Nanite Repair Paste":` | False | **bug**（`getTank` 局部调整） |
| 4 | `eos/saveddata/fit.py:1745` | 同上 | False | **bug**（可持续性循环） |
| 5 | `eos/saveddata/module.py:316` | `if 'burst projector' in self.item.name.lower():` | 【实测】zh 名不含英文子串 → False → 不扣 `radius` | **bug**（`getMaxRange`） |

**注意 #1/#2 与 #3/#4 的口径不一致**：`effects.py:18627/29670` 硬编码 `multiplier = 3`，
而 `fit.py:1699/1746` 读 `getModifiedItemAttr("chargedArmorDamageMultiplier") or 1`。同一判定两套实现，本身就是隐患（见 §4）。

**上游对照**：`research/pyfa-orig.tar.gz` 解出的上游 `eos/effects.py`（45279 行）line 18626/29669、
`eos/saveddata/fit.py`（2009 行）line 1698/1745、`eos/saveddata/module.py`（1138 行）line 316 —— **行号与代码完全一致**。
这些是上游 locale 无关假设下的既有缺陷，非本项目引入。

### 2.2 P0/P1 —— 主理人清单外的新发现

#### 2.2.1 `gui/builtinAdditionPanes/projectedView.py:170` —— 投射无人机列表崩溃【实测】

```python
def droneSort(self, drone):
    item = drone.item
    if item.marketGroup is None:
        item = item.metaGroup.parent
    return (gui.builtinAdditionPanes.droneView.DRONE_ORDER.index(item.marketGroup.name),
            drone.item.name)
```

`DRONE_ORDER`（`droneView.py:39-43`）是纯英文元组：`('Light Scout Drones', 'Light Hybrid Drones', ...)`。
`MarketGroup.name` zh 下返回中文 → `tuple.index()` 抛异常。

【实测】`DRONE_ORDER.index(mg.name)` → `ValueError: tuple.index(x): x not in tuple`；`DRONE_ORDER.index(mg.marketGroupName)` → `0`。

**调用链无兜底**：`refreshContents`（`projectedView.py:209-231`）line 223 `self.drones.sort(key=self.droneSort)` 直接调用，无 try/except。
装配里只要有一个投射无人机即崩。

**同仓库对照（决定性证据）**：
- `gui/builtinAdditionPanes/droneView.py:211` 用 `.marketGroupName`（英文）✓
- `service/port/eft.py:185` 用 `.marketGroupName`（英文）✓
- `projectedView.py:170` 用 `.name`（中文）✗

同一功能三种写法并存，其中两处正确——直接证明 `projectedView.py:170` 是笔误级 bug。

#### 2.2.2 `service/port/xml.py` —— XML 导出/导入往返断裂【实测】

导出侧写 `.name`（中文）：
- `xml.py:292` `node.setAttribute("base_type", mutant.baseItem.name)`
- `xml.py:293` `node.setAttribute("mutaplasmid", mutant.mutaplasmid.item.name)`
- `xml.py:325` `shipType.setAttribute("value", fit.ship.name)`
- `xml.py:347` `hardware.setAttribute("type", module.item.name)`
- `xml.py:357/358/360` `module.charge.name`（作为 cargo 聚合 key 与 `type` 值）
- `xml.py:366` `drone.item.name`
- `xml.py:376` `fighter.item.name`
- `xml.py:380/381/382` `cargo.item.name`

导入侧按英文查：`_resolve_module`（`xml.py:118-134`）→ `sMkt.getItem(moduleName)`（`service/market.py:502-505`）
→ `eos.db.getItem(identity)` → `eos/db/gamedata/queries.py:94` `filter(Item.typeName == lookfor)`。

【实测】`eos.db.getItem('小型辅助装甲维修器')` → `None`；`eos.db.getItem('Small Ancillary Armor Repairer')` → `Item(ID=33076, ...)`。

`xml.py:164` `b_localized = L_MARK in text` —— 只有当 XML 含 `<localized hint="...">` 标记时才走 `_extract_match` 提英文。
pyfa 自己导出的 XML 不含该标记 → `b_localized = False` → 直接用中文名查 → **往返断裂**。

**同仓库对照**：`service/port/eft.py`（line 76/143/145/155/177/178/216/220/227/234/240/241）与
`service/port/multibuy.py`（line 82/86/88）**全部使用 `.typeName`**。`xml.py` 是唯一离群。

#### 2.2.3 `gui/builtinContextMenus/fitPilotSecurity.py:25` —— 右键菜单永不出现

```python
if fit.ship.name not in ('Pacifier', 'Enforcer', 'Marshal', 'Sidewinder', 'Cobra', 'Python'):
    return
```

zh 下 `fit.ship.name` 为 `'安抚者级'` 等中文，恒不在英文元组 → 恒 return → 「Pilot Security Status」菜单永不出现。

#### 2.2.4 `gui/builtinContextMenus/cargoAddAmmo.py:28/37` —— 探针加货数量错【实测】

```python
if mainItem.marketGroup and mainItem.marketGroup.name == "Scan Probes":
    return _t("Add {0} to Cargo (x8)")   # / amount=8
return _t("Add {0} to Cargo (x1000)")     # / amount=1000
```

【实测】`invmarketgroups` 320 / 1199 = `'Scan Probes'` / `'扫描探针'` → zh 下恒 False → 探针一律加 1000 而非 8。

#### 2.2.5 `graphs/data/fitApplicationProfile/calc/charges.py:94/98/102` —— navy 品质档静默丢弹药

```python
isCapital = charge.name.endswith(' XL')                                    # line 94
if any(charge.name.startswith(prefix) for prefix in CAPITAL_NAVY_PREFIXES):  # line 98
if any(charge.name.startswith(prefix) for prefix in NAVY_PREFIXES):          # line 102
```

`NAVY_PREFIXES`（line 25-32）= `('Imperial Navy ', 'Republic Fleet ', 'Caldari Navy ', 'Federation Navy ', ...)`，
`CAPITAL_NAVY_PREFIXES`（line 34-38）= `('Sansha ', 'Arch Angel ', 'Shadow ')` —— 全英文前缀。
zh 下全部不命中 → `qualityTier == 'navy'` 时 `filtered` 为空 → 全部海军/海盗势力弹药静默丢弃。

#### 2.2.6 `service/market.py` —— 强制分组表全失效

| 行 | 代码 | 表键语言 | 后果 |
|---|---|---|---|
| 601 | `if item.name in self.ITEMS_FORCEDMETAGROUP:` | 英文（`market.py:380-385`，5 项） | 元分组覆盖失效 |
| 602 | `metaGroupName = self.ITEMS_FORCEDMETAGROUP[item.name][0]` | — | 同上 |
| 618 | `if item.name in self.ITEMS_FORCEDMARKETGROUP:` | 英文（`market.py:395-405`，9 项） | 市场分组覆盖失效 |
| 619 | `mgid = self.ITEMS_FORCEDMARKETGROUP[item.name]` | — | 同上 |
| 644 | `if item.name in self.ITEMS_FORCEDMETAGROUP:` | 英文 | 父物品覆盖失效 |
| 645 | `parentName = self.ITEMS_FORCEDMETAGROUP[item.name][1]` | — | 同上 |
| 697 | `if parent.name in self.ITEMS_FORCEDMETAGROUP_R:` | 英文（`market.py:387-392` 由 380 反向构造） | 反向覆盖失效 |
| 698 | `for _item in self.ITEMS_FORCEDMETAGROUP_R[parent.name]:` | — | 同上 |

**同文件内的正确写法（决定性证据）**：
- `market.py:586` `if item.typeName in self.ITEMS_FORCEGROUP:` ✓
- `market.py:839` `if item.typeName in self.ITEMS_FORCEPUBLISHED:` ✓

上游自身就在同一文件里混用两种口径——`typeName` 才是正确范式。

**唯一例外**：`market.py:371` `self.ITEMS_FORCEPUBLISHED[item.name] = True`（debug 路径写入）
与 line 839 的 `item.typeName` 读取口径**不匹配**——即使在英文环境下这也是自相矛盾的（写入用 name、读取用 typeName 恰好同值所以侥幸可用，zh 下写入中文键、读取英文键 → 恒漏）。

#### 2.2.7 `service/market.py:686/687/711` —— 植入体变体限流器全失效【实测】

```python
for text_to_remove in implant_remove_list:          # line 685
    if text_to_remove in item.name:                 # line 686
        variations_limiter.add(item.name.replace(text_to_remove, ""))   # line 687
...
trimmed_variations_list = [v for v in variations_list if limit in v.name]   # line 711
```

`implant_remove_list`（line 667-683）全英文：`"Low-Grade "`, `"Mid-Grade "`, `"High-Grade "`, `"Limited "`,
`" - Advanced"`, `" - Basic"`, `" - Elite"`, `" - Improved"`, `" - Standard"`, 以及 `"-6"~"-10"` + 00-49。

【实测】categoryID=20（Implant）共 3615 个物品：en 名命中 463，zh 名命中 **0**。
zh 样本：`'高级护符—阿尔法型'` —— 破折号是 `—`（U+2014）不是 ASCII `-`，前缀全对不上。

#### 2.2.8 `eos/saveddata/ship.py:129` —— Anhinga 模式项恒 None【实测】

```python
if self.item.group.name != "Tactical Destroyer" and self.item.name != "Anhinga":
    return None
```

【实测】Anhinga（89807）groupID 1201 = `'Attack Battlecruiser'`（非 Tactical Destroyer）；
zh 名 `'蛇鹈级'` ≠ `'Anhinga'` → 恒 return None → `modeItems` 丢失 → Anhinga 三个模式（90061/90063/90065）不可切换。
同组对照：Skua（89808）groupID 1305 = `'Tactical Destroyer'`，走 group 分支不受影响。

#### 2.2.9 `service/ammo.py:153/155/159/161/163` —— 采矿晶体型号判定恒 '0'【实测】

```python
def crystalSorter(charge):
    if charge.name.endswith(' II'):   techLvl = 2     # line 153
    elif charge.name.endswith(' I'):  techLvl = 1     # line 155
    else:                            techLvl = 0
    if ' A ' in charge.name:   type_ = 'A'            # line 159
    elif ' B ' in charge.name: type_ = 'B'            # line 161
    elif ' C ' in charge.name: type_ = 'C'            # line 163
    else:                      type_ = '0'
    return type_, techLvl, charge.name
```

【实测】group 482（Mining Crystal）/ 663（Mercoxit Mining Crystal）zh 名形如
`'普通小行星采集晶体A型 I'` / `'普通小行星采集晶体A型 II'`：
- `endswith(' II')` / `endswith(' I')` —— zh 名末尾保留罗马数字，**侥幸命中** → techLvl 正确
- `' A ' in name` —— zh 名是 `A型` 无空格包裹 → **恒 False** → type_ 恒 `'0'`

排序 key 为 `(type_, techLvl, name)`，type_ 恒 `'0'` 使 A/B/C 三型混排，晶体选择顺序退化。

#### 2.2.10 `eos/db/gamedata/queries.py:383/385` —— 英文关键词搜不到技能

```python
items = items.filter(and_(Item.name.like(token_safe, escape="\\"), Category.ID == 16))
```

只搜 `Item.name`（中文），英文关键词（`"Gunnery"`、`"Shield"`）零命中。
**对比** `queries.py:332-337 / 361-365` 的 M2 补丁已刻意 OR 中英双列——说明项目内已有正确范式，此处是漏改。

### 2.3 侥幸可用（同源脆弱，不建议本轮改）

| 位置 | 代码 | 为何侥幸可用 |
|---|---|---|
| `eos/saveddata/ship.py:136` | `item.name.lower().startswith(self.item.name.lower())` | 【实测】两侧都是中文：`'忏悔者级防御模式'.startswith('忏悔者级')` = True；`'蛇鹈级主模式'.startswith('蛇鹈级')` = True；`'贼鸥级防御模式'.startswith('贼鸥级')` = True |
| `gui/esiFittings.py:579` | `if ship.name not in dict: dict[ship.name] = []` | dict key 两侧同源，自洽 |
| `gui/builtinItemStatsViews/itemAffectedBy.py:367` | `if item.name not in items: items[item.name] = [...]` | 同上 |
| `gui/builtinItemStatsViews/itemCompare.py:211` | `if item.name in self.highlightedNames:` | `highlightedNames` 由 line 115-118 用同名口径填充，自洽 |
| `gui/builtinContextMenus/itemVariationChange.py:117` | `thisgroup = metaGroup.name` | `MetaGroup.name` zh 下返回中文，作为菜单分组标题**显示**用——语义正确（用户看中文），非逻辑比较 |

### 2.4 死代码（不构成活 bug）

`service/ammo.py:99` `elif mod.hardpoint == FittingHardpoint.MISSILE and mod.item.name != 'Festival Launcher':`
【实测】Festival Launcher（19660）在 `dgmtypeattribs` 中**无任何 hardpoint 属性**（查询 `attributeName like '%ardpoint%'` 返回 0 行）
→ `mod.hardpoint` 为 NONE，永不进入 MISSILE 分支 → 此判定不可达。

### 2.5 仅显示/排序（按判定标准不算 bug）

`eos/gamedata.py:241/254/570-585`（`getShortName` / `customName` / `DynamicItem.shortName`）、
`service/ammo.py:77/89/96/133/167/198`（排序 key 与分组 dict key）、
`service/market.py:995/1000/1007`（`itemSort` 末位 key、`parentname`、`printAllItems` 路径显示）、
`gui/mainFrame.py:962`（导入后排序显示）、
`gui/builtinAdditionPanes/projectedView.py:159/163/171`（`fighterSort` / `moduleSort`）、
`gui/builtinContextMenus/skillAffectors.py:69`、
`gui/utils/exportHtml.py:185/194/206/268/277/332/340/342`、
`gui/builtinItemStatsViews/itemDependants.py:44`、
`gui/builtinViews/implantEditor.py:322`、
`graphs/.../charges.py:224`（`'name': charge.name` 输出字段）、
`gui/shipBrowser.py:198/241/244/333/378`。

其中 `eos/gamedata.py:254` `customName` 对 zh 名做 `re.sub(_t('Caustic'), _t('Tachyon'), ...)`，
而该文件 line 36-37 的 `_t` 是 identity → zh 下是空操作。属显示层退化，不影响数值。

### 2.6 已排除（复核确认安全）

- **`eos/effects.py` 全部 `mod.item.group.name` / `mod.charge.group.name` / `category.name`** —— 4.5 万行全文扫描，
  非 group/category 的 `.name` 逻辑比较仅 line 18626 / 29669 两处（即 §2.1 的 #1/#2）
- `eos/saveddata/fighter.py:66/74/75`（`ability.effect.name`）
- `eos/saveddata/module.py:122/183/184/188/189/331/335/581/779/878`（category / group）
- `eos/gamedata.py:290/297/356/481-517`（`attr.name` / category / group）
- `eos/saveddata/character.py:145/147/365/367` —— `Character.name` 是 Python property（line 163-173）返回 `self.savedName`，
  `savedName` 是 saveddata 列，由 `Character("All 5")` 字面量写入、`eos/db/saveddata/queries.py:181` 按 `Character.savedName == lookfor` 查 → **与 locale 无关**
  （存在 isDirty/alphaCloneID 时比较失效的既有隐患，非本项目引入）
- `eos/db/gamedata/queries.py:208/238/268/307`（`getGroup`/`getCategory`/`getMetaGroup` 用裸英文列）
- `service/market.py:131-145/536/586/587/839/840/847-848/885`
- `service/port/efs.py:516/517`、`service/damagePattern.py:91`（`_t` 是 identity）
- `gui/ssoLogin.py:30/60`（`config.ApiServer` namedtuple 字面量）
- `gui/builtinViewColumns/*`（`AttributeInfo.name` / enum.name）
- `eos/modifiedAttributeDict.py:198`、`eos/saveddata/booster.py:94`、`citadel.py:29`、`ship.py:64`、`drone.py:114`、`implant.py:71`、`mode.py:27`
- `gui/builtinAdditionPanes/droneView.py:211`、`fighterView.py:272/275`、`service/port/eft.py:185/215`
  （用 `group.name` 或 `.marketGroupName`，英文，安全）

---

## 3. 修复口径建议

### 3.1 四个候选口径评估

| 口径 | 做法 | 优点 | 缺点 |
|---|---|---|---|
| **(a) `.typeName`** | 换成裸英文列属性 | 单 token 改动；与上游偏离最小；零新硬编码；项目内已有正确范式 | 对 `MarketGroup`/`MetaGroup` 需换成 `.marketGroupName`/`.metaGroupName`（属性名不同） |
| (b) group / groupID | `item.group.name in (...)` 或 `groupID == N` | 语义更稳（不依赖物品改名） | 引入魔数；**会改变匹配集合**（见 §3.3） |
| (c) typeID 硬编码 | `item.ID in (28668,)` | 最精确 | 魔数；上游数据更新即失效；偏离最大 |
| (d) 抽公共判定函数 | `utils/` 加 `isNanitePaste(item)` | 消除重复 | 4 处各一行改动，抽象收益低于「简洁为荣」；`eos/utils/` 无现成合适模块（现有：`cycles/default/float/pyinst_support/reactiveHardener/round/spoolSupport/stats`） |

### 3.2 推荐口径

**统一采用 (a) 换裸英文列属性。** 理由：

1. **最小偏离**：本项目已在 `deliverables/data-sources.md` 记录 M1–M6 六处对上游的最小修改，新增修改沿用同一克制口径
2. **零行为变更**：`.typeName` 与上游英文环境下的 `.name` 完全等价，匹配集合不变
3. **无新硬编码**：不引入 typeID/groupID 魔数
4. **项目内已有正确范式**（决定性）：
   - `service/market.py:586` `item.typeName in self.ITEMS_FORCEGROUP`
   - `service/market.py:839` `item.typeName in self.ITEMS_FORCEPUBLISHED`
   - `eos/db/gamedata/queries.py:94` `Item.typeName == lookfor`
   - `service/port/eft.py` 全文、`service/port/multibuy.py` 全文

   上游自己就在用 `typeName` 口径——这不是本项目发明的补丁，是回到上游的正确写法。

### 3.3 逐处修法

| 位置 | 现状 | 推荐修法 | 备注 |
|---|---|---|---|
| `eos/effects.py:18626` | `module.charge.name == 'Nanite Repair Paste'` | `module.charge.typeName == 'Nanite Repair Paste'` | 配套：line 18627 硬编码 3 → 见 §4 |
| `eos/effects.py:29669` | 同上 | 同上 | 同上 |
| `eos/saveddata/fit.py:1698` | `afflictor.charge.name == "Nanite Repair Paste"` | `afflictor.charge.typeName == ...` | line 1699 已是读属性口径，无需改 |
| `eos/saveddata/fit.py:1745` | 同上 | 同上 | 同上 |
| `eos/saveddata/module.py:316` | `'burst projector' in self.item.name.lower()` | `'burst projector' in self.item.typeName.lower()` | 见 §3.4 |
| `gui/builtinAdditionPanes/projectedView.py:170` | `DRONE_ORDER.index(item.marketGroup.name)` | `DRONE_ORDER.index(item.marketGroup.marketGroupName)` | 与 `droneView.py:211`、`eft.py:185` 对齐；**注**：line 171 `drone.item.name` 是排序次级 key（显示用），可留 |
| `gui/builtinContextMenus/cargoAddAmmo.py:28/37` | `mainItem.marketGroup.name == "Scan Probes"` | `.marketGroupName == "Scan Probes"` | — |
| `gui/builtinContextMenus/fitPilotSecurity.py:25` | `fit.ship.name not in (...)` | `fit.ship.item.typeName not in (...)` | `fit.ship` 是 `Ship` 对象，`.name` 是 property（`ship.py:76`）透传 `item.name` |
| `eos/saveddata/ship.py:129` | `self.item.name != "Anhinga"` | `self.item.typeName != "Anhinga"` | line 136 侥幸可用，建议同批改 `.typeName`（两侧都换，行为不变） |
| `service/market.py:601/602/618/619/644/645/697/698` | `item.name` / `parent.name` | `item.typeName` / `parent.typeName` | 与 line 586/839 对齐 |
| `service/market.py:686/687/711` | `item.name` / `variation_item.name` | `item.typeName` / `variation_item.typeName` | line 687 的 `replace` 也要跟着换 |
| `service/market.py:371` | `self.ITEMS_FORCEPUBLISHED[item.name] = True` | `self.ITEMS_FORCEPUBLISHED[item.typeName] = True` | 与 line 839 读取口径对齐 |
| `service/ammo.py:153/155/159/161/163` | `charge.name.endswith(...)` / `' A ' in charge.name` | 全部换 `charge.typeName` | line 167 的 `charge.name` 是排序末位 key（显示），可留 |
| `graphs/.../charges.py:94/98/102` | `charge.name.endswith(' XL')` / `startswith(prefix)` | `charge.typeName` | — |
| `service/port/xml.py:292/293/325/347/357/358/360/366/376/380/381/382` | 导出侧 `.name` | 导出侧 `.typeName` | 与 `eft.py` / `multibuy.py` 对齐 |
| `eos/db/gamedata/queries.py:383/385` | `Item.name.like(...)` | OR `Item.name` 与 `Item.typeName` 双列 | 参照 line 332-337 / 361-365 的 M2 补丁写法 |

### 3.4 脉冲波投射器：为何不用 group 判定

**候选 (b) 的集合差异**（【实测】`invgroups` + `invtypes` + `dgmtypeattribs`）：

| groupID | name | name_zh | categoryID |
|---|---|---|---|
| 842 | `Burst Projectors` | `脉冲波投射器` | 7 (Module) |
| 1331 | `Structure Burst Projector` | `建筑脉冲波投射器` | 66 (Structure Module) |
| 1703 | `Burst Projector Blueprint` | `脉冲波投射器蓝图` | 9 (Blueprint) |

**确认 842 与 1331 是两个不同 group，group 判定必须两个都列。** 蓝图 group 1703 不参与（`getMaxRange` 只对已装配模块调用）。

group 842 / 1331 全部成员（18 项，均带 `maxRange`）：

| typeID | typeName | published | maxRange | 含 'burst projector'？ |
|---|---|---|---|---|
| 27678 | ECM Jammer Burst Projector | 1 | 500000 | ✓ |
| 40635 | Stasis Webification Burst Projector | 1 | 200000 | ✓ |
| 40636 | Energy Neutralization Burst Projector | 1 | 200000 | ✓ |
| 40696 | Warp Disruption Burst Projector | 1 | 500000 | ✓ |
| 40697 | Sensor Dampening Burst Projector | 1 | 500000 | ✓ |
| 40698 | Target Illumination Burst Projector | 1 | 500000 | ✓ |
| 40699 | Weapon Disruption Burst Projector | 1 | 500000 | ✓ |
| 35944 | Standup Energy Neutralization Burst Projector | 1 | 300000 | ✓ |
| 47069 | Standup ECM Jammer Burst Projector | 1 | 300000 | ✓ |
| 47070 | Standup Sensor Dampening Burst Projector | 1 | 300000 | ✓ |
| 47071 | Standup Stasis Webification Burst Projector | 1 | 300000 | ✓ |
| 47072 | Standup Target Illumination Burst Projector | 1 | 300000 | ✓ |
| 47073 | Standup Warp Disruption Burst Projector | 1 | 300000 | ✓ |
| 47074 | Standup Weapon Disruption Burst Projector | 1 | 300000 | ✓ |
| **40700** | **Superweapon_AOEGuide** | 0 | 200000 | **✗** |
| **41350** | **Superweapon_AOEECM** | 0 | 200000 | **✗** |
| **47068** | **Standup Gravitational Transportation Field Oscillator** | 0 | 300000 | **✗** |
| 47252 | Standup Remote Beacon Burst Projector | 0 | 300000 | ✓ |

**结论**：group 判定会把 3 个未发布的 superweapon / oscillator（40700 / 41350 / 47068）**新纳入** radius 扣减，
改变匹配集合；契约冻结原则下不取。

**推荐 (a)**：`'burst projector' in self.item.typeName.lower()` —— 完整保留上游匹配集合（14 个已发布 + 47252），零行为变更。

---

## 4. 设计岔路结论：深渊款辅助装甲维修器倍率口径

### 4.1 问题陈述

深渊款辅助装甲维修器（typeID 47842 / 47844 / 47846 / 56308）在 `dgmtypeattribs` 中：
- 【实测】无 attributeID 1886（`chargedArmorDamageMultiplier`）
- 【实测】无 attributeID 84（`armorDamageAmount`）

`mutaplasmids` 表【实测】47842 有两条：`(47841, 47842)`、`(85445, 47842)`。

### 4.2 数据事实（全部【实测】）

| 断言 | 值 |
|---|---|
| `dgmtypeattribs` 中 attributeID=1886 总行数 | **13** |
| 1886 的值分布 | **`[(3.0, 13)]` —— 恒为 3.0** |
| `dgmattribs` 1886 的 `defaultValue` | `0.0` |
| 1886 的 13 个 typeID | 33076, 33101, 33103, 41476, 41477, 41478, 41479, 41503, 61793, 88718, 88719, 88720, 88721 |
| `mutaplasmidAttributes` 中 attributeID=1886 行数 | **0** |
| effect 5275（`fueledArmorRepair`）的 type | 33076, 33101, 33103, 41503, **47842, 47844, 47846, 56308**, 61793, 88718, 88719, 88720, 88721（13 个） |
| effect 6651（`shipModuleAncillaryRemoteArmorRepairer`）的 type | 41476, 41477, 41478, 41479（4 个，**全部带 1886 = 3.0**） |
| 47842 的 1886/84 属性 | **无** |
| 基础款 33076 的 1886/84 | `84 → 52.0`，`1886 → 3.0` |
| `mutaplasmidItems` 中 47842 作 `applicableTypeID` | **0 行** |

**关键推论**：`mutaplasmidAttributes` 中 attributeID=1886 行数为 0 → **1886 永不可被任何突变质体修改**。
`mutaplasmidItems` 里深渊 typeID 作 `applicableTypeID` 为 0 行 → `Item.mutaplasmids` 关系（`item.py:67-74`）对深渊 typeID 返回空。

### 4.3 突变路径实测

【实测】按真实 UI 路径构造（基础款 + 突变质体 + resultingItem）：

```python
Module(eos.db.getItem(47842),
       baseItem=eos.db.getItem(33076),
       mutaplasmid=eos.db.getMutaplasmid(47841))
```

输出：
```
isMutated = True    isInvalid = False
1886 = 3.0          84 = 52.0
group.name = 'Ancillary Armor Repairer'
```

**合并机制**：`mutatedMixin.py:65` `_mutaInit` 调 `eos.db.getItemWithBaseItemAttribute`，
`eos/db/gamedata/queries.py:133` 执行 `item._Item__attributes = {**base.attributes, **item.attributes}`
—— 深渊 item 自身缺的属性从 base 补齐。

突变质体只改这 6 个属性（实测 mutators）：`6 capacitorNeed / 30 power / 50 cpu / 73 duration / 84 armorDamageAmount / 1795 reloadTime`。
**1886 不在其中**（与 §4.2 的 0 行一致）。

### 4.4 裸深渊 item 是否会走到 effect handler？

【实测】`Module(eos.db.getItem(47842))` → `ValueError: Passed item is not a Module`

**拦截链**（源码推理 + 实测确认）：
1. `Module.__init__`（`eos/saveddata/module.py:80-81`）：`if item is not None and self.isInvalid: raise ValueError('Passed item is not a Module')`
2. `MutatedMixin._mutaIsInvalid`（`eos/saveddata/mutatedMixin.py:98`）：`if self.item.isAbyssal and not self.isMutated: return True`
3. `Item.isAbyssal` 的 `ABYSSAL_TYPES` 来自 `mutaplasmids.resultingTypeID` 去重 → 47842 在内

**结论**：裸深渊 item 在构造阶段即抛异常，effect handler 根本不会执行。
**`or 1` 退化分支在真实路径上永不触发。**

### 4.5 推荐口径

**读属性**：

```python
multiplier = module.getModifiedItemAttr('chargedArmorDamageMultiplier') or 1
```

**理由**：

1. **与 5 处既有消费方一致**（消除口径分裂）：
   - `eos/saveddata/fit.py:1699` / `1718` / `1746`
   - `eos/saveddata/module.py:582` `getModifiedItemAttr("chargedArmorDamageMultiplier", 1)`
   - `graphs/data/fitRemoteReps/cache.py:171` `getModifiedItemAttr('chargedArmorDamageMultiplier', 1)`
   - `gui/builtinViewColumns/misc.py:771` `getModifiedItemAttr("chargedArmorDamageMultiplier", 1)`
   - `service/port/efs.py:131`（attrDirectMap）

   只有 `eos/effects.py:18627/29670` 硬编码 3 —— 同一判定两套实现本身就是隐患。

2. **当前数值完全等价，但更鲁棒**：全库 13 个 1886 值恒为 3.0，读属性与硬编码 3 现在结果相同。
   但若上游数据变更（例如某款投射器 1886 改为 2.5），硬编码会静默错，读属性自动跟随。

3. **深渊款走突变路径时属性从 base 合并而来**（§4.3 实测 1886 = 3.0），不依赖 `dgmtypeattribs` 里的直接定义。

4. **退化分支不可达**（§4.4），`or 1` 的存在只是防御性兜底，不构成风险。

**注意事项**：
- `getModifiedItemAttr` 默认 `default=0`，**必须用 `or 1` 而非 `or 0`**（与 `fit.py:1699/1746` 现有写法一致）。
  用 `or 0` 会把倍率变成 0，维修量归零——比当前 bug 更严重。
- 改 `effects.py:18627/29670` 属于**本轮 bug 修复的配套**（口径统一），不属独立改动。
  若要严格限制改动范围，仅修 line 18626/29669 的 `.name` → `.typeName` 也可让数值恢复正确（因为硬编码 3 恰好等于 1886 的值）。
  **但推荐一并改**，理由是口径分裂的隐患已由 §4.2 的「全库恒 3.0」事实反证：硬编码只是碰巧对。

### 4.6 风险评估

| 风险 | 评估 |
|---|---|
| `or 1` 退化成 1 倍 | **不可达**（§4.4）。裸深渊 item 构造即抛 ValueError |
| 深渊款属性缺失导致数值错 | **不会**。突变路径从 base 合并，1886 = 3.0（实测） |
| 1886 被突变质体改写 | **不会**。`mutaplasmidAttributes` 中 1886 行数为 0 |
| `default=0` 陷阱 | 用 `or 1` 规避（与 fit.py 现有写法一致） |
| 与上游偏离 | 读属性口径上游已在 5 处使用，非本项目发明 |

---

## 5. 验证建议（供 T5 回归用）

以下断言均可直接跑通，不依赖 GUI：

```python
# 1. name 语义
assert eos.db.getItem(28668).name == '纳米体修复粘合剂'
assert eos.db.getItem(28668).typeName == 'Nanite Repair Paste'
assert eos.db.getItem(28668).group.name == 'Nanite Repair Paste'

# 2. 纳米体倍率（修复后）
m = Module(eos.db.getItem(33076)); m.charge = Charge(eos.db.getItem(28668))
assert <Effect5275 计算的 armorRepair> == armorDamageAmount * 3 / (duration/1000)

# 3. 深渊款突变路径
m = Module(eos.db.getItem(47842), baseItem=eos.db.getItem(33076), mutaplasmid=eos.db.getMutaplasmid(47841))
assert m.isMutated and not m.isInvalid
assert m.getModifiedItemAttr('chargedArmorDamageMultiplier') == 3.0

# 4. 脉冲波投射器 radius 扣减
#    27678 'ECM Jammer Burst Projector' maxRange 500000，扣 ship radius
#    对照：40700 'Superweapon_AOEGuide'（含 maxRange 但名字不含 'burst projector'）不应被扣

# 5. DRONE_ORDER 不再崩溃
DRONE_ORDER.index(eos.db.getMarketGroup(837).marketGroupName) == 0

# 6. XML 往返
#    导出 → 导入，装配内模块数与 item ID 一致

# 7. 探针加货
#    扫描探针 → amount=8
```

---

## 6. 附录：本次实测脚本清单

| 探针 | 验证内容 |
|---|---|
| `eos.config.set_lang('zh')` + `eos.db.getItem(28668)` | 四类对象 name / typeName / displayName 语义 |
| `eos.db.getMarketGroup(837)` / `getMetaGroup(15)` | MarketGroup / MetaGroup 的 locale 受影响性 |
| `DRONE_ORDER.index(mg.name)` | projectedView.py:170 的 ValueError 崩溃 |
| `eos.db.getItem('小型辅助装甲维修器')` | XML 往返断裂 |
| `Module(getItem(47842), baseItem=..., mutaplasmid=...)` | 深渊突变路径属性合并 |
| `Module(getItem(47842))` | 裸深渊构造抛 ValueError |
| sqlite `dgmtypeattribs` / `mutaplasmidAttributes` / `mutaplasmids` / `mutaplasmidItems` | 1886 全库事实 |
| sqlite `invgroups` / `invtypes` / `invmarketgroups` / `invmetagroups` | 命名与分组事实 |
| sqlite 植入体 3615 条前缀匹配 | zh 命中 0 / en 命中 463 |
| sqlite 采矿晶体 group 482/663 | zh 名格式 |
| sqlite Ship Modifiers group 1306 | T3D/Anhinga 模式项中英文名 |
| `research/pyfa-orig.tar.gz` 上游对照 | 5 处已知 bug 在上游原样存在 |

**上游对照结论**：`eos/effects.py:18626/29669`、`eos/saveddata/fit.py:1698/1745`、
`eos/saveddata/module.py:316`、`eos/saveddata/ship.py:129/136`、`gui/builtinAdditionPanes/projectedView.py:170`
在上游 pyfa 2.71.0 中**行号与代码完全一致** → 确认是上游 locale 无关假设下的既有缺陷，非本项目引入。
（`pyfa-orig.tar.gz` 归档本身被截断，但已成功解出对照所需的 5 个文件。）
