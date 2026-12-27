# ===============================================================================
# Copyright (C) 2010 Diego Duclos
#
# This file is part of eos.
#
# eos is free software: you can redistribute it and/or modify
# it under the terms of the GNU Lesser General Public License as published by
# the Free Software Foundation, either version 2 of the License, or
# (at your option) any later version.
#
# eos is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU Lesser General Public License for more details.
#
# You should have received a copy of the GNU Lesser General Public License
# along with eos.  If not, see <http://www.gnu.org/licenses/>.
# ===============================================================================

from sqlalchemy.inspection import inspect
from sqlalchemy.orm import aliased, exc, join
from sqlalchemy.sql import and_, or_, select

import eos.config
from eos.db import get_gamedata_session
from eos.db.gamedata.item import items_table
from eos.db.gamedata.group import groups_table
from eos.db.util import processEager, processWhere
from eos.gamedata import AlphaClone, Attribute, AttributeInfo, Category, DynamicItem, Group, Item, MarketGroup, MetaData, MetaGroup, ImplantSet

configVal = getattr(eos.config, 'gamedataCache', None)
if configVal is True:
    from functools import wraps

    def cachedQuery(amount, *keywords):
        def deco(function):
            @wraps(function)
            def cached(*args, **kwargs):
                use_cache = kwargs.pop('useCache', True)
                key = (function, args, tuple(sorted(kwargs.items())))
                try:
                    hash(key)
                except TypeError:  # 列表等可变参数不能作为缓存键。
                    return function(*args, **kwargs)
                cache = get_gamedata_session().info.setdefault('query_cache', {})
                if not use_cache or key not in cache:
                    cache[key] = function(*args, **kwargs)
                return cache[key]
            return cached
        return deco
elif callable(configVal):
    cachedQuery = configVal
else:
    def cachedQuery(amount, *keywords):
        return lambda function: function


def sqlizeNormalString(line):
    # Escape backslashes first, as they will be as escape symbol in queries
    # Then escape percent and underscore signs
    # Finally, replace generic wildcards with sql-style wildcards
    line = line.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_").replace("*", "%")
    return line


itemNameMap = {}
groupNameMap = {}
categoryNameMap = {}
metaGroupNameMap = {}


def _lookup(model, key, eager, name_column, name_map):
    """名称只映射到 ID，ORM 实例由当前线程的会话管理。"""
    if not isinstance(key, (int, str)):
        raise TypeError("Need integer or string as argument")
    session = get_gamedata_session()
    identity = key if isinstance(key, int) else name_map.get(key)
    if identity is not None and eager is None:
        return session.get(model, identity)
    query = session.query(model).options(*processEager(model, eager))
    if identity is not None:
        return query.filter(model.ID == identity).first()
    row = query.filter(name_column == key).first()
    if row is not None:
        name_map[key] = row.ID
    return row


@cachedQuery(1, "lookfor")
def getItem(lookfor, eager=None):
    return _lookup(Item, lookfor, eager, Item.typeName, itemNameMap)


def getItemIDsByTypeName(names):
    """批量匹配英文原名，重名时仍选编号最小的记录。"""
    rows = get_gamedata_session().query(Item.typeName, Item.ID).filter(Item.typeName.in_(tuple(names)))
    result = {}
    for name, item_id in rows.order_by(Item.ID):
        result.setdefault(name, item_id)
    return result


def getMutaplasmid(lookfor, eager=None):
    if isinstance(lookfor, int):
        item = get_gamedata_session().query(DynamicItem).filter(DynamicItem.ID == lookfor).first()
    else:
        raise TypeError("Need integer as argument")
    return item


def getItemWithBaseItemAttribute(lookfor, baseItemID, eager=None):
    # A lot of this is described in more detail in #1597
    item = get_gamedata_session().get(Item, lookfor)
    base = getItem(baseItemID)

    # we have to load all attributes for this object, otherwise we'll lose access to them when we expunge.
    # todo: figure out a way to eagerly load all these via the query...
    for x in [*inspect(Item).relationships.keys(), 'description']:
        getattr(item, x)

    # Copy over the attributes from the base, but ise the items attributes when there's an overlap
    # WARNING: the attribute object still has the old typeID. I don't believe we access this typeID anywhere in the code,
    # but should keep this in mind for now.
    item._Item__attributes = {**base.attributes, **item.attributes}

    # Expunge the item form the session. This is required to have different Abyssal / Base combinations loaded in memory.
    # Without expunging it, once one Abyssal Web is created, SQLAlchmey will use it for all others. We don't want this,
    # we want to generate a completely new object to work with
    get_gamedata_session().expunge(item)
    return item


def getItems(lookfor, eager=None):
    """按输入顺序批量取物品，忽略不存在的编号，不跨线程持有 ORM 对象。"""
    ids = tuple(lookfor)
    if not ids:
        return []
    session = get_gamedata_session()
    options = processEager(Item, eager)
    by_id = {}
    # 为批量导入保留 SQLite 参数上限的余量。
    unique = list(dict.fromkeys(ids))
    for offset in range(0, len(unique), 900):
        batch = unique[offset:offset + 900]
        rows = session.query(Item).options(*options).filter(Item.ID.in_(batch))
        by_id.update((item.ID, item) for item in rows)
    return [by_id[i] for i in ids if i in by_id]


@cachedQuery(1, "lookfor")
def getAlphaClone(lookfor, eager=None):
    if isinstance(lookfor, int):
        if eager is None:
            item = get_gamedata_session().get(AlphaClone, lookfor)
        else:
            item = get_gamedata_session().query(AlphaClone).options(*processEager(AlphaClone, eager)).filter(AlphaClone.ID == lookfor).first()
    else:
        raise TypeError("Need integer as argument")
    return item


def getAlphaCloneList(eager=None):
    eager = processEager(AlphaClone, eager)
    clones = get_gamedata_session().query(AlphaClone).options(*eager).all()
    return clones


@cachedQuery(1, "lookfor")
def getGroup(lookfor, eager=None):
    return _lookup(Group, lookfor, eager, Group.name, groupNameMap)


@cachedQuery(1, "lookfor")
def getCategory(lookfor, eager=None):
    return _lookup(Category, lookfor, eager, Category.name, categoryNameMap)


@cachedQuery(1, "lookfor")
def getMetaGroup(lookfor, eager=None):
    return _lookup(MetaGroup, lookfor, eager, MetaGroup.metaGroupName, metaGroupNameMap)


def getMetaGroups():
    return get_gamedata_session().query(MetaGroup).all()


@cachedQuery(1, "lookfor")
def getMarketGroup(lookfor, eager=None):
    if isinstance(lookfor, int):
        if eager is None:
            marketGroup = get_gamedata_session().get(MarketGroup, lookfor)
        else:
            marketGroup = get_gamedata_session().query(MarketGroup).options(*processEager(MarketGroup, eager)).filter(
                    MarketGroup.ID == lookfor).first()
    else:
        raise TypeError("Need integer as argument")
    return marketGroup


def getMarketGroupsByID(ids):
    return get_gamedata_session().query(MarketGroup).filter(MarketGroup.ID.in_(ids)).all()


def getMarketGroupContents():
    """只取有物品、有子节点的分类 ID，避免每次展开都加载整组物品。"""
    session = get_gamedata_session()
    parents = session.query(MarketGroup.parentGroupID).filter(MarketGroup.parentGroupID.isnot(None)).distinct()
    populated = session.query(Item.marketGroupID).filter(Item.marketGroupID.isnot(None)).distinct()
    return {i for i, in parents}, {i for i, in populated}


def getMarketTreeNodeIds(rootNodeIds):
    # 只读两列，避免按树深度反复查询并创建上千个 ORM 对象。
    pending = list(rootNodeIds)
    if not pending:
        return set()
    children = {}
    for node, parent in get_gamedata_session().query(MarketGroup.ID, MarketGroup.parentGroupID):
        children.setdefault(parent, []).append(node)
    seen = set()
    while pending:
        node = pending.pop()
        if node not in seen:
            seen.add(node)
            pending.extend(children.get(node, ()))
    return seen


@cachedQuery(2, "where", "filter")
def getItemsByCategory(filter, where=None, eager=None):
    if isinstance(filter, int):
        filter = Category.ID == filter
    elif isinstance(filter, str):
        filter = Category.name == filter
    else:
        raise TypeError("Need integer or string as argument")

    filter = processWhere(filter, where)
    return get_gamedata_session().query(Item).options(*processEager(Item, eager)).join(Item.group).join(Group.category).filter(
            filter).all()


def _search(query, tokens, where, join, regex=False):
    if join is not None:
        for target in join if hasattr(join, '__iter__') else (join,):
            query = query.join(target)
    # 每个词均可匹配界面语言或英文原名，多个词之间取交集。
    for token in tokens:
        if regex:
            match = or_(Item.name.op('regexp')(token), Item.typeName.op('regexp')(token))
        else:
            pattern = '%' + sqlizeNormalString(token) + '%'
            match = or_(Item.name.like(pattern, escape='\\'), Item.typeName.like(pattern, escape='\\'))
        query = query.filter(match)
    if where is not None:
        query = query.filter(where)
    return query.limit(100).all()


@cachedQuery(3, 'where', 'nameLike', 'join')
def searchItems(nameLike, where=None, join=None, eager=None):
    if not isinstance(nameLike, str):
        raise TypeError('Need string as argument')
    query = get_gamedata_session().query(Item).options(*processEager(Item, eager))
    return _search(query, nameLike.split(' '), where, join)


@cachedQuery(3, 'tokens', 'where', 'join')
def searchItemsRegex(tokens, where=None, join=None, eager=None):
    if not isinstance(tokens, (tuple, list)) or not all(isinstance(t, str) for t in tokens):
        raise TypeError('Need tuple or list of strings as argument')
    query = get_gamedata_session().query(Item).options(*processEager(Item, eager))
    return _search(query, tokens, where, join, regex=True)


def searchItemSummaries(tokens, where):
    """后台仅判断发布状态，完整物品由显示结果的线程一次性读取。"""
    query = get_gamedata_session().query(Item.typeID, Item.typeName, Item.published)
    return _search(query, tokens, where, (Item.group, Group.category), regex=True)


def searchSkills(nameLike, where=None, eager=None):
    skills = Category.ID == 16
    return searchItems(nameLike, skills if where is None else and_(skills, where), (Item.group, Group.category), eager)


@cachedQuery(2, "where", "itemids")
def getVariations(itemids, groupIDs=None, where=None, eager=None):
    for itemid in itemids:
        if not isinstance(itemid, int):
            raise TypeError("All passed item IDs must be integers")
    # Get out if list of provided IDs is empty
    if len(itemids) == 0:
        return []

    itemfilter = items_table.c.variationParentTypeID.in_(itemids)
    filter = processWhere(itemfilter, where)
    vars = get_gamedata_session().query(Item).options(*processEager(Item, eager)).filter(filter).all()

    if vars:
        return vars
    elif groupIDs:
        itemfilter = groups_table.c.groupID.in_(groupIDs)
        filter = processWhere(itemfilter, where)
        joinon = items_table.c.groupID == groups_table.c.groupID
        vars = get_gamedata_session().query(Item).options(*processEager(Item, eager)).join(groups_table, joinon).filter(
                filter).all()

    return vars


@cachedQuery(1, "attr")
def getAttributeInfo(attr, eager=None):
    if isinstance(attr, str):
        filter = AttributeInfo.name == attr
    elif isinstance(attr, int):
        filter = AttributeInfo.ID == attr
    else:
        raise TypeError("Need integer or string as argument")
    try:
        result = get_gamedata_session().query(AttributeInfo).options(*processEager(AttributeInfo, eager)).filter(filter).one()
    except exc.NoResultFound:
        result = None
    return result


@cachedQuery(1, "field")
def getMetaData(field):
    if isinstance(field, str):
        data = get_gamedata_session().get(MetaData, field)
    else:
        raise TypeError("Need string as argument")
    return data


@cachedQuery(2, "itemIDs", "attributeID")
def directAttributeRequest(itemIDs, attrIDs):
    for itemID in itemIDs:
        if not isinstance(itemID, int):
            raise TypeError("All attrIDs must be integer")
    for itemID in itemIDs:
        if not isinstance(itemID, int):
            raise TypeError("All itemIDs must be integer")

    q = (select(Item.typeID, Attribute.attributeID, Attribute.value)
         .select_from(join(Attribute, Item))
         .where(and_(Attribute.attributeID.in_(attrIDs), Item.typeID.in_(itemIDs))))

    result = get_gamedata_session().execute(q).fetchall()
    return result


def getAbyssalTypes():
    return set([r.resultingTypeID for r in get_gamedata_session().query(DynamicItem.resultingTypeID).distinct()])


@cachedQuery(1, "itemID")
def getDynamicItem(itemID, eager=None):
    try:
        if isinstance(itemID, int):
            if eager is None:
                result = get_gamedata_session().query(DynamicItem).filter(DynamicItem.ID == itemID).one()
            else:
                result = get_gamedata_session().query(DynamicItem).options(*processEager(DynamicItem, eager)).filter(DynamicItem.ID == itemID).one()
        else:
            raise TypeError("Need integer as argument")
    except exc.NoResultFound:
        result = None
    return result


@cachedQuery(1, "lookfor")
def getAllImplantSets():
    implantSets = get_gamedata_session().query(ImplantSet).all()
    return implantSets
