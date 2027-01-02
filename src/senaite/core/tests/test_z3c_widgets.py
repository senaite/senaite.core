# -*- coding: utf-8 -*-
#
# This file is part of SENAITE.CORE.
#
# SENAITE.CORE is free software: you can redistribute it and/or modify it under
# the terms of the GNU General Public License as published by the Free Software
# Foundation, version 2.
#
# This program is distributed in the hope that it will be useful, but WITHOUT
# ANY WARRANTY; without even the implied warranty of MERCHANTABILITY or FITNESS
# FOR A PARTICULAR PURPOSE. See the GNU General Public License for more
# details.
#
# You should have received a copy of the GNU General Public License along with
# this program; if not, write to the Free Software Foundation, Inc., 51
# Franklin Street, Fifth Floor, Boston, MA 02110-1301 USA.
#
# Copyright 2018-2025 by it's authors.
# Some rights reserved, see README and LICENSE.

import doctest
from os.path import join

from pkg_resources import resource_listdir

import unittest2 as unittest
from senaite.core.config import PROJECTNAME
from senaite.core.tests.base import BaseTestCase
from Testing import ZopeTestCase as ztc
from z3c.form import testing
from z3c.form.interfaces import DISPLAY_MODE
from z3c.form.interfaces import HIDDEN_MODE
from z3c.form.interfaces import INPUT_MODE
from zope.component import getGlobalSiteManager
from zope.interface import Interface
from zope.pagetemplate.interfaces import IPageTemplate
from zope.publisher.interfaces.browser import IDefaultBrowserLayer

# The doctests register the template of their widget for any widget
WIDGET_TEMPLATE_FOR = (Interface, IDefaultBrowserLayer, None, None, None)
WIDGET_MODES = (INPUT_MODE, DISPLAY_MODE, HIDDEN_MODE)

filenames = [f for f in resource_listdir(PROJECTNAME, "z3cform/widgets")
             if f.endswith(".txt")]

doctests = [join("../z3cform/widgets", filename) for filename in filenames]

flags = doctest.ELLIPSIS | \
        doctest.NORMALIZE_WHITESPACE | \
        doctest.IGNORE_EXCEPTION_DETAIL


def unregister_widget_template(mode):
    """Removes the widget template a doctest registered for the mode
    """
    sm = getGlobalSiteManager()
    return sm.unregisterAdapter(
        required=WIDGET_TEMPLATE_FOR, provided=IPageTemplate, name=mode)


def tearDown(test):
    """Removes the widget templates of the doctest

    They are registered globally and for any widget. Left in place, every
    widget rendered later in the same process gets the template of the
    last doctest, also in the tests of other packages.
    """
    for mode in WIDGET_MODES:
        unregister_widget_template(mode)


def test_suite():
    suite = unittest.TestSuite()
    for doctestfile in doctests:
        suite.addTests([
            ztc.ZopeDocFileSuite(
                doctestfile,
                test_class=BaseTestCase,
                optionflags=flags,
                checker=testing.outputChecker,
                tearDown=tearDown,
            )
        ])
    return suite
