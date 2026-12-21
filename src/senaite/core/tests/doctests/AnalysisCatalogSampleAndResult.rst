Analyses cataloged by their sample and their result
---------------------------------------------------

The analysis catalog indexes the sample point, the batch and the date
sampled of the sample an analysis belongs to, so that analyses can be
searched by them without searching the samples first: the results of one
sample point, of one batch, or of the samples taken last month. When one of
these fields of the sample changes, its analyses follow in the catalog.

It also keeps what a chart or a count of results needs, so that they can be
read from the catalog without loading the analyses: the result as a number,
whether it is at a detection limit, the range of its specification, whether
it is out of that range, and who submitted it.

Running this test from the buildout directory:

    bin/test test_textual_doctests -t AnalysisCatalogSampleAndResult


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
    >>> from senaite.core.upgrade import v02_07_000

Variables:

    >>> portal = self.portal
    >>> request = self.request
    >>> setup = portal.setup
    >>> bikasetup = portal.bika_setup

We need to create some basic objects for the test:

    >>> setRoles(portal, TEST_USER_ID, ["LabManager", "Manager"])
    >>> client = api.create(portal.clients, "Client", Name="Happy Hills",
    ...                     ClientID="HH")
    >>> contact = api.create(client, "Contact", Firstname="Rita",
    ...                      Lastname="Mohale")
    >>> sampletype = api.create(setup.sampletypes, "SampleType",
    ...                         title="Water", Prefix="W")
    >>> labcontact = api.create(bikasetup.bika_labcontacts, "LabContact",
    ...                         Firstname="Lab", Lastname="Manager")
    >>> department = api.create(setup.departments, "Department",
    ...                         title="Chemistry", Manager=labcontact)
    >>> category = api.create(setup.analysiscategories, "AnalysisCategory",
    ...                       title="Metals", Department=department)
    >>> Cu = api.create(bikasetup.bika_analysisservices, "AnalysisService",
    ...                 title="Copper", Keyword="Cu", Category=category.UID())
    >>> Fe = api.create(bikasetup.bika_analysisservices, "AnalysisService",
    ...                 title="Iron", Keyword="Fe", Category=category.UID())
    >>> Odour = api.create(bikasetup.bika_analysisservices, "AnalysisService",
    ...                    title="Odour", Keyword="Odour",
    ...                    Category=category.UID(), ResultType="string")

A specification of the sample type for copper and iron:

    >>> ranges = [
    ...     {"keyword": "Cu", "min": "10", "max": "20"},
    ...     {"keyword": "Fe", "min": "0", "max": "10", "warn_max": "10.5"},
    ... ]
    >>> specification = api.create(bikasetup.bika_analysisspecs,
    ...                            "AnalysisSpec", title="Water",
    ...                            SampleType=sampletype.UID(),
    ...                            ResultsRange=ranges)

    >>> outflow = api.create(setup.samplepoints, "SamplePoint",
    ...                      title="Outflow")
    >>> tap = api.create(setup.samplepoints, "SamplePoint", title="Tap")
    >>> batch = api.create(portal.batches, "Batch", title="June")
    >>> other_batch = api.create(portal.batches, "Batch", title="July")

A sample with two analyses, at the outflow, in the batch of June:

    >>> sampled = DateTime("2026-06-15 10:00")
    >>> values = {
    ...     "Client": client.UID(),
    ...     "Contact": contact.UID(),
    ...     "DateSampled": sampled,
    ...     "SampleType": sampletype.UID(),
    ...     "SamplePoint": outflow.UID(),
    ...     "Batch": batch.UID(),
    ... }
    >>> sample = create_analysisrequest(client, request, values,
    ...                                 [Cu.UID(), Fe.UID()])

Helper to find the analyses by an index:

    >>> def keywords(**query):
    ...     query["portal_type"] = "Analysis"
    ...     brains = api.search(query, ANALYSIS_CATALOG)
    ...     return sorted(str(brain.getKeyword) for brain in brains)


The indexes
...........

The analyses are found by the sample point of their sample:

    >>> keywords(getSamplePointUID=outflow.UID())
    ['Cu', 'Fe']
    >>> keywords(getSamplePointUID=tap.UID())
    []

by its batch:

    >>> keywords(getBatchUID=batch.UID())
    ['Cu', 'Fe']

and by the date it was sampled:

    >>> june = {"query": [DateTime("2026-06-01"), DateTime("2026-06-30")],
    ...         "range": "min:max"}
    >>> keywords(getDateSampled=june)
    ['Cu', 'Fe']

An analysis tells the same values:

    >>> analysis = sample.getAnalyses(full_objects=True)[0]
    >>> analysis.getSamplePointUID() == outflow.UID()
    True
    >>> analysis.getBatchUID() == batch.UID()
    True


Changes of the sample
.....................

A sample that moves to another sample point takes its analyses along:

    >>> sample.setSamplePoint(tap)
    >>> keywords(getSamplePointUID=tap.UID())
    ['Cu', 'Fe']
    >>> keywords(getSamplePointUID=outflow.UID())
    []

likewise to another batch:

    >>> sample.setBatch(other_batch.UID())
    >>> keywords(getBatchUID=other_batch.UID())
    ['Cu', 'Fe']
    >>> keywords(getBatchUID=batch.UID())
    []

and when the date it was sampled is corrected:

    >>> sample.setDateSampled(DateTime("2026-07-02 08:00"))
    >>> keywords(getDateSampled=june)
    []

A sample point cleared leaves the analyses without one:

    >>> sample.setSamplePoint(None)
    >>> keywords(getSamplePointUID=tap.UID())
    []


The result
..........

A second sample with the specification, received and its results submitted:

    >>> values["Specification"] = specification.UID()
    >>> values["SamplePoint"] = tap.UID()
    >>> tested = create_analysisrequest(client, request, values,
    ...                                 [Cu.UID(), Fe.UID(), Odour.UID()])
    >>> success = do_action_for(tested, "receive")
    >>> results = {"Cu": "25", "Fe": "4.2", "Odour": "earthy"}
    >>> for analysis in tested.getAnalyses(full_objects=True):
    ...     analysis.setResult(results[analysis.getKeyword()])
    ...     success = do_action_for(analysis, "submit")

Helper to read a brain of the second sample by its keyword:

    >>> def brain_of(keyword):
    ...     brains = api.search({"portal_type": "Analysis",
    ...                          "getKeyword": keyword,
    ...                          "getAncestorsUIDs": tested.UID()},
    ...                         ANALYSIS_CATALOG)
    ...     return brains[0]

The results out of the range of their specification are found by it:

    >>> keywords(is_out_of_range=True)
    ['Cu']
    >>> keywords(is_out_of_range=False, getSamplePointUID=tap.UID())
    ['Fe', 'Odour']

and by who submitted them:

    >>> keywords(getSubmittedBy=TEST_USER_ID)
    ['Cu', 'Fe', 'Odour']

A brain tells the result as a number and the range of the specification,
with the warning limits the range has, which are the limits themselves when
the specification sets none:

    >>> brain_of("Cu").numeric_result
    25.0
    >>> sorted(brain_of("Cu").results_range.items())
    [('max', 20.0), ('min', 10.0), ('warn_max', 20.0), ('warn_min', 10.0)]
    >>> sorted(brain_of("Fe").results_range.items())
    [('max', 10.0), ('min', 0.0), ('warn_max', 10.5), ('warn_min', 0.0)]
    >>> brain_of("Cu").detection_limit
    ''

A text is no number, and is never out of range:

    >>> brain_of("Odour").numeric_result is None
    True
    >>> brain_of("Odour").is_out_of_range
    False


The upgrade
...........

An existing site gets the indexes and the columns from the upgrade step,
which catalogs every analysis once. A catalog without them:

    >>> catalog = api.get_tool(ANALYSIS_CATALOG)
    >>> for index, index_type in v02_07_000.NEW_ANALYSIS_INDEXES:
    ...     if index in catalog.indexes():
    ...         catalog.delIndex(index)
    >>> for column in v02_07_000.NEW_ANALYSIS_COLUMNS:
    ...     if column in catalog.schema():
    ...         catalog.delColumn(column)

has them again, filled, after the step:

    >>> v02_07_000.index_analyses_by_sample_and_result(portal.portal_setup)
    >>> keywords(is_out_of_range=True)
    ['Cu']
    >>> keywords(getSamplePointUID=tap.UID())
    ['Cu', 'Fe', 'Odour']
    >>> brain_of("Cu").numeric_result
    25.0
