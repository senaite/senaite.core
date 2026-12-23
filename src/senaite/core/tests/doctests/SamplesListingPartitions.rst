Samples listing partition visibility
------------------------------------

The samples listing shows sample partitions nested under their primary
sample, also when only the partition matches the current filter, e.g. a
partition still in progress while its primary sample is published. The
primary is then listed in place of the partition. This keeps the
pagination counts correct because the replacement happens at search time,
before the result is counted and sliced.

Running this test from the buildout directory:

    bin/test test_textual_doctests -t SamplesListingPartitions


Test Setup
..........

Imports:

    >>> from DateTime import DateTime
    >>> from bika.lims import api
    >>> from senaite.core.catalog import SAMPLE_CATALOG
    >>> from senaite.core.browser.samples.view import SamplesView
    >>> from bika.lims.utils.analysisrequest import create_analysisrequest
    >>> from bika.lims.utils.analysisrequest import create_partition
    >>> from bika.lims.workflow import doActionFor as do_action_for

Functional helpers:

    >>> def timestamp(format="%Y-%m-%d"):
    ...     return DateTime().strftime(format)

Variables:

    >>> date_now = timestamp()
    >>> portal = self.portal
    >>> request = self.request
    >>> setup = portal.setup
    >>> bika_setup = portal.bika_setup
    >>> sampletypes = setup.sampletypes
    >>> analysiscategories = setup.analysiscategories
    >>> bika_analysisservices = bika_setup.bika_analysisservices

Test user — Lab Manager:

    >>> from plone.app.testing import TEST_USER_ID
    >>> from plone.app.testing import setRoles
    >>> setRoles(portal, TEST_USER_ID, ['Manager', 'LabManager'])


Setup Client, Contact, SampleType and AnalysisService
.....................................................

    >>> clients = self.portal.clients
    >>> client = api.create(clients, "Client", Name="ACME", ClientID="A")
    >>> contact = api.create(client, "Contact", Firstname="John", Surname="Doe")
    >>> sampletype = api.create(sampletypes, "SampleType",
    ...     Prefix="water", MinimumVolume="100 ml")
    >>> category = api.create(analysiscategories, "AnalysisCategory",
    ...     title="Water")
    >>> service = api.create(bika_analysisservices, "AnalysisService",
    ...     title="PH", ShortTitle="ph", Category=category, Keyword="PH")


Create a primary sample with two partitions
............................................

    >>> values = {
    ...     "Client": client.UID(),
    ...     "Contact": contact.UID(),
    ...     "SamplingDate": date_now,
    ...     "DateSampled": date_now,
    ...     "SampleType": sampletype.UID(),
    ... }
    >>> primary = create_analysisrequest(client, request, values,
    ...                                  [service.UID()])
    >>> part1 = create_partition(primary, request, primary.getAnalyses())
    >>> part2 = create_partition(primary, request, primary.getAnalyses())


`hide_nested_partitions` lists the root samples
...............................................

    >>> view = SamplesView(portal, request)

Helper to fetch brains for a set of samples and run the filter:

    >>> catalog = api.get_tool(SAMPLE_CATALOG)
    >>> def visible_ids(samples):
    ...     uids = [api.get_uid(s) for s in samples]
    ...     brains = catalog(UID=uids)
    ...     visible = view.hide_nested_partitions(brains)
    ...     return sorted([api.get_id(b) for b in visible])

When the primary and its partitions are all in the result, only the
primary is listed; the partitions nest under it:

    >>> visible_ids([primary, part1, part2])
    ['water-0001']

When the primary is not part of the result, it is listed in place of its
partitions, once:

    >>> visible_ids([part1, part2])
    ['water-0001']

    >>> visible_ids([part1])
    ['water-0001']

The partitions then nest under the primary, because the primary counts as
a listed row:

    >>> brains = catalog(UID=[api.get_uid(part1)])
    >>> _ = view.hide_nested_partitions(brains)
    >>> view._listed_uids == set([api.get_uid(primary)])
    True

The primary of a partition of a partition is its root sample:

    >>> part11 = create_partition(part1, request, part1.getAnalyses())
    >>> visible_ids([part11])
    ['water-0001']

A partition whose primary the current user cannot see is listed on its
own:

    >>> view.get_sample_brain = lambda uid: None
    >>> visible_ids([part1])
    ['water-0001-P01']
    >>> del view.get_sample_brain


The filter drives the listed-UIDs cache for folderitem
.......................................................

After filtering a full result set, only the primary UID is cached as a
listed row, so a nested partition does not carry a parent reference:

    >>> brains = catalog(UID=[api.get_uid(primary),
    ...                       api.get_uid(part1), api.get_uid(part2)])
    >>> _ = view.hide_nested_partitions(brains)
    >>> api.get_uid(primary) in view._listed_uids
    True
    >>> api.get_uid(part1) in view._listed_uids
    False


Flat listings render every sample on its own, without nesting
.............................................................

Some review states (e.g. the dispatched/disposed pools, or the stored
samples added by senaite.storage) are flat pools: every matching sample,
partitions included, is shown as a top-level row. Such a state carries a
`flat_listing` flag:

    >>> view = SamplesView(portal, request)
    >>> state_key = "%s_review_state" % view.form_id

    >>> request.form[state_key] = "dispatched"
    >>> view.flat_listing
    True

A flat listing disables the partition nesting, so `folderitem` wires up no
parent/children references:

    >>> view.show_partitions
    False

A regular review state nests the partitions:

    >>> request.form[state_key] = "default"
    >>> view.flat_listing
    False
    >>> view.show_partitions
    True


Published samples with partitions in progress
.............................................

A sample is listed as published only when all its partitions are finished
as well. Otherwise it stays under "Active" with its partitions, so that
open work does not disappear among the published samples.

The view memoizes the catalog brains of the primaries in the request,
for all views of the same request. A new state would only show in the next
request, so the helper that sets it drops that cache:

    >>> from senaite.core.workflow import SAMPLE_WORKFLOW
    >>> from zope.annotation.interfaces import IAnnotations
    >>> wf_tool = api.get_tool("portal_workflow")
    >>> def set_state(sample, state):
    ...     status = wf_tool.getStatusOf(SAMPLE_WORKFLOW, sample)
    ...     status["review_state"] = state
    ...     wf_tool.setStatusOf(SAMPLE_WORKFLOW, sample, status)
    ...     sample.reindexObject()
    ...     IAnnotations(request).pop("plone.memoize", None)

The primary and one partition are published, the other partition and the
partition of the first partition are still received:

    >>> set_state(primary, "published")
    >>> set_state(part1, "published")
    >>> request.form[state_key] = "published"
    >>> view = SamplesView(portal, request)

    >>> visible_ids([primary, part1])
    []

Once all partitions are published, cancelled or invalid, the sample is
listed:

    >>> set_state(part2, "published")
    >>> set_state(part11, "cancelled")
    >>> visible_ids([primary, part1, part2])
    ['water-0001']

The other filters are not affected:

    >>> set_state(part2, "sample_received")
    >>> request.form[state_key] = "default"
    >>> view = SamplesView(portal, request)
    >>> visible_ids([part2])
    ['water-0001']


Expanding a sample keeps its partitions
.......................................

The rows of an expanded sample are queried by the UIDs of its partitions,
see `get_children` of the listing. The replacement must not run for that
query: every partition would come back as the primary itself, and the
listing would nest the expanded sample under itself.

    >>> request.form[state_key] = "default"
    >>> view = SamplesView(portal, request)
    >>> view.contentFilter = {
    ...     "UID": [api.get_uid(part1), api.get_uid(part2)]}
    >>> sorted([api.get_id(brain) for brain in view.search()])
    ['water-0001-P01', 'water-0001-P02']

Without that query the primary takes their place, as before:

    >>> view = SamplesView(portal, request)
    >>> visible_ids([part1, part2])
    ['water-0001']


Root samples are searched directly
..................................

Replacing partitions by their primary sample needs all results of the
query. The listing avoids that when the catalog finds the same samples on
its own: it loads the partitions the query finds and asks the catalog for
root samples only, so that only the samples of the current page are loaded.

Two samples without partitions:

    >>> single1 = create_analysisrequest(client, request, values,
    ...                                  [service.UID()])
    >>> single2 = create_analysisrequest(client, request, values,
    ...                                  [service.UID()])
    >>> all_ids = sorted(map(api.get_id, [primary, single1, single2]))

The filter for all samples finds the partitions and their primary sample.
The results of the catalog are kept, they are loaded when they are accessed:

    >>> from ZTUtils.Lazy import Lazy
    >>> request.form[state_key] = "all"
    >>> view = SamplesView(portal, request)
    >>> view.get_unmatched_roots()
    []
    >>> view.get_root_samples_query()
    {'isRootAncestor': True}
    >>> brains = view.search()
    >>> isinstance(brains, Lazy)
    True
    >>> sorted(map(api.get_id, brains)) == all_ids
    True

The primary sample is published, one of its partitions is not. The active
samples find that partition, but not its primary sample, which is listed in
place of the partition. All results are processed then:

    >>> request.form[state_key] = "default"
    >>> view = SamplesView(portal, request)
    >>> map(api.get_id, view.get_unmatched_roots())
    ['water-0001']
    >>> view.get_root_samples_query() is None
    True
    >>> brains = view.search()
    >>> isinstance(brains, list)
    True
    >>> sorted(map(api.get_id, brains)) == all_ids
    True

No partition is searched for when the query is restricted to primary samples
already, e.g. for a client contact with the partitions hidden:

    >>> view = SamplesView(portal, request)
    >>> view.contentFilter["isRootAncestor"] = True
    >>> view.get_unmatched_roots()
    []

The filter for published samples hides a sample with a partition in
progress. The catalog is asked to leave it out:

    >>> set_state(single1, "published")
    >>> request.form[state_key] = "published"
    >>> view = SamplesView(portal, request)
    >>> view.get_unfinished_root_uids() == [api.get_uid(primary)]
    True
    >>> query = view.get_root_samples_query()
    >>> query == {
    ...     "isRootAncestor": True,
    ...     "UID": {"not": [api.get_uid(primary)]}}
    True
    >>> brains = view.search()
    >>> isinstance(brains, Lazy)
    True
    >>> map(api.get_id, brains) == [api.get_id(single1)]
    True

Without a partition in progress the sample is listed again:

    >>> set_state(part2, "published")
    >>> view = SamplesView(portal, request)
    >>> view.get_unfinished_root_uids()
    []
    >>> view.get_root_samples_query()
    {'isRootAncestor': True}
    >>> brains = view.search()
    >>> isinstance(brains, Lazy)
    True
    >>> published_ids = sorted(map(api.get_id, [primary, single1]))
    >>> sorted(map(api.get_id, brains)) == published_ids
    True

A cancelled primary sample with published partitions is not found by the
query, but listed in place of its partitions. All results are processed:

    >>> set_state(primary, "cancelled")
    >>> view = SamplesView(portal, request)
    >>> map(api.get_id, view.get_unmatched_roots())
    ['water-0001']
    >>> view.get_root_samples_query() is None
    True
    >>> brains = view.search()
    >>> isinstance(brains, list)
    True
    >>> sorted(map(api.get_id, brains)) == published_ids
    True
