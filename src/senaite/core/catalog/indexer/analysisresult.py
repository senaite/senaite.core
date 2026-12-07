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

"""What the analysis catalog keeps of a result, so that it can be read and
counted from the catalog: as a number, at a detection limit, against the
range of its specification, and whether it is out of it.

An analysis is reindexed when its result is set and submitted, and when the
specification of its sample changes, so these stay in step with it.
"""

from bika.lims import api
from bika.lims.api.analysis import is_out_of_range as get_out_of_range
from bika.lims.interfaces import IBaseAnalysis
from plone.indexer import indexer

# Keys of a results range that are limits
RANGE_KEYS = ("min", "max", "warn_min", "warn_max")


def get_number(analysis):
    """The result as a float, or None for a result that is no number

    A selection keeps the number of its option as result, so only the
    result of a numeric analysis is a number.
    """
    if analysis.getResultType() != "numeric":
        return None
    result = analysis.getResult()
    if not api.is_floatable(result):
        return None
    return api.to_float(result)


@indexer(IBaseAnalysis)
def numeric_result(instance):
    """The result as a number, None when it is none
    """
    return get_number(instance)


@indexer(IBaseAnalysis)
def detection_limit(instance):
    """"<" for a result below the lower detection limit, ">" above the
    upper one, empty otherwise
    """
    if get_number(instance) is None:
        return ""
    if instance.isBelowLowerDetectionLimit():
        return "<"
    if instance.isAboveUpperDetectionLimit():
        return ">"
    return ""


@indexer(IBaseAnalysis)
def results_range(instance):
    """The limits of the specification of the analysis as a plain mapping
    of numbers, e.g. {"min": 6.5, "max": 9.5}, without the ones not set
    """
    results_range = instance.getResultsRange() or {}
    limits = {}
    for key in RANGE_KEYS:
        value = results_range.get(key)
        if api.is_floatable(value):
            limits[key] = api.to_float(value)
    return limits


@indexer(IBaseAnalysis)
def is_out_of_range(instance):
    """Whether the result is out of the range of its specification
    """
    if get_number(instance) is None:
        return False
    return get_out_of_range(instance)[0]
