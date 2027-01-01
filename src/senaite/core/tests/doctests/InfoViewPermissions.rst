Permissions of the info views and of the worksheet assignment
-------------------------------------------------------------

The popups with the details of a report or of an analysis, and the views that
set the analyst and the instrument of a worksheet, apply the permissions of
the current user.

Running this test from the buildout directory:

    bin/test test_textual_doctests -t InfoViewPermissions


Test Setup
..........

Imports:

    >>> from DateTime import DateTime
    >>> from bika.lims import api
    >>> from bika.lims.utils.analysisrequest import create_analysisrequest
    >>> from bika.lims.workflow import doActionFor as do_action_for
    >>> from plone import api as ploneapi
    >>> from plone.app.testing import TEST_USER_ID
    >>> from plone.app.testing import TEST_USER_NAME
    >>> from plone.app.testing import TEST_USER_PASSWORD
    >>> from plone.app.testing import login
    >>> from plone.app.testing import logout
    >>> from plone.app.testing import setRoles
    >>> from zExceptions import Unauthorized

Variables:

    >>> portal = self.portal
    >>> request = self.request
    >>> setup = portal.setup
    >>> bika_setup = portal.bika_setup
    >>> date_now = DateTime().strftime("%Y-%m-%d")

Functional helpers:

    >>> def new_client(name, client_id):
    ...     client = api.create(portal.clients, "Client",
    ...                         Name=name, ClientID=client_id)
    ...     contact = api.create(client, "Contact",
    ...                          Firstname=name, Surname="Contact")
    ...     user = ploneapi.user.create(
    ...         email="{}@example.com".format(client_id.lower()),
    ...         username="user-{}".format(client_id.lower()),
    ...         password=TEST_USER_PASSWORD)
    ...     contact.setUser(user)
    ...     return client, contact

    >>> def new_sample(client, contact):
    ...     values = {
    ...         "Client": client.UID(),
    ...         "Contact": contact.UID(),
    ...         "DateSampled": date_now,
    ...         "SampleType": sampletype.UID(),
    ...     }
    ...     sample = create_analysisrequest(
    ...         client, request, values, [service.UID()])
    ...     do_action_for(sample, "receive")
    ...     return sample

    >>> def info_view(name, context, **form):
    ...     request.form.clear()
    ...     request.form.update(form)
    ...     return api.get_view(name, context, request)

Test user:

    >>> setRoles(portal, TEST_USER_ID, ["Manager", "LabManager"])

Setup objects:

    >>> sampletype = api.create(setup.sampletypes, "SampleType",
    ...     Prefix="water", MinimumVolume="100 ml")
    >>> category = api.create(setup.analysiscategories, "AnalysisCategory",
    ...     title="Water")
    >>> service = api.create(bika_setup.bika_analysisservices,
    ...     "AnalysisService", title="PH", Category=category, Keyword="PH")
    >>> uid_service = api.get_uid(service)

Two clients, each with a contact that is linked to a user, and a sample:

    >>> client_a, contact_a = new_client("Alpha", "A")
    >>> client_b, contact_b = new_client("Beta", "B")
    >>> sample_a = new_sample(client_a, contact_a)
    >>> sample_b = new_sample(client_b, contact_b)
    >>> analysis_b = sample_b.getAnalyses(full_objects=True)[0]
    >>> uid_analysis_b = api.get_uid(analysis_b)

A report of the sample of the second client, and a worksheet:

    >>> report_b = api.create(sample_b, "ResultsReport")
    >>> uid_report_b = api.get_uid(report_b)
    >>> worksheet = api.create(portal.worksheets, "Worksheet")


Details of a report
...................

A lab manager is allowed to view the details of the report:

    >>> view = info_view("analysisreport_info", portal, report_uid=uid_report_b)
    >>> view.can_view_report()
    True

So is the user of the second client:

    >>> login(portal, "user-b")
    >>> view = info_view("analysisreport_info", client_b, report_uid=uid_report_b)
    >>> view.can_view_report()
    True

The user of the first client is not:

    >>> login(portal, "user-a")
    >>> view = info_view("analysisreport_info", client_a, report_uid=uid_report_b)
    >>> view.can_view_report()
    False
    >>> view()
    Traceback (most recent call last):
    ...
    Unauthorized: Not allowed to view this report

Neither is a visitor without a login:

    >>> logout()
    >>> view = info_view("analysisreport_info", portal, report_uid=uid_report_b)
    >>> view()
    Traceback (most recent call last):
    ...
    Unauthorized: Not allowed to view this report

    >>> sample_b.restrictedTraverse("@@analysisreport_info")
    Traceback (most recent call last):
    ...
    Unauthorized: ...


Details of an analysis
......................

A lab manager gets the details of the analysis:

    >>> login(portal, TEST_USER_NAME)
    >>> view = info_view("analysisservice_info", sample_b,
    ...                  service_uid=uid_service, analysis_uid=uid_analysis_b)
    >>> "PH" in view()
    True

So does the user of the second client:

    >>> login(portal, "user-b")
    >>> view = info_view("analysisservice_info", sample_b,
    ...                  service_uid=uid_service, analysis_uid=uid_analysis_b)
    >>> "PH" in view()
    True

The user of the first client does not:

    >>> login(portal, "user-a")
    >>> view = info_view("analysisservice_info", sample_a,
    ...                  service_uid=uid_service, analysis_uid=uid_analysis_b)
    >>> view()
    Traceback (most recent call last):
    ...
    Unauthorized: Not allowed to view this analysis

Neither does a visitor without a login:

    >>> logout()
    >>> view = info_view("analysisservice_info", portal,
    ...                  service_uid=uid_service, analysis_uid=uid_analysis_b)
    >>> view()
    Traceback (most recent call last):
    ...
    Unauthorized: Not allowed to view this analysis


Analyst and instrument of a worksheet
.....................................

The views to set the analyst and the instrument of a worksheet require the
permission to edit the worksheet. A lab manager can access them:

    >>> login(portal, TEST_USER_NAME)
    >>> worksheet.restrictedTraverse("@@set_analyst") is not None
    True
    >>> worksheet.restrictedTraverse("@@set_instrument") is not None
    True

The user of a client cannot:

    >>> login(portal, "user-a")
    >>> worksheet.restrictedTraverse("@@set_analyst")
    Traceback (most recent call last):
    ...
    Unauthorized: ...

    >>> worksheet.restrictedTraverse("@@set_instrument")
    Traceback (most recent call last):
    ...
    Unauthorized: ...

Neither can a visitor without a login:

    >>> logout()
    >>> worksheet.restrictedTraverse("@@set_analyst")
    Traceback (most recent call last):
    ...
    Unauthorized: ...

    >>> worksheet.restrictedTraverse("@@set_instrument")
    Traceback (most recent call last):
    ...
    Unauthorized: ...

    >>> login(portal, TEST_USER_NAME)
