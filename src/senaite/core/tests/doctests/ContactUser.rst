Clients, Contacts and linked Users
----------------------------------

Clients are the customers of the lab. A client represents another company, which
has one or more natural persons as contacts.

Each contact can be linked to a Plone system user. The linking process adds the
linked user to the "Clients" group, which has the "Customer" role.

Furthermore, the user gets  the local "Owner" role for the owning client object.

Running this test from the buildout directory:

    bin/test -t ContactUser

Test Setup
----------

    >>> import transaction
    >>> from plone import api as ploneapi
    >>> from zope.lifecycleevent import modified
    >>> from AccessControl.PermissionRole import rolesForPermissionOn
    >>> from plone.app.testing import setRoles
    >>> from plone.app.testing import TEST_USER_ID
    >>> from plone.app.testing import TEST_USER_PASSWORD
    >>> from bika.lims.api import create

    >>> portal = self.portal
    >>> portal_url = portal.absolute_url()
    >>> bika_setup = portal.bika_setup
    >>> bika_setup_url = portal_url + "/bika_setup"
    >>> browser = self.getBrowser()
    >>> setRoles(portal, TEST_USER_ID, ['LabManager', 'Manager', 'Owner'])

    >>> def start_server():
    ...     from Testing.ZopeTestCase.utils import startZServer
    ...     ip, port = startZServer()
    ...     return "http://{}:{}/{}".format(ip, port, portal.id)

    >>> def login(user=TEST_USER_ID, password=TEST_USER_PASSWORD):
    ...     browser.open(portal_url + "/login_form")
    ...     browser.getControl(name='__ac_name').value = user
    ...     browser.getControl(name='__ac_password').value = password
    ...     browser.getControl(name='buttons.login').click()
    ...     assert("__ac_password" not in browser.contents)
    ...     return ploneapi.user.get_current()

    >>> def logout():
    ...     browser.open(portal_url + "/logout")
    ...     assert("You are now logged out" in browser.contents)

    >>> def get_roles_for_permission(permission, context):
    ...     allowed = set(rolesForPermissionOn(permission, context))
    ...     return sorted(allowed)

    >>> def get_workflows_for(context):
    ...     # Returns a tuple of assigned workflows for the given context
    ...     workflow = ploneapi.portal.get_tool("portal_workflow")
    ...     return workflow.getChainFor(context)

    >>> def get_workflow_status_of(context):
    ...     # Returns the workflow status of the given context
    ...     return ploneapi.content.get_state(context)


Client
------

A `client` lives in the `/clients` folder::

    >>> clients = portal.clients
    >>> client1 = create(clients, "Client", title="Client-1", ClientID="ClientID1")
    >>> client2 = create(clients, "Client", title="Client-2", ClientID="ClientID2")


Contact
-------

A `contact` lives inside a `client`::

    >>> contact1 = create(client1, "Contact", "Contact-1")
    >>> contact2 = create(client2, "Contact", "Contact-2")


User
----

A `user` is able to login to the system.

Create a new user for the contact::

    >>> user1 = ploneapi.user.create(email="contact-1@example.com", username="user-1", password=TEST_USER_PASSWORD, properties=dict(fullname="Test User 1"))
    >>> user2 = ploneapi.user.create(email="contact-2@example.com", username="user-2", password=TEST_USER_PASSWORD, properties=dict(fullname="Test User 2"))
    >>> transaction.commit()


Client Browser Test
...................

Login with the first user::

    >>> user = login(user1.id)

The user is not allowed to access any clients folder::

    >>> browser.open(client1.absolute_url())
    Traceback (most recent call last):
    ...
    Unauthorized: ...

Linking the user to a client contact grants access to this client::

    >>> contact1.setUser(user1)
    True
    >>> transaction.commit()

Linking a user records the linked client's UID on the user profile.
The dynamic local-role provider grants access on the client tree
from that property; no per-client group is created and no local
role is persisted on the client folder::

    >>> portal_groups = portal.portal_groups
    >>> portal_groups.getGroupById(client1.getId()) is None
    True

    >>> portal_user1 = portal.acl_users.getUserById(user1.getId())
    >>> portal_user1.getProperty("linked_client_uid") == client1.UID()
    True

Linking also writes the back-reference to the linked contact on
the user profile, so a logged-in user can be resolved back to its
contact via the `linked_contact_uid` property::

    >>> portal_user1.getProperty("linked_contact_uid") == contact1.UID()
    True

Both keys are registered on portal_memberdata the first time a
contact is linked. The write goes through the mutable_properties
plugin, which reads its schema from portal_memberdata on every
call, so the property is persisted even when it was registered in
the same request as the user was created::

    >>> portal_memberdata = portal.portal_memberdata
    >>> bool(portal_memberdata.hasProperty("linked_contact_uid"))
    True
    >>> bool(portal_memberdata.hasProperty("linked_client_uid"))
    True

The property is persisted by the mutable_properties PAS plugin
(not by an in-memory sheet from another property plugin). Reading
the property sheet back directly proves the value lives there::

    >>> mutable_properties = portal.acl_users.mutable_properties
    >>> sheet = mutable_properties.getPropertiesForUser(portal_user1)
    >>> sheet.getProperty("linked_client_uid") == client1.UID()
    True
    >>> sheet.getProperty("linked_contact_uid") == contact1.UID()
    True

The dynamic role provider works alongside a catalog-side token: the
client and every IClientAwareMixin descendant carry a stable
`client:<client_uid>` entry in `allowedRolesAndUsers`, so a linked
client user can find their content without any persisted local
role::

    >>> from senaite.core.catalog import CLIENT_CATALOG
    >>> client_brain = portal[CLIENT_CATALOG](UID=client1.UID())[0]
    >>> ("client:" + client1.UID()) in client_brain.allowedRolesAndUsers
    True

`BaseCatalog._listAllowedRolesAndUsers` injects the matching token
for any user whose `linked_client_uid` is set. The injection is
what closes the loop with the indexer above — a catalog query by
the linked user picks up the client's content while no other
client's token is added::

    >>> catalog = portal[CLIENT_CATALOG]
    >>> tokens = catalog._listAllowedRolesAndUsers(portal_user1)
    >>> ("client:" + client1.UID()) in tokens
    True
    >>> ("client:" + client2.UID()) in tokens
    False

A user without a linked client gets no `client:` token at all, so
the runtime cost of the override is one member-property read per
query::

    >>> portal_user2 = portal.acl_users.getUserById(user2.getId())
    >>> tokens2 = catalog._listAllowedRolesAndUsers(portal_user2)
    >>> [t for t in tokens2 if t.startswith("client:")]
    []

The `senaite.core: View Navigation` permission gates the sidebar
viewlet. It is granted to the `Client` role, and the global
provider's role grant must reach the portal root, otherwise linked
client users would have no navigation panel after login. Asserting
the permission resolves for the linked user is the regression
sentinel that protects the sidebar render::

    >>> from AccessControl import getSecurityManager
    >>> from AccessControl.SecurityManagement import newSecurityManager
    >>> from AccessControl.SecurityManagement import setSecurityManager
    >>> previous_sm = getSecurityManager()
    >>> newSecurityManager(None, portal_user1)
    >>> bool(getSecurityManager().checkPermission(
    ...     "senaite.core: View Navigation", portal))
    True
    >>> setSecurityManager(previous_sm)

The user does not get the `Client` role globally; the role is
granted dynamically on the client tree only::

    >>> sorted(ploneapi.user.get_roles(user=user1))
    ['Authenticated', 'Member']

In the context of the client, both `Owner` and `Client` are
granted dynamically by the ILocalRoleProvider on IClient /
IClientAwareMixin::

    >>> sorted(ploneapi.user.get_roles(user=user1, obj=client1))
    ['Authenticated', 'Client', 'Member', 'Owner']

The user is able to modify the `client` object properties::

    >>> browser.open(client1.absolute_url() + "/edit")
    >>> "edit_form" in browser.contents
    True

As well as the `contact` object properties::

    >>> browser.open(contact1.absolute_url() + "/edit")
    >>> "edit_form" in browser.contents
    True

But the user can not access other clients::

    >>> browser.open(client2.absolute_url())
    Traceback (most recent call last):
    ...
    Unauthorized: ...

Or modify other clients::

    >>> browser.open(client2.absolute_url() + "/edit")
    Traceback (most recent call last):
    ...
    Unauthorized: ...

Unlink the user revokes all access to the client::

    >>> contact1.unlinkUser()
    True
    >>> transaction.commit()

The user has no local owner role anymore on the client::

    >>> sorted(ploneapi.user.get_roles(user=user1, obj=client1))
    ['Authenticated', 'Member']

    >>> browser.open(client1.absolute_url())
    Traceback (most recent call last):
    ...
    Unauthorized: ...

Both linked-UID properties on the user are cleared by unlinkUser,
so the dynamic role provider no longer grants any role and a
re-link starts from a clean state::

    >>> portal_user1 = portal.acl_users.getUserById(user1.getId())
    >>> portal_user1.getProperty("linked_client_uid", "")
    ''
    >>> portal_user1.getProperty("linked_contact_uid", "")
    ''


E-mail address of the contact
.............................

A contact without an e-mail address takes the one of the user it is linked
to::

    >>> contact3 = create(client1, "Contact", Firstname="Contact-3")
    >>> user4 = ploneapi.user.create(email="user-4@example.com",
    ...     username="user-4", password=TEST_USER_PASSWORD)

    >>> contact3.getEmailAddress()
    ''

    >>> contact3.setUser(user4)
    True

    >>> contact3.getEmailAddress()
    'user-4@example.com'

A contact with an e-mail address keeps its own, the one of the user is not
taken::

    >>> contact4 = create(client1, "Contact", Firstname="Contact-4",
    ...                   EmailAddress="contact-4@example.com")
    >>> user5 = ploneapi.user.create(email="user-5@example.com",
    ...     username="user-5", password=TEST_USER_PASSWORD)

    >>> contact4.setUser(user5)
    True

    >>> contact4.getEmailAddress()
    'contact-4@example.com'

The address is kept as well when a contact is linked to its user again, as
the upgrade steps and the import of setup data do:

    >>> contact4.setEmailAddress("contact-4@lab.example.com")
    >>> contact4.setUser(contact4.getUsername())
    True

    >>> contact4.getEmailAddress()
    'contact-4@lab.example.com'

The e-mail address of the user is not changed:

    >>> user5.getProperty("email")
    'user-5@example.com'

Unlinking the user keeps the e-mail address of the contact:

    >>> contact4.unlinkUser()
    True

    >>> contact4.getUsername()
    ''

    >>> contact4.getEmailAddress()
    'contact-4@lab.example.com'


Linking a user linked before
............................

A user object keeps its property sheets as they were when it was fetched.
Linking the user to a contact writes the linked UIDs through the property
plugin, and then sets the full name of the user through the user object,
which stores the whole cached sheet again. The UIDs written must survive it,
when the cached sheet holds the empty values of a new user, or the ones of an
earlier link::

    >>> def linked_uids(username):
    ...     user = ploneapi.user.get(userid=username)
    ...     sheet = mutable_properties.getPropertiesForUser(user)
    ...     return (sheet.getProperty("linked_contact_uid"),
    ...             sheet.getProperty("linked_client_uid"))

    >>> user8 = ploneapi.user.create(email="user-8@example.com",
    ...     username="user-8", password=TEST_USER_PASSWORD)
    >>> contact7 = create(client1, "Contact", Firstname="Contact-7")
    >>> contact8 = create(client2, "Contact", Firstname="Contact-8")
    >>> contact7.setUser(user8)
    True

A new user keeps the UIDs of its first link:

    >>> linked_uids("user-8") == (contact7.UID(), client1.UID())
    True

The user object, fetched while linked to the first contact:

    >>> user8 = ploneapi.user.get(userid="user-8")
    >>> user8.getProperty("linked_contact_uid") == contact7.UID()
    True

Unlinked from the first contact and linked to the second one, the user is
linked to the second one:

    >>> contact7.unlinkUser()
    True
    >>> contact8.setUser(user8)
    True

    >>> linked_uids("user-8") == (contact8.UID(), client2.UID())
    True

The user object reads the new UIDs as well:

    >>> user8.getProperty("linked_contact_uid") == contact8.UID()
    True

A later change of the user through the same object keeps them:

    >>> user8.setProperties(fullname="User 8")
    >>> linked_uids("user-8") == (contact8.UID(), client2.UID())
    True

The same for a lab contact:

    >>> labcontact3 = create(portal.bika_setup.bika_labcontacts, "LabContact",
    ...                      Firstname="Lab", Surname="Contact-3")
    >>> labcontact4 = create(portal.bika_setup.bika_labcontacts, "LabContact",
    ...                      Firstname="Lab", Surname="Contact-4")
    >>> user9 = ploneapi.user.create(email="user-9@example.com",
    ...     username="user-9", password=TEST_USER_PASSWORD)
    >>> labcontact3.setUser(user9)
    True

    >>> user9 = ploneapi.user.get(userid="user-9")
    >>> labcontact3.unlinkUser()
    True
    >>> labcontact4.setUser(user9)
    True

    >>> linked_uids("user-9")[0] == labcontact4.UID()
    True


LabContact users
----------------

All non-client lab users should be created as Lab Contacts in site-setup:

~~ code ::

    >>> labcontact = create(portal.bika_setup.bika_labcontacts, "LabContact")

And a new user for the labcontact:

~~ code ::

    >>> user3 = ploneapi.user.create(email="labmanager@example.com", username="labmanager1", password="secret", properties=dict(fullname="Lab Manager 1"))

Link the user to the labcontact:

~~ code ::

    >>> labcontact.setUser(user3)
    True

Linking a user to a LabContact does not give any client group membership:

    >>> 'Client' in sorted(ploneapi.user.get_roles(user=user3)) and "Labcontact should not have the Client role!" or False
    False


Login Details View
..................

The login details view manages to link/unlink users to contacts.

Get the `login_details` view for the first contact::

    >>> login_details_view = contact1.restrictedTraverse("login_details")

The form expects a searchstring coming from the request. We fake it here::

    >>> login_details_view.searchstring = ""

Search for linkable users:

    >>> linkable_users = login_details_view.linkable_users()
    >>> linkable_user_ids = map(lambda x: x.get("id"), linkable_users)

Both users should be now in the search results:

    >>> user1.getId() in linkable_user_ids
    True

    >>> user2.id in linkable_user_ids
    True

Users with higher roles should not be listed:

    >>> setRoles(portal, "user-2", ['Member', 'Client', 'LabClerk'])

    >>> linkable_users = login_details_view.linkable_users()
    >>> linkable_user_ids = map(lambda x: x.get("id"), linkable_users)

    >>> user2.id in linkable_user_ids
    False

This contact is not linked to a user::

    >>> contact1.hasUser()
    False

Now we link a user over the view::

    >>> login_details_view._link_user(user1.id)

    >>> contact1.hasUser()
    True

The search should now omit this user from the search, so that it can not be linked anymore::

    >>> linkable_users = login_details_view.linkable_users()
    >>> linkable_user_ids = map(lambda x: x.get("id"), linkable_users)
    >>> user1.id in linkable_user_ids
    False


Owner role on content created by the user
.........................................

Objects created by a client user carry a persistent `Owner` local role for
that user, besides the dynamic one granted while the user is linked. We
simulate this with a batch of the client:

    >>> from bika.lims import api as senaite_api
    >>> batch = create(client1, "Batch", title="Batch of user 1")
    >>> batch.manage_setLocalRoles(user1.id, ["Owner"])
    >>> batch.reindexObject(idxs=["allowedRolesAndUsers"])

    >>> def user_can_find(obj, user_id):
    ...     catalog = senaite_api.get_catalogs_for(obj)[0]
    ...     query = {"UID": senaite_api.get_uid(obj),
    ...              "allowedRolesAndUsers": "user:" + user_id}
    ...     return len(catalog.unrestrictedSearchResults(query)) == 1

    >>> user_can_find(batch, user1.id)
    True

Unlinking the user revokes that role as well, so the user can no longer find
or open the batch:

    >>> contact1.unlinkUser()
    True

    >>> batch.get_local_roles_for_userid(user1.id)
    ()

    >>> user_can_find(batch, user1.id)
    False

Local roles of other users on the batch are kept:

    >>> user6 = ploneapi.user.create(email="contact-6@example.com", username="user-6", password=TEST_USER_PASSWORD)
    >>> contact6 = create(client1, "Contact", "Contact-6")
    >>> contact6.setUser(user6)
    True
    >>> batch.manage_setLocalRoles(user6.id, ["Owner"])
    >>> batch.manage_setLocalRoles(user1.id, ["Owner"])
    >>> batch.reindexObject(idxs=["allowedRolesAndUsers"])
    >>> contact6.unlinkUser()
    True
    >>> batch.get_local_roles_for_userid(user6.id)
    ()
    >>> batch.get_local_roles_for_userid(user1.id)
    ('Owner',)

A stale entry in the catalogs, whose object is gone, does not stop the unlink:

    >>> contact1.setUser(user1)
    True
    >>> stale = create(client1, "Batch", title="Stale batch of user 1")
    >>> stale.manage_setLocalRoles(user1.id, ["Owner"])
    >>> stale.reindexObject(idxs=["allowedRolesAndUsers"])
    >>> client1._delObject(stale.getId(), suppress_events=True)

    >>> contact1.unlinkUser()
    True

    >>> batch.get_local_roles_for_userid(user1.id)
    ()


The analyses of a sample the user created only acquire the role from the
sample. They are reindexed after the role is revoked on the sample, so
neither their index entry nor their metadata keeps the user:

    >>> from bika.lims.utils.analysisrequest import create_analysisrequest
    >>> from bika.lims.workflow import doActionFor
    >>> from DateTime import DateTime
    >>> from senaite.core.catalog import ANALYSIS_CATALOG
    >>> request = self.request
    >>> setup = portal.setup
    >>> sampletype = create(setup.sampletypes, "SampleType", title="Water", Prefix="W")
    >>> Cu = create(bika_setup.bika_analysisservices, "AnalysisService", title="Copper", Keyword="Cu")
    >>> Fe = create(bika_setup.bika_analysisservices, "AnalysisService", title="Iron", Keyword="Fe")

    >>> contact1.setUser(user1)
    True
    >>> values = {"Client": client1.UID(), "Contact": contact1.UID(),
    ...           "DateSampled": DateTime(), "SampleType": sampletype.UID()}
    >>> sample = create_analysisrequest(client1, request, values, [Cu.UID()])
    >>> sample.manage_setLocalRoles(user1.id, ["Owner"])
    >>> sample.reindexObjectSecurity()

A lab user adds another analysis:

    >>> sample.setAnalyses([Cu, Fe])
    >>> analyses = sample.getAnalyses(full_objects=True)
    >>> len(analyses)
    2

    >>> def analysis_tokens(analysis):
    ...     catalog = senaite_api.get_tool(ANALYSIS_CATALOG)
    ...     brain = catalog.unrestrictedSearchResults(UID=senaite_api.get_uid(analysis))[0]
    ...     token = "user:" + user1.id
    ...     indexed = catalog.getIndexDataForRID(brain.getRID())["allowedRolesAndUsers"]
    ...     return token in indexed, token in brain.allowedRolesAndUsers

    >>> map(analysis_tokens, analyses)
    [(True, True), (True, True)]

    >>> contact1.unlinkUser()
    True

    >>> sample.get_local_roles_for_userid(user1.id)
    ()
    >>> map(analysis_tokens, analyses)
    [(False, False), (False, False)]
