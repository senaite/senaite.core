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

from AccessControl import ClassSecurityInfo
from bika.lims import api
from bika.lims import senaiteMessageFactory as _
from plone.autoform import directives
from plone.supermodel import model
from Products.CMFCore import permissions
from senaite.core.catalog import AUTOIMPORTLOG_CATALOG
from senaite.core.catalog import SETUP_CATALOG
from senaite.core.content.base import Item
from senaite.core.interfaces import IAutoImportLog
from senaite.core.schema import DatetimeField
from senaite.core.schema import UIDReferenceField
from senaite.core.z3cform.widgets.datetimewidget import DatetimeWidgetFactory
from senaite.core.z3cform.widgets.uidreference import UIDReferenceWidgetFactory
from zope import schema
from zope.interface import implementer


class IAutoImportLogSchema(model.Schema):
    """Auto Import Log schema
    """

    import_file = schema.TextLine(
        title=_(
            u"label_autoimportlog_import_file",
            default=u"Imported File"),
        description=_(
            u"description_autoimportlog_import_file",
            default=u"The file the results were imported from"),
        required=False,
        default=u"",
    )

    directives.widget(
        "instrument",
        UIDReferenceWidgetFactory,
        catalog=SETUP_CATALOG,
        query={
            "portal_type": "Instrument",
            "is_active": True,
            "sort_on": "sortable_title",
            "sort_order": "ascending",
        },
    )
    instrument = UIDReferenceField(
        title=_(
            u"label_autoimportlog_instrument",
            default=u"Instrument"),
        description=_(
            u"description_autoimportlog_instrument",
            default=u"Assign the instrument for this log"),
        allowed_types=("Instrument",),
        multi_valued=False,
        required=False,
        default=None,
    )

    interface = schema.TextLine(
        title=_(
            u"label_autoimportlog_interface",
            default=u"Interface"),
        description=_(
            u"description_autoimportlog_interface",
            default=u"The import interface of the results"),
        required=False,
        default=u"",
    )

    results = schema.Text(
        title=_(
            u"label_autoimportlog_results",
            default=u"Results"),
        description=_(
            u"description_autoimportlog_results",
            default=u"The logged results"),
        required=False,
        default=u"",
    )

    directives.widget("log_time", DatetimeWidgetFactory)
    log_time = DatetimeField(
        title=_(
            u"label_autoimportlog_logtime",
            default=u"Log Time"),
        description=_(
            u"description_autoimportlog_logtime",
            default=u"The date and time when the log was created"),
        required=False,
        default=None,
    )


@implementer(IAutoImportLog, IAutoImportLogSchema)
class AutoImportLog(Item):
    """Information about an automated results import
    """
    # Catalogs where this type will be catalogued
    _catalogs = [AUTOIMPORTLOG_CATALOG]

    security = ClassSecurityInfo()

    @security.protected(permissions.View)
    def getImportFile(self):
        accessor = self.accessor("import_file")
        return accessor(self) or u""

    @security.protected(permissions.ModifyPortalContent)
    def setImportFile(self, value):
        mutator = self.mutator("import_file")
        mutator(self, api.safe_unicode(value))

    # BBB: AT schema field property
    ImportFile = property(getImportFile, setImportFile)

    @security.protected(permissions.View)
    def getInstrument(self):
        accessor = self.accessor("instrument")
        return accessor(self)

    @security.protected(permissions.ModifyPortalContent)
    def setInstrument(self, value):
        mutator = self.mutator("instrument")
        mutator(self, value)

    # BBB: AT schema field property
    Instrument = property(getInstrument, setInstrument)

    @security.protected(permissions.View)
    def getInstrumentUID(self):
        instrument = self.getInstrument()
        if instrument:
            return api.get_uid(instrument)
        return None

    @security.protected(permissions.View)
    def getInstrumentTitle(self):
        instrument = self.getInstrument()
        if instrument:
            return instrument.Title()
        return None

    @security.protected(permissions.View)
    def getInstrumentUrl(self):
        instrument = self.getInstrument()
        if instrument:
            return instrument.absolute_url_path()
        return None

    @security.protected(permissions.View)
    def getInterface(self):
        accessor = self.accessor("interface")
        return accessor(self) or u""

    @security.protected(permissions.ModifyPortalContent)
    def setInterface(self, value):
        mutator = self.mutator("interface")
        mutator(self, api.safe_unicode(value))

    # BBB: AT schema field property
    Interface = property(getInterface, setInterface)

    @security.protected(permissions.View)
    def getResults(self):
        accessor = self.accessor("results")
        return accessor(self) or u""

    @security.protected(permissions.ModifyPortalContent)
    def setResults(self, value):
        mutator = self.mutator("results")
        mutator(self, api.safe_unicode(value))

    # BBB: AT schema field property
    Results = property(getResults, setResults)

    @security.protected(permissions.View)
    def getLogTime(self):
        accessor = self.accessor("log_time")
        return accessor(self)

    @security.protected(permissions.ModifyPortalContent)
    def setLogTime(self, value):
        mutator = self.mutator("log_time")
        mutator(self, value)

    # BBB: AT schema field property
    LogTime = property(getLogTime, setLogTime)
