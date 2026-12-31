Legacy JSON API read permissions
--------------------------------

The route `@@API/read` searches a catalog and returns the fields and the
results of the methods of the objects found. It only returns what the current
user is allowed to see, also for a catalog that does not filter its results by
the permissions of the user.

Running this test from the buildout directory:

    bin/test test_textual_doctests -t JSONAPILegacyRead


Test Setup
..........

Imports:

    >>> import json
    >>> from DateTime import DateTime
    >>> from bika.lims import api
    >>> from bika.lims.jsonapi.allowedtransitionsfor import allowedTransitionsFor
    >>> from bika.lims.jsonapi.read import read
    >>> from bika.lims.utils.analysisrequest import create_analysisrequest
    >>> from bika.lims.workflow import doActionFor as do_action_for
    >>> from plone import api as ploneapi
    >>> from plone.app.testing import TEST_USER_ID
    >>> from plone.app.testing import TEST_USER_NAME
    >>> from plone.app.testing import TEST_USER_PASSWORD
    >>> from plone.app.testing import login
    >>> from plone.app.testing import setRoles
    >>> from plone.jsonapi.core import router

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

    >>> def read_objects(**query):
    ...     request.form.clear()
    ...     request.form.update(query)
    ...     return read(portal, request)["objects"]

    >>> def read_ids(**query):
    ...     return sorted(map(lambda obj: obj["id"], read_objects(**query)))

    >>> def read_transitions(*uids):
    ...     request.form.clear()
    ...     request.form["uid"] = json.dumps(uids)
    ...     route = allowedTransitionsFor()
    ...     data = route.allowed_transitions_for_many(portal, request)
    ...     return sorted(map(lambda item: item["uid"], data["transitions"]))

Test user:

    >>> setRoles(portal, TEST_USER_ID, ["Manager", "LabManager"])

The routes build their own URL with the router of the API:

    >>> router.DefaultRouter.initialize(portal, request)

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

    >>> uid_sample_a = api.get_uid(sample_a)
    >>> uid_sample_b = api.get_uid(sample_b)
    >>> uid_contact_b = api.get_uid(contact_b)

The analysis of the second sample has a result:

    >>> analysis_b = sample_b.getAnalyses(full_objects=True)[0]
    >>> analysis_b.setResult("42.5")
    >>> uid_analysis_b = api.get_uid(analysis_b)

The tests run without the role that is allowed to see everything:

    >>> setRoles(portal, TEST_USER_ID, ["LabManager"])


Read the objects of a catalog
.............................

The route searches the UID catalog by default, which does not filter its
results by the permissions of the user. A lab manager finds the samples of
both clients:

    >>> read_ids(portal_type="AnalysisRequest") == sorted(
    ...     [sample_a.getId(), sample_b.getId()])
    True

The user of the first client only finds the own sample:

    >>> login(portal, "user-a")
    >>> read_ids(portal_type="AnalysisRequest") == [sample_a.getId()]
    True

    >>> read_ids(UID=uid_sample_a) == [sample_a.getId()]
    True

    >>> read_ids(UID=uid_sample_b)
    []

    >>> read_ids(UID=uid_analysis_b)
    []

    >>> read_ids(UID=uid_contact_b)
    []

The same holds for a catalog that filters its results itself:

    >>> read_ids(
    ...     catalog_name="senaite_catalog_sample",
    ...     portal_type="AnalysisRequest") == [sample_a.getId()]
    True


Read the fields of an object
............................

A lab manager reads the result of the analysis:

    >>> login(portal, TEST_USER_NAME)
    >>> obj = read_objects(UID=uid_analysis_b, include_fields="Result")[0]
    >>> obj["Result"]
    '42.5'

The user of the second client finds the own analysis, but has no permission
to see its result before it is published:

    >>> login(portal, "user-b")
    >>> obj = read_objects(UID=uid_analysis_b, include_fields="Result")[0]
    >>> "Result" in obj
    False


Call the methods of an object
.............................

A lab manager gets the value of a public method:

    >>> login(portal, TEST_USER_NAME)
    >>> obj = read_objects(UID=uid_contact_b, include_methods="getFullname")[0]
    >>> obj["getFullname"]
    'Beta Contact'

Private methods are not called:

    >>> obj = read_objects(UID=uid_contact_b, include_methods="_unlinkUser")[0]
    >>> "_unlinkUser" in obj
    False

    >>> contact_b.getUser() is None
    False

Neither are methods that require a permission the user does not have:

    >>> obj = read_objects(
    ...     UID=uid_contact_b, include_methods="manage_delObjects")[0]
    >>> "manage_delObjects" in obj
    False


Read the allowed transitions
............................

A lab manager gets the transitions of the samples of both clients:

    >>> read_transitions(uid_sample_a, uid_sample_b) == sorted(
    ...     [uid_sample_a, uid_sample_b])
    True

The user of the first client only gets those of the own sample:

    >>> login(portal, "user-a")
    >>> read_transitions(uid_sample_a, uid_sample_b) == [uid_sample_a]
    True

    >>> login(portal, TEST_USER_NAME)
    >>> setRoles(portal, TEST_USER_ID, ["Manager", "LabManager"])
