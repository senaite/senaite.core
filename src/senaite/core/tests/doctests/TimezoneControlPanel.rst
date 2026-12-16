Timezone control panel
----------------------

The timezone of the laboratory is kept in the registry record
`senaite.timezone`. It is set when the site is created and can be changed in
the timezone control panel of the site setup.

Running this test from the buildout directory::

    bin/test test_textual_doctests -t TimezoneControlPanel


Test Setup
..........

Needed imports:

    >>> from bika.lims import api
    >>> from plone.app.testing import TEST_USER_ID
    >>> from plone.app.testing import setRoles
    >>> from plone.registry.interfaces import IRegistry
    >>> from senaite.core.api import dtime
    >>> from senaite.core.browser.install.view import set_site_timezone
    >>> from zope.component import getUtility

Variables:

    >>> portal = self.portal
    >>> request = self.request
    >>> registry = getUtility(IRegistry)
    >>> RECORD = "senaite.timezone"

    >>> setRoles(portal, TEST_USER_ID, ["Manager"])


The control panel
.................

The control panel is listed in the site setup:

    >>> controlpanel = api.get_tool("portal_controlpanel")
    >>> action = controlpanel.getActionObject(
    ...     "plone-general/senaite.core.timezone")
    >>> action.title
    u'Timezone'

    >>> action.getActionExpression()
    'string:${portal_url}/@@timezone-controlpanel'

The control panel for date and time is hidden, because its timezone settings
are not used:

    >>> action = controlpanel.getActionObject("plone-general/DateAndTime")
    >>> action.getVisibility()
    False

    >>> "@@dateandtime-controlpanel" in [
    ...     a["url"].split("/")[-1]
    ...     for a in controlpanel.enumConfiglets(group="plone-general")]
    False

It tells the timezone of the server, which the laboratory follows as long as
no timezone is selected:

    >>> view = api.get_view("timezone-controlpanel", context=portal)
    >>> html = view()

    >>> view.get_server_timezone() == dtime.get_os_timezone()
    True

    >>> view.get_laboratory_timezone() == dtime.get_os_timezone()
    True

    >>> view.is_server_timezone_used()
    True

    >>> "follows the server" in html
    True

It tells what to consider for a laboratory that holds data already and offers
the known timezones:

    >>> "Laboratories that hold data already" in html
    True

    >>> "Asia/Kolkata" in html
    True

No timezone is selected by default:

    >>> view.form_instance.getContent().timezone is None
    True

The form reads and writes the record `senaite.timezone`:

    >>> registry[RECORD] = "Asia/Kolkata"

    >>> view = api.get_view("timezone-controlpanel", context=portal)
    >>> view.form_instance.getContent().timezone
    'Asia/Kolkata'

    >>> view.form_instance.getContent().timezone = "Europe/Berlin"
    >>> registry[RECORD]
    'Europe/Berlin'

    >>> dtime.get_default_timezone()
    'Europe/Berlin'

The control panel tells the timezone in use:

    >>> view = api.get_view("timezone-controlpanel", context=portal)
    >>> view.get_laboratory_timezone()
    'Europe/Berlin'

    >>> view.is_server_timezone_used()
    False

    >>> "follows the server" in view()
    False


Warning in the site setup
.........................

The overview of the site setup warns as long as no timezone is set for the
laboratory:

    >>> overview = api.get_view("overview-controlpanel", context=portal)
    >>> overview.timezone_warning()
    False

    >>> registry[RECORD] = None
    >>> overview.timezone_warning()
    True

    >>> "@@timezone-controlpanel" in overview()
    True


Timezone of a new site
......................

The timezone selected when the site is created is kept as the timezone of the
laboratory:

    >>> set_site_timezone(portal, "America/New_York")
    True

    >>> registry[RECORD]
    'America/New_York'

    >>> overview.timezone_warning()
    False

Only the name of a known timezone is kept:

    >>> set_site_timezone(portal, "Middle/Earth")
    False

    >>> registry[RECORD]
    'America/New_York'
