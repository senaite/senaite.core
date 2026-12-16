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

from plone.indexer.interfaces import IIndexableObject
from six import text_type
from Products.CMFPlone.utils import safe_callable
from zope.interface import implementer
from zope.interface import providedBy
from zope.interface.declarations import getObjectSpecification
from zope.interface.declarations import ObjectSpecification
from zope.interface.declarations import ObjectSpecificationDescriptor

# Types of index whose keys are the value of the object as it is
TEXT_INDEX_TYPES = ("FieldIndex", "KeywordIndex")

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


def to_bytes(value):
    """Return the value with its unicode turned into UTF-8 byte strings

    Leaves everything else as it is, lists and tuples keep their type.

    :param value: the value of an index
    :returns: the value without unicode
    """
    if isinstance(value, text_type):
        return value.encode("utf-8")
    if isinstance(value, (list, tuple)):
        return type(value)(map(to_bytes, value))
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
    """Wraps an indexable object and gives a text index the string type its
    keys already have

    Python 2 compares a byte string with unicode by decoding the bytes as
    ascii. Inside the BTree of an index that raises as soon as one of the
    keys holds a non-ASCII character, which is why an index must not hold
    both types. The value an Archetypes accessor returns is a byte string,
    the one of a Dexterity field is unicode, so without this wrapper the
    type of a key depends on the content type behind it.

    The index decides, not this wrapper: a value is turned into whatever
    the keys of that index are. An index without keys has just been rebuilt
    and starts as unicode, which is where every index ends up once the
    upgrade step has run. Until then nothing breaks, the keys of an index
    that still holds byte strings stay byte strings.

    Only the names that are a FieldIndex or a KeywordIndex of this catalog
    are touched, and never the ones the catalog itself keeps track of.
    """

    __providedBy__ = WrapperSpecification()

    def __init__(self, wrapped, catalog):
        self.__wrapped = wrapped
        self.__catalog = catalog

    def _getWrappedObject(self):
        return self.__wrapped

    def __str__(self):
        return self.__wrapped.__str__()

    def get_converter(self, name):
        """The conversion the keys of this index need, if any

        :param name: the name of an index or of a metadata column
        :returns: the function to put the value through, or None
        """
        if name in STRUCTURAL_NAMES:
            return None
        index = self.__catalog.Indexes.get(name)
        if index is None:
            return None
        if index.__class__.__name__ not in TEXT_INDEX_TYPES:
            return None
        keys = getattr(index, "_index", None)
        if not keys:
            # An index without keys is a rebuilt one, it starts as unicode
            return to_unicode
        if isinstance(keys.minKey(), bytes):
            return to_bytes
        return to_unicode

    def __getattr__(self, name):
        value = getattr(self.__wrapped, name)
        convert = self.get_converter(name)
        if convert is None:
            return value
        if safe_callable(value):
            return lambda *args, **kw: convert(value(*args, **kw))
        return convert(value)
