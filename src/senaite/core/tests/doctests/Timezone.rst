Timezone handling
-----------------

SENAITE takes the timezone for all date and time values from the server
process, which is the `TZ` variable of the environment. This test writes down
how dates are read, stored and displayed for servers in different timezones.

Some of the results below are not the desired ones. They are marked as such
and kept here on purpose, so that a change of the behavior shows up in this
test.

Running this test from the buildout directory::

    bin/test test_textual_doctests -t Timezone


Test Setup
..........

Imports:

    >>> import os
    >>> import sys
    >>> import time
    >>> from datetime import datetime

    >>> import pytz
    >>> from bika.lims import api
    >>> from DateTime import DateTime
    >>> from plone import api as ploneapi
    >>> from senaite.core.api import dtime
    >>> from senaite.core.z3cform.widgets.datetimewidget import to_datetime

Define some variables:

    >>> DATETIME = "%Y-%m-%d %H:%M"
    >>> DATE = "%Y-%m-%d"

`DateTime` reads the timezone of the server once on import. To change the
timezone of the running process, the values kept by the module need to be
refreshed as well:

    >>> DT_MODULE = sys.modules["DateTime.DateTime"]

    >>> def refresh_server_timezone():
    ...     time.tzset()
    ...     for key in ("tzname", "timezone", "altzone", "daylight"):
    ...         setattr(DT_MODULE, key, getattr(time, key))
    ...     zone0 = DT_MODULE._findLocalTimeZoneName(0)
    ...     zone1 = DT_MODULE._findLocalTimeZoneName(1)
    ...     DT_MODULE._localzone0 = zone0
    ...     DT_MODULE._localzone1 = zone1
    ...     DT_MODULE._multipleZones = zone0 != zone1

    >>> def set_server_timezone(name):
    ...     os.environ["TZ"] = name
    ...     refresh_server_timezone()

Remember the timezone of the process and the default timezone of the site to
restore them at the end of this test:

    >>> TZ_ORIGINAL = os.environ.get("TZ")
    >>> SITE_TZ_ORIGINAL = api.get_registry_record("plone.portal_timezone")

Functions to display a date the way the listings and views do:

    >>> def localized(dt):
    ...     return dtime.to_localized_time(dt, long_format=True)

    >>> def formatted(dt, fmt=DATETIME):
    ...     return dtime.date_to_string(dt, fmt)


The timezone of the server
..........................

The timezone is read from the `TZ` variable of the environment:

    >>> set_server_timezone("Europe/Berlin")
    >>> dtime.get_os_timezone()
    'Europe/Berlin'

    >>> set_server_timezone("America/New_York")
    >>> dtime.get_os_timezone()
    'America/New_York'

The default timezone of the site and the timezone of the user have no effect.
A point in time is displayed in the timezone of the server, no matter what is
set there:

    >>> set_server_timezone("Europe/Berlin")
    >>> instant = DateTime("2026/12/16 10:00 UTC")

    >>> localized(instant)
    '2026-12-16 11:00'

    >>> ploneapi.portal.set_registry_record(
    ...     "plone.portal_timezone", "Asia/Tokyo")
    >>> localized(instant)
    '2026-12-16 11:00'

    >>> user = ploneapi.user.get_current()
    >>> user.setMemberProperties({"timezone": "America/New_York"})
    >>> user.getProperty("timezone")
    'America/New_York'
    >>> localized(instant)
    '2026-12-16 11:00'


Display of a point in time
..........................

The same point in time is displayed in the local time of the server:

    >>> instant = DateTime("2026/12/16 10:00 UTC")

    >>> set_server_timezone("UTC")
    >>> localized(instant)
    '2026-12-16 10:00'

    >>> set_server_timezone("Europe/Berlin")
    >>> localized(instant)
    '2026-12-16 11:00'

    >>> set_server_timezone("America/New_York")
    >>> localized(instant)
    '2026-12-16 05:00'

    >>> set_server_timezone("Asia/Kolkata")
    >>> localized(instant)
    '2026-12-16 15:30'

Daylight saving time is respected:

    >>> set_server_timezone("Europe/Berlin")
    >>> localized(DateTime("2026/06/16 10:00 UTC"))
    '2026-06-16 12:00'

This holds for `DateTime` objects, also if they carry another timezone:

    >>> pacific = DateTime("2026/12/16 23:30 US/Pacific")
    >>> localized(pacific)
    '2026-12-17 08:30'
    >>> formatted(pacific)
    '2026-12-17 08:30'

It does not hold for `datetime` objects that are formatted directly. These
keep the timezone they were stored with (not desired):

    >>> pacific_dt = dtime.to_dt(pacific)
    >>> localized(pacific_dt)
    '2026-12-17 08:30'
    >>> formatted(pacific_dt)
    '2026-12-16 23:30'


Input of a date and time without timezone
.........................................

A date and time entered in a form is taken as local time of the server:

    >>> set_server_timezone("Europe/Berlin")
    >>> form = to_datetime(
    ...     "2026-12-16 10:00", timezone=dtime.get_os_timezone())
    >>> form.isoformat()
    '2026-12-16T10:00:00+01:00'
    >>> localized(form)
    '2026-12-16 10:00'

    >>> set_server_timezone("America/New_York")
    >>> form = to_datetime(
    ...     "2026-12-16 10:00", timezone=dtime.get_os_timezone())
    >>> form.isoformat()
    '2026-12-16T10:00:00-05:00'
    >>> localized(form)
    '2026-12-16 10:00'

The same text converted with the datetime API, as it happens for values coming
from the JSON API or an import, is taken as UTC and is therefore displayed
with another time (not desired):

    >>> set_server_timezone("Europe/Berlin")
    >>> converted = dtime.to_dt("2026-12-16 10:00")
    >>> converted.isoformat()
    '2026-12-16T10:00:00+00:00'
    >>> localized(converted)
    '2026-12-16 11:00'

    >>> set_server_timezone("America/New_York")
    >>> localized(dtime.to_dt("2026-12-16 10:00"))
    '2026-12-16 05:00'

This depends on the notation of the date. With slashes, the text is taken as
local time of the server:

    >>> set_server_timezone("Europe/Berlin")
    >>> localized(dtime.to_dt("2026/12/16 10:00"))
    '2026-12-16 10:00'


Input of a date without time
............................

A date without time is taken as midnight UTC. East of UTC, the date is
displayed as entered:

    >>> set_server_timezone("Europe/Berlin")
    >>> formatted(dtime.to_DT("2026-12-16"), DATE)
    '2026-12-16'

    >>> set_server_timezone("Asia/Kolkata")
    >>> formatted(dtime.to_DT("2026-12-16"), DATE)
    '2026-12-16'

West of UTC, the date is displayed as the day before (not desired):

    >>> set_server_timezone("America/New_York")
    >>> formatted(dtime.to_DT("2026-12-16"), DATE)
    '2026-12-15'

With slashes, the date is taken as midnight of the server and displayed as
entered:

    >>> formatted(dtime.to_DT("2026/12/16"), DATE)
    '2026-12-16'


The timezone of a date
......................

The timezone of a `DateTime` object is returned as a zone with a fixed offset
to UTC. The zone of the server gets lost:

    >>> set_server_timezone("Europe/Berlin")
    >>> dtime.get_timezone(DateTime("2026/12/16 10:00"))
    'Etc/GMT-1'
    >>> dtime.get_timezone(DateTime("2026/06/16 10:00"))
    'Etc/GMT-2'

Offsets that are not full hours are cut (not desired). India is 5:30 hours
ahead of UTC:

    >>> set_server_timezone("Asia/Kolkata")
    >>> DateTime("2026/12/16 10:00").timezone()
    'GMT+0530'
    >>> dtime.get_timezone(DateTime("2026/12/16 10:00"))
    'Etc/GMT-5'


The current date and time
.........................

Function to compare the current date and time of the datetime API with the
one of the timezone of the server:

    >>> def get_expected_now():
    ...     zone = pytz.timezone(dtime.get_os_timezone())
    ...     return datetime.now(zone)

    >>> def has_expected_offset(dt):
    ...     return dt.utcoffset() == get_expected_now().utcoffset()

    >>> def is_expected_instant(dt):
    ...     delta = get_expected_now() - dt
    ...     return abs(delta.total_seconds()) < 5

The current date and time is correct for a server with an offset of full
hours to UTC:

    >>> set_server_timezone("Europe/Berlin")
    >>> now = dtime.now()
    >>> has_expected_offset(now)
    True
    >>> is_expected_instant(now)
    True

    >>> set_server_timezone("UTC")
    >>> now = dtime.now()
    >>> has_expected_offset(now)
    True
    >>> is_expected_instant(now)
    True

For a server in India, the point in time is right, but the local time is 30
minutes behind (not desired):

    >>> set_server_timezone("Asia/Kolkata")
    >>> now = dtime.now()
    >>> is_expected_instant(now)
    True
    >>> has_expected_offset(now)
    False
    >>> now.utcoffset().total_seconds() / 3600
    5.0

For a server in New York, the offset to UTC is the local mean time of the
city instead of the one of the timezone, and the point in time is 4 minutes
off (not desired):

    >>> set_server_timezone("America/New_York")
    >>> now = dtime.now()
    >>> has_expected_offset(now)
    False
    >>> is_expected_instant(now)
    False
    >>> str(now.utcoffset())
    '-1 day, 19:04:00'


Restore the timezone
....................

Restore the timezone of the process and the default timezone of the site:

    >>> if TZ_ORIGINAL is None:
    ...     del os.environ["TZ"]
    ... else:
    ...     os.environ["TZ"] = TZ_ORIGINAL
    >>> refresh_server_timezone()

    >>> ploneapi.portal.set_registry_record(
    ...     "plone.portal_timezone", SITE_TZ_ORIGINAL)
