# pyfa-serenity | tools/serenity/build_serenity_db.py | Python 3.13 | 依赖: 标准库 + pyfa-src
"""晨曦 gamedata 构建主入口。

阶段约定（T1/T2/T3 往 STAGES 注册表填函数，不改已有签名）：
    def stage_<name>(conn, ctx) -> int   # conn: sqlite3.Connection，ctx: argparse.Namespace，返回写入行数
`init` 阶段特殊：在打开 sqlite3 连接之前跑（ORM 建表），接收 conn=None。
"""
import argparse
import glob
import importlib.util
import os
import sqlite3
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from serenity_common import (  # noqa: E402
    as_bool, insert_rows, iter_jsonl, load_json, norm_dict, num, table_columns, unmangle, write_kv,
)

HERE = os.path.dirname(os.path.abspath(__file__))
LOG_PATH = os.path.join(HERE, "build.log")

CLIENT_BUILD = "3866423"
SCHEMA_VERSION = "4"

# G4 内建流水线顺序：参考结构表先落，再主表，最后 dogma/traits/兜底/metadata
STAGE_ORDER = [
    "init",
    "dgmunits",
    "invmetagroups",
    "invmarketgroups",
    "invcategories",
    "invgroups",
    "invtypes",
    "dgmattribs",
    "dgmtypeattribs",
    "dgmeffects",
    "dgmtypeeffects",
    "invtraits",
    "alphaclones",
    "implantsets",
    "muta",
    "metadata",
]


def append_log(line):
    """追加一行到 tools/serenity/build.log；T1/T2/T3 记丢行计数也走这里。"""
    stamp = time.strftime("%Y-%m-%d %H:%M:%S")
    with open(LOG_PATH, "a", encoding="utf-8") as fh:
        fh.write("[%s] %s\n" % (stamp, line))


# ---------------------------------------------------------------- G2 建表

_INIT_DONE = {}  # abs_out_db -> True；eos.db 模块只初始化一次（模块级 import 幂等）


def init_tables(pyfa_src, out_db):
    """按 G2 用 pyfa ORM 建全表（幂等）。返回本次建出的表数（以 sqlite_master 计）。"""
    abs_out = os.path.abspath(out_db)
    if _INIT_DONE.get(abs_out):
        return _count_tables(abs_out)

    pyfa_src = os.path.abspath(pyfa_src)
    if not os.path.isdir(os.path.join(pyfa_src, "eos")):
        raise SystemExit("pyfa-src 无效（缺 eos/ 目录）: %s" % pyfa_src)
    if pyfa_src not in sys.path:
        sys.path.insert(0, pyfa_src)

    parent = os.path.dirname(abs_out)
    if parent and not os.path.isdir(parent):
        os.makedirs(parent, exist_ok=True)

    import eos.config
    eos.config.gamedata_connectionstring = "sqlite:///" + abs_out
    import eos.db

    meta = getattr(eos.db, "gamedata_meta", None)
    engine = getattr(eos.db, "gamedata_engine", None)

    if meta is None or engine is None:
        # 回退路径：版本差异导致属性名不在
        from eos.db.gamedata import tables  # type: ignore
        meta = tables.metadata
        from sqlalchemy import create_engine
        engine = create_engine("sqlite:///" + abs_out)

    # 同一进程内目标库变了：eos.db 模块只会按首次 config 建 engine，这里显式换绑
    target_url = "sqlite:///" + abs_out
    if str(engine.url) != target_url:
        from sqlalchemy import create_engine
        try:
            engine.dispose()
        except Exception:
            pass
        engine = create_engine(target_url)
        eos.db.gamedata_engine = engine

    meta.create_all(engine)
    engine.dispose()
    _INIT_DONE[abs_out] = True
    return _count_tables(abs_out)


def _count_tables(db_path):
    conn = sqlite3.connect(db_path)
    try:
        return conn.execute(
            "SELECT count(*) FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
        ).fetchone()[0]
    finally:
        conn.close()


# ---------------------------------------------------------------- stages

def stage_init(conn, ctx):
    return init_tables(ctx.pyfa_src, ctx.out)


def stage_metadata(conn, ctx):
    pairs = {
        "client_build": CLIENT_BUILD,
        "dump_time": str(int(time.time())),
        "schema_version": SCHEMA_VERSION,
    }
    return write_kv(conn, "metadata", pairs)


def _placeholder(name):
    def _unimplemented(conn, ctx):
        msg = "stage '%s' 未实现：请在 tools/serenity/stage_*.py 里定义 stage_%s(conn, ctx)" % (name, name)
        print("[未实现] " + msg)
        raise NotImplementedError(msg)
    _unimplemented.__name__ = "stage_" + name
    return _unimplemented


STAGES = {
    "init": stage_init,
    "metadata": stage_metadata,
    "invcategories": _placeholder("invcategories"),
    "invgroups": _placeholder("invgroups"),
    "invtypes": _placeholder("invtypes"),
    "dgmunits": _placeholder("dgmunits"),
    "invmetagroups": _placeholder("invmetagroups"),
    "invmarketgroups": _placeholder("invmarketgroups"),
    "dgmattribs": _placeholder("dgmattribs"),
    "dgmtypeattribs": _placeholder("dgmtypeattribs"),
    "dgmeffects": _placeholder("dgmeffects"),
    "dgmtypeeffects": _placeholder("dgmtypeeffects"),
    "invtraits": _placeholder("invtraits"),
    "alphaclones": _placeholder("alphaclones"),
    "implantsets": _placeholder("implantsets"),
    "muta": _placeholder("muta"),
}

# T1/T2/T3 各自在同目录写 stage_*.py（stage_types.py / stage_dogma.py / stage_struct.py），
# 避免三方抢同一个 build_serenity_db.py；这里启动时扫描并用 stage_<name> 覆盖内置占位。
STAGE_MODULE_GLOB = "stage_*.py"


def load_stage_modules(stages_dir=HERE):
    """importlib 逐个加载 stage_*.py，把其中 stage_<name> 覆盖进 STAGES。返回 {stage: 文件名}。"""
    loaded = {}
    for path in sorted(glob.glob(os.path.join(stages_dir, STAGE_MODULE_GLOB))):
        modname = os.path.splitext(os.path.basename(path))[0]
        try:
            spec = importlib.util.spec_from_file_location(modname, path)
            mod = importlib.util.module_from_spec(spec)
            sys.modules[modname] = mod
            spec.loader.exec_module(mod)
        except Exception as exc:  # 单模块坏了不能拖死整个构建
            print("警告: 加载 %s 失败: %s" % (os.path.basename(path), exc), file=sys.stderr)
            continue
        for name in STAGE_ORDER:
            fn = getattr(mod, "stage_" + name, None)
            if callable(fn):
                STAGES[name] = fn
                loaded[name] = os.path.basename(path)
    return loaded


# ---------------------------------------------------------------- CLI

def parse_stages(raw):
    if not raw:
        return list(STAGE_ORDER)
    names = [s.strip() for s in raw.split(",") if s.strip()]
    unknown = [s for s in names if s not in STAGES]
    if unknown:
        raise SystemExit("未知 stage: %s（可用: %s）" % (", ".join(unknown), ", ".join(STAGE_ORDER)))
    # 用户给的子集按 G4 流水线顺序重排：表之间有引用闭合依赖，乱序会把空集合当有效集合去闭合
    return sorted(set(names), key=STAGE_ORDER.index)


def summarize(conn, ctx):
    """打印并记录每表行数汇总。"""
    tables = [r[0] for r in conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
    ).fetchall()]
    counts = {}
    for t in tables:
        counts[t] = conn.execute('SELECT count(*) FROM "%s"' % t).fetchone()[0]
    print("\n=== 表行数汇总 ===")
    width = max([len(t) for t in tables] + [10])
    for t in tables:
        print("  %-*s %d" % (width, t, counts[t]))
    print("  共 %d 张表" % len(tables))
    append_log("counts " + " ".join("%s=%d" % (t, counts[t]) for t in tables))
    return counts


def build_parser():
    p = argparse.ArgumentParser(
        description="pyfa-serenity gamedata 构建（ORM 建表 + 分阶段写入 + metadata）"
    )
    p.add_argument("--esi-dir", required=True, help="ESI 原始数据目录，如 serenity-raw/esi")
    p.add_argument("--ola-dir", required=True, help="OLA 出谷 jsonl 目录，如 serenity-raw/ola/jsonl")
    p.add_argument("--tq-dir", required=True, help="TQ 结构表目录，如 tq-struct")
    p.add_argument("--tq-sde-dir", default="", help="欧服 TQ SDE 目录（types.jsonl/typeDogma.jsonl 等），缺省= tq-dir 的兄弟目录 tq-sde")
    p.add_argument("--wiki-dir", default="", help="国服官方 wiki 原始数据目录（hull_bonus.json），缺省= esi-dir 的兄弟目录 wiki")
    p.add_argument("--out", required=True, help="输出 DB，如 pyfa-src/eve.db")
    p.add_argument("--pyfa-src", required=True, help="pyfa 源码目录（ORM 来源）")
    p.add_argument("--stages", default="", help="逗号分隔的阶段名，默认全部按 G4 顺序")
    p.add_argument("--verbose", action="store_true", help="打印阶段明细")
    return p


def main(argv=None):
    args = build_parser().parse_args(argv)
    args.out = os.path.abspath(args.out)
    args.pyfa_src = os.path.abspath(args.pyfa_src)
    args.esi_dir = os.path.abspath(args.esi_dir)
    args.ola_dir = os.path.abspath(args.ola_dir)
    args.tq_dir = os.path.abspath(args.tq_dir)
    args.tq_sde_dir = os.path.abspath(args.tq_sde_dir) if args.tq_sde_dir else ""
    args.wiki_dir = os.path.abspath(args.wiki_dir) if args.wiki_dir else ""
    stages = parse_stages(args.stages)
    loaded = load_stage_modules()

    if not os.path.isdir(args.pyfa_src):
        print("错误: --pyfa-src 目录不存在: %s" % args.pyfa_src, file=sys.stderr)
        return 2

    t0 = time.time()
    append_log("run start out=%s stages=%s" % (args.out, ",".join(stages)))
    if args.verbose:
        print("stages: %s" % ",".join(stages))
        print("out   : %s" % args.out)
        if loaded:
            print("stage 模块: %s" % ", ".join("%s<-%s" % kv for kv in sorted(loaded.items())))

    written = {}
    for name in stages:
        fn = STAGES[name]
        st = time.time()
        if name == "init":
            n = fn(None, args)
        else:
            if not os.path.isfile(args.out):
                print("错误: DB 不存在，请先跑 init 阶段: %s" % args.out, file=sys.stderr)
                return 2
            conn = sqlite3.connect(args.out)
            try:
                n = fn(conn, args)
            finally:
                conn.close()
        written[name] = n
        dt = time.time() - st
        if args.verbose:
            print("stage %-16s rows=%-8s %.2fs" % (name, n, dt))
        append_log("stage=%s rows=%s elapsed=%.2fs" % (name, n, dt))

    if os.path.isfile(args.out):
        conn = sqlite3.connect(args.out)
        try:
            summarize(conn, args)
        finally:
            conn.close()

    total = time.time() - t0
    print("\n完成: %d 个 stage, 耗时 %.2fs, 日志 %s" % (len(stages), total, LOG_PATH))
    append_log("run done elapsed=%.2fs" % total)
    # 固化本次构建日志：validate_db 默认读它，避免打包等后续步骤覆盖 build.log
    try:
        import shutil
        shutil.copyfile(LOG_PATH, os.path.join(HERE, "build-stage.log"))
    except OSError as exc:
        print("警告: 未能写 build-stage.log: %s" % exc, file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
