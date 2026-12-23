# pyfa-serenity: 冻结态下让 eve.db 落在 pyfa.exe 同级目录，便于用户替换数据文件
import os
import sys

# 冻结态取 exe 所在目录，开发态取本文件所在目录
_here = os.path.dirname(os.path.abspath(sys.executable if getattr(sys, "frozen", False) else __file__))

if getattr(sys, "frozen", False):
    # config.py 里 gameDB 非空即生效，故显式指向 exe 同级的 eve.db（而非 _MEIPASS 内的只读副本）
    gameDB = os.path.join(_here, "eve.db")
else:
    gameDB = None  # 开发态置空，走 config.py 默认（pyfaPath/eve.db）

# pyfa-serenity: 交付版开箱中文。旧版 pyfa 的 saveddata 里可能存着 en_US，会把默认值吃掉，
# 故强制覆盖（命令行 --language 仍优先）。eos 的语言也随 config.py 里同一个值走。
forceLanguage = "zh_CN"
