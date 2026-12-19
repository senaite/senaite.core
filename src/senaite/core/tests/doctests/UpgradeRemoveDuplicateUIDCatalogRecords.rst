Upgrade: remove duplicate uid_catalog records
---------------------------------------------

An Archetypes object moved with `api.move_object` into a container with a
temporary id kept a second record in the `uid_catalog`, under the temporary
path, once the container got its final id. With two records, the object was
no longer found by its UID. The 2.7.0 upgrade keeps the record that points
to the object and removes the others.

Running this test from the buildout directory::

    bin/test test_textual_doctests -t UpgradeRemoveDuplicateUIDCatalogRecords


Test Setup
..........

Needed Imports:

    >>> from bika.lims import api
    >>> from bika.lims.utils import tmpID
    >>> from plone.app.testing import TEST_USER_ID
    >>> from plone.app.testing import logout
    >>> from plone.app.testing import setRoles
    >>> from senaite.core.upgrade.v02_07_000 import remove_duplicate_uid_catalog_records

Variables:

    >>> portal = self.portal
    >>> clients = portal.clients
    >>> setup = portal.setup
    >>> uid_catalog = api.get_tool("uid_catalog")
    >>> setRoles(portal, TEST_USER_ID, ["Manager"])

Functional Helpers:

    >>> def uid_catalog_paths(uid):
    ...     return sorted([brain.getPath() for brain in uid_catalog(UID=uid)])

    >>> def add_stale_record(obj, container_id):
    ...     # the record the move left under the temporary id of the container
    ...     path = api.get_uid_catalog_path(obj).split("/")
    ...     path[-2] = container_id
    ...     path = "/".join(path)
    ...     uid_catalog.catalog_object(obj, path)
    ...     return path

Two clients, both Archetypes objects, and a department, a Dexterity one:

    >>> client = api.create(clients, "Client", title="Moved Client")
    >>> other = api.create(clients, "Client", title="Lost Client")
    >>> department = api.create(setup.departments, "Department", title="Moved")
    >>> api.is_at_content(client), api.is_dexterity_content(department)
    (True, True)

    >>> client_uid = api.get_uid(client)
    >>> other_uid = api.get_uid(other)
    >>> department_uid = api.get_uid(department)

Without duplicates there are as many UIDs as records, and the step is done
without walking the index:

    >>> uid_index = uid_catalog._catalog.getIndex("UID")
    >>> len(uid_index) == len(uid_catalog._catalog)
    True


Removing the duplicate records
..............................

The client and the department have a second record under a temporary path,
as the move left it:

    >>> stale_client = add_stale_record(client, tmpID())
    >>> stale_department = add_stale_record(department, tmpID())
    >>> len(uid_catalog_paths(client_uid)), len(uid_catalog_paths(department_uid))
    (2, 2)
    >>> api.get_object_by_uid(client_uid, None) is None
    True

The other client has two records, but none points to it:

    >>> stale_other = add_stale_record(other, tmpID())
    >>> uid_catalog.uncatalog_object(api.get_uid_catalog_path(other))
    >>> stale_other_2 = add_stale_record(other, tmpID())
    >>> len(uid_catalog_paths(other_uid))
    2

A third client has its second record under a path that leads to a client of
its own now. A catalog has a single record per path, so that client has none
left:

    >>> third = api.create(clients, "Client", title="Third Client")
    >>> squatter = api.create(clients, "Client", title="Squatter Client")
    >>> third_uid = api.get_uid(third)
    >>> squatter_uid = api.get_uid(squatter)
    >>> squatter_path = api.get_uid_catalog_path(squatter)
    >>> uid_catalog.catalog_object(third, squatter_path)
    >>> len(uid_catalog_paths(third_uid)), uid_catalog_paths(squatter_uid)
    (2, [])

The step keeps the record that points to the object, whoever runs the
upgrade:

    >>> logout()
    >>> remove_duplicate_uid_catalog_records(portal.portal_setup)

    >>> uid_catalog_paths(client_uid) == [api.get_uid_catalog_path(client)]
    True
    >>> api.get_object_by_uid(client_uid) == client
    True

    >>> uid_catalog_paths(department_uid) == [api.get_uid_catalog_path(department)]
    True
    >>> api.get_object_by_uid(department_uid) == department
    True

The record of the third client that points to the other client is removed
as well, with a warning. The other client is not cataloged again:

    >>> uid_catalog_paths(third_uid) == [api.get_uid_catalog_path(third)]
    True
    >>> uid_catalog_paths(squatter_uid)
    []

Records are not removed when there is none to keep:

    >>> uid_catalog_paths(other_uid) == sorted([stale_other, stale_other_2])
    True

Running the step again changes nothing:

    >>> before = len(uid_catalog.searchAll())
    >>> remove_duplicate_uid_catalog_records(portal.portal_setup)
    >>> len(uid_catalog.searchAll()) == before
    True
    >>> uid_catalog_paths(client_uid) == [api.get_uid_catalog_path(client)]
    True
