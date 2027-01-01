Permissions of the Ajax helper views
------------------------------------

The Ajax views behind the sample add form, the remarks and some selection
widgets require a login, and only handle objects the current user is allowed
to view.

Running this test from the buildout directory:

    bin/test test_textual_doctests -t AjaxViewPermissions


Test Setup
..........

Imports:

    >>> import json
    >>> from DateTime import DateTime
    >>> from bika.lims import api
    >>> from bika.lims.utils.analysisrequest import create_analysisrequest
    >>> from plone import api as ploneapi
    >>> from plone.app.testing import TEST_USER_ID
    >>> from plone.app.testing import TEST_USER_NAME
    >>> from plone.app.testing import TEST_USER_PASSWORD
    >>> from plone.app.testing import login
    >>> from plone.app.testing import logout
    >>> from plone.app.testing import setRoles
    >>> from plone.protect.authenticator import createToken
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
    ...     return create_analysisrequest(
    ...         client, request, values, [service.UID()])

    >>> def add_remark(context, sample, text):
    ...     request.form.clear()
    ...     request.form.update({
    ...         "fieldName": "Remarks",
    ...         "uid": api.get_uid(sample),
    ...         "value": text})
    ...     view = context.restrictedTraverse("@@add_remark")
    ...     return json.loads(view())

    >>> def get_remarks(sample):
    ...     return map(lambda record: record.get("content"),
    ...                sample.getRemarks())

    >>> def recalculate_records(context, client, contact):
    ...     request.form.clear()
    ...     request.form.update({
    ...         "_authenticator": createToken(),
    ...         "ar_count": "1",
    ...         "Client-0": api.get_uid(client),
    ...         "Contact-0": api.get_uid(contact)})
    ...     view = context.restrictedTraverse("@@ajax_ar_add")
    ...     view = view.publishTraverse(request, "recalculate_records")
    ...     return view()

Test user:

    >>> setRoles(portal, TEST_USER_ID, ["Manager", "LabManager"])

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


Remarks
.......

The user of the first client adds a remark to the own sample:

    >>> login(portal, "user-a")
    >>> response = add_remark(client_a, sample_a, "Own remark")
    >>> "remark" in response
    True
    >>> get_remarks(sample_a)
    ['<p>Own remark</p>']

But not to the sample of the second client:

    >>> response = add_remark(client_a, sample_b, "Foreign remark")
    >>> "remark" in response
    False
    >>> get_remarks(sample_b)
    []

A lab manager adds a remark to the sample of the second client:

    >>> login(portal, TEST_USER_NAME)
    >>> response = add_remark(portal, sample_b, "Lab remark")
    >>> get_remarks(sample_b)
    ['<p>Lab remark</p>']


Sample add form
...............

The form recalculates the records with the details of the objects selected.
The user of the first client gets the details of the own client and contact:

    >>> login(portal, "user-a")
    >>> response = recalculate_records(client_a, client_a, contact_a)
    >>> "Alpha" in response
    True

But not those of the second client:

    >>> response = recalculate_records(client_a, client_b, contact_b)
    >>> "Beta" in response
    False

A lab manager gets them:

    >>> login(portal, TEST_USER_NAME)
    >>> response = recalculate_records(portal, client_b, contact_b)
    >>> "Beta" in response
    True

A visitor without a login cannot access the view:

    >>> logout()
    >>> portal.restrictedTraverse("@@ajax_ar_add")
    Traceback (most recent call last):
    ...
    Unauthorized: ...


Selection widgets and the browser log
.....................................

The views some selection widgets fetch their options from, and the views that
write messages of the browser to the log, require a login:

    >>> names = [
    ...     "get_instrument_methods", "get_method_calculation",
    ...     "get_service_interim_fields", "getcontainers", "getpreservations",
    ...     "get_sampletypes", "js_err", "js_log", "js_warn"]

    >>> def can_access(name):
    ...     try:
    ...         portal.restrictedTraverse("@@{}".format(name))
    ...     except Unauthorized:
    ...         return False
    ...     return True

    >>> filter(can_access, names)
    []

    >>> login(portal, "user-a")
    >>> filter(can_access, names) == names
    True

    >>> login(portal, TEST_USER_NAME)
