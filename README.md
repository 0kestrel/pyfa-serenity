# pyfa-serenity

**EVE Online 装配工具 pyfa 的晨曦（Serenity，网易国服）数据版** —— 中文界面、离线可用、数据取自国服。

> **Fork 声明**
> 本项目 **fork 自 [pyfa-org/Pyfa](https://github.com/pyfa-org/Pyfa)**（GNU GPL v3.0），
> 基于上游 `v2.71.0`（commit `42df937597d87c5a63dafae943c8d2b96846893d`）。
> 原版 pyfa 由 Kadesh（DarkFenX）、Sable Blitzmann 及众多贡献者开发，
> 本项目仅做「改用国服数据」的改造，**未获得上游任何形式的背书**。
> 原版功能、界面、许可与版权声明全部保留（见文末「License」与「CCP Copyright Notice」）。

## 这个 fork 做了什么

原版 pyfa 只吃欧服（Tranquility / TQ）数据。本项目把它改成吃**国服（晨曦 / Serenity）**数据：

- **数据源换国服**：网易 ESI（`serenity-raw/esi`）+ 晨曦客户端 OLA 出谷（`serenity-raw/ola`）+ 欧服 TQ SDE 补缺；
  合并口径为「国服有 → 用国服；两边都有 → 用国服版本；国服没有 → 欧服补」
- **中文强制默认**：界面中文，`config.py` / `configforced.py` 强制默认中文（命令行 `-i zh_CN` 仍可覆盖）
- **数据文件外置**：`eve.db` 放在 `pyfa.exe` 同级目录，用户可直接替换数据文件
- **eve.db 由本仓库的工具链自行构建**，不再用原版 `db_update.py` 拉欧服数据

### 相对原版 pyfa 的源码改动（23 个文件 + 2 个新增）

| 文件 | 改动 |
|---|---|
| `config.py` / `configforced.py` | 强制默认中文；eve.db 外置到 exe 同级 |
| `eos/db/gamedata/queries.py` | `searchSkills` 支持中英双列；中文搜索 `searchItems` 加 `typeName` OR 分支 |
| `eos/effects.py` | 适配国服 effect 语义 |
| `eos/saveddata/{fit,module,ship}.py` | `maxRange` 守卫、`__repr__` 守卫、locale 列误用修复 |
| `graphs/data/fitApplicationProfile/calc/{charges,launcher}.py` | 按 `typeName`（英文列）匹配，避免 locale 下误判 |
| `gui/builtinAdditionPanes/projectedView.py` | 无人机排序走 `marketGroupName`（英文列） |
| `gui/builtinContextMenus/__init__.py` + **新增** `boosterAdd.py` | 市场右键「添加增效剂」入口 |
| `gui/builtinContextMenus/{cargoAddAmmo,fitPilotSecurity}.py` | locale 列误用修复 |
| `gui/esiFittings.py` / `service/esiAccess.py` / `service/port/esi.py` | ESI 导入导出 flag 归一化（修 HTTP 500） |
| `gui/mainFrame.py` | 启动期语言设置 |
| `pyfa.py` / `pyfa.spec` | 打包与启动适配（`configforced` 进 import） |
| `service/{ammo,market,settings}.py` / `service/port/xml.py` | 按 `typeName` / `marketGroupName` 匹配，避免 zh locale 下 synonym 误判 |
| `locale/zh_CN/LC_MESSAGES/lang.po` | 补译文 |
| `tools/serenity/` | **新增** 数据构建与校验工具链（见下） |
| `docs/serenity/` | **新增** 本项目的过程文档（需求 / 设计 / 技术方案 / 验收报告 / 数据源说明） |

> 说明：`eve.db`（约 86 MB）被 `.gitignore` 忽略，不进源码树。
> 成品可从 **[Releases](https://github.com/0kestrel/pyfa-serenity/releases/tag/v2.71.0-serenity)** 下载：
> `pyfa-serenity-2.71.0-win.zip`（Windows 交付包，解压即用）与 `eve.db`（单独的数据文件，可替换）。
> 要自行重建，见下方「构建」一节。

## 下载 / 安装（Windows）

**2026-12-27 性能优化**：桌面版加载、内存与代码精简优化（市场/舰船/搜索/配船查询批量化，技能效果首次计算批量加载，图表与 ESI 按需初始化，舰船列表控件正确释放）。与上一包相比：新配置首次启动 4.59 s → 2.29 s，已有配置重开 3.08 s → 2.16 s；重开后空闲工作集 190 MiB → 149 MiB、私有内存 252 MiB → 119 MiB（各 4 次实测中位数）。数据库与图标不变，请完整解压新版 ZIP，不要只替换数据库。

**2026-12-26 舰船图标更新**：补齐 ★弥米尔级等 24 艘晨曦舰船的 32 和 64 像素图标，舰船列表和已有配船可离线显示。本次仅新增 48 张图片，程序和数据库与上一修复包相同。请完整解压新版 ZIP，不要只替换数据库。

**2026-12-26 Windows 修复**：[2690ccb](https://github.com/0kestrel/pyfa-serenity/commit/2690ccbbab4efb6c0417e3089b240679126772d2) 补齐 6 艘国服 ★ 舰船的 17 项效果，修正 ★Tiamat 能量中和器与掠能器的吸取量、最佳射程和失准范围。旧版用户请重新下载下方 ZIP，完整解压到新目录后启动新版 `pyfa.exe`。只替换 `eve.db` 无法获得本次修复。

1. 打开 [Releases · v2.71.0-serenity](https://github.com/0kestrel/pyfa-serenity/releases/tag/v2.71.0-serenity)
2. 下载 `pyfa-serenity-2.71.0-win.zip`（125,904,934 B）
3. 解压整个 `pyfa-serenity-2.71.0-win` 文件夹（**不要**放进 `C:\Program Files`，pyfa 要在同目录写配置）
4. 双击 `pyfa.exe` —— 首次启动会解压图标缓存，慢 20–40 秒属正常
5. 界面中文，数据版本在 About / 关于 → EVE Data Version 显示 `3866423`

只换数据不换程序：从 Release 下 `eve.db`，覆盖 `pyfa.exe` 同级的 `eve.db`，重启即可。

### 校验和

```
eve.db                        89,858,048 B  7b5b356f74b007ba38ad1c0f7a20d31bc2cc96bd8cb40039f570877d98a84add
pyfa-serenity-2.71.0-win.zip 125,904,934 B  2e1aa88a11a3eacabc1fe8d9c6c1e50becfc2a26a68f5f89dd0441f83ee032b7
pyfa.exe（包内）              17,498,851 B   7663d9ac44b7743a224ef63da81e6e5774a07041ffd187cedd65c224cba1e52f
```

## 目录

| 路径 | 内容 |
|---|---|
| `eos/` `gui/` `service/` `graphs/` … | 原版 pyfa v2.71.0 源码（含本 fork 的 23 个改动） |
| `tools/serenity/` | 国服数据构建 + 校验工具链（详见 `tools/serenity/README.md`） |
| `docs/serenity/` | 过程文档：需求说明书 / 产品设计 / 技术方案 / 验收报告 / 数据源说明 |
| `configforced.py` | 新增：打包态下 eve.db 路径与默认语言 |

## 构建（需要原始数据）

本仓库不含原始数据（体积过大）。要重建 `eve.db`，需要准备四类输入目录：

| 参数 | 目录 | 内容 |
|---|---|---|
| `--esi-dir` | `serenity-raw/esi` | 国服 ESI 快照（types/groups/categories/attributes/effects/marketgroups 中英双语） |
| `--ola-dir` | `serenity-raw/ola/jsonl` | 晨曦客户端 OLA 出谷（items / ships / blueprints …） |
| `--tq-dir` | `tq-struct` | TQ 结构表（fsd_built / fsd_lite） |
| `--tq-sde-dir` | `tq-sde` | 欧服 TQ SDE（types / typeDogma / dogmaEffects / traits …） |
| `--wiki-dir` | `serenity-raw/wiki` | 晨曦 WIKI《船体加成》快照（`hull_bonus.json`） |

```bash
# 在仓库根目录执行；--pyfa-src 指本仓库（ORM 定义来源），--out 指 eve.db 落点

# 1) 构建 eve.db（16 个阶段）
python tools/serenity/build_serenity_db.py \
  --esi-dir serenity-raw/esi --ola-dir serenity-raw/ola/jsonl \
  --tq-dir tq-struct --tq-sde-dir tq-sde --wiki-dir serenity-raw/wiki \
  --out eve.db --pyfa-src .

# 2) 校验（27 项断言，写报告，FAIL 退 1）
python tools/serenity/validate_db.py --db eve.db --pyfa-src . \
  --report deliverables/validation-report.md \
  --esi-dir serenity-raw/esi --ola-dir serenity-raw/ola/jsonl \
  --tq-dir tq-struct --wiki-dir serenity-raw/wiki --log tools/serenity/build-stage.log

# 3) 打包 Windows onedir
python tools/serenity/build_exe.py --pyfa-src . --db eve.db \
  --out-dir deliverables --name pyfa-serenity-2.71.0-win --clean

# 4) headless 冒烟（11 条断言）
python tools/serenity/smoke_check.py --db eve.db --pyfa-src . \
  --exe-dir deliverables/pyfa-serenity-2.71.0-win --report deliverables/smoke-report.txt
```

数据来源与口径详见 `docs/serenity/data-sources.md`；断言明细见 `docs/serenity/validation-report.md`。

## 数据版本

- 国服客户端 build **3866423**
- 数据行数：`invtypes` 57,536 / `invgroups` 1,674 / `invmarketgroups` 2,177 / `dgmattribs` 3,112 /
  `dgmeffects` 3,838 / `dgmtypeattribs` 845,679 / `dgmtypeeffects` 63,869 / `invtraits` 753 / `mutaplasmids` 441
- 校验：`validate_db.py` 27/27 PASS，`smoke_check.py` 11/11 PASS

## License

本项目沿用原版 pyfa 的 **GNU General Public License v3.0**，见 `LICENSE`。
原版 pyfa 版权归其作者所有；本 fork 的改动同样以 GPL v3.0 发布。

## CCP Copyright Notice

EVE Online, the EVE logo, EVE and all associated logos and designs are the intellectual property of CCP hf. All artwork, screenshots, characters, vehicles, storylines, world facts or other recognizable features of the intellectual property relating to these trademarks are likewise the intellectual property of CCP hf. EVE Online and the EVE logo are the registered trademarks of CCP hf. All rights are reserved worldwide. All other trademarks are the property of their respective owners. CCP hf. has granted permission to pyfa to use EVE Online and all associated logos and designs for promotional and information purposes on its website but does not endorse, and is not in any way affiliated with, pyfa. CCP is in no way responsible for the content on or functioning of this program, nor can it be liable for any damage arising from the use of this program.
