#!/usr/bin/env python3
# ==============================================================================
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
# ==============================================================================


import datetime
import os
import sys
from optparse import AmbiguousOptionError, BadOptionError, OptionParser

import config
from service.prereqsCheck import PreCheckException, PreCheckMessage, version_block, version_precheck
from db_update import db_needs_update, update_db


class PassThroughOptionParser(OptionParser):
    """
    An unknown option pass-through implementation of OptionParser.

    OSX passes -psn_0_* argument, which is something that pyfa does not handle. See GH issue #423
    """

    def _process_args(self, largs, rargs, values):
        while rargs:
            try:
                OptionParser._process_args(self, largs, rargs, values)
            except (BadOptionError, AmbiguousOptionError) as e:
                # pyfalog.error("Bad startup option passed.")
                largs.append(e.opt_str)


# Parse command line options
usage = "usage: %prog [--root]"
parser = PassThroughOptionParser(usage=usage)
parser.add_option("-r", "--root", action="store_true", dest="rootsavedata", help="if you want pyfa to store its data in root folder, use this option", default=False)
parser.add_option("-d", "--debug", action="store_true", dest="debug", help="Set logger to debug level.", default=False)
parser.add_option("-t", "--title", action="store", dest="title", help="Set Window Title", default=None)
parser.add_option("-s", "--savepath", action="store", dest="savepath", help="Set the folder for savedata", default=None)
parser.add_option('--offline-self-test', action='store_true', default=False,
                  help='Test hidden window startup and shutdown with a dedicated --savepath')
parser.add_option("-l", "--logginglevel", action="store", dest="logginglevel", help="Set desired logging level [Critical|Error|Warning|Info|Debug]", default="Error")
parser.add_option("-p", "--profile", action="store", dest="profile_path", help="Set location to save profileing.", default=None)
parser.add_option("-i", "--language", action="store", dest="language", help="Sets the language for pyfa. Overrides user's saved settings. Format: xx_YY (eg: en_US). If translation doesn't exist, defaults to en_US", default=None)

(options, args) = parser.parse_args()

if __name__ == "__main__":
    if options.offline_self_test:
        # Never run this mode on an existing player profile.
        if not options.savepath or options.rootsavedata or os.path.normcase(os.path.abspath(options.savepath)) == os.path.normcase(os.path.abspath(config.getDefaultSave())):
            parser.error('Self-test requires a separate --savepath')
        os.makedirs(options.savepath, exist_ok=True)
        marker = os.path.join(options.savepath, '.pyfa-self-test')
        if not os.path.isfile(marker):
            if os.listdir(options.savepath):
                parser.error('Self-test requires an empty directory')
            open(marker, 'x').close()
        def offline(event, args):
            if event in ('socket.connect', 'socket.getaddrinfo', 'socket.sendto'):
                raise RuntimeError('Self-test is offline')
        sys.addaudithook(offline)

    try:
        # first and foremost - check required libraries
        version_precheck()
    except PreCheckException as ex:
        # do not pass GO, go directly to jail (and then die =/)
        PreCheckMessage(str(ex))
        sys.exit()

    # from here, we can assume we have the libraries that we need, including wx
    import wx

    from logbook import Logger

    pyfalog = Logger(__name__)

    from gui.errorDialog import ErrorHandler

    # Replace the uncaught exception handler with our own handler.
    sys.excepthook = ErrorHandler.HandleException

    if options.rootsavedata is True:
        config.saveInRoot = True

    config.debug = options.debug
    config.loggingLevel = config.LOGLEVEL_MAP.get(options.logginglevel.lower(), config.LOGLEVEL_MAP['error'])

    config.language = options.language

    config.defPaths(options.savepath)
    if options.offline_self_test:
        from service.settings import NetworkSettings
        NetworkSettings.getInstance().setAccess(0)
    config.defLogging()

    with config.logging_setup:

        pyfalog.info("Starting Pyfa")
        pyfalog.info(version_block)

        pyfalog.info("Writing log file to: {0}", config.logPath)

        if hasattr(sys, 'frozen'):
            pyfalog.info("Running in a frozen state.")
        else:
            pyfalog.info("Running in a thawed state.")

        if db_needs_update() is True:
            update_db()

        # Lets get to the good stuff, shall we?
        import eos.db
        import eos.events  # todo: move this to eos initialization?

        # prefetch 统一负责建表、迁移与检查，避免主窗口前再次遍历整个存档库。
        import service.prefetch  # noqa: F401
        from gui.app import PyfaApp

        # PYFA-SERENITY: 默认标题标识晨曦数据版
        if options.title is None:
            options.title = "pyfa %s - Python Fitting Assistant（晨曦数据版）" % (config.getVersion())

        pyfa = PyfaApp(False)

        # Apply the configured color theme before any window is created, so
        # native controls are built with the right appearance from the start.
        from gui.utils.dark import applyTheme
        applyTheme(pyfa)

        from gui.mainFrame import MainFrame

        if options.offline_self_test:
            MainFrame.Show = lambda self, show=True: False
        mf = MainFrame(options.title)
        ErrorHandler.SetParent(mf)

        # Start ESI token validation, this helps avoid token expiry
        try:
            from service.esi import Esi
            Esi.startTokenValidation()
        except (KeyboardInterrupt, SystemExit):
            raise
        except Exception as e:
            pyfalog.warning(f"failed to start ESI token validation thread:\n{e}")

        if options.offline_self_test:
            def ready():
                if not (mf.shipBrowser and mf.marketBrowser and mf.statsPane):
                    sys.exit(2)
                with open(os.path.join(config.savePath, 'ready.txt'), 'w') as output:
                    output.write(config.version)
                wx.CallLater(1200, mf.Close)
            wx.CallAfter(ready)
        if options.profile_path:
            profile_path = os.path.join(options.profile_path, 'pyfa-{}.profile'.format(datetime.datetime.now().strftime('%Y%m%d_%H%M%S')))
            pyfalog.debug("Starting pyfa with a profiler, saving to {}".format(profile_path))
            import cProfile

            cProfile.run('pyfa.MainLoop()', profile_path)
        else:
            pyfa.MainLoop()

        # When main loop is over, threads have 5 seconds to comply...
        import threading
        from utils.timer import CountdownTimer

        timer = CountdownTimer(1)
        stoppableThreads = []
        for t in threading.enumerate():
            if t is not threading.main_thread() and hasattr(t, 'stop'):
                stoppableThreads.append(t)
                t.stop()
        for t in stoppableThreads:
            t.join(timeout=timer.remainder())

        # Nah, just kidding, no way to terminate threads - just try to exit
        sys.exit()
