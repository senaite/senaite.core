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

import pytz
from Products.CMFPlone.browser.admin import AddPloneSite
from senaite.core.api import dtime


def set_site_timezone(site, timezone):
    """Set the timezone of the laboratory of the site

    :param site: the portal
    :param timezone: pytz/Olson timezone name
    :returns: True if the timezone was set
    """
    registry = site.portal_registry
    if dtime.TIMEZONE_RECORD not in registry:
        return False
    if timezone not in pytz.all_timezones:
        return False
    registry[dtime.TIMEZONE_RECORD] = timezone
    return True


class AddSENAITESite(AddPloneSite):
    # Profiles that are installed by default
    default_extension_profiles = (
        "senaite.lims:default",
    )

    def __call__(self):
        result = super(AddSENAITESite, self).__call__()
        form = self.request.form
        if form.get("form.submitted", False):
            # keep the selected timezone as timezone of the laboratory
            site = self.context[form.get("site_id", "Plone")]
            set_site_timezone(site, form.get("portal_timezone", "UTC"))
        return result
