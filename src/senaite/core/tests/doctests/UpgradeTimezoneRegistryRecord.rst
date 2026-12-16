Add the timezone of the laboratory on upgrade
---------------------------------------------

The timezone of the laboratory is kept in the registry record
`senaite.timezone`. The upgrade step adds the record to existing sites and
sets it to the timezone of the server, if this one is known for sure.

Running this test from the buildout directory::

    bin/test test_textual_doctests -t UpgradeTimezoneRegistryRecord


Test Setup
..........

Needed imports:

    >>> import os
    >>> from plone.registry.interfaces import IRegistry
    >>> from senaite.core.api import dtime
    >>> from senaite.core.upgrade.v02_07_000 import add_timezone_registry_record
    >>> from senaite.core.upgrade.v02_07_000 import get_known_timezone
    >>> from zope.component import getUtility

Variables:

    >>> portal = self.portal
    >>> setup_tool = portal.portal_setup
    >>> registry = getUtility(IRegistry)
    >>> RECORD = "senaite.timezone"


The timezone of the server
..........................

The timezone of the server is taken from the `TZ` variable of the
environment. Only the name of a known timezone counts:

    >>> get_known_timezone("Europe/Berlin")
    'Europe/Berlin'

    >>> get_known_timezone("UTC")
    'UTC'

Other notations, an empty or a missing variable do not tell the timezone of
the laboratory for sure:

    >>> get_known_timezone("CET-1CEST") is None
    True

    >>> get_known_timezone(":/etc/localtime") is None
    True

    >>> get_known_timezone("") is None
    True

    >>> get_known_timezone(None) is None
    True


Upgrade a site without the record
.................................

Remove the record to get the state of a site before the upgrade:

    >>> del registry.records[RECORD]
    >>> RECORD in registry
    False

The timezone of the system is used in this case:

    >>> dtime.get_default_timezone() == dtime.get_os_timezone()
    True

Run the upgrade step:

    >>> add_timezone_registry_record(setup_tool)
    >>> RECORD in registry
    True

The record holds the timezone of the server, or is empty if this one is not
known for sure:

    >>> registry[RECORD] == get_known_timezone(os.environ.get("TZ"))
    True

In both cases, the timezone of the laboratory is the same as before:

    >>> dtime.get_default_timezone() == dtime.get_os_timezone()
    True


Upgrade a site with a timezone
..............................

A timezone that is set already is kept:

    >>> registry[RECORD] = "Asia/Kolkata"
    >>> add_timezone_registry_record(setup_tool)
    >>> registry[RECORD]
    'Asia/Kolkata'

    >>> dtime.get_default_timezone()
    'Asia/Kolkata'
