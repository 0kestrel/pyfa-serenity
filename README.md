# pyfa-serenity

EVE Online 配船工具 **pyfa** 的国服（晨曦 / Serenity）数据版。中文界面，离线可用，自带国服舰船、装备和加成数据，解压就能用。

**[下载 Windows 版（ZIP）](https://github.com/0kestrel/pyfa-serenity/releases/download/v2.71.0-serenity/pyfa-serenity-2.71.0-win.zip)** · [更新说明](#最近更新)

本次更新的是程序，**只替换 `eve.db` 不会获得网络和界面优化**。旧版用户请先关闭程序，将完整 ZIP 解压到新目录。

## 安装

1. 到 [Releases · v2.71.0-serenity](https://github.com/0kestrel/pyfa-serenity/releases/tag/v2.71.0-serenity) 下载 `pyfa-serenity-2.71.0-win.zip`（约 121 MiB）
2. 解压到可写的新文件夹，保留 `pyfa.exe` 同级的 `app` 目录和 `eve.db`
3. 双击 `pyfa.exe`

默认沿用用户目录下的 `.pyfa` 存档。升级前建议备份，不要让两个版本同时打开同一份存档。想先隔离试用，可在新版程序目录打开 PowerShell，运行 ` .\pyfa.exe --savepath "$PWD\trial-profile" `。

- 界面默认中文，不用手动设置（命令行 `-i zh_CN` 仍可覆盖）
- 数据版本在菜单「关于」→ EVE Data Version 里看，当前是 `3866423`
- 数据文件 `eve.db` 就放在 `pyfa.exe` 旁边，可以单独替换

### 只更新数据

从 Release 下载 `eve.db`，覆盖 `pyfa.exe` 同级的同名文件，重启程序即可。如果这次更新涉及程序本身，还是要重新下载完整 ZIP。

### 校验和

下载后可以核对一下，确认文件完整：

```
eve.db                        89,858,048 B  7b5b356f74b007ba38ad1c0f7a20d31bc2cc96bd8cb40039f570877d98a84add
pyfa-serenity-2.71.0-win.zip 126,351,901 B  698978330c806566933218834f0e68de4ed66503085f781454771c5e74228e4e
pyfa.exe（包内）              17,497,023 B  70d0f7ab62d52d6541190fc0b22b6c0a5de50ece7b66f025d63dc387631b78bb
```

## 最近更新

**2026-12-27 · 弱网下继续配船，大列表更快可用**

- **网络与角色**：角色同步、装配导入导出、删除和突变装备查询在后台执行。临时网络故障时，安全读取最多重试一次；导出和删除不会自动重发。若写入超时，请先刷新列表核对结果。批量删除可以停止尚未发送的操作。
- **市场估价**：新配置默认使用晨曦 CEVE，已有配置保留原价格源。相同报价请求会合并，缓存有效时不联网。取价失败会标出过期报价，缺价显示“—”，晨曦缺价不跨服取价。
- **搜索和列表**：舰船与配船列表分批显示，不用等待全部条目加载。快速更换搜索词、角色或报价来源时，迟到的旧结果不会覆盖当前内容。

离线测试中，320 条配船的首屏布局从 **593 ms 降至 15 ms**，全部加载从 593 ms 降至 521 ms（隐藏 wx 窗口，3 轮中位数，不含屏幕绘制）。模拟请求延迟 5 秒时，50 ms 界面定时器的最大间隔为 67 ms。测试未使用真实账号或线上写入，实际联网速度取决于网络和服务端。

**2026-12-27 · 启动更快，内存更省**

重做了桌面版的加载路径：市场、舰船、搜索和配船查询改为批量执行，技能效果在第一次计算时才加载，图表和 ESI 只在用到时初始化，舰船列表切换后控件能正确释放。实测数据（各 4 次取中位数）：

- 新配置首次启动：4.59 s → 2.29 s
- 已有配置重开：3.08 s → 2.16 s
- 重开 5 秒后的空闲内存：工作集 190 → 149 MiB，私有内存 252 → 119 MiB

数据和图标都没变。旧版用户请重新下载完整 ZIP，解压到新目录再启动。

**2026-12-26 · 补齐 24 艘舰船图标**

★弥米尔级等 24 艘国服舰船的 32px / 64px 图标已补上，舰船列表和已有配船不再显示 No Image。本次只加了 48 张图片。

**2026-12-26 · 国服星标舰船加成修复**

[2690ccb](https://github.com/0kestrel/pyfa-serenity/commit/2690ccbbab4efb6c0417e3089b240679126772d2) 补齐 6 艘国服 ★ 舰船的 17 项效果，修正 ★Tiamat 能量中和器与掠能器的吸取量、最佳射程和失准范围。只替换 eve.db 拿不到这项修复，需要换程序。

## 和原版 pyfa 的区别

原版 pyfa 只用欧服（Tranquility）数据，这个版本换成了国服（晨曦 / Serenity）：

- **数据源**：网易 ESI + 晨曦客户端 OLA 出谷 + 欧服 TQ SDE 补缺。合并规则是国服优先：国服有的用国服，两边都有的用国服版本，国服没有的用欧服补上
- **默认中文**：界面强制默认中文，原版 pyfa 留下的英文配置也会被覆盖
- **数据外置**：`eve.db` 放在 `pyfa.exe` 同级，可以直接替换
- **自带构建工具**：用 `tools/serenity/` 自己重建 eve.db，不再走原版 `db_update.py` 拉欧服数据

数据来源和口径见 `docs/serenity/data-sources.md`。

## 目录

| 路径 | 内容 |
|---|---|
| `eos/` `gui/` `service/` `graphs/` … | 原版 pyfa v2.71.0 源码 + 本 fork 的改动 |
| `tools/serenity/` | 国服数据构建和校验工具链，详见 `tools/serenity/README.md` |
| `docs/serenity/` | 过程文档：需求、设计、技术方案、验收报告、数据源说明 |
| `configforced.py` | 打包运行时决定 eve.db 路径和默认语言 |

## 数据版本

- 国服客户端 build **3866423**
- 行数：`invtypes` 57,536 / `invgroups` 1,674 / `invmarketgroups` 2,177 / `dgmattribs` 3,112 / `dgmeffects` 3,838 / `dgmtypeattribs` 845,679 / `dgmtypeeffects` 63,869 / `invtraits` 753 / `mutaplasmids` 441
- 校验：`validate_db.py` 27/27 PASS，`smoke_check.py` 11/11 PASS

## 自己构建（可选）

仓库里不放 `eve.db`（86 MB，被 .gitignore 忽略），也不放原始数据。想重建需要先准备这几份输入：

| 参数 | 目录 | 内容 |
|---|---|---|
| `--esi-dir` | `serenity-raw/esi` | 国服 ESI 快照（types / groups / categories / attributes / effects / marketgroups，中英双语） |
| `--ola-dir` | `serenity-raw/ola/jsonl` | 晨曦客户端 OLA 出谷（items / ships / blueprints …） |
| `--tq-dir` | `tq-struct` | TQ 结构表（fsd_built / fsd_lite） |
| `--tq-sde-dir` | `tq-sde` | 欧服 TQ SDE（types / typeDogma / dogmaEffects / traits …） |
| `--wiki-dir` | `serenity-raw/wiki` | 晨曦 WIKI《船体加成》快照（`hull_bonus.json`） |

然后在仓库根目录依次执行：

```bash
# 1) 构建 eve.db（16 个阶段）
python tools/serenity/build_serenity_db.py \
  --esi-dir serenity-raw/esi --ola-dir serenity-raw/ola/jsonl \
  --tq-dir tq-struct --tq-sde-dir tq-sde --wiki-dir serenity-raw/wiki \
  --out eve.db --pyfa-src .

# 2) 校验（27 项断言，FAIL 退 1）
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

## 源码改动一览

相对原版 pyfa，主要动了这些地方：

| 文件 | 改动 |
|---|---|
| `config.py` / `configforced.py` | 强制默认中文；eve.db 外置到 exe 同级 |
| `eos/db/gamedata/queries.py` | `searchSkills` 支持中英双列；中文搜索 `searchItems` 加 `typeName` OR 分支 |
| `eos/effects.py` | 适配国服 effect 语义，补齐 6 艘国服 ★ 舰船的 17 项效果 |
| `eos/saveddata/{fit,module,ship}.py` | `maxRange` 守卫、`__repr__` 守卫、locale 列误用修复 |
| `graphs/data/fitApplicationProfile/calc/{charges,launcher}.py` | 按 `typeName`（英文列）匹配，避免 locale 下误判 |
| `gui/builtinAdditionPanes/projectedView.py` | 无人机排序走 `marketGroupName`（英文列） |
| `gui/builtinContextMenus/__init__.py` + **新增** `boosterAdd.py` | 市场右键「添加增效剂」入口 |
| `gui/builtinContextMenus/{cargoAddAmmo,fitPilotSecurity}.py` | locale 列误用修复 |
| `gui/esiFittings.py` / `service/esiAccess.py` / `service/port/esi.py` | ESI 导入导出 flag 归一化（修 HTTP 500） |
| `service/network.py` / `service/esi.py` / `service/esiAccess.py` | 连接复用、分项开关、请求超时、后台任务与角色令牌刷新合并 |
| `service/price.py` / `service/marketSources/` | 按来源和星系管理缓存，合并重复报价 |
| `gui/shipBrowser.py` / `gui/builtinShipBrowser/` | 列表分批布局、延迟创建编辑框、丢弃失效搜索结果 |
| `tests/test_serenity_*.py` | 网络、ESI、价格、装配窗口和搜索的离线回归测试 |
| `gui/mainFrame.py` | 启动期语言设置 |
| `pyfa.py` / `pyfa.spec` | 打包与启动适配（`configforced` 进 import） |
| `service/{ammo,market,settings}.py` / `service/port/xml.py` | 按 `typeName` / `marketGroupName` 匹配，避免 zh locale 下 synonym 误判 |
| `locale/zh_CN/LC_MESSAGES/lang.po` | 补译文 |
| `tools/serenity/` | **新增** 数据构建与校验工具链 |
| `docs/serenity/` | **新增** 过程文档 |

另外桌面版还做了一轮性能和结构优化（25 个文件，净减 919 行）：查询批量化、技能效果延迟加载、图表与 ESI 按需初始化、列表控件正确释放。细节见 2026-12-27 的更新说明。

## Fork 说明与许可

本项目 fork 自 [pyfa-org/Pyfa](https://github.com/pyfa-org/Pyfa)（GNU GPL v3.0），基于上游 `v2.71.0`（commit `42df937597d87c5a63dafae943c8d2b96846893d`）。原版 pyfa 由 Kadesh（DarkFenX）、Sable Blitzmann 及众多贡献者开发。本项目适配国服数据并优化桌面版网络请求和界面交互，未获得上游任何形式的背书。原版许可与版权声明保留。

本项目沿用原版 pyfa 的 **GNU General Public License v3.0**，见 `LICENSE`。原版 pyfa 版权归其作者所有；本 fork 的改动同样以 GPL v3.0 发布。

## CCP Copyright Notice

EVE Online, the EVE logo, EVE and all associated logos and designs are the intellectual property of CCP hf. All artwork, screenshots, characters, vehicles, storylines, world facts or other recognizable features of the intellectual property relating to these trademarks are likewise the intellectual property of CCP hf. EVE Online and the EVE logo are the registered trademarks of CCP hf. All rights are reserved worldwide. All other trademarks are the property of their respective owners. CCP hf. has granted permission to pyfa to use EVE Online and all associated logos and designs for promotional and information purposes on its website but does not endorse, and is not in any way affiliated with, pyfa. CCP is in no way responsible for the content on or functioning of this program, nor can it be liable for any damage arising from the use of this program.
