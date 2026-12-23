# pyfa-serenity | tools/serenity/smoke_check.py | Python 3.13 | 依赖: 标准库 + pyfa-src
"""T7 headless 冒烟：不启动 GUI，直接把 eve.db 喂给 eos.db 跑真实查询链。

用法:
    python tools/serenity/smoke_check.py --db pyfa-src/eve.db --pyfa-src pyfa-src \
        --exe-dir deliverables/pyfa-serenity-2.71.0-win --report deliverables/smoke-report.txt

退出码 0 = 全部 PASS；1 = 任一 FAIL 或初始化失败。
saveddata 强制走内存库，避免 headless 造出 saveddata.db 污染源码目录。
"""
import argparse
import hashlib
import io
import json
import os
import random
import sys
import time
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))

# Rifter：晨曦 3866423 里 typeID 保持 TQ 编号，中英名/属性/前置技能齐全，最稳的基准样本
RIFTER_ID = 587
RIFTER_EN = "Rifter"
RIFTER_ZH = "裂谷级"
RIFTER_GROUP_EN = "Frigate"
RIFTER_MAXVEL = 365.0
RIFTER_SKILL = {3329: 1}  # Minmatar Frigate I
# 损伤控制 I（2046）：衍生链最全的模块之一，16 个变体横跨 Tech I/II/故事线/势力/官员/异变六档，
# 是验证 variationParentTypeID + metaGroupID + metaLevel 三列联动的最佳样本
VARIATION_PARENT_ID = 2046
SAMPLE_SIZE = 200


# ---------------------------------------------------------------- 结果收集

class Report:
    """逐条断言收集，最后统一出口；表头对齐用固定列宽。"""

    def __init__(self):
        self.rows = []
        self.notes = []

    def add(self, code, desc, ok, actual="", note=""):
        self.rows.append((code, desc, "PASS" if ok else "FAIL", str(actual), note))
        return ok

    def note(self, text):
        self.notes.append(text)

    @property
    def failed(self):
        return [r for r in self.rows if r[2] == "FAIL"]

    def render(self, meta):
        out = io.StringIO()
        out.write("pyfa-serenity · headless smoke check\n")
        out.write("=" * 78 + "\n")
        for k, v in meta:
            out.write("%-14s %s\n" % (k + ":", v))
        out.write("-" * 78 + "\n")
        out.write("%-5s %-46s %-5s %s\n" % ("ID", "断言", "结果", "实测"))
        out.write("-" * 78 + "\n")
        for code, desc, res, actual, _note in self.rows:
            out.write("%-5s %-46s %-5s %s\n" % (code, desc, res, actual))
        out.write("-" * 78 + "\n")
        if self.notes:
            out.write("备注\n")
            for n in self.notes:
                out.write("  - %s\n" % n)
            out.write("-" * 78 + "\n")
        total, fail = len(self.rows), len(self.failed)
        out.write("结论: %s — %d/%d PASS\n" % ("PASS" if fail == 0 else "FAIL", total - fail, total))
        if fail:
            out.write("失败项: %s\n" % ", ".join(r[0] for r in self.failed))
        return out.getvalue()


def sha256_file(path, chunk=1 << 20):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(chunk), b""):
            h.update(block)
    return h.hexdigest()


def _read_ids(db_path, sql):
    """只读取一列 ID（mode=ro 由 SQLite 内核兜底，绝不给脚本写库的机会）。"""
    import sqlite3
    uri = "file:%s?mode=ro" % os.path.abspath(db_path).replace("\\", "/")
    conn = sqlite3.connect(uri, uri=True)
    try:
        return [r[0] for r in conn.execute(sql)]
    finally:
        conn.close()


# ---------------------------------------------------------------- eos.db 引导

def bootstrap(pyfa_src, db_path):
    """按 pyfa 的真实启动顺序接上 gamedata 库，返回 (eos 包, eos.db 模块)。

    不 import 顶层 config.py —— 它拉 wx、读 version.yml、写用户目录。
    """
    pyfa_src = os.path.abspath(pyfa_src)
    if not os.path.isdir(os.path.join(pyfa_src, "eos")):
        raise SystemExit("pyfa-src 无效（缺 eos/）: %s" % pyfa_src)
    if pyfa_src not in sys.path:
        sys.path.insert(0, pyfa_src)

    import eos.config
    eos.config.gamedata_connectionstring = "sqlite:///" + os.path.abspath(db_path)
    eos.config.saveddata_connectionstring = "sqlite:///:memory:"
    eos.config.set_lang("zh")

    import eos.db
    return eos, eos.db


# ---------------------------------------------------------------- 断言

def run_checks(eos, edb, rep, exe_dir=None, db_path=None, sample=SAMPLE_SIZE, db_hash_before=None):
    from eos.gamedata import Item

    rep.add("A0", "locale 生效（eos.config.lang == '_zh'）", eos.config.lang == "_zh",
            repr(eos.config.lang))

    item = edb.getItem(RIFTER_ID)
    if item is None:
        rep.add("A1", "Item(%d) 存在" % RIFTER_ID, False, "None")
        for code, desc in (("A2", "group/category 名称非空"), ("A3", "属性条数与 maxVelocity"),
                           ("A4", "reqskills 含 3329:1"), ("A6", "市场组父子链"), ("A7", "中英双搜"),
                           ("A10", "衍生型号菜单取数链"),
                           ("A8", "包内文件与 eve.db 一致"), ("A9", "eve.db 未被写入")):
            rep.add(code, desc, False, "前置 A1 失败")
        return

    # A1 中文名走 synonym(typeName_zh)，英文名留 typeName 列
    ok = item.name == RIFTER_ZH and item.typeName == RIFTER_EN
    rep.add("A1", "Item(%d) name=裂谷级 / typeName=Rifter" % RIFTER_ID, ok,
            "%s / %s" % (item.name, item.typeName))

    # A2 分组链中文可读（group.name 英文列、displayName 是 locale 列）
    gname, gdisp, cname = item.group.name, item.group.displayName, item.category.name
    ok = bool(gname) and bool(gdisp) and bool(cname) and gname == RIFTER_GROUP_EN
    rep.add("A2", "group.name/displayName/category.name 非空", ok,
            "%s / %s / %s" % (gname, gdisp, cname))

    # A3 属性条数 + maxVelocity：Item 无 getModifiedItemAttr（那在 fit 侧），裸取值用 getAttribute
    attrs_n = len(item.attributes)
    maxvel = item.getAttribute("maxVelocity")
    ok = attrs_n > 50 and maxvel is not None and abs(float(maxvel) - RIFTER_MAXVEL) <= 1.0
    rep.add("A3", "属性条数>50 且 maxVelocity≈365(±1)", ok, "attrs=%d maxVelocity=%s" % (attrs_n, maxvel))

    # A4 reqskills 是 JSON 文本，key 为字符串
    skills = {}
    try:
        raw = item.reqskills
        skills = {int(k): int(v) for k, v in json.loads(raw).items()} if raw else {}
    except (TypeError, ValueError) as exc:
        rep.note("reqskills 解析失败: %s" % exc)
    ok = all(skills.get(k) == v for k, v in RIFTER_SKILL.items())
    rep.add("A4", "reqskills 解 JSON 后含 {3329:1}", ok, json.dumps(skills, sort_keys=True))

    # A5 随机样本逐个走 name / group / attributes，兜「no such column」类结构缺列
    ids = _read_ids(db_path, "SELECT typeID FROM invtypes ORDER BY typeID")
    picked = random.Random(0).sample(ids, min(sample, len(ids)))
    bad = []
    for tid in picked:
        try:
            it = edb.getItem(tid)
            if it is None:
                bad.append("%d:None" % tid)
                continue
            _ = it.name
            _ = it.group.name
            _ = len(it.attributes)
        except Exception as exc:  # noqa: BLE001 —— 任何异常都算结构性失败
            bad.append("%d:%s" % (tid, type(exc).__name__))
    rep.add("A5", "随机 %d 个 type 查询无异常" % len(picked), not bad,
            "ok" if not bad else "bad=%d %s" % (len(bad), bad[:3]))

    # A6 市场树：随机 3 个带父节点的组，各自向上走 parent 链
    mg_ids = _read_ids(db_path, "SELECT marketGroupID FROM invmarketgroups "
                                "WHERE parentGroupID IS NOT NULL ORDER BY marketGroupID LIMIT 200")
    chain_ok, chain_desc, broken = 0, [], []
    for mg_id in random.Random(1).sample(mg_ids, min(3, len(mg_ids))):
        node, path = edb.getMarketGroup(mg_id), []
        for _ in range(3):
            if node is None:
                break
            path.append("%s(%s)" % (node.ID, node.name))
            node = node.parent
        if len(path) >= 2:
            chain_ok += 1
            chain_desc.append(" < ".join(path))
        else:
            broken.append(mg_id)
    rep.add("A6", "市场组 3 节点 parent 链可走", chain_ok == 3 and not broken,
            " | ".join(chain_desc) if chain_desc else "broken=%s" % broken)

    # A7 中英双通：getItem 按 typeName（英文列）精确匹配，中文命中走 searchItems（M2 的 OR 分支）
    en_hit = edb.getItem(RIFTER_EN)
    zh_items = edb.searchItems(RIFTER_ZH[:2])
    en_items = edb.searchItems(RIFTER_EN)
    zh_by_name = [i for i in zh_items if i.name == RIFTER_ZH]
    en_by_name = [i for i in en_items if i.typeName == RIFTER_EN]
    ok = en_hit is not None and bool(zh_by_name) and bool(en_by_name)
    rep.add("A7", "中文搜索命中 & 英文搜索命中", ok,
            "getItem(en)=%s search(zh)=%d search(en)=%d" % (
                en_hit.ID if en_hit else None, len(zh_items), len(en_items)))
    if edb.getItem(RIFTER_ZH) is None:
        rep.note("getItem('裂谷级') 返回 None 属上游设计：queries.py 按 Item.typeName（英文列）精确匹配，"
                 "中文入口是 searchItems（M2 已加 typeName OR 分支）。不作为失败项。")

    # A10 右键「Variations」衍生型号菜单：走 Market.getVariationsByItems 的真实取数链。
    # itemVariationChange.display() 第 40-41 行 `if len(self.mainVariations) < 2: return False`，
    # 变体不足 2 个菜单整体不出现；getSubMenu() 再靠 metaGroupID 分组、metaLevel 组内排序。
    # 2026-12-16 修复前 stage_types.py 把 variationParentTypeID 写死 None，这条链路直接断。
    # groupIDs 必须照 market.py:704 原样传：只有 Drone/Fighter/Implant 三类会带 group，
    # 模块类不带 —— 否则 queries.getVariations 会在主查询空时 fallback 成「同 group 全物品」，
    # 掩盖 variationParentTypeID 缺失（实测这会让断言在回归库上假绿）。
    parent = edb.getItem(VARIATION_PARENT_ID)
    if parent is None:
        rep.add("A10", "衍生型号菜单取数链", False, "Item(%d) 不存在" % VARIATION_PARENT_ID)
    else:
        root = parent.varParent if parent.varParent is not None else parent
        categories = ("Drone", "Fighter", "Implant")
        groupids = tuple(root.group.ID for _ in (root,) if root.category.name in categories)
        kids = edb.getVariations((root.ID,), groupids)
        variations = {root}
        variations.update(kids)
        groups = {}
        for v in variations:
            key = v.metaGroup.name if v.metaGroup is not None else "Tech I"
            groups[key] = groups.get(key, 0) + 1
        ok = len(variations) >= 2 and len(groups) >= 3
        rep.add("A10", "衍生型号：变体数>=2 且元分组>=3", ok,
                "根=%d %s 变体=%d 分组=%d(%s)" % (
                    root.ID, root.name, len(variations), len(groups),
                    "/".join("%s×%d" % kv for kv in sorted(groups.items(), key=lambda kv: -kv[1]))))

    # A8 打包产物完整性 + 内外 eve.db 同源
    if exe_dir:
        exe_dir = os.path.abspath(exe_dir)
        need = [
            ("pyfa.exe", os.path.join(exe_dir, "pyfa.exe")),
            ("eve.db", os.path.join(exe_dir, "eve.db")),
            ("lang.mo", os.path.join(exe_dir, "app", "locale", "zh_CN", "LC_MESSAGES", "lang.mo")),
        ]
        missing = [n for n, p in need if not os.path.isfile(p)]
        same = False
        dist_db = os.path.join(exe_dir, "eve.db")
        if not missing and db_hash_before:
            same = sha256_file(dist_db) == db_hash_before
        rep.add("A8", "exe/eve.db/lang.mo 存在且 eve.db 同 sha256", not missing and same,
                "missing=%s same_db=%s" % (missing or "—", same))
    else:
        rep.add("A8", "包内文件校验（未给 --exe-dir，跳过）", True, "skipped")

    # A9 只读运行：全程 sha256 不变，证明 eos.db 没改写库
    if db_hash_before:
        after = sha256_file(db_path)
        rep.add("A9", "eve.db 启动前后 sha256 一致", after == db_hash_before, after[:16])
    else:
        rep.add("A9", "eve.db sha256 稳定性（--db 缺失，跳过）", True, "skipped")


# ---------------------------------------------------------------- 入口

def main(argv=None):
    ap = argparse.ArgumentParser(description="pyfa-serenity headless 冒烟校验（不启动 GUI）")
    ap.add_argument("--db", default=os.path.join("pyfa-src", "eve.db"), help="gamedata 库路径")
    ap.add_argument("--pyfa-src", default="pyfa-src", help="pyfa 源码目录（ORM 与查询实现）")
    ap.add_argument("--exe-dir", default=None, help="打包产物目录，给了才校验 pyfa.exe/eve.db/lang.mo")
    ap.add_argument("--report", default=None, help="把文本报告写入该路径")
    ap.add_argument("--sample", type=int, default=SAMPLE_SIZE, help="随机 type 抽样条数（默认 200）")
    args = ap.parse_args(argv)

    db_path = os.path.abspath(args.db)
    if not os.path.isfile(db_path):
        print("DB 不存在: %s" % db_path)
        return 1

    rep = Report()
    started = time.time()
    db_hash = sha256_file(db_path)
    init_error = None
    eos = edb = None
    try:
        eos, edb = bootstrap(args.pyfa_src, db_path)
    except BaseException:  # noqa: BLE001 —— 初始化失败也要出报告
        init_error = traceback.format_exc()

    if init_error is None:
        run_checks(eos, edb, rep, exe_dir=args.exe_dir, db_path=db_path,
                   sample=args.sample, db_hash_before=db_hash)

    meta = [
        ("DB", "%s (%d 字节, sha256 %s…)" % (db_path, os.path.getsize(db_path), db_hash[:16])),
        ("pyfa-src", os.path.abspath(args.pyfa_src)),
        ("exe-dir", os.path.abspath(args.exe_dir) if args.exe_dir else "—"),
        ("Python", sys.version.split()[0]),
        ("耗时", "%.2fs" % (time.time() - started)),
    ]
    text = rep.render(meta)
    if init_error:
        text += "\n初始化失败\n" + init_error
    print(text)

    if args.report:
        rpath = os.path.abspath(args.report)
        parent = os.path.dirname(rpath)
        if parent:
            os.makedirs(parent, exist_ok=True)
        with io.open(rpath, "w", encoding="utf-8") as fh:
            fh.write(text)
        print("报告已写入: %s" % rpath)

    return 0 if (not init_error and not rep.failed) else 1


if __name__ == "__main__":
    sys.exit(main())
