Workflow action permissions
---------------------------

The view `workflow_action` handles the actions of the listings and of the
workflow menu. It only handles objects the current user is allowed to view,
and the adapters that save values before a transition only save them for the
objects the user is allowed to transition.

Running this test from the buildout directory:

    bin/test test_textual_doctests -t WorkflowActionPermissions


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
    >>> from senaite.core.api.workflow import is_transition_permitted
    >>> from senaite.core.permissions.sample import can_add_analysis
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

    >>> def workflow_action(context, action, uids, **form):
    ...     request.form.clear()
    ...     request.form.update(form)
    ...     request.form["workflow_action"] = action
    ...     request.form["uids"] = uids
    ...     for key in ("workflow_action", "uids"):
    ...         request.other.pop(key, None)
    ...     view = api.get_view("workflow_action", context, request)
    ...     return view()

    >>> def submit(context, analysis, result):
    ...     uid = api.get_uid(analysis)
    ...     return workflow_action(
    ...         context, "submit", uid, Result=[{uid: result}])

    >>> def exists(uid):
    ...     return api.get_object_by_uid(uid, default=None) is not None

Test user:

    >>> setRoles(portal, TEST_USER_ID, ["Manager", "LabManager"])
    >>> bika_setup.setSelfVerificationEnabled(True)

Setup objects:

    >>> sampletype = api.create(setup.sampletypes, "SampleType",
    ...     Prefix="water", MinimumVolume="100 ml")
    >>> category = api.create(setup.analysiscategories, "AnalysisCategory",
    ...     title="Water")
    >>> service = api.create(bika_setup.bika_analysisservices,
    ...     "AnalysisService", title="PH", Category=category, Keyword="PH")

Two clients, each with a contact that is linked to a user, and a sample:

    >>> client_a, contact_a = new_client("Alpha", "A")
    >>> client_b, contact_b = new_client("Beta", "B")
    >>> sample_a = new_sample(client_a, contact_a)
    >>> sample_b = new_sample(client_b, contact_b)
    >>> analysis_b = sample_b.getAnalyses(full_objects=True)[0]
    >>> analysis_b.setResult("12")

    >>> uid_sample_b = api.get_uid(sample_b)
    >>> uid_client_b = api.get_uid(client_b)


Access the view
...............

The view requires a login and the permission to view the context:

    >>> logout()
    >>> sample_b.restrictedTraverse("@@workflow_action")
    Traceback (most recent call last):
    ...
    Unauthorized: ...

    >>> workflow_action(portal, "copy_to_new", uid_sample_b)
    Traceback (most recent call last):
    ...
    Unauthorized: Login required

The user of the first client cannot access the view of the sample of the
second client:

    >>> login(portal, "user-a")
    >>> sample_b.restrictedTraverse("@@workflow_action")
    Traceback (most recent call last):
    ...
    Unauthorized: ...

Nor pass the sample to the view of another context:

    >>> workflow_action(sample_a, "copy_to_new", uid_sample_b)
    Traceback (most recent call last):
    ...
    Unauthorized: Not allowed to view this object

    >>> workflow_action(client_a, "download_reports", uid_sample_b)
    Traceback (most recent call last):
    ...
    Unauthorized: Not allowed to view this object


Submit an analysis
..................

A visitor without a login cannot save the result of an analysis:

    >>> logout()
    >>> submit(sample_a, analysis_b, "999")
    Traceback (most recent call last):
    ...
    Unauthorized: Login required

    >>> analysis_b.getResult()
    '12'

The user of the second client can view the analysis, but is not allowed to
submit it. The result is not saved:

    >>> login(portal, "user-b")
    >>> is_transition_permitted(analysis_b, "submit")
    False
    >>> url = submit(sample_b, analysis_b, "999")
    >>> analysis_b.getResult()
    '12'
    >>> api.get_review_status(analysis_b)
    'unassigned'

A lab manager saves the result and submits the analysis:

    >>> login(portal, TEST_USER_NAME)
    >>> is_transition_permitted(analysis_b, "submit")
    True
    >>> url = submit(sample_b, analysis_b, "15")
    >>> analysis_b.getResult()
    '15'
    >>> api.get_review_status(analysis_b)
    'to_be_verified'

Once submitted, the result is not saved anymore:

    >>> is_transition_permitted(analysis_b, "submit")
    False
    >>> url = submit(sample_b, analysis_b, "999")
    >>> analysis_b.getResult()
    '15'

Neither when the analysis is verified:

    >>> verified = do_action_for(analysis_b, "verify")
    >>> api.get_review_status(analysis_b)
    'verified'
    >>> url = submit(sample_b, analysis_b, "999")
    >>> analysis_b.getResult()
    '15'


Delete files
............

The action to delete the files of a client only deletes files. A visitor
without a login cannot delete anything:

    >>> logout()
    >>> workflow_action(portal, "delete", uid_sample_b)
    Traceback (most recent call last):
    ...
    Unauthorized: Login required

    >>> workflow_action(portal, "delete", uid_client_b)
    Traceback (most recent call last):
    ...
    Unauthorized: Login required

Neither can a lab manager delete a sample or a client with it:

    >>> login(portal, TEST_USER_NAME)
    >>> workflow_action(client_b, "delete", uid_sample_b)
    Traceback (most recent call last):
    ...
    Unauthorized: Not allowed to delete these files

    >>> workflow_action(portal.clients, "delete", uid_client_b)
    Traceback (most recent call last):
    ...
    Unauthorized: Not allowed to delete these files

    >>> exists(uid_sample_b)
    True
    >>> exists(uid_client_b)
    True

A file of the client is deleted:

    >>> simplefile = api.create(client_b, "SimpleFile", title="file.txt")
    >>> uid_file = api.get_uid(simplefile)
    >>> url = workflow_action(client_b, "delete", uid_file)
    >>> exists(uid_file)
    False

But not from the context of another client:

    >>> simplefile = api.create(client_b, "SimpleFile", title="file.txt")
    >>> uid_file = api.get_uid(simplefile)
    >>> workflow_action(client_a, "delete", uid_file)
    Traceback (most recent call last):
    ...
    Unauthorized: Not allowed to delete these files

    >>> exists(uid_file)
    True


Manage the analyses of a sample
...............................

The user of the second client is not allowed to change the analyses of the
own sample:

    >>> login(portal, "user-b")
    >>> can_add_analysis(sample_b)
    False
    >>> workflow_action(sample_b, "save_analyses", api.get_uid(service))
    Traceback (most recent call last):
    ...
    Unauthorized: Not allowed to manage the analyses

A lab manager is:

    >>> login(portal, TEST_USER_NAME)
    >>> can_add_analysis(sample_a)
    True


Reassign a worksheet
....................

A worksheet with an analyst:

    >>> login(portal, TEST_USER_NAME)
    >>> worksheet = api.create(portal.worksheets, "Worksheet")
    >>> worksheet.setAnalyst(TEST_USER_ID)
    >>> uid_worksheet = api.get_uid(worksheet)

A lab manager reassigns it:

    >>> url = workflow_action(
    ...     portal.worksheets, "reassign", uid_worksheet,
    ...     Analyst=[{uid_worksheet: "user-a"}])
    >>> worksheet.getAnalyst()
    'user-a'

The user of a client does not:

    >>> login(portal, "user-b")
    >>> workflow_action(
    ...     portal.worksheets, "reassign", uid_worksheet,
    ...     Analyst=[{uid_worksheet: "user-b"}])
    Traceback (most recent call last):
    ...
    Unauthorized: ...

    >>> worksheet.getAnalyst()
    'user-a'

    >>> login(portal, TEST_USER_NAME)
