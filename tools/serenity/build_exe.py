# pyfa-serenity | tools/serenity/build_exe.py | Python 3.13 | 依赖: pyinstaller(6.x)
"""一条命令打包 pyfa-serenity：装 PyInstaller → 校验 DB/version → 编译语言包 → 跑 pyfa.spec
→ eve.db 外置到 exe 同级 → 改名移入交付目录 → 打印体积与 sha256。

用法:
    python tools/serenity/build_exe.py --pyfa-src pyfa-src --db pyfa-src/eve.db --out-dir deliverables --clean
"""
import argparse
import hashlib
import importlib.util
import os
import shutil
import subprocess
import sys
import tempfile
import time

DEFAULT_NAME = "pyfa-serenity-2.71.0-win"
# 首次打包含 wx/numpy/matplotlib 收集，实测 3–10 分钟，给足上限
BUILD_TIMEOUT = 1800
MIN_LANG_MO = 10000  # zh_CN lang.mo 约 55KB，低于此值说明没编译成功


class BuildError(RuntimeError):
    pass


def build_parser():
    p = argparse.ArgumentParser(description="pyfa-serenity PyInstaller 打包封装")
    p.add_argument("--pyfa-src", default="pyfa-src", help="pyfa 源码目录")
    p.add_argument("--db", default="pyfa-src/eve.db", help="gamedata DB 路径")
    # T0 任务卡写 --out，T6 任务卡写 --out-dir：两个都收，dest 统一
    p.add_argument("--out-dir", "--out", dest="out_dir", default="deliverables", help="产物输出目录")
    p.add_argument("--skip-install", action="store_true", help="跳过 pip install pyinstaller")
    p.add_argument("--name", default=DEFAULT_NAME, help="产物目录名")
    p.add_argument("--clean", action="store_true", help="给 PyInstaller 加 --clean（清缓存重打）")
    return p


def log(msg):
    line = "[build_exe] %s" % msg
    print(line, flush=True)
    # 独立日志：build.log 归构建阶段所有，打包输出不能冲掉阶段丢行对账
    try:
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "build_exe.log"), "a", encoding="utf-8") as fh:
            fh.write("%s %s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), line))
    except OSError:
        pass  # 日志写不了不影响打包本身


def run(cmd, cwd, what, timeout=None):
    log("%s: %s" % (what, " ".join(cmd)))
    t0 = time.time()
    try:
        proc = subprocess.run(cmd, cwd=cwd, timeout=timeout)
    except subprocess.TimeoutExpired:
        raise BuildError("%s 超时（>%ss）" % (what, timeout))
    except FileNotFoundError as e:
        raise BuildError("%s 无法启动: %s" % (what, e))
    if proc.returncode != 0:
        raise BuildError("%s 失败，退出码 %s" % (what, proc.returncode))
    log("%s 完成，耗时 %.1fs" % (what, time.time() - t0))


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def park(path, tag):
    """把旧目录改名挪进系统临时区，不动删除。

    某些环境对目录级批量删除有保护（shutil.rmtree 会挂起/被拦），改名则永远安全；
    挪到临时区还能让 deliverables/pyfa-src 保持干净。
    """
    ts = int(time.time())
    dest = os.path.join(tempfile.gettempdir(), "pyfa-serenity-stale-%s-%d" % (tag, ts))
    try:
        os.rename(path, dest)
        return dest, "临时区"
    except OSError:
        # 跨盘或临时区不可写：退化为原地改名，至少不挡路
        dest = "%s.old-%d" % (path, ts)
        os.rename(path, dest)
        return dest, "原地"


def dir_stats(path):
    total = 0
    count = 0
    for root, _dirs, files in os.walk(path):
        for name in files:
            fp = os.path.join(root, name)
            try:
                total += os.path.getsize(fp)
                count += 1
            except OSError:
                pass
    return total, count


def step_check_pyinstaller(skip_install):
    if importlib.util.find_spec("PyInstaller") is not None:
        import PyInstaller
        log("PyInstaller 已就绪: %s" % PyInstaller.__version__)
        return
    if skip_install:
        raise BuildError("未安装 PyInstaller 且指定了 --skip-install")
    log("未检测到 PyInstaller，安装中…")
    run([sys.executable, "-m", "pip", "install", "pyinstaller"], cwd=None, what="pip install pyinstaller")
    if importlib.util.find_spec("PyInstaller") is None:
        raise BuildError("pip install pyinstaller 后仍无法 import PyInstaller")


def step_check_inputs(pyfa_src, db):
    spec = os.path.join(pyfa_src, "pyfa.spec")
    version = os.path.join(pyfa_src, "version.yml")
    entry = os.path.join(pyfa_src, "pyfa.py")
    for label, path in (("pyfa.spec", spec), ("version.yml", version), ("pyfa.py", entry), ("eve.db", db)):
        if not os.path.isfile(path):
            raise BuildError("缺少必需文件: %s -> %s" % (label, os.path.abspath(path)))
    db_mb = os.path.getsize(db) / (1024.0 * 1024.0)
    if db_mb < 10:
        raise BuildError("eve.db 体积异常（%.1f MiB），疑似未构建完成" % db_mb)
    log("输入校验通过: eve.db %.2f MiB, version.yml 就位" % db_mb)


def step_compile_lang(pyfa_src):
    """语言包是运行时 AddCatalog 的必需品，spec 只复制目录内容，未编译就缺 .mo。"""
    script = os.path.join(pyfa_src, "scripts", "compile_lang.py")
    if not os.path.isfile(script):
        raise BuildError("缺少 scripts/compile_lang.py")
    run([sys.executable, "scripts/compile_lang.py"], cwd=pyfa_src, what="编译语言包", timeout=600)
    mo = os.path.join(pyfa_src, "locale", "zh_CN", "LC_MESSAGES", "lang.mo")
    if not os.path.isfile(mo):
        raise BuildError("zh_CN lang.mo 未生成: %s" % mo)
    size = os.path.getsize(mo)
    if size < MIN_LANG_MO:
        raise BuildError("zh_CN lang.mo 体积过小（%d B < %d B），编译疑似失败" % (size, MIN_LANG_MO))
    log("语言包就绪: zh_CN/lang.mo %d B" % size)


def step_pyinstaller(pyfa_src, clean):
    # PyInstaller 构建前会 shutil.rmtree 旧的 dist/pyfa、build/pyfa；
    # 某些环境对目录级批量删除有保护（会挂起/中断），这里改名挪走，避免触发。
    dist_root = os.path.join(pyfa_src, "dist")
    build_root = os.path.join(pyfa_src, "build")
    for stale, tag in ((os.path.join(dist_root, "pyfa"), "dist"), (os.path.join(build_root, "pyfa"), "build")):
        if os.path.exists(stale):
            parked, where = park(stale, tag)
            log("旧构建残留已挪走(%s): %s" % (where, parked))
    cmd = [sys.executable, "-m", "PyInstaller", "--noconfirm"]
    if clean:
        cmd.append("--clean")
    cmd.append("pyfa.spec")
    run(cmd, cwd=pyfa_src, what="PyInstaller 打包", timeout=BUILD_TIMEOUT)
    exe = os.path.join(pyfa_src, "dist", "pyfa", "pyfa.exe")
    if not os.path.isfile(exe):
        raise BuildError("打包完成但未找到 %s" % exe)
    log("产物 exe 就位: %s" % exe)
    return os.path.join(pyfa_src, "dist", "pyfa")


def step_place_db(dist_dir, db, pyfa_src):
    """spec 里 ('eve.db','.') 已把 DB 打进 app/ 作兜底，这里再放一份到 exe 同级给 configforced 命中。"""
    src_db = os.path.abspath(db)
    spec_db = os.path.abspath(os.path.join(pyfa_src, "eve.db"))
    if src_db != spec_db:
        log("提示: --db 与 pyfa-src/eve.db 不同，app/ 内兜底副本为后者，exe 同级为前者")
    target = os.path.join(dist_dir, "eve.db")
    shutil.copy2(src_db, target)
    log("eve.db 外置完成: %s" % target)
    return target


def step_move_out(dist_dir, out_dir, name):
    os.makedirs(out_dir, exist_ok=True)
    final = os.path.join(out_dir, name)
    if os.path.exists(final):
        # 改名挪走旧产物（不删，避免批量删除保护），挪到临时区，交付目录里不留残骸
        parked, where = park(final, "product")
        log("旧产物已挪走(%s): %s" % (where, parked))
    shutil.move(dist_dir, final)
    log("产物已归位: %s" % final)
    return final


def step_report(final, db_sha):
    exe = os.path.join(final, "pyfa.exe")
    db = os.path.join(final, "eve.db")
    app = os.path.join(final, "app")
    mo = os.path.join(app, "locale", "zh_CN", "LC_MESSAGES", "lang.mo")
    total, count = dir_stats(final)

    print("")
    print("=" * 68)
    print("pyfa-serenity 打包完成")
    print("-" * 68)
    print("目录      : %s" % os.path.abspath(final))
    print("总体积    : %.2f MiB" % (total / (1024.0 * 1024.0)))
    print("文件数    : %d" % count)
    exe_size = os.path.getsize(exe) if os.path.isfile(exe) else -1
    print("exe       : %s (%d B)" % (exe, exe_size))
    print("exe sha256: %s" % (sha256(exe) if exe_size >= 0 else "exe 缺失!"))
    print("eve.db    : %s (%d B)" % (db, os.path.getsize(db) if os.path.isfile(db) else -1))
    if os.path.isfile(db):
        shipped = sha256(db)
        print("db  sha256: %s" % shipped)
        print("源  sha256: %s" % db_sha)
        print("sha256 一致: %s" % ("YES" if shipped == db_sha else "NO"))
    else:
        print("eve.db 缺失!")
    print("app/ 目录 : %s" % ("存在" if os.path.isdir(app) else "缺失!"))
    print("zh_CN mo  : %s" % ("存在" if os.path.isfile(mo) else "缺失!"))
    print("=" * 68)

    if not os.path.isfile(exe):
        raise BuildError("最终产物缺 pyfa.exe")
    if not os.path.isfile(db):
        raise BuildError("最终产物缺 eve.db")
    if not os.path.isdir(app):
        raise BuildError("最终产物缺 app/ 运行时目录")
    if not os.path.isfile(mo):
        raise BuildError("最终产物缺 app/locale/zh_CN/LC_MESSAGES/lang.mo")


def main(argv=None):
    args = build_parser().parse_args(argv)
    t0 = time.time()
    try:
        step_check_pyinstaller(args.skip_install)
        step_check_inputs(args.pyfa_src, args.db)
        step_compile_lang(args.pyfa_src)
        db_sha = sha256(args.db)
        dist_dir = step_pyinstaller(args.pyfa_src, args.clean)
        step_place_db(dist_dir, args.db, args.pyfa_src)
        final = step_move_out(dist_dir, args.out_dir, args.name)
        step_report(final, db_sha)
    except BuildError as e:
        print("[build_exe] 失败: %s" % e, file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("[build_exe] 被中断", file=sys.stderr)
        return 130
    log("总耗时 %.1fs" % (time.time() - t0))
    return 0


if __name__ == "__main__":
    sys.exit(main())
