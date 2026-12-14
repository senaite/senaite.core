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

from App.class_init import InitializeClass
from senaite.core.catalog.base_catalog import COLUMNS as BASE_COLUMNS
from senaite.core.catalog.base_catalog import INDEXES as BASE_INDEXES
from senaite.core.catalog.base_catalog import BaseCatalog
from senaite.core.interfaces import ISampleCatalog
from zope.interface import implementer

CATALOG_ID = "senaite_catalog_sample"
CATALOG_TITLE = "Senaite Sample Catalog"

INDEXES = BASE_INDEXES + [
    # id, indexed attribute, type
    ("assigned_state", "", "FieldIndex"),
    ("getAnalysesKeywords", "", "KeywordIndex"),
    ("getBatchUID", "", "FieldIndex"),
    ("getClientID", "", "FieldIndex"),
    ("getClientSampleID", "", "FieldIndex"),
    ("getClientTitle", "", "FieldIndex"),
    ("getClientUID", "", "FieldIndex"),
    ("getDatePublished", "", "DateIndex"),
    ("getDateReceived", "", "DateIndex"),
    ("getDateSampled", "", "DateIndex"),
    ("getDateVerified", "", "DateIndex"),
    ("getDueDate", "", "DateIndex"),
    ("getPrinted", "", "FieldIndex"),
    ("getPrioritySortkey", "", "FieldIndex"),
    ("getProgress", "", "FieldIndex"),
    ("getReceivedBy", "", "FieldIndex"),
    ("getSamplePointUID", "", "FieldIndex"),
    ("getSampleTypeUID", "", "FieldIndex"),
    ("getSampler", "", "FieldIndex"),
    ("getSamplingDate", "", "DateIndex"),
    ("isRootAncestor", "", "BooleanIndex"),
    ("is_received", "", "BooleanIndex"),
    ("labels", "", "KeywordIndex"),
    # https://zope.readthedocs.io/en/latest/zopebook/SearchingZCatalog.html
    ("listing_searchable_text", "", "ZCTextIndex"),
    ("modified", "", "DateIndex"),
    ("sortable_title", "", "FieldIndex"),
]

COLUMNS = BASE_COLUMNS + [
    # attribute name
    "assigned_state",
    "getAnalysesKeywords",
    "getAnalysesNum",
    "getBatchID",
    "getBatchUID",
    "getBatchURL",
    "getClientID",
    "getClientOrderNumber",
    "getClientReference",
    "getClientSampleID",
    "getClientTitle",
    "getClientUID",
    "getContactUID",
    "getDatePublished",
    "getDateReceived",
    "getDateSampled",
    "getDateVerified",
    "getDescendantsUIDs",
    "getDueDate",
    "getInternalUse",
    "getInvoiceExclude",
    "getLabels",
    "getPrinted",
    "getPrioritySortkey",
    "getProfilesTitleStr",
    "getProgress",
    "getRawParentAnalysisRequest",
    "getSamplePointTitle",
    "getSampler",
    "getSampleTypeTitle",
    "getSampleTypeUID",
    "getSamplingDate",
    "getSamplingDeviationTitle",
    "getSamplingWorkflowEnabled",
    "getStorageLocationTitle",
    "getStorageLocationUID",
    "getTemplateTitle",
    "getTemplateUID",
]

TYPES = [
    # portal_type name
    "AnalysisRequest",
]


@implementer(ISampleCatalog)
class SampleCatalog(BaseCatalog):
    """Catalog for sample objects
    """
    def __init__(self):
        BaseCatalog.__init__(self, CATALOG_ID, title=CATALOG_TITLE)

    @property
    def mapped_catalog_types(self):
        return TYPES


InitializeClass(SampleCatalog)
