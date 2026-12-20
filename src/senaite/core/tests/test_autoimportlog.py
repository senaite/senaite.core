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

import unittest

from DateTime import DateTime
from bika.lims import api
from plone.app.testing import setRoles
from plone.app.testing import TEST_USER_ID
from senaite.core.catalog import AUTOIMPORTLOG_CATALOG
from senaite.core.content.autoimportlog import AutoImportLog
from senaite.core.interfaces import IAutoImportLog
from senaite.core.tests.base import BaseTestCase
from senaite.core.upgrade.v02_07_000 import migrate_autoimportlog_fields


class DummyATSource(object):
    """Minimal stand-in for the AT object the upgrade step migrates

    `migrate_autoimportlog_fields` reads the values through the AT accessors,
    so these are the only methods it needs.
    """
    def __init__(self, instrument=None, import_file=None, interface=None,
                 results=None, log_time=None):
        self.instrument = instrument
        self.import_file = import_file
        self.interface = interface
        self.results = results
        self.log_time = log_time

    def getInstrument(self):
        return self.instrument

    def getImportFile(self):
        return self.import_file

    def getInterface(self):
        return self.interface

    def getResults(self):
        return self.results

    def getLogTime(self):
        return self.log_time


class TestAutoImportLogContent(BaseTestCase):
    """The migrated AutoImportLog is a Dexterity content
    """

    def setUp(self):
        super(TestAutoImportLogContent, self).setUp()
        setRoles(self.portal, TEST_USER_ID, ["LabManager", "Manager"])
        instruments = self.portal.bika_setup.bika_instruments
        self.instrument = api.create(
            instruments, "Instrument", title="Test Instrument")
        self.log = api.create(self.instrument, "AutoImportLog")

    def test_creation_uses_dexterity(self):
        self.assertTrue(api.is_dexterity_content(self.log))
        self.assertIsInstance(self.log, AutoImportLog)
        self.assertTrue(IAutoImportLog.providedBy(self.log))

    def test_is_contained_in_the_instrument(self):
        self.assertEqual(api.get_parent(self.log), self.instrument)
        self.assertEqual(api.get_portal_type(self.log), "AutoImportLog")

    def test_id_is_generated_by_the_id_server(self):
        self.assertTrue(self.log.getId().startswith("autoimportlog-"))

    def test_field_defaults(self):
        self.assertEqual(self.log.getImportFile(), u"")
        self.assertEqual(self.log.getInterface(), u"")
        self.assertEqual(self.log.getResults(), u"")
        self.assertIsNone(self.log.getLogTime())
        self.assertIsNone(self.log.getInstrument())

    def test_field_accessors(self):
        self.log.setImportFile("import1.csv")
        self.log.setInterface("generic.two_dimension")
        self.log.setResults(u"line 1\nline 2")
        self.log.setLogTime("2024-01-02 03:04:05")

        self.assertEqual(self.log.getImportFile(), u"import1.csv")
        self.assertEqual(self.log.getInterface(), u"generic.two_dimension")
        self.assertEqual(self.log.getResults(), u"line 1\nline 2")
        self.assertEqual(self.log.getLogTime().year, 2024)
        self.assertIsNotNone(self.log.getLogTime().tzinfo)

    def test_text_values_are_stored_as_unicode(self):
        self.log.setImportFile(u"Daten \u00fc.csv")
        self.log.setInterface(u"Schnittstelle \u00fc")
        self.log.setResults(u"Ergebnis \u00fc")

        self.assertEqual(self.log.getImportFile(), u"Daten \u00fc.csv")
        self.assertEqual(self.log.getInterface(), u"Schnittstelle \u00fc")
        self.assertEqual(self.log.getResults(), u"Ergebnis \u00fc")

    def test_instrument_accessors(self):
        self.assertIsNone(self.log.getInstrumentUID())
        self.assertIsNone(self.log.getInstrumentTitle())
        self.assertIsNone(self.log.getInstrumentUrl())

        self.log.setInstrument(self.instrument)

        self.assertEqual(self.log.getInstrument(), self.instrument)
        self.assertEqual(self.log.getInstrumentUID(), self.instrument.UID())
        self.assertEqual(self.log.getInstrumentTitle(), u"Test Instrument")
        self.assertEqual(
            self.log.getInstrumentUrl(), self.instrument.absolute_url_path())

    def test_catalog_registration(self):
        catalogs = [catalog.id for catalog in api.get_catalogs_for(self.log)]
        self.assertEqual(catalogs, [AUTOIMPORTLOG_CATALOG])

    def test_catalog_index_and_metadata(self):
        self.log.setInstrument(self.instrument)
        self.log.setImportFile("import1.csv")
        self.log.setInterface("generic.two_dimension")
        self.log.setResults(u"line 1")
        self.log.setLogTime("2024-01-02 03:04:05")
        self.log.reindexObject()

        catalog = api.get_tool(AUTOIMPORTLOG_CATALOG)
        brains = catalog(
            portal_type="AutoImportLog",
            getInstrumentUID=self.instrument.UID())
        self.assertEqual([api.get_object(brain) for brain in brains], [self.log])

        brain = catalog(UID=api.get_uid(self.log))[0]
        self.assertEqual(brain.getInstrumentTitle, u"Test Instrument")
        self.assertEqual(
            brain.getInstrumentUrl, self.instrument.absolute_url_path())
        self.assertEqual(brain.getResults, u"line 1")
        self.assertIsNotNone(brain.getLogTime)

    def test_fti_keeps_the_add_permission(self):
        fti = api.get_fti("AutoImportLog")
        self.assertTrue(fti.global_allow)
        self.assertEqual(
            fti.add_permission,
            "senaite.core.permissions.AddAutoImportLog")
        self.assertEqual(
            fti.klass, "senaite.core.content.autoimportlog.AutoImportLog")


class TestMigrateAutoImportLogFields(BaseTestCase):
    """The upgrade step copies the AT values into the DX fields
    """

    def setUp(self):
        super(TestMigrateAutoImportLogFields, self).setUp()
        setRoles(self.portal, TEST_USER_ID, ["LabManager", "Manager"])
        instruments = self.portal.bika_setup.bika_instruments
        self.instrument = api.create(
            instruments, "Instrument", title="Test Instrument")

    def create_target(self):
        return api.create(self.instrument, "AutoImportLog")

    def test_fields_are_copied(self):
        target = self.create_target()
        src = DummyATSource(
            instrument=self.instrument,
            import_file="import1.csv",
            interface="generic.two_dimension",
            results=u"line 1\nline 2",
            log_time=DateTime("2024-01-02 03:04:05"),
        )

        migrate_autoimportlog_fields(src, target)

        self.assertEqual(target.getImportFile(), u"import1.csv")
        self.assertEqual(target.getInterface(), u"generic.two_dimension")
        self.assertEqual(target.getResults(), u"line 1\nline 2")
        self.assertEqual(target.getInstrument(), self.instrument)
        self.assertEqual(target.getLogTime().year, 2024)
        self.assertIsNotNone(target.getLogTime().tzinfo)
        self.assertEqual(target.title, u"")
        self.assertEqual(target.description, u"")

    def test_text_values_are_converted_to_unicode(self):
        target = self.create_target()
        src = DummyATSource(
            import_file="Daten \xc3\xbc.csv",
            interface="Schnittstelle \xc3\xbc",
            results="Ergebnis \xc3\xbc",
        )

        migrate_autoimportlog_fields(src, target)

        self.assertEqual(target.getImportFile(), u"Daten \u00fc.csv")
        self.assertEqual(target.getInterface(), u"Schnittstelle \u00fc")
        self.assertEqual(target.getResults(), u"Ergebnis \u00fc")

    def test_empty_values_are_safe(self):
        target = self.create_target()

        migrate_autoimportlog_fields(DummyATSource(), target)

        self.assertEqual(target.getImportFile(), u"")
        self.assertEqual(target.getInterface(), u"")
        self.assertEqual(target.getResults(), u"")
        self.assertIsNone(target.getInstrument())
        self.assertIsNone(target.getLogTime())


def test_suite():
    suite = unittest.TestSuite()
    suite.addTest(unittest.makeSuite(TestAutoImportLogContent))
    suite.addTest(unittest.makeSuite(TestMigrateAutoImportLogFields))
    return suite
