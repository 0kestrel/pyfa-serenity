# pyfa-serenity | tools/serenity/tq_sde.py | Python 3.13 | 依赖: 标准库
"""国服/欧服三原则合并层（2026-12-15 用户拍板）：

1. 国服有、欧服没有        -> 用国服（Serenity ESI / OLA）
2. 国服有、欧服也有        -> 用国服版本（国服 ID 覆盖）
3. 国服没有、欧服有        -> 用欧服（TQ SDE build 3820848）补齐

欧服源目录默认取 `--tq-dir` 的兄弟目录 `tq-sde/`（与 tq-struct 平级），可用 `--tq-sde-dir` 覆盖。
本模块只做读取 + 归一 + 缓存；所有写入由各 stage 模块负责。
"""
import os
import time

from serenity_common import as_bool, iter_jsonl, load_json, num, unmangle

# 用户指定：Colossal / Colossus 中文译名统一为「巨像」（英文名未给中文时也兜底）
_ZH_OVERRIDE = {"colossal": "巨像", "colossus": "巨像"}

_CACHE = {}


def _log(msg):
    here = os.path.dirname(os.path.abspath(__file__))
    with open(os.path.join(here, "build.log"), "a", encoding="utf-8") as fh:
        fh.write("[%s] tq_sde %s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), msg))


def sde_dir(ctx):
    """欧服 SDE 目录：优先 --tq-sde-dir，否则 tq-dir 的兄弟目录 tq-sde。"""
    d = getattr(ctx, "tq_sde_dir", None)
    if d:
        return os.path.abspath(d)
    return os.path.abspath(os.path.join(ctx.tq_dir, os.pardir, "tq-sde"))


def fix_zh_name(en, zh):
    """中文名缺失或与英文同名且属于 Colossal/Colossus 时，统一译为「巨像」。"""
    en = (en or "").strip()
    zh = (zh or "").strip()
    if en and zh.lower() == en.lower() and en.lower() in _ZH_OVERRIDE:
        return _ZH_OVERRIDE[en.lower()]
    return zh


def _lang_text(holder, lang, default=""):
    if isinstance(holder, dict):
        return (holder.get(lang) or "").strip()
    if isinstance(holder, str):
        return holder.strip()
    return default


# ---------------------------------------------------------------- 欧服小表（整体读，内存可控）

def _small_jsonl(ctx, name, key):
    cache_key = ("small", sde_dir(ctx), name)
    if cache_key in _CACHE:
        return _CACHE[cache_key]
    path = os.path.join(sde_dir(ctx), name)
    out = {}
    if os.path.isfile(path):
        for rec in iter_jsonl(path):
            k = rec.get(key)
            if k is not None:
                out[int(k)] = rec
    _CACHE[cache_key] = out
    return out


def tq_categories(ctx):
    return _small_jsonl(ctx, "categories.jsonl", "categoryID")


def tq_groups(ctx):
    return _small_jsonl(ctx, "groups.jsonl", "groupID")


def tq_attributes(ctx):
    return _small_jsonl(ctx, "dogmaAttributes.jsonl", "attributeID")


def tq_effects(ctx):
    return _small_jsonl(ctx, "dogmaEffects.jsonl", "effectID")


def tq_market_groups(ctx):
    return _small_jsonl(ctx, "marketGroups.jsonl", "marketGroupID")


def tq_meta_groups(ctx):
    return _small_jsonl(ctx, "metaGroups.jsonl", "metaGroupID")


def tq_units(ctx):
    return _small_jsonl(ctx, "dogmaUnits.jsonl", "unitID")


def tq_dynamic_items(ctx):
    return _small_jsonl(ctx, "dynamicItemAttributes.jsonl", "typeID")


def tq_clone_grades(ctx):
    return _small_jsonl(ctx, "cloneGrades.jsonl", "cloneGradeID")


# ---------------------------------------------------------------- 国服 ID 集合（用于判定「国服没有」）

def _serenity_ids(ctx, kind):
    key = ("ser_ids", os.path.abspath(ctx.esi_dir), kind)
    if key in _CACHE:
        return _CACHE[key]
    esi = ctx.esi_dir
    ids = set()
    if kind == "types":
        for rec in iter_jsonl(os.path.join(esi, "types.jsonl")):
            tid = rec.get("type_id")
            if tid is not None:
                ids.add(int(tid))
    elif kind == "groups":
        ids = {unmangle(k) for k in (load_json(os.path.join(esi, "groups.json"), {}) or {})}
    elif kind == "categories":
        ids = {unmangle(k) for k in (load_json(os.path.join(esi, "categories.json"), {}) or {})}
    elif kind == "attributes":
        ids = {unmangle(k) for k in (load_json(os.path.join(esi, "attributes.json"), {}) or {})}
    elif kind == "effects":
        ids = {unmangle(k) for k in (load_json(os.path.join(esi, "effects.json"), {}) or {})}
    elif kind == "marketgroups":
        mz = load_json(os.path.join(esi, "marketgroups_zh.json"), None)
        if isinstance(mz, dict):
            ids = {unmangle(k) for k in mz}
        else:
            raw = load_json(os.path.join(esi, "market_group_ids.json"), []) or []
            ids = {int(x) for x in raw}
    _CACHE[key] = ids
    return ids


def serenity_type_ids(ctx):
    return _serenity_ids(ctx, "types")


def serenity_group_ids(ctx):
    return _serenity_ids(ctx, "groups")


def serenity_category_ids(ctx):
    return _serenity_ids(ctx, "categories")


def serenity_attr_ids(ctx):
    return _serenity_ids(ctx, "attributes")


def serenity_effect_ids(ctx):
    return _serenity_ids(ctx, "effects")


def serenity_market_ids(ctx):
    return _serenity_ids(ctx, "marketgroups")


# ---------------------------------------------------------------- 欧服独有的 types / typeDogma

def tq_only_types(ctx):
    """扫欧服 types.jsonl，只保留国服没有的 type（规则 3），返回 {typeID: rec}。"""
    key = ("tq_only_types", os.path.abspath(ctx.esi_dir), sde_dir(ctx))
    if key in _CACHE:
        return _CACHE[key]
    ser = serenity_type_ids(ctx)
    path = os.path.join(sde_dir(ctx), "types.jsonl")
    out = {}
    if os.path.isfile(path):
        for rec in iter_jsonl(path):
            tid = rec.get("typeID")
            if tid is None:
                continue
            tid = int(tid)
            if tid not in ser:
                out[tid] = rec
    _CACHE[key] = out
    _log("tq-only types=%d" % len(out))
    return out


def tq_all_types(ctx):
    """扫欧服 types.jsonl 全表，返回 {typeID: rec}。

    国服 ESI 的 types 端点**不含** variationParentTypeID / metaGroupID / metaLevel，
    这三列是纯结构关系（衍生链、元分级），不是数值——按三原则规则 3 用欧服补，
    否则 pyfa 右键「Variations」衍生型号菜单拿不到数据（getVariations 靠 variationParentTypeID 找）。
    """
    key = ("tq_all_types", sde_dir(ctx))
    if key in _CACHE:
        return _CACHE[key]
    path = os.path.join(sde_dir(ctx), "types.jsonl")
    out = {}
    if os.path.isfile(path):
        for rec in iter_jsonl(path):
            tid = rec.get("typeID")
            if tid is not None:
                out[int(tid)] = rec
    _CACHE[key] = out
    _log("tq-all types=%d" % len(out))
    return out


def tq_type_dogma(ctx):
    """欧服 typeDogma.jsonl -> 仅欧服独有 type 的 {typeID: {'attrs': [(aid, val)], 'effects': [eid]}}。"""
    key = ("tq_dogma", os.path.abspath(ctx.esi_dir), sde_dir(ctx))
    if key in _CACHE:
        return _CACHE[key]
    only = tq_only_types(ctx)
    path = os.path.join(sde_dir(ctx), "typeDogma.jsonl")
    out = {}
    if os.path.isfile(path):
        for rec in iter_jsonl(path):
            tid = rec.get("typeID")
            if tid is None:
                continue
            tid = int(tid)
            if tid not in only:
                continue
            attrs = []
            for a in rec.get("dogmaAttributes") or []:
                aid = a.get("attributeID")
                if aid is not None:
                    attrs.append((int(aid), a.get("value")))
            effects = []
            for e in rec.get("dogmaEffects") or []:
                eid = e.get("effectID") if isinstance(e, dict) else e
                if eid is not None:
                    effects.append(int(eid))
            out[tid] = {"attrs": attrs, "effects": effects}
    _CACHE[key] = out
    return out


def tq_type_bonus(ctx):
    """欧服 typeBonus.jsonl -> {typeID: rec}（用于补 invtraits 的舰船加成文本）。"""
    return _small_jsonl(ctx, "typeBonus.jsonl", "typeID")


# ---------------------------------------------------------------- 合并口径的名称取值

def type_names(rec):
    """TQ SDE 风格 type 记录 -> (en, zh)。rec['name'] 为多语言 dict。"""
    holder = rec.get("name")
    en = _lang_text(holder, "en")
    zh = fix_zh_name(en, _lang_text(holder, "zh") or en)
    return en or zh, zh or en


def type_desc(rec):
    """TQ SDE 风格 type 记录 -> (desc_en, desc_zh)；description 可能是多语言 dict 或 str。"""
    holder = rec.get("description")
    if isinstance(holder, dict):
        en = holder.get("en") or ""
        zh = holder.get("zh") or ""
        return en, zh
    text = holder if isinstance(holder, str) else ""
    return text, text
