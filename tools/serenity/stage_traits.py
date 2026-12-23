# pyfa-serenity | tools/serenity/stage_traits.py | Python 3.13 | 依赖: 标准库
"""invtraits 阶段：舰船加成词条（鼠标悬停浮窗的数据源）。

旧实现让国服 OLA 的机器派生文案（`-6.0% / 级`、`op=2 val=0.0`）覆盖了人类文案，
导致浮窗里全是 dogma 摘要。本阶段改为人类文案优先：

    主源  serenity-raw/wiki/hull_bonus.json     国服官方 wiki《船体加成》人类文案（675 条）
    补源  tq-sde/traits.0.json                  欧服官方 phobos traits（补 type 与 wiki 缺的行）
    权威  serenity-raw/esi/{effects,types}.jsonl 国服 dogma —— 判定并校正数值
    合成  serenity-raw/ola/jsonl/ships_output.jsonl + dogma —— 仅用于 wiki/TQ 都没有的国服独有船

渲染格式与 pyfa-src/db_update.py 的 processTraits 完全一致：
    section = '<b>{header}</b>' + 每条 '{number} {text}'
    section 内 '<br />\\n' 连接，section 组间 '<br />\\n<br />\\n'
    顺序   skills（按 header 排序）→ role → misc
"""
import io
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from serenity_common import insert_rows, iter_jsonl, load_json, num  # noqa: E402
import tq_sde  # noqa: E402
import name_align  # noqa: E402

_HTML_BR = "<br />\n"
_HTML_SECTION_GAP = _HTML_BR + _HTML_BR
_ROLE_HEADER = "特有加成："
_MISC_HEADER = "其它加成："

# wiki 行的数值前缀：75% / 7.5% / 10+ / 5x / 5000m / 2AU/s
_NUM_RE = re.compile(r"^(-?\d+(?:\.\d+)?)(\s?%|x|\+|m|km|AU/s)?")
_HTML_TAG_RE = re.compile(r"<[^>]*>")


def _num_value(number):
    """'25%' / '10+' / '-5%' -> 25.0 / 10.0 / 5.0；无数字返回 None。"""
    m = _NUM_RE.match((number or "").strip())
    return abs(float(m.group(1))) if m else None


def _bad_number_count(sections, support, skip_misc=False):
    """sections 里「数字不在该船 dogma 支持集」的行数。

    skip_misc=True 时跳过 sort_key >= 901 的 misc 段 —— 那是战术驱逐舰三种模式装备的加成，
    数值挂在模式装备上、不在船体 dogma 里，计入会把 4 艘战术驱逐舰误判成「TQ 不贴近」。
    """
    if not support:
        return 0
    bad = 0
    for key, _header, lines in sections:
        if skip_misc and key >= 901:
            continue
        for number, _text in lines:
            v = _num_value(number)
            if v is not None and round(v, 6) not in support:
                bad += 1
    return bad



def _append_log(line):
    for mod_name in ("__main__", "build_serenity_db"):
        fn = getattr(sys.modules.get(mod_name), "append_log", None)
        if callable(fn):
            fn(line)
            return
    print(line)


def _wiki_dir(ctx):
    """wiki 目录：优先 --wiki-dir，否则 esi-dir 的兄弟目录 wiki。"""
    d = getattr(ctx, "wiki_dir", None)
    if d:
        return os.path.abspath(d)
    return os.path.abspath(os.path.join(ctx.esi_dir, os.pardir, "wiki"))


# ---------------------------------------------------------------- 行解析 / 渲染

def _split_line(line):
    """'75%小型混合炮台伤害加成' -> ('75%', '小型混合炮台伤害加成')；无前缀返回 ('', line)。"""
    s = (line or "").strip()
    m = _NUM_RE.match(s)
    if not m:
        return "", s
    return (m.group(1) + (m.group(2) or "")).strip(), s[m.end():].strip()


def _norm_body(text):
    """归一化正文用于跨源去重：剥数值前缀、剥 · 前缀、去全部空白。"""
    s = (text or "").strip()
    s = s.lstrip("·•·").strip()
    _, body = _split_line(s)
    return re.sub(r"\s+", "", body.replace("\u3000", " ").replace("\xa0", " "))


def _fmt_number(v):
    """系数 -> 显示串：25.0 -> '25%'，7.5 -> '7.5%'。"""
    a = abs(float(v))
    s = ("%f" % a).rstrip("0").rstrip(".")
    return s + "%"


def _section_html(header, lines):
    """lines: [(number, text)] -> 单个 section 的 HTML；空 section 返回 None。"""
    out = []
    if header:
        out.append("<b>%s</b>" % header)
    for number, text in lines:
        # 官方文案用 · 起头，pyfa 渲染时替换成 • 加空格（与 processTraits 对齐）
        body = text.replace("\u00b7", "\u2022 ")
        if not body and not number:
            continue
        out.append(("%s %s" % (number, body)).strip() if number else body)
    return _HTML_BR.join(out) if out else None


def _compose_html(sections):
    """sections: [(sort_key, header, lines)]，sort_key 越小越靠前。"""
    parts = []
    for _, header, lines in sorted(sections, key=lambda s: s[0]):
        html = _section_html(header, lines)
        if html:
            parts.append(html)
    return _HTML_SECTION_GAP.join(parts) if parts else None


def _tq_sections(rec, lang="zh", fallback="en-us"):
    """TQ phobos traits 记录 -> [(sort_key, header, [(number, text)])]，与 processTraits 同序。"""
    holder = rec.get("traits")
    if not isinstance(holder, dict):
        return []
    data = holder.get(lang) or holder.get(fallback)
    if not isinstance(data, dict):
        return []
    out = []
    for i, sec in enumerate(sorted(data.get("skills") or [], key=lambda s: s.get("header") or "")):
        lines = [((b.get("number") or "").strip(), (b.get("text") or "").strip())
                 for b in (sec.get("bonuses") or []) if isinstance(b, dict)]
        if lines:
            out.append((i, (sec.get("header") or "").strip(), lines))
    if isinstance(data.get("role"), dict):
        lines = [((b.get("number") or "").strip(), (b.get("text") or "").strip())
                 for b in data["role"].get("bonuses") or [] if isinstance(b, dict)]
        if lines:
            out.append((900, (data["role"].get("header") or _ROLE_HEADER).strip(), lines))
    if isinstance(data.get("misc"), dict):
        lines = [((b.get("number") or "").strip(), (b.get("text") or "").strip())
                 for b in data["misc"].get("bonuses") or [] if isinstance(b, dict)]
        if lines:
            out.append((901, (data["misc"].get("header") or _MISC_HEADER).strip(), lines))
    return out


# ---------------------------------------------------------------- 国服 dogma 权威

class _Dogma:
    """国服 dogma 系数权威：effect modifier 的 modifying_attribute_id -> 该船属性值。

    这是唯一能判定「文案里的数字对不对」的数据源；OLA 的 description 只是同源派生摘要，
    不能当判据（它自己就是被污染的那一层）。
    """

    def __init__(self, esi_dir):
        self.effects = load_json(os.path.join(esi_dir, "effects.json"), {}) or {}
        self.attrs = load_json(os.path.join(esi_dir, "attributes.json"), {}) or {}
        self.ship_attr = {}
        self.ship_eff = {}
        self.ship_group = {}
        path = os.path.join(esi_dir, "types.jsonl")
        if os.path.isfile(path):
            for rec in iter_jsonl(path):
                tid = rec.get("type_id")
                if tid is None:
                    continue
                da = rec.get("dogma_attributes") or []
                if da:
                    self.ship_attr[tid] = {a["attribute_id"]: a["value"] for a in da}
                de = rec.get("dogma_effects") or []
                if de:
                    self.ship_eff[tid] = [e["effect_id"] for e in de]
                gid = rec.get("group_id")
                if gid is not None:
                    self.ship_group[tid] = int(gid)

    def _effect(self, eid):
        return self.effects.get(str(eid)) or self.effects.get(eid) or {}

    def coeff_set(self, tid):
        """该船全部 modifier 系数的绝对值集合（数值校正判据）。"""
        out, av = set(), self.ship_attr.get(tid) or {}
        for eid in self.ship_eff.get(tid) or []:
            for m in self._effect(eid).get("modifiers") or []:
                ma = m.get("modifying_attribute_id")
                v = av.get(ma) if ma is not None else None
                if v is not None:
                    out.add(abs(float(v)))
        return out

    def support_set(self, tid):
        """该船 dogma 支持的「文案数字」集合（2026-12-23 补，用于选源）。

        比 coeff_set 多一层换算：modifier 系数是小数时（0.05 表示 +5%、-25 表示 -25%），
        文案里会写成百分数。同时把 (1-a)*100 也纳入 —— 抗性类 modifier 用 -12 表示 12% 抗性，
        但护盾抗性文案写作「12%护盾抗性加成」；而 0.05 这种又可能写成 5%。
        """
        out = set()
        av = self.ship_attr.get(tid) or {}
        for a in self.coeff_set(tid):
            out.add(round(a, 6))
            if 0 < a <= 1:
                out.add(round(a * 100.0, 6))
                out.add(round((1.0 - a) * 100.0, 6))
        return out

    def effect_rows(self, tid):
        """该船 modifier 明细 -> [(effectName, func, coeffAttrID, coeffValue, modifiedAttrID)]。"""
        out, av = set(), self.ship_attr.get(tid) or {}
        for eid in self.ship_eff.get(tid) or []:
            eff = self._effect(eid)
            for m in eff.get("modifiers") or []:
                ma, da = m.get("modifying_attribute_id"), m.get("modified_attribute_id")
                v = av.get(ma) if ma is not None else None
                if v is not None:
                    out.add((eff.get("name"), m.get("func"), ma, float(v), da))
        return sorted(out, key=lambda r: (r[0] or "", r[2]))

    def attr_cn(self, aid):
        a = self.attrs.get(str(aid)) or self.attrs.get(aid) or {}
        return (a.get("display_name") or a.get("name") or "").strip()


# ---------------------------------------------------------------- 合成规则（国服独有船）

# wiki 快照（2025-12-04）早于这些船上线的日期，官方文案页还没收录；
# 但加成词条确实存在于国服 dogma 里。这里按 effect 建措辞模板，
# 系数与技能归属全部实时读 dogma，模板只负责「人类怎么念这一条」。
# 模板键：effect 名 -> [(section, 系数属性ID, 文案)]；section 为 'ROLE' 或 requiredSkills 里的技能名。
_SYNTH_RULES = {
    # ---- 91901 抹香鲸级（巨像，2026-06-25 上线）
    "shieldTransporterMaxRangeBonus": [("ROLE", 351, "远程护盾回充增量器最佳射程加成")],
    "zColinOrcaTractorRangeBonus": [("ROLE", 1355, "牵引光束距离加成")],
    "zColinOrcaTractorVelocityBonus": [("ROLE", 1357, "牵引光束牵引速度加成")],
    "commandBurstAoERoleBonus": [("ROLE", 2574, "指挥脉冲波和开采先锋脉冲波效果范围加成")],
    "industrialCommandBonusGeneralMiningHoldCapacity": [("ROLE", 3212, "矿舱容量加成")],
    "industrialCommandBonusShipHoldCapacity": [("ROLE", 3211, "舰船货舱容量加成")],
    "BattleshipRoleBonusArmorPlate&ShieldExtenderHP": [("ROLE", 3267, "护盾扩展装置护盾值加成")],
    # attr 名带 Role：固定加成，不是每级递增
    "PhysterRolebonus123": [
        ("ROLE", 2298, "无人机伤害加成"),
        ("ROLE", 2299, "无人机采矿量加成"),
        ("ROLE", 2300, "无人机冰矿开采循环时间缩短"),
    ],
    "miningForemanBurstBonusICS2": [("工业指挥舰操作", 1358, "开采先锋脉冲波的效果强度和持续时间加成")],
    "shieldCommandBurstBonusICS3": [("工业指挥舰操作", 2474, "护盾指挥脉冲波效果强度和持续时间加成")],
    "industrialCommandBonusMiningForemanBurstRange": [("工业指挥舰操作", 3205, "开采先锋脉冲波范围加成")],
    # attr 名带 Colossus：巨像专属技能段
    "PhyseterColossusDroneDamageandHPBonus1": [("巨像", 5551, "无人机HP和伤害加成")],
    "PhysterDroneOreMiningYieldBonus2": [("巨像", 5553, "无人机采矿量加成")],
    "PhysterDroneIceHarvestingCycleTimeBonus3": [("巨像", 5554, "无人机冰矿开采循环时间缩短")],
    # ---- 98842 ★弥米尔级（重型突击巡洋舰，孪生船 32209 弥米尔级）
    #
    # 段归属判据 = tq-sde/typeBonus.jsonl（官方把每条加成放在 roleBonuses 还是 types[skillID].bonuses），
    # **不是** modifier 的 func 字段。32209 的 5 组 effect 里 func 与官方文案有 4 组矛盾：
    # 4474/4475 射程失准 func=LocationRequiredSkillModifier 但官方放在 roleBonuses；
    # 3335/3336/3339/3340 装甲抗性 func=ItemModifier 但官方放在 skill 3333。
    # 按 coeff attr 在全库反查，段归属高度一致：
    #   489  shipBonusMC              -> skill 3333 米玛塔尔巡洋舰操作（22 艘）
    #   659  shipBonusMC2             -> skill 3333 米玛塔尔巡洋舰操作（27 艘）
    #   1574 shipBonusATC1            -> ROLE（4/4 艘全 ROLE）
    #   1575 shipBonusATC2            -> ROLE（4/4 艘全 ROLE）
    #   692  eliteBonusHeavyGunship1  -> skill 16591 重型突击巡洋舰操作（13/13 艘）
    #   693  eliteBonusHeavyGunship2  -> skill 16591 重型突击巡洋舰操作（12/12 艘，从无 ROLE）
    #
    # 措辞取官方同范式先例：
    #   659 改 8 项抗性（4 装甲 + 4 护盾）-> 12015 缪宁级官方文案「护盾和装甲抗性加成」
    #   693 改 2115 stasisWebifierResistance -> 85086/85087 官方文案「舰船停滞缠绕抗性加成」
    "starMimirShieldArmorResonanceBonus": [("米玛塔尔巡洋舰操作", 659, "护盾和装甲抗性加成")],
    "starMimirProjectileDamageBonus": [("米玛塔尔巡洋舰操作", 489, "中型射弹炮台伤害加成")],
    "starMimirProjectileRangeFalloffBonus": [("ROLE", 1575, "中型射弹炮台最佳射程和失准范围加成")],
    "starMimirVelocityBonus": [("ROLE", 1574, "舰船最大速度加成")],
    "starMimirProjectileTrackingBonus": [("重型突击巡洋舰操作", 692, "中型射弹炮台跟踪速度加成")],
    "starMimirStasisWebResistanceBonus": [("重型突击巡洋舰操作", 693, "舰船停滞缠绕抗性加成")],
}


# 纯文本功能词条：dogma 里对应的是布尔位 / 计数位，不是百分比加成。
# 只有该船真的带这个 effect / 属性才出词条，数值实时读，模板只管措辞。
# 键：effect 名（可缺，用 _SYNTH_ATTRS 兜底）；值为 (section, [(attrID 或 None, 文案, 是否把值写进数字位)])
_SYNTH_TEXT = {
    # effect 2251：把 maxGangModules（最大活动指挥中继量）提高到 N，N+1 即为可装配指挥脉冲波装备数
    "commandshipMultiRelayEffect": ("ROLE", [
        (435, "可以装配指挥脉冲波装备", "count_plus_one"),
    ]),
}

# 独立布尔 / 系数位（无对应 effect，属性存在即成立）
# (section, attrID, 文案, 数值渲染方式)  渲染方式：None=不带数字；'inv_pct'= (1-v)*100%
_SYNTH_ATTRS = [
    # 1971 jumpFatigueMultiplier：欧服孪生船 0.1 -> 官方文案「90%减少…」，91901 为 0.5 -> 50%。
    # 逆戟鲸/长须鲸/海豚的 wiki 都列了这一条，91901 有同源属性但系数不同，照读。
    ("ROLE", 1971, "减少跳跃距离对产生跳跃疲劳的影响", "inv_pct"),
]
# 注：861 canJump（跳跃引擎）、979 maxJumpClones（克隆舱）、1234/1235 扫描器距离、
#     2583-2588 工业核心加成、3265 activationRequiresActiveIndustrialCore
#     在 91901 上全部不存在 → 对应词条不出。官方文案里长须鲸列了克隆舱/工业核心，
#     那是长须鲸自己的，91901 没有这些属性就不补，宁缺勿错。


# 按 group 限制装配的装备：canFitShipGroup* = 船 groupID 即「可以装配 XXX」。
# 判据在**装备侧**，船体 dogma 里没有任何标记 —— 这是最容易漏的一类 text-only 词条。
# 键：装备 groupID（国服）-> (section, 文案)
_SYNTH_GROUPFIT = {
    358: ("ROLE", "可以装配突击损伤控制装备"),
}
# 实测：47254/47255/47256/47257/47258/52230/84961 共 7 个突击损伤控制装备的
# canFitShipGroup01/02 = 358（重型突击巡洋舰组），98842 的 group_id 即 358 → 能装。
# 官方 15 艘重型突击巡洋舰每艘都列这一条；32209/98842 船体 dogma 两侧都没有 canFit 标记，
# 全靠这条装备侧判据。98842 前期因「无对应 effect」判成真实差异，是错的。


def _fmt_text_number(mode, value):
    """_SYNTH_TEXT / _SYNTH_ATTRS 的数字位渲染。"""
    if mode == "count_plus_one":
        return "%d" % (int(round(float(value))) + 1)
    if mode == "inv_pct":
        return _fmt_number((1.0 - float(value)) * 100.0)
    return ""


def _synthesize(tid, dogma, req_skills):
    """按 _SYNTH_RULES / _SYNTH_TEXT / _SYNTH_ATTRS 从国服 dogma 合成词条。

    系数与技能名全部实时取，不写死数值；模板只负责措辞。
    """
    groups = {}
    av = dogma.ship_attr.get(tid) or {}
    eff_names = set()

    for effect_name, _func, coeff_attr, coeff, _modified in dogma.effect_rows(tid):
        eff_names.add(effect_name)
        for section, attr_id, phrase in _SYNTH_RULES.get(effect_name) or []:
            if attr_id != coeff_attr:
                continue
            if section != "ROLE" and section not in req_skills:
                continue  # 技能名不在本船 requiredSkills 里 → 规则不适用，宁缺勿错
            lines = groups.setdefault(section, {})
            # 同一 effect 改多个属性（如 8 项抗性）合并成一行
            lines.setdefault(phrase, _fmt_number(coeff))

    # 纯文本功能词条：effect 在船上才出
    for effect_name, (section, items) in _SYNTH_TEXT.items():
        if effect_name not in eff_names:
            continue
        lines = groups.setdefault(section, {})
        for attr_id, phrase, mode in items:
            v = av.get(attr_id)
            if v is None:
                continue
            lines.setdefault(phrase, _fmt_text_number(mode, v))

    # 独立布尔 / 系数位
    for section, attr_id, phrase, mode in _SYNTH_ATTRS:
        v = av.get(attr_id)
        if v is None:
            continue
        groups.setdefault(section, {}).setdefault(phrase, _fmt_text_number(mode, v))

    # 按 group 限制装配的装备（判据在装备侧，船体无标记）
    gid = dogma.ship_group.get(tid)
    if gid in _SYNTH_GROUPFIT:
        section, phrase = _SYNTH_GROUPFIT[gid]
        groups.setdefault(section, {}).setdefault(phrase, "")

    sections = []
    skill_names = sorted(k for k in groups if k != "ROLE")
    for i, name in enumerate(skill_names):
        sections.append((i, "%s每升一级：" % name,
                         [(n, t) for t, n in sorted(groups[name].items())]))
    if "ROLE" in groups:
        sections.append((900, _ROLE_HEADER,
                         [(n, t) for t, n in sorted(groups["ROLE"].items())]))
    return sections


# ---------------------------------------------------------------- 阶段入口

def _load_ola(path):
    """ships_output.jsonl -> {typeID: rec}；只用于 requiredSkills 与合成兜底。"""
    out = {}
    if not os.path.isfile(path):
        return out
    for rec in iter_jsonl(path):
        tid = num(rec.get("typeID"), None)
        if tid is not None:
            out[tid] = rec
    return out


def _wiki_sections(rec):
    """wiki 一条记录 -> [(sort_key, header, [(number, text)])]。"""
    out = []
    skills = []
    for key, value in rec.items():
        if key == "typeID" or not isinstance(value, list):
            continue
        lines = [_split_line(x) for x in value if isinstance(x, str) and x.strip()]
        if not lines:
            continue
        if key.rstrip(":：") == "特有加成":
            out.append((900, _ROLE_HEADER, lines))
        else:
            # wiki 有 1 处 key 带尾冒号（'盖伦特护卫舰操作每升一级:'），统一规整
            name = key.rstrip(":：").strip()
            skills.append((name, lines))
    for i, (name, lines) in enumerate(sorted(skills, key=lambda kv: kv[0])):
        out.append((i, "%s：" % name, lines))
    return out


def _correct_numbers(sections, tq_index, coeffs):
    """国服 dogma 校正：wiki 数字不在该船系数集里、且 TQ 同正文行的数字在 → 采用 TQ 数字。

    只在「正文完全一致」时替换，避免把欧服已改名的词条错配过来（实测仅命中 10 处）。
    """
    fixed = 0
    for _, _, lines in sections:
        for i, (number, text) in enumerate(lines):
            if not number:
                continue
            m = _NUM_RE.match(number)
            if not m:
                continue
            if abs(float(m.group(1))) in coeffs:
                continue
            for cand in tq_index.get(_norm_body(text)) or []:
                cm = _NUM_RE.match(cand)
                if not cm:
                    continue
                cv = abs(float(cm.group(1)))
                if cv in coeffs and cv != abs(float(m.group(1))):
                    lines[i] = (cand, text)
                    fixed += 1
                    break
    return fixed


def _is_misc_section(key):
    """TQ 的 misc 段（战术模式 / 侵噬链接等）加成挂在配套装备上，不在船体 dogma 里。"""
    return key >= 900


def _supplement(sections, tq_sections, coeffs):
    """TQ 补行：wiki 缺的行。

    skills / role 段的数值必须在国服船体系数集里才补（防止引入欧服过期数值）；
    misc 段不过滤——这类加成来自配套装备（如战术驱逐舰的三种模式装备），
    船体 dogma 里根本没有对应系数，按船体过滤会把整段模式说明误删。
    """
    have = set()
    for _, _, lines in sections:
        for _, text in lines:
            have.add(_norm_body(text))
    headers = {h for _, h, _ in sections}
    added = 0
    for key, header, lines in tq_sections:
        keep = []
        for number, text in lines:
            if not text or _norm_body(text) in have:
                continue
            if number and not _is_misc_section(key):
                m = _NUM_RE.match(number)
                if not m or abs(float(m.group(1))) not in coeffs:
                    continue
            keep.append((number, text))
            have.add(_norm_body(text))
            added += 1
        if keep:
            if header in headers:
                for _, h, target in sections:
                    if h == header:
                        target.extend(keep)
                        break
            else:
                sections.append((key, header, keep))
                headers.add(header)
    return added


def stage_invtraits(conn, ctx):
    """invtraits = TQ zh 文案（主，2026-12-22 用户拍板）+ wiki 兜底 + dogma 合成。

    用户拍板「以 TQ zh 文案为准」：TQ traits 的 zh 段已跟上 2026-12-22 的数值调整，
    而 wiki 快照停在 2025-12-04（`_correct_numbers` 在旧数字与新数字都在该船系数集里时
    判不出来，会留下过期文案）。故 TQ zh 升为主源，wiki 只补 TQ 没有的 47 个 type；
    两个源都没有的国服独有船（91901 / 98842）仍走 dogma 合成。

    2026-12-23 补两条（用户要求「根据国服 dogma 数据，去找更贴近的文案」+「舰船名以国服翻译为准」）：
      1. **dogma 贴近度选源**：TQ zh 与 wiki 都有的船，若 TQ 文案里有数字不在该船
         国服 dogma 支持集（modifier 系数换算后）、且 wiki 文案的「不支持数字」更少 →
         整船切到 wiki。只影响 13 艘（627/3756/11999/12021/16233/42685/45593/45602/
         45625/45627/45628/47466/77114），其余 500+ 艘 TQ 更贴近或打平。
      2. **译名对齐**：TQ 文案里的欧服译名（十字军级/枪骑兵级无畏舰/昇威运载舰/…）按
         `name_align.build_rename_map` 换成国服译名；TQ 没有的 wiki 兜底船无此问题。
    """
    wiki_path = os.path.join(_wiki_dir(ctx), "hull_bonus.json")
    if not os.path.isfile(wiki_path):
        _append_log("WARN invtraits: 缺 wiki 主源 %s，本阶段跳过" % wiki_path)
        return 0

    dogma = _Dogma(ctx.esi_dir)
    ola = _load_ola(os.path.join(ctx.ola_dir, "ships_output.jsonl"))
    tq = {num(r.get("typeID"), None): r
          for r in (load_json(os.path.join(tq_sde.sde_dir(ctx), "traits.0.json"), []) or [])}
    tq = {k: v for k, v in tq.items() if k is not None}
    wiki_by_id = {}
    for rec in load_json(wiki_path, []) or []:
        tid = num(rec.get("typeID"), None)
        if tid is not None:
            wiki_by_id[tid] = rec

    # 国服译名对齐表（TQ 欧服译名 -> 国服译名）
    rename_pairs = name_align.build_rename_map(ctx.esi_dir, tq_sde.sde_dir(ctx))

    stats = {"wiki": 0, "wiki_empty": 0, "tq": 0, "synth": 0, "fixed": 0, "supp": 0,
             "tq_rows": 0, "wiki_switch": 0, "renamed": 0}
    rows = {}
    covered = set()

    # 主源：TQ zh 文案（2026-12-22 用户拍板：TQ zh 为准）
    # 2026-12-23：先过 dogma 贴近度选源 —— wiki 更贴近的 13 艘整船切 wiki
    wiki_switch = set()
    for tid, rec in tq.items():
        secs = _tq_sections(rec)
        if not secs:
            continue
        support = dogma.support_set(tid)
        wrec = wiki_by_id.get(tid)
        wsecs = _wiki_sections(wrec) if wrec else []
        if support and wsecs:
            if _bad_number_count(wsecs, support, skip_misc=True) < \
                    _bad_number_count(secs, support, skip_misc=True):
                wiki_switch.add(tid)
                continue
        zh = _compose_html(secs)
        en = _compose_html(_tq_sections(rec, "en-us", "zh")) or zh
        if zh:
            zh2 = name_align.apply_rename(zh, rename_pairs)
            if zh2 != zh:
                stats["renamed"] += 1
            rows[tid] = {"typeID": tid, "traitText": en, "traitText_zh": zh2}
            covered.add(tid)
            stats["tq"] += 1

    # TQ 没有的 type：wiki 兜底（47 艘）；加上 dogma 贴近度切过来的 13 艘
    for tid, rec in wiki_by_id.items():
        if tid in covered:
            continue
        sections = _wiki_sections(rec)
        if not sections:
            # wiki 骨架条目：只有 typeID、没有任何词条（如 3493 / 30851 等 64 条），
            # 不算 wiki 覆盖，交给 dogma 合成兜底
            if tid not in wiki_switch:
                stats["wiki_empty"] += 1
            continue
        zh = _compose_html(sections)
        if not zh:
            continue
        zh2 = name_align.apply_rename(zh, rename_pairs)
        if zh2 != zh:
            stats["renamed"] += 1
        rows[tid] = {"typeID": tid, "traitText": zh2, "traitText_zh": zh2}
        covered.add(tid)
        if tid in wiki_switch:
            stats["wiki_switch"] += 1
        else:
            stats["wiki"] += 1
    # 两个文案源都没有的国服船：按 dogma 合成
    for tid, rec in ola.items():
        if tid in covered:
            continue
        req = {s.get("skillName") for s in rec.get("requiredSkills") or [] if isinstance(s, dict)}
        secs = _synthesize(tid, dogma, req)
        zh = _compose_html(secs)
        if zh:
            zh2 = name_align.apply_rename(zh, rename_pairs)
            if zh2 != zh:
                stats["renamed"] += 1
            rows[tid] = {"typeID": tid, "traitText": zh2, "traitText_zh": zh2}
            covered.add(tid)
            stats["synth"] += 1

    n = insert_rows(conn, "invtraits", list(rows.values()))
    _append_log("invtraits rows=%d tq主源=%d wiki兜底=%d wiki空壳=%d dogma合成=%d 数值校正=%d "
                "wiki贴近切换=%d 译名对齐=%d wiki_src=%s tq_src=%s"
                % (n, stats["tq"], stats["wiki"], stats["wiki_empty"], stats["synth"], stats["fixed"],
                   stats["wiki_switch"], stats["renamed"],
                   wiki_path, os.path.join(tq_sde.sde_dir(ctx), "traits.0.json")))
    return n
