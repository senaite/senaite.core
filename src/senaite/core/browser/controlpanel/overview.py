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

import pkg_resources
from bika.lims import api
from Products.CMFPlone.controlpanel.browser.overview import \
    OverviewControlPanel as Base
from Products.Five.browser.pagetemplatefile import ViewPageTemplateFile
from senaite.core.api import dtime

CORE_PACKAGE = "senaite.core"
PACKAGE_PREFIX = "senaite."
DEFAULT_ICON = "gear"

# control panel action id -> icon name
ICONS = {
    "ActionSettings": "list-ul",
    "ContentRules": "code-branch",
    "DateAndTime": "clock",
    "FilterSettings": "filter",
    "LanguageSettings": "language",
    "MailHost": "envelope",
    "Maintenance": "screwdriver-wrench",
    "MarkupSettings": "code",
    "QuickInstaller": "puzzle-piece",
    "SecuritySettings": "shield-halved",
    "UsersGroups": "users",
    "ZMI": "sitemap",
    "errorLog": "bug",
    "plone.app.registry": "sliders",
    "senaite.app.spotlight": "magnifying-glass",
    "senaite.core.registry": "gears",
    "senaite.core.timezone": "earth-europe",
    "senaite.impress": "print",
    "senaite.storage": "box-archive",
}


def is_senaite_package(dist):
    """Checks if the distribution is a SENAITE package
    """
    return dist.project_name.startswith(PACKAGE_PREFIX)


def is_profile_installed(setup, package):
    """Checks if the default profile of the package is installed in the site
    """
    profile = "{}:default".format(package)
    return setup.getLastVersionForProfile(profile) != "unknown"


def sort_key(dist):
    """Puts senaite.core first, the other packages in alphabetical order
    """
    return (dist.project_name != CORE_PACKAGE, dist.project_name)


class OverviewControlPanel(Base):
    template = ViewPageTemplateFile("templates/overview.pt")

    def timezone_warning(self):
        """Returns true if no timezone is set for the laboratory
        """
        return dtime.get_registry_timezone() is None

    def icon_for(self, action):
        """Returns the icon CSS classes for the control panel action
        """
        icon = ICONS.get(action.get("id"), DEFAULT_ICON)
        return "fa-solid fa-fw fa-{}".format(icon)

    def senaite_versions(self):
        """Returns the versions of the SENAITE packages installed in the site
        """
        setup = api.get_tool("portal_setup")
        dists = filter(is_senaite_package, pkg_resources.working_set)
        dists = [dist for dist in dists
                 if is_profile_installed(setup, dist.project_name)]
        return ["{} {}".format(dist.project_name, dist.version)
                for dist in sorted(dists, key=sort_key)]
