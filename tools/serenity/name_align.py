# pyfa-serenity | tools/serenity/name_align.py | Python 3.13 | 依赖: 标准库
"""国服译名对齐层（2026-12-23 用户拍板）。

用户要求：**「有部分国服和欧服有差距的舰船名，以国服翻译为准」**。
欧服 TQ 的 traits 文案 / 独有 type 名称与描述里，用的是欧服译名（如「十字军级」「枪骑兵级无畏舰」
「昇威运载舰」「集成传感器阵列」「移动相位锚标」「突破者座舱发射器」「梅特诺克斯卫星钻探」），
而国服 ESI 同 typeID 的 name 是另一套译名（「科洛斯级」「长枪无畏舰操作」「昇威运载舰操作」
「集成感应器阵列」「移动式相位锚标」「破坏者座舱发射器」「星诺卫星钻探」）。

本模块从「国服 ESI types.jsonl × 欧服 TQ types.jsonl」按 typeID 对齐，自动推导出一张
**TQ 名 -> 国服名** 的重命名表，供 stage_traits / stage_types / validate_db 三处共用同一口径。

推导规则（全部满足才入表）：
  1. typeID 国服、欧服都有（两边各有一行可对齐）；
  2. 两边的 zh 名都非空且不相同；
  3. TQ 名**不是**国服任何 type 的名字（否则「采矿驳船操作」这种国服也有同名 type 的键会被误换）；
  4. 该 TQ 名在全部对齐结果里**只有一个**国服对应名（单义，避免 97 个多义键误伤）；
  5. 所属 category ∈ _ALLOWED_CATS（舰船 / 技能 / 装备 / 可部署 / 建筑 / 建筑装备）；
  6. TQ 名长度 >= 3（单字/双字替换面太大，收益低风险高）。

替换时**长键优先**（先换「刺客级舰队型」再换「刺客级」），避免子串错配。
"""
import collections
import os

from serenity_common import iter_jsonl, load_json

# 允许入表的 category：舰船 6 / 装备 7 / 技能 16 / 可部署 22 / 建筑 65 / 建筑装备 66
_ALLOWED_CATS = {6, 7, 16, 22, 65, 66}

# 最小键长：<=2 的键（如「刺客」类短名）替换面过大，宁缺勿错
_MIN_KEY_LEN = 3

_CACHE = {}


def _serenity_side(esi_dir):
    """国服侧：{typeID: (zh_name, category_id)} + 全部国服 zh 名集合。"""
    key = ("ser", os.path.abspath(esi_dir))
    if key in _CACHE:
        return _CACHE[key]
    groups = load_json(os.path.join(esi_dir, "groups.json"), {}) or {}
    cat_of_group = {}
    for k, v in groups.items():
        try:
            cat_of_group[int(k)] = v.get("category_id")
        except (TypeError, ValueError):
            continue
    names = {}
    gid = {}
    for rec in iter_jsonl(os.path.join(esi_dir, "types.jsonl")):
        tid = rec.get("type_id")
        if tid is None:
            continue
        tid = int(tid)
        names[tid] = (rec.get("name") or "").strip()
        g = rec.get("group_id")
        gid[tid] = int(g) if g is not None else None
    name_set = {n for n in names.values() if n}
    out = (names, gid, cat_of_group, name_set)
    _CACHE[key] = out
    return out


def _tq_side(tq_sde_dir):
    """欧服侧：{typeID: zh_name}（TQ types.jsonl 的 name['zh']）。"""
    key = ("tq", os.path.abspath(tq_sde_dir))
    if key in _CACHE:
        return _CACHE[key]
    out = {}
    path = os.path.join(tq_sde_dir, "types.jsonl")
    if os.path.isfile(path):
        for rec in iter_jsonl(path):
            tid = rec.get("typeID")
            if tid is None:
                continue
            nm = rec.get("name") or {}
            zh = nm.get("zh") if isinstance(nm, dict) else nm
            if zh:
                out[int(tid)] = zh.strip()
    _CACHE[key] = out
    return out


def build_rename_map(esi_dir, tq_sde_dir):
    """推导 TQ 译名 -> 国服译名 的重命名表；返回 [(tq_name, serenity_name)]，长键优先。

    同一次构建内缓存；参数不同则重新推导。
    """
    key = ("rmap", os.path.abspath(esi_dir), os.path.abspath(tq_sde_dir))
    if key in _CACHE:
        return _CACHE[key]

    names, gid, cat_of_group, name_set = _serenity_side(esi_dir)
    tq = _tq_side(tq_sde_dir)

    # 1) 收集「同名 type 的 TQ 名 -> 国服名」候选对，按 TQ 名聚合，判断单义
    cand = collections.defaultdict(set)
    for tid, tz in tq.items():
        sz = names.get(tid)
        if not sz or sz == tz:
            continue
        cand[tz].add(sz)

    # 2) 过滤：单义 + 非国服已有名 + 类别受限 + 长度门槛
    out = {}
    for tid, tz in tq.items():
        sz = names.get(tid)
        if not sz or sz == tz:
            continue
        if len(cand[tz]) != 1:
            continue
        if tz in name_set:
            continue
        if len(tz) < _MIN_KEY_LEN:
            continue
        cat = cat_of_group.get(gid.get(tid))
        if cat not in _ALLOWED_CATS:
            continue
        out[tz] = sz

    pairs = sorted(out.items(), key=lambda kv: -len(kv[0]))
    _CACHE[key] = pairs
    return pairs


def apply_rename(text, pairs):
    """把 text 里的 TQ 译名换成国服译名（长键优先，单次扫描不递归）。"""
    if not text or not pairs:
        return text
    s = text
    for tq_name, ser_name in pairs:
        if tq_name in s:
            s = s.replace(tq_name, ser_name)
    return s
