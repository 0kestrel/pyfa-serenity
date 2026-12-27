# =============================================================================
# Copyright (C) 2010 Diego Duclos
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

import os

import config
from eos import db
from eos.db import migration
from eos.db.saveddata.databaseRepair import DatabaseCleanup

from logbook import Logger

pyfalog = Logger(__name__)

# 必须先记下文件是否存在：首次连接本身就会创建空库。
if config.savePath:
    os.makedirs(config.savePath, exist_ok=True)
existing = config.saveDB and os.path.isfile(config.saveDB)
with db.saveddata_engine.begin() as connection:
    # SQLite 的旧事务模式不会为 DDL 自动开启事务，避免每张表和索引单独写盘。
    if connection.dialect.name == 'sqlite' and not connection.connection.driver_connection.in_transaction:
        connection.exec_driver_sql('BEGIN')
    db.saveddata_meta.create_all(connection)
    if not existing:
        connection.exec_driver_sql('PRAGMA user_version = {}'.format(migration.getAppVersion()))

if existing:
    pyfalog.debug("Run database migration.")
    migration.update(db.saveddata_engine)

    # Finds and fixes database corruption issues.
    pyfalog.debug("Starting database validation.")
    database_cleanup_instance = DatabaseCleanup()
    database_cleanup_instance.OrphanedCharacterSkills(db.saveddata_engine)
    database_cleanup_instance.OrphanedFitCharacterIDs(db.saveddata_engine)
    database_cleanup_instance.OrphanedFitDamagePatterns(db.saveddata_engine)
    database_cleanup_instance.NullDamagePatternNames(db.saveddata_engine)
    database_cleanup_instance.NullTargetResistNames(db.saveddata_engine)
    database_cleanup_instance.OrphanedFitIDItemID(db.saveddata_engine)
    database_cleanup_instance.NullDamageTargetPatternValues(db.saveddata_engine)
    database_cleanup_instance.DuplicateSelectedAmmoName(db.saveddata_engine)
    pyfalog.debug("Completed database validation.")
