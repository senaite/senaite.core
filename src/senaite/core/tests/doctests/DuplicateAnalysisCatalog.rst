Duplicate analyses in the catalog
=================================

A duplicate analysis lives in a worksheet, but takes values like the
priority or the sample point from the sample of the analysis it
duplicates. When such a value
of the sample changes, the duplicates are reindexed together with the
analyses of the sample.

Running this test from the buildout directory:

    bin/test test_textual_doctests -t DuplicateAnalysisCatalog


Test Setup
..........

Needed Imports:

    >>> from bika.lims import api
    >>> from bika.lims.utils.analysisrequest import create_analysisrequest
    >>> from bika.lims.workflow import doActionFor as do_action_for
    >>> from DateTime import DateTime
    >>> from plone.app.testing import setRoles
    >>> from plone.app.testing import TEST_USER_ID
    >>> from senaite.core.catalog import ANALYSIS_CATALOG

Functional Helpers:

    >>> def new_sample(services):
    ...     values = {
    ...         "Client": client.UID(),
    ...         "Contact": contact.UID(),
    ...         "DateSampled": DateTime().strftime("%Y-%m-%d"),
    ...         "SampleType": sampletype.UID()}
    ...     service_uids = map(api.get_uid, services)
    ...     return create_analysisrequest(client, request, values, service_uids)

    >>> def indexed_priority(analysis):
    ...     catalog = api.get_tool(ANALYSIS_CATALOG)
    ...     query = {"UID": api.get_uid(analysis)}
    ...     brain = catalog(query)[0]
    ...     return str(brain.getPrioritySortkey).split(".")[0]

Variables:

    >>> portal = self.portal
    >>> request = self.request
    >>> setup = portal.setup
    >>> bikasetup = portal.bika_setup

We need to create some basic objects for the test:

    >>> setRoles(portal, TEST_USER_ID, ["LabManager"])
    >>> client = api.create(portal.clients, "Client", Name="Happy Hills", ClientID="HH")
    >>> contact = api.create(client, "Contact", Firstname="Rita", Lastname="Mohale")
    >>> sampletype = api.create(setup.sampletypes, "SampleType", title="Water", Prefix="W")
    >>> labcontact = api.create(bikasetup.bika_labcontacts, "LabContact", Firstname="Lab", Lastname="Manager")
    >>> department = api.create(setup.departments, "Department", title="Chemistry", Manager=labcontact)
    >>> category = api.create(setup.analysiscategories, "AnalysisCategory", title="Metals", Department=department)
    >>> Cu = api.create(bikasetup.bika_analysisservices, "AnalysisService", title="Copper", Keyword="Cu", Category=category.UID())
    >>> samplepoint = api.create(setup.samplepoints, "SamplePoint", title="Well 1")


Priority of the sample
......................

Create a sample, receive it and add its analysis with a duplicate to a
worksheet:

    >>> sample = new_sample([Cu])
    >>> success = do_action_for(sample, "receive")
    >>> analysis = sample.getAnalyses(full_objects=True)[0]
    >>> worksheet = api.create(portal.worksheets, "Worksheet")
    >>> worksheet.addAnalysis(analysis)
    >>> duplicate = worksheet.addDuplicateAnalyses(1)[0]

Analysis and duplicate are indexed with the priority of the sample:

    >>> sample.getPriority()
    '3'
    >>> indexed_priority(analysis)
    '3'
    >>> indexed_priority(duplicate)
    '3'

When the priority of the sample changes, both are reindexed:

    >>> sample.setPriority("1")
    >>> indexed_priority(analysis)
    '1'
    >>> indexed_priority(duplicate)
    '1'


Sample point of the sample
..........................

The analyses are searched by the sample point of their sample. When it
changes, the duplicates are reindexed as well:

    >>> def indexed_sample_point(analysis):
    ...     catalog = api.get_tool(ANALYSIS_CATALOG)
    ...     query = {"UID": api.get_uid(analysis),
    ...              "getSamplePointUID": api.get_uid(samplepoint)}
    ...     return len(catalog(query)) == 1

    >>> indexed_sample_point(duplicate)
    False

    >>> sample.setSamplePoint(samplepoint)
    >>> indexed_sample_point(analysis)
    True
    >>> indexed_sample_point(duplicate)
    True
