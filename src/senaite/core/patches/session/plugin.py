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

import time


def get_refresh_interval(plugin):
    """Returns the number of seconds after which the session ticket of an
    active user has to be renewed, or 0 when it must not be renewed at all
    """
    timeout = plugin.timeout
    if timeout <= 0:
        # the ticket never expires, there is nothing to keep alive
        return 0

    interval = plugin.refresh_interval
    if interval < 0:
        # the renewal is explicitly disabled
        return 0

    # the ticket has to be renewed well before it expires, no matter how the
    # interval is configured. The default interval (1h) is longer than most
    # auto log-off settings, and on instances where the setting was never
    # re-saved, nothing has ever brought the two in step
    return max(1, min(interval, timeout // 2))


def refresh_ticket(plugin, userid, tokens=(), user_data=""):
    """Sends the session cookie of the user back, with a fresh timestamp
    """
    request = getattr(plugin, "REQUEST", None)
    response = getattr(request, "response", None)
    if response is None:
        # nothing to write the cookie to (e.g. a script or a test)
        return False

    plugin._setupSession(userid, response, tokens=tokens, user_data=user_data)
    return True


def authenticateCredentials(self, credentials):
    """Authenticates the user the session ticket belongs to, and renews the
    ticket once it is halfway through its lifetime

    plone.session validates the ticket but never renews it, so `timeout` is an
    absolute lifetime counted from login: a user is logged off that many
    seconds after signing in, no matter what they are doing. The only renewal
    it ships is a periodic beacon rendered in the `<head>` of the page by the
    `plone.session:default` profile, which SENAITE neither installs nor
    renders, and which the plugin leaves `# XXX` in place of here.

    Renewing the ticket on the way through turns `timeout` into what the
    "Automatic log-off" setting says it is: the time a user may stay *idle*
    before being logged off.

    Re-issuing the cookie signs it again and writes a header. It touches
    nothing in the database, so it costs no write and cannot conflict.
    """
    if not credentials.get("source", None) == "plone.session":
        return None

    ticket = credentials["cookie"]
    now = time.time()
    ticket_data = self._validateTicket(ticket, now=now)
    if ticket_data is None:
        return None

    (digest, userid, tokens, user_data, timestamp) = ticket_data
    pas = self._getPAS()
    info = pas._verifyUser(pas.plugins, user_id=userid)
    if info is None:
        return None

    interval = get_refresh_interval(self)
    if interval and now - timestamp >= interval:
        refresh_ticket(self, userid, tokens=tokens, user_data=user_data)

    return (info["id"], info["login"])
