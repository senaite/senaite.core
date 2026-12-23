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

import collections
import json
from cgi import escape as html_escape
from string import Template

import six
from six.moves.urllib.parse import quote

from bika.lims import _
from bika.lims import api
from senaite.core.api import hazard as hazard_api
from bika.lims.api.security import check_permission
from bika.lims.config import PRIORITIES
from bika.lims.interfaces import IBatch
from bika.lims.interfaces import IClient
from bika.lims.utils import get_fas_ico
from bika.lims.utils import get_image
from bika.lims.utils import get_link_for
from bika.lims.utils import get_progress_bar_html
from bika.lims.utils import getUsers
from DateTime import DateTime
from plone.memoize import view
from senaite.core.browser.listing.base import ListingView
from senaite.core.api import dtime
from senaite.core.catalog import SAMPLE_CATALOG
from senaite.core.i18n import translate as t
from senaite.core.interfaces import ISamples
from senaite.core.interfaces import ISamplesView
from senaite.core.permissions import AddAnalysisRequest
from senaite.core.permissions import TransitionSampleSample
from senaite.core.permissions.worksheet import can_add_worksheet
from zope.interface import implementer

# States a partition is done with. A sample with partitions is listed as
# published only when the sample and all its partitions are in one of them.
FINISHED_STATES = ("published", "cancelled", "invalid", "rejected")

# Catalog index / metadata column holding the analysis keywords of a sample
ANALYSES_KEYWORDS_INDEX = "getAnalysesKeywords"

ANALYSES_NUM_TPL = Template("$not_submitted/$to_be_verified/$verified/$total")
ANALYSES_NUM_TPL_HTML = Template("""<div class="d-flex flex-row">
  <span data-toggle="tooltip"
        title="$not_submitted_title"
        class="text-secondary cursor-pointer">
    $not_submitted
  </span>
  <span class="separator">/</span>
  <span data-toggle="tooltip"
        title="$to_be_verified_title"
        class="text-state-to_be_verified cursor-pointer">
    $to_be_verified
  </span>
  <span class="separator">/</span>
  <span data-toggle="tooltip"
        title="$verified_title"
        class="text-state-verified cursor-pointer">
    $verified
  </span>
  <span class="separator">/</span>
  <span data-toggle="tooltip"
        title="$total_title"
        class="text-black cursor-pointer">
    $total
  </span>
</div>
""")


@implementer(ISamplesView)
class SamplesView(ListingView):
    """Listing View for Samples (AnalysisRequest content type) in the System
    """

    edit_icon_column = "getId"
    # Open the SENAITE sample view (not the generic /edit form)
    edit_view = ""
    # Pin label chips under the Sample ID column
    label_target_column = "getId"

    def __init__(self, context, request):
        super(SamplesView, self).__init__(context, request)

        self.catalog = SAMPLE_CATALOG
        self.contentFilter = {
            "sort_on": "created",
            "sort_order": "descending",
        }
        # UIDs of the samples displayed as top-level rows in the current
        # result set. Populated in `search`, used to decide whether a
        # partition nests under a listed primary or shows up on its own.
        self._listed_uids = set()
        # Per-request cache for SampleType brain lookups; shared
        # across all folderitem calls within a single render.
        self._hazard_cache = {}
        # Cache of sample brains by UID for one run of
        # `hide_nested_partitions`, filled in batches by
        # `fetch_sample_brains`. A UID the current user cannot see is
        # cached as None, so it is not queried again. It is not kept
        # beyond the run: a brain of this result must not be reused after
        # the state of its sample changed.
        self._sample_brains = {}

        self.title = self.context.translate(_("Samples"))
        self.description = ""

        self.show_select_column = True
        self.form_id = "samples"
        self.context_actions = {}
        self.icon = "{}{}".format(
            self.portal_url, "/senaite_theme/icon/sample")

        self.url = api.get_url(self.context)

        # Toggle some columns if the sampling workflow is enabled
        sampling_enabled = api.get_senaite_setup().getSamplingWorkflowEnabled()

        now = DateTime().strftime("%Y-%m-%d %H:%M")

        self.columns = collections.OrderedDict((
            ("Priority", {
                "title": "",
                "index": "getPrioritySortkey",
                "sortable": True, }),
            ("Progress", {
                "title": _("Progress"),
                "index": "getProgress",
                "sortable": True,
                "toggle": True}),
            ("getId", {
                "title": _("Sample ID"),
                "attr": "getId",
                "replace_url": "getURL",
                "index": "getId"}),
            ("getClientOrderNumber", {
                "title": _("Client Order"),
                "sortable": True,
                "toggle": False}),
            ("Creator", {
                "title": _("Creator"),
                "index": "Creator",
                "sortable": True,
                "toggle": True}),
            ("Created", {
                "title": _("Date Registered"),
                "index": "created",
                "toggle": False}),
            ("SamplingDate", {
                "title": _("Expected Sampling Date"),
                "index": "getSamplingDate",
                "toggle": sampling_enabled}),
            ("getDateSampled", {
                "title": _("Date Sampled"),
                "toggle": True,
                "type": "datetime",
                "max": now,
                "sortable": True}),
            ("getDatePreserved", {
                "title": _("Date Preserved"),
                "toggle": False,
                "type": "datetime",
                "max": now,
                "sortable": False}),  # no datesort without index
            ("getDateReceived", {
                "title": _("Date Received"),
                "toggle": False}),
            ("getDueDate", {
                "title": _("Due Date"),
                "toggle": False}),
            ("getDateVerified", {
                "title": _("Date Verified"),
                "input_width": "10",
                "toggle": False}),
            ("getDatePublished", {
                "title": _("Date Published"),
                "toggle": False}),
            ("BatchID", {
                "title": _("Batch ID"),
                "index": "getBatchID",
                "sortable": True,
                "toggle": False}),
            ("Client", {
                "title": _("Client"),
                "index": "getClientTitle",
                "attr": "getClientTitle",
                "toggle": True}),
            ("ClientID", {
                "title": _("Client ID"),
                "index": "getClientID",
                "attr": "getClientID",
                "toggle": True}),
            ("getClientReference", {
                "title": _("Client Ref"),
                "sortable": True,
                "index": "getClientReference",
                "toggle": False}),
            ("getClientSampleID", {
                "title": _("Client SID"),
                "toggle": False}),
            ("ClientContact", {
                "title": _("Contact"),
                "sortable": False,
                "toggle": False}),
            ("getSampleTypeTitle", {
                "title": _("Sample Type"),
                "sortable": True,
                "toggle": True}),
            ("getSamplePointTitle", {
                "title": _("Sample Point"),
                "sortable": True,
                "toggle": False}),
            ("getStorageLocation", {
                "title": _("Storage Location"),
                "sortable": True,
                "index": "getStorageLocationTitle",
                "toggle": False}),
            ("SamplingDeviation", {
                "title": _("Sampling Deviation"),
                "sortable": True,
                "index": "getSamplingDeviationTitle",
                "toggle": False}),
            ("getSampler", {
                "title": _("Sampler"),
                "toggle": sampling_enabled}),
            ("getPreserver", {
                "title": _("Preserver"),
                "sortable": False,
                "toggle": False}),
            ("getProfilesTitle", {
                "title": _("Profile"),
                "sortable": False,
                "toggle": False}),
            ("getAnalysesNum", {
                "title": _("Number of Analyses"),
                "alt": _("Open / To be verified / Verified / Total"),
                "sortable": True,
                "index": "getAnalysesNum",
                "toggle": False}),
            ("getAnalysesKeywords", {
                "title": _("Analyses"),
                "alt": _("Keywords of the analyses contained in the sample"),
                "index": "getAnalysesKeywords",
                "sortable": False,
                "toggle": False}),
            ("getTemplateTitle", {
                "title": _("Template"),
                "sortable": True,
                "index": "getTemplateTitle",
                "toggle": False}),
            ("Printed", {
                "title": _("Printed"),
                "sortable": False,
                "index": "getPrinted",
                "toggle": False}),
            ("state_title", {
                "title": _("State"),
                "sortable": True,
                "index": "review_state"}),
        ))

        # custom print transition
        print_stickers = {
            "id": "print_stickers",
            "title": _("Print stickers"),
            "url": "{}/workflow_action?action=print_stickers".format(self.url)
        }

        self.review_states = [
            {
                "id": "default",
                "title": _("Active"),
                "contentFilter": {
                    "review_state": (
                        "sample_registered",
                        "scheduled_sampling",
                        "to_be_sampled",
                        "sample_due",
                        "sample_received",
                        "to_be_preserved",
                        "to_be_verified",
                        "verified",
                    ),
                    "sort_on": "created",
                    "sort_order": "descending",
                },
                "custom_transitions": [print_stickers],
                "columns": self.columns.keys(),
            }, {
                "id": "to_be_sampled",
                "title": _("To Be Sampled"),
                "contentFilter": {
                    "review_state": ("to_be_sampled",),
                    "sort_on": "created",
                    "sort_order": "descending"},
                "custom_transitions": [print_stickers],
                "columns": self.columns.keys()
            }, {
                "id": "to_be_preserved",
                "title": _("To Be Preserved"),
                "contentFilter": {
                    "review_state": ("to_be_preserved",),
                    "sort_on": "created",
                    "sort_order": "descending",
                },
                "custom_transitions": [print_stickers],
                "columns": self.columns.keys(),
            }, {
                "id": "scheduled_sampling",
                "title": _("Scheduled sampling"),
                "contentFilter": {
                    "review_state": ("scheduled_sampling",),
                    "sort_on": "created",
                    "sort_order": "descending",
                },
                "custom_transitions": [print_stickers],
                "columns": self.columns.keys(),
            }, {
                "id": "sample_due",
                "title": _("Due"),
                "contentFilter": {
                    "review_state": (
                        "to_be_sampled",
                        "to_be_preserved",
                        "sample_due"),
                    "sort_on": "created",
                    "sort_order": "descending"},
                "custom_transitions": [print_stickers],
                "columns": self.columns.keys(),
            }, {
                "id": "sample_received",
                "title": _("Received"),
                "contentFilter": {
                    "review_state": "sample_received",
                    "sort_on": "created",
                    "sort_order": "descending",
                },
                "custom_transitions": [print_stickers],
                "columns": self.columns.keys(),
            }, {
                "id": "to_be_verified",
                "title": _("To be verified"),
                "contentFilter": {
                    "review_state": "to_be_verified",
                    "sort_on": "created",
                    "sort_order": "descending",
                },
                "custom_transitions": [print_stickers],
                "columns": self.columns.keys(),
            }, {
                "id": "verified",
                "title": _("Verified"),
                "contentFilter": {
                    "review_state": "verified",
                    "sort_on": "created",
                    "sort_order": "descending",
                },
                "custom_transitions": [print_stickers],
                "columns": self.columns.keys(),
            }, {
                "id": "published",
                "title": _("Published"),
                # A sample is listed only when all its partitions are
                # published as well, the others stay under "Active"
                "finished_only": True,
                "contentFilter": {
                    "review_state": ("published"),
                    "sort_on": "created",
                    "sort_order": "descending",
                },
                "custom_transitions": [],
                "columns": self.columns.keys(),
            }, {
                "id": "dispatched",
                "title": _("Dispatched"),
                "flat_listing": True,
                "confirm_transitions": ["restore"],
                "contentFilter": {
                    "review_state": ("dispatched"),
                    "sort_on": "created",
                    "sort_order": "descending",
                },
                "custom_transitions": [],
                "columns": self.columns.keys(),
            }, {
                "id": "disposed",
                "title": _("Disposed"),
                "flat_listing": True,
                "confirm_transitions": ["restore"],
                "contentFilter": {
                    "review_state": ("disposed"),
                    "sort_on": "created",
                    "sort_order": "descending",
                },
                "custom_transitions": [],
                "columns": self.columns.keys(),
            }, {
                "id": "cancelled",
                "title": _("Cancelled"),
                "contentFilter": {
                    "review_state": "cancelled",
                    "sort_on": "created",
                    "sort_order": "descending",
                },
                "custom_transitions": [],
                "columns": self.columns.keys(),
            }, {
                "id": "invalid",
                "title": _("Invalid"),
                "contentFilter": {
                    "review_state": "invalid",
                    "sort_on": "created",
                    "sort_order": "descending",
                },
                "custom_transitions": [print_stickers],
                "columns": self.columns.keys(),
            }, {
                "id": "all",
                "title": _("All"),
                "contentFilter": {
                    "sort_on": "created",
                    "sort_order": "descending",
                },
                "custom_transitions": [print_stickers],
                "columns": self.columns.keys(),
            }, {
                "id": "rejected",
                "title": _("Rejected"),
                "contentFilter": {
                    "review_state": "rejected",
                    "sort_on": "created",
                    "sort_order": "descending",
                },
                "custom_transitions": [print_stickers],
                "columns": self.columns.keys(),
            }, {
                "id": "assigned",
                "title": get_image("assigned.png",
                                   title=t(_("Assigned"))),
                "contentFilter": {
                    "assigned_state": "assigned",
                    "review_state": ("sample_received",),
                    "sort_on": "created",
                    "sort_order": "descending",
                },
                "custom_transitions": [print_stickers],
                "columns": self.columns.keys(),
            }, {
                "id": "unassigned",
                "title": get_image("unassigned.png",
                                   title=t(_("Unsassigned"))),
                "contentFilter": {
                    "assigned_state": "unassigned",
                    "review_state": (
                        "sample_received",
                    ),
                    "sort_on": "created",
                    "sort_order": "descending",
                },
                "custom_transitions": [print_stickers],
                "columns": self.columns.keys(),
            }, {
                "id": "late",
                "title": get_image("late.png",
                                   title=t(_("Late"))),
                "contentFilter": {
                    # Query only for unpublished ARs that are late
                    "review_state": (
                        "sample_received",
                        "to_be_verified",
                        "verified",
                    ),
                    "getDueDate": {
                        "query": DateTime(),
                        "range": "max",
                    },
                    "sort_on": "created",
                    "sort_order": "descending",
                },
                "custom_transitions": [print_stickers],
                "columns": self.columns.keys(),
            }
        ]

    def update(self):
        """Called before the listing renders
        """
        super(SamplesView, self).update()

        self.workflow = api.get_tool("portal_workflow")
        self.member = self.mtool.getAuthenticatedMember()
        self.roles = self.member.getRoles()

        # Remove unnecessary filters
        self.purge_review_states()

        # Remove unnecessary columns
        self.purge_columns()

        # Additional custom transitions
        self.add_custom_transitions()

    def before_render(self):
        """Before template render hook
        """
        super(SamplesView, self).before_render()
        # A flat listing (e.g. the dispatched/disposed pools, or add-ons such
        # as senaite.storage for stored samples) shows every matching sample
        # as its own row, partitions included and without nesting. Include the
        # partitions in the query and leave the orphan handling disabled (see
        # `show_partitions` and `search`).
        if self.flat_listing:
            self.contentFilter.pop("isRootAncestor", None)
        # When partitions must not be shown at all (e.g. a client contact
        # with the "Show Partitions" setting disabled), restrict the query to
        # root samples. Otherwise include partitions in the query: `search`
        # lists every matching partition under its primary sample.
        elif not self.show_partitions:
            self.contentFilter["isRootAncestor"] = True
        else:
            self.contentFilter.pop("isRootAncestor", None)

    def search(self, searchterm="", ignorecase=True):
        """Search the catalog and list the matching partitions under their
        primary sample.

        A partition always nests under its primary. When the primary is not
        part of the result (e.g. a published primary with a partition still
        in progress), the primary is listed in place of the partition. This
        keeps pagination correct because the replacement happens here, before
        the total is counted and the page is sliced.
        """
        search = super(SamplesView, self).search
        if self.flat_listing:
            # Flat pool: show every matching sample on its own, no nesting
            return search(searchterm=searchterm, ignorecase=ignorecase)
        if "UID" in self.contentFilter:
            # The rows of an expanded sample are queried by the UIDs of its
            # partitions. Replacing them by their primary would return the
            # expanded sample as its own child.
            return search(searchterm=searchterm, ignorecase=ignorecase)
        query = self.get_root_samples_query(searchterm)
        if query is not None:
            # The catalog finds the samples to list on its own: keep its
            # results as they are, so that only the samples of the current
            # page are loaded.
            self._listed_uids = set()
            return search(
                searchterm=searchterm, ignorecase=ignorecase, **query)
        brains = search(searchterm=searchterm, ignorecase=ignorecase)
        return self.hide_nested_partitions(brains)

    def get_root_samples_query(self, searchterm=""):
        """Returns the query parameters to find the samples to list directly

        The catalog lists the same samples as `hide_nested_partitions` when
        it is asked for root samples only, unless a partition is found whose
        root sample does not match the query itself. Only the partitions are
        loaded to find that out, not the root samples.

        :param searchterm: The searchterm of the listing
        :returns: Additional parameters for the catalog query, or None if
            the samples to list have to be worked out from all results
        """
        self._sample_brains = {}
        finished_only = self.review_state.get("finished_only")
        if finished_only and not self.is_finished_query(searchterm):
            return None
        roots = self.get_unmatched_roots(searchterm)
        if finished_only:
            self.fetch_descendants(roots)
            roots = filter(self.is_finished, roots)
        if roots:
            return None
        query = {"isRootAncestor": True}
        if not finished_only:
            return query
        unfinished = self.get_unfinished_root_uids()
        if unfinished:
            query["UID"] = {"not": unfinished}
        return query

    def get_partition_roots(self, partitions):
        """Returns the root samples of the given partitions, each of them
        once
        """
        self.fetch_ancestors(partitions)
        roots = {}
        for partition in partitions:
            root = self.get_root_brain(partition)
            roots[api.get_uid(root)] = root
        return roots.values()

    def get_unmatched_roots(self, searchterm=""):
        """Returns the root samples of the partitions the current query
        finds that are not found by the query themselves
        """
        if self.contentFilter.get("isRootAncestor"):
            return []
        partitions = self.search_catalog(
            searchterm, isRootAncestor=False, sort_on=None)
        roots = self.get_partition_roots(partitions)
        if not roots:
            return []
        matched = self.search_catalog(
            searchterm, UID=map(api.get_uid, roots), isRootAncestor=True,
            sort_on=None)
        matched_uids = set(map(api.get_uid, matched))
        return [root for root in roots
                if api.get_uid(root) not in matched_uids]

    def is_finished_query(self, searchterm=""):
        """Checks if the current query asks for finished states only, see
        `FINISHED_STATES`
        """
        query = self.get_catalog_query(searchterm=searchterm)
        states = query.get("review_state")
        if isinstance(states, six.string_types):
            states = [states]
        if not isinstance(states, (list, tuple)) or not states:
            return False
        return set(states).issubset(FINISHED_STATES)

    def get_unfinished_root_uids(self):
        """Returns the UIDs of the root samples with a partition in progress
        """
        query = {
            "portal_type": "AnalysisRequest",
            "isRootAncestor": False,
            "review_state": {"not": list(FINISHED_STATES)},
        }
        partitions = api.search(query, SAMPLE_CATALOG)
        return map(api.get_uid, self.get_partition_roots(partitions))

    def hide_nested_partitions(self, brains):
        """Replace every partition by its root sample, keeping the order of
        the result and listing each root sample once
        """
        self._sample_brains = {}
        self.fetch_ancestors(brains)
        roots = []
        listed_uids = set()
        for brain in brains:
            root = self.get_root_brain(brain)
            uid = api.get_uid(root)
            if uid in listed_uids:
                continue
            listed_uids.add(uid)
            roots.append(root)
        if self.review_state.get("finished_only"):
            self.fetch_descendants(roots)
            roots = filter(self.is_finished, roots)
            listed_uids = set(map(api.get_uid, roots))
        # folderitem nests a partition only under a listed root sample
        self._listed_uids = listed_uids
        return roots

    def fetch_ancestors(self, brains):
        """Cache the brains of the primary samples of these samples

        One query per level of nesting instead of one per sample.
        """
        uids = [brain.getRawParentAnalysisRequest for brain in brains]
        while True:
            parents = self.fetch_sample_brains(uids)
            if not parents:
                return
            uids = [brain.getRawParentAnalysisRequest for brain in parents]

    def fetch_descendants(self, brains):
        """Cache the brains of the partitions of these samples, and of the
        partitions of those, one query per level of nesting
        """
        uids = []
        for brain in brains:
            uids.extend(brain.getDescendantsUIDs or [])
        while True:
            partitions = self.fetch_sample_brains(uids)
            if not partitions:
                return
            uids = []
            for brain in partitions:
                uids.extend(brain.getDescendantsUIDs or [])

    def fetch_sample_brains(self, uids):
        """Look the samples with these UIDs up in a single query and cache
        them, including the ones the current user cannot see

        :returns: the brains that were not cached yet
        """
        missing = set(uid for uid in uids
                      if uid and uid not in self._sample_brains)
        if not missing:
            return []
        found = api.search({"UID": list(missing)}, SAMPLE_CATALOG)
        for brain in found:
            self._sample_brains[api.get_uid(brain)] = brain
        for uid in missing:
            # a sample out of reach is cached as None, not queried again
            self._sample_brains.setdefault(uid, None)
        return found

    def is_finished(self, brain):
        """Checks if the sample and all its partitions are in a finished
        state, see `FINISHED_STATES`
        """
        if brain.review_state not in FINISHED_STATES:
            return False
        uids = brain.getDescendantsUIDs or []
        partitions = filter(None, map(self.get_sample_brain, uids))
        return all(map(self.is_finished, partitions))

    def get_root_brain(self, brain):
        """Return the catalog brain of the root sample of the given sample,
        or the brain itself for a root sample or a primary out of reach
        """
        parent_uid = brain.getRawParentAnalysisRequest
        if not parent_uid:
            return brain
        parent = self.get_sample_brain(parent_uid)
        if parent is None:
            return brain
        return self.get_root_brain(parent)

    def get_sample_brain(self, uid):
        """Return the catalog brain of the sample with the given UID, or None
        when the current user cannot see it
        """
        if uid not in self._sample_brains:
            self.fetch_sample_brains([uid])
        return self._sample_brains.get(uid)

    @view.memoize
    def get_current_column_filters(self):
        """Return the active column filters for this listing render
        """
        return dict(self.get_column_filters() or {})

    def get_active_keywords(self):
        """Return the analysis keywords the listing is filtered by
        """
        raw = self.get_current_column_filters().get(
            ANALYSES_KEYWORDS_INDEX, "")
        return [kw.strip() for kw in raw.split(",") if kw.strip()]

    def get_keyword_filter_url(self, keyword):
        """Return a URL that toggles the keyword in the analyses filter

        The keyword is added when not yet active and removed when already
        active, so chips accumulate into an AND filter across keywords.
        """
        active = self.get_active_keywords()
        if keyword in active:
            active = [kw for kw in active if kw != keyword]
        else:
            active = active + [keyword]
        column_filters = dict(self.get_current_column_filters())
        if active:
            column_filters[ANALYSES_KEYWORDS_INDEX] = ",".join(sorted(active))
        else:
            column_filters.pop(ANALYSES_KEYWORDS_INDEX, None)
        query = json.dumps(column_filters)
        return "?{}_column_filters={}".format(self.form_id, quote(query))

    def render_keyword_filter_chip(self, keyword, active_keywords):
        """Render an analysis keyword as a clickable, toggleable filter chip
        """
        href = html_escape(self.get_keyword_filter_url(keyword), quote=True)
        if keyword in active_keywords:
            title = t(_("Remove this analysis from the filter"))
            css = "analysis-keyword-filter active"
            style = "text-decoration:none;font-weight:bold"
        else:
            title = t(_("Filter samples by this analysis"))
            css = "analysis-keyword-filter"
            style = "text-decoration:none"
        title = html_escape(title, quote=True)
        return (
            u'<a href="{href}" class="{css}" '
            u'title="{title}" style="{style}">'
            u'<code>{keyword}</code></a>'
        ).format(href=href, css=css, title=title, style=style,
                 keyword=html_escape(keyword))

    def folderitem(self, obj, item, index):
        # Read everything from brain metadata; only wake the sample
        # when a value is not available on the brain (sampling workflow
        # branch below).
        item = super(SamplesView, self).folderitem(obj, item, index)
        if not item:
            return None

        item["Creator"] = self.user_fullname(obj.Creator)

        # Priority
        priority_sort_key = obj.getPrioritySortkey
        if not priority_sort_key:
            # Default priority is Medium = 3.
            # The format of PrioritySortKey is <priority>.<created>
            priority_sort_key = "3.%s" % obj.created.ISO8601()
        priority = priority_sort_key.split(".")[0]
        priority_text = PRIORITIES.getValue(priority)
        priority_div = """<div class="priority-ico priority-%s">
                          <span class="notext">%s</span><div>
                       """
        item["replace"]["Priority"] = priority_div % (priority, priority_text)
        item["replace"]["getProfilesTitle"] = obj.getProfilesTitleStr

        # Client link via memoized UID lookup (no sample wakeup).
        client = self.get_object_by_uid(obj.getClientUID)
        if client:
            item["replace"]["Client"] = get_link_for(client)
            item["replace"]["ClientID"] = get_link_for(
                client, value=obj.getClientID)

        # Analyses count — [verified, total, not_submitted, to_be_verified]
        analysesnum = obj.getAnalysesNum
        if analysesnum:
            numbers = {
                "verified": analysesnum[0],
                "verified_title": t(_("Verified")),
                "total": analysesnum[1],
                "total_title": t(_("Total")),
                "not_submitted": analysesnum[2],
                "not_submitted_title": t(_("Open")),
                "to_be_verified": analysesnum[3],
                "to_be_verified_title": t(_("To be verified")),
            }
            item["getAnalysesNum"] = ANALYSES_NUM_TPL.safe_substitute(numbers)
            item["replace"]["getAnalysesNum"] = \
                ANALYSES_NUM_TPL_HTML.safe_substitute(numbers)
        else:
            item["getAnalysesNum"] = ""

        # Analyses keywords (read from brain metadata, list of keywords)
        keywords = obj.getAnalysesKeywords
        if not isinstance(keywords, (list, tuple)):
            keywords = []
        keywords = sorted(keywords)
        item["getAnalysesKeywords"] = ", ".join(keywords)
        active_keywords = self.get_active_keywords()
        item["replace"]["getAnalysesKeywords"] = " ".join(
            [self.render_keyword_filter_chip(kw, active_keywords)
             for kw in keywords])

        # Progress
        progress_perc = obj.getProgress
        item["Progress"] = progress_perc
        item["replace"]["Progress"] = get_progress_bar_html(progress_perc)

        # Batch link via memoized UID lookup (no sample wakeup).
        item["BatchID"] = obj.getBatchID
        if obj.getBatchID:
            batch = self.get_object_by_uid(obj.getBatchUID)
            if batch:
                item["replace"]["BatchID"] = get_link_for(
                    batch, value=obj.getBatchID)

        # Dates
        item["SamplingDate"] = self.str_date(obj.getSamplingDate)
        item["getDateSampled"] = self.str_date(obj.getDateSampled)
        item["getDateReceived"] = self.str_date(obj.getDateReceived)
        item["getDueDate"] = self.str_date(obj.getDueDate)
        item["getDatePublished"] = self.str_date(obj.getDatePublished)
        item["getDateVerified"] = self.str_date(obj.getDateVerified)

        # Printed — getPrinted is a brain metadata column. The sample
        # is reindexed with idxs=["getPrinted"] in the workflow action
        # that records a print, which also refreshes metadata.
        if self.is_printing_workflow_enabled:
            item["Printed"] = ""
            printed = obj.getPrinted
            print_icon = ""
            if printed == "0":
                print_icon = get_fas_ico("circle-xmark",
                                         title=t(_("Not printed")),
                                         css_class="text-secondary")
            elif printed == "1":
                print_icon = get_fas_ico("circle-check",
                                         title=t(_("Printed")),
                                         css_class="text-success")
            elif printed == "2":
                print_icon = get_fas_ico(
                    "circle-exclamation",
                    title=t(_("Republished after last print")),
                    css_class="text-warning")
            item["after"]["Printed"] = print_icon

        item["SamplingDeviation"] = obj.getSamplingDeviationTitle
        item["getStorageLocation"] = obj.getStorageLocationTitle

        # Status icons
        after_icons = ""
        if obj.assigned_state == "assigned":
            after_icons += get_image("worksheet.png",
                                     title=t(_("All analyses assigned")))
        if item["review_state"] == "invalid":
            after_icons += get_image("delete.png",
                                     title=t(_("Results have been withdrawn")))

        due_date = obj.getDueDate
        if due_date and due_date < (obj.getDatePublished or DateTime()):
            due_date_str = self.ulocalized_time(due_date)
            img_title = "{}: {}".format(t(_("Late Analyses")), due_date_str)
            after_icons += get_image("late.png", title=img_title)

        if obj.getSamplingDate and obj.getSamplingDate > DateTime():
            after_icons += get_image("calendar.png",
                                     title=t(_("Future dated sample")))
        if obj.getInvoiceExclude:
            after_icons += get_image("invoice_exclude.png",
                                     title=t(_("Exclude from invoice")))

        for picto in hazard_api.get_pictograms_for_sample(
                obj, sample_type_cache=self._hazard_cache):
            after_icons += hazard_api.render_pictogram_img(picto)

        if obj.getInternalUse:
            after_icons += get_image("locked.png", title=t(_("Internal use")))
        if after_icons:
            item["after"]["getId"] = after_icons

        item["Created"] = self.ulocalized_time(obj.created, long_format=1)

        # Client contact via memoized UID lookup (no sample wakeup).
        contact = self.get_object_by_uid(obj.getContactUID)
        if contact:
            item["ClientContact"] = contact.getFullname()
            item["replace"]["ClientContact"] = get_link_for(contact)
        else:
            item["ClientContact"] = ""

        # Sampling workflow — inline edits for Sampler and Date Sampled.
        # The to_be_sampled branch needs the full sample for the
        # permission check and getUsers; wake only there.
        if obj.getSamplingWorkflowEnabled:
            sampler = obj.getSampler
            if sampler:
                item["getSampler"] = sampler
                item["replace"]["getSampler"] = self.user_fullname(sampler)

            if item["review_state"] == "to_be_sampled":
                sample = api.get_object(obj)
                if check_permission(TransitionSampleSample, sample):
                    item["required"] = ["getSampler", "getDateSampled"]
                    item["allow_edit"] = ["getSampler", "getDateSampled"]
                    date = obj.getDateSampled or DateTime()
                    item["getDateSampled"] = \
                        self.to_datetime_input_value(date)
                    sampler_roles = ["Sampler", "LabManager", ""]
                    samplers = getUsers(sample, sampler_roles)
                    users = [({
                        "ResultValue": u,
                        "ResultText": samplers.getValue(u)
                    }) for u in samplers]
                    item["choices"] = {"getSampler": users}
                    if not sampler and "Sampler" in self.roles:
                        sampler = self.member.getUserName()
                        item["getSampler"] = sampler

        # These don't exist on ARs
        # XXX This should be a list of preservers
        item["getPreserver"] = ""
        item["getDatePreserved"] = ""

        # Parent and children partitions
        if self.show_partitions:
            # Only nest under the primary when it is listed as well. A
            # partition whose primary is out of reach is listed as a top-level
            # row and must not carry a parent, otherwise it would be rendered
            # (and hidden) as a child.
            parent_uid = obj.getRawParentAnalysisRequest
            if parent_uid not in self._listed_uids:
                parent_uid = ""
            item["parent"] = parent_uid
            item["children"] = obj.getDescendantsUIDs or []

        return item

    @view.memoize
    def get_object_by_uid(self, uid):
        """Returns the object for the given uid
        """
        return api.get_object_by_uid(uid, default=None)

    def purge_review_states(self):
        """Purges unnecessary review statuses
        """
        remove_filters = []
        setup = api.get_senaite_setup()
        if not setup.getSamplingWorkflowEnabled():
            remove_filters.append("to_be_sampled")
        if not setup.getScheduleSamplingEnabled():
            remove_filters.append("scheduled_sampling")
        if not setup.getSamplePreservationEnabled():
            remove_filters.append("to_be_preserved")
        if not setup.getRejectionReasons():
            remove_filters.append("rejected")
        if not setup.getDisposeWorkflowEnabled():
            remove_filters.append("disposed")
        if not setup.getDispatchWorkflowEnabled():
            remove_filters.append("dispatched")

        self.review_states = filter(lambda r: r.get("id") not in remove_filters,
                                    self.review_states)

    def purge_columns(self):
        """Purges unnecessary columns
        """
        remove_columns = []
        if not self.is_printing_workflow_enabled:
            remove_columns.append("Printed")

        for rv in self.review_states:
            cols = rv.get("columns", [])
            rv["columns"] = filter(lambda c: c not in remove_columns, cols)

    def add_custom_transitions(self):
        """Adds custom transitions as required
        """
        custom_transitions = []
        if self.is_printing_workflow_enabled:
            custom_transitions.append({
                "id": "print_sample",
                "title": _("Print"),
                "url": "{}/workflow_action?action={}".format(
                    self.url, "print_sample")
            })

        copy_to_new = self.get_copy_to_new_transition()
        if copy_to_new:
            custom_transitions.append(copy_to_new)

        # Allow to create a worksheet for the selected samples
        if self.can_create_worksheet():
            custom_transitions.append({
                "id": "modal_create_worksheet",
                "title": _("Create Worksheet"),
                "url": "{}/create_worksheet_modal".format(
                    api.get_url(self.context)),
                "css_class": "btn btn-outline-secondary",
                "help": _("Create a new worksheet for the selected samples")
            })

        # Allow to add labels to the selected samples
        if self.can_manage_labels():
            custom_transitions.append({
                "id": "modal_manage_labels",
                "title": _("Labels"),
                "url": "{}/manage_labels_modal".format(
                    api.get_url(self.context)),
                "css_class": "btn btn-outline-secondary",
                "help": _("Add or remove labels on the selected samples"),
            })

        for rv in self.review_states:
            rv.setdefault("custom_transitions", []).extend(custom_transitions)

    def get_copy_to_new_transition(self):
        """Returns the copy to new custom transition if the current has enough
        privileges. Returns None otherwise
        """
        base_url = None
        mtool = api.get_tool("portal_membership")
        if mtool.checkPermission(AddAnalysisRequest, self.context):
            base_url = self.url
        else:
            client = api.get_current_client()
            if client and mtool.checkPermission(AddAnalysisRequest, client):
                base_url = api.get_url(client)

        if base_url:
            return {
                "id": "copy_to_new",
                "title": _("Copy to new"),
                "url": "{}/workflow_action?action=copy_to_new".format(base_url)
            }

        return None

    def can_create_worksheet(self):
        """Checks if the create worksheet transition should be rendered or not
        """
        # check add permission for Worksheets
        if not can_add_worksheet(self.portal):
            return False

        # only available for samples in received state and with at least one
        # analysis in unassigned status
        for sample in self.get_selected_samples():
            state = api.get_workflow_status_of(sample)
            if state not in ["sample_received"]:
                return False

            # At least one analysis in unassigned status
            if not self.has_unassigned_analyses(sample):
                return False

        # restrict contexts to well known places
        if ISamples.providedBy(self.context):
            return True
        elif IBatch.providedBy(self.context):
            return True
        elif IClient.providedBy(self.context):
            return True
        else:
            return False

    def has_unassigned_analyses(self, sample):
        """Returns whether the sample passed in has at least one analysis in
        'unassigned' status
        """
        for analysis in sample.getAnalyses():
            status = api.get_review_status(analysis)
            if status == "unassigned":
                return True
        return False

    def get_selected_samples(self):
        """Returns the selected samples
        """
        payload = self.get_json()
        uids = payload.get("selected_uids", [])
        return map(api.get_object, uids)

    @property
    def is_printing_workflow_enabled(self):
        setup = api.get_senaite_setup()
        return setup.getPrintingWorkflowEnabled()

    def str_date(self, date, long_format=1, default=""):
        if not date:
            return default
        return self.ulocalized_time(date, long_format=long_format)

    def to_datetime_input_value(self, date):
        """Converts to a compatible datetime format
        """
        if not isinstance(date, DateTime):
            return ""
        return dtime.date_to_string(date, fmt="%Y-%m-%d %H:%M")

    def getDefaultAddCount(self):
        return self.context.bika_setup.getDefaultNumberOfARsToAdd()

    @property
    def show_partitions(self):
        if self.flat_listing:
            # Flat listing: every sample (partitions included) is rendered as
            # a top-level row, so no parent/children nesting is wired up
            return False
        if api.get_current_client():
            # If current user is a client contact, delegate to ShowPartitions
            return api.get_senaite_setup().getShowPartitions()
        return True

    @property
    def flat_listing(self):
        """Whether the current review state renders as a flat pool of samples

        A flat listing shows every matching sample on its own row, partitions
        included and without nesting or orphan-hiding. Used by the
        dispatched/disposed states and by add-ons such as senaite.storage
        (stored samples).
        """
        return self.review_state.get("flat_listing", False)
