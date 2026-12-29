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

import json
import sys
import traceback

import Missing
import six
from AccessControl import Unauthorized
from AccessControl import getSecurityManager
from AccessControl.Permissions import view as View
from AccessControl.ZopeGuards import guarded_getattr
from bika.lims import api
from bika.lims import logger
from bika.lims.api import security
from bika.lims.utils import to_utf8
from plone.app.textfield import RichTextValue
from Products.Archetypes.config import TOOL_NAME
from Products.CMFCore.permissions import ManagePortal
from Products.CMFCore.utils import getToolByName
from senaite.core.browser.fields.parsing import parse_record_literal
from senaite.core.permissions import AccessJSONAPI
from senaite.core.permissions import ReadJSONAPI


def check_permission(permission, obj):
    """Check the given permission on the given object

    Raises Unauthorized if the current user does not hold `permission`
    on the passed-in object.
    """
    if getSecurityManager().checkPermission(permission, obj):
        return
    msg = "You don't have the '{0}' permission on {1}".format(
        permission, obj.absolute_url())
    raise Unauthorized(msg)


def check_jsonapi_permission(obj):
    """Check the AccessJSONAPI permission on the given object

    This guards the state-changing JSON API routes against anonymous
    and under-privileged callers (CWE-862).
    """
    check_permission(AccessJSONAPI, obj)


def check_jsonapi_read_permission(obj):
    """Check the ReadJSONAPI permission on the given object

    This guards the reading JSON API routes (CWE-862). They are held by
    every authenticated user, because the UI calls them from views
    those users work in, and the data they return is bounded by the
    View permission on each object. Anonymous must not reach them: the
    routes take a caller-chosen catalog and answer with field data in
    bulk, which turns whatever is anonymously viewable through
    acquisition into a single downloadable dump.
    """
    check_permission(ReadJSONAPI, obj)


def is_secured_catalog(catalog):
    """Checks if the catalog returns the allowed results only

    :param catalog: Catalog tool
    :returns: True if the catalog filters its results by the permissions
        of the current user, or if the user is allowed to see them all
    """
    if "allowedRolesAndUsers" in catalog.indexes():
        return True
    return security.check_permission(ManagePortal, api.get_portal())


def is_viewable(obj):
    """Checks if the current user is allowed to view the object

    :param obj: Content object
    :returns: True if the user has the View permission for the object
    """
    return security.check_permission(View, obj)


def is_viewable_brain(brain):
    """Checks if the current user is allowed to view the object of a brain

    :param brain: Catalog brain
    :returns: True if the user has the View permission for the object
    """
    obj = api.get_object(brain, default=None)
    if obj is None:
        return False
    return is_viewable(obj)


def is_readable_field(field, instance):
    """Checks if the current user is allowed to read the field

    :param field: Schema field of the object
    :param instance: Content object
    :returns: True if the user has the read permission of the field
    """
    check = getattr(field, "checkPermission", None)
    if check is None:
        return True
    return bool(check("view", instance))


def get_public_method(instance, name):
    """Returns the method of the object the current user is allowed to call

    :param instance: Content object
    :param name: Name of the method
    :returns: Method or None if it is private, protected or missing
    """
    try:
        method = guarded_getattr(instance, name, None)
    except Unauthorized:
        return None
    if not callable(method):
        return None
    return method


def set_error_status(exc, request):
    """Put the status an exception carries onto the response.

    A typed JSON API error knows the status it means (401, 403, 404,
    ...); anything else is a server error. The status belongs to the
    error reaching the client, so it is set here, where the envelope is
    built, and not where the exception object was made: an error that is
    caught on the way to a successful answer must not leave its status
    behind on that answer.

    :param request: the current request, or None outside one
    """
    status = getattr(exc, "status", None)
    if not isinstance(status, int):
        status = 500
    if request is None:
        return
    response = getattr(request, "response", None)
    if response is not None:
        response.setStatus(status)


def handle_errors(f):
    """JSON error handler for the SENAITE API routes.

    Returns a JSON envelope with only the exception message and its
    class name, and sets the HTTP status the exception carries; the
    full traceback is logged server-side but never included in the
    response body. An earlier implementation stuffed
    `traceback.format_exc()` verbatim into the `message` field, which
    leaked file paths, function names, and code structure to any caller
    that could trigger an error (CWE-209 information exposure through
    an error message).

    A refusal that answers 200 with a failure envelope reads as success
    to a proxy, a log, a monitoring check and a browser alike, none of
    which parse the body.
    """
    from plone.jsonapi.core.browser.helpers import error

    def decorator(*args, **kwargs):
        try:
            return f(*args, **kwargs)
        except Exception as exc:
            logger.error(
                "JSON API error in %s: %s",
                getattr(f, "__name__", repr(f)),
                traceback.format_exc(),
            )
            set_error_status(exc, api.get_request())
            return error(str(exc), type=type(exc).__name__)

    return decorator


def get_include_fields(request):
    """Retrieve include_fields values from the request
    """
    include_fields = []
    rif = request.get("include_fields", "")
    if "include_fields" in request:
        include_fields = [x.strip()
                          for x in rif.split(",")
                          if x.strip()]
    if "include_fields[]" in request:
        include_fields = request['include_fields[]']
    return include_fields


def load_brain_metadata(proxy, include_fields):
    """Load values from the catalog metadata into a list of dictionaries
    """
    ret = {}
    for index in proxy.indexes():
        if index not in proxy:
            continue
        if include_fields and index not in include_fields:
            continue
        val = getattr(proxy, index)
        if val != Missing.Value:
            try:
                json.dumps(val)
            except Exception:
                continue
            ret[index] = val
    return ret


def load_field_values(instance, include_fields):
    """Load values from an AT object schema fields into a list of dictionaries
    """
    # TODO AT/Dexterity support. Refactor all this
    ret = {}
    val = None
    fields = api.get_fields(instance)
    for fieldname, field in fields.items():
        if include_fields and fieldname not in include_fields:
            continue
        if not is_readable_field(field, instance):
            continue
        try:
            val = field.get(instance)
        except AttributeError:
            # If this error is raised, make a look to the add-on content
            # expressions used to obtain their data.
            print("AttributeError:", sys.exc_info()[1])
            print("Unreachable object. Maybe the object comes from an Add-on")
            print(traceback.format_exc())

        if isinstance(val, RichTextValue):
            val = val.raw

        if val and not api.is_dexterity_content(instance):
            field_type = field.type
            # If it a proxy field, we should know to the type of the proxied
            # field
            if field_type == 'proxy':
                actual_field = field.get_proxy(instance)
                field_type = actual_field.type
            if field_type == "blob" or field_type == 'file':
                continue
            # I put the UID of all references here in *_uid.
            if field_type in ['reference', 'uidreference']:
                if type(val) in (list, tuple):
                    ret[fieldname + "_uid"] = [v.UID() for v in val]
                    val = [to_utf8(v.Title()) for v in val]
                else:
                    ret[fieldname + "_uid"] = val.UID()
                    val = val.Title()
            elif field_type == 'boolean':
                val = True if val else False

        if val and isinstance(val, six.string_types):
            val = to_utf8(val)

        try:
            json.dumps(val)
        except Exception:
            val = str(val)
        ret[fieldname] = val
    return ret


def get_include_methods(request):
    """Retrieve include_methods values from the request
    """
    include_methods = request.get("include_methods[]")
    if not include_methods:
        include_methods = request.get("include_methods", [])

    if isinstance(include_methods, six.string_types):
        include_methods = include_methods.split(",")
        include_methods = map(lambda me: me.strip(), include_methods)

    return filter(None, include_methods)


def load_method_values(instance, include_methods):
    ret = {}
    for name in include_methods:
        method = get_public_method(instance, name)
        if method is None:
            continue
        ret[name] = method()
    return ret


def resolve_request_lookup(context, request, fieldname):
    if fieldname not in request:
        return []
    brains = []
    at = getToolByName(context, TOOL_NAME, None)
    entries = request[fieldname] if type(request[fieldname]) in (list, tuple) \
        else [request[fieldname], ]
    for entry in entries:
        contentFilter = {}
        for value in entry.split("|"):
            if ":" in value:
                index, value = value.split(":", 1)
            else:
                index, value = 'id', value
            if index in contentFilter:
                v = contentFilter[index]
                v = v if type(v) in (list, tuple) else [v, ]
                v.append(value)
                contentFilter[index] = v
            else:
                contentFilter[index] = value
        # search all possible catalogs
        if 'portal_type' in contentFilter:
            catalogs = at.getCatalogsByType(contentFilter['portal_type'])
        elif 'uid' in contentFilter:
            # If a uid is found, the object could be searched for its own uid
            uc = getToolByName(context, 'uid_catalog')
            return uc(UID=contentFilter['uid'])

        else:
            catalogs = [getToolByName(context, 'portal_catalog'), ]
        for catalog in catalogs:
            _brains = catalog(contentFilter)
            if _brains:
                brains.extend(_brains)
                break
    return brains


def set_fields_from_request(obj, request):
    """Search request for keys that match field names in obj,
    and call field mutator with request value.

    The list of fields for which schema mutators were found
    is returned.
    """
    schema = obj.Schema()
    # fields contains all schema-valid field values from the request.
    fields = {}
    for fieldname, value in request.items():
        if fieldname not in schema:
            continue
        field = schema[fieldname]
        widget = field.getWidgetName()
        if widget in ["ReferenceWidget"]:
            brains = []
            if value:
                brains = resolve_request_lookup(obj, request, fieldname)
                if not brains:
                    logger.warning(
                        "JSONAPI: Can't resolve reference: {} {}"
                        .format(fieldname, value))
                    return []
            if schema[fieldname].multiValued:
                value = [b.UID for b in brains] if brains else []
            else:
                value = brains[0].UID if brains else None
        fields[fieldname] = value
    # Write fields.
    for fieldname, value in fields.items():
        field = schema[fieldname]
        fieldtype = field.getType()
        if fieldtype == 'Products.Archetypes.Field.BooleanField':
            if value.lower() in ('0', 'false', 'no') or not value:
                value = False
            else:
                value = True
        elif fieldtype in ['senaite.core.browser.fields.records.RecordsField',
                           'senaite.core.browser.fields.record.RecordField']:
            try:
                value = parse_record_literal(value)
            except Exception:
                logger.warning(
                    "JSONAPI: " + fieldname + ": Invalid "
                    "JSON/Python variable")
                return []
        mutator = field.getMutator(obj)
        if mutator:
            mutator(value)
        else:
            field.set(obj, value)
    obj.reindexObject()
    return fields.keys()
