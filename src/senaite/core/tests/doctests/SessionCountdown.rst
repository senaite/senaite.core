Countdown of the automatic log-off
----------------------------------

The toolbar shows how long the user may stay idle before the automatic
log-off, and the countdown renews the session cookie on user input through
the `refresh` URL of `plone.session`. The script is started by the element
the toolbar renders, and only for the users the session cookie of the site
signed in.

Running this test from the buildout directory:

    bin/test test_textual_doctests -t SessionCountdown


Test Setup
..........

Needed Imports:

    >>> from bika.lims import api
    >>> from plone.app.testing import login
    >>> from plone.app.testing import logout
    >>> from plone.app.testing import SITE_OWNER_NAME
    >>> from plone.app.testing import TEST_USER_NAME
    >>> from senaite.core.interfaces import ISenaiteCore
    >>> from zope.component import getMultiAdapter
    >>> from zope.interface import alsoProvides
    >>> from zope.viewlet.interfaces import IViewletManager

Variables:

    >>> portal = self.portal
    >>> request = self.request
    >>> senaite_setup = api.get_senaite_setup()
    >>> session = portal.acl_users.session
    >>> alsoProvides(request, ISenaiteCore)
    >>> view = api.get_view("plone_context_state", context=portal)
    >>> toolbar = getMultiAdapter(
    ...     (portal, request, view), IViewletManager, name="plone.toolbar")


Signed in with the session cookie
.................................

With an automatic log-off of 30 minutes, a user of the site that sends the
session cookie gets a countdown of 30 minutes:

    >>> senaite_setup.setAutoLogOff(30)
    >>> request.cookies[session.cookie_name] = "ticket"
    >>> toolbar.get_session_timeout()
    1800

The countdown renews the session through the `refresh` URL of the plugin:

    >>> toolbar.get_session_refresh_url() == session.absolute_url() + "/refresh"
    True


No countdown
............

A user that does not send the session cookie, e.g. with basic
authentication, is not logged off by the plugin:

    >>> del request.cookies[session.cookie_name]
    >>> toolbar.get_session_timeout()
    0

    >>> request.cookies[session.cookie_name] = "ticket"

Nor is a user of the Zope root, whose user folder has no session plugin:

    >>> login(self.layer["app"], SITE_OWNER_NAME)
    >>> toolbar.get_session_timeout()
    0

An anonymous user may still send an expired cookie, e.g. on the login page
the countdown sends it to. Counting down there would send it to the login
page over and over:

    >>> logout()
    >>> toolbar.get_session_timeout()
    0

    >>> login(portal, TEST_USER_NAME)

A `refresh_interval` below zero turns off the renewal in the plugin, so the
countdown could not keep the session alive:

    >>> interval = session.refresh_interval
    >>> session.refresh_interval = -1
    >>> toolbar.get_session_timeout()
    0

    >>> session.refresh_interval = interval

Nothing is counted down when the automatic log-off is disabled:

    >>> senaite_setup.setAutoLogOff(0)
    >>> toolbar.get_session_timeout()
    0
