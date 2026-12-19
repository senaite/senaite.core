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

    >>> import calendar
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

    >>> BERLIN = "Europe/Berlin"
    >>> NEW_YORK = "America/New_York"
    >>> KOLKATA = "Asia/Kolkata"
    >>> UTC = "UTC"


The timezone of the server in this test
.......................................

`DateTime` reads the timezone of the server once on import. To run code for a
server in another timezone, it is therefore not enough to set the `TZ`
variable. The values kept by the `time` and the `DateTime` module need to be
refreshed as well:

    >>> DT_MODULE = sys.modules["DateTime.DateTime"]
    >>> TIME_KEYS = ("tzname", "timezone", "altzone", "daylight")
    >>> ZONE_KEYS = ("_localzone0", "_localzone1", "_multipleZones")

    >>> def set_server_timezone(name):
    ...     os.environ["TZ"] = name
    ...     time.tzset()
    ...     for key in TIME_KEYS:
    ...         setattr(DT_MODULE, key, getattr(time, key))
    ...     zone0 = DT_MODULE._findLocalTimeZoneName(0)
    ...     zone1 = DT_MODULE._findLocalTimeZoneName(1)
    ...     DT_MODULE._localzone0 = zone0
    ...     DT_MODULE._localzone1 = zone1
    ...     DT_MODULE._multipleZones = zone0 != zone1

The timezone of the process is shared with all other tests. Therefore, it is
only changed for a single call and put back right after to exactly the state
it had before:

    >>> def get_timezone_state():
    ...     return {
    ...         "TZ": os.environ.get("TZ"),
    ...         "time": [getattr(time, key) for key in TIME_KEYS],
    ...         "DateTime": [getattr(DT_MODULE, key)
    ...                      for key in TIME_KEYS + ZONE_KEYS],
    ...     }

    >>> def set_timezone_state(state):
    ...     if state["TZ"] is None:
    ...         os.environ.pop("TZ", None)
    ...     else:
    ...         os.environ["TZ"] = state["TZ"]
    ...     time.tzset()
    ...     for key, value in zip(TIME_KEYS, state["time"]):
    ...         setattr(time, key, value)
    ...     for key, value in zip(TIME_KEYS + ZONE_KEYS, state["DateTime"]):
    ...         setattr(DT_MODULE, key, value)

    >>> def on_server(name, func, *args):
    ...     state = get_timezone_state()
    ...     set_server_timezone(name)
    ...     try:
    ...         return func(*args)
    ...     finally:
    ...         set_timezone_state(state)

    >>> STATE_ORIGINAL = get_timezone_state()

Functions to display a date the way the listings and views do:

    >>> def localized(dt):
    ...     return dtime.to_localized_time(dt, long_format=True)

    >>> def formatted(dt, fmt=DATETIME):
    ...     return dtime.date_to_string(dt, fmt)


The timezone of the server
..........................

The timezone is read from the `TZ` variable of the environment:

    >>> on_server(BERLIN, dtime.get_os_timezone)
    'Europe/Berlin'

    >>> on_server(NEW_YORK, dtime.get_os_timezone)
    'America/New_York'

The default timezone of the site and the timezone of the user have no effect.
A point in time is displayed in the timezone of the server, no matter what is
set there:

    >>> instant = DateTime("2026/12/16 10:00 UTC")

    >>> on_server(BERLIN, localized, instant)
    '2026-12-16 11:00'

    >>> SITE_TZ_ORIGINAL = api.get_registry_record("plone.portal_timezone")
    >>> ploneapi.portal.set_registry_record(
    ...     "plone.portal_timezone", "Asia/Tokyo")
    >>> on_server(BERLIN, localized, instant)
    '2026-12-16 11:00'

    >>> user = ploneapi.user.get_current()
    >>> USER_TZ_ORIGINAL = user.getProperty("timezone")
    >>> user.setMemberProperties({"timezone": "America/New_York"})
    >>> user.getProperty("timezone")
    'America/New_York'
    >>> on_server(BERLIN, localized, instant)
    '2026-12-16 11:00'

    >>> ploneapi.portal.set_registry_record(
    ...     "plone.portal_timezone", SITE_TZ_ORIGINAL)
    >>> user.setMemberProperties({"timezone": USER_TZ_ORIGINAL})


Display of a point in time
..........................

The same point in time is displayed in the local time of the server:

    >>> instant = DateTime("2026/12/16 10:00 UTC")

    >>> on_server(UTC, localized, instant)
    '2026-12-16 10:00'

    >>> on_server(BERLIN, localized, instant)
    '2026-12-16 11:00'

    >>> on_server(NEW_YORK, localized, instant)
    '2026-12-16 05:00'

    >>> on_server(KOLKATA, localized, instant)
    '2026-12-16 15:30'

Daylight saving time is respected:

    >>> on_server(BERLIN, localized, DateTime("2026/06/16 10:00 UTC"))
    '2026-06-16 12:00'

This holds for `DateTime` objects, also if they carry another timezone:

    >>> pacific = DateTime("2026/12/16 23:30 US/Pacific")
    >>> on_server(BERLIN, localized, pacific)
    '2026-12-17 08:30'

    >>> on_server(BERLIN, formatted, pacific)
    '2026-12-17 08:30'

It does not hold for `datetime` objects that are formatted directly. These
keep the timezone they were stored with (not desired):

    >>> pacific_dt = dtime.to_dt(pacific)
    >>> on_server(BERLIN, localized, pacific_dt)
    '2026-12-17 08:30'

    >>> on_server(BERLIN, formatted, pacific_dt)
    '2026-12-16 23:30'


Input of a date and time without timezone
.........................................

Function to read a date and time the way a form does and to return the stored
and the displayed value:

    >>> def from_form(value):
    ...     dt = to_datetime(value, timezone=dtime.get_os_timezone())
    ...     return dt.isoformat(), localized(dt)

A date and time entered in a form is taken as local time of the server:

    >>> on_server(BERLIN, from_form, "2026-12-16 10:00")
    ('2026-12-16T10:00:00+01:00', '2026-12-16 10:00')

    >>> on_server(NEW_YORK, from_form, "2026-12-16 10:00")
    ('2026-12-16T10:00:00-05:00', '2026-12-16 10:00')

Function to convert a date and time with the datetime API, as it happens for
values coming from the JSON API or an import:

    >>> def from_api(value):
    ...     dt = dtime.to_dt(value)
    ...     return dt.isoformat(), localized(dt)

The same text is taken as UTC there and is therefore displayed with another
time (not desired):

    >>> on_server(BERLIN, from_api, "2026-12-16 10:00")
    ('2026-12-16T10:00:00+00:00', '2026-12-16 11:00')

    >>> on_server(NEW_YORK, from_api, "2026-12-16 10:00")
    ('2026-12-16T10:00:00+00:00', '2026-12-16 05:00')

This depends on the notation of the date. With slashes, the text is taken as
local time of the server:

    >>> on_server(BERLIN, from_api, "2026/12/16 10:00")
    ('2026-12-16T10:00:00+01:00', '2026-12-16 10:00')


Input of a date without time
............................

    >>> def date_from_api(value):
    ...     return formatted(dtime.to_DT(value), DATE)

A date without time is taken as midnight UTC. East of UTC, the date is
displayed as entered:

    >>> on_server(BERLIN, date_from_api, "2026-12-16")
    '2026-12-16'

    >>> on_server(KOLKATA, date_from_api, "2026-12-16")
    '2026-12-16'

West of UTC, the date is displayed as the day before (not desired):

    >>> on_server(NEW_YORK, date_from_api, "2026-12-16")
    '2026-12-15'

With slashes, the date is taken as midnight of the server and displayed as
entered:

    >>> on_server(NEW_YORK, date_from_api, "2026/12/16")
    '2026-12-16'


The timezone of a date
......................

Function to get the timezone of a date given in the local time of the server,
as `DateTime` and the datetime API return it:

    >>> def get_timezones(value):
    ...     dt = DateTime(value)
    ...     return dt.timezone(), dtime.get_timezone(dt)

The timezone of a `DateTime` object is returned as a zone with a fixed offset
to UTC. The zone of the server gets lost:

    >>> on_server(BERLIN, get_timezones, "2026/12/16 10:00")
    ('GMT+1', 'Etc/GMT-1')

    >>> on_server(BERLIN, get_timezones, "2026/06/16 10:00")
    ('GMT+2', 'Etc/GMT-2')

There are no such zones for offsets that are not full hours. India is 5:30
hours ahead of UTC, and the timezone of the server is returned there:

    >>> on_server(KOLKATA, get_timezones, "2026/12/16 10:00")
    ('GMT+0530', 'Asia/Kolkata')

Offsets that are not full hours are cut (not desired). India is 5:30 hours
ahead of UTC:

    >>> on_server(KOLKATA, get_timezones, "2026/12/16 10:00")
    ('GMT+0530', 'Etc/GMT-5')


The current date and time
.........................

The current date and time is the current `DateTime` of the server, converted
to a `datetime`:

    >>> def is_now_timezone_aware():
    ...     return dtime.is_timezone_aware(dtime.now())

    >>> on_server(BERLIN, is_now_timezone_aware)
    True

The result depends on the season. Therefore, fixed points in time are
converted in the same way here. They are given in UTC:

    >>> WINTER = (2026, 12, 16, 15, 0, 0)
    >>> SUMMER = (2026, 6, 16, 15, 0, 0)

    >>> def to_server_dt(utc):
    ...     timestamp = float(calendar.timegm(utc))
    ...     dt = dtime.to_dt(DateTime(timestamp))
    ...     is_same_instant = dt == pytz.UTC.localize(datetime(*utc))
    ...     return dt.isoformat(), is_same_instant

This is correct for a server with an offset of full hours to UTC, in winter
and in summer:

    >>> on_server(BERLIN, to_server_dt, WINTER)
    ('2026-12-16T16:00:00+01:00', True)

    >>> on_server(BERLIN, to_server_dt, SUMMER)
    ('2026-06-16T17:00:00+02:00', True)

    >>> on_server(UTC, to_server_dt, WINTER)
    ('2026-12-16T15:00:00+00:00', True)

This is also correct for a server with an offset to UTC that is not in full
hours:

    >>> on_server(KOLKATA, to_server_dt, WINTER)
    ('2026-12-16T20:30:00+05:30', True)

And for a server in a timezone that `DateTime` knows by name, like
`US/Eastern`:

    >>> on_server(NEW_YORK, to_server_dt, WINTER)
    ('2026-12-16T10:00:00-05:00', True)

    >>> on_server(NEW_YORK, to_server_dt, SUMMER)
    ('2026-06-16T11:00:00-04:00', True)

A date and time given in the local time of the server keeps its time:
For a server in India, the point in time is right, but the local time is 30
minutes behind (not desired). It should be 20:30 with an offset of 5:30 hours:

    >>> on_server(KOLKATA, to_server_dt, WINTER)
    ('2026-12-16T20:00:00+05:00', True)

For a date and time given in the local time of the server, it is the other
way round. The local time is kept, but the point in time is 30 minutes off
(not desired):

    >>> def to_local_dt(value):
    ...     return dtime.to_dt(DateTime(value)).isoformat()

    >>> on_server(BERLIN, to_local_dt, "2026/12/16 10:00")
    '2026-12-16T10:00:00+01:00'

    >>> on_server(KOLKATA, to_local_dt, "2026/12/16 10:00")
    '2026-12-16T10:00:00+05:30'

    >>> on_server(NEW_YORK, to_local_dt, "2026/12/16 10:00")
    '2026-12-16T10:00:00-05:00'

The offset is also kept for a date and time of a timezone that is not the one
of the server:

    >>> on_server(BERLIN, to_local_dt, "2026/12/16 10:00 GMT+0530")
    '2026-12-16T10:00:00+05:30'

    >>> on_server(KOLKATA, to_local_dt, "2026/12/16 10:00")
    '2026-12-16T10:00:00+05:00'

For a server in New York, the result is correct in summer:

    >>> on_server(NEW_YORK, to_server_dt, SUMMER)
    ('2026-06-16T11:00:00-04:00', True)

In winter, the offset to UTC is the local mean time of the city instead of
the one of the timezone, and the point in time is 4 minutes off (not desired).
It should be 10:00 with an offset of 5 hours:

    >>> on_server(NEW_YORK, to_server_dt, WINTER)
    ('2026-12-16T10:00:00-04:56', False)


The timezone of the process is unchanged
........................................

    >>> get_timezone_state() == STATE_ORIGINAL
    True
