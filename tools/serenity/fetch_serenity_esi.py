# pyfa-serenity | tools/serenity/fetch_serenity_esi.py | Python 3.13 | 依赖: 标准库
"""重采晨曦 ESI 全量快照（types/groups/categories/attributes/effects/marketgroups 的中英双语）。

用法（项目根目录执行）:
    python tools/serenity/fetch_serenity_esi.py [--out serenity-raw/esi] [--workers 20]

落盘格式与原快照逐字节一致：
  - types.jsonl / types_en.jsonl   一行一个完整对象，按 type_id 升序
  - groups.json / groups_zh.json / groups_en.json / categories*.json / attributes.json / effects.json / marketgroups_*.json
  - *_ids.json  各列表端点返回的 id 数组（采集期翻页对账用）
"""
import argparse
import concurrent.futures
import json
import os
import sys
import time
import urllib.error
import urllib.request

BASE = "https://ali-esi.evepc.163.com/latest"
UA = {"User-Agent": "pyfa-serenity-sde-collector/0.5", "Accept": "application/json"}
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def get(path, retries=5):
    req = urllib.request.Request(BASE + path, headers=UA)
    for a in range(retries):
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            if e.code == 420:  # ESI error limit：等 reset 头里的秒数
                reset = e.headers.get("X-Esi-Error-Limit-Reset") or "5"
                time.sleep(min(int(reset) + 1, 30))
                continue
            if e.code == 404:
                return None
            time.sleep(0.4 * (a + 1))
        except Exception:
            time.sleep(0.4 * (a + 1))
    return None


def fetch_paged(path, limit=1000):
    """翻页取列表。types/groups 按页返回；attributes/effects/categories 忽略 page 参数
    每页都返回全量 —— 用「本页 == 上一页」早停，避免死循环。"""
    out = []
    page = 1
    prev = None
    while True:
        sep = "&" if "?" in path else "?"
        d = get("%s%spage=%d" % (path, sep, page))
        if not d or d == prev:
            break
        prev = d
        out.extend(d)
        if len(d) < limit:
            break
        page += 1
    return out


def write_json(path, obj):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(obj, fh, ensure_ascii=False)
    os.replace(tmp, path)


def fetch_detail_map(ids, tmpl, suffix, workers, label):
    """按 id 逐个取详情，落成 {str(id): obj}；断点续采（已有 key 跳过）。"""
    def one(i):
        return i, get(tmpl.format(i) + suffix)

    out = {}
    done = 0
    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as ex:
        for i, d in ex.map(one, ids):
            if d is not None:
                out[str(i)] = d
            done += 1
            if done % 500 == 0:
                sys.stderr.write("  %s %d/%d\n" % (label, done, len(ids)))
                sys.stderr.flush()
    return out


def fetch_types(ids, workers, out_dir):
    """逐 id 取中/英详情 → types.jsonl / types_en.jsonl（按 type_id 升序）。"""
    def one(i):
        return i, get("/universe/types/%d/?language=zh" % i), get("/universe/types/%d/?language=en" % i)

    zh = {}
    en = {}
    done = 0
    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as ex:
        for i, z, e in ex.map(one, ids):
            if z is not None:
                zh[i] = z
            if e is not None:
                en[i] = e
            done += 1
            if done % 1000 == 0:
                sys.stderr.write("  types %d/%d (zh=%d en=%d)\n" % (done, len(ids), len(zh), len(en)))
                sys.stderr.flush()
    with open(os.path.join(out_dir, "types.jsonl"), "w", encoding="utf-8") as fh:
        for i in sorted(zh):
            fh.write(json.dumps(zh[i], ensure_ascii=False) + "\n")
    with open(os.path.join(out_dir, "types_en.jsonl"), "w", encoding="utf-8") as fh:
        for i in sorted(en):
            fh.write(json.dumps(en[i], ensure_ascii=False) + "\n")
    return len(zh), len(en)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=os.path.join(ROOT, "serenity-raw", "esi"))
    ap.add_argument("--workers", type=int, default=20)
    args = ap.parse_args()
    out = os.path.abspath(args.out)
    os.makedirs(out, exist_ok=True)

    t0 = time.time()
    print("[1/6] type ids ...", flush=True)
    type_ids = sorted(set(fetch_paged("/universe/types/")))
    write_json(os.path.join(out, "type_ids.json"), type_ids)
    print("  types:", len(type_ids), flush=True)

    print("[2/6] group / category / attribute / effect / market group lists ...", flush=True)
    group_ids = sorted(set(fetch_paged("/universe/groups/")))
    # 以下三个端点忽略 page 参数、单次返回全量（实测 2026-12-22）：直接取
    cat_ids = sorted(set(get("/universe/categories/") or []))
    attr_ids = sorted(set(get("/dogma/attributes/") or []))
    eff_ids = sorted(set(get("/dogma/effects/") or []))
    mkt_ids = sorted(set(get("/markets/groups/") or []))
    for name, arr in (("group_ids", group_ids), ("category_ids", cat_ids),
                      ("attribute_ids", attr_ids), ("effect_ids", eff_ids),
                      ("market_group_ids", mkt_ids)):
        write_json(os.path.join(out, name + ".json"), arr)
    print("  groups=%d cats=%d attrs=%d effects=%d market=%d" % (
        len(group_ids), len(cat_ids), len(attr_ids), len(eff_ids), len(mkt_ids)), flush=True)

    print("[3/6] groups/categories detail (en + zh) ...", flush=True)
    for tag, tmpl, ids, name in (("groups", "/universe/groups/{}", group_ids, "groups"),
                                 ("categories", "/universe/categories/{}", cat_ids, "categories")):
        en = fetch_detail_map(ids, tmpl, "/", args.workers, tag + " en")
        zh = fetch_detail_map(ids, tmpl, "/?language=zh", args.workers, tag + " zh")
        write_json(os.path.join(out, name + ".json"), en)
        write_json(os.path.join(out, name + "_en.json"), en)
        write_json(os.path.join(out, name + "_zh.json"), zh)
        print("  %s en=%d zh=%d" % (tag, len(en), len(zh)), flush=True)

    print("[4/6] attributes / effects detail ...", flush=True)
    attrs = fetch_detail_map(attr_ids, "/dogma/attributes/{}", "/", args.workers, "attrs")
    effs = fetch_detail_map(eff_ids, "/dogma/effects/{}", "/", args.workers, "effects")
    write_json(os.path.join(out, "attributes.json"), attrs)
    write_json(os.path.join(out, "effects.json"), effs)
    print("  attrs=%d effects=%d" % (len(attrs), len(effs)), flush=True)

    print("[5/6] market groups detail (en + zh) ...", flush=True)
    mz = fetch_detail_map(mkt_ids, "/markets/groups/{}", "/?language=zh", args.workers, "mkt zh")
    me = fetch_detail_map(mkt_ids, "/markets/groups/{}", "/?language=en", args.workers, "mkt en")
    write_json(os.path.join(out, "marketgroups_zh.json"), mz)
    write_json(os.path.join(out, "marketgroups_en.json"), me)
    print("  marketgroups zh=%d en=%d" % (len(mz), len(me)), flush=True)

    print("[6/6] types detail (zh + en) ...", flush=True)
    nz, ne = fetch_types(type_ids, args.workers, out)
    print("  types zh=%d en=%d" % (nz, ne), flush=True)
    print("DONE %.1fs -> %s" % (time.time() - t0, out), flush=True)


if __name__ == "__main__":
    main()
