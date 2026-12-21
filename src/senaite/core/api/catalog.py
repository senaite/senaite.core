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

import re

import six
from six.moves.urllib.parse import unquote_plus

from bika.lims.api import APIError
from BTrees.IIBTree import IITreeSet
from BTrees.IOBTree import IOBTree
from BTrees.OOBTree import OOBTree
from bika.lims.api import get_portal
from bika.lims.api import get_request
from bika.lims.api import get_tool
from bika.lims.api import safe_unicode
from Products.CMFPlone.UnicodeSplitter import CaseNormalizer
from Products.CMFPlone.UnicodeSplitter import Splitter
from Products.ZCatalog.interfaces import IZCatalog
from Products.ZCTextIndex.ZCTextIndex import PLexicon
from senaite.core import logger
from senaite.core.catalog.indexable import to_unicode
from zExceptions import NotFound
from ZODB._compat import cPickle
from ZODB.POSException import POSKeyError
from zope.annotation.interfaces import IAnnotations

# What loading the stored state of a damaged object raises. ZODB unpickles
# with the pickle module of its compat layer, so its error is taken there
LOAD_ERRORS = (
    AttributeError,
    EOFError,
    ImportError,
    IndexError,
    KeyError,
    POSKeyError,
    TypeError,
    ValueError,
    cPickle.UnpicklingError,
)

# Request annotation key of the objects `get_loaded_object` could not load
DAMAGED_OBJECTS_KEY = "senaite.core.api.catalog.damaged_objects"


def get_catalog(name_or_obj):
    """Get the catalog by name or from the object

    :param name_or_obj: name of the catalog or a catalog object
    :returns: catalog object
    """
    if is_catalog(name_or_obj):
        return name_or_obj

    catalog = None
    if isinstance(name_or_obj, six.string_types):
        catalog = get_tool(name_or_obj)
    if not is_catalog(catalog):
        raise APIError("No catalog found for %s" % repr(name_or_obj))
    return catalog


def is_catalog(obj):
    """Checks if the given object is a catalog

    :param obj: An object
    :returns: True/False if the object is a ZCatalog object
    """
    return IZCatalog.providedBy(obj)


def get_indexes(catalog):
    """Return the indexes of the catalog

    :param catalog: Catalog object
    :returns: List of all index names
    """
    catalog = get_catalog(catalog)
    return catalog.indexes()


def get_columns(catalog):
    """Return the columns of the catalog

    :param catalog: Catalog object
    :returns: List of all column names
    """
    catalog = get_catalog(catalog)
    return catalog.schema()


def add_index(catalog, index, index_type, indexed_attrs=None):
    """Add an index to the catalog

    :param catalog: Catalog object
    :param index: Index id
    :returns: True when the index was added successfully otherwise False
    """
    catalog = get_catalog(catalog)
    indexes = get_indexes(catalog)
    if index in indexes:
        return False
    if index_type == "ZCTextIndex":
        return add_zc_text_index(catalog, index, indexed_attrs=indexed_attrs)
    catalog.addIndex(index, index_type)
    # set indexed attribute
    index_obj = get_index(catalog, index)
    if indexed_attrs and hasattr(index_obj, "indexed_attrs"):
        if not isinstance(indexed_attrs, list):
            indexed_attrs = [indexed_attrs]
        index_obj.indexed_attrs = indexed_attrs
    return True


def del_index(catalog, index):
    """Delete an index from the catalog

    :param catalog: Catalog object
    :param index: Index id
    :returns: True when the index was deleted successfully otherwise False
    """
    catalog = get_catalog(catalog)
    indexes = get_indexes(catalog)
    if index not in indexes:
        return False
    catalog.delIndex(index)
    return True


def get_index(catalog, index):
    """Get an index from the catalog

    :param catalog: Catalog object
    :param index: Index id
    :returns: Index object or None
    """
    catalog = get_catalog(catalog)
    indexes = get_indexes(catalog)
    if index not in indexes:
        return None
    return catalog.Indexes[index]


def add_zc_text_index(catalog, index, lex_id="Lexicon", indexed_attrs=None):
    """Add ZC text index to the catalog

    :param catalog: Catalog object
    :param index: Index id
    :returns: True when the index was added successfully, otherwise False
    """
    catalog = get_catalog(catalog)
    indexes = get_indexes(catalog)

    if index in indexes:
        return False

    # check if the lexicon exists
    lexicon = getattr(catalog, lex_id, None)
    if lexicon is None:
        # create the lexicon first
        splitter = Splitter()
        casenormalizer = CaseNormalizer()
        pipeline = [splitter, casenormalizer]
        lexicon = PLexicon(lex_id, "Lexicon", *pipeline)
        catalog._setObject(lex_id, lexicon)

    class extra(object):
        doc_attr = indexed_attrs if indexed_attrs else index
        lexicon_id = lex_id
        index_type = "Okapi BM25 Rank"

    catalog.addIndex(index, "ZCTextIndex", extra)
    return True


def merge_index_rows(first, second):
    """Return the documents of both rows of an index in a single set

    :param first: documents of a row, a set or a single document id
    :param second: documents of another row
    :returns: IITreeSet with the documents of both
    """
    row = IITreeSet()
    for documents in (first, second):
        if isinstance(documents, int):
            row.insert(documents)
        else:
            row.update(documents)
    return row


def convert_index_keys_to_unicode(catalog, index):
    """Rewrite the keys of a text index as unicode

    The documents are in the index already, only the type of their keys is
    not the one we want. Moving them into a fresh BTree costs no object
    access at all, where a reindex would load every object of the catalog
    to arrive at the very same keys.

    Two keys that only differ in their type end up as one, their documents
    are merged.

    :param catalog: Catalog object
    :param index: Index id
    :returns: the number of keys that were rewritten
    """
    catalog = get_catalog(catalog)
    index = catalog.Indexes.get(index)
    if index is None:
        return 0

    rewritten = 0
    forward = OOBTree()
    for key, documents in index._index.items():
        if isinstance(key, bytes):
            rewritten += 1
        new_key = to_unicode(key)
        known = forward.get(new_key)
        if known is None:
            forward[new_key] = documents
        else:
            forward[new_key] = merge_index_rows(known, documents)

    reverse = IOBTree()
    for document, keys in index._unindex.items():
        reverse[document] = to_unicode(keys)

    index._index = forward
    index._unindex = reverse
    # `_length` counts the distinct keys, and merged ones are gone
    index._length.set(len(forward))
    index._increment_counter()

    return rewritten


def reindex_index(catalog, index):
    """Reindex the index of the catalog

    :param catalog: Catalog object
    :param index: Index id
    :returns: True when the index was reindexd successfully, otherwise False
    """
    catalog = get_catalog(catalog)
    indexes = get_indexes(catalog)

    if index not in indexes:
        return False

    catalog.manage_reindexIndex(index, REQUEST=get_request())
    return True


def add_column(catalog, column):
    """Add a column to the catalog

    :param catalog: Catalog object
    :param column: Column name
    :returns: True when the column  was added successfully, otherwise False
    """
    catalog = get_catalog(catalog)
    columns = get_columns(catalog)

    if column in columns:
        return False

    catalog.addColumn(column)
    return True


def del_column(catalog, column):
    """Delete a column from the catalog

    :param catalog: Catalog object
    :param column: Column name
    :returns: True when the column  was deleted successfully, otherwise False
    """
    catalog = get_catalog(catalog)
    columns = get_columns(catalog)

    if column not in columns:
        return False

    catalog.delColumn(column)
    return True


def to_searchable_text_qs(qs, op="AND", wildcard=True):
    """Convert the query string for a searchable text index

    https://zope.readthedocs.io/en/latest/zopebook/SearchingZCatalog.html#searching-zctextindexes

    NOTE: we do not support parenthesis, questionmarks or negated searches,
          because this raises quickly parse errors for ZCTextIndexes

    :param qs: search string
    :param op: operator for token concatenation
    :param wildcard: append `*` to the tokens
    :returns: sarchable text string
    """
    OPERATORS = ["AND", "OR"]
    WILDCARDS = ["*", "?"]

    if op not in OPERATORS:
        op = "AND"
    if not isinstance(qs, six.string_types):
        return ""

    def is_op(token):
        return token.upper() in OPERATORS

    def is_wc(char):
        return char in WILDCARDS

    def append_op_after(index, token, tokens):
        # do not append an operator after the last token
        if index == len(tokens) - 1:
            return False
        # do not append an operator if the next token is an operator
        next_token = tokens[num + 1]
        if is_op(next_token):
            return False
        # append an operator (AND/OR) after this token
        return True

    # convert to unicode
    term = unquote_plus(safe_unicode(qs))

    # Wildcards at the beginning are not allowed and therefore removed!
    first_char = term[0] if len(term) > 0 else ""
    if is_wc(first_char):
        term = term.replace(first_char, "", 1)

    # splits the string on all characters that do not match the regex
    regex = r"[^\w\-\_\.\<\>\+\{\}\:\/\?\$]"

    # allow only words when searching just a single character
    if len(term) == 1:
        regex = r"[^\w]"

    tokens = re.split(regex, term, flags=re.U | re.I)

    # filter out all empty tokens
    tokens = filter(None, tokens)

    # cleanup starting operators
    while tokens and is_op(tokens[0]):
        tokens.pop(0)

    # cleanup any trailing operators
    while tokens and is_op(tokens[-1]):
        tokens.pop(-1)

    parts = []

    for num, token in enumerate(tokens):

        # retain wildcards at the end of a token
        last_token_char = token[-1] if len(token) > 0 else ""

        # append operators without changes and continue
        if is_op(token):
            parts.append(token.upper())
            continue

        # append wildcard to token
        if wildcard and not is_op(token) and not is_wc(last_token_char):
            token = token + "*"

        # append the token
        parts.append(token)

        # check if we need to append an operator after the current token
        if append_op_after(num, token, tokens):
            parts.append(op)

    # return the final querystring
    return u" ".join(parts)


def get_loaded_object(brain, unrestricted=False):
    """The object of a catalog entry with its stored state loaded, or None

    A catalog entry can point to an object whose stored state is damaged and
    cannot be loaded. `getObject` returns such an object as an unloaded
    ghost, and the error only shows when its first attribute is read, deep
    inside whatever reads it. Loading the state here logs the object and
    lets the caller skip it.

    A catalog entry whose object is gone returns None without a log entry,
    as stale entries are common and harmless here.

    :param brain: a catalog entry
    :param unrestricted: get the object without checking the permissions of
        the current user, e.g. in an upgrade step anyone may run
    :returns: the object, or None when it is gone or cannot be loaded
    """
    try:
        if unrestricted:
            obj = brain._unrestrictedGetObject()
        else:
            obj = brain.getObject()
    except POSKeyError as error:
        # the container holds the object, but its record is missing
        return skip_damaged(brain.getPath(), error)
    except (AttributeError, KeyError):
        return None
    return load_state(obj, brain.getPath())


def get_loaded_object_by_path(path, unrestricted=False):
    """The object at a path of a catalog with its stored state loaded, or None

    Same as `get_loaded_object`, for code that walks the paths of a catalog
    rather than its entries. Walking the entries of a large catalog reads its
    metadata records, which can take far longer than the work done with the
    objects.

    :param path: the physical path of the object, as the catalog keeps it
    :param unrestricted: get the object without checking the permissions of
        the current user, e.g. in an upgrade step anyone may run
    :returns: the object, or None when it is gone or cannot be loaded
    """
    portal = get_portal()
    try:
        if unrestricted:
            obj = portal.unrestrictedTraverse(path)
        else:
            obj = portal.restrictedTraverse(path)
    except POSKeyError as error:
        # the container holds the object, but its record is missing
        return skip_damaged(path, error)
    except (AttributeError, KeyError, NotFound):
        return None
    return load_state(obj, path)


def load_state(obj, path):
    """Load the stored state of the object, or skip it when it is damaged

    :param obj: the object, possibly an unloaded ghost
    :param path: the physical path of the object, for the log
    :returns: the object, or None when its state cannot be loaded
    """
    if obj is None or not getattr(obj, "_p_activate", None):
        return obj
    try:
        obj._p_activate()
    except LOAD_ERRORS as error:
        return skip_damaged(path, error)
    return obj


def skip_damaged(path, error):
    """Log and list an object that cannot be loaded

    :param path: the physical path of the object
    :param error: the error the object raised when it was loaded
    :returns: None, for the caller to skip the object
    """
    reason = "{}: {}".format(type(error).__name__, error)
    logger.error("Cannot load the object of {}: {}".format(path, reason))
    get_damaged_objects().append((path, reason))
    return None


def get_damaged_objects():
    """The objects `get_loaded_object` could not load in this request

    An upgrade step lists them when it is done, see
    `senaite.core.subscribers.upgrade`.

    :returns: list of (path, reason) tuples, to be changed in place
    """
    request = get_request()
    if request is None:
        return []
    return IAnnotations(request).setdefault(DAMAGED_OBJECTS_KEY, [])
