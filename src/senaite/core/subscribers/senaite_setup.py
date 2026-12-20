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

from bika.lims import api
from senaite.core.permissions import AddWorksheet
from senaite.core.permissions import EditWorksheet
from senaite.core.permissions import ManageWorksheets


def on_senaite_setup_modified(senaite_setup, event):
    """Re-applies the settings from Senaite Setup that have an effect beyond
    the value stored in the field
    """
    update_worksheets_permissions(senaite_setup)
    update_auto_log_off(senaite_setup)


def update_auto_log_off(senaite_setup):
    """Updates the lifetime of the session cookie based on the setting
    'auto_log_off' from Senaite Setup

    The edit form stores the value of the schema field directly into the
    object, without going through the `setAutoLogOff` mutator. The
    plone.session plugin would therefore never hear about a change made from
    the setup view, and the automatic log-off would do nothing at all
    """
    minutes = api.to_int(getattr(senaite_setup, "auto_log_off", 0), default=0)
    if minutes == senaite_setup.getAutoLogOff():
        # the plugin is in step with the setting already
        return

    senaite_setup.setAutoLogOff(minutes)


def update_worksheets_permissions(senaite_setup):
    """Updates the permissions 'Manage Worksheets' and 'Edit Worksheet' based
    on the setting 'restrict_worksheet_management' from Senaite Setup
    """
    roles = ["LabManager", "Manager"]
    restrict = senaite_setup.getRestrictWorksheetManagement()
    if not restrict:
        # LabManagers, Analysts and LabClerks can create and manage worksheets
        roles.extend(["Analyst", "LabClerk"])

    worksheets = api.get_portal().worksheets
    worksheets.manage_permission(AddWorksheet, roles, acquire=1)
    worksheets.manage_permission(ManageWorksheets, roles, acquire=1)
    worksheets.manage_permission(EditWorksheet, roles, acquire=1)
    worksheets.reindexObject()
