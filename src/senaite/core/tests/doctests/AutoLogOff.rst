Automatic log-off
-----------------

The "Automatic log-off" setting is the number of minutes a user may stay
**idle** before being logged off. It is stored as the ``timeout`` of the
``plone.session`` plugin, that signs the ``__ac`` authentication cookie.

``plone.session`` validates that cookie but never renews it, so on its own the
timeout is an absolute lifetime counted from login: the user is logged off
while working, and loses whatever was typed into the form. SENAITE renews the
ticket as the request goes through, which is what makes the setting count
idle time.

Running this test from the buildout directory:

    bin/test test_textual_doctests -t AutoLogOff


Test Setup
..........

Needed Imports:

    >>> import binascii
    >>> import time
    >>> from bika.lims import api
    >>> from plone.app.testing import TEST_USER_ID
    >>> from plone.session import tktauth

Variables:

    >>> portal = self.portal
    >>> request = self.request
    >>> senaite_setup = api.get_senaite_setup()
    >>> session = portal.acl_users.session

The plugin writes the renewed cookie to the response of the request it is
reached through:

    >>> session.REQUEST is request
    True

Functional Helpers:

    >>> def make_ticket(seconds_ago=0, userid=TEST_USER_ID):
    ...     secret = session._getSigningSecret()
    ...     timestamp = int(time.time()) - seconds_ago
    ...     return tktauth.createTicket(secret, userid, timestamp=timestamp)

    >>> def authenticate(ticket):
    ...     request.response.cookies.pop("__ac", None)
    ...     credentials = {"source": "plone.session", "cookie": ticket}
    ...     return session.authenticateCredentials(credentials)

    >>> def get_renewed_ticket():
    ...     cookie = request.response.cookies.get("__ac")
    ...     if cookie is None:
    ...         return None
    ...     return binascii.a2b_base64(cookie["value"])

    >>> def get_age(ticket):
    ...     timestamp = tktauth.splitTicket(ticket)[4]
    ...     return int(time.time()) - timestamp


The setting drives the cookie
.............................

A log-off of fifteen minutes is a cookie that lives for nine hundred seconds,
with a renewal due halfway through:

    >>> senaite_setup.setAutoLogOff(15)
    >>> session.timeout
    900

    >>> session.refresh_interval
    450


A ticket that is still young is left alone
..........................................

The user is authenticated, and no cookie is sent back:

    >>> authenticate(make_ticket(seconds_ago=10))[0] == TEST_USER_ID
    True

    >>> get_renewed_ticket() is None
    True


A ticket past half its life is renewed
......................................

The same user, with a ticket old enough to be due. The cookie comes back with
a fresh timestamp, so the fifteen minutes start again from this request:

    >>> authenticate(make_ticket(seconds_ago=600))[0] == TEST_USER_ID
    True

    >>> get_age(get_renewed_ticket()) < 60
    True

This is what keeps an active user logged in: every request they make moves
the expiry further away, and only an idle one lets it arrive.


A ticket that has expired is still refused
..........................................

Renewal applies to tickets that are valid. One older than the timeout is not,
and no cookie is sent back for it:

    >>> authenticate(make_ticket(seconds_ago=1000)) is None
    True

    >>> get_renewed_ticket() is None
    True


A refresh interval above the timeout does not defeat the renewal
................................................................

The plugin's own default interval is one hour, longer than most log-off
settings. An instance whose interval was never brought below its timeout is
renewed all the same, because the ticket is due at half its life whatever the
interval says:

    >>> session.refresh_interval = 3600
    >>> authenticate(make_ticket(seconds_ago=600))[0] == TEST_USER_ID
    True

    >>> get_age(get_renewed_ticket()) < 60
    True


The renewal can be turned off
.............................

A negative interval disables it, and the timeout goes back to being an
absolute lifetime counted from login:

    >>> session.refresh_interval = -1
    >>> authenticate(make_ticket(seconds_ago=600))[0] == TEST_USER_ID
    True

    >>> get_renewed_ticket() is None
    True


Nothing is renewed when there is no log-off
...........................................

A log-off of zero disables the automatic log-off: the ticket never expires,
so there is nothing to keep alive:

    >>> session.refresh_interval = 450
    >>> senaite_setup.setAutoLogOff(0)
    >>> session.timeout
    0

    >>> authenticate(make_ticket(seconds_ago=100000))[0] == TEST_USER_ID
    True

    >>> get_renewed_ticket() is None
    True


The setting reaches the plugin when the form writes the field
.............................................................

The edit form of the setup stores the value of the schema field straight into
the object, without going through the ``setAutoLogOff`` mutator, so writing
the field leaves the plugin untouched:

    >>> from zope.lifecycleevent import modified
    >>> senaite_setup.auto_log_off = 5
    >>> session.timeout
    0

The plugin hears about it when the setup is modified, which is what the edit
form does once it has stored the value:

    >>> modified(senaite_setup)
    >>> session.timeout
    300

    >>> 0 < session.refresh_interval < session.timeout
    True

Without this, the automatic log-off would do nothing at all: the value shown
in the setup view and the lifetime of the cookie would have nothing to do
with each other.
