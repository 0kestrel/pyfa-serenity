# pyfa-serenity | tools/serenity/stage_struct.py | Python 3.13 | 依赖: 标准库 + pyfa-src
"""T3 阶段实现：TQ 结构表（dgmunits/invmetagroups/invmarketgroups 整表照搬）
+ alphaClones/alphaCloneSkills + implantsets（英文名正则聚合）+ mutaplasmid 三空表。

invtraits 已迁到 stage_traits.py（wiki 人类文案主源 + TQ 补 + 国服 dogma 校正/合成）。
旧的 OLA 机器派生文案实现已删除——它会把 `-6.0% / 级`、`op=2 val=0.0` 这类
dogma 摘要写进浮窗，覆盖官方人类文案。

数据源（G1，只读）：
    tq-struct/fsd_built/dogmaunits.0.json       -> dgmunits
    tq-struct/fsd_built/metagroups.0.json       -> invmetagroups
    tq-struct/fsd_built/marketgroups.0.json     -> invmarketgroups
    tq-struct/fsd_lite/clonegrades.0.json       -> alphaClones / alphaCloneSkills
    serenity-raw/esi/{types.jsonl,types_en.jsonl} -> implantsets
"""
import collections
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from serenity_common import (  # noqa: E402
    as_bool, insert_rows, iter_jsonl, load_json, num, table_columns, unmangle,
)
import tq_sde  # noqa: E402


def _append_log(line):
    """复用主入口 append_log（脚本模式下 build_serenity_db 就是 __main__），独立运行时兜底 print。"""
    for mod_name in ("__main__", "build_serenity_db"):
        fn = getattr(sys.modules.get(mod_name), "append_log", None)
        if callable(fn):
            fn(line)
            return
    print(line)


# ---------------------------------------------------------------- FSD 读取

# FSD 的 en-us 键名和 ORM 列后缀不一致：列名 "x" 装 en，其余是 "x_fr" 这类后缀
_LANG_SUFFIX = ("_fr", "_ja", "_ko", "_ru")


def _fsd_items(path):
    """FSD 结构表 -> [(id, rec)]；兼容 {id: rec} 与 {"_items": [{"_key": id, ...}]} 两种形态。"""
    data = load_json(path, default=None)
    if data is None:
        return []
    if isinstance(data, dict) and isinstance(data.get("_items"), list):
        return _keyed(data["_items"])
    if isinstance(data, dict):
        out = []
        for k, rec in data.items():
            if not isinstance(rec, dict):
                continue
            try:
                out.append((unmangle(k), rec))
            except (TypeError, ValueError):
                continue  # 非整数 key（如元数据键）跳过
        return out
    if isinstance(data, list):
        return _keyed(data)
    return []


def _keyed(records):
    """list 形态：取 _key/id，取不到或非整数的条目直接丢（unmangle 会抛）。"""
    out = []
    for rec in records:
        if not isinstance(rec, dict):
            continue
        raw = rec.get("_key", rec.get("id"))
        if raw in (None, ""):
            continue
        try:
            out.append((unmangle(raw), rec))
        except (TypeError, ValueError):
            continue
    return out


def _lang_cols(base, text, filler=None):
    """多语 dict -> 一行的多语列；en 列取 en-us，zh 取 zh，二者缺失互相回退，其他语言有则写无则 None。"""
    text = text if isinstance(text, dict) else {}
    en = text.get("en-us") or text.get("zh") or filler
    zh = text.get("zh") or en
    row = {base: en, base + "_zh": zh}
    for suf in _LANG_SUFFIX:
        row[base + suf] = text.get(suf[1:])
    return row


# ---------------------------------------------------------------- 1) dgmunits

def stage_dgmunits(conn, ctx):
    """TQ dogmaunits.0.json -> dgmunits（unitID/unitName/displayName 多语）。

    ORM 表无 description 列（G3：列以 ORM 为准，多的键丢弃），故 description 不入库。
    """
    path = os.path.join(ctx.tq_dir, "fsd_built", "dogmaunits.0.json")
    items = _fsd_items(path)
    if not items:
        _append_log("WARN dgmunits: 无数据或文件缺失 %s" % path)
        return 0

    rows = []
    for uid, rec in items:
        name = rec.get("name") or "Unit %s" % uid
        row = {"unitID": uid, "unitName": name}
        # 4 个单位（103/122/129/143）无 displayName：回退 unitName，不让列空着
        row.update(_lang_cols("displayName", rec.get("displayName"), filler=name))
        rows.append(row)

    n = insert_rows(conn, "dgmunits", rows)
    _append_log("dgmunits rows=%d src=%s（description 无 ORM 列，已丢弃）" % (n, path))
    return n


# ---------------------------------------------------------------- 2) invmetagroups

def stage_invmetagroups(conn, ctx):
    """TQ metagroups.0.json -> invmetagroups（metaGroupID/metaGroupName 多语；无 description/iconID 列）。"""
    path = os.path.join(ctx.tq_dir, "fsd_built", "metagroups.0.json")
    items = _fsd_items(path)
    if not items:
        _append_log("WARN invmetagroups: 无数据或文件缺失 %s" % path)
        return 0

    rows = []
    for gid, rec in items:
        row = {"metaGroupID": gid}
        row.update(_lang_cols("metaGroupName", rec.get("name"), filler="Meta %s" % gid))
        rows.append(row)

    n = insert_rows(conn, "invmetagroups", rows)
    _append_log("invmetagroups rows=%d src=%s（description/iconID/color 无 ORM 列，已丢弃）" % (n, path))
    return n


# ---------------------------------------------------------------- 3) invmarketgroups

def stage_invmarketgroups(conn, ctx):
    """invmarketgroups = 国服 ESI 市场树(2,156) + 欧服独有 21 节点 = 2,177。

    规则 2：两边都有（2,106 个 shared）→ 用国服版本（名字/父节点/描述取 ESI，国服父节点优先）；
    规则 3：国服没有、欧服有（21 个，多为国服尚未上线的分支，如 Synchronizer Rigs / Hybrid Drones）
        → 用 TQ SDE marketGroups.jsonl 的 name/description/parentGroupID/iconID。
    静服独有 50 个（ESI 市场树有而欧服旧 SDE 没有）保留。
    hasTypes 以国服/欧服并集的结果集派生：存在直接挂在本节点的 type 即 True。
    """
    mz = load_json(os.path.join(ctx.esi_dir, "marketgroups_zh.json"), None)
    me = load_json(os.path.join(ctx.esi_dir, "marketgroups_en.json"), None)
    tq_mkt = tq_sde.tq_market_groups(ctx)
    if not isinstance(mz, dict) or not isinstance(me, dict):
        _append_log("WARN invmarketgroups: 缺 ESI marketgroups_zh/en.json，回退旧 TQ FSD 结构表")
        return _fallback_marketgroups_tq_fsd(conn, ctx)

    tq_ids = set(tq_mkt)
    # 并集全集 + 父节点先按并集闭合
    all_ids = {int(k) for k in mz} | tq_ids
    # 直接挂在本节点上的 type 数（用于派生 hasTypes）
    direct = collections.Counter()
    for rec in iter_jsonl(os.path.join(ctx.esi_dir, "types.jsonl")):
        mg = rec.get("market_group_id")
        if mg:
            direct[int(mg)] += 1
    ser_types = {int(r.get("type_id")) for r in iter_jsonl(os.path.join(ctx.esi_dir, "types.jsonl")) if r.get("type_id") is not None}
    for tid, rec in tq_sde.tq_only_types(ctx).items():
        mg = rec.get("marketGroupID")
        if mg:
            direct[int(mg)] += 1

    def _parent(raw, gid):
        if raw in (None, "", 0, -1):
            return None
        pid = int(raw)
        if pid == gid or pid not in all_ids:
            return None
        return pid

    rows = []
    dangling = []
    tq_added = 0
    for k in sorted(int(x) for x in mz):
        zr = mz[str(k)]
        er = me.get(str(k)) or {}
        en = (er.get("name") or "").strip()
        zh = (zr.get("name") or "").strip()
        if not en:
            en = zh or "Market %d" % k
        if not zh:
            zh = en
        pid = _parent(zr.get("parent_group_id"), k)
        if pid is None and zr.get("parent_group_id"):
            dangling.append((k, zr.get("parent_group_id")))
        # iconID / hasTypes：ESI 市场组无这两字段；两边都有时借 TQ 结构值（保留旧行为，避免 pyfa 把
        # 「有子节点又有直接物品」的组按 hasTypes=True 误判隐藏）；纯国服独有节点按直接物品派生。
        tq_rec = tq_mkt.get(k)
        if tq_rec is not None:
            has_types = as_bool(tq_rec.get("hasTypes"))
            icon = num(tq_rec.get("iconID"), None)
        else:
            has_types = direct.get(k, 0) > 0
            icon = None
        rows.append({
            "marketGroupID": k,
            "parentGroupID": pid,
            "iconID": icon,
            "hasTypes": has_types,
            "marketGroupName": en,
            "marketGroupName_zh": zh,
            "marketGroupDescription": (er.get("description") or "").strip() or ((zr.get("description") or "").strip()),
            "marketGroupDescription_zh": (zr.get("description") or "").strip() or (er.get("description") or "").strip(),
        })

    # 规则 3：欧服独有的 21 个市场组节点
    for k in sorted(tq_ids - {int(x) for x in mz}):
        rec = tq_mkt[k]
        nm = rec.get("name") or {}
        ds = rec.get("description") or {}
        en = (nm.get("en") or "").strip()
        zh = (nm.get("zh") or "").strip()
        if not en:
            en = zh or "Market %d" % k
        if not zh:
            zh = en
        if zh.lower() == en.lower() and en.lower() in ("colossal", "colossus"):
            zh = "巨像"
        pid = _parent(rec.get("parentGroupID"), k)
        rows.append({
            "marketGroupID": k,
            "parentGroupID": pid,
            "iconID": num(rec.get("iconID"), None),
            "hasTypes": direct.get(k, 0) > 0 or as_bool(rec.get("hasTypes")),
            "marketGroupName": en,
            "marketGroupName_zh": zh,
            "marketGroupDescription": (ds.get("en") or "").strip() if isinstance(ds, dict) else "",
            "marketGroupDescription_zh": (ds.get("zh") or "").strip() if isinstance(ds, dict) else "",
        })
        tq_added += 1

    n = insert_rows(conn, "invmarketgroups", rows)
    _append_log("invmarketgroups rows=%d 国服=%d 欧服独有新增=%d 悬空父节点置 NULL=%d %s "
                "hasTypes=%d"
                % (n, len(mz), tq_added, len(dangling), dangling[:10],
                   sum(1 for r in rows if r["hasTypes"])))
    return n


def _fallback_marketgroups_tq_fsd(conn, ctx):
    """缺 ESI 市场树时回退旧逻辑（TQ FSD 整表照搬），保持 build 不中断。"""
    path = os.path.join(ctx.tq_dir, "fsd_built", "marketgroups.0.json")
    items = _fsd_items(path)
    if not items:
        _append_log("WARN invmarketgroups: 无数据或文件缺失 %s" % path)
        return 0
    ids = {gid for gid, _ in items}
    rows = []
    for gid, rec in items:
        raw_parent = rec.get("parentGroupID")
        pid = None
        if raw_parent not in (None, ""):
            pid = unmangle(raw_parent)
            if pid in (0, -1) or pid == gid or pid not in ids:
                pid = None
        row = {"marketGroupID": gid, "parentGroupID": pid,
               "iconID": num(rec.get("iconID"), None), "hasTypes": as_bool(rec.get("hasTypes"))}
        row.update(_lang_cols("marketGroupName", rec.get("name"), filler="Market %s" % gid))
        row.update(_lang_cols("marketGroupDescription", rec.get("description")))
        rows.append(row)
    return insert_rows(conn, "invmarketgroups", rows)


# ---------------------------------------------------------------- 5) alphaClones

_TYPE_IDS_CACHE = {}


def _esi_type_ids(ctx):
    """ESI types.jsonl 的 type_id 全集（每进程只读一次）。DB invtypes 可能还没落（T1 并行），不依赖。"""
    key = os.path.abspath(ctx.esi_dir)
    if key not in _TYPE_IDS_CACHE:
        path = os.path.join(key, "types.jsonl")
        ids = set()
        if os.path.isfile(path):
            for rec in iter_jsonl(path):
                tid = num(rec.get("type_id"), None)
                if tid is not None:
                    ids.add(tid)
        _TYPE_IDS_CACHE[key] = ids
    return _TYPE_IDS_CACHE[key]


def _clone_skill_map(rec):
    """skills 段归一 -> {typeID: level}；兼容 [{typeID,level}] 与 {typeID: level} 两种形态。"""
    raw = rec.get("skills")
    out = {}
    if isinstance(raw, dict):
        for k, lv in raw.items():
            tid, level = num(k, None), num(lv, None)
            if tid is not None and level is not None:
                out[tid] = level
        return out
    for item in raw or []:
        if not isinstance(item, dict):
            continue
        tid = num(item.get("typeID", item.get("type_id")), None)
        level = num(item.get("level", item.get("value")), None)
        if tid is not None and level is not None:
            out[tid] = level
    return out


def stage_alphaclones(conn, ctx):
    """clonegrades.0.json -> alphaClones(1, 'Alpha Clone') + alphaCloneSkills(175)。

    与 pyfa db_update.processCloneGrades 等价：先校验各种族 skillset 一致，再只取 alphaCloneID==1。
    任何异常 -> 两表 0 行 + WARN（不中断构建）。
    """
    path = os.path.join(ctx.tq_dir, "fsd_lite", "clonegrades.0.json")
    clone_id = 1
    try:
        data = load_json(path, default=None)
        if not isinstance(data, dict):
            raise ValueError("clonegrades 非 dict（得到 %s）" % type(data).__name__)

        sets = {}
        for cid, rec in data.items():
            if not isinstance(rec, dict) or "skills" not in rec:
                continue
            try:
                clone_key = unmangle(cid)
            except (TypeError, ValueError):
                continue  # 非整数 key 不是 clone grade
            skills = _clone_skill_map(rec)
            if skills:
                sets[clone_key] = skills
        if not sets:
            raise ValueError("无 skills 段")

        # 各种族技能集必须完全一致，否则任一 clone 都不代表 Alpha 上限（pyfa 同样直接抛错）
        base_id = sorted(sets)[0]
        for cid, skills in sets.items():
            if skills != sets[base_id]:
                raise ValueError("各种族 skillset 不一致：%s vs %s" % (base_id, cid))

        if clone_id not in sets:
            clone_id = base_id
            _append_log("WARN alphaclones: 缺 key '1'，回退首个 key=%s" % clone_id)

        known = _esi_type_ids(ctx)
        skills = sets[clone_id]
        dropped = [t for t in skills if known and t not in known]
        if known:
            skills = {t: lv for t, lv in skills.items() if t in known}

        parent = insert_rows(conn, "alphaClones", [{"alphaCloneID": clone_id, "alphaCloneName": "Alpha Clone"}])
        skill_rows = [{"alphaCloneID": clone_id, "typeID": t, "level": lv} for t, lv in sorted(skills.items())]
        n = insert_rows(conn, "alphaCloneSkills", skill_rows)
        _append_log("alphaclones clone(%d)=%d skills=%d 丢弃(不在 types.jsonl)=%d src=%s 明细=%s"
                    % (clone_id, parent, n, len(dropped), path, dropped[:25]))
        return n
    except Exception as exc:  # noqa: BLE001 - 数据异常只降级为空表，不能拖死整条流水线
        _append_log("WARN alphaclones: 解析失败，两表保持空表：%s (%s)" % (exc, path))
        print("WARN alphaclones 失败: %s" % exc)
        return 0


# ---------------------------------------------------------------- 6) implantsets

# pyfa db_update.processImplantSets 只认这两个植入体组；不加组过滤会把 group 724 的
# "High-grade Ascendancy Alpha Blueprint" 这类图纸收进植入体串（22 组假数据）。
_IMPLANT_GROUPS = (300, 1730)
_IMPLANT_RE = re.compile(
    r"(?P<grade>(High|Mid|Low)-grade) (?P<set>\w+) (?P<implant>(Alpha|Beta|Gamma|Delta|Epsilon|Omega))",
    re.IGNORECASE,
)
_IMPLANT_SPECIALS = {"Genolution": ("Genolution Core Augmentation", r"CA-\d+")}


def stage_implantsets(conn, ctx):
    """ESI 英文名正则聚合 -> implantsets（setID 自增，档位+套装名唯一，implants 逗号串升序）。

    组过滤 (300,1730) + published 与 pyfa 一致；Genolution 走特例正则。
    匹配不到 -> 0 行 + WARN。
    """
    esi_dir = os.path.abspath(ctx.esi_dir)
    types_path = os.path.join(esi_dir, "types.jsonl")
    en_path = os.path.join(esi_dir, "types_en.jsonl")
    if not (os.path.isfile(types_path) and os.path.isfile(en_path)):
        _append_log("WARN implantsets: 缺 %s 或 %s" % (types_path, en_path))
        return 0

    type_meta = {}  # type_id -> (group_id, published)
    for rec in iter_jsonl(types_path):
        tid = num(rec.get("type_id"), None)
        if tid is None:
            continue
        type_meta[tid] = (num(rec.get("group_id"), None), as_bool(rec.get("published")))
    type_en = {}
    for rec in iter_jsonl(en_path):
        tid = num(rec.get("type_id"), None)
        if tid is not None:
            type_en[tid] = rec.get("name") or ""

    found = {}  # (gradeName, setName) -> set(typeID)
    for tid, (group_id, published) in type_meta.items():
        if not published or group_id not in _IMPLANT_GROUPS:
            continue
        name = type_en.get(tid) or ""
        match = _IMPLANT_RE.match(name)
        if match:
            found.setdefault((match.group("grade"), match.group("set")), set()).add(tid)
            continue
        for set_handle, (set_name, implant_pattern) in _IMPLANT_SPECIALS.items():
            if re.match(r"(?P<set>%s) (?P<implant>%s)" % (set_name, implant_pattern), name):
                found.setdefault((None, set_handle), set()).add(tid)
                break

    rows = []
    thin = 0
    for (grade_name, set_name), implants in sorted(
            ((k, v) for k, v in found.items()),
            key=lambda kv: (kv[0][0] or "", kv[0][1])):
        if len(implants) < 2:  # 单件凑不成套，pyfa 同款门槛
            thin += 1
            continue
        rows.append({
            "setName": set_name,
            "gradeName": grade_name,
            "implants": ",".join(str(t) for t in sorted(implants)),
        })

    if not rows:
        _append_log("WARN implantsets: 正则未命中（0 行）types=%s en=%s" % (types_path, en_path))
        print("WARN implantsets: 正则未命中")
        return 0

    for idx, row in enumerate(rows, start=1):
        row["setID"] = idx
    n = insert_rows(conn, "implantsets", rows)
    _append_log("implantsets rows=%d（单件丢弃 %d）组=%s src=%s/%s"
                % (n, thin, ", ".join("%s|%s" % (r["gradeName"], r["setName"]) for r in rows[:8]),
                   types_path, en_path))
    return n


# ---------------------------------------------------------------- 7) muta 空表

def stage_muta(conn, ctx):
    """mutaplasmids 三表：国服 ESI 没有动态物品属性（无此 endpoint），规则 3 → 用欧服 TQ SDE 的 dynamicItemAttributes.jsonl。

    欧服数据 441 个 mutaplasmid、2,308 条属性区间、6,030 个适用物品；
    全部 FK 闭合（typeID/resultingTypeID/applicableTypeID ∈ 国服+欧服并集 invtypes，attributeID ∈ dgmattribs）。
    """
    tables = ("mutaplasmids", "mutaplasmidAttributes", "mutaplasmidItems")
    missing = [t for t in tables if not table_columns(conn, t)]
    if missing:
        _append_log("WARN muta: 缺表 %s（init 阶段未建？）" % ",".join(missing))
        print("WARN muta: 缺表 %s" % ",".join(missing))
        return 0

    dyn = tq_sde.tq_dynamic_items(ctx)
    if not dyn:
        _append_log("WARN muta: 欧服 dynamicItemAttributes.jsonl 缺失，三表保持空表")
        print("WARN muta: 欧服 dynamicItemAttributes.jsonl 缺失")
        return 0

    valid_types = {r[0] for r in conn.execute("SELECT typeID FROM invtypes")}
    valid_attrs = {r[0] for r in conn.execute("SELECT attributeID FROM dgmattribs")}
    rows_m, rows_a, rows_i = [], [], []
    bad = collections.Counter()
    for tid, rec in sorted(dyn.items()):
        mapping = rec.get("inputOutputMapping") or [{}]
        m = mapping[0] if isinstance(mapping, list) and mapping else {}
        resulting = m.get("resultingType")
        if resulting not in valid_types:
            bad["resulting"] += 1
            continue
        rows_m.append({"typeID": tid, "resultingTypeID": resulting})
        for app in m.get("applicableTypes") or []:
            if app not in valid_types:
                bad["applicable"] += 1
                continue
            rows_i.append({"typeID": tid, "applicableTypeID": app})
        for attr in rec.get("attributeIDs") or []:
            aid = attr.get("attributeID")
            if aid not in valid_attrs:
                bad["attr"] += 1
                continue
            rows_a.append({"typeID": tid, "attributeID": aid,
                           "min": float(attr.get("min", 0.0)), "max": float(attr.get("max", 0.0))})

    n1 = insert_rows(conn, "mutaplasmids", rows_m)
    n2 = insert_rows(conn, "mutaplasmidAttributes", rows_a)
    n3 = insert_rows(conn, "mutaplasmidItems", rows_i)
    _append_log("muta rows: mutaplasmids=%d attrs=%d items=%d 丢弃=%s src=欧服 tq-sde/dynamicItemAttributes.jsonl"
                % (n1, n2, n3, dict(bad)))
    print("muta: mutaplasmids=%d attrs=%d items=%d 丢弃=%s" % (n1, n2, n3, dict(bad)))
    return n1
