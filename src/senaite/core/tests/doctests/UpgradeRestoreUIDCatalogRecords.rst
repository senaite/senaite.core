Upgrade: restore missing uid_catalog records
--------------------------------------------

Moving a Dexterity object with `api.move_object` removed its record from the
`uid_catalog`, so that it was no longer found by its UID. The 2.7.0 upgrade
catalogs the objects whose UID is missing there.

Running this test from the buildout directory::

    bin/test test_textual_doctests -t UpgradeRestoreUIDCatalogRecords


Test Setup
..........

Needed Imports:

    >>> from bika.lims import api
    >>> from plone.app.testing import TEST_USER_ID
    >>> from plone.app.testing import logout
    >>> from plone.app.testing import setRoles
    >>> from senaite.core.upgrade.v02_07_000 import restore_missing_uid_catalog_records

Variables:

    >>> portal = self.portal
    >>> setup = portal.setup
    >>> uid_catalog = api.get_tool("uid_catalog")
    >>> setRoles(portal, TEST_USER_ID, ["LabManager"])

Functional Helpers:

    >>> def uid_catalog_paths(uid):
    ...     return [brain.getPath() for brain in uid_catalog(UID=uid)]

    >>> def drop_uid_catalog_record(obj):
    ...     uid_catalog.uncatalog_object(api.get_uid_catalog_path(obj))

Two departments, both Dexterity objects:

    >>> chemistry = api.create(setup.departments, "Department", title="Chemistry")
    >>> biology = api.create(setup.departments, "Department", title="Biology")
    >>> chemistry_uid = api.get_uid(chemistry)
    >>> biology_uid = api.get_uid(biology)
    >>> uid_catalog_paths(chemistry_uid) == [api.get_path(chemistry)]
    True


Restoring the records
.....................

The record of the first department is lost, as it happened on a move:

    >>> drop_uid_catalog_record(chemistry)
    >>> uid_catalog_paths(chemistry_uid)
    []
    >>> api.get_object_by_uid(chemistry_uid, None) is None
    True

The second department is gone, but its record in the setup catalog stayed
behind:

    >>> drop_uid_catalog_record(biology)
    >>> biology_path = api.get_path(biology)
    >>> setup.departments._delObject(api.get_id(biology), suppress_events=True)
    >>> setup_catalog = api.get_tool("senaite_catalog_setup")
    >>> len(setup_catalog.unrestrictedSearchResults(UID=biology_uid))
    1

The step restores the record of the first department, whoever runs the
upgrade:

    >>> logout()
    >>> restore_missing_uid_catalog_records(portal.portal_setup)

    >>> uid_catalog_paths(chemistry_uid) == [api.get_path(chemistry)]
    True
    >>> api.get_object_by_uid(chemistry_uid) == chemistry
    True

No record is made up for the department that no longer exists:

    >>> uid_catalog_paths(biology_uid)
    []

Running the step again changes nothing:

    >>> before = len(uid_catalog.searchAll())
    >>> restore_missing_uid_catalog_records(portal.portal_setup)
    >>> len(uid_catalog.searchAll()) == before
    True
    >>> uid_catalog_paths(chemistry_uid) == [api.get_path(chemistry)]
    True
