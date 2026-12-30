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
from bika.lims.api.security import check_permission
from plone.app.layout.viewlets.common import PersonalBarViewlet
from plone.app.viewletmanager.manager import OrderedViewletManager
from plone.formwidget.namedfile.converter import b64decode_file
from plone.memoize.instance import memoize
from plone.registry.interfaces import IRegistry
from Products.Five.browser.pagetemplatefile import ViewPageTemplateFile
from senaite.core.browser.globals.sitelogo import get_site_logo
from senaite.core.browser.globals.sitelogo import get_site_logo_version
from senaite.core.browser.viewlets.languageselector import LanguageSelector
from senaite.core.browser.viewlets.sections import GlobalSectionsViewlet
from zope.component import getMultiAdapter
from zope.component import getUtility

LOGO = "/++plone++senaite.core.static/images/senaite.svg"


class ToolbarViewletManager(OrderedViewletManager):
    custom_template = ViewPageTemplateFile("templates/toolbar.pt")

    def base_render(self):
        return super(ToolbarViewletManager, self).render()

    def render(self):
        return self.custom_template()

    @property
    @memoize
    def context_state(self):
        return getMultiAdapter(
            (self.context, self.request),
            name='plone_context_state'
        )

    @property
    @memoize
    def portal(self):
        return self.portal_state.portal()

    @property
    @memoize
    def portal_state(self):
        return getMultiAdapter(
            (self.context, self.request),
            name='plone_portal_state'
        )

    @memoize
    def is_manager(self):
        return check_permission("senaite.core: Manage Bika", self.portal)

    def get_personal_bar(self):
        viewlet = PersonalBarViewlet(
            self.context,
            self.request,
            self.__parent__, self
        )
        viewlet.update()
        return viewlet

    def get_session(self):
        """Returns the plone.session plugin of the site, if any
        """
        return api.get_portal().acl_users.get("session")

    def get_session_timeout(self):
        """Returns the seconds the session cookie of the user lives without
        being renewed, for the countdown of the automatic log-off

        Nothing is counted down (0) when the automatic log-off is disabled,
        when the plugin does not renew the cookie (`refresh_interval` below
        zero), or when the user is not signed in with the session cookie of
        the site: basic authentication, a user of the Zope root, which is
        never logged off, or an anonymous user still sending an expired
        cookie.
        """
        session = self.get_session()
        if session is None:
            return 0
        if session.cookie_name not in self.request.cookies:
            return 0
        if session.refresh_interval < 0:
            return 0
        user = api.get_current_user()
        acl_users = api.get_portal().acl_users
        if acl_users.getUserById(user.getId()) is None:
            return 0
        return api.to_int(session.timeout, default=0)

    def get_session_refresh_url(self):
        """Returns the URL that renews the session cookie
        """
        return "{}/refresh".format(self.get_session().absolute_url())

    def get_toolbar_logo(self):
        """Return the toolbar logo
        """
        portal_url = self.portal_state.portal_url()

        # Try to (gracefully) get the logo from the SENAITE setup
        site_logo = get_site_logo()
        if site_logo:
            filename, data = b64decode_file(site_logo)
            # The version changes the URL when the logo changes, so that the
            # browser does not show the cached logo
            version = get_site_logo_version(site_logo)
            return "{}/@@site-logo/{}?v={}".format(
                portal_url, filename, version)

        # Check if an URL is given in the registry
        registry = getUtility(IRegistry)
        try:
            logo = registry["senaite.toolbar_logo"]
        except (AttributeError, KeyError):
            logo = LOGO
        if not logo:
            logo = LOGO
        return portal_url + logo

    def get_toolbar_styles(self):
        """Return the CSS for the toolbar logo
        """
        # Try to (gracefully) get the logo CSS from the SENAITE setup
        setup = api.get_senaite_setup()
        site_logo_css = setup.getSiteLogoCSS() if setup else None
        if site_logo_css:
            return site_logo_css

        # Fall back to registry
        registry = getUtility(IRegistry)
        try:
            styles = registry["senaite.toolbar_logo_styles"]
        except (AttributeError, KeyError):
            return "height:15px;"
        css = map(lambda style: "{}:{};".format(*style), styles.items())
        return " ".join(css)

    def get_lims_setup_url(self):
        portal_url = self.portal_state.portal().absolute_url()
        return "/".join([portal_url, "@@lims-setup"])

    def get_global_sections(self):
        viewlet = GlobalSectionsViewlet(
            self.context,
            self.request,
            self.__parent__, self
        )
        viewlet.update()
        return viewlet

    def get_language_selector(self):
        viewlet = LanguageSelector(
            self.context,
            self.request,
            self.__parent__, self
        )
        viewlet.update()
        return viewlet
