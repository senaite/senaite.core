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

from Acquisition import aq_inner
from Acquisition import aq_parent
from plone.indexer.interfaces import IIndexableObject
from Products.CMFPlone.utils import safe_callable
from zope.annotation.interfaces import IAnnotations
from zope.interface import implementer
from zope.interface import providedBy
from zope.interface.declarations import getObjectSpecification
from zope.interface.declarations import ObjectSpecification
from zope.interface.declarations import ObjectSpecificationDescriptor

# Types of index whose keys are the value of the object as it is
TEXT_INDEX_TYPES = ("FieldIndex", "KeywordIndex")

# Mark on the portal that the text indexes hold unicode only. The upgrade
# step `index_text_as_unicode` sets it once it has rewritten them, the
# installer on a new site. Until it is set the wrapper below hands out the
# values as they are.
UNICODE_INDEXES_KEY = "senaite.core.upgrade.unicode_indexes"

# Names the catalog uses to keep track of its objects. Their type is not ours
# to change: the path is the key of the `uids` mapping of the catalog, and
# the others are compared against values that come from elsewhere.
STRUCTURAL_NAMES = (
    "allowedRolesAndUsers",
    "getId",
    "getPhysicalPath",
    "id",
    "object_provides",
    "path",
    "UID",
)


def has_unicode_indexes(portal):
    """Whether the text indexes of the portal hold unicode only

    :param portal: the portal, or None
    :returns: True when the mark is set on the portal
    """
    if portal is None:
        return False
    return IAnnotations(portal).get(UNICODE_INDEXES_KEY, False)


def set_unicode_indexes(portal):
    """Mark the text indexes of the portal as holding unicode only

    :param portal: the portal
    """
    IAnnotations(portal)[UNICODE_INDEXES_KEY] = True


def to_unicode(value):
    """Return the value with its byte strings turned into unicode

    Leaves everything else as it is, lists and tuples keep their type.

    :param value: the value of an index
    :returns: the value without byte strings
    """
    if isinstance(value, bytes):
        return value.decode("utf-8", "replace")
    if isinstance(value, (list, tuple)):
        return type(value)(map(to_unicode, value))
    return value


class WrapperSpecification(ObjectSpecificationDescriptor):
    """Hands out the interfaces of the wrapped object, as the wrapper of
    `plone.indexer` does
    """

    def __get__(self, inst, cls=None):
        if inst is None:
            return getObjectSpecification(cls)
        provided = providedBy(inst._getWrappedObject())
        return ObjectSpecification(provided, type(inst))


@implementer(IIndexableObject)
class AlignedIndexableObject(object):
    """Wraps an indexable object and hands a text index unicode

    Python 2 compares a byte string with unicode by decoding the bytes as
    ascii. Inside the BTree of an index that raises as soon as one of the
    keys holds a non-ASCII character, which is why an index must not hold
    both types. The value an Archetypes accessor returns is a byte string,
    the one of a Dexterity field is unicode, so without this wrapper the
    type of a key depends on the content type behind it.

    Unicode is the one type every index ends up with, so this wrapper hands
    out unicode and nothing else, once the indexes are unicode. Reading the
    type off the index instead was tried and does not hold: the smallest key
    is a sample of one, and in an index that holds both types it answers for
    the minority. A single byte string among a hundred unicode keys then
    turned every write into a byte string, and the first value with an
    umlaut raised.

    The upgrade step `index_text_as_unicode` rewrites the keys that are
    still byte strings and leaves a mark on the portal. Before that mark is
    set this wrapper hands out every value as it is, exactly as before:
    unicode would raise in an index that still holds a non-ascii byte
    string, even a plain ascii value. A site in use between deploying this
    code and upgrading, and the upgrade steps that run before the rewrite,
    thus index as they did on 2.x.

    Only the names that are a FieldIndex or a KeywordIndex of this catalog
    are touched, and never the ones the catalog itself keeps track of.
    """

    __providedBy__ = WrapperSpecification()

    def __init__(self, wrapped, catalog):
        self.__wrapped = wrapped
        self.__catalog = catalog
        # The catalogs live in the portal, so the portal is the parent of
        # the catalog, whether a site is set or not
        portal = aq_parent(aq_inner(catalog))
        self.__unicode = has_unicode_indexes(portal)

    def _getWrappedObject(self):
        return self.__wrapped

    def __str__(self):
        return self.__wrapped.__str__()

    def needs_unicode(self, name):
        """Whether the value of this name goes into a text index

        :param name: the name of an index or of a metadata column
        :returns: True when the value has to be handed out as unicode
        """
        if not self.__unicode:
            return False
        if name in STRUCTURAL_NAMES:
            return False
        index = self.__catalog.Indexes.get(name)
        if index is None:
            return False
        return index.__class__.__name__ in TEXT_INDEX_TYPES

    def __getattr__(self, name):
        value = getattr(self.__wrapped, name)
        if not self.needs_unicode(name):
            return value
        if safe_callable(value):
            return lambda *args, **kw: to_unicode(value(*args, **kw))
        return to_unicode(value)
