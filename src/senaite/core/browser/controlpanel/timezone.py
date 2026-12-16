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
from senaite.core.api import dtime
from senaite.core.registry.schema import ITimezoneRegistry


class TimezoneControlPanelForm(RegistryEditForm):
    """Timezone of the laboratory, kept in the record `senaite.timezone`
    """
    schema = ITimezoneRegistry
    schema_prefix = "senaite"
    label = _("label_timezone_controlpanel", default=u"Timezone")

    @property
    def description(self):
        return _(
            "description_timezone_controlpanel",
            default=u"The timezone of the server is ${timezone}. It is "
                    u"used as long as no timezone is selected here. "
                    u"Dates without a time are kept at midnight of the "
                    u"timezone in use. For a laboratory that holds data "
                    u"already, select the timezone it worked in so far. "
                    u"With another timezone, these dates can be displayed "
                    u"one day off.",
            mapping={"timezone": dtime.get_os_timezone()})


TimezoneControlPanelView = layout.wrap_form(
    TimezoneControlPanelForm, ControlPanelFormWrapper)
