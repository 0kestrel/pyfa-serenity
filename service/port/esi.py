# =============================================================================
# Copyright (C) 2014 Ryan Holmes
#
# This file is part of pyfa.
#
# pyfa is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
#
# pyfa is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU General Public License for more details.
#
# You should have received a copy of the GNU General Public License
# along with pyfa.  If not, see <http://www.gnu.org/licenses/>.
# =============================================================================


import json
from collections import defaultdict

from logbook import Logger

from eos.const import FittingModuleState, FittingSlot
from eos.saveddata.cargo import Cargo
from eos.saveddata.citadel import Citadel
from eos.saveddata.drone import Drone
from eos.saveddata.fighter import Fighter
from eos.saveddata.fit import Fit
from eos.saveddata.module import Module
from eos.saveddata.ship import Ship
from gui.fitCommands.helpers import activeStateLimit
from service.fit import Fit as svcFit
from service.market import Market


class ESIExportException(Exception):
    pass


pyfalog = Logger(__name__)

INV_FLAGS = {
    FittingSlot.LOW: 11,
    FittingSlot.MED: 19,
    FittingSlot.HIGH: 27,
    FittingSlot.RIG: 92,
    FittingSlot.SUBSYSTEM: 125,
    FittingSlot.SERVICE: 164
}

INV_FLAG_CARGOBAY = 5
INV_FLAG_DRONEBAY = 87
INV_FLAG_FIGHTER = 158

# ---------------------------------------------------------------------------
# flag 的线上表示：整数 ↔ 字符串
#
# ESI 的 fittings 端点（GET 与 POST 都是）把 flag 定义成 **string enum**，两服官方
# spec 一致，43 项取值完全相同（实测 2026-12-16）：
#   Cargo DroneBay FighterBay HiSlot0..7 Invalid LoSlot0..7 MedSlot0..7
#   RigSlot0..2 ServiceSlot0..7 SubSystemSlot0..3
#
# pyfa 一直发整数（INV_FLAGS 那套 11/19/27/92/125/164 与 5/87/158），上游 master
# 至今没改。欧服服务端对整数宽容，**国服不宽容**：
#   POST {"flag": 27}        → 500 {"error":"Internal error"}
#   POST {"flag": "HiSlot0"} → 201 {"fitting_id": ...}
# 改用 json= 还是 data= 都一样，唯一变量是 flag 类型（实测已排除 Content-Type）。
# 同样地，任何不在 enum 里的 flag（HiSlot8 / LoSlot8 / SubSystemSlot4）也是 500。
#
# 所以导出统一发字符串，导入时两种都收 —— 国服 GET 返回的全是字符串，而旧缓存 /
# 欧服返回的可能是整数，两种都要能解析。
# ---------------------------------------------------------------------------

#: 子系统槽基址：subSystemSlot 属性（1366）取值 125..129，对应 SubSystemSlot0..4。
#: enum 里只有 SubSystemSlot0..3；129 只被 16 个 "OLD …" 老子系统占用（实测），
#: 导出时夹到 3，否则服务端 500。
SUBSYSTEM_FLAG_BASE = 125
SUBSYSTEM_FLAG_MAX = 128

#: 整数值 → ESI flag 字符串。数值取自 EVE 的 invFlags（与 INV_FLAGS 同一套编号）。
#: 槽位数按 enum 实测上限：Hi/Lo/Med 各 8 个、Rig 3 个、Service 8 个、子系统 4 个。
FLAG_ID_TO_NAME = {
    5: 'Cargo',
    87: 'DroneBay',
    158: 'FighterBay',
}
for _slot, _prefix, _count in ((FittingSlot.LOW, 'LoSlot', 8), (FittingSlot.MED, 'MedSlot', 8),
                               (FittingSlot.HIGH, 'HiSlot', 8), (FittingSlot.RIG, 'RigSlot', 3),
                               (FittingSlot.SERVICE, 'ServiceSlot', 8)):
    for _i in range(_count):
        FLAG_ID_TO_NAME[INV_FLAGS[_slot] + _i] = '%s%d' % (_prefix, _i)
del _slot, _prefix, _count, _i
for _i in range(SUBSYSTEM_FLAG_MAX - SUBSYSTEM_FLAG_BASE + 1):
    FLAG_ID_TO_NAME[SUBSYSTEM_FLAG_BASE + _i] = 'SubSystemSlot%d' % _i
del _i

#: ESI flag 字符串 → 整数值（FLAG_ID_TO_NAME 的逆映射）。
FLAG_NAME_TO_ID = {v: k for k, v in FLAG_ID_TO_NAME.items()}

#: 全部合法 flag 字符串（两服 spec 的 enum 并集）。
VALID_FLAG_NAMES = frozenset(FLAG_NAME_TO_ID) | {'Invalid'}


def flagToName(flag):
    """把 pyfa 内部的整数 flag 转成 ESI 线上用的字符串。

    :param flag: 整数 flag（INV_FLAGS 那一套），或已经是字符串的 flag
    :return: ESI flag 字符串；无法识别时返回 None
    """
    if isinstance(flag, str):
        return flag if flag in VALID_FLAG_NAMES else None
    try:
        return FLAG_ID_TO_NAME.get(int(flag))
    except (TypeError, ValueError):
        return None


def flagToId(flag):
    """把 ESI 线上的 flag（字符串或整数）归一成 pyfa 内部用的整数。

    :param flag: ESI 返回的 flag，可能是 'HiSlot0' / 'Cargo' / 27 / 5
    :return: 整数 flag；无法识别时返回 None
    """
    if isinstance(flag, str):
        return FLAG_NAME_TO_ID.get(flag)
    try:
        value = int(flag)
    except (TypeError, ValueError):
        return None
    return value if value in FLAG_ID_TO_NAME else None


def subsystemFlagName(slotAttr):
    """由 subSystemSlot 属性值（1366）得到 ESI flag 字符串。

    属性值域实测为 125..129，映射到 SubSystemSlot0..4。129 落在 enum 之外
    （只有 "OLD …" 老子系统用），服务端会 500，所以夹到 SubSystemSlot3。
    """
    try:
        index = int(slotAttr) - SUBSYSTEM_FLAG_BASE
    except (TypeError, ValueError):
        index = 0
    index = max(0, min(index, SUBSYSTEM_FLAG_MAX - SUBSYSTEM_FLAG_BASE))
    return 'SubSystemSlot%d' % index


def subsystemFlagId(slotAttr):
    """由 subSystemSlot 属性值得到 pyfa 内部用的整数 flag。"""
    try:
        index = int(slotAttr) - SUBSYSTEM_FLAG_BASE
    except (TypeError, ValueError):
        index = 0
    index = max(0, min(index, SUBSYSTEM_FLAG_MAX - SUBSYSTEM_FLAG_BASE))
    return SUBSYSTEM_FLAG_BASE + index


def exportESI(ofit, exportCharges, exportImplants, exportBoosters, callback):
    # A few notes:
    # max fit name length is 50 characters
    # Most keys are created simply because they are required, but bogus data is okay

    nested_dict = lambda: defaultdict(nested_dict)
    fit = nested_dict()
    sFit = svcFit.getInstance()

    # max length is 50 characters
    name = ofit.name[:47] + '...' if len(ofit.name) > 50 else ofit.name
    fit['name'] = name
    fit['ship_type_id'] = ofit.ship.item.ID

    # 2017/03/29 NOTE: "<" or "&lt;" is Ignored
    # fit['description'] = "<pyfa:%d />" % ofit.ID
    fit['description'] = "" if ofit.notes is None else ofit.notes[:397] + '...' if len(ofit.notes) > 400 else ofit.notes
    fit['items'] = []

    slotNum = {}
    charges = {}
    for module in ofit.modules:
        if module.isEmpty:
            continue

        item = nested_dict()
        slot = module.slot

        if slot == FittingSlot.SUBSYSTEM:
            # Order of subsystem matters based on this attr. See GH issue #130
            item['flag'] = subsystemFlagName(module.getModifiedItemAttr("subSystemSlot"))
        else:
            if slot not in slotNum:
                slotNum[slot] = INV_FLAGS[slot]

            flagName = flagToName(slotNum[slot])
            if flagName is None:
                # 槽位超出 ESI enum（Hi/Lo/Med 只有 0..7、Rig 只有 0..2）。
                # 服务端对 enum 外的 flag 一律 500，丢弃这一条比整单炸掉好。
                pyfalog.warning("Skipping module in slot {} (flag {} out of ESI range): {}".format(
                    slot, slotNum[slot], module.item.name))
                slotNum[slot] += 1
                continue
            item['flag'] = flagName
            slotNum[slot] += 1

        item['quantity'] = 1
        item['type_id'] = module.item.ID
        fit['items'].append(item)

        if module.charge and exportCharges:
            if module.chargeID not in charges:
                charges[module.chargeID] = 0
            # `or 1` because some charges (ie scripts) are without qty
            charges[module.chargeID] += module.numCharges or 1

    # 以下几类都落在固定 flag 上，用 flagToName 统一转成线上字符串
    for cargo in ofit.cargo:
        item = nested_dict()
        item['flag'] = flagToName(INV_FLAG_CARGOBAY)
        item['quantity'] = cargo.amount
        item['type_id'] = cargo.item.ID
        fit['items'].append(item)

    for chargeID, amount in list(charges.items()):
        item = nested_dict()
        item['flag'] = flagToName(INV_FLAG_CARGOBAY)
        item['quantity'] = amount
        item['type_id'] = chargeID
        fit['items'].append(item)

    for drone in ofit.drones:
        item = nested_dict()
        item['flag'] = flagToName(INV_FLAG_DRONEBAY)
        item['quantity'] = drone.amount
        item['type_id'] = drone.item.ID
        fit['items'].append(item)

    for fighter in ofit.fighters:
        item = nested_dict()
        item['flag'] = flagToName(INV_FLAG_FIGHTER)
        item['quantity'] = fighter.amount
        item['type_id'] = fighter.item.ID
        fit['items'].append(item)

    if exportImplants:
        for implant in ofit.implants:
            item = nested_dict()
            item['flag'] = flagToName(INV_FLAG_CARGOBAY)
            item['quantity'] = 1
            item['type_id'] = implant.item.ID
            fit['items'].append(item)

    if exportBoosters:
        for booster in ofit.boosters:
            item = nested_dict()
            item['flag'] = flagToName(INV_FLAG_CARGOBAY)
            item['quantity'] = 1
            item['type_id'] = booster.item.ID
            fit['items'].append(item)

    if len(fit['items']) == 0:
        raise ESIExportException("Cannot export fitting: module list cannot be empty.")

    # 数量为 0 的条目服务端会 520 InvalidFittingDataInvalidQuantity，直接剔掉
    fit['items'] = [i for i in fit['items'] if i['quantity'] > 0]
    if len(fit['items']) == 0:
        raise ESIExportException("Cannot export fitting: module list cannot be empty.")

    text = json.dumps(fit)

    if callback:
        callback(text)
    else:
        return text


def importESI(string):

    sMkt = Market.getInstance()
    fitobj = Fit()
    refobj = json.loads(string)
    items = refobj['items']
    # "<" and ">" is replace to "&lt;", "&gt;" by EVE client
    fitobj.name = refobj['name']
    # 2017/03/29: read description
    fitobj.notes = refobj['description']

    try:
        ship = refobj['ship_type_id']
        try:
            fitobj.ship = Ship(sMkt.getItem(ship))
        except ValueError:
            fitobj.ship = Citadel(sMkt.getItem(ship))
    except (KeyboardInterrupt, SystemExit):
        raise
    except:
        pyfalog.warning("Caught exception in importESI")
        return None

    # ESI 线上 flag 是字符串（国服 GET 返回的 100% 是 'HiSlot0' / 'Cargo' 这类串，
    # 实测真实账号 158 条装配无一例外），而旧缓存 / 欧服历史数据可能是整数。
    # 这里统一归一成整数再比较，否则 'Cargo' != 5，货物和无人机全落进 else 分支
    # 去 Module(item) 然后被丢弃 —— 日志里那几条
    # "Item can't be added to any slot (unknown item or just charge)" 就是这么来的。
    # 归一后按整数排序，字符串与整数混排会 TypeError。
    normalized = []
    for entry in items:
        flag = flagToId(entry.get('flag'))
        if flag is None:
            # 'Invalid' 或未知 flag：spec 明确说会被服务端丢弃，这里同样跳过
            pyfalog.debug("Skipping item with unusable flag {!r}: {}".format(
                entry.get('flag'), entry.get('type_id')))
            continue
        normalized.append((flag, entry))
    normalized.sort(key=lambda pair: pair[0])

    moduleList = []
    for flag, module in normalized:
        try:
            item = sMkt.getItem(module['type_id'], eager="group.category")
            if not item.published:
                continue
            if flag == INV_FLAG_DRONEBAY:
                d = Drone(item)
                d.amount = module['quantity']
                fitobj.drones.append(d)
            elif flag == INV_FLAG_CARGOBAY:
                c = Cargo(item)
                c.amount = module['quantity']
                fitobj.cargo.append(c)
            elif flag == INV_FLAG_FIGHTER:
                fighter = Fighter(item)
                fitobj.fighters.append(fighter)
            else:
                try:
                    m = Module(item)
                # When item can't be added to any slot (unknown item or just charge), ignore it
                except ValueError:
                    pyfalog.debug("Item can't be added to any slot (unknown item or just charge)")
                    continue
                # Add subsystems before modules to make sure T3 cruisers have subsystems installed
                if item.category.name == "Subsystem":
                    if m.fits(fitobj):
                        fitobj.modules.append(m)
                else:
                    if m.isValidState(FittingModuleState.ACTIVE):
                        m.state = activeStateLimit(m.item)

                    moduleList.append(m)

        except (KeyboardInterrupt, SystemExit):
            raise
        except:
            pyfalog.warning("Could not process module.")
            continue

    # Recalc to get slot numbers correct for T3 cruisers
    sFit = svcFit.getInstance()
    sFit.recalc(fitobj)
    sFit.fill(fitobj)

    for module in moduleList:
        if module.fits(fitobj):
            fitobj.modules.append(module)

    return fitobj
