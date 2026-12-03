Analysis Specification Widget
-----------------------------

The widget lists the analysis services of a specification grouped by their
category. Two categories can share the same title, e.g. a copy that was
deactivated later. The widget must list such a title only once, otherwise
the services of that category are rendered twice and the submitted form
holds a selected service twice.

Running this test from the buildout directory:

    bin/test test_textual_doctests -t AnalysisSpecificationWidget.rst

Test Setup
..........

Needed imports:

    >>> from bika.lims import api
    >>> from bika.lims.browser.widgets.analysisspecificationwidget import AnalysisSpecificationView
    >>> from plone.app.testing import TEST_USER_ID
    >>> from plone.app.testing import setRoles

Variables:

    >>> portal = self.portal
    >>> request = self.request
    >>> setup = portal.setup
    >>> bikasetup = api.get_bika_setup()
    >>> setRoles(portal, TEST_USER_ID, ["Manager"])

Show the services grouped by category:

    >>> setup.setCategoriseAnalysisServices(True)

Create two categories with the same title and a third one:

    >>> labcontact = api.create(bikasetup.bika_labcontacts, "LabContact", Firstname="Lab", Lastname="Manager")
    >>> department = api.create(setup.departments, "Department", title="Chemistry", Manager=labcontact)
    >>> acids = api.create(setup.analysiscategories, "AnalysisCategory", title="Acids", Department=department)
    >>> acids_copy = api.create(setup.analysiscategories, "AnalysisCategory", title="Acids", Department=department)
    >>> metals = api.create(setup.analysiscategories, "AnalysisCategory", title="Metals", Department=department)

Create one service in each category:

    >>> HAA = api.create(bikasetup.bika_analysisservices, "AnalysisService", title="Haloacetic acids", Keyword="HAA", Category=acids.UID())
    >>> TCA = api.create(bikasetup.bika_analysisservices, "AnalysisService", title="Trichloroacetic acid", Keyword="TCA", Category=acids_copy.UID())
    >>> Fe = api.create(bikasetup.bika_analysisservices, "AnalysisService", title="Iron", Keyword="Fe", Category=metals.UID())

Create a specification:

    >>> sampletype = api.create(setup.sampletypes, "SampleType", title="Water", Prefix="W")
    >>> rr = [{"keyword": "HAA", "uid": api.get_uid(HAA), "min": 0, "max": 1},
    ...       {"keyword": "Fe", "uid": api.get_uid(Fe), "min": 0, "max": 2}]
    >>> specification = api.create(bikasetup.bika_analysisspecs, "AnalysisSpec", title="Water Spec", SampleType=api.get_uid(sampletype), ResultsRange=rr)


Categories of the listing
.........................

Each category title is listed once:

    >>> view = AnalysisSpecificationView(specification, request)
    >>> view.update()
    >>> items = view.folderitems()
    >>> view.categories
    ['Acids', 'Metals']

Each service is listed once:

    >>> keywords = [item["Keyword"] for item in items]
    >>> sorted(filter(lambda kw: kw in ["HAA", "TCA", "Fe"], keywords))
    ['Fe', 'HAA', 'TCA']

An inactive category without services that has the title of another one
does not change this either:

    >>> metals_old = api.create(setup.analysiscategories, "AnalysisCategory", title="Metals", Department=department)
    >>> api.do_transition_for(metals_old, "deactivate")
    <...>
    >>> api.is_active(metals_old)
    False
    >>> view = AnalysisSpecificationView(specification, request)
    >>> view.update()
    >>> items = view.folderitems()
    >>> view.categories
    ['Acids', 'Metals']
