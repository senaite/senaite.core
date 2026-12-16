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

from bika.lims import senaiteMessageFactory as _
from plone.app.registry.browser.controlpanel import ControlPanelFormWrapper
from plone.app.registry.browser.controlpanel import RegistryEditForm
from plone.z3cform import layout
from Products.Five.browser.pagetemplatefile import ViewPageTemplateFile
from senaite.core.api import dtime
from senaite.core.registry.schema import ITimezoneRegistry


class TimezoneControlPanelForm(RegistryEditForm):
    """Timezone of the laboratory, kept in the record `senaite.timezone`
    """
    schema = ITimezoneRegistry
    schema_prefix = "senaite"
    label = _("label_timezone_controlpanel", default=u"Timezone")


class TimezoneControlPanelFormWrapper(ControlPanelFormWrapper):
    """Layout of the control panel, with the timezones in use and the notes
    for a laboratory that holds data already
    """
    index = ViewPageTemplateFile("templates/timezone.pt")

    def get_server_timezone(self):
        """Returns the timezone of the server
        """
        return dtime.get_os_timezone()

    def get_laboratory_timezone(self):
        """Returns the timezone in use for the laboratory
        """
        return dtime.get_default_timezone()

    def is_server_timezone_used(self):
        """Checks if the laboratory follows the timezone of the server
        """
        return dtime.get_registry_timezone() is None


TimezoneControlPanelView = layout.wrap_form(
    TimezoneControlPanelForm, TimezoneControlPanelFormWrapper)
