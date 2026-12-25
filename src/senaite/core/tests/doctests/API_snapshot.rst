API Snapshot
------------

The snapshot API provides a simple interface to manage object snaphots.

Running this test from the buildout directory::

    bin/test test_textual_doctests -t API_snapshot


Test Setup
..........

Needed Imports:

    >>> from bika.lims import api
    >>> from bika.lims.api.snapshot import *
    >>> from bika.lims.interfaces import IAuditable
    >>> from senaite.core.permissions import FieldEditAnalysisHidden
    >>> from senaite.core.permissions import FieldEditAnalysisResult
    >>> from senaite.core.permissions import FieldEditAnalysisRemarks
    >>> from bika.lims.utils.analysisrequest import create_analysisrequest
    >>> from bika.lims.workflow import doActionFor as do_action_for
    >>> from DateTime import DateTime
    >>> from plone.app.testing import setRoles
    >>> from plone.app.testing import TEST_USER_ID
    >>> from plone.app.testing import TEST_USER_PASSWORD

    >>> from zope.annotation.interfaces import IAnnotations
    >>> from zope.lifecycleevent import modified
    >>> from zope.component.globalregistry import getGlobalSiteManager
    >>> from zope.lifecycleevent.interfaces import IObjectModifiedEvent
    >>> from senaite.core.subscribers.auditlog import ObjectModifiedEventHandler
    >>> from zope.interface import Interface


Functional Helpers:

    >>> def start_server():
    ...     from Testing.ZopeTestCase.utils import startZServer
    ...     ip, port = startZServer()
    ...     return "http://{}:{}/{}".format(ip, port, portal.id)

    >>> def new_sample(services):
    ...     values = {
    ...         "Client": client.UID(),
    ...         "Contact": contact.UID(),
    ...         "DateSampled": date_now,
    ...         "SampleType": sampletype.UID()}
    ...     service_uids = map(api.get_uid, services)
    ...     return create_analysisrequest(client, request, values, service_uids)

    >>> def get_analysis(sample, id):
    ...     ans = sample.getAnalyses(getId=id, full_objects=True)
    ...     if len(ans) != 1:
    ...         return None
    ...     return ans[0]

    >>> def register_event_subscribers():
    ...     gsm = getGlobalSiteManager()
    ...     gsm.registerHandler(ObjectModifiedEventHandler, (Interface, IObjectModifiedEvent))

    >>> def unregister_event_subscribers():
    ...     gsm = getGlobalSiteManager()
    ...     gsm.unregisterHandler(ObjectModifiedEventHandler, (Interface, IObjectModifiedEvent))


Environment Setup
.................

Setup the testing environment:

    >>> portal = self.portal
    >>> request = self.request
    >>> setup = portal.setup
    >>> bikasetup = portal.bika_setup
    >>> date_now = DateTime().strftime("%Y-%m-%d")
    >>> date_future = (DateTime() + 5).strftime("%Y-%m-%d")
    >>> setRoles(portal, TEST_USER_ID, ['LabManager', ])
    >>> user = api.get_current_user()


LIMS Setup
..........

Setup the Lab for testing:

    >>> bikasetup.setSelfVerificationEnabled(True)
    >>> analysisservices = bikasetup.bika_analysisservices
    >>> client = api.create(portal.clients, "Client", Name="Happy Hills", ClientID="HH")
    >>> contact = api.create(client, "Contact", Firstname="Rita", Lastname="Mohale")
    >>> labcontact = api.create(bikasetup.bika_labcontacts, "LabContact", Firstname="Lab", Lastname="Manager")
    >>> department = api.create(setup.departments, "Department", title="Chemistry", Manager=labcontact)
    >>> sampletype = api.create(setup.sampletypes, "SampleType", title="Water", Prefix="Water")


Content Setup
.............

Create some Analysis Services with unique Keywords:

    >>> Ca = api.create(analysisservices, "AnalysisService", title="Calcium", Keyword="Ca")
    >>> Mg = api.create(analysisservices, "AnalysisService", title="Magnesium", Keyword="Mg")
    >>> Cu = api.create(analysisservices, "AnalysisService", title="Copper", Keyword="Cu")
    >>> Fe = api.create(analysisservices, "AnalysisService", title="Iron", Keyword="Fe")
    >>> Au = api.create(analysisservices, "AnalysisService", title="Aurum", Keyword="Au")
    >>> Test1 = api.create(analysisservices, "AnalysisService", title="Calculated Test Service 1", Keyword="Test1")
    >>> Test2 = api.create(analysisservices, "AnalysisService", title="Calculated Test Service 2", Keyword="Test2")

Create an new Sample:

    >>> sample = new_sample([Cu, Fe, Au])

Get the contained `Cu` Analysis:

    >>> cu = get_analysis(sample, Cu.getKeyword())
    >>> fe = get_analysis(sample, Fe.getKeyword())
    >>> au = get_analysis(sample, Au.getKeyword())


Check if an object supports snapshots
.....................................

We can use the `support_snapshots` function to check if the object supports
snapshots:

    >>> supports_snapshots(sample)
    True

    >>> supports_snapshots(object())
    False


Get the snapshot storage
........................

The snapshot storage holds all the raw snapshots in JSON format:

    >>> storage = get_storage(sample)
    >>> storage
    ['{...}']


Get all snapshots
.................

To get the data snapshots of an object, we can call `get_snapshots`:

    >>> snapshots = get_snapshots(sample)
    >>> snapshots
    [{...}]


Check if an object has snapshots
................................

To check if an object has snapshots, we can call `has_snapshots`:

    >>> has_snapshots(sample)
    True

    >>> has_snapshots(cu)
    True

    >>> has_snapshots(fe)
    True

    >>> has_snapshots(au)
    True

    >>> has_snapshots(bikasetup)
    False


Get the number of snapshots
...........................

To check the number of snapshots (versions) an object has, we can call
`get_snapshot_count`:

    >>> get_snapshot_count(sample)
    1

    >>> get_snapshot_count(bikasetup)
    0


Read the snapshots without creating the storage
...............................................

Only `get_storage` and `take_snapshot` create the snapshot storage of an
object. The functions that read the snapshots do not, so a page that only shows
them does not write to the database:

    >>> get_snapshots(bikasetup)
    []

    >>> IAnnotations(bikasetup).get(SNAPSHOT_STORAGE) is None
    True


Get the version of an object
............................

If an object has a snapshot, it is considered as version 0:

    >>> get_version(cu)
    0

If the object does not have any snapshots yet, this function returns -1:

    >>> get_version(object())
    -1


Get a snapshot by version
.........................

Snapshots can be retrieved by their index in the snapshot storage (version):

    >>> get_snapshot_by_version(sample, 0)
    {...}

Negative versions return `None`:

    >>> get_snapshot_by_version(sample, -1)

Non existing versions return `None`:

    >>> get_snapshot_by_version(sample, 9999)


Get the version of a snapshot
.............................

The index (version) of each snapshot can be retrieved:

    >>> snap0 = get_snapshot_by_version(sample, 0)
    >>> get_snapshot_version(sample, snap0)
    0

Non existing versions return -1:

    >>> snap1 = get_snapshot_by_version(sample, 1)
    >>> get_snapshot_version(sample, snap1)
    -1


Get the last snapshot taken
...........................

To get the latest snapshot, we can call `get_last_snapshot`:

   >>> last_snap = get_last_snapshot(sample)
   >>> get_snapshot_version(sample, last_snap)
   0


Get the metadata of a snapshot
..............................

Each snapshot contains metadata which can be retrieved:

   >>> metadata = get_snapshot_metadata(last_snap)
   >>> metadata
   {...}

The metadata holds the information about the performing user etc.:

   >>> metadata.get("actor")
   u'test_user_1_'

   >>> metadata.get("roles")
   [u'Authenticated', u'LabManager']


Get the creation date of a snapshot
...................................

Each snapshot contains a creation timestamp in the metadata:

   >>> created = get_snapshot_created(last_snap)
   >>> created
   DateTime(...)


Take a new Snapshot
...................

Snapshots can be taken programatically with the function `take_snapshot`:

    >>> get_version(sample)
    0

Now we take a new snapshot:

    >>> snapshot = take_snapshot(sample)

The version should be increased:

    >>> get_version(sample)
    1

The new snapshot should be the most recent snapshot now:

    >>> last_snapshot = get_last_snapshot(sample)

    >>> last_snapshot == snapshot
    True


Comparing Snapshots
...................

The changes of two snapshots can be compared with `compare_snapshots`:

   >>> snap1 = get_snapshot_by_version(sample, 1)

Add 2 more analyses (Mg and Ca):

   >>> sample.edit(Analyses=[Cu, Fe, Au, Mg, Ca])
   >>> snap2 = take_snapshot(sample)

Passing the `raw=True` keyword returns the raw field changes, e.g. in this case,
the field `Analyses` is a `UIDReferenceField` which contained initially 3 values
and after adding 2 analyses, 2 UID more references:

   >>> diff_raw = compare_snapshots(snap1, snap2, raw=True)
   >>> diff_raw["Analyses"]
   [([u'...', u'...', u'...'], ['...', '...', '...', '...', '...'])]

Passing `raw=False` (the default) returns a structured, human readable diff.
The first snapshot is the value *before* and the second the value *after* the
change. For a sequence field like `Analyses` the diff is element-level: only
the added (or removed) items are reported, with UIDs resolved to their titles:

   >>> diff = compare_snapshots(snap1, snap2, raw=False)
   >>> [(line["kind"], line["value"]) for line in diff["Analyses"]]
   [('added', u'Calcium'), ('added', u'Magnesium')]

Removing an item is reported as a `removed` line:

   >>> snap3 = compare_snapshots(snap2, snap1, raw=False)
   >>> [(line["kind"], line["value"]) for line in snap3["Analyses"]]
   [('removed', u'Calcium'), ('removed', u'Magnesium')]


To directly compare the last two snapshots taken, we can call
`compare_last_two_snapshots`.

First we edit the sample to get a new snapshot:

   >>> sample.edit(CCEmails="rb@ridingbytes.com")
   >>> snapshot = take_snapshot(sample)

A scalar change is reported as a single `scalar` line with `before`/`after`:

   >>> last_diff = compare_last_two_snapshots(sample, raw=False)
   >>> line = last_diff["CCEmails"][0]
   >>> line["kind"], str(line["before"]), str(line["after"])
   ('scalar', 'Not set', 'rb@ridingbytes.com')


Fields left out of a diff
.........................

A computed field mirrors another field, e.g. `SampleTypeTitle` and
`SampleTypeUID` mirror `SampleType`. Compared as they are, a single change
of the sample type would show up three times. The default metadata of
Plone, e.g. `creators` or `language`, are of no use in the audit log
either. `get_diff_skip_keys` returns the keys to leave out:

   >>> skip = get_diff_skip_keys(sample)
   >>> sorted(key for key in skip if key.startswith("SampleType"))
   ['SampleTypeTitle', 'SampleTypeUID']

   >>> "creators" in skip, "language" in skip
   (True, True)

The values of the ID server are a state read from its storage when the
snapshot of the setup is taken, not a setting, and left out as well:

   >>> "IDServerValues" in skip
   True

   >>> "SampleType" in skip
   False

A name of that list only counts when the field behind it is the one of
Plone. A sample point brings a `location` field of its own, and a change
of that one belongs in the audit log:

   >>> samplepoint = api.create(
   ...     setup.samplepoints, "SamplePoint", title="Well")
   >>> "location" in get_diff_skip_keys(samplepoint)
   False

   >>> "location" in get_diff_skip_keys(sample)
   True

The creation and the modification date stay in the diff:

   >>> "creation_date" in skip, "modification_date" in skip
   (False, False)

`compare_snapshots` takes them with `skip`:

   >>> before = {"SampleType": "uid-water", "SampleTypeTitle": "Water",
   ...           "SampleTypeUID": "uid-water", "creators": ["admin"],
   ...           "modification_date": "1"}
   >>> after = {"SampleType": "uid-milk", "SampleTypeTitle": "Milk",
   ...          "SampleTypeUID": "uid-milk", "modification_date": "2"}

   >>> sorted(compare_snapshots(before, after, raw=True))
   ['SampleType', 'SampleTypeTitle', 'SampleTypeUID', 'creators', 'modification_date']

   >>> sorted(compare_snapshots(before, after, raw=True, skip=skip))
   ['SampleType', 'modification_date']


Record and DataGrid fields
..........................

Record (dict) and DataGrid (list of dicts) fields are diffed key by key and
row by row instead of being dumped as opaque JSON. We can feed crafted
snapshots directly to `compare_snapshots` to illustrate this:

   >>> before = {"Interims": [
   ...     {"keyword": "F1", "value": "1"},
   ...     {"keyword": "F2", "value": "2"}]}
   >>> after = {"Interims": [
   ...     {"keyword": "F1", "value": "9"},
   ...     {"keyword": "F2", "value": "2"},
   ...     {"keyword": "F3", "value": "3"}]}

   >>> rec = compare_snapshots(before, after, raw=False)

The rows are matched by their `keyword`, which labels them. The row `F1`
changed its `value` from 1 to 9, reported as a labeled row group with a
nested scalar change (the unchanged row `F2` is omitted):

   >>> [(l["kind"], l["indent"], str(l["label"]) if l["label"] else None,
   ...   str(l["before"]) if l["before"] else None,
   ...   str(l["after"]) if l["after"] else None) for l in rec["Interims"]]
   [('group', 0, 'F1', None, None), ('scalar', 1, 'value', '1', '9'), ('added', 0, 'F3', None, None)]

The added row `F3` is one line with its values; its keyword is the label
already and not repeated:

   >>> [(str(l["label"]), str(l["value"]))
   ...  for l in rec["Interims"] if l["kind"] == "added"]
   [('F3', 'value=3')]

A row inserted in the middle is reported as added, and the rows below it
are not compared with their neighbours:

   >>> before = {"ResultsRange": [
   ...     {"keyword": "Cu", "min": "1", "max": "2"},
   ...     {"keyword": "Fe", "min": "3", "max": "4"}]}
   >>> after = {"ResultsRange": [
   ...     {"keyword": "Au", "min": "5", "max": "6"},
   ...     {"keyword": "Cu", "min": "1", "max": "2"},
   ...     {"keyword": "Fe", "min": "3", "max": "4"}]}

   >>> rec = compare_snapshots(before, after, raw=False)
   >>> [(l["kind"], l["indent"], str(l["label"])) for l in rec["ResultsRange"]]
   [('added', 0, 'Au')]

The rows of an ID formatting are matched by their portal type:

   >>> before = {"IDFormatting": [
   ...     {"portal_type": "Batch", "form": "B-{seq:03d}"},
   ...     {"portal_type": "Worksheet", "form": "WS-{seq:03d}"}]}
   >>> after = {"IDFormatting": [
   ...     {"portal_type": "SamplePoint", "form": "SP-{seq:03d}"},
   ...     {"portal_type": "Batch", "form": "B{year}-{seq:06d}"},
   ...     {"portal_type": "Worksheet", "form": "WS-{seq:03d}"}]}

   >>> rec = compare_snapshots(before, after, raw=False)
   >>> [(l["kind"], l["indent"], str(l["label"])) for l in rec["IDFormatting"]]
   [('added', 0, 'SamplePoint'), ('group', 0, 'Batch'), ('scalar', 1, 'form')]

Rows without such a key are matched by their position:

   >>> before = {"Rows": [{"name": "a"}, {"name": "b"}]}
   >>> after = {"Rows": [{"name": "a"}, {"name": "c"}]}

   >>> rec = compare_snapshots(before, after, raw=False)
   >>> [(l["kind"], str(l["label"]) if l["label"] else None)
   ...  for l in rec["Rows"]]
   [('group', 'Row 2'), ('scalar', 'name')]


Text over several lines
.......................

A text over several lines, e.g. an email body, is compared line by line.
Only the lines that changed are listed, in their order. A line that was
replaced shows its text before and after:

   >>> before = {"Body": "Dear Sir,\nplease find the report.\nRegards"}
   >>> after = {"Body": "Dear Madam,\nplease find the report.\nRegards"}

   >>> rec = compare_snapshots(before, after, raw=False)
   >>> [(l["kind"], str(l["before"]), str(l["after"])) for l in rec["Body"]]
   [('scalar', 'Dear Sir,', 'Dear Madam,')]

Lines that were added or removed are listed as such:

   >>> before = {"Body": "Dear Sir,\nRegards"}
   >>> after = {"Body": "Dear Sir,\nplease find the report.\nRegards"}

   >>> rec = compare_snapshots(before, after, raw=False)
   >>> [(l["kind"], str(l["value"])) for l in rec["Body"]]
   [('added', 'please find the report.')]

A date and time is shown in the localized long format, like everywhere
else in the user interface:

   >>> from senaite.core.api import dtime
   >>> before = {"DateSampled": "2026-12-10T09:17:00+01:00"}
   >>> after = {"DateSampled": "2026-12-11T09:17:00+01:00"}

   >>> line = compare_snapshots(before, after)["DateSampled"][0]
   >>> expected = dtime.to_localized_time(
   ...     dtime.to_DT("2026-12-11T09:17:00+01:00"), long_format=True)
   >>> line["after"] == expected
   True

   >>> "T09:17" in line["after"]
   False

A text on a single line stays a before and after value:

   >>> rec = compare_snapshots({"Title": "Lab A"}, {"Title": "Lab B"})
   >>> line = rec["Title"][0]
   >>> line["kind"], str(line["before"]), str(line["after"])
   ('scalar', 'Lab A', 'Lab B')


Pause and Resume Snapshots
..........................


Register event subscribers:

    >>> register_event_subscribers()

Pausing the snapshots will disable snapshots for a given object:

    >>> pause_snapshots_for(sample)

The object no longer supports snapshots now:

    >>> supports_snapshots(sample)
    False

Object modification events create then no snapshots anymore:

    >>> get_version(sample)
    3

    >>> modified(sample)

    >>> get_version(sample)
    3

Resuming the snapshots will enable snapshots for a given object:

    >>> resume_snapshots_for(sample)

The object supports snapshots again:

    >>> supports_snapshots(sample)
    True

Object modification events create new snapshots again:

    >>> modified(sample)

    >>> get_version(sample)
    4

Unregister event subscribers:

    >>> unregister_event_subscribers()


Disable and remove snapshots
............................

`IAuditLog` is an interface that is automatically added the first time a
snapshot is created and is used to make the action "Audit Log" visible in the
content view.

    >>> IAuditable.providedBy(sample)
    True

Disable and remove all snapshots from an object in a single shot:

    >>> supports_snapshots(sample)
    True

    >>> get_snapshot_count(sample)
    5

    >>> disable_snapshots(sample)

    >>> supports_snapshots(sample)
    False

    >>> get_snapshot_count(sample)
    0

The sample is not flagged with IAuditable anymore, so the action "Audit Log"
is also not displayed:

    >>> IAuditable.providedBy(sample)
    False


Snapshot column of the audit log
................................

The audit log shows a snapshot as JSON. Files embedded as data URIs, e.g.
a logo in an email template, are shortened to their header and size:

   >>> from senaite.core.browser.auditlog import shorten_data_uris
   >>> logo = "data:image/png;base64," + "A" * 4096
   >>> data = shorten_data_uris({"Body": '<img src="' + logo + '" />', "Count": 1})
   >>> str(data["Body"])
   '<img src="data:image/png;base64,... (3 KB)" />'

   >>> data["Count"]
   1

Text after a data URI stays as it is:

   >>> data = shorten_data_uris({"Body": logo + "== and more text"})
   >>> str(data["Body"])
   'data:image/png;base64,... (3 KB) and more text'


Laboratory
..........

The laboratory is a single content object in the setup, not a folder, and
keeps an audit log like every other content object:

    >>> laboratory = setup.laboratory
    >>> supports_snapshots(laboratory)
    True

A modification takes a snapshot:

    >>> register_event_subscribers()
    >>> count = get_snapshot_count(laboratory)
    >>> laboratory.title = u"SENAITE Test Lab"
    >>> modified(laboratory)
    >>> get_snapshot_count(laboratory) > count
    True

    >>> unregister_event_subscribers()
