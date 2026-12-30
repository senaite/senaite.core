Upgrade: remove the legacy client groups
----------------------------------------

Before 2.7, each client had a group with the local `Owner` role on the client
folder, and its members could see the samples of the client. A user could be
added to the group without being linked to a contact of the client. Since
2.7, a user reaches a client only through the contact of the client it is
linked to, and the 2.7.0 upgrade removes the groups. Before, it links each
member of a group to a contact of the client, so that it keeps its access.

Running this test from the buildout directory::

    bin/test test_textual_doctests -t UpgradeRemoveLegacyClientGroups


Test Setup
..........

Needed Imports:

    >>> from bika.lims import api
    >>> from plone import api as ploneapi
    >>> from plone.app.testing import TEST_USER_ID
    >>> from plone.app.testing import TEST_USER_PASSWORD
    >>> from plone.app.testing import setRoles
    >>> from senaite.core.upgrade.v02_07_000 import remove_legacy_client_groups

Variables:

    >>> portal = self.portal
    >>> portal_groups = api.get_tool("portal_groups")
    >>> labcontacts = portal.bika_setup.bika_labcontacts
    >>> setRoles(portal, TEST_USER_ID, ["Manager"])

Functional Helpers:

    >>> def new_client(name):
    ...     client = api.create(portal.clients, "Client")
    ...     client.setName(name)
    ...     # the legacy group of the client, with the local Owner role
    ...     group_id = "group-{}".format(client.getId())
    ...     portal_groups.addGroup(group_id)
    ...     client._client_group_id = group_id
    ...     client.manage_setLocalRoles(group_id, ["Owner"])
    ...     return client

    >>> def new_user(username, fullname, *clients):
    ...     user = ploneapi.user.create(
    ...         email="{}@example.com".format(username), username=username,
    ...         password=TEST_USER_PASSWORD,
    ...         properties={"fullname": fullname})
    ...     for client in clients:
    ...         portal_groups.addPrincipalToGroup(
    ...             username, client._client_group_id)
    ...     return user

    >>> def client_contacts(client):
    ...     return [obj for obj in client.objectValues()
    ...             if obj.portal_type == "Contact"]

    >>> def get_contacts(client):
    ...     return sorted([contact.getFullname() for contact in
    ...                    client_contacts(client)])

    >>> def linked_contact(username, client):
    ...     for contact in client_contacts(client):
    ...         if contact.getUsername() == username:
    ...             return contact.getFullname()

    >>> def has_access(username, client):
    ...     roles = ploneapi.user.get_roles(username=username, obj=client)
    ...     return "Owner" in roles

Two clients, a hospital and a clinic:

    >>> hospital = new_client("Hospital")
    >>> clinic = new_client("Clinic")


The members of the groups
.........................

A ward, member of the group of the hospital only:

    >>> ward_a = new_user("ward-a", "Ward A", hospital)

A ward linked to a lab contact, which gives the user its name:

    >>> ward_b = new_user("ward-b", "Ward B2", hospital)
    >>> labcontact = api.create(labcontacts, "LabContact",
    ...                         Firstname="Ward", Surname="B",
    ...                         EmailAddress="ward-b@lab.example.com")
    >>> labcontact.setUser(ward_b)
    True
    >>> labcontact.setEmailAddress("ward-b@lab.example.com")

A ward with a contact of the hospital with its name, not linked to any user:

    >>> casualty = new_user("casualty", "Casualty Ward", hospital)
    >>> contact = api.create(hospital, "Contact", Firstname="Casualty",
    ...                      Surname="Ward")

A user linked to a contact of the hospital already:

    >>> nurse = new_user("nurse", "Head Nurse", hospital)
    >>> contact = api.create(hospital, "Contact", Firstname="Head",
    ...                      Surname="Nurse")
    >>> contact.setUser(nurse)
    True

A doctor, member of the groups of the hospital and the clinic:

    >>> doctor = new_user("doctor", "Doctor Moyo", hospital, clinic)

A lab manager, member of the group of the hospital:

    >>> manager = new_user("manager", "Lab Manager", hospital)
    >>> ploneapi.user.grant_roles(username="manager", roles=["LabManager"])

    >>> get_contacts(hospital)
    ['Casualty Ward', 'Head Nurse']


The upgrade
...........

    >>> remove_legacy_client_groups(portal.portal_setup)

The groups are removed:

    >>> portal_groups.getGroupById("group-{}".format(hospital.getId()))
    >>> getattr(hospital, "_client_group_id", None)

The ward is linked to a new contact of the hospital with its name, and keeps
its access to the hospital, and only to the hospital:

    >>> linked_contact("ward-a", hospital)
    'Ward A'
    >>> has_access("ward-a", hospital)
    True
    >>> has_access("ward-a", clinic)
    False

The ward linked to a lab contact is unlinked from it, and linked to a new
contact of the hospital. The lab contact keeps its email address:

    >>> labcontact.getUsername()
    ''
    >>> labcontact.getEmailAddress()
    'ward-b@lab.example.com'
    >>> linked_contact("ward-b", hospital)
    'Ward B'
    >>> has_access("ward-b", hospital)
    True

Its only contact is the one of the hospital:

    >>> api.get_user_contact(ward_b).getFullname()
    'Ward B'

The ward with a contact of its name is linked to that contact:

    >>> linked_contact("casualty", hospital)
    'Casualty Ward'
    >>> has_access("casualty", hospital)
    True

The user linked to a contact of the hospital already keeps it:

    >>> linked_contact("nurse", hospital)
    'Head Nurse'
    >>> has_access("nurse", hospital)
    True

The doctor and the lab manager are left as they are, without access: the
first can only be linked to a contact of one of the clients, and the second
is not a client user. The upgrade lists them in the log, to be linked by hand:

    >>> linked_contact("doctor", hospital), linked_contact("doctor", clinic)
    (None, None)
    >>> has_access("doctor", hospital), has_access("doctor", clinic)
    (False, False)

    >>> linked_contact("manager", hospital)
    >>> has_access("manager", hospital)
    False

Only the wards got a new contact:

    >>> get_contacts(hospital)
    ['Casualty Ward', 'Head Nurse', 'Ward A', 'Ward B']
    >>> get_contacts(clinic)
    []

The upgrade runs again without any change:

    >>> remove_legacy_client_groups(portal.portal_setup)
    >>> get_contacts(hospital)
    ['Casualty Ward', 'Head Nurse', 'Ward A', 'Ward B']
