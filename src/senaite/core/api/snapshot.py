# -*- coding: utf-8 -*-
#
# This file is part of SENAITE.CORE.
#
# SENAITE.CORE is free software: you can redistribute it and/or modify it under
# the terms of the GNU General Public License as published by the Free Software
# Foundation, version 2.
#
# This program is distributed in the hope that it will be useful, but WITHOUT
# ANY WARRANTY; without even the implied warranty of MERCHANTABILITY or FITNESS
# FOR A PARTICULAR PURPOSE. See the GNU General Public License for more
# details.
#
# You should have received a copy of the GNU General Public License along with
# this program; if not, write to the Free Software Foundation, Inc., 51
# Franklin Street, Fifth Floor, Boston, MA 02110-1301 USA.
#
# Copyright 2018-2025 by it's authors.
# Some rights reserved, see README and LICENSE.

import difflib
import json
import re
from collections import Counter

import six
from bika.lims import _
from bika.lims import api
from bika.lims import logger
from bika.lims.api.security import get_roles
from bika.lims.api.security import get_user_id
from bika.lims.interfaces import IAuditable
from bika.lims.interfaces import IDoNotSupportSnapshots
from DateTime import DateTime
from persistent.list import PersistentList
from plone.memoize.ram import cache
from senaite.app.supermodel import SuperModel
from senaite.core.api import dtime
from senaite.core.i18n import translate
from zope.annotation.interfaces import IAnnotatable
from zope.annotation.interfaces import IAnnotations
from zope.interface import alsoProvides
from zope.interface import noLongerProvides

SNAPSHOT_STORAGE = "senaite.core.snapshots"

# Snapshot keys left out of a diff: the default metadata of Plone, with
# their names in Archetypes and in Dexterity. They are of no use in the
# audit log, and a type that moved from AT to DX would list every one of
# them as removed.
DIFF_SKIP_KEYS = (
    "allowDiscussion",
    "allow_discussion",
    "constrainTypesMode",
    "contributors",
    "creators",
    "effective",
    "effectiveDate",
    "excludeFromNav",
    "exclude_from_nav",
    "expirationDate",
    "expires",
    "immediatelyAddableTypes",
    "language",
    "locallyAllowedTypes",
    "location",
    "nextPreviousEnabled",
    "relatedItems",
    "rights",
    "subject",
    "subjects",
)

# Keys that are no field of the object at all. The counters of the ID
# server are read from its storage when a snapshot of the setup is taken:
# a state, not a setting.
DIFF_SKIP_STATE_KEYS = (
    "IDServerValues",
)

# Keys that identify a row of a DataGrid field, e.g. the UID of the service
# in the results range of a specification, the keyword of an interim or the
# portal type of an ID formatting
ROW_IDENTITY_KEYS = ("uid", "keyword", "portal_type")

# A date and time as a snapshot stores it, e.g. 2026-12-15T16:00:42+01:00
ISO_DATETIME = re.compile(
    r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(:\d{2}(\.\d+)?)?(Z|[+-]\d{2}:?\d{2})?$")


def _objectdata_cache_key(func, obj):
    """Cache Key for object data
    """
    uid = api.get_uid(obj)
    modified = api.get_modification_date(obj).millis()
    review_state = api.get_review_status(obj)
    return "{}-{}-{}".format(uid, review_state, modified)


def supports_snapshots(obj):
    """Checks if the object supports snapshots

    Only objects which can hold an annotation storage can be auditable

    :param obj: Content object
    :returns: True/False
    """
    if IDoNotSupportSnapshots.providedBy(obj):
        return False
    return IAnnotatable.providedBy(obj)


def get_storage(obj):
    """Get or create the audit log storage for the given object

    :param obj: Content object
    :returns: PersistentList
    """
    annotation = IAnnotations(obj)
    if annotation.get(SNAPSHOT_STORAGE) is None:
        annotation[SNAPSHOT_STORAGE] = PersistentList()
    return annotation[SNAPSHOT_STORAGE]


def get_snapshots(obj):
    """Get all snapshots from the storage

    :param obj: Content object
    :returns: List of snapshot dictionaries
    """
    # Do not create the storage on read: a view that writes while it renders
    # is refused by the CSRF protection
    snapshots = IAnnotations(obj).get(SNAPSHOT_STORAGE, [])
    return map(json.loads, snapshots)


def has_snapshots(obj):
    """Checks if the object has snapshots

    :param obj: Content object
    :returns: True/False
    """
    return get_snapshot_count(obj) > 0


def get_snapshot_count(obj):
    """Returns the number of snapsots

    :param obj: Content object
    :returns: Current snapshots in the storage
    """
    try:
        annotation = IAnnotations(obj)
    except TypeError:
        return 0
    storage = annotation.get(SNAPSHOT_STORAGE, [])
    return len(storage)


def get_version(obj):
    """Returns the version of the object

    NOTE: Object versions start with 0!

    :param obj: Content object
    :returns: Current version of the object or -1
    """
    count = get_snapshot_count(obj)
    return count - 1


def get_snapshot_by_version(obj, version=0):
    """Get a snapshot by version

    Snapshot versions begin with `0`, because this is the first index of the
    storage, which is a list.

    :param obj: Content object
    :param version: The index position of the snapshot in the storage
    :returns: Snapshot at the given index position
    """
    if version < 0:
        return None
    snapshots = get_snapshots(obj)
    if version > len(snapshots) - 1:
        return None
    return snapshots[version]


def get_snapshot_version(obj, snapshot):
    """Returns the version of the given snapshot

    :param obj: Content object
    :param snapshot: Snapshot dictionary
    :returns: Index where the object is located
    """
    snapshots = get_snapshots(obj)
    if snapshot not in snapshots:
        return -1
    return snapshots.index(snapshot)


def get_last_snapshot(obj):
    """Get the last snapshot

    :param obj: Content object
    :returns: Last Snapshot or None
    """
    version = get_version(obj)
    return get_snapshot_by_version(obj, version)


def get_snapshot_created(snapshot):
    """Returns the snapshot creation date

    :param snapshot: Snapshot dictionary
    :returns: DateTime object of the snapshot creation date
    """
    metadata = get_snapshot_metadata(snapshot)
    created = metadata.get("snapshot_created")

    # prefer the timestamp if existing
    timestamp = metadata.get("timestamp")
    if timestamp:
        created = dtime.from_timestamp(timestamp)

    return dtime.to_DT(created)


def get_snapshot_metadata(snapshot):
    """Returns the snapshot metadata

    :param snapshot: Snapshot dictionary
    :returns: Metadata dictionary of the snapshot
    """
    return snapshot.get("__metadata__", {})


@cache(_objectdata_cache_key)
def get_object_data(obj):
    """Get object schema data

    NOTE: We RAM cache this data because it should only change when the object
    was modified!

    XXX: We need to set at least the modification date when we set fields in
    Ajax Listing when we take a snapshot there!

    :param obj: Content object
    :returns: Dictionary of extracted schema data
    """

    try:
        model = SuperModel(obj)
        data = model.to_dict()
    except Exception as exc:
        logger.error("Failed to get schema data for {}: {}"
                     .format(repr(obj), str(exc)))
        data = {}

    return data


def get_request_data(request=None):
    """Get request header/form data

    A typical request behind NGINX looks like this:

    {
        'CONNECTION_TYPE': 'close',
        'CONTENT_LENGTH': '52',
        'CONTENT_TYPE': 'application/x-www-form-urlencoded; charset=UTF-8',
        'GATEWAY_INTERFACE': 'CGI/1.1',
        'HTTP_ACCEPT': 'application/json, text/javascript, */*; q=0.01',
        'HTTP_ACCEPT_ENCODING': 'gzip, deflate, br',
        'HTTP_ACCEPT_LANGUAGE': 'de-DE,de;q=0.9,en-US;q=0.8,en;q=0.7',
        'HTTP_COOKIE': '_ga=GA1.2.1058345096.1522506452; ...',
        'HTTP_HOST': 'senaite.ridingbytes.com',
        'HTTP_ORIGIN': 'https://senaite.ridingbytes.com',
        'HTTP_REFERER': 'https://senaite.ridingbytes.com/clients/client-1/H2O-0054',
        'HTTP_USER_AGENT': 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_14_4) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/73.0.3683.103 Safari/537.36',
        'HTTP_X_FORWARDED_FOR': '93.238.47.95',
        'HTTP_X_REAL_IP': '93.238.47.95',
        'HTTP_X_REQUESTED_WITH': 'XMLHttpRequest',
        'PATH_INFO': '/VirtualHostBase/https/senaite.ridingbytes.com/senaite/VirtualHostRoot//@@API/update',
        'PATH_TRANSLATED': '/VirtualHostBase/https/senaite.ridingbytes.com/senaite/VirtualHostRoot/@@API/update',
        'QUERY_STRING': '',
        'REMOTE_ADDR': '127.0.0.1',
        'REQUEST_METHOD': 'POST',
        'SCRIPT_NAME': '',
        'SERVER_NAME': 'localhost',
        'SERVER_PORT': '8081',
        'SERVER_PROTOCOL': 'HTTP/1.0',
        'SERVER_SOFTWARE': 'Zope/(2.13.28, python 2.7.12, linux2) ZServer/1.1',
        'channel.creation_time': 1556086048
    }

    :param request: Request object
    :returns: Dictionary of extracted request header/form data
    """

    if request is None:
        # get the request
        request = api.get_request()

    # Happens in the test runner
    if not request:
        return {}

    # Try to obtain the real IP address of the client
    forwarded_for = request.get_header("X_FORWARDED_FOR")
    real_ip = request.get_header("X_REAL_IP")
    remote_address = request.get_header("REMOTE_ADDR")

    return {
        "comments": request.form.get("comments", ""),
        "remote_address": forwarded_for or real_ip or remote_address,
        "user_agent": request.get_header("HTTP_USER_AGENT"),
        "referer": request.get_header("HTTP_REFERER"),
    }


def get_object_metadata(obj, **kw):
    """Get object metadata

    :param obj: Content object
    :returns: Dictionary of extracted object metadata
    """
    created = DateTime()

    # inject metadata of volatile data
    metadata = {
        "actor": get_user_id(),
        "roles": get_roles(),
        "action": "",
        "review_state": api.get_review_status(obj),
        "active": api.is_active(obj),
        "snapshot_created": created.ISO(),
        "timestamp": dtime.to_timestamp(created),
        "modified": api.get_modification_date(obj).ISO(),
        "remote_address": "",
        "user_agent": "",
        "referer": "",
        "comments": "",
    }

    # Update request data
    metadata.update(get_request_data())

    # allow metadata overrides
    metadata.update(kw)

    return metadata


def take_snapshot(obj, store=True, **kw):
    """Takes a snapshot of the passed in object

    :param obj: Content object
    :returns: New snapshot
    """
    logger.debug("📷 Take new snapshot for {}".format(repr(obj)))

    # get the object data
    snapshot = get_object_data(obj)

    # get the metadata
    metadata = get_object_metadata(obj, **kw)

    # store the metadata
    snapshot["__metadata__"] = metadata

    # convert the snapshot to JSON
    data = json.dumps(snapshot)

    # return immediately
    if not store:
        return snapshot

    # get the snapshot storage
    storage = get_storage(obj)

    # store the snapshot data
    storage.append(data)

    # Mark the content as auditable
    alsoProvides(obj, IAuditable)

    return snapshot


def pause_snapshots_for(obj):
    """Pause snapshots for the given object
    """
    alsoProvides(obj, IDoNotSupportSnapshots)


def resume_snapshots_for(obj):
    """Resume snapshots for the given object
    """
    try:
        noLongerProvides(obj, IDoNotSupportSnapshots)
    except ValueError:
        # Handle ValueError: Can only remove directly provided interfaces.
        # when the interface was directly provided on class level
        pass


def is_plone_metadata(field):
    """Returns whether the field is one of the default metadata of Plone

    :param field: Field of a content object
    :returns: True when the field comes from Plone
    """
    if getattr(field, "isMetadata", False):
        # metadata schema of Archetypes
        return True
    interface = getattr(field, "interface", None)
    module = getattr(interface, "__module__", "")
    return module.startswith("plone.")


def get_diff_skip_keys(obj):
    """Returns the snapshot keys to leave out of a diff of the object

    These are the default metadata of Plone (`DIFF_SKIP_KEYS`), the keys
    that are no field at all (`DIFF_SKIP_STATE_KEYS`) and the computed
    fields of the object, e.g. `SampleTypeTitle` and `SampleTypeUID` of a
    sample. A computed field mirrors another field, so it would report the
    change of that field a second and a third time.

    A name of `DIFF_SKIP_KEYS` only counts when the field behind it is the
    one of Plone. A type is free to bring a field of its own under such a
    name, e.g. `location` of a sample point, and a change of that one
    belongs in the diff.

    :param obj: Content object the snapshots belong to
    :returns: Set of snapshot keys
    """
    fields = api.get_fields(obj)
    keys = set(DIFF_SKIP_STATE_KEYS)
    for name in DIFF_SKIP_KEYS:
        field = fields.get(name)
        if field is None or is_plone_metadata(field):
            keys.add(name)
    for name, field in fields.items():
        if getattr(field, "type", None) == "computed":
            keys.add(name)
    return keys


def compare_snapshots(snapshot_a, snapshot_b, raw=False, skip=None):
    """Returns a diff of two given snapshots (dictionaries)

    `snapshot_a` holds the values *before* and `snapshot_b` the values *after*
    the change.

    :param snapshot_a: Snapshot with the values before the change
    :param snapshot_b: Snapshot with the values after the change
    :param raw: True to compare the raw values, e.g. UIDs
    :param skip: Keys to leave out, see `get_diff_skip_keys`
    :returns: Dictionary of field/value pairs that differ
    """
    if not all(map(lambda x: isinstance(x, dict),
                   [snapshot_a, snapshot_b])):
        return {}

    # shared cache to memoize UID -> title lookups across all fields
    cache = {}
    diffs = {}
    # iterate the union of keys so fields added or removed between the two
    # snapshots are reported as well
    skip = skip or ()
    for key in set(snapshot_a) | set(snapshot_b):
        # skip fields starting with _ or __
        if key.startswith("_") or key in skip:
            continue
        value_a = snapshot_a.get(key)
        value_b = snapshot_b.get(key)
        # get the diff between the two values
        diff = diff_values(value_a, value_b, raw=raw, cache=cache)
        if diff is not None:
            diffs[key] = diff
    return diffs


def compare_last_two_snapshots(obj, raw=False):
    """Helper to compare the last two snapshots directly
    """

    if get_snapshot_count(obj) < 2:
        return {}

    version = get_version(obj)

    snap1 = get_snapshot_by_version(obj, version - 1)
    snap2 = get_snapshot_by_version(obj, version)

    return compare_snapshots(snap1, snap2, raw=raw)


def diff_values(value_a, value_b, raw=False, cache=None):
    """Returns a diff between two values (`value_a` before, `value_b` after)

    With `raw=True` a list with a single `(value_a, value_b)` tuple is returned
    when the values differ (`None` otherwise), keeping the raw values for
    programmatic use.

    With `raw=False` (default) a structured, human readable diff is returned: a
    flat list of "diff line" dicts that describe element-level changes for
    sequences (added/removed), key-level and row-level changes for records and
    DataGrids, and localized before/after values for scalars. UID references
    are resolved to their title/ID. Returns `None` when the values are equal.

    :param value_a: The value before the change
    :param value_b: The value after the change
    :param raw: True to compare the raw values, e.g. UIDs
    :param cache: Optional dict to memoize UID -> title lookups across fields
    :returns: A list of diff lines, a raw tuple list or None
    """
    if raw:
        if value_a == value_b:
            return None
        return [(value_a, value_b)]

    if cache is None:
        cache = {}
    lines = _diff_lines(value_a, value_b, cache)
    return lines or None


def _diff_line(kind, indent, label=None, before=None, after=None, value=None):
    """Build a single diff line dict consumed by the audit log template
    """
    return {
        "kind": kind,
        "indent": indent,
        "label": label,
        "before": before,
        "after": after,
        "value": value,
    }


def _diff_lines(before, after, cache, indent=0):
    """Return a flat list of diff lines describing the change from `before` to
    `after`: records diffed key by key, sequences element by element and
    scalars as localized before/after values.
    """
    # both sides are records (dicts)
    before_rec = _as_record(before)
    after_rec = _as_record(after)
    if before_rec is not None and after_rec is not None:
        return _record_diff_lines(before_rec, after_rec, cache, indent)

    # both sides are sequences (lists/tuples)
    before_seq = _as_sequence(before)
    after_seq = _as_sequence(after)
    if before_seq is not None and after_seq is not None:
        return _sequence_diff_lines(before_seq, after_seq, cache, indent)

    # text over several lines, e.g. an email body or the ID server values
    if _is_multiline_text(before, after):
        return _text_diff_lines(before, after, indent)

    # scalars (or a type change between a container and a scalar)
    before_str = _format_value(before, cache)
    after_str = _format_value(after, cache)
    if before_str == after_str:
        return []
    return [_diff_line("scalar", indent, before=before_str, after=after_str)]


def _is_text(value):
    """Checks if the value is a string or empty
    """
    return value in (None, "") or isinstance(value, six.string_types)


def _is_multiline_text(before, after):
    """Checks if both values are texts and one of them has several lines
    """
    if not (_is_text(before) and _is_text(after)):
        return False
    return any(u"\n" in api.safe_unicode(value or u"")
               for value in (before, after))


def _text_diff_lines(before, after, indent):
    """Return the removed and added lines of two texts, in their order

    Only the lines that changed are listed, so a changed sentence of an
    email body does not repeat the whole text twice. A block of lines that
    was replaced by as many lines shows each of them before and after.
    """
    old = api.safe_unicode(before or u"").splitlines()
    new = api.safe_unicode(after or u"").splitlines()

    lines = []
    matcher = difflib.SequenceMatcher(None, old, new, autojunk=False)
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "replace" and i2 - i1 == j2 - j1:
            lines.extend(_diff_line("scalar", indent, before=a, after=b)
                         for a, b in zip(old[i1:i2], new[j1:j2]))
            continue
        if tag in ("replace", "delete"):
            lines.extend(_diff_line("removed", indent, value=line)
                         for line in old[i1:i2])
        if tag in ("replace", "insert"):
            lines.extend(_diff_line("added", indent, value=line)
                         for line in new[j1:j2])
    return lines


def _as_record(value):
    """Coerce the value to a record (dict) for diffing, or None if it is a
    non-empty, non-dict value (i.e. not comparable as a record).
    """
    if isinstance(value, dict):
        return value
    if value in (None, "", ()):
        return {}
    return None


def _as_sequence(value):
    """Coerce the value to a sequence (list) for diffing, or None if it is a
    non-empty, non-sequence value (i.e. not comparable as a sequence).
    """
    if isinstance(value, (list, tuple)):
        return list(value)
    if value in (None, "", ()):
        return []
    return None


def _record_diff_lines(before, after, cache, indent):
    """Return the diff lines for two records, listing only the keys whose
    value changed. A single scalar change is collapsed into one labeled line.
    """
    lines = []
    for key in sorted(set(before) | set(after)):
        child = _diff_lines(before.get(key), after.get(key), cache, indent + 1)
        if not child:
            continue
        label = _humanize_key(key)
        if len(child) == 1 and child[0]["label"] is None:
            child[0]["label"] = label
            child[0]["indent"] = indent
            lines.extend(child)
        else:
            lines.append(_diff_line("group", indent, label=label))
            lines.extend(child)
    return lines


def _sequence_diff_lines(before, after, cache, indent):
    """Return the diff lines for two sequences. Sequences of records (e.g.
    DataGrid rows) are aligned by their identity key, or by position when
    they have none, and diffed row by row; plain value sequences (e.g. UID
    references) are diffed element by element.
    """
    has_records = any(isinstance(x, dict) for x in before + after)
    if has_records:
        return _rows_diff_lines(before, after, cache, indent)
    return _values_diff_lines(before, after, cache, indent)


def _values_diff_lines(before, after, cache, indent):
    """Return added/removed lines for two plain value sequences
    """
    before_vals = [_format_value(x, cache) for x in before]
    after_vals = [_format_value(x, cache) for x in after]
    removed = list((Counter(before_vals) - Counter(after_vals)).elements())
    added = list((Counter(after_vals) - Counter(before_vals)).elements())
    lines = []
    for value in sorted(removed):
        lines.append(_diff_line("removed", indent, value=value))
    for value in sorted(added):
        lines.append(_diff_line("added", indent, value=value))
    return lines


def _row_identity_key(before, after):
    """Return the key that identifies every row of both sequences, or None

    The key has to be present and unique in each sequence, otherwise rows
    cannot be matched by it.
    """
    rows = before + after
    if not all(isinstance(row, dict) for row in rows):
        return None
    for key in ROW_IDENTITY_KEYS:
        if not all(_is_identity(row.get(key)) for row in rows):
            continue
        if all(_is_unique(row.get(key) for row in seq)
               for seq in (before, after)):
            return key
    return None


def _is_identity(value):
    """Checks if the value can identify a row: a string that is not empty
    """
    return bool(value) and isinstance(value, six.string_types)


def _is_unique(values):
    """Checks if the values contain no duplicates
    """
    values = list(values)
    return len(values) == len(set(values))


def _rows_by_key(before, after, key, cache):
    """Pair the rows of two sequences by their identity key

    Rows keep the order of the sequence after the change, rows that were
    removed follow at the end. The label of a row is its identity, e.g. the
    title of the service a UID points to.
    """
    old = dict((row[key], row) for row in before)
    new = dict((row[key], row) for row in after)
    order = [row[key] for row in after]
    order.extend(row[key] for row in before if row[key] not in new)
    for ident in order:
        label = _format_value(ident, cache)
        yield label, old.get(ident), new.get(ident)


def _rows_by_position(before, after):
    """Pair the rows of two sequences by their position
    """
    for idx in range(max(len(before), len(after))):
        label = translate(
            _(u"Row ${num}", mapping={"num": idx + 1}), to_utf8=False)
        row_before = before[idx] if idx < len(before) else None
        row_after = after[idx] if idx < len(after) else None
        yield label, row_before, row_after


def _rows_diff_lines(before, after, cache, indent):
    """Return the diff lines for two sequences of records

    Rows with an identity key (see `ROW_IDENTITY_KEYS`) are matched by it,
    so a row inserted in the middle does not shift every row below it onto
    its neighbour. Rows without one are matched by position.
    """
    key = _row_identity_key(before, after)
    if key:
        pairs = _rows_by_key(before, after, key, cache)
    else:
        pairs = _rows_by_position(before, after)

    lines = []
    for label, row_before, row_after in pairs:
        if row_before is None:
            lines.append(_row_line("added", row_after, label, key, cache,
                                   indent))
        elif row_after is None:
            lines.append(_row_line("removed", row_before, label, key, cache,
                                   indent))
        else:
            child = _diff_lines(row_before, row_after, cache, indent + 1)
            if child:
                lines.append(_diff_line("group", indent, label=label))
                lines.extend(child)
    return lines


def _row_line(kind, row, label, key, cache, indent):
    """Return the line of a row that was added or removed as a whole

    One line with the non-empty values of the row. The identity key is left
    out, it is the label already.
    """
    if isinstance(row, dict) and key:
        row = dict((name, value) for name, value in row.items()
                   if name != key)
    return _diff_line(kind, indent, label=label,
                      value=_summarize_record(row, cache))


def _summarize_record(record, cache):
    """Return a compact `key=value; ...` summary of a record's non-empty
    values, used when a whole row was added or removed.
    """
    if not isinstance(record, dict):
        return _format_value(record, cache)
    parts = []
    for key in sorted(record):
        value = record.get(key)
        if not value:
            continue
        parts.append(u"{}={}".format(
            _humanize_key(key), _format_value(value, cache)))
    return u"; ".join(parts) or translate(_("Empty"), to_utf8=False)


def _humanize_key(key):
    """Return a human readable label for a record key
    """
    if not isinstance(key, six.string_types):
        return key
    return api.safe_unicode(key)


def _format_value(value, cache):
    """Convert a single value into a human readable, localized string.

    Resolves UID references to their title/ID (memoized in `cache`), formats
    booleans as Yes/No and strips the portal path from physical paths.
    """
    if isinstance(value, bool):
        if value:
            return translate(_("Yes"), to_utf8=False)
        return translate(_("No"), to_utf8=False)
    if isinstance(value, dict):
        return _summarize_record(value, cache)
    if isinstance(value, (list, tuple)):
        return u"; ".join(_format_value(v, cache) for v in value)
    if value in (None, "", ()):
        return translate(_("Not set"), to_utf8=False)
    if isinstance(value, six.string_types):
        # XXX: bad data, e.g. in AS Method field
        if value == "None":
            return translate(_("Not set"), to_utf8=False)
        # 0 is detected as the portal UID
        if value == "0":
            return u"0"
        # remove the portal path to reduce noise in virtual hostings
        if value.startswith("/"):
            portal_path = api.get_path(api.get_portal())
            return api.safe_unicode(value.replace(portal_path, "", 1))
        if api.is_uid(value):
            return _resolve_uid(value, cache)
        if ISO_DATETIME.match(value):
            return _format_datetime(value)
        return api.safe_unicode(value)
    return api.safe_unicode(str(value))


def _format_datetime(value):
    """Return a date and time of a snapshot in the localized long format
    """
    date = dtime.to_DT(value)
    if not date:
        return api.safe_unicode(value)
    return api.safe_unicode(dtime.to_localized_time(date, long_format=True))


def _resolve_uid(uid, cache):
    """Resolve a UID to a title/ID, memoized via the given cache dict
    """
    if uid not in cache:
        cache[uid] = _get_title_or_id_from_uid(uid)
    return cache[uid]


def _get_title_or_id_from_uid(uid):
    """Returns the title or ID from the given UID
    """
    try:
        obj = api.get_object_by_uid(uid)
    except api.APIError:
        obj = None
    if not obj:
        return u"<Deleted {}>".format(uid)
    title_or_id = api.get_title(obj) or api.get_id(obj)
    return api.safe_unicode(title_or_id)


def disable_snapshots(obj):
    """Disable and removes all snapshots from the given object
    """
    # do not take more snapshots
    alsoProvides(obj, IDoNotSupportSnapshots)

    # do not display audit log
    noLongerProvides(obj, IAuditable)

    # remove all snapshots
    annotation = IAnnotations(obj)
    storage = annotation.get(SNAPSHOT_STORAGE)
    if storage:
        del(annotation[SNAPSHOT_STORAGE])
