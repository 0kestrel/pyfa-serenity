# pyfa-serenity | tools/serenity/serenity_common.py | Python 3.13 | 依赖: 标准库 + pyfa-src
"""共享层：JSON/JSONL 加载、G5 归一化、G3 列名自适应写入。T1/T2/T3 只增函数不改签名。"""
import io
import json
import os


# ---------------------------------------------------------------- 加载

def iter_jsonl(path, stats=None):
    """逐行解析 jsonl，产出 dict；空行/坏行跳过。

    stats 传 dict 时累计：lines=总行数, valid=有效行, bad=解析失败行。
    """
    with io.open(path, "r", encoding="utf-8-sig") as fh:
        for line in fh:
            if stats is not None:
                stats["lines"] = stats.get("lines", 0) + 1
            line = line.strip()
            if not line:
                continue
            try:
                obj = json.loads(line)
            except ValueError:
                if stats is not None:
                    stats["bad"] = stats.get("bad", 0) + 1
                continue
            if stats is not None:
                stats["valid"] = stats.get("valid", 0) + 1
            yield obj


def load_json(path, default=None):
    """读 JSON 文件（utf-8-sig）；文件不存在返回 default，解析错误直接抛。"""
    if not os.path.isfile(path):
        return default
    with io.open(path, "r", encoding="utf-8-sig") as fh:
        return json.load(fh)


# ---------------------------------------------------------------- G5 归一化

_TRUE = ("true", "1", "yes", "y", "t", "on")


def as_bool(v):
    """吃 True/False、1/0、"true"/"false"、None；无法识别一律 False。"""
    if isinstance(v, bool):
        return v
    if v is None:
        return False
    if isinstance(v, (int, float)):
        return v != 0
    return str(v).strip().lower() in _TRUE


def unmangle(k):
    """FSD key 去混淆：'_1000' / '1000' / 1000 -> 1000。"""
    if isinstance(k, int) and not isinstance(k, bool):
        return k
    return int(str(k).strip().lstrip("_"))


def num(v, default=0):
    """数值归一：整值返回 int，否则 float；空/非法返回 default。"""
    if v is None or v == "" or isinstance(v, bool):
        return default
    try:
        f = float(v)
    except (TypeError, ValueError):
        return default
    return int(f) if f.is_integer() else f


def norm_dict(pairs):
    """reqskills 归一 -> {int skillID: int level}。

    接受 {id: level}、[{"skillID":..,"level":..}]、[(id, level)] 三种形态；
    非法条目丢弃。
    """
    out = {}
    if not pairs:
        return out

    def _put(raw_k, raw_lv):
        if raw_k is None or raw_lv is None:
            return
        try:
            k = int(float(raw_k))
            lv = int(float(raw_lv))
        except (TypeError, ValueError):
            return
        out[k] = lv

    if isinstance(pairs, dict):
        for k, lv in pairs.items():
            _put(k, lv)
        return out

    for item in pairs:
        if isinstance(item, dict):
            # 兼容 skillID/skill_id/typeID 与 level/value 几种命名
            k = item.get("skillID", item.get("skill_id", item.get("typeID", item.get("type_id"))))
            lv = item.get("level", item.get("value"))
            _put(k, lv)
        elif isinstance(item, (list, tuple)) and len(item) >= 2:
            _put(item[0], item[1])
    return out


# ---------------------------------------------------------------- G3 列名自适应写入

def table_columns(conn, table):
    """PRAGMA table_info 取真实列名（表不存在返回 []）。"""
    rows = conn.execute('PRAGMA table_info("%s")' % table).fetchall()
    return [r[1] for r in rows]


def _sqlite_value(v):
    """sqlite3 只能绑定标量：bool->0/1，dict/list->JSON 文本（写 TEXT 列即 G5 的 json.dumps 路径）。"""
    if isinstance(v, bool):
        return int(v)
    if isinstance(v, (dict, list, tuple)):
        return json.dumps(v, ensure_ascii=False)
    return v


def insert_rows(conn, table, rows, columns=None):
    """按 G3 自适应列写入（INSERT OR REPLACE + executemany），返回本次提交行数。

    rows: dict 行（键大小写不敏感，表里不存在的列丢弃）或 tuple/list 行
          （按 columns 顺序对齐，缺省=表真实列顺序；columns 中不存在的列连同其值丢弃）。
    """
    real = table_columns(conn, table)
    if not real:
        raise ValueError("表不存在或无列: %s" % table)
    lower = {c.lower(): c for c in real}
    rows = list(rows)
    if not rows:
        return 0

    if isinstance(rows[0], dict):
        # 列并集按出现顺序固化；再映射回 ORM 真实列名
        order = []
        seen = set()
        for r in rows:
            for k in r:
                c = lower.get(str(k).lower())
                if c is not None and c not in seen:
                    seen.add(c)
                    order.append(c)
        if not order:
            raise ValueError("行内没有任何列命中表 %s 的真实列" % table)
        tuples = [
            tuple(_sqlite_value(rl.get(c.lower())) for c in order)
            for rl in ({str(k).lower(): v for k, v in r.items()} for r in rows)
        ]
        cols = order
    else:
        spec = columns if columns is not None else real
        picks = []
        for i, c in enumerate(spec):
            mapped = lower.get(str(c).lower())
            if mapped is not None:
                picks.append((i, mapped))
        if not picks:
            raise ValueError("columns 无任何列命中表 %s" % table)
        cols = [c for _, c in picks]
        tuples = []
        for r in rows:
            if len(r) > len(spec):
                raise ValueError("tuple 行长度 %d > columns 长度 %d" % (len(r), len(spec)))
            vals = list(r) + [None] * (len(spec) - len(r))
            tuples.append(tuple(_sqlite_value(vals[i]) for i, _ in picks))

    sql = 'INSERT OR REPLACE INTO "%s" (%s) VALUES (%s)' % (
        table,
        ", ".join('"%s"' % c for c in cols),
        ", ".join("?" for _ in cols),
    )
    conn.executemany(sql, tuples)
    conn.commit()
    return len(tuples)


def write_kv(conn, table, pairs):
    """KV 表 upsert（取表前两列作 key/value）；pairs 为 dict 或 [(k, v)]，返回写入条数。"""
    cols = table_columns(conn, table)
    if len(cols) < 2:
        raise ValueError("非 KV 表或列不足: %s" % table)
    if isinstance(pairs, dict):
        pairs = list(pairs.items())
    sql = 'INSERT OR REPLACE INTO "%s" ("%s", "%s") VALUES (?, ?)' % (table, cols[0], cols[1])
    conn.executemany(sql, [(k, None if v is None else str(v)) for k, v in pairs])
    conn.commit()
    return len(pairs)


# ---------------------------------------------------------------- 自测

def _selftest():
    assert as_bool(True) is True and as_bool(False) is False
    assert as_bool(1) is True and as_bool(0) is False
    assert as_bool("true") is True and as_bool("False") is False
    assert as_bool(None) is False and as_bool("") is False and as_bool("garbage") is False
    assert unmangle("_1000") == 1000 and unmangle(587) == 587 and unmangle("42") == 42
    assert norm_dict({"3330": 1}) == {3330: 1}
    assert norm_dict([{"skillID": 3330, "level": 1}]) == {3330: 1}
    assert norm_dict([(3330, "2")]) == {3330: 2}
    assert norm_dict(None) == {} and norm_dict([]) == {}
    assert num("12") == 12 and num("1.5") == 1.5 and num("x") == 0 and num(None, 0) == 0
    print("serenity_common selftest: OK")


if __name__ == "__main__":
    _selftest()
