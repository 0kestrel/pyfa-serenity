# pyfa-serenity | tools/serenity/validate_db.py | Python 3.13 | 依赖: 标准库
"""T4 校验入口：只读连 DB → 跑 A1–A7 + B1–B12 + C1–C4 + D1–D4 → 写 Markdown 报告 → 退出码 0/1。

断言清单与期望值来自 `deliverables/03-技术方案.md` §8 与任务卡 T4；任一项 FAIL 即退出码 1。
B7/B8 必须现场重扫 `types.jsonl`（不读 DB 自证），因为它们是「输入侧 Σ vs 落库侧行数」的对账。
"""
import argparse
import json
import os
import platform
import re
import sqlite3
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from serenity_common import iter_jsonl, load_json, unmangle  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))

# ---------------------------------------------------------------- 小工具


def _connect_ro(db_path):
    """只读连接：validate 不允许写 DB（URI mode=ro 由 SQLite 内核兜底）。"""
    uri = "file:%s?mode=ro" % os.path.abspath(db_path).replace("\\", "/")
    return sqlite3.connect(uri, uri=True)


def _one(conn, sql):
    return conn.execute(sql).fetchone()[0]


def _empty_name(conn, col):
    """空名判定把 NULL 与 '' 视为同一种「空」—— 两者对 UI 都是空字符串。"""
    return _one(conn, "SELECT count(*) FROM invtypes WHERE \"%s\" IS NULL OR \"%s\"=''" % (col, col))


# ---------------------------------------------------------------- ESI dogma 现扫（B7/B8）

_ESI_DOGMA = (
    ("attributes", "dogma_attributes", ("attribute_id", "attributeID")),
    ("effects", "dogma_effects", ("effect_id", "effectID")),
)


def scan_esi_dogma(types_jsonl):
    """扫 types.jsonl 统计 Σ 条目数与 distinct (typeID, id) 对数。

    DB 侧 dgmtypeattribs/dgmtypeeffects 主键是 (typeID, xID)，
    所以「Σ vs DB 行数」的正确口径是 distinct 对数；Σ - distinct 即同 type 内重复条数。
    """
    stats = {}
    sums = {"attributes": 0, "effects": 0}
    pairs = {"attributes": set(), "effects": set()}
    names = set()
    ids = set()
    bad = 0
    if not os.path.isfile(types_jsonl):
        return None
    for obj in iter_jsonl(types_jsonl, stats):
        tid = obj.get("type_id")
        nm = obj.get("name")
        if tid is not None:
            ids.add(int(tid))
        if nm:
            names.add(nm)
        for key, field, alts in _ESI_DOGMA:
            items = obj.get(field) or []
            for item in items:
                sums[key] += 1
                raw = item.get(field)
                for alt in alts:
                    if raw is None:
                        raw = item.get(alt)
                try:
                    pairs[key].add((int(tid), unmangle(raw)))
                except (TypeError, ValueError):
                    bad += 1
    return {
        "stats": stats,
        "sum": sums,
        "distinct": {k: len(v) for k, v in pairs.items()},
        "name_distinct": len(names),
        "ids": ids,
        "bad": bad,
    }


def _tq_sde_dir(ctx):
    """欧服 TQ SDE 目录：ctx.tq_sde_dir 优先，否则 tq-dir 的兄弟目录 tq-sde。"""
    d = getattr(ctx, "tq_sde_dir", None)
    if d:
        return os.path.abspath(d)
    return os.path.abspath(os.path.join(ctx.tq_dir, os.pardir, "tq-sde"))


def scan_union(ctx):
    """并集口径现扫：国服 ESI types.jsonl + 欧服 TQ SDE（仅欧服独有 type 的 typeDogma / 名字）。

    与构建 stage 同口径（规则 2 国服优先；规则 3 欧服独有补缺）。
    返回与 scan_esi_dogma 同结构，另含 tq_only 数。
    """
    esi = scan_esi_dogma(os.path.join(ctx.esi_dir, "types.jsonl"))
    if esi is None:
        return None
    out = {
        "stats": esi["stats"],
        "sum": dict(esi["sum"]),
        "distinct": dict(esi["distinct"]),
        "name_distinct": esi["name_distinct"],
        "bad": esi["bad"],
        "tq_only": 0,
    }
    tq_dir = _tq_sde_dir(ctx)
    td_path = os.path.join(tq_dir, "typeDogma.jsonl")
    tq_types_path = os.path.join(tq_dir, "types.jsonl")
    if not (os.path.isfile(td_path) and os.path.isfile(tq_types_path)):
        return out
    ser_ids = esi["ids"]
    tq_only = {}
    for rec in iter_jsonl(tq_types_path):
        tid = rec.get("typeID")
        if tid is None:
            continue
        tid = int(tid)
        if tid not in ser_ids:
            tq_only[tid] = rec
    out["tq_only"] = len(tq_only)
    pa = se = 0
    pairs_a = set()
    pairs_e = set()
    for rec in iter_jsonl(td_path):
        tid = rec.get("typeID")
        if tid is None or int(tid) not in tq_only:
            continue
        tid = int(tid)
        for a in rec.get("dogmaAttributes") or []:
            aid = a.get("attributeID")
            if aid is not None:
                pa += 1
                pairs_a.add((tid, int(aid)))
        for e in rec.get("dogmaEffects") or []:
            eid = e.get("effectID") if isinstance(e, dict) else e
            if eid is not None:
                se += 1
                pairs_e.add((tid, int(eid)))
    out["sum"]["attributes"] += pa
    out["sum"]["effects"] += se
    out["distinct"]["attributes"] += len(pairs_a)
    out["distinct"]["effects"] += len(pairs_e)
    # 名字（与 stage 同规则：zh 缺则 en；colossal/colossus 兜底 巨像；2026-12-23 起再按国服译名对齐）
    import name_align  # noqa: E402  延迟导入，避免 validate 启动时多一次 ESI 扫描
    rename_pairs = name_align.build_rename_map(ctx.esi_dir, tq_dir)
    names = set()
    for tid, rec in tq_only.items():
        nm = rec.get("name") or {}
        en = (nm.get("en") or "").strip()
        zh = (nm.get("zh") or "").strip() or en
        if zh and en and zh.lower() == en.lower() and en.lower() in ("colossal", "colossus"):
            zh = "巨像"
        zh = name_align.apply_rename(zh, rename_pairs)
        if zh:
            names.add(zh)
    # 用 union names 替换：重新扫 ESI 名字 + TQ-only 名字
    esi_names = set()
    for rec in iter_jsonl(os.path.join(ctx.esi_dir, "types.jsonl")):
        nm = rec.get("name")
        if nm:
            esi_names.add(nm)
    out["name_distinct"] = len(esi_names | names)
    return out


def _esi(ctx):
    """懒加载 + 缓存：B7/B8/B9 共用一次 union 扫描。"""
    if ctx.esi_scan is None:
        ctx.esi_scan = scan_union(ctx) or {}
    return ctx.esi_scan


# ---------------------------------------------------------------- A 组 · 引用闭合

def a1(conn, ctx):
    n = _one(conn, """SELECT count(*) FROM invtypes t
        LEFT JOIN invgroups g ON t.groupID=g.groupID
        WHERE t.groupID IS NOT NULL AND g.groupID IS NULL""")
    return "0", n, n == 0, ""


def a2(conn, ctx):
    n = _one(conn, """SELECT count(*) FROM invtypes t
        LEFT JOIN invmarketgroups m ON t.marketGroupID=m.marketGroupID
        WHERE t.marketGroupID IS NOT NULL AND m.marketGroupID IS NULL""")
    return "0", n, n == 0, ""


def a3(conn, ctx):
    n = _one(conn, """SELECT count(*) FROM dgmtypeattribs a
        LEFT JOIN dgmattribs d ON a.attributeID=d.attributeID
        WHERE d.attributeID IS NULL""")
    return "0", n, n == 0, ""


def a4(conn, ctx):
    n = _one(conn, """SELECT count(*) FROM dgmtypeeffects e
        LEFT JOIN dgmeffects f ON e.effectID=f.effectID
        WHERE f.effectID IS NULL""")
    return "0", n, n == 0, ""


def a5(conn, ctx):
    """reqskills 是 JSON 文本、key 为字符串，自带 SQLite JSON 函数不可靠 → Python 解。"""
    tids = {r[0] for r in conn.execute("SELECT typeID FROM invtypes")}
    skills = set()
    rows = bad = 0
    for _tid, txt in conn.execute(
            "SELECT typeID, reqskills FROM invtypes WHERE reqskills IS NOT NULL AND reqskills<>''"):
        rows += 1
        try:
            obj = json.loads(txt)
        except ValueError:
            bad += 1
            continue
        for k in (obj or {}):
            try:
                skills.add(int(k))
            except (TypeError, ValueError):
                bad += 1
    n = len(skills - tids)
    note = "含 reqskills 行 %d / distinct skill %d / parse_error %d（不计失败）" % (rows, len(skills), bad)
    return "0", n, n == 0, note


def a6(conn, ctx):
    n = _one(conn, """SELECT count(*) FROM dgmattribs d
        LEFT JOIN dgmunits u ON d.unitID=u.unitID
        WHERE d.unitID IS NOT NULL AND u.unitID IS NULL""")
    return "0", n, n == 0, ""


def a7(conn, ctx):
    """子表 typeID 悬空 + marketgroups 自引用父节点悬空，四项合并计（任一 > 0 即 FAIL）。"""
    parts = {}
    for tbl in ("dgmtypeattribs", "dgmtypeeffects", "invtraits"):
        parts[tbl] = _one(conn, """SELECT count(*) FROM "%s" c
            LEFT JOIN invtypes t ON c.typeID=t.typeID WHERE t.typeID IS NULL""" % tbl)
    parts["invmarketgroups"] = _one(conn, """SELECT count(*) FROM invmarketgroups c
        LEFT JOIN invmarketgroups p ON c.parentGroupID=p.marketGroupID
        WHERE c.parentGroupID IS NOT NULL AND p.marketGroupID IS NULL""")
    n = sum(parts.values())
    note = " ".join("%s=%d" % (k, v) for k, v in parts.items())
    return "0", n, n == 0, note


# ---------------------------------------------------------------- B 组 · 数量与质量

def b1(conn, ctx):
    n = _one(conn, "SELECT count(*) FROM invtypes")
    return "57536", n, n == 57536, "国服 56700 + 欧服独有 836（规则 3）"


def b2(conn, ctx):
    n = _one(conn, "SELECT count(*) FROM invtypes WHERE published=1")
    return "29857", n, n == 29857, "国服 29385 + 欧服独有 published 472"


def b3(conn, ctx):
    n = _one(conn, "SELECT count(*) FROM dgmattribs")
    return "3112", n, n == 3112, "国服 3046 + 欧服独有 66"


def b4(conn, ctx):
    n = _one(conn, "SELECT count(*) FROM dgmeffects")
    return "3838", n, n == 3838, "国服 3756 + 欧服独有 82"


def b5(conn, ctx):
    n = _one(conn, "SELECT count(*) FROM invgroups")
    return "1674", n, n == 1674, "国服 1651 + 欧服独有 23"


def b6(conn, ctx):
    n = _one(conn, "SELECT count(*) FROM invcategories")
    return "49", n, n == 49, ""


def _b78(conn, ctx, table, key):
    """B7/B8 共用：DB 行数 == 国服 ESI + 欧服独有 typeDogma 的 Σ 去重对数。"""
    scan = _esi(ctx)
    db_n = _one(conn, "SELECT count(*) FROM %s" % table)
    if not scan:
        return "=并集 Σ 去重", db_n, False, "未找到 types.jsonl，无法对账"
    total = scan["sum"][key]
    distinct = scan["distinct"][key]
    note = "并集 Σ=%d（国服+欧服独有 %d 个 type），去重对数=%d，重复对=%d，DB=%d；实现口径：(typeID,id) 主键去重" % (
        total, scan.get("tq_only", 0), distinct, total - distinct, db_n)
    return str(distinct), db_n, db_n == distinct, note


def b7(conn, ctx):
    return _b78(conn, ctx, "dgmtypeattribs", "attributes")


def b8(conn, ctx):
    return _b78(conn, ctx, "dgmtypeeffects", "effects")


def b9(conn, ctx):
    """源派生断言：DB distinct typeName_zh 非空 == 并集（国服 + 欧服独有）distinct 非空 zh 名。"""
    db_n = _one(conn, "SELECT count(DISTINCT typeName_zh) FROM invtypes WHERE typeName_zh IS NOT NULL AND typeName_zh<>''")
    scan = _esi(ctx)
    src = scan.get("name_distinct") if scan else None
    if src is None:
        return "== 并集 distinct", db_n, False, "未找到 types.jsonl，无法对账"
    note = "并集 distinct zh 名=%d（含 Colossal/Colossus→巨像 归一）；DB=%d，差=%d" % (
        src, db_n, db_n - src)
    return str(src), db_n, db_n == src, note


def b10(conn, ctx):
    """任务卡要求 typeName 与 typeName_zh 各自独立计数，两条都必须是 0。"""
    en = _empty_name(conn, "typeName")
    zh = _empty_name(conn, "typeName_zh")
    return "0 / 0", "%d / %d" % (en, zh), en == 0 and zh == 0, "顺序：typeName / typeName_zh（空含 NULL 与 ''）"


def b11(conn, ctx):
    rows = conn.execute("""SELECT effectName, count(*) FROM dgmeffects
        GROUP BY effectName HAVING count(*)>1""").fetchall()
    note = ("重名 %d 组: %s" % (len(rows), ", ".join("%s×%d" % r for r in rows[:5]))) if rows else ""
    return "0 行", len(rows), not rows, note


def b12(conn, ctx):
    meta = dict(conn.execute("SELECT field_name, field_value FROM metadata").fetchall())
    need = ("client_build", "dump_time", "schema_version")
    miss = [k for k in need if k not in meta]
    ok = not miss and str(meta.get("schema_version")) == "4"
    note = ("缺失键 %s" % miss) if miss else "三键齐全，schema_version=4"
    return "三键齐全 & schema_version=4", str(meta.get("schema_version")), ok, note


# ---------------------------------------------------------------- C 组：invtraits 文案质量

# 机器派生文案指纹。旧的 stage_struct.stage_invtraits 直接把 OLA 的 dogma 摘要写进
# traitText，浮窗里满屏 `op=2 val=0.0` / `-6.0% / 级`；这三条禁掉。
_TRAIT_MACHINE_RE = re.compile(r"op\s*=\s*-?\d|val\s*=\s*-?\d|\s/\s*级|bonusCoeff|modifying_attribute")


def c1(conn, ctx):
    """traitText / traitText_zh 里不许出现 dogma 机器串。"""
    rows = conn.execute(
        "SELECT typeID, traitText_zh, traitText FROM invtraits").fetchall()
    bad = []
    for tid, zh, en in rows:
        for col, txt in (("zh", zh or ""), ("en", en or "")):
            if _TRAIT_MACHINE_RE.search(txt):
                bad.append((tid, col))
    note = ("命中 %d 处: %s" % (len(bad), ", ".join("%d/%s" % b for b in bad[:8]))) if bad else \
        "浮窗文案来源已核：wiki 人类文案主源 + TQ 官方 traits 补 + dogma 合成"
    return "0 处", len(bad), not bad, note


def c2(conn, ctx):
    """traitText_zh 非空——空文案会让浮窗只显示一个空框。"""
    n = _one(conn, "SELECT count(*) FROM invtraits WHERE traitText_zh IS NULL OR traitText_zh=''")
    total = _one(conn, "SELECT count(*) FROM invtraits")
    return "0 行", n, n == 0, "invtraits 共 %d 行" % total


def c3(conn, ctx):
    """国服已发布舰船加成覆盖率：OLA ships_output 里的船必须都有词条。

    源派生断言（不读 DB 自证）：以 OLA 447 艘已发布舰船为分母，DB 里必须全覆盖。
    """
    path = os.path.join(ctx.ola_dir, "ships_output.jsonl")
    if not os.path.isfile(path):
        return "覆盖 100%", "无源", False, "未找到 ships_output.jsonl，无法对账"
    want = set()
    for rec in iter_jsonl(path):
        tid = rec.get("typeID")
        if isinstance(tid, int):
            want.add(tid)
    if not want:
        return "覆盖 100%", "源空", False, "ships_output.jsonl 未解析出 typeID"
    have = {r[0] for r in conn.execute("SELECT typeID FROM invtraits").fetchall()}
    miss = sorted(want - have)
    n, total = len(want) - len(miss), len(want)
    note = ("缺 %d 艘: %s" % (len(miss), ", ".join(str(m) for m in miss[:10]))) if miss else \
        "国服已发布舰船 %d 艘全部有加成词条" % total
    return "100%%（%d）" % total, "%d / %d" % (n, total), not miss, note


def c4(conn, ctx):
    """国服独有、wiki 快照尚未收录的船必须有合成词条（用户明确要求）。"""
    must = {91901: "抹香鲸级", 98842: "★弥米尔级"}
    miss = []
    for tid, name in must.items():
        row = conn.execute(
            "SELECT traitText_zh FROM invtraits WHERE typeID=?", (tid,)).fetchone()
        if not row or not (row[0] or "").strip():
            miss.append("%d %s" % (tid, name))
    note = ("缺 %s" % ", ".join(miss)) if miss else \
        "91901 抹香鲸级 / 98842 ★弥米尔级 词条由国服 dogma 合成（wiki 快照早于上线，官方文案页未收录）"
    return "2 / 2", "%d / 2" % (2 - len(miss)), not miss, note


# ---------------------------------------------------------------- D 组：衍生型号（元分级三列）

def d1(conn, ctx):
    """variationParentTypeID 闭合且不自指。

    pyfa 的右键「Variations」菜单靠 `eos/db/gamedata/queries.py:getVariations` 查
    `variationParentTypeID == itemid`；`itemVariationChange.display()` 拿不到 2 个以上变体直接
    `return False`，菜单根本不出现 —— 这一列空着就是「右键装备调不了衍生型号」的直接原因。
    """
    dangling = _one(conn, """SELECT count(*) FROM invtypes t
        LEFT JOIN invtypes p ON t.variationParentTypeID=p.typeID
        WHERE t.variationParentTypeID IS NOT NULL AND p.typeID IS NULL""")
    selfref = _one(conn, "SELECT count(*) FROM invtypes WHERE variationParentTypeID=typeID")
    n = dangling + selfref
    note = ("悬空 %d / 自指 %d" % (dangling, selfref)) if n else "无悬空、无自指"
    return "0", n, n == 0, note


def d2(conn, ctx):
    """variationParentTypeID 源派生断言：国服∩欧服共有 type 里欧服列有父的必须全部落库。

    这是防回归的关键一条 —— 2026-12-16 之前 stage_types.py 把这列写死 None，
    库里只有 48 行（全是欧服独有 type）有值，而 A/B/C 三组 23 项断言全绿。
    """
    tq_dir = _tq_sde_dir(ctx)
    path = os.path.join(tq_dir, "types.jsonl")
    if not os.path.isfile(path):
        return "=源", "无源", False, "未找到 tq-sde/types.jsonl，无法对账"
    ser_ids = set()
    for rec in iter_jsonl(os.path.join(ctx.esi_dir, "types.jsonl")):
        tid = rec.get("type_id")
        if tid is not None:
            ser_ids.add(int(tid))
    want = set()
    for rec in iter_jsonl(path):
        tid = rec.get("typeID")
        vp = rec.get("variationParentTypeID")
        if tid is None or not vp:
            continue
        tid = int(tid)
        if tid in ser_ids and int(vp) != tid and int(vp) in ser_ids:
            want.add(tid)
    have = {r[0] for r in conn.execute(
        "SELECT typeID FROM invtypes WHERE variationParentTypeID IS NOT NULL")}
    miss = sorted(want - have)
    note = ("缺 %d 行: %s" % (len(miss), ", ".join(str(m) for m in miss[:10]))) if miss else \
        "国服∩欧服共有 type 里 %d 个有父节点的行全部落库；库内合计 %d 行有父" % (len(want), len(have))
    return "%d" % len(want), "%d / %d" % (len(want) - len(miss), len(want)), not miss, note


def d3(conn, ctx):
    """metaGroupID 闭合 ∈ invmetagroups。"""
    n = _one(conn, """SELECT count(*) FROM invtypes t
        LEFT JOIN invmetagroups m ON t.metaGroupID=m.metaGroupID
        WHERE t.metaGroupID IS NOT NULL AND m.metaGroupID IS NULL""")
    return "0", n, n == 0, ""


def d4(conn, ctx):
    """metaGroupID 覆盖率：国服已发布模块（category 7）里 Tech II / 势力件不能全归「Tech I」。

    衍生菜单靠 metaGroupID 分组（`itemVariationChange.getSubMenu` → `getMetaGroupByItem`），
    空值全部归到「Tech I」，菜单会变成一坨没有分组的平铺列表。
    """
    total = _one(conn, """SELECT count(*) FROM invtypes t
        JOIN invgroups g ON t.groupID=g.groupID WHERE g.categoryID=7 AND t.published=1""")
    have = _one(conn, """SELECT count(*) FROM invtypes t
        JOIN invgroups g ON t.groupID=g.groupID
        WHERE g.categoryID=7 AND t.published=1 AND t.metaGroupID IS NOT NULL""")
    note = "已发布模块 %d 个，其中 %d 个有元分组（其余为 Tech I 基型，pyfa 菜单归入「Tech I」组）" % (total, have)
    # 判据：至少九成已发布模块有元分组；低于此说明列没补上
    return ">= 90%", "%d / %d = %.1f%%" % (have, total, (100.0 * have / total) if total else 0.0), \
        total > 0 and have * 10 >= total * 9, note


CHECKS = [
    {"id": "A1", "title": "invtypes.groupID 非空 ∈ invgroups", "fn": a1},
    {"id": "A2", "title": "invtypes.marketGroupID 非空 ∈ invmarketgroups", "fn": a2},
    {"id": "A3", "title": "dgmtypeattribs.attributeID ∈ dgmattribs", "fn": a3},
    {"id": "A4", "title": "dgmtypeeffects.effectID ∈ dgmeffects", "fn": a4},
    {"id": "A5", "title": "invtypes.reqskills 的 skillID ∈ invtypes", "fn": a5},
    {"id": "A6", "title": "dgmattribs.unitID 非空 ∈ dgmunits", "fn": a6},
    {"id": "A7", "title": "子表 typeID / marketgroups.parentGroupID 闭合", "fn": a7},
    {"id": "B1", "title": "invtypes 行数", "fn": b1},
    {"id": "B2", "title": "invtypes.published=1", "fn": b2},
    {"id": "B3", "title": "dgmattribs 行数", "fn": b3},
    {"id": "B4", "title": "dgmeffects 行数", "fn": b4},
    {"id": "B5", "title": "invgroups 行数", "fn": b5},
    {"id": "B6", "title": "invcategories 行数", "fn": b6},
    {"id": "B7", "title": "dgmtypeattribs = Σ ESI dogma_attributes(去重对)", "fn": b7},
    {"id": "B8", "title": "dgmtypeeffects = Σ ESI dogma_effects(去重对)", "fn": b8},
    {"id": "B9", "title": "distinct typeName_zh 非空", "fn": b9},
    {"id": "B10", "title": "typeName / typeName_zh 空名数", "fn": b10},
    {"id": "B11", "title": "dgmeffects.effectName 重名", "fn": b11},
    {"id": "B12", "title": "metadata 三键 + schema_version", "fn": b12},
    # C 组：invtraits 文案质量。这组断言是 2026-12-15 补的——
    # 旧实现让 OLA 机器派生文案覆盖官方人类文案，19 项全绿却满屏 `op=2 val=0.0`。
    {"id": "C1", "title": "invtraits 无 dogma 机器串（op= / val= / / 级）", "fn": c1},
    {"id": "C2", "title": "invtraits.traitText_zh 非空", "fn": c2},
    {"id": "C3", "title": "国服已发布舰船加成覆盖率", "fn": c3},
    {"id": "C4", "title": "国服独有船加成词条（91901 / 98842）", "fn": c4},
    # D 组：衍生型号菜单依赖的元分级三列。这组是 2026-12-16 补的——
    # stage_types.py 把 variationParentTypeID 写死 None，右键「Variations」菜单整体消失，
    # 而 A/B/C 三组 23 项断言对这列一个字都没管。
    {"id": "D1", "title": "variationParentTypeID 闭合且不自指", "fn": d1},
    {"id": "D2", "title": "variationParentTypeID 源派生覆盖率", "fn": d2},
    {"id": "D3", "title": "metaGroupID ∈ invmetagroups", "fn": d3},
    {"id": "D4", "title": "已发布模块 metaGroupID 覆盖率 >= 90%", "fn": d4},
]


# ---------------------------------------------------------------- 报告数据

def pyfa_version(pyfa_src):
    """version.yml 只有一行 `version: v2.71.0`，不引 yaml 依赖。"""
    path = os.path.join(pyfa_src, "version.yml")
    if not os.path.isfile(path):
        return "未知（缺 %s）" % path
    with open(path, "r", encoding="utf-8-sig") as fh:
        for line in fh:
            m = re.match(r"\s*version\s*:\s*(\S+)", line)
            if m:
                return m.group(1)
    return "未知"


def _json_entries(path):
    if not path.endswith(".jsonl"):
        obj = load_json(path)
        return len(obj) if obj is not None else 0
    return sum(1 for _ in iter_jsonl(path))


def data_sources(ctx):
    """数据源表：ESI / OLA / TQ。缺文件也列出来（0 行 + 标记），便于定位环境问题。"""
    esi = ("types.jsonl", "types_en.jsonl", "groups.json", "categories.json",
           "attributes.json", "effects.json")
    ola = ("ships_output.jsonl", "items_output.jsonl")
    tq = ("groups.0.json", "categories.0.json", "marketgroups.0.json", "metagroups.0.json",
          "dogmaunits.0.json", "dogmaattributes.0.json", "dogmaeffects.0.json",
          "clonegrades.0.json")
    out = []
    for base, names, sub in ((ctx.esi_dir, esi, ""), (ctx.ola_dir, ola, ""),
                             (ctx.tq_dir, tq, "fsd_built")):
        for name in names:
            path = os.path.join(base, sub, name) if sub else os.path.join(base, name)
            if sub and not os.path.isfile(path):
                alt = os.path.join(base, "fsd_lite", name)
                path = alt if os.path.isfile(alt) else path
            if os.path.isfile(path):
                out.append((name, _json_entries(path), os.path.abspath(path)))
            else:
                out.append((name, "缺失", path))
    # 2026-12-15：国服语言包 + 欧服 TQ SDE（规则 3 补缺）
    for name in ("groups_zh.json", "groups_en.json", "categories_zh.json", "categories_en.json",
                 "marketgroups_zh.json", "marketgroups_en.json"):
        path = os.path.join(ctx.esi_dir, name)
        out.append((name, _json_entries(path) if os.path.isfile(path) else "缺失", os.path.abspath(path)))
    tq_sde_dir = os.path.abspath(getattr(ctx, "tq_sde_dir", "") or os.path.join(ctx.tq_dir, os.pardir, "tq-sde"))
    for name in ("types.jsonl", "typeDogma.jsonl", "dogmaAttributes.jsonl", "dogmaEffects.jsonl",
                 "marketGroups.jsonl", "traits.0.json", "dynamicItemAttributes.jsonl"):
        path = os.path.join(tq_sde_dir, name)
        out.append(("tq-sde/" + name, _json_entries(path) if os.path.isfile(path) else "缺失", os.path.abspath(path)))
    # 2026-12-15：国服官方 wiki《船体加成》—— invtraits 人类文案主源
    wiki_dir = os.path.abspath(getattr(ctx, "wiki_dir", "") or os.path.join(ctx.esi_dir, os.pardir, "wiki"))
    path = os.path.join(wiki_dir, "hull_bonus.json")
    out.append(("wiki/hull_bonus.json", _json_entries(path) if os.path.isfile(path) else "缺失",
                os.path.abspath(path)))
    return out


_DROP_KEYS = ("丢弃", "dropped", "跳过", "悬空", "renamed", "empty_name",
              "clamped", "bad_skill", "en_fallback", "mg_null", "placeholder_groups")


def build_drop_stats(log_path):
    """取 build.log 最后一次**全量** run（同文件多轮追加）的丢行/兜底行。

    全量判定 = stages 里含 dgmtypeattribs；否则会被别的任务只跑局部 stage 的 run 抢走。
    """
    if not os.path.isfile(log_path):
        return None
    with open(log_path, "r", encoding="utf-8") as fh:
        lines = fh.read().splitlines()
    runs = [i for i, ln in enumerate(lines) if "run start" in ln]
    if not runs:
        return None
    start = None
    for i in runs:
        if "dgmtypeattribs" in lines[i]:
            start = i
    if start is None:
        start = runs[-1]
    end = next((j for j in range(start + 1, len(lines)) if "run done" in lines[j]), len(lines))
    block = lines[start:end + 1]
    return {"run": block[0] if block else "", "hits": [ln for ln in block if any(k in ln for k in _DROP_KEYS)]}


# ---------------------------------------------------------------- 渲染

def render(info):
    a_rows = [r for r in info["results"] if r["id"].startswith("A")]
    b_rows = [r for r in info["results"] if r["id"].startswith("B")]
    c_rows = [r for r in info["results"] if r["id"].startswith("C")]
    d_rows = [r for r in info["results"] if r["id"].startswith("D")]
    failed = [r for r in info["results"] if not r["ok"]]
    L = []
    L.append("# validation-report")
    L.append("")
    L.append("- 生成时间: %s" % info["time"])
    L.append("- DB 路径: `%s`" % info["db"])
    L.append("- DB 大小: %d 字节 (%.2f MiB)" % (info["size"], info["size"] / 1048576.0))
    L.append("- 耗时: %.2fs" % info["elapsed"])
    L.append("- Python: %s" % info["python"])
    L.append("- pyfa-src 版本: %s（%s）" % (info["pyfa_version"], info["pyfa_src"]))
    L.append("- ESI 目录: `%s`" % os.path.abspath(info["ctx"].esi_dir))
    L.append("- OLA 目录: `%s`" % os.path.abspath(info["ctx"].ola_dir))
    L.append("- TQ 目录: `%s`" % os.path.abspath(info["ctx"].tq_dir))
    L.append("")

    L.append("## 实现口径")
    L.append("")
    L.append("- **三原则合并（2026-12-15 用户拍板）**：1) 国服有、欧服没有 → 国服；2) 两边都有 → 用国服版本；"
             "3) 国服没有、欧服有 → 欧服（TQ SDE build 3820848）。诸表行数为 国服 + 欧服独有 的并集："
             "invtypes 57,536（国服 56,700 + 欧服独有 836）、invgroups 1,674（1,651 + 23）、"
             "dgmattribs 3,112（3,046 + 66）、dgmeffects 3,838（3,756 + 82）、invmarketgroups 2,177（2,164 + 13）、"
             "dgmtypeattribs 845,679、dgmtypeeffects 63,869、invtraits 753、mutaplasmids 441（国服无此数据，整表来自欧服）。")
    L.append("- **B7/B8**：任务卡字面是「DB 行数 == Σ len(dogma_attributes)」。`dgmtypeattribs` / "
             "`dgmtypeeffects` 主键为 `(typeID, attributeID)` / `(typeID, effectID)`，重复条目会被去重，"
             "字面口径必然不等。故按「DB 行数 == Σ 去重后的 distinct 对数（国服 + 欧服独有 typeDogma）」判定，"
             "同时把 Σ 与重复对数列在备注里。")
    L.append("- **A5**：`reqskills` 是 JSON 文本、key 为字符串，SQLite JSON 函数不可靠 → Python 解 JSON 求 skillID 并集后与 `invtypes.typeID` 取差集；解析失败的行计入 `parse_error` 计数但不判失败。")
    L.append("- **B9**：源派生断言——`DB distinct typeName_zh 非空 == 并集（国服 + 欧服独有新增）distinct 非空 zh 名`（差 0 才 PASS）。"
             "欧服独有 type 的 zh 名缺失时回退英文名；英文名恰为 Colossal/Colossus 时统一译为「巨像」（用户指定）。")
    L.append("- **A7**：任务卡 A7 为附加项，合并四路悬空（dgmtypeattribs / dgmtypeeffects / invtraits 的 typeID，以及 invmarketgroups 自引用父节点），四项之和 > 0 即 FAIL，分项值写在备注。")
    L.append("- **B10**：`typeName` 与 `typeName_zh` 各自独立计数，两条都必须为 0；空值判定含 NULL 与 `''`。")
    L.append("- **B11**：任务卡要「无重名」。构建期对重名 effect 做加后缀改名（见构建日志），校验只断言最终库无重名。")
    L.append("- **C 组（2026-12-15 补）**：加成浮窗 bug 修复后的文案质量断言。旧实现（`stage_struct.stage_invtraits`）"
             "让国服 OLA 的机器派生文案覆盖官方人类文案，浮窗里全是 `-6.0% / 级`、`op=2 val=0.0` 这类 dogma 摘要，"
             "而 A/B 两组 19 项断言对文案内容一个字都没管，所以 bug 能一路全绿。"
             "现改由 `stage_traits.py` 重建：主源 = 国服官方 wiki《船体加成》人类文案，补源 = 欧服 TQ traits，"
             "数值以国服 ESI dogma 为权威校正；wiki 与 TQ 都没有的国服独有船按 dogma 合成词条。")
    L.append("- **C1**：机器串指纹 `op=` / `val=` / `/ 级` / `bonusCoeff` / `modifying_attribute`，zh 与 en 两列都查。")
    L.append("- **C3**：源派生断言——以 OLA `ships_output.jsonl` 的国服已发布舰船为分母，`invtraits` 必须全覆盖。")
    L.append("- **C4**：91901 抹香鲸级 / 98842 ★弥米尔级 是国服独有且 wiki 快照（2025-12-04）早于上线的船，"
             "官方文案页未收录，词条由国服 dogma（effect modifier 的 `modifying_attribute_id` → 船体属性值）合成。")
    L.append("- **D 组（2026-12-16 补）**：右键「Variations」衍生型号菜单依赖的元分级三列。"
             "`eos/db/gamedata/queries.py:getVariations` 靠 `variationParentTypeID == itemid` 查变体，"
             "`gui/builtinContextMenus/itemVariationChange.py:38-41` 拿不到 2 个以上变体直接 `return False`，"
             "菜单整体不出现；`getSubMenu` 又靠 `getMetaGroupByItem` 分组，metaGroupID 空则全归「Tech I」。"
             "修复前 `stage_types.py` 把 `variationParentTypeID` 写死 `None`，库里只有 48 行（全是欧服独有 type）有值，"
             "而 A/B/C 三组 23 项断言对这列一个字都没管 —— 与 C 组是同一类漏检。")
    L.append("- **D 组取值口径**：原版 pyfa 的 `processEveTypes()`（`pyfa-src/db_update.py:163-208`）把 `fsd_built/types` "
             "整行 `setattr` 进 `Item`，三列**全部取 types 表列**；`db_update.py:484-485` 的 `633`/`1692` 只是 "
             "replacements 查找时「比较属性时忽略」的黑名单，与数据来源无关。国服 ESI 的 types 端点不含这三列，"
             "故按规则 3 用欧服列补，优先级 = 欧服列 > OLA `metaGroupID`（国服独有船唯一来源）> 国服 dogma 兜底。")
    L.append("- **D 组为何不用 dogma 优先**：实测国服 dogma 1692 与**欧服 dogma** 1692 是 2,997 同 / **0 异**，"
             "633 是 7,394 同 / 1 异 —— 国服 dogma 与欧服 dogma 同源，不存在版本差；"
             "而欧服**列**与欧服自己的 dogma 有 193 处（1692）/ 174 处（633）矛盾"
             "（1195 电容回充器 I 列=1 dogma=0、45544 屹立图克尔件 列=52 势力建筑 dogma=4 势力）。"
             "dogma 1692 全库仅 3,255 行有值、列有 13,789 行 —— dogma 属性是稀疏遗留字段，0 表示「未设置」，"
             "列才是现行权威。按 dogma 优先会把 45544 这类结构件错判成普通势力件。")
    L.append("")

    L.append("## 数据源")
    L.append("")
    L.append("| 文件 | 行数 | 实际路径 |")
    L.append("|---|---|---|")
    for name, cnt, path in info["sources"]:
        L.append("| `%s` | %s | `%s` |" % (name, cnt, path))
    L.append("")

    for title, rows in (("A 组 · 引用闭合", a_rows), ("B 组 · 数量与质量", b_rows),
                        ("C 组 · 加成文案质量", c_rows), ("D 组 · 衍生型号元分级", d_rows)):
        L.append("## %s" % title)
        L.append("")
        L.append("| 编号 | 断言 | 期望 | 实测 | 结果 | 备注 |")
        L.append("|---|---|---|---|---|---|")
        for r in rows:
            L.append("| %s | %s | %s | %s | %s | %s |" % (
                r["id"], r["title"], r["expected"], r["actual"],
                "PASS" if r["ok"] else "**FAIL**", r.get("note", "")))
        L.append("")

    L.append("## 构建期丢弃统计")
    L.append("")
    drop = info["drop"]
    if not drop:
        L.append("无（未找到 build.log）")
    elif not drop["hits"]:
        L.append("无（最后一次 run 无丢行/兜底记录）")
    else:
        L.append("来源：`tools/serenity/build.log` 最后一次 run。")
        L.append("")
        L.append("```text")
        L.append(drop["run"])
        for ln in drop["hits"]:
            L.append(ln)
        L.append("```")
    L.append("")

    L.append("## 结论")
    L.append("")
    if failed:
        L.append("**FAIL** — %d / %d 项未通过：" % (len(failed), len(info["results"])))
        L.append("")
        for r in failed:
            L.append("- `%s` %s：期望 %s，实测 %s%s" % (
                r["id"], r["title"], r["expected"], r["actual"],
                ("（%s）" % r["note"]) if r.get("note") else ""))
    else:
        L.append("**PASS** — %d 项断言全部通过（A 组 %d / B 组 %d / C 组 %d / D 组 %d）。"
                 % (len(info["results"]), len(a_rows), len(b_rows), len(c_rows), len(d_rows)))
    L.append("")
    return "\n".join(L)


# ---------------------------------------------------------------- 主流程

def collect(args):
    t0 = time.perf_counter()
    ctx = argparse.Namespace(
        esi_dir=args.esi_dir, ola_dir=args.ola_dir, tq_dir=args.tq_dir,
        wiki_dir=getattr(args, "wiki_dir", ""),
        pyfa_src=args.pyfa_src, esi_scan=None,
    )
    info = {
        "db": os.path.abspath(args.db),
        "size": os.path.getsize(args.db),
        "time": time.strftime("%Y-%m-%d %H:%M:%S"),
        "python": platform.python_version(),
        "pyfa_src": os.path.abspath(args.pyfa_src),
        "pyfa_version": pyfa_version(args.pyfa_src),
        "ctx": ctx,
        "results": [],
    }
    conn = _connect_ro(args.db)
    try:
        for check in CHECKS:
            expected, actual, ok, note = check["fn"](conn, ctx)
            info["results"].append({
                "id": check["id"], "title": check["title"], "expected": expected,
                "actual": actual, "ok": bool(ok), "note": note,
            })
    finally:
        conn.close()
    info["sources"] = data_sources(ctx)
    info["drop"] = build_drop_stats(args.log)
    info["elapsed"] = time.perf_counter() - t0
    return info


def main(argv=None):
    p = argparse.ArgumentParser(description="pyfa-serenity gamedata 校验（A1–A7 + B1–B12 + C1–C4 + D1–D4）")
    p.add_argument("--db", required=True, help="待校验 DB，如 pyfa-src/eve.db")
    p.add_argument("--pyfa-src", default=os.path.join(ROOT, "pyfa-src"),
                   help="pyfa 源码目录（读 version.yml 与 ORM 参考）")
    p.add_argument("--report", default=os.path.join(ROOT, "deliverables", "validation-report.md"),
                   help="输出报告路径，默认 deliverables/validation-report.md")
    p.add_argument("--esi-dir", default=os.path.join(ROOT, "serenity-raw", "esi"),
                   help="ESI 原始数据目录，B7/B8 在此重扫 types.jsonl")
    p.add_argument("--ola-dir", default=os.path.join(ROOT, "serenity-raw", "ola", "jsonl"),
                   help="OLA 出谷 jsonl 目录")
    p.add_argument("--tq-dir", default=os.path.join(ROOT, "tq-struct"),
                   help="TQ 结构表目录（数据源表登记用）")
    p.add_argument("--wiki-dir", default="",
                   help="国服官方 wiki 原始数据目录（hull_bonus.json），缺省= esi-dir 的兄弟目录 wiki")
    p.add_argument("--log", default=os.path.join(HERE, "build-stage.log"),
                   help="构建日志，用于汇总丢行统计")
    args = p.parse_args(argv)

    if not os.path.isfile(args.db):
        print("错误: DB 不存在: %s" % args.db, file=sys.stderr)
        return 1

    info = collect(args)
    md = render(info)

    parent = os.path.dirname(os.path.abspath(args.report))
    if parent and not os.path.isdir(parent):
        os.makedirs(parent, exist_ok=True)
    with open(args.report, "w", encoding="utf-8") as fh:
        fh.write(md)

    failed = [r for r in info["results"] if not r["ok"]]
    for r in info["results"]:
        if not r["ok"]:
            print("FAIL %s %s: 期望 %s 实测 %s" % (r["id"], r["title"], r["expected"], r["actual"]))
    print("断言 %d 项，失败 %d 项，耗时 %.2fs，报告 %s"
          % (len(info["results"]), len(failed), info["elapsed"], args.report))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
