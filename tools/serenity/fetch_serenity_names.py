# pyfa-serenity | tools/serenity/fetch_serenity_names.py | Python 3.13 | 依赖: 标准库
"""重采晨曦 ESI 的 groups/categories/marketgroups 中英语言包（?language=zh 与 ?language=en）。

旧采集的 groups.json / categories.json 的 name 实测是英文；本脚本拉 language=zh 与 language=en
两份详情，落盘为 <base>_zh.json / <base>_en.json，供 stage_types.py 与 stage_struct.py 做名源。

用法（项目根目录执行）:
    python tools/serenity/fetch_serenity_names.py
"""
import concurrent.futures
import json
import os
import time
import urllib.error
import urllib.request

BASE = "https://ali-esi.evepc.163.com/latest"
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
OUT = os.path.join(ROOT, "serenity-raw", "esi")
UA = {"User-Agent": "pyfa-serenity-sde-collector/0.2", "Accept": "application/json"}


def get(path):
    req = urllib.request.Request(BASE + path, headers=UA)
    for attempt in range(5):
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            time.sleep(0.5 * (attempt + 1))
        except Exception:
            time.sleep(0.5 * (attempt + 1))
    return None


def fetch_names(ids, tmpl, tag, lang):
    out_path = os.path.join(OUT, "%s_%s.json" % (tag, lang))
    done = {}
    if os.path.exists(out_path):
        try:
            done = json.load(open(out_path, encoding="utf-8"))
        except Exception:
            done = {}
    todo = [i for i in ids if str(i) not in done]
    print(tag, lang, "todo", len(todo), flush=True)

    def one(i):
        return i, get(tmpl.format(i) + "?language=" + lang)

    with concurrent.futures.ThreadPoolExecutor(max_workers=12) as ex:
        for i, d in ex.map(one, todo):
            if d is not None:
                done[str(i)] = d
            if len(done) % 500 == 0:
                json.dump(done, open(out_path, "w", encoding="utf-8"), ensure_ascii=False)
    json.dump(done, open(out_path, "w", encoding="utf-8"), ensure_ascii=False)
    print(tag, lang, "done", len(done), flush=True)


def main():
    groups = json.load(open(os.path.join(OUT, "groups.json"), encoding="utf-8"))
    cats = json.load(open(os.path.join(OUT, "categories.json"), encoding="utf-8"))
    fetch_names(sorted(int(k) for k in groups), "/universe/groups/{}/", "groups", "zh")
    fetch_names(sorted(int(k) for k in groups), "/universe/groups/{}/", "groups", "en")
    fetch_names(sorted(int(k) for k in cats), "/universe/categories/{}/", "categories", "zh")
    fetch_names(sorted(int(k) for k in cats), "/universe/categories/{}/", "categories", "en")

    mkt_ids_path = os.path.join(OUT, "market_group_ids.json")
    if not os.path.exists(mkt_ids_path):
        ids = get("/markets/groups/")
        json.dump(ids, open(mkt_ids_path, "w", encoding="utf-8"))
    else:
        ids = json.load(open(mkt_ids_path, encoding="utf-8"))
    print("market groups", len(ids), flush=True)
    fetch_names(ids, "/markets/groups/{}/", "marketgroups", "zh")
    fetch_names(ids, "/markets/groups/{}/", "marketgroups", "en")
    print("ALL DONE", flush=True)


if __name__ == "__main__":
    main()
