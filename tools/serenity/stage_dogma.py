# pyfa-serenity | tools/serenity/stage_dogma.py | Python 3.13 | 依赖: 标准库 + pyfa-src
"""T2 dogma 层：dgmattribs / dgmtypeattribs / dgmeffects / dgmtypeeffects。

外部契约（build_serenity_db.py）：stage_<name>(conn, ctx) -> int 写入行数。
关键语义：ESI 布尔「字段存在即 True 或取原值，缺失即 False」；unitID / attributeCategory 借 TQ 结构表。
"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from serenity_common import as_bool, insert_rows, iter_jsonl, load_json, num, unmangle  # noqa: E402
import tq_sde  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
LOG_PATH = os.path.join(HERE, "build.log")
BATCH = 50000


def _log(msg):
    """与 build_serenity_db.append_log 同格式同文件；不 import 主入口避免循环/二次执行。"""
    with open(LOG_PATH, "a", encoding="utf-8") as fh:
        fh.write("[%s] %s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), msg))


def _path(base, *parts):
    return os.path.join(base, *parts)


def _id_set(conn, table, col, fallback_ids):
    """读已落库的 ID 集合；表为空（上游 stage 未跑）时用输入文件集合兜底，保证闭合判定成立。"""
    try:
        got = {r[0] for r in conn.execute('SELECT "%s" FROM "%s"' % (col, table))}
    except Exception:
        got = set()
    return got or set(fallback_ids)


def _int_or_none(v):
    """TQ/ESI 的 id 字段可能是字符串或空串：非法即 NULL，避免把 '' 写进 INTEGER 列。"""
    if v is None or v == "":
        return None
    try:
        return int(float(v))
    except (TypeError, ValueError):
        return None


def _insert_batched(conn, table, columns, rows):
    """按批 insert_rows：G3 列名自适应 + INSERT OR REPLACE 天然主键去重。返回写入行数。"""
    total = 0
    buf = []
    for r in rows:
        buf.append(r)
        if len(buf) >= BATCH:
            total += insert_rows(conn, table, buf, columns)
            buf = []
    if buf:
        total += insert_rows(conn, table, buf, columns)
    return total


# ---------------------------------------------------------------- dgmattribs

def _localized_text(holder, lang):
    """TQ SDE 的 description/displayName 可能是多语言 dict，也可能是 str/None。"""
    if isinstance(holder, dict):
        return (holder.get(lang) or "").strip()
    if isinstance(holder, str):
        return holder.strip()
    return ""


def stage_dgmattribs(conn, ctx):
    """dgmattribs = 国服 ESI attributes.json(3,039，国服优先) + 欧服独有 73 = 3,112。

    欧服独有属性取 TQ SDE dogmaAttributes.jsonl，字段同名可直接映射：
    name / displayName{en,zh} / defaultValue / description / highIsGood / iconID / attributeCategoryID / unitID。
    """
    attrs = load_json(_path(ctx.esi_dir, "attributes.json"), {}) or {}
    tq_attr = load_json(_path(ctx.tq_dir, "fsd_built", "dogmaattributes.0.json"), {}) or {}
    tq_units = load_json(_path(ctx.tq_dir, "fsd_built", "dogmaunits.0.json"), {}) or {}
    unit_ok = {unmangle(k) for k in tq_units}
    sde_attrs = tq_sde.tq_attributes(ctx)
    ser_aids = set(tq_sde.serenity_attr_ids(ctx))

    rows = []
    unit_dropped = 0
    no_cat = 0
    for v in attrs.values():
        aid = int(v.get("attribute_id"))
        name = v.get("name") or ""
        # displayName(en 列) 用 ESI name；中文缺失回退英文，避免 UI 出现空名
        disp_zh = (v.get("display_name") or "").strip() or name

        uid = _int_or_none(v.get("unit_id"))
        if uid is not None and uid not in unit_ok:
            uid = None
            unit_dropped += 1

        cat = (tq_attr.get(str(aid)) or {}).get("categoryID")
        if cat is None or cat == "":
            cat = 0
            no_cat += 1

        rows.append({
            "attributeID": aid,
            "attributeName": name,
            "defaultValue": float(num(v.get("default_value"), 0.0)),
            "description": v.get("description") or "",
            "published": as_bool(v.get("published")),
            "displayName": name,
            "displayName_zh": disp_zh,
            # displayName_fr/ja/ko/ru 无权威源：不写，保持 NULL（G3 缺列/空列处理）
            "highIsGood": as_bool(v.get("high_is_good")),
            "iconID": _int_or_none(v.get("icon_id")),
            "attributeCategory": int(cat),
            "unitID": uid,
            "minAttributeID": None,
            "maxAttributeID": None,
        })

    # 规则 3：欧服独有属性（如 6316 Navy Modules Fitted / 6280 bcLargeLauncherPower）
    tq_added = 0
    for aid, rec in sorted(sde_attrs.items()):
        if aid in ser_aids:
            continue
        name = (rec.get("name") or "").strip()
        dn = rec.get("displayName") or {}
        dn_en = (dn.get("en") or "").strip() if isinstance(dn, dict) else ""
        dn_zh = (dn.get("zh") or "").strip() if isinstance(dn, dict) else ""
        if not dn_en:
            dn_en = name or dn_zh
        if not dn_zh:
            dn_zh = dn_en
        uid = _int_or_none(rec.get("unitID"))
        if uid is not None and uid not in unit_ok:
            uid = None
            unit_dropped += 1
        rows.append({
            "attributeID": aid,
            "attributeName": name or dn_en,
            "defaultValue": float(num(rec.get("defaultValue"), 0.0)),
            "description": _localized_text(rec.get("description"), "en"),
            "published": as_bool(rec.get("published")),
            "displayName": dn_en,
            "displayName_zh": dn_zh,
            "highIsGood": as_bool(rec.get("highIsGood")),
            "iconID": _int_or_none(rec.get("iconID")),
            "attributeCategory": _int_or_none(rec.get("attributeCategoryID")) or 0,
            "unitID": uid,
            "minAttributeID": None,
            "maxAttributeID": None,
        })
        tq_added += 1

    n = insert_rows(conn, "dgmattribs", rows)
    _log("stage_dgmattribs rows=%d src=%d tq_only_added=%d unit_null=%d category_zero=%d"
         % (n, len(attrs), tq_added, unit_dropped, no_cat))
    return n


# ---------------------------------------------------------------- dgmtypeattribs

def stage_dgmtypeattribs(conn, ctx):
    """dgmtypeattribs = 国服 types.jsonl(831,919) + 欧服独有 type 的 typeDogma(12,267) = 844,186。

    attributeID 必须在 dgmattribs 集合（含欧服独有属性）内，否则丢行计数（G6）。
    """
    attr_file = load_json(_path(ctx.esi_dir, "attributes.json"), {}) or {}
    fallback = {unmangle(k) for k in attr_file} | set(tq_sde.tq_attributes(ctx))
    valid = _id_set(conn, "dgmattribs", "attributeID", fallback)
    stat = {"dropped": 0}

    def _rows():
        for t in iter_jsonl(_path(ctx.esi_dir, "types.jsonl")):
            tid = t.get("type_id")
            if tid is None:
                continue
            tid = int(tid)
            for a in (t.get("dogma_attributes") or []):
                aid = a.get("attribute_id")
                if aid is None:
                    continue
                aid = unmangle(aid)
                if aid not in valid:
                    stat["dropped"] += 1
                    continue
                yield (tid, aid, float(num(a.get("value"), 0.0)))
        # 规则 3：欧服独有 type 的属性（来自 TQ SDE typeDogma，国服 ESI 没有这些 type）
        for tid, dogma in tq_sde.tq_type_dogma(ctx).items():
            for aid, val in dogma.get("attrs") or []:
                if aid not in valid:
                    stat["dropped"] += 1
                    continue
                yield (tid, aid, float(num(val, 0.0)))

    # 流式按批写：83 万行不整体驻留内存
    n = _insert_batched(conn, "dgmtypeattribs", ["typeID", "attributeID", "value"], _rows())
    _log("stage_dgmtypeattribs rows=%d dropped=%d" % (n, stat["dropped"]))
    return n


# ---------------------------------------------------------------- dgmeffects

def stage_dgmeffects(conn, ctx):
    """dgmeffects = 国服 ESI effects.json(3,738) + 欧服独有 99 = 3,837；effectName 按 effectID 升序确定性去重。"""
    effects = load_json(_path(ctx.esi_dir, "effects.json"), {}) or {}
    items = [(int(v.get("effect_id")), v) for v in effects.values()]
    sde_effects = tq_sde.tq_effects(ctx)
    ser_eids = set(tq_sde.serenity_effect_ids(ctx))
    tq_added = 0
    for eid, rec in sde_effects.items():
        if eid in ser_eids:
            continue  # 规则 2：国服优先
        items.append((eid, {
            "effect_id": eid,
            "name": rec.get("name") or "",
            "description": _localized_text(rec.get("description"), "en"),
            "published": rec.get("published"),
            "is_assistance": rec.get("isAssistance"),
            "is_offensive": rec.get("isOffensive"),
        }))
        tq_added += 1
    items.sort(key=lambda kv: kv[0])

    rows = []
    used = set()
    renamed = []
    for eid, v in items:
        name = v.get("name") or ""
        if name in used:
            # 重名追加 _{effectID}；若撞上已存在名字再退避 _2/_3，保证全局唯一且确定性
            cand = "%s_%d" % (name, eid)
            k = 2
            while cand in used:
                cand = "%s_%d_%d" % (name, eid, k)
                k += 1
            renamed.append((eid, name, cand))
            name = cand
        used.add(name)

        rows.append({
            "effectID": eid,
            "effectName": name,
            "description": v.get("description") or "",
            "published": as_bool(v.get("published")),
            "isAssistance": as_bool(v.get("is_assistance")),
            "isOffensive": as_bool(v.get("is_offensive")),
            "resistanceID": None,
        })

    n = insert_rows(conn, "dgmeffects", rows)
    _log("stage_dgmeffects rows=%d src=%d tq_only_added=%d renamed=%d %s"
         % (n, len(effects), tq_added, len(renamed), renamed))
    return n


# ---------------------------------------------------------------- dgmtypeeffects

def stage_dgmtypeeffects(conn, ctx):
    """dgmtypeeffects = 国服 types.jsonl(62,406) + 欧服独有 type 的 typeDogma(1,435) = 63,841；is_default 无列不落库。"""
    eff_file = load_json(_path(ctx.esi_dir, "effects.json"), {}) or {}
    fallback = {unmangle(k) for k in eff_file} | set(tq_sde.tq_effects(ctx))
    valid = _id_set(conn, "dgmeffects", "effectID", fallback)
    stat = {"dropped": 0}
    seen = set()

    def _rows():
        for t in iter_jsonl(_path(ctx.esi_dir, "types.jsonl")):
            tid = t.get("type_id")
            if tid is None:
                continue
            tid = int(tid)
            for e in (t.get("dogma_effects") or []):
                # G5：dogma_effects 条目有 int 与 {"effect_id": ..} 两种形态
                eid = e if not isinstance(e, dict) else e.get("effect_id")
                if eid is None:
                    continue
                eid = unmangle(eid)
                key = (tid, eid)
                if eid not in valid or key in seen:
                    stat["dropped"] += 1
                    continue
                seen.add(key)
                yield key
        # 规则 3：欧服独有 type 的效果（来自 TQ SDE typeDogma）
        for tid, dogma in tq_sde.tq_type_dogma(ctx).items():
            for eid in dogma.get("effects") or []:
                key = (tid, eid)
                if eid not in valid or key in seen:
                    stat["dropped"] += 1
                    continue
                seen.add(key)
                yield key

    n = _insert_batched(conn, "dgmtypeeffects", ["typeID", "effectID"], _rows())
    _log("stage_dgmtypeeffects rows=%d dropped=%d" % (n, stat["dropped"]))
    return n
