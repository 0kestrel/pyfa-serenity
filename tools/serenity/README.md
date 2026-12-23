# pyfa-serenity · tools/serenity

晨曦（Serenity）数据版 gamedata 构建与验收工具链。输入是四类原始数据（网易 ESI / 晨曦客户端 OLA 出谷 / TQ 结构表 / 欧服 TQ SDE），合并口径为「国服优先、欧服补缺」的三原则，输出是 pyfa 2.71.0 可直接吃的 `eve.db`，以及一份 Windows onedir 交付包。

数据源与口径详见 `deliverables/data-sources.md`；断言明细见 `deliverables/validation-report.md`。

## 目录

| 文件 | 职责 |
|---|---|
| `fetch_serenity_esi.py` | 重采 ESI 全量快照（types/groups/categories/attributes/effects/marketgroups 中英双语） |
| `serenity_common.py` | 共享层：`iter_jsonl` / `load_json` / `as_bool` / `unmangle` / `num` / `norm_dict` / `table_columns` / `insert_rows` / `write_kv` |
| `build_serenity_db.py` | 主构建：ORM 建表 → 分阶段写入 → metadata → 行数汇总 → `tools/serenity/build.log` |
| `stage_types.py` | 阶段实现：`invcategories` `invgroups` `invtypes` |
| `stage_dogma.py` | 阶段实现：`dgmattribs` `dgmtypeattribs` `dgmeffects` `dgmtypeeffects` |
| `stage_struct.py` | 阶段实现：`dgmunits` `invmetagroups` `invmarketgroups` `alphaclones` `implantsets` `muta` |
| `stage_traits.py` | 阶段实现：`invtraits`（2026-12-16 新增；2026-12-22 起主源 = TQ zh，wiki 退为兜底；**2026-12-23 按国服 dogma 贴近度把 13 艘切回 wiki + 译名对齐**，旧实现把 OLA 机器派生文案写进 `traitText` 的问题在 12-16 已修） |
| `name_align.py` | **2026-12-23 新增**：TQ 译名 → 国服译名对照表（`build_rename_map` 151 对，单义 + 类别受限 + 长度≥3）+ `apply_rename`；供 `stage_traits` / `stage_types` / `validate_db` 三处共用 |
| `tq_sde.py` | 欧服 TQ SDE 合并层：读 `--tq-sde-dir`（缺省 `tq-dir` 兄弟目录 `tq-sde`）的 types/typeDogma/typeBonus/dogmaAttributes/dogmaEffects/marketGroups/traits 等，供各 stage 做规则 3 补缺 |
| `validate_db.py` | 校验：A1–A7 + B1–B12 + C1–C4 + D1–D4（27 项），输出 `deliverables/validation-report.md`，FAIL 退 1 |
| `build_exe.py` | PyInstaller onedir 打包 + `eve.db` 外置 + 目录改名 |
| `smoke_check.py` | **headless 冒烟**：不起 GUI，直接把 `eve.db` 喂给 `eos.db` 跑查询链，11 条断言 |
| `build.log` | 构建日志，逐行 `stage=<名> rows=<数> elapsed=<秒>`，末尾 `counts <table>=<n> ...`。⚠ 本文件**只由构建阶段写**，但打包时若把 `build_exe.py` 输出重定向到同名文件，会把阶段统计冲掉（当前仓库的 `build.log` 就是打包输出，`validation-report.md` 里才写「未找到 build.log」）。想保住丢行对账：打包前 `cp tools/serenity/build.log tools/serenity/build-stage.log`，校验时 `--log` 指向它 |

## 环境

- Windows 10/11，Python 3.13（3.13.14 实测）
- 依赖：标准库 + `pyfa-src`（其自带 SQLAlchemy 2.x / wxPython）；打包另需 `pyinstaller>=6`
- 全程在项目根目录执行（路径参数都用相对路径，换盘符时自己换）

## 四类输入（只读）

| 参数 | 路径 | 内容 |
|---|---|---|
| `--esi-dir` | `serenity-raw/esi` | `types.jsonl`(56,700) `types_en.jsonl`(56,700) `groups.json`(1,651) `categories.json`(49) `attributes.json`(3,046) `effects.json`(3,756)；新增 `groups_zh/en.json` `categories_zh/en.json` `marketgroups_zh/en.json`(2,164) 语言包 |
| `--ola-dir` | `serenity-raw/ola/jsonl` | `items_output.jsonl`(29,385) `ships_output.jsonl`(450) `blueprints_output.jsonl` 等 |
| `--tq-dir` | `tq-struct` | `fsd_built/{marketgroups,metagroups,dogmaunits,dogmaattributes,dogmaeffects,groups,categories}.0.json`、`fsd_lite/clonegrades.0.json` |
| `--tq-sde-dir` | `tq-sde`（缺省= `--tq-dir` 兄弟目录） | 欧服 TQ SDE build 3820848：`types.jsonl`(54,142) `typeDogma.jsonl`(27,386) `dogmaAttributes.jsonl` `dogmaEffects.jsonl` `marketGroups.jsonl` `traits.0.json` `dynamicItemAttributes.jsonl` `groups.jsonl` `metaGroups.jsonl` `cloneGrades.jsonl` 等 |
| `--pyfa-src` | `pyfa-src` | ORM 定义来源（建表 DDL），pyfa v2.71.0 |

产物：`pyfa-src/eve.db`（89,858,048 B，sha256 `7b5b356f74b007ba…`，2026-12-23 v9）→ `deliverables/pyfa-serenity-2.71.0-win/`（重新打包后）；数据行数 invtypes 57,536 / invgroups 1,674 / invmarketgroups 2,177 / dgmattribs 3,112 / dgmeffects 3,838 / dgmtypeattribs 845,679 / dgmtypeeffects 63,869 / invtraits 753 / mutaplasmids 441。

## 四条命令（照抄可跑）

```bash
# 1) 构建 eve.db（全量 16 个阶段；先删旧库再跑，避免残留行）
rm -f pyfa-src/eve.db
python tools/serenity/build_serenity_db.py --esi-dir serenity-raw/esi --ola-dir serenity-raw/ola/jsonl --tq-dir tq-struct --tq-sde-dir tq-sde --wiki-dir serenity-raw/wiki --out pyfa-src/eve.db --pyfa-src pyfa-src

# 2) 校验（27 项断言，写报告，FAIL 退 1）
python tools/serenity/validate_db.py --db pyfa-src/eve.db --pyfa-src pyfa-src --report deliverables/validation-report.md --esi-dir serenity-raw/esi --ola-dir serenity-raw/ola/jsonl --tq-dir tq-struct --wiki-dir serenity-raw/wiki --log tools/serenity/build-stage.log

# 3) 打包（首次 3–10 分钟，属预期；放后台跑）
python tools/serenity/build_exe.py --pyfa-src pyfa-src --db pyfa-src/eve.db --out-dir deliverables --name pyfa-serenity-2.71.0-win --clean

# 4) headless 冒烟（不启动 GUI，11 条断言，退 0 才算过）
python tools/serenity/smoke_check.py --db pyfa-src/eve.db --pyfa-src pyfa-src --exe-dir deliverables/pyfa-serenity-2.71.0-win --report deliverables/smoke-report.txt

# 5) 交付 zip（沿用既有命名规则）+ testzip 自检
python tmp/make_zip.py

# 6) 包内代码核验（从 exe 的 PYZ 里解出 code object，确认改动确实进了包）
python tmp/pyz_verify.py deliverables/pyfa-serenity-2.71.0-win/pyfa.exe
```

只跑建表（不铺数据，用于验证 ORM 与 pyfa-src 是否匹配）：

```bash
python tools/serenity/build_serenity_db.py --esi-dir serenity-raw/esi --ola-dir serenity-raw/ola/jsonl --tq-dir tq-struct --tq-sde-dir tq-sde --out pyfa-src/eve.db --pyfa-src pyfa-src --stages init,metadata
```

## smoke_check.py 断言表

| ID | 断言 |
|---|---|
| A0 | `eos.config.lang == '_zh'`（`set_lang("zh")` 生效） |
| A1 | `Item(587)` 存在，`name=='裂谷级'`（synonym → `typeName_zh`）、`typeName=='Rifter'` |
| A2 | `group.name=='Frigate'`、`group.displayName=='护卫舰'`、`category.name=='Ship'` 均非空 |
| A3 | `len(attributes)==95 > 50`，`getAttribute('maxVelocity')==365.0`（±1） |
| A4 | `reqskills` 解 JSON 后含 `{3329: 1}`（Minmatar Frigate I） |
| A5 | 随机 200 个 type 逐个取 `name` / `group.name` / `len(attributes)`，零异常 |
| A6 | 随机 3 个市场组各向上走满 parent 链（≥2 节点） |
| A7 | 中文 `searchItems('裂谷')` 命中 + 英文 `searchItems('Rifter')` / `getItem('Rifter')` 命中 |
| A8 | `--exe-dir` 下 `pyfa.exe` / `eve.db` / `app/locale/zh_CN/LC_MESSAGES/lang.mo` 齐全，包内 `eve.db` 与 `--db` 同 sha256 |
| A9 | 运行前后 `eve.db` sha256 不变（证明只读，没被 SQLAlchemy 改写） |
| A10 | 右键「Variations」衍生型号取数链：2046 损伤控制 I 变体数 ≥ 2 且元分组 ≥ 3 |

`getItem('裂谷级')` 返回 `None` 属上游设计：`eos/db/gamedata/queries.py` 的 `getItem` 精确匹配 `Item.typeName`（英文列）。中文入口是 `searchItems`（M2 已加 `typeName` OR 分支）。脚本把它当备注，不算 FAIL。

A10 的 `groupIDs` 必须照 `service/market.py:704` 原样只给 Drone/Fighter/Implant 传 —— 模块类不传。
传错会让 `queries.getVariations` 在主查询空时 fallback 成「同 group 全物品」，掩盖 `variationParentTypeID` 缺失。
实测首版传错时回归库上**假绿**（变体=47），改后正确 FAIL（变体=1）。

## validate_db.py 断言分组

| 组 | 编号 | 管什么 |
|---|---|---|
| A | A1–A7 | 引用闭合（groupID / marketGroupID / attributeID / effectID / reqskills / unitID / 子表 typeID） |
| B | B1–B12 | 数量与质量（行数、published、distinct 名、空名、effect 重名、metadata） |
| C | C1–C4 | `invtraits` 文案质量（禁 dogma 机器串、非空、国服已发布舰船 100% 覆盖、国服独有船词条） |
| D | D1–D4 | 衍生型号元分级三列（`variationParentTypeID` 闭合/不自指、源派生覆盖率、`metaGroupID` 闭合、已发布模块覆盖率） |

C 组与 D 组都是补的漏检：旧 19 项对 `traitText` 内容和 `variationParentTypeID` 一个字都没管，
所以「浮窗全是 `op=2 val=0.0`」和「右键调不了衍生型号」两个 bug 能一路全绿。

## 源码侧链路冒烟（`tmp/gui_smoke_*.py`，不进 CI）

`smoke_check.py` 只验数据层。以下四个脚本验**源码链路**——它们绕开 wx，直接把打包后的 `eve.db`
喂给 `eos`，再按 GUI 里的同一套取数/渲染代码走一遍。改完源码或换库后跑一遍。

| 脚本 | 验什么 | 断言数 | 跑法 |
|---|---|---|---|
| `tmp/gui_smoke_traits.py` | 加成浮窗：`ship.traits.display` → `shipItem.py:47` 同款 `re.sub("<.*?>", " ", …)` 剥标签 → 无 `op=`/`val=`/`/ 级`、无空词条 | 8 艘 | `cd pyfa-src && python ../tmp/gui_smoke_traits.py --db eve.db --pyfa-src .` |
| `tmp/gui_smoke_variations.py` | 右键「Variations」：`Market.getVariationsByItems` → `queries.getVariations` 真实取数链，变体数与元分组分栏 | 5 件物品 | `python tmp/gui_smoke_variations.py --db deliverables/pyfa-serenity-2.71.0-win/eve.db --pyfa-src pyfa-src` |
| `tmp/gui_smoke_esi.py` | ESI 导入/导出 flag 归一化（2026-12-16 修 HTTP 500） | **37** | `cd pyfa-src && python ../tmp/gui_smoke_esi.py` |
| `tmp/gui_smoke_ancillary.py` | locale `.name` 误用修复（2026-12-17，5 处）：纳米体 3 倍倍率 + 脉冲波投射器 radius 扣减，**zh/en 双跑** | **11 节 102 项** | `python tmp/gui_smoke_ancillary.py zh` 与 `python tmp/gui_smoke_ancillary.py en`（各跑一次） |
| `tmp/gui_smoke_locale_cleanup.py` | v7 遗留清理（2026-12-17）：10 类 locale 缺陷 + detached maxRange + boosterAdd 入口，**zh/en 双跑** | **14 节 33 项** | `python tmp/gui_smoke_locale_cleanup.py zh` 与 `python tmp/gui_smoke_locale_cleanup.py en` |

### `gui_smoke_ancillary.py` 的判定口径：双跑 stdout 必须字节级一致

这个脚本验的是「修复必须 locale 无关」，所以它不比对某个期望值，而是**比对两次运行**：

- **STDOUT 刻意 locale-neutral** —— 只输出 `typeName`（英文列）与数值，绝不输出 `Item.name` / `Group.displayName`。
  因此 `zh` 跑与 `en` 跑的 STDOUT 必须**字节级一致**。实测两侧均 9,065 B / 148 行 /
  sha256 `a8538036febd04699e66630a668b7456ed8de89171658d271c7155bf70a9c3d9`。
  这个一致性本身就是「修复后行为不再依赖 locale」的证据。
- **locale 相关的根因证据写 STDERR**（`tmp/ancillary_zh.err` / `tmp/ancillary_en.err`），
  里面才有 `name='纳米体修复粘合剂'` 这类会污染 diff 的内容。
- 参数是**位置参数**（`sys.argv[1]`），不是 `--lang`。
- 脚本自己拼 `gamedata_connectionstring` 指向 `pyfa-src/eve.db`，`saveddata` 用 `:memory:`，不需要额外传参。

**节 0 preflight 守护什么**（`gui_smoke_ancillary.py:167-200`）：断言 `Item.name != Item.typeName` 与
`Item.typeName == 'Nanite Repair Paste'`，不过关则写 stderr 并 `exit(2)`。

它守护的是**「当前 locale 环境是否真实生效」，不是「本轮修复是否正确」** —— 这两件事必须分清：

- 坏 import 顺序（`import eos.db` 早于 `set_lang`）下 `set_lang` 成 no-op，`Item.name` 静默返回英文，
  于是 `deliverables/07` 那 10 类 `.name` 缺陷**集体被掩盖**，会得到「全部正常」的假结论 —— preflight 拦的就是这个。
- 但 5 处修复读的是恒定英文列 `typeName`，**结构上不依赖 import 顺序**，坏顺序下主脚本 `RESULT: ALL PASS`
  是**真通过**，不是假绿。这正是修复方向鲁棒的证据。

其余 10 节覆盖：1 本地 4 款（33076/33101/33103/41503）｜2 远程 4 款（41476–41479）｜
3 `calculateSustainableTank` 两处（fit.py:1698/1745）｜4 非纳米体弹药必须 1 倍｜5 裂谷级 radius 扣减｜
6 换船动态扣减｜7 非投射器远程模块对照｜8 蓝图上游行为保留｜9 深渊突变路径（mutaplasmid）｜
10 边界不抛异常。

10e/10f/10g 曾打到 `owner` / `fit.ship` 为 None 的 `AttributeError` —— 那是
`eos/saveddata/module.py:318` / `:353` 的**既有上游脆弱性**。**v7 已加守卫**：未挂载时 maxRange
返回原值（无舰船可扣）、导弹返回 `None`；已挂载路径数值不变。v7 起 10f/10g 不再抛异常。
（10e 空 fit 仍会打到 `fit.py:552 in clear`，属另一个不相关既有路径。）

**v7 已改为加守卫**（历史记录：v6 曾定案「不加防御」，理由是加防御会让 en 从抛异常变成
返回未扣减值、`hasattr` 路径本就静默错值、`None` 语义无解）。v7 按用户「遗留清理」指令翻案：
未挂载模块读 `maxRange` 返回**原值**（无舰船可扣，不是错值）、`missileMaxRangeData` 返回 **`None`**
（`graphs/data/fitEwarStats/getter.py` 的 15 处 `mod.maxRange or 0` 走 `or 0` 兜底变 0，
但那本来就是「没挂载」的合理显示），已挂载路径数值逐项不变（裂谷级 499969 不变）。
**代价**：en 下 detached 行为从抛异常变成返回值 —— 这是有意的语义收敛，不再是「零变化」。
受影响面 15 个模块（9 款 T1/T2 + 6 款 Standup）；30 个 `typeName` 匹配项里另 15 个是蓝图/技能，
在构造函数阶段就被 `ValueError: Passed item is not a Module` 拦掉。

### `gui_smoke_esi.py` 怎么绕开 wx（踩过的坑）

**`service.port.esi` 不能直接 import。** 它会经 `service/port/__init__.py` → `efs.py` →
`gui.fitCommands.calc.module.localAdd` → `gui.fitCommands/__init__.py` → `gui.mainFrame` →
`gui.additionsPane` → … 拖进整条 wx 链，裸跑必然循环导入
（`ImportError: cannot import name 'Cargo' from partially initialized module`）。

- 正确做法：`importlib.util.spec_from_file_location('pyfa_port_esi', .../service/port/esi.py')`
  **绕过包 `__init__`** 直接按文件路径加载。
- 光 stub `gui.fitCommands.helpers` / `service.fit` / `service.market` **不够** ——
  `service/port/__init__.py` 仍会先拉 `efs.py`，报
  `AttributeError: 'NoneType' object has no attribute 'getGroup'`（`commandFitAdd.py:16` 在 class body
  里调 `sMkt.getGroup(1770)`）。
- **`service.market` 必须走真实实现**，stub 成空壳会让 E4e 假失败
  （`importESI` 靠 `sMkt.getItem(typeID, eager="group.category")`）。
- `service.fit` 的 stub 必须带 **`recalc` / `fill` 静态方法** —— `importESI` 末尾会调
  `sFit.recalc(fitobj)` / `sFit.fill(fitobj)`，stub 只返 `None` 会抛
  `AttributeError: 'NoneType' object has no attribute 'recalc'`。
- 样本 `tmp/_esi_sample.json` 是从真实账号抓的 ESI GET 返回（fitting_id 18433581，`Roaming`，
  奥内罗斯级，22 item / 17 种 flag，5 Cargo + 2 DroneBay）—— E4 拿它跑真 `importESI`。

### `gui_smoke_esi.py` 断言分组

| 组 | 内容 |
|---|---|
| E1 | `VALID_FLAG_NAMES` == 两服官方 spec enum（实测 `mine=43 spec=43 差=无`） |
| E2 | `flagToName` / `flagToId` 双向转换、非法整数/字符串 → None、`'Invalid'` → None、往返一致（14 项） |
| E3 | 子系统槽：`subSystemSlot` 属性 **1366** 值域 125..129；128→`SubSystemSlot3`；**129 夹到 `SubSystemSlot3`**（enum 无 Slot4，直接发会 500）；`subsystemFlagId(129)==128`（5 项） |
| E4 | 真实国服 payload 走 `importESI`：flag 全是字符串、全部可归一、归一后可排序（str/int 混排原来会 `TypeError`）、**货舱 5 / 无人机 2 非空**（修复前是 0 / 0）（8 项） |
| E5 | `exportESI` 的槽位递增映射产出 `['HiSlot0','HiSlot1','MedSlot0','LoSlot0','RigSlot0','ServiceSlot0']`，全部落在 enum 内（3 项） |
| E6 | 越界槽位返回 None：`HiSlot8` / `RigSlot3` / `ServiceSlot8` / `SubSystemSlot4`（服务端对 enum 外 flag 一律 500）；另两项断言 LoSlot/MedSlot 越界会撞到下一槽区基址的**已知 flag 空间重叠** —— 靠 `exportESI` 的 `slotNum[slot]` 分桶计数保证不真的发生（6 项） |


## GUI 冒烟（人工一次，CI 里用 smoke_check 代替）

```bash
cd deliverables/pyfa-serenity-2.71.0-win && ./pyfa.exe --debug
```

等 25–40s 后看三件事：

1. 进程存活（`tasklist | grep -i pyfa`）；
2. 日志在 `%USERPROFILE%\.pyfa\` 下（按日切分：`pyfa-YYYY-MM-DD.log`，加 `--debug` 时为 `pyfa_debug-YYYY-MM-DD.log`；加 `-r/--root` 则落在 exe 同级 `saveddata\`）。查无 `no such table` / `no such column` / `sqlalchemy` / `Traceback`；可接受的 WARNING 只有 `Missing icon file: renders/*.png`（图标资源，不影响功能）；
3. 启动前后 `eve.db` sha256 不变。

日志里应能看到 `Running in a frozen state.`、`Gamedata connection: …\pyfa-serenity-2.71.0-win\eve.db`、`Setting language to: zh_CN`。

## 失败排查

| 现象 | 原因 | 处理 |
|---|---|---|
| `ModuleNotFoundError: pyinstaller` | 没装打包器 | 去掉 `--skip-install` 重跑，或 `pip install "pyinstaller>=6"` |
| 打包中断言 `lang.mo` 过小或缺失 | `locale/zh_CN/LC_MESSAGES/lang.mo` 没编译（`build_exe.py` 会调 `scripts/compile_lang.py`） | 单独跑 `cd pyfa-src && python scripts/compile_lang.py`，确认 `pyfa-src/locale/zh_CN/LC_MESSAGES/lang.mo` 约 55 KB，再重打 |
| 界面仍是英文 | 用户配置里 `localeSettings.locale` 残留 `en_US`（默认值只对首启生效） | 不删也能改：设置页 General → Language 选中文重启；或 `pyfa.exe -i zh_CN`。彻底重置就清 `%USERPROFILE%\.pyfa\settings\` |
| 启动即崩，日志 `AttributeError: 'NoneType' object has no attribute 'typeName'` | 晨曦缺 AT 赛事船（Herald / Penitence），`ITEMS_FORCEGROUP` 53 个名字里 2 个拿到 `None` | 已修：`service/market.py:338` 加 `if i is not None`。若换回未打补丁的 pyfa 源，必须重新打这处 |
| 搜英文名搜不到 | `searchItems` 只查 `Item.name`（zh 列） | 已修：`eos/db/gamedata/queries.py:332`（`searchItems`）与 `:361`（`searchItemsRegex`）加 `items_table.c.typeName` OR 分支 |
| `no such table: xxx` | 用了旧 `eve.db` 或建表阶段没跑完 | 重跑 `build_serenity_db.py`（`init` 阶段建表），别手改库结构 |
| `no such column: typeName_zh` | `eos.config.lang` 没设成 `_zh`，ORM 按英文列名映射 | 检查 `eos.config.set_lang("zh")` 是否在 `import eos.db` **之前**调用 |
| DB 版本不符 / 关于页版本空白 | `metadata` 三键缺失 | `python -c "import sqlite3;print(sqlite3.connect('pyfa-src/eve.db').execute('select * from metadata').fetchall())"`，应为 `client_build=3866423` / `schema_version=4` / `dump_time` |
| `smoke_check` A8 失败 `same_db=False` | 包内 `eve.db` 是旧版 | 重新 `build_exe.py`，或手工 `cp pyfa-src/eve.db deliverables/pyfa-serenity-2.71.0-win/eve.db` |
| `smoke_check` A5 报 `no such column` | `pyfa-src` 与 `eve.db` 版本错配（换了源码没重建库） | 按「数据更新流程」全链重跑 |
| `smoke_check` A10 失败（变体=1） | `variationParentTypeID` 没落库 | 重跑 `build_serenity_db.py` 的 `invtypes` 阶段；`tq-sde/types.jsonl` 必须存在（`tq_sde.tq_all_types` 读它） |
| 右键装备没有「Variations」菜单 | 同上，`itemVariationChange.display()` 拿不到 2 个以上变体直接 `return False` | 同上 |
| 衍生菜单里全归「Tech I」一栏 | `metaGroupID` 没补上，`getMetaGroupByItem` 返回 None | 同上；校验项 D4 会报覆盖率低于 90% |
| 导出装配到游戏返回 `HTTP 500` | ESI 的 fittings 端点（GET/POST 都是）把 `flag` 定义成 **string enum**，pyfa 发整数。欧服对整数宽容，国服不宽容 —— 上游 pyfa master 至今没改 | 已修（M6）：`service/port/esi.py` 新增 `flagToName` / `flagToId` 双向映射，`exportESI` 全改发字符串；越界槽位跳过该条 + warning。跑 `tmp/gui_smoke_esi.py` 验 |
| 从游戏导入的装配**没有货舱和无人机** | 同一个 bug 的另一半：国服 GET 返回的 flag 100% 是字符串，`importESI` 拿整数比 —— `'Cargo' != 5`，全落 `else` 去 `Module(item)` 然后被丢弃 | 同上；`importESI` 先用 `flagToId()` 归一。回归铁证见 `deliverables/data-sources.md` M6 修复前后对比表（货舱 0→5、无人机 0→2） |
| 状态栏 / 日志只有裸 `HTTP Error 500` | `APIException.__str__` 只认 `error_description` / `message`，国服 4xx/5xx 响应体走 `error` 键 | 已修：`service/esiAccess.py` 补 `error` 键分支 + 新增 `APIException.error` property；`gui/esiFittings.py` 三处硬下标改走 `ex.error` |
| T3 装配导出 500，但其他装配正常 | `subSystemSlot` 属性 **1366**（不是 1380 —— 1380 是 `fitsToShipType`）值域 125..129；129 只被 16 个 "OLD …" 老子系统占用，enum 里只有 `SubSystemSlot0..3` | 已修：`subsystemFlagName()` 把索引夹到 3 以内 |
| 导出报 520 `InvalidFittingDataInvalidQuantity` | `quantity` 为 0 的条目 | 已修：`json.dumps` 前剔除 `quantity <= 0`；全空则抛 `ESIExportException` |
| 装填纳米体后装甲维修只有 1 倍；脉冲波投射器射程没扣舰船半径 | `eos/db/gamedata/item.py:60` 的 `"name": synonym("typeName{}".format(eos.config.lang))` 让 `Item.name` 在 zh 下返回中文，与英文字面量比较恒为 `False` | 已修（M7，5 处）：`effects.py:18627` / `:29671`、`fit.py:1698` / `:1745`、`module.py:317` 全部改比 `typeName`；倍率改读属性 `chargedArmorDamageMultiplier`（不再写死 3）。跑 `python tmp/gui_smoke_ancillary.py zh` 与 `… en`，两次 STDOUT 必须字节级一致 |
| 环境效果「Metaliminal Storm」子菜单 zh 下全空 | 4 个 pattern 对中文信标名 0 命中；Electrical/Plasma 的 `msgstr` 为空，Exotic/Gamma 译名与实际信标名不匹配 | **未修**：属翻译数据缺失，补 `pyfa-src/locale/zh_CN/LC_MESSAGES/lang.po` 而非改代码（`gui/builtinContextMenus/envEffectAdd.py:157`） |
| 导弹伤害类型全为「未知」 | `getDominantDamageType` 按本地化列比较，zh 下 1039/1039 弹药恒返 `'unknown'` | **未修**：`graphs/data/fitApplicationProfile/calc/launcher.py:404`，与 M7 同源 |
| detached module 读 `maxRange` 抛 `AttributeError` | `eos/saveddata/module.py` 的 `maxRange` / `missileMaxRangeData` 两处 `self.owner.ship` 解引用 | **v7 已修**：加 `owner is not None and owner.ship is not None` 守卫 —— 未挂载时 maxRange 返回原值、导弹返回 `None`；已挂载数值不变（裂谷级 499969）。受影响面 15 个模块（9 款 T1/T2 + 6 款 Standup） |
| 界面静默变英文，且遗留清单「全都正常」 | `eos/config.py` 的 `set_lang` 晚于 `import eos.db` 执行 —— `item.py:60` 的 `name` synonym 在 import 时就绑定到 `typeName{lang}` 列，进程内改 lang 不重新绑定 | **未修、无测试守护**（`pyfa-src/tests/` 下无任何守护该顺序的测试，`tests/test_locale/` 是文件系统编码测试与此无关）。**不是「修复失效」**：5 处修复读恒定英文列 `typeName`，坏顺序下数值仍全对；真实后果是显示层退回英文 **+ `deliverables/07` 那 10 类缺陷集体不可复现**（`.name` 返英文 → 所有 `.name == '<英文字面量>'` 的缺陷开始正常工作 → 排查时会得到假结论）。`tmp/gui_smoke_ancillary.py` **节 0 preflight** 断言 `Item.name != Item.typeName` 守这条，但它在 `tmp/` 不进 CI |
| 蛇鹈级拿不到三个战术模式切换项 | `eos/saveddata/ship.py:129` `__getModeItems` 的守卫 `group.name != "Tactical Destroyer" and item.name != "Anhinga"` —— zh 下 `item.name` 返「蛇鹈级」，两个条件都 True → 恒 return None | **未修**，已在 `deliverables/07` §2.2.8。入口是 **`__getModeItems`**（`:123`，私有，走 `_Ship__getModeItems`），**不是** `validateModeItem`（`:103`，签名 `(self, item, owner=None)`，只消费 `__modeItems`）。34317 忏悔者级 / 89808 贼鸥级走 `group.name` 分支不受影响 |

## TQ 结构表缺失兜底

`--tq-dir` 的 `fsd_built/*.0.json` 提供的是**宁静服**结构表：市场组树、元分组、dogma 单位、克隆等级。

- **必填**：`marketgroups.0.json`（`invmarketgroups` 2,127 行）。缺了市场浏览器整棵树为空，且 `invtypes.marketGroupID` 外键悬空 → `validate_db.py` 的 A2 直接 FAIL。此文件不可缺。
- **可缺**：`metagroups.0.json`（缺则 `invmetagroups` 空，物品元分级全 NULL，装配页不显示 T1/T2 标签）、`dogmaunits.0.json`（缺则 `dgmattribs.unitID` 全空 → A6 无数据可比，单位显示退化）、`clonegrades.0.json`（缺则 `alphaClones` 空，克隆页无数据）。
- **兜底行为**：`stage_struct.py` 读不到文件时该阶段写 0 行并记 `build.log`，不中断构建；随后由 `validate_db.py` 暴露（缺市场树 → A2；缺单位 → A6 口径退化）。
- **已知降级**：市场分类名用宁静服名称（ADR-5），晨曦若改过分类树不会体现。

## 数据更新流程

晨曦客户端升级、或想换一版数据时，整链重跑，别在旧库上补：

```bash
# 0) 备份旧产物
cp pyfa-src/eve.db pyfa-src/eve.db.bak

# 1) 重采原始数据（放到 serenity-raw/ 和 tq-struct/，覆盖同名文件）
#    ESI 采集器本版未落盘为脚本，需自行实现或复用上游 dump 工具：
#    端点 https://ali-esi.evepc.163.com/latest/ ，路径 /universe/types/?page=N
#         /universe/types/{id}/ 、/universe/groups/ 、/universe/categories/
#         /dogma/attributes/ 、/dogma/effects/ ，page 翻页全量拉取，落 jsonl 一行一个对象
#    OLA 出谷与 TQ 结构表用来源方提供的导出，保持文件名不变

# 2) 重建（务必先删库：写入是 INSERT OR REPLACE，不删会残留上一版的旧行）
rm -f pyfa-src/eve.db
python tools/serenity/build_serenity_db.py --esi-dir serenity-raw/esi --ola-dir serenity-raw/ola/jsonl --tq-dir tq-struct --tq-sde-dir tq-sde --out pyfa-src/eve.db --pyfa-src pyfa-src

# 3) 校验（B9 的阈值是从源派生的，数据变了会自动对齐）
python tools/serenity/validate_db.py --db pyfa-src/eve.db --pyfa-src pyfa-src --report deliverables/validation-report.md --esi-dir serenity-raw/esi --ola-dir serenity-raw/ola/jsonl --tq-dir tq-struct --log tools/serenity/build.log

# 4) 重打包 + 冒烟
python tools/serenity/build_exe.py --pyfa-src pyfa-src --db pyfa-src/eve.db --out-dir deliverables --name pyfa-serenity-2.71.0-win --clean
python tools/serenity/smoke_check.py --db pyfa-src/eve.db --pyfa-src pyfa-src --exe-dir deliverables/pyfa-serenity-2.71.0-win --report deliverables/smoke-report.txt
```

换数据版本后同步改三处：`build_serenity_db.py` 的 `CLIENT_BUILD`、`deliverables/data-sources.md` 的版本行、`deliverables/README.txt` 的版本号。

## 自测

```bash
python tools/serenity/serenity_common.py
python tools/serenity/build_serenity_db.py --help
python tools/serenity/validate_db.py --help
python tools/serenity/build_exe.py --help
python tools/serenity/smoke_check.py --help
```

## 设计约定（详见 `deliverables/03-技术方案.md`）

- **G2 建表**：`eos.config.gamedata_connectionstring` 指向目标 DB → `import eos.db` → `gamedata_meta.create_all()`；建完 `dispose()`，写数据改裸 `sqlite3`。
- **G3 列名自适应**：`insert_rows` 用 `PRAGMA table_info` 取真实列，未命中的列静默丢弃。
- **G4 阶段顺序**：参考结构表先落 → 主表 → dogma → traits → 兜底 → metadata。
- **G5 归一化**：`as_bool` 吃 bool/0-1/`"true"`/None；`unmangle` 去 FSD 前导 `_`；`norm_dict` 归 reqskills。
- **G6 引用闭合**：悬空引用丢行 + 计数 + 记 `build.log`。
