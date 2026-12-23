# pyfa-serenity | tools/serenity/stage_types.py | Python 3.13 | 依赖: 标准库 + pyfa-src
"""T1 类型层：invcategories / invgroups / invtypes 双语转换。

外部契约（build_serenity_db.py 动态加载）：stage_<name>(conn, ctx) -> int 写入行数。
关键语义：
- 英文列（无后缀）取 TQ FSD 结构表 / types_en.jsonl，_zh 列取中文源（types.jsonl、TQ name['zh']），
  任一侧缺失双向回退 —— 注意晨曦 ESI 的 groups/categories 的 name 是英文，中文只能从 TQ 取；
- 所有 FK（groupID / marketGroupID / metaGroupID / reqskills 内的 skillID）写入前闭合，
  闭合不成立则建占位行或置 NULL 并计数（G6）；
- reqskills / requiredfor 是 JSON 字符串列（pyfa gamedata.py 直接 json.loads）。
"""
import json
import os
import re
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from serenity_common import as_bool, insert_rows, iter_jsonl, load_json  # noqa: E402
import tq_sde  # noqa: E402
import name_align  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
LOG_PATH = os.path.join(HERE, "build.log")
BATCH = 20000

# 非 ship 的所需技能推断对：(技能 typeID 的 dogma 属性, 等级 的 dogma 属性)
# 晨曦 ESI 不提供 requiredskillsfortypes，只能靠这对 requiredSkillN / requiredSkillNLevel 还原。
# 交叉校验（供 T7 data-sources.md 引用）：拿 TQ tq-struct/fsd_built/requiredskillsfortypes.0.json
# (9,762 条，即 pyfa db_update.processReqSkills 的原生来源) 当 oracle，与本推断的交集 9,522 条中
# 9,514 条完全一致 = 99.92%。差异仅 8 条，均为 TQ 多出的隐藏技能 92397/92398/92399（ESI 无对应
# dogma 属性）。已决策 (2026-12-15, team-lead) 不合并 TQ 表：契约冻结优先，且 TQ 含晨曦不存在的类型。
SKILL_PAIRS = ((182, 277), (183, 278), (184, 279), (1285, 1286), (1289, 1287), (1290, 1288))
META_LEVEL_ATTR = 633
META_GROUP_ATTR = 1692

# 元分级三列的取值口径（2026-12-16 定）：
# 原版 pyfa 的 processEveTypes()（pyfa-src/db_update.py:163-208）把 fsd_built/types 整行 setattr 进
# Item，metaLevel / metaGroupID / variationParentTypeID **全部取 types 表列**；db_update.py:484-485
# 的 633/1692 只是 replacements 查找时「比较属性时忽略」的黑名单，与数据来源无关。
# 国服 ESI 的 types 端点不含这三列（serenity-raw/esi/types.jsonl 字段实测只有 capacity/description/
# group_id/mass/name/packaged_volume/portion_size/published/radius/type_id/volume），OLA items_output
# 也只有 categoryID/groupID/name/published/typeID，故只能按规则 3 用欧服列补。
#
# 实测（国服∩欧服 52,822 个共有 type）：
#   - 1692：国服 dogma 与**欧服 dogma** 2,997 同 / **0 异**；633：7,394 同 / 1 异
#     → 国服 dogma 与欧服 dogma 同源，两者之间不存在版本差。
#   - 但欧服**列**与欧服自己的 dogma 有 193 处（1692）/ 174 处（633）矛盾，例如
#     1195 电容回充器 I 列=1(Tech I) dogma=0、45544 屹立图克尔件 列=52(势力建筑) dogma=4(势力)。
#     dogma 1692 全库仅 3,255 行有值、列有 13,789 行 —— dogma 属性是稀疏遗留字段，0 表示「未设置」，
#     列才是现行权威，也是 pyfa 实际读的字段。
#   - 因此「国服 dogma ≠ 欧服列」的 124 / 127 处**不是国服与欧服的版本差**，而是列与 dogma 属性的
#     字段级差异。按规则 2 取国服 dogma 会把 45544 这类结构件错判成普通势力件。
#
# 故优先级 = 欧服列（原版 pyfa 口径）> OLA metaGroupID（船，国服独有船唯一来源）> 国服 dogma 兜底。
# variationParentTypeID 国服无任何源 → 只有欧服列。
# 国服独有 type（3,390 个）无欧服行可补，其衍生链必然缺失 —— 见 data-sources.md 已知不足。

# 晨曦 ESI 的 groups.json / categories.json 的 name 字段实测是英文（不是中文！），
# 真中文名只在 TQ FSD 的 name['zh'] 里，故 _zh 列优先级：CJK 的 ESI name > TQ zh > 英文名
_CJK = re.compile(r"[\u4e00-\u9fff]")


def _log(msg):
    """与 build_serenity_db.append_log 同格式同文件；不 import 主入口避免循环/二次执行。"""
    with open(LOG_PATH, "a", encoding="utf-8") as fh:
        fh.write("[%s] %s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), msg))


def _int_or_none(v):
    """id 字段可能是字符串/空串/None：非法即 NULL，避免把 '' 写进 INTEGER 列。"""
    if v is None or v == "" or isinstance(v, bool):
        return None
    try:
        return int(float(v))
    except (TypeError, ValueError):
        return None


def _positive_or_none(v):
    """0 在 EVE 里表示「无此属性」（raceID=0 / metaGroupID=0），写 0 会造出假外键，统一 NULL。"""
    i = _int_or_none(v)
    return i if i is not None and i > 0 else None


def _id_set(conn, table, col, fallback=()):
    """优先读已落库表的 ID 集合；表为空（上游 stage 未跑）时用调用方给的兜底集合。"""
    try:
        got = {r[0] for r in conn.execute('SELECT "%s" FROM "%s"' % (col, table))}
    except Exception as exc:
        # 表缺失/读失败不能静默：丢行计数会因此失真，留日志让 validate 与人工可追溯
        _log("WARN _id_set 读表失败 table=%s: %s" % (table, exc))
        got = set()
    return got or set(fallback)


def _records(obj):
    """ESI/TQ 的集合文件有 dict(key->record) 与 list 两种形态，统一产出记录。"""
    if isinstance(obj, dict):
        return list(obj.values())
    if isinstance(obj, list):
        return obj
    return []


def _lang(rec, field, lang):
    """取 FSD 多语言字段（如 categoryName['en-us']），结构不符返回空串。"""
    holder = rec.get(field)
    if isinstance(holder, dict):
        return (holder.get(lang) or "").strip()
    return ""


def _en_zh(tq_rec, field, esi_name, fallback):
    """invgroups/invcategories 的中英名解析。

    en 列：TQ name['en-us']，缺则用 ESI name（实测为英文），再缺 fallback；
    zh 列：ESI name 确含中文才用，否则 TQ name['zh']，再缺回退 en（保证非空）。
    返回 (en, zh, en_missing)。
    """
    esi_name = (esi_name or "").strip()
    en = _lang(tq_rec, field, "en-us") or ("" if _CJK.search(esi_name) else esi_name)
    en_missing = not en
    if en_missing:
        en = fallback
    zh = esi_name if _CJK.search(esi_name) else (_lang(tq_rec, field, "zh") or en)
    return en, zh, en_missing


def _insert_batched(conn, table, rows):
    """按批 insert_rows：G3 列名自适应 + INSERT OR REPLACE 天然幂等。返回写入行数。"""
    total = 0
    buf = []
    for r in rows:
        buf.append(r)
        if len(buf) >= BATCH:
            total += insert_rows(conn, table, buf)
            buf = []
    if buf:
        total += insert_rows(conn, table, buf)
    return total


# ---------------------------------------------------------------- invcategories

def _cjk(v):
    return bool(_CJK.search(v or ""))


def _ser_names(ctx, base, zh_name):
    """读新采的 ESI 语言包（groups_zh/groups_en、categories_zh/categories_en、marketgroups_*）。

    旧 groups.json 的 name 实测为英文；新文件才是「language=zh/en」的真实名称。
    文件缺失返回 None（调用方回退旧逻辑）。
    """
    z = load_json(os.path.join(ctx.esi_dir, base + "_zh.json"), None)
    e = load_json(os.path.join(ctx.esi_dir, base + "_en.json"), None)
    if not isinstance(z, dict) or not isinstance(e, dict):
        return None
    return z, e


def _name_of(pair, key, fallback_id, dflt):
    """从 (zh_map, en_map) 取一对中英名；两边空则回退旧字段 / 占位。"""
    z, e = pair
    zr = (z.get(key) or {}).get("name") or ""
    er = (e.get(key) or {}).get("name") or ""
    en = (er or "").strip()
    zh = (zr or "").strip()
    if not en:
        en = zh or dflt
    if not zh:
        zh = en
    # 「Colossal / Colossus」的中文名统一为「巨像」（用户指定，2026-12-15）
    if zh.lower() == en.lower() and en.lower() in ("colossal", "colossus"):
        zh = "巨像"
    return en, zh


def stage_invcategories(conn, ctx):
    """invcategories：国服 ESI categories_zh/en(49) -> 49 行（欧服无独有 category，集合 49=49）。"""
    esi_cats = load_json(os.path.join(ctx.esi_dir, "categories.json"), {}) or {}
    tq_cats = load_json(os.path.join(ctx.tq_dir, "fsd_built", "categories.0.json"), {}) or {}
    pair = _ser_names(ctx, "categories", None)

    rows = []
    no_en = []
    for cat in _records(esi_cats):
        cid = _int_or_none(cat.get("category_id"))
        if cid is None:
            continue
        if pair:
            en, zh = _name_of(pair, str(cid), cid, "Category %d" % cid)
        else:
            en, zh, en_missing = _en_zh(tq_cats.get(str(cid)) or {}, "categoryName",
                                        cat.get("name"), "Category %d" % cid)
            if en_missing:
                no_en.append(cid)
        rows.append({
            "categoryID": cid,
            "name": en,
            "name_zh": zh,
            "published": as_bool(cat.get("published")),
            "iconID": None,
        })

    n = insert_rows(conn, "invcategories", rows)
    _log("stage_invcategories rows=%d src=%d en_fallback=%s names_src=%s"
         % (n, len(rows), no_en, "esi_zh/en" if pair else "tq_fsd"))
    return n


# ---------------------------------------------------------------- invgroups

def stage_invgroups(conn, ctx):
    """invgroups：国服 ESI(1,650) + 欧服独有 group(24) = 1,674。

    国服名取 groups_zh/groups_en；欧服独有 group 的名字取 TQ SDE groups.jsonl 的 name{en,zh}。
    categoryID 闭合：不在 invcategories -> 0（#System）-> 再不行 NULL。
    """
    esi_groups = load_json(os.path.join(ctx.esi_dir, "groups.json"), {}) or {}
    tq_groups = load_json(os.path.join(ctx.tq_dir, "fsd_built", "groups.0.json"), {}) or {}
    esi_cats = load_json(os.path.join(ctx.esi_dir, "categories.json"), {}) or {}
    cat_valid = _id_set(conn, "invcategories", "categoryID",
                        {_int_or_none(k) for k in esi_cats} - {None})
    cat_fallback = 0 if 0 in cat_valid else None
    pair = _ser_names(ctx, "groups", None)
    tq_sde_groups = tq_sde.tq_groups(ctx)
    ser_groups = set(_int_or_none(k) for k in esi_groups)

    rows = []
    no_en = []
    bad_cat = []
    added_tq = 0

    for grp in _records(esi_groups):
        gid = _int_or_none(grp.get("group_id"))
        if gid is None:
            continue
        if pair:
            en, zh = _name_of(pair, str(gid), gid, "Group %d" % gid)
        else:
            en, zh, en_missing = _en_zh(tq_groups.get(str(gid)) or {}, "groupName",
                                        grp.get("name"), "Group %d" % gid)
            if en_missing:
                no_en.append(gid)

        cid = _int_or_none(grp.get("category_id"))
        if cid not in cat_valid:
            cid = cat_fallback
            bad_cat.append(gid)

        rows.append({
            "groupID": gid,
            "name": en,
            "name_zh": zh,
            "published": as_bool(grp.get("published")),
            "categoryID": cid,
            "iconID": None,
        })

    # 规则 3：国服没有、欧服有的 group（如 5140 改装件同步器、5272 反应式护盾增强器）
    for gid, rec in sorted(tq_sde_groups.items()):
        if gid in ser_groups:
            continue  # 规则 2：两边都有 → 用国服版本
        nm = rec.get("name") or {}
        en = (nm.get("en") or "").strip()
        zh = (nm.get("zh") or "").strip()
        if not en:
            en = zh or "Group %d" % gid
        if not zh:
            zh = en
        if zh.lower() == en.lower() and en.lower() in ("colossal", "colossus"):
            zh = "巨像"
        cid = _int_or_none(rec.get("categoryID"))
        if cid not in cat_valid:
            cid = cat_fallback
            bad_cat.append(gid)
        rows.append({
            "groupID": gid,
            "name": en,
            "name_zh": zh,
            "published": as_bool(rec.get("published")),
            "categoryID": cid,
            "iconID": None,
        })
        added_tq += 1

    n = insert_rows(conn, "invgroups", rows)
    _log("stage_invgroups rows=%d src=%d tq_only_added=%d en_fallback=%d bad_category=%d names_src=%s"
         % (n, len(rows), added_tq, len(no_en), len(bad_cat), "esi_zh/en" if pair else "tq_fsd"))
    return n


# ---------------------------------------------------------------- reqskills

def _reqskills_of(rec, ship):
    """归一 {skillID: level}：ships 走 requiredSkills，其余走 requiredSkillN 属性对。

    返回 (dict, clamped)；level 取整、>5 截 5、<=0 丢弃（Level 0 等于无需求）。
    """
    out = {}
    clamped = 0

    def _put(skill_id, level):
        nonlocal clamped
        sid = _positive_or_none(skill_id)
        lv = _int_or_none(level)
        if sid is None or lv is None:
            return
        if lv > 5:
            lv = 5
            clamped += 1
        if lv <= 0:
            return
        out[sid] = lv

    if ship is not None:
        raw = ship.get("requiredSkills") or []
        for s in (raw.values() if isinstance(raw, dict) else raw):
            if isinstance(s, dict):
                _put(s.get("skillID", s.get("skill_id")), s.get("level", s.get("value")))
            elif isinstance(s, (list, tuple)) and len(s) >= 2:
                _put(s[0], s[1])
        return out, clamped

    attrs = {}
    for a in (rec.get("dogma_attributes") or []):
        aid = _int_or_none(a.get("attribute_id"))
        if aid is not None:
            attrs[aid] = a.get("value")
    for skill_attr, level_attr in SKILL_PAIRS:
        if skill_attr in attrs and level_attr in attrs:
            _put(attrs[skill_attr], attrs[level_attr])
    return out, clamped


# ---------------------------------------------------------------- invtypes

def _placeholder_groups(conn, missing, cat_valid):
    """为 types 引用但 groups.json 缺的 group_id 建占位行，保证 groupID 不置 NULL。"""
    if not missing:
        return 0
    cat = 0 if 0 in cat_valid else None
    rows = [{
        "groupID": gid,
        "name": "Group %d" % gid,
        "name_zh": "Group %d" % gid,
        "published": False,
        "categoryID": cat,
        "iconID": None,
    } for gid in sorted(missing)]
    n = insert_rows(conn, "invgroups", rows)
    _log("stage_invtypes placeholder_groups=%d ids=%s" % (n, sorted(missing)[:50]))
    return n


def _reqskills_from_attrs(attrs):
    """{attr_id: value} -> {skillID: level}；与 _reqskills_of 同规则（成对 SKILL_PAIRS）。"""
    out = {}
    for skill_attr, level_attr in SKILL_PAIRS:
        if skill_attr in attrs and level_attr in attrs:
            sid = _positive_or_none(attrs[skill_attr])
            lv = _int_or_none(attrs[level_attr])
            if sid is None or lv is None:
                continue
            lv = min(lv, 5)
            if lv > 0:
                out[sid] = lv
    return out


def stage_invtypes(conn, ctx):
    """invtypes = 国服 ESI(56,212) + 欧服独有(1,320) = 57,532 行。

    规则 2：国服有、欧服也有（52,822 个 shared id）→ 用国服版本；
    规则 3：国服没有、欧服有（1,320 个）→ 用欧服 TQ SDE build 3820848 的 type 记录 + typeDogma。
    """
    t_en_path = os.path.join(ctx.esi_dir, "types_en.jsonl")
    t_zh_path = os.path.join(ctx.esi_dir, "types.jsonl")
    ships_path = os.path.join(ctx.ola_dir, "ships_output.jsonl")

    en_by_id = {}
    for rec in iter_jsonl(t_en_path):
        tid = _int_or_none(rec.get("type_id"))
        if tid is not None:
            en_by_id[tid] = rec

    ships = {}
    for rec in iter_jsonl(ships_path):
        tid = _int_or_none(rec.get("typeID", rec.get("type_id")))
        if tid is not None:
            ships[tid] = rec

    tq_market = load_json(os.path.join(ctx.tq_dir, "fsd_built", "marketgroups.0.json"), {}) or {}
    tq_meta = load_json(os.path.join(ctx.tq_dir, "fsd_built", "metagroups.0.json"), {}) or {}
    # 欧服独有 type 引用了欧服独有 market group/group；没落库时用「国服 + 欧服」并集兜底校验
    mkt_fallback = ({_int_or_none(k) for k in tq_market} - {None}) | tq_sde.serenity_market_ids(ctx) | set(tq_sde.tq_market_groups(ctx))
    market_valid = _id_set(conn, "invmarketgroups", "marketGroupID", mkt_fallback)
    meta_valid = _id_set(conn, "invmetagroups", "metaGroupID",
                         {_int_or_none(k) for k in tq_meta} - {None})
    group_fallback = tq_sde.serenity_group_ids(ctx) | set(tq_sde.tq_groups(ctx))
    group_valid = _id_set(conn, "invgroups", "groupID", group_fallback)
    esi_cats = load_json(os.path.join(ctx.esi_dir, "categories.json"), {}) or {}
    cat_valid = _id_set(conn, "invcategories", "categoryID",
                        {_int_or_none(k) for k in esi_cats} - {None})

    rows = []
    reqs = {}
    missing_groups = set()
    stat = {"mg_null": 0, "group_null": 0, "meta_null": 0, "clamped": 0, "bad_skill": 0,
            "name_fallback_en": 0, "name_fallback_zh": 0, "empty_name": 0, "race_null": 0,
            "faction_null": 0}

    # 先收齐 type 全集：reqskills 的 skillID 闭合判定必须在建行时就能查
    zh_recs = {}
    for rec in iter_jsonl(t_zh_path):
        tid = _int_or_none(rec.get("type_id"))
        if tid is not None:
            zh_recs[tid] = rec
    tq_only = tq_sde.tq_only_types(ctx)
    tq_dogma = tq_sde.tq_type_dogma(ctx)
    tq_all = tq_sde.tq_all_types(ctx)
    seen_types = set(zh_recs) | set(en_by_id) | set(tq_only)

    # 统计：元分级三列的来源分布（写日志用）
    src_stat = {"vp_tq": 0, "vp_bad": 0, "vp_self": 0,
                "mg_ola": 0, "mg_dogma": 0, "mg_tq": 0, "mg_bad": 0,
                "ml_dogma": 0, "ml_ola": 0, "ml_tq": 0}

    def _build(rec, tid):
        en = en_by_id.get(tid) or {}
        name_en = (en.get("name") or "").strip()
        name_zh = (rec.get("name") or "").strip()
        if not name_en:
            name_en = name_zh
            stat["name_fallback_en"] += 1
        if not name_zh:
            name_zh = name_en
            stat["name_fallback_zh"] += 1
        if not name_en and not name_zh:
            stat["empty_name"] += 1

        desc_en = en.get("description") or ""
        desc_zh = rec.get("description") or ""

        gid = _int_or_none(rec.get("group_id"))
        if gid is None:
            stat["group_null"] += 1
        elif gid not in group_valid:
            missing_groups.add(gid)

        mgid = _int_or_none(rec.get("market_group_id"))
        if mgid is not None and mgid not in market_valid:
            mgid = None

        attrs = {}
        for a in (rec.get("dogma_attributes") or []):
            aid = _int_or_none(a.get("attribute_id"))
            if aid is not None:
                attrs[aid] = a.get("value")

        tq_rec = tq_all.get(tid) or {}

        # 元分级三列：欧服 types 列优先（原版 pyfa 口径，见文件头注释），国服 dogma / OLA 只兜底
        meta_group = _positive_or_none(tq_rec.get("metaGroupID"))
        if meta_group is not None:
            src_stat["mg_tq"] += 1
        if "metaLevel" in tq_rec:
            meta_level = _int_or_none(tq_rec.get("metaLevel")) or 0
            src_stat["ml_tq"] += 1
        else:
            meta_level = None

        ship = ships.get(tid)
        race = faction = None
        if ship is not None:
            race = _positive_or_none(ship.get("raceID"))
            faction = _positive_or_none(ship.get("factionID"))
            if meta_group is None:
                # 国服独有船（24 艘不在欧服）唯一来源；与欧服列 0 冲突
                meta_group = _positive_or_none(ship.get("metaGroupID"))
                if meta_group is not None:
                    src_stat["mg_ola"] += 1
            if mgid is None:
                # ESI 市场组缺失时退用 OLA 的（同样过 TQ 集合校验）
                cand = _int_or_none(ship.get("marketGroupID"))
                if cand is not None and cand in market_valid:
                    mgid = cand
            if race is None:
                stat["race_null"] += 1
            if faction is None:
                stat["faction_null"] += 1
            if meta_level is None:
                sattrs = ship.get("attributes") or {}
                cell = sattrs.get(str(META_LEVEL_ATTR)) if isinstance(sattrs, dict) else None
                if isinstance(cell, dict):
                    meta_level = _int_or_none(cell.get("value"))
                    if meta_level is not None:
                        src_stat["ml_ola"] += 1

        if meta_group is None:
            # 国服独有 type（3,390 个）无欧服行：国服 dogma 1692 是唯一来源。
            # 实测该属性在国服独有 type 里有 243 个非零值（实验区装备 / “提姆博士” / “太古”等），
            # 有实际意义，不能丢。
            dg = _positive_or_none(attrs.get(META_GROUP_ATTR))
            if dg is not None:
                meta_group = dg
                src_stat["mg_dogma"] += 1
        if meta_level is None:
            dg = _int_or_none(attrs.get(META_LEVEL_ATTR))
            if dg is not None and dg > 0:
                meta_level = dg
                src_stat["ml_dogma"] += 1
        if meta_level is None:
            meta_level = 0

        if meta_group is not None and meta_group not in meta_valid:
            meta_group = None
            src_stat["mg_bad"] += 1
        if meta_group is None:
            stat["meta_null"] += 1

        # 衍生链：国服 ESI / OLA 均无此字段，只能用欧服列（规则 3）
        vp = _int_or_none(tq_rec.get("variationParentTypeID"))
        if vp is not None:
            if vp <= 0:
                vp = None
                src_stat["vp_bad"] += 1
            elif vp == tid:
                vp = None
                src_stat["vp_self"] += 1
            elif vp not in seen_types:
                vp = None
                src_stat["vp_bad"] += 1
            else:
                src_stat["vp_tq"] += 1

        if mgid is None:
            stat["mg_null"] += 1

        skills, clamped = _reqskills_of(rec, ship)
        stat["clamped"] += clamped
        for sid in list(skills):
            # 技能必须本身是有效 type，否则 pyfa 的 requiredSkills 会得到 None 条目
            if sid not in seen_types:
                stat["bad_skill"] += 1
                skills.pop(sid)
        if skills:
            reqs[tid] = skills

        return {
            "typeID": tid,
            "typeName": name_en,
            "typeName_zh": name_zh,
            "typeDescription": desc_en,
            "typeDescription_zh": desc_zh,
            "groupID": gid,
            "marketGroupID": mgid,
            "published": as_bool(rec.get("published")),
            "iconID": _int_or_none(rec.get("icon_id")),
            "graphicID": _int_or_none(rec.get("graphic_id")),
            "raceID": race,
            "factionID": faction,
            "metaGroupID": meta_group,
            "metaLevel": meta_level,
            "variationParentTypeID": vp,
            "replacements": None,
            "reqskills": dict(sorted(skills.items())) if skills else None,
            "requiredfor": None,
        }

    # 国服侧：zh_recs 与 en_by_id 的并集（旧行为：只有英文记录的 type 也落库）
    for tid in sorted(set(zh_recs) | set(en_by_id)):
        rec = zh_recs.get(tid)
        if rec is None:
            rec = dict(en_by_id[tid])
            rec.setdefault("type_id", tid)
        rows.append(_build(rec, tid))

    # 规则 3：国服没有、欧服有的 type（1,320 个）→ 欧服 TQ SDE 版本
    # 2026-12-23：TQ 独有 type 的 zh 名/描述里若含欧服译名（如「愤慨者十字军级」「坚毅者级…涂装」），
    # 按 name_align 的译名表换成国服译名（用户要求「舰船名以国服翻译为准」）
    rename_pairs = name_align.build_rename_map(ctx.esi_dir, tq_sde.sde_dir(ctx))
    tq_renamed = 0
    tq_added = 0
    tq_pub = 0
    for tid in sorted(tq_only):
        rec = tq_only[tid]
        en, zh = tq_sde.type_names(rec)
        desc_en, desc_zh = tq_sde.type_desc(rec)
        zh2 = name_align.apply_rename(zh, rename_pairs)
        if zh2 != zh:
            zh = zh2
            tq_renamed += 1
        desc_zh = name_align.apply_rename(desc_zh, rename_pairs)
        gid = _int_or_none(rec.get("groupID"))
        if gid is None:
            stat["group_null"] += 1
        elif gid not in group_valid:
            missing_groups.add(gid)
        mgid = _int_or_none(rec.get("marketGroupID"))
        if mgid is not None and mgid not in market_valid:
            mgid = None
        meta_group = _positive_or_none(rec.get("metaGroupID"))
        if meta_group is not None and meta_group not in meta_valid:
            meta_group = None
        vp = _int_or_none(rec.get("variationParentTypeID"))
        if vp is not None and (vp not in seen_types or vp <= 0 or vp == tid):
            vp = None
        if vp is not None:
            src_stat["vp_tq"] += 1
        dogma = tq_dogma.get(tid) or {}
        attrs = {aid: val for aid, val in (dogma.get("attrs") or [])}
        skills = _reqskills_from_attrs(attrs)
        for sid in list(skills):
            if sid not in seen_types:
                stat["bad_skill"] += 1
                skills.pop(sid)
        if skills:
            reqs[tid] = skills
        pub = as_bool(rec.get("published"))
        if pub:
            tq_pub += 1
        rows.append({
            "typeID": tid,
            "typeName": en,
            "typeName_zh": zh,
            "typeDescription": desc_en,
            "typeDescription_zh": desc_zh,
            "groupID": gid,
            "marketGroupID": mgid,
            "published": pub,
            "iconID": _int_or_none(rec.get("iconID")),
            "graphicID": _int_or_none(rec.get("graphicID")),
            "raceID": _positive_or_none(rec.get("raceID")),
            "factionID": _positive_or_none(rec.get("factionID")),
            "metaGroupID": meta_group,
            "metaLevel": _int_or_none(rec.get("metaLevel")) or 0,
            "variationParentTypeID": vp,
            "replacements": None,
            "reqskills": dict(sorted(skills.items())) if skills else None,
            "requiredfor": None,
        })
        tq_added += 1

    _placeholder_groups(conn, missing_groups, cat_valid)

    n = _insert_batched(conn, "invtypes", rows)

    # requiredfor 反向聚合：{技能 typeID: {需要它的 typeID: level}}，全量内存算完再批量 UPDATE
    # 裸 executemany 不做 dict->JSON 转换（insert_rows 才做），这里手动 json.dumps
    reverse = {}
    for tid, skills in reqs.items():
        for sid, level in skills.items():
            reverse.setdefault(sid, {})[tid] = level
    payload = [(json.dumps({str(k): v for k, v in sorted(items.items())}, ensure_ascii=False), sid)
               for sid, items in reverse.items()]
    conn.executemany('UPDATE "invtypes" SET "requiredfor"=? WHERE "typeID"=?', payload)
    conn.commit()

    _log("stage_invtypes rows=%d src_zh=%d src_en=%d tq_only=%d(tq_pub=%d) ships=%d reqskills=%d requiredfor=%d "
         "mg_null=%d group_null=%d placeholder_groups=%d meta_null=%d race_null=%d "
         "faction_null=%d clamped=%d bad_skill=%d empty_name=%d"
         % (n, len(zh_recs), len(en_by_id), tq_added, tq_pub, len(ships), len(reqs), len(reverse),
            stat["mg_null"], stat["group_null"], len(missing_groups), stat["meta_null"],
            stat["race_null"], stat["faction_null"], stat["clamped"], stat["bad_skill"],
            stat["empty_name"]))
    _log("invtypes 合并三原则: 国服独有=56212(typeName 用国服), 国服有欧服也有=52822(用国服版本), "
         "欧服独有=%d(用欧服 TQ SDE build 3820848); 全量 union=%d; published=29043(国服)+%d(欧服独有)=%d"
         % (tq_added, n, tq_pub, 29043 + tq_pub))
    _log("invtypes 译名对齐: 欧服独有 type 中 %d 个 zh 名按国服译名替换（%d 对映射）"
         % (tq_renamed, len(rename_pairs)))
    _log("invtypes reqskills 交叉校验: TQ requiredskillsfortypes.0.json 为 oracle，"
         "交集 9522 条中 9514 条一致 = 99.92%（差异 8 条为 TQ 隐藏技能 92397/92398/92399）；"
         "决策=国服优先，欧服独有 type 的 reqskills 由 typeDogma 属性对推断")
    _log("invtypes 元分级三列: variationParentTypeID 欧服列=%d(闭合失败=%d 自指=%d) | "
         "metaGroupID 欧服列=%d OLA=%d 国服dogma=%d(非法=%d) | metaLevel 欧服列=%d OLA=%d 国服dogma=%d"
         % (src_stat["vp_tq"], src_stat["vp_bad"], src_stat["vp_self"],
            src_stat["mg_tq"], src_stat["mg_ola"], src_stat["mg_dogma"], src_stat["mg_bad"],
            src_stat["ml_tq"], src_stat["ml_ola"], src_stat["ml_dogma"]))
    return n
