Listings
--------

Running this test from the buildout directory::

    bin/test test_textual_doctests -t Listings


Test Setup
..........

Imports:

    >>> from operator import methodcaller
    >>> from DateTime import DateTime
    >>> from bika.lims import api
    >>> from bika.lims.utils.analysisrequest import create_analysisrequest
    >>> from plone import api as ploneapi

Functional Helpers:

    >>> def timestamp(format="%Y-%m-%d"):
    ...     return DateTime().strftime(format)

    >>> def create_ar(client, **kw):
    ...     values = {}
    ...     services = []
    ...     for k, v in kw.items():
    ...         if k == "Services":
    ...             services = map(api.get_uid, v)
    ...         elif api.is_object(v):
    ...             values[k] = api.get_uid(v)
    ...         else:
    ...             values[k] = v
    ...     return create_analysisrequest(client, self.request, values, services)

Variables::

    >>> date_now = timestamp()
    >>> portal = self.portal
    >>> request = self.request
    >>> bikasetup = portal.bika_setup
    >>> setup = portal.setup

Test User:

    >>> from plone.app.testing import TEST_USER_ID
    >>> from plone.app.testing import setRoles
    >>> setRoles(portal, TEST_USER_ID, ['Manager', 'Sampler'])


Prepare Test Environment
........................

Setupitems:

    >>> clients = portal.clients
    >>> sampletypes = setup.sampletypes
    >>> samplepoints = setup.samplepoints
    >>> analysiscategories = setup.analysiscategories
    >>> analysisservices = bikasetup.bika_analysisservices
    >>> bikasetup.setSamplingWorkflowEnabled(True)

Create Clients:

    >>> cl1 = api.create(clients, "Client", Name="Client1", ClientID="C1")
    >>> cl2 = api.create(clients, "Client", Name="Client2", ClientID="C2")
    >>> cl3 = api.create(clients, "Client", Name="Client3", ClientID="C3")

Create some Contact(s):

    >>> c1 = api.create(cl1, "Contact", Firstname="Client", Surname="1")
    >>> c2 = api.create(cl2, "Contact", Firstname="Client", Surname="2")
    >>> c3 = api.create(cl3, "Contact", Firstname="Client", Surname="3")

Create some Sample Types:

    >>> st1 = api.create(sampletypes, "SampleType", Prefix="s1", MinimumVolume="100 ml")
    >>> st2 = api.create(sampletypes, "SampleType", Prefix="s2", MinimumVolume="200 ml")
    >>> st3 = api.create(sampletypes, "SampleType", Prefix="s3", MinimumVolume="300 ml")

Create some Sample Points:

    >>> sp1 = api.create(samplepoints, "SamplePoint", title="Sample Point 1")
    >>> sp2 = api.create(samplepoints, "SamplePoint", title="Sample Point 2")
    >>> sp3 = api.create(samplepoints, "SamplePoint", title="Sample Point 3")

Create some Analysis Categories:

    >>> ac1 = api.create(analysiscategories, "AnalysisCategory", title="Analysis Category 1")
    >>> ac2 = api.create(analysiscategories, "AnalysisCategory", title="Analysis Category 2")
    >>> ac3 = api.create(analysiscategories, "AnalysisCategory", title="Analysis Category 3")

Create some Analysis Services:

    >>> as1 = api.create(analysisservices, "AnalysisService", title="Analysis Service 1", ShortTitle="AS1", Category=ac1, Keyword="AS1", Price="10")
    >>> as2 = api.create(analysisservices, "AnalysisService", title="Analysis Service 2", ShortTitle="AS1", Category=ac2, Keyword="AS1", Price="20")
    >>> as3 = api.create(analysisservices, "AnalysisService", title="Analysis Service 3", ShortTitle="AS1", Category=ac3, Keyword="AS1", Price="30")

Create some Analysis Requests:

    >>> ar11 = create_ar(cl1, Contact=c1, SamplingDate=date_now, DateSampled=date_now, SampleType=st1, Priority='1', Services=[as1])
    >>> ar12 = create_ar(cl1, Contact=c1, SamplingDate=date_now, DateSampled=date_now, SampleType=st1, Priority='2', Services=[as1])
    >>> ar13 = create_ar(cl1, Contact=c1, SamplingDate=date_now, DateSampled=date_now, SampleType=st1, Priority='3', Services=[as1])

    >>> ar21 = create_ar(cl2, Contact=c2, SamplingDate=date_now, DateSampled=date_now, SampleType=st2, Priority='1', Services=[as2])
    >>> ar22 = create_ar(cl2, Contact=c2, SamplingDate=date_now, DateSampled=date_now, SampleType=st2, Priority='2', Services=[as2])
    >>> ar23 = create_ar(cl2, Contact=c2, SamplingDate=date_now, DateSampled=date_now, SampleType=st2, Priority='3', Services=[as2])

    >>> ar31 = create_ar(cl3, Contact=c3, SamplingDate=date_now, DateSampled=date_now, SampleType=st3, Priority='1', Services=[as3])
    >>> ar32 = create_ar(cl3, Contact=c3, SamplingDate=date_now, DateSampled=date_now, SampleType=st3, Priority='2', Services=[as3])
    >>> ar33 = create_ar(cl3, Contact=c3, SamplingDate=date_now, DateSampled=date_now, SampleType=st3, Priority='3', Services=[as3])


Listing View
............


    >>> from senaite.app.listing.view import ListingView
    >>> context = portal.samples
    >>> request = self.request
    >>> listing = ListingView(context, request)
    >>> listing
    <senaite.app.listing.view.ListingView object at 0x...>

Setup the view to behave like the `SamplesView`:

    >>> from senaite.core.catalog import SAMPLE_CATALOG

    >>> listing.catalog = SAMPLE_CATALOG
    >>> listing.contentFilter = {
    ...     'sort_on': 'created',
    ...     'sort_order': 'reverse',
    ...     'path': {"query": "/", "level": 0},
    ...     'is_active': True,}

The listing view should now return all created ARs:

    >>> results = listing.search()
    >>> len(results)
    9

Searching for a value should work:

    >>> results = listing.search(searchterm="s1")
    >>> len(results)
    3

    >>> map(lambda x: x.getObject().getSampleType().getPrefix(), results)
    ['s1', 's1', 's1']

    >>> results = listing.search(searchterm="C3")
    >>> map(lambda x: x.getObject().getClient(), results)
    [<Client at /plone/clients/client-3>, <Client at /plone/clients/client-3>, <Client at /plone/clients/client-3>]

The search does not load the results. The listing loads those of the current
page only and takes the total from the number of results:

    >>> from ZTUtils.Lazy import Lazy
    >>> isinstance(listing.search(), Lazy)
    True

    >>> listing.pagesize = 4
    >>> len(listing._fetch_brains())
    4
    >>> listing.total
    9
    >>> len(listing._fetch_brains(8))
    1
    >>> del listing.pagesize

A listing that decides in `isItemAllowed` which results are listed goes
through all of them:

    >>> class ClientListing(ListingView):
    ...     def isItemAllowed(self, obj):
    ...         return "/client-1/" in obj.getPath()

    >>> client_listing = ClientListing(context, request)
    >>> client_listing.catalog = SAMPLE_CATALOG
    >>> client_listing.contentFilter = dict(listing.contentFilter)
    >>> listing.is_overridden("isItemAllowed")
    False
    >>> client_listing.is_overridden("isItemAllowed")
    True
    >>> results = client_listing.search()
    >>> isinstance(results, list)
    True
    >>> len(results)
    3

Create SampleView:

    >>> from senaite.core.browser.samples.view import SamplesView
    >>> samples_view = SamplesView(context, request)
    >>> samples_view
    <senaite.core.browser.samples.view.SamplesView object at 0x...>
    >>> samples_view.roles = ['Manager',]
    >>> samples_view.member = ploneapi.user.get_current()
    >>> items = samples_view.folderitems()
    >>> len(items)
    9
    >>> 'getDateSampled' in items[0]
    True
    >>> 'getDateSampled' in items[0]['allow_edit']
    True
    >>> samples_view.columns['getDateSampled']['type']
    'datetime'

Sample Points column filters
............................

Sample Type titles must be indexed for each assigned Sample Point, including
points assigned to more than one type:

    >>> from senaite.core.browser.controlpanel.samplepoints.view import SamplePointsView
    >>> st1.setTitle("Filter Water")
    >>> st2.setTitle("Filter Soil")
    >>> sp1.setSampleTypes([api.get_uid(st1), api.get_uid(st2)])
    >>> sp2.setSampleTypes([api.get_uid(st2)])
    >>> sp1.reindexObject()
    >>> sp2.reindexObject()
    >>> points_view = SamplePointsView(samplepoints, request)
    >>> filter_key = "{}_column_filters".format(points_view.get_form_id())
    >>> request.form[filter_key] = {"SampleTypes": "Filter Water"}
    >>> catalog = points_view.get_catalog()
    >>> query = points_view.apply_column_filters(dict(points_view.contentFilter))
    >>> [brain.getObject() for brain in catalog(query)] == [sp1]
    True
    >>> request.form[filter_key] = {"SampleTypes": "Filter Soil"}
    >>> query = points_view.apply_column_filters(dict(points_view.contentFilter))
    >>> set(brain.UID for brain in catalog(query)) == set(map(api.get_uid, [sp1, sp2]))
    True
    >>> del request.form[filter_key]

Sorting by Sample Types must keep unassigned points and order assigned points
by their type titles in both directions:

    >>> sp1.setSampleTypes([api.get_uid(st1)])
    >>> sp3.setSampleTypes([])
    >>> sp1.reindexObject()
    >>> sp3.reindexObject()
    >>> point_uids = map(api.get_uid, [sp1, sp2, sp3])
    >>> points_view.contentFilter["UID"] = point_uids
    >>> sort_key = "{}_sort_on".format(points_view.get_form_id())
    >>> order_key = "{}_sort_order".format(points_view.get_form_id())
    >>> request.form[sort_key] = points_view.columns["SampleTypes"]["index"]
    >>> request.form[order_key] = "ascending"
    >>> query = points_view.get_catalog_query()
    >>> query["sort_on"]
    'sampletype_title'
    >>> [brain.UID for brain in catalog(query)] == map(api.get_uid, [sp3, sp2, sp1])
    True
    >>> request.form[order_key] = "descending"
    >>> query = points_view.get_catalog_query()
    >>> [brain.UID for brain in catalog(query)] == map(api.get_uid, [sp1, sp2, sp3])
    True

Points assigned to multiple types must also remain visible exactly once:

    >>> sp1.setSampleTypes([api.get_uid(st1), api.get_uid(st2)])
    >>> sp1.reindexObject()
    >>> sorted(brain.UID for brain in catalog(points_view.get_catalog_query())) == sorted(point_uids)
    True
    >>> request.form[order_key] = "ascending"
    >>> sorted(brain.UID for brain in catalog(points_view.get_catalog_query())) == sorted(point_uids)
    True
    >>> del request.form[sort_key]
    >>> del request.form[order_key]
