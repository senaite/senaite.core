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

import cgi
import collections
import json
import re

import six

from bika.lims import api
from bika.lims import bikaMessageFactory as _
from senaite.core.api.snapshot import compare_snapshots
from senaite.core.api.snapshot import get_diff_skip_keys
from senaite.core.api.snapshot import get_snapshot_by_version
from senaite.core.api.snapshot import get_snapshot_metadata
from senaite.core.api.snapshot import get_snapshots
from bika.lims.interfaces import IAuditable
from senaite.core.api import dtime
from senaite.core.i18n import translate as t
from plone.memoize import view
from Products.CMFPlone.i18nl10n import ulocalized_time
from Products.Five.browser import BrowserView
from Products.Five.browser.pagetemplatefile import ViewPageTemplateFile
from senaite.core.browser.listing.base import ListingView

# The header and the base64 payload of a data URI, e.g. an image embedded
# in an email template
DATA_URI = re.compile(r"(data:[\w/+.-]+;base64,)([A-Za-z0-9+/]+={0,2})")

# The snapshot as JSON: wide enough to read, words kept whole and only what
# does not fit on a line broken, and a scroll area of its own instead of a
# row as long as the snapshot
SNAPSHOT_HTML = (
    u"<pre class=\"auditlog-snapshot\" style=\"min-width: 40em; "
    u"max-height: 30em; overflow: auto; white-space: pre-wrap; "
    u"overflow-wrap: anywhere;\">{}</pre>")


def shorten_data_uri(value):
    """Return a string with every data URI in it shortened to its header and
    its size, other values as they are

    E.g. `data:image/png;base64,iVBOR...` becomes
    `data:image/png;base64,... (48 KB)`.
    """
    if not isinstance(value, six.string_types):
        return value
    return DATA_URI.sub(_short_data_uri, api.safe_unicode(value))


def _short_data_uri(match):
    """Replacement of one data URI match: its header and its size
    """
    size = len(match.group(2)) * 3 // 4
    return u"{}... ({} KB)".format(match.group(1), max(1, size // 1024))


def shorten_data_uris(data):
    """Return the data with every data URI in its strings shortened
    """
    if isinstance(data, dict):
        return dict((key, shorten_data_uris(value))
                    for key, value in data.items())
    if isinstance(data, (list, tuple)):
        return [shorten_data_uris(value) for value in data]
    return shorten_data_uri(data)


class HasAuditLog(BrowserView):
    """Helper View to check if the context provides the IAuditable interface
    """
    def __call__(self):
        return IAuditable.providedBy(self.context)


class AuditLogView(ListingView):
    """Audit View
    """
    diff_template = ViewPageTemplateFile("templates/auditlog_diff.pt")

    def __init__(self, context, request):
        super(AuditLogView, self).__init__(context, request)

        # Query is ignored in `folderitems` method and only there to override
        # the default settings
        self.catalog = "uid_catalog"
        self.contentFilter = {"UID": api.get_uid(context)}
        self.context_actions = {}

        # TODO: Fix in senaite.app.listing.get_api_url
        #
        # Set the view name with `@@` prefix to get the right API URL on the
        # the setup folder
        self.__name__ = "@@auditlog"

        self.show_select_column = False
        self.show_search = False
        self.pagesize = 5

        self.icon = "{}/{}".format(
            self.portal_url,
            "senaite_theme/icon/auditlog")

        self.title = "Audit Log for {}".format(api.get_title(context))

        self.columns = collections.OrderedDict((
            ("version", {
                "title": _("Version"), "sortable": False}),
            ("modified", {
                "title": _("Date Modified"), "sortable": False}),
            ("actor", {
                "title": _("Actor"), "sortable": False}),
            ("fullname", {
                "title": _("Fullname"), "sortable": False}),
            ("roles", {
                "title": _("Roles"), "sortable": False, "toggle": False}),
            ("remote_address", {
                "title": _("Remote IP"), "sortable": False}),
            ("action", {
                "title": _("Action"), "sortable": False}),
            ("review_state", {
                "title": _("Workflow State"), "sortable": False}),
            ("diff", {
                "title": _("Changes"), "sortable": False}),
            ("snapshot", {
                "title": _("Snapshot"),
                "sortable": False,
                "toggle": False,
            }),
        ))

        self.review_states = [
            {
                "id": "default",
                "title": "All",
                "contentFilter": {},
                "columns": self.columns.keys(),
            }
        ]

    def update(self):
        """Update hook
        """
        super(AuditLogView, self).update()

    def make_empty_item(self, **kw):
        """Create a new empty item
        """
        item = {
            "uid": None,
            "before": {},
            "after": {},
            "replace": {},
            "allow_edit": [],
            "disabled": False,
            "state_class": "state-active",
        }
        item.update(**kw)
        return item

    @view.memoize
    def get_widget_for(self, fieldname):
        """Lookup the widget
        """
        fields = api.get_fields(self.context)
        field = fields.get(fieldname)
        if field is None:
            return None
        # FIXME: Properly lookup widget for DX types
        return getattr(field, "widget", None)

    def get_widget_label_for(self, fieldname, default=None):
        """Lookup the widget of the field and return the label
        """
        widget = self.get_widget_for(fieldname)
        if widget is None:
            return default
        return widget.label

    def to_localized_time(self, date, **kw):
        """Converts the given date to a localized time string
        """
        date = dtime.to_DT(date)
        if date is None:
            return ""
        # default options
        options = {
            "long_format": True,
            "time_only": False,
            "context": self.context,
            "request": self.request,
            "domain": "senaite.core",
        }
        options.update(kw)
        return ulocalized_time(date, **options)

    def render_diff(self, diff):
        """Render the diff template

        :param diff: Dictionary of fieldname -> diffs
        :returns: Rendered HTML template
        """
        return self.diff_template(self, diff=diff)

    def render_snapshot(self, snapshot):
        """Render the snapshot as JSON for the snapshot column

        The text is escaped: the values come from the fields of the object
        and must show as text, not as markup. Embedded files are shortened,
        and long lines wrap, so that a logo in an email template does not
        stretch the column over thousands of characters.
        """
        data = json.dumps(shorten_data_uris(snapshot), indent=2,
                          sort_keys=True)
        return SNAPSHOT_HTML.format(
            cgi.escape(api.safe_unicode(data), quote=True))

    def translate_state(self, s):
        """Translate the given state string
        """
        if not isinstance(s, six.string_types):
            return s
        s = s.capitalize().replace("_", " ")
        return t(_(s))

    def folderitems(self):
        """Generate folderitems for each version
        """
        items = []
        # get the snapshots
        snapshots = get_snapshots(self.context)
        # reverse the order to get the most recent change first
        snapshots = list(reversed(snapshots))
        # set the total number of items
        self.total = len(snapshots)
        # slice a batch
        batch = snapshots[self.limit_from:self.limit_from+self.pagesize]

        # the keys to leave out of the diff are the same for every version
        skip = get_diff_skip_keys(self.context)

        for num, snapshot in enumerate(batch):
            item = self.make_empty_item(**snapshot)

            # get the version of the snapshot
            #
            # NOTE: We need to calculate the version based on the known index,
            # because at this point we have similar snapshots that would return
            # the same version!
            #
            # With this PR we added a timestamp to the metadata of the snapshot
            # to make sure they can be distinguished:
            # https://github.com/senaite/senaite.core/pull/2739
            #
            # version = get_snapshot_version(self.context, snapshot)
            version = self.total - self.limit_from - num - 1

            # Version
            item["version"] = version

            item["snapshot"] = self.render_snapshot(snapshot)

            # get the metadata of the diff
            metadata = get_snapshot_metadata(snapshot)

            # Modification Date
            m_date = metadata.get("modified")
            item["modified"] = self.to_localized_time(m_date)

            # Actor
            actor = metadata.get("actor")
            item["actor"] = actor

            # Fullname
            properties = api.get_user_properties(actor)
            item["fullname"] = properties.get("fullname", actor)

            # Roles
            roles = metadata.get("roles", [])
            item["roles"] = ", ".join(roles)

            # Remote Address
            remote_address = metadata.get("remote_address")
            item["remote_address"] = remote_address

            # Action
            action = metadata.get("action")
            item["action"] = self.translate_state(action)

            # Review State
            review_state = metadata.get("review_state")
            item["review_state"] = self.translate_state(review_state)

            # get the previous snapshot
            prev_snapshot = get_snapshot_by_version(self.context, version-1)
            if prev_snapshot:
                prev_metadata = get_snapshot_metadata(prev_snapshot)
                prev_review_state = prev_metadata.get("review_state")
                if prev_review_state != review_state:
                    item["replace"]["review_state"] = "{} &rarr; {}".format(
                        self.translate_state(prev_review_state),
                        self.translate_state(review_state))

                # Rendered Diff
                diff = compare_snapshots(prev_snapshot, snapshot, skip=skip)
                item["diff"] = self.render_diff(diff)

            # append the item
            items.append(item)

        return items
