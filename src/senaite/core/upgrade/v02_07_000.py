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


import copy
import json
from collections import Counter
from datetime import timedelta

import six
import transaction
from bika.lims import api
from bika.lims.api import safe_unicode as u
from bika.lims.api import snapshot as snap_api
from bika.lims.browser.analysisrequest.add2 import \
    AR_CONFIGURATION_STORAGE
from bika.lims.browser.fields.uidreferencefield import get_backreferences
from bika.lims.browser.fields.uidreferencefield import \
    get_storage as get_at_backref_storage
from bika.lims.interfaces import IAuditable
from bika.lims.interfaces import IDetachedPartition
from bika.lims.interfaces import IInvalidated
from bika.lims.workflow.analysisrequest import do_action_to_analyses
from BTrees.OOBTree import OOBTree
from senaite.core.interfaces import IDispatched
from bika.lims.utils import tmpID
from persistent.list import PersistentList
from plone.app.blob.field import BlobWrapper
from plone.dexterity.utils import createContent
from plone.namedfile.file import NamedBlobFile
from plone.namedfile.interfaces import INamed
from plone.registry.interfaces import IRegistry
from Products.CMFEditions.interfaces import IVersioned
from senaite.core import logger
from senaite.core.api import dtime
from senaite.core.api.calculation import allow_module
from senaite.core.api.calculation import get_allowed_modules
from senaite.core.api.calculation import is_forbidden_module
from senaite.core.api.catalog import add_column
from senaite.core.api.catalog import del_column
from senaite.core.api.catalog import del_index
from senaite.core.api.catalog import get_loaded_object
from senaite.core.api.catalog import get_loaded_object_by_path
from senaite.core.api.catalog import convert_index_keys_to_unicode
from senaite.core.api.catalog import reindex_index
from senaite.core.catalog import ANALYSIS_CATALOG
from senaite.core.catalog import ATTACHMENTS_CATALOG
from senaite.core.catalog import CONTACT_CATALOG
from senaite.core.catalog import REPORT_CATALOG
from senaite.core.catalog import SAMPLE_CATALOG
from senaite.core.catalog.indexable import STRUCTURAL_NAMES
from senaite.core.catalog.indexable import TEXT_INDEX_TYPES
from senaite.core.catalog.indexable import has_unicode_indexes
from senaite.core.catalog.indexable import set_unicode_indexes
from senaite.core.catalog import SETUP_CATALOG
from senaite.core.catalog import WORKSHEET_CATALOG
from senaite.core.catalog.analysis_catalog import INDEXES as ANALYSIS_INDEXES
from senaite.core.catalog.attachments_catalog import AttachmentsCatalog
from senaite.core.catalog.attachments_catalog import TYPES as ATTACHMENTS_TYPES
from senaite.core.catalog.client_catalog import CATALOG_ID as CLIENT_CATALOG
from senaite.core.config import PROJECTNAME as product
from senaite.core.interfaces import IContentMigrator
from senaite.core.registry.schema import ICalculationImportsRegistry
from senaite.core.interfaces.catalog import ISenaiteCatalogObject
from senaite.core.schema.addressfield import BILLING_ADDRESS
from senaite.core.schema.addressfield import NAIVE_ADDRESS
from senaite.core.schema.addressfield import PHYSICAL_ADDRESS
from senaite.core.schema.addressfield import POSTAL_ADDRESS
from senaite.core.schema.uidreferencefield import get_backref_storage
from senaite.core.setuphandlers import _run_import_step
from senaite.core.setuphandlers import add_catalog_column
from senaite.core.setuphandlers import add_catalog_index
from senaite.core.setuphandlers import add_dexterity_items
from senaite.core.setuphandlers import setup_core_catalogs
from senaite.core.subscribers.auditlog import \
    reindex_object as reindex_auditlog_object
from senaite.core.upgrade import upgradestep
from senaite.core.upgrade.utils import UpgradeUtils
from senaite.core.upgrade.utils import blob_to_named_file
from senaite.core.upgrade.utils import copy_snapshots
from senaite.core.upgrade.utils import delete_object
from senaite.core.upgrade.utils import get_catalog_uids
from senaite.core.upgrade.utils import get_duplicate_uids
from senaite.core.upgrade.utils import import_typeinfo
from senaite.core.upgrade.utils import is_stale_uid_catalog_path
from senaite.core.upgrade.utils import iter_senaite_catalogs
from senaite.core.upgrade.utils import permanently_allow_type_for
from senaite.core.upgrade.utils import rebuild_index
from senaite.core.upgrade.utils import remove_at_portal_types
from senaite.core.upgrade.utils import \
    remove_duplicate_uid_catalog_records_of
from senaite.core.upgrade.utils import repair_uid_catalog_path
from senaite.core.upgrade.utils import restore_uid_catalog_record
from senaite.core.upgrade.utils import temporary_allow_type
from senaite.core.upgrade.utils import temporary_type_info
from senaite.core.upgrade.utils import uncatalog_object
from senaite.core.upgrade.v02_06_000 import get_setup_folder
from zope.annotation.interfaces import IAnnotations
from zope.component import getMultiAdapter
from zope.component import getUtility
from zope.interface import alsoProvides
from zope.interface import noLongerProvides

version = "2.7.0"  # Remember version number in metadata.xml and setup.py
profile = "profile-{0}:default".format(product)

# Single valued reference sub-fields of a partition record,
# which are stored as a list of one UID
PARTITION_REFERENCES = ("container", "preservation", "sampletype")

REMOVE_AT_TYPES = [
    "AnalysisSpec",
    "AnalysisSpecs",
    "ARReport",
    "AuditLog",
    "Contact",
    "Laboratory",
    "Calculation",
    "Calculations",
    "Method",
    "Methods",
    "Multifile",
    "SupplierContact",
    "Worksheet",
    "WorksheetFolder",
]

PORTAL_FOLDER_ITEMS = {
    # ID: ID, Title, FTI
    "worksheets": ("worksheets", "Worksheets", "Worksheets"),
}


EXCLUDE_FROM_NAV_BEHAVIOR = (
    "plone.app.dexterity.behaviors.exclfromnav.IExcludeFromNavigationDefault"
)

# Setup fields that 2.6.0 already stored in the senaite setup: their AT
# accessors forward to it, and the AT storage only holds the values from
# before. Migrating them would overwrite the current settings with these
SETUP_FIELDS_IN_DX = (
    "AllowManualResultCaptureDate",
    "AlwaysCCResponsiblesInReportEmail",
    "CategorizeSampleAnalyses",
    "DateSampledRequired",
    "EmailBodySamplePublication",
    "EmailFromSamplePublication",
    "EnableGlobalAuditlog",
    "ImmediateResultsEntry",
    "MaxNumberOfSamplesAdd",
    "SampleAnalysesRequired",
    "ShowLabNameInLogin",
)

# Indexes the 2.7.0 upgrade adds to existing core catalogs. Before #3068 the
# upgrade left them without the existing content
NEW_CORE_INDEXES = (
    (SAMPLE_CATALOG, "getAnalysesKeywords"),
    (SAMPLE_CATALOG, "getSamplePointUID"),
    (SAMPLE_CATALOG, "getSampleTypeUID"),
    (SAMPLE_CATALOG, "labels"),
    (ANALYSIS_CATALOG, "has_calculation"),
)


@upgradestep(product, version)
def reindex_new_core_indexes(tool):
    """Index the existing content in the indexes the upgrade added.

    `setup_core_catalogs` reindexed a new index through a catalog without
    acquisition context, so no catalog entry could be resolved and the
    index stayed empty or held only part of the content.
    """
    for catalog_id, index in NEW_CORE_INDEXES:
        reindex_empty_index(catalog_id, index)


def reindex_empty_index(catalog_id, index):
    """Reindex the index when it holds no object at all

    An index does not hold the objects without a value, e.g. the samples
    without a label, so it may hold fewer objects than its catalog although
    it is complete. The upgrade left the new indexes empty, so an index
    that holds any object was filled already.
    """
    catalog = api.get_tool(catalog_id)
    if index not in catalog.indexes():
        logger.info("No index '%s' in '%s' [SKIP]" % (index, catalog_id))
        return
    if catalog._catalog.getIndex(index).numObjects():
        logger.info("Index '%s' in '%s' holds objects already [SKIP]"
                    % (index, catalog_id))
        return
    logger.info("Reindexing '%s' in '%s' (%s objects) ..."
                % (index, catalog_id, len(catalog)))
    reindex_index(catalog, index)
    logger.info("Reindexing '%s' in '%s' [DONE]" % (index, catalog_id))


def get_calculation_import_modules(calculation):
    """The modules the Python imports of a calculation name

    The registry record holds ASCII text, while the records of an import
    hold unicode, so the names are converted. A name that is no ASCII text
    cannot be the name of a module and is left out.
    """
    modules = []
    for record in calculation.getPythonImports() or []:
        module = (record.get("module") or "").strip()
        if not module:
            continue
        try:
            modules.append(str(module))
        except UnicodeEncodeError:
            logger.warn("Calculation {} imports from {!r}, which is no "
                        "module".format(api.get_path(calculation), module))
    return modules


@upgradestep(product, version)
def allow_calculation_imports(tool):
    """Allow the modules calculations import from, and no more.

    The Python imports of a calculation may name only the modules the site
    allows. The record starts with the mathematical modules and the ones
    the calculations of the site already use, so that their formulas keep
    working. A module that reaches the system, the interpreter or the
    database is left out even when a calculation uses it; that calculation
    gives no result until its import is changed.
    """
    registry = getUtility(IRegistry)
    registry.registerInterface(ICalculationImportsRegistry)
    catalog = api.get_tool(SETUP_CATALOG)
    # whoever runs the upgrade, every calculation counts
    query = {"portal_type": "Calculation"}
    for brain in catalog.unrestrictedSearchResults(query):
        calculation = brain._unrestrictedGetObject()
        for module in get_calculation_import_modules(calculation):
            if is_forbidden_module(module):
                logger.warn(
                    "Calculation {} imports from {}, which calculations "
                    "must not use any more".format(
                        api.get_path(calculation), module))
                continue
            allow_module(module)
    logger.info("Calculations may import from: {}".format(
        ", ".join(sorted(get_allowed_modules()))))


@upgradestep(product, version)
def reindex_client_tree_allowed_roles_again(tool):
    """Add the `client:<uid>` token to the client-tree content again.

    The earlier steps searched the catalogs with an empty query, which
    returns nothing, so only content modified since carries the token.
    Client contacts do not find older samples and analyses of their
    client in the catalogs.
    """
    reindex_client_tree_allowed_roles()


@upgradestep(product, version)
def reindex_samplepoint_sampletype_title(tool):
    """Index the sample type titles of all sample points.
    """
    catalog = api.get_tool(SETUP_CATALOG)
    for brain in catalog(portal_type="SamplePoint"):
        api.get_object(brain).reindexObject(idxs=["sampletype_title"])


@upgradestep(product, version)
def drop_setup_marker_behavior(tool):
    """Drop the exclude-from-navigation marker from the Setup FTI.

    It is a marker interface, not a registered behavior, so every lookup
    of the type's behaviors raises BehaviorRegistrationNotFound. That is
    enough to refuse any update of the Setup object through the API.
    The profile no longer ships the line; an existing site keeps it in
    its FTI until it is removed here.
    """
    portal_types = api.get_tool("portal_types")
    fti = portal_types.getTypeInfo("Setup")
    if fti is None:
        logger.warning("Setup type not found [SKIP]")
        return
    behaviors = list(fti.behaviors)
    if EXCLUDE_FROM_NAV_BEHAVIOR not in behaviors:
        logger.info("Setup FTI has no stale marker behavior [SKIP]")
        return
    behaviors.remove(EXCLUDE_FROM_NAV_BEHAVIOR)
    fti.behaviors = tuple(behaviors)
    logger.info("Removed the stale marker behavior from the Setup FTI")


@upgradestep(product, version)
def normalize_id_formatting_rows(tool):
    """Store the ID formatting rows as unicode.

    The rows came over from the Archetypes RecordsField as native
    strings, and the Dexterity subfields are TextLine, which only
    accepts unicode. Validating the Setup object therefore fails with
    WrongContainedType over a field nobody edited, and because the
    JSON API validates the whole object before saving it, every
    programmatic update of the setup is refused.
    """
    setup = api.get_senaite_setup()
    if setup is None:
        logger.warning("SenaiteSetup not found [SKIP]")
        return
    # Read the stored value, not the field default: a site that has
    # never saved the ID server tab has no value of its own, and the
    # default is unicode already. Writing it out here would pin today's
    # defaults into that site's database for good.
    rows = setup.__dict__.get("id_formatting")
    if not rows:
        logger.info("No stored ID formatting rows to normalize [SKIP]")
        return
    setup.id_formatting = [normalized_row(row) for row in rows]
    logger.info("Normalized %s ID formatting row(s)" % len(rows))


def normalized_row(row):
    """Return the row with its string values as unicode."""
    return dict(
        (u(key), u(value) if isinstance(value, six.string_types) else value)
        for key, value in row.items())


@upgradestep(product, version)
def remove_stale_uid_catalog_records(tool):
    """Remove uid_catalog records that sit under the wrong path

    The AT to DX migrations created the Dexterity object first, which
    `plone.app.referenceablebehavior` catalogs under the absolute path with
    the throwaway uuid of `createContent`, and copied the UID of the
    Archetypes source only afterwards. The `uncatalog_object` of that time
    only tried the relative path, so the record under the absolute path
    survived, carrying a UID that belongs to nothing.

    Such a record stays unnoticed until the object is edited: the Dexterity
    modified handler then re-catalogs it under the absolute path, now with
    the real UID. From that moment on `uid_catalog(UID=...)` returns two
    brains, `api.get_brain_by_uid` cannot tell them apart and returns
    nothing, and every lookup through the SuperModel fails.

    Records are matched against the path convention of their object, so
    both halves of an already collided pair and the ones still waiting to
    collide are cleaned up.
    """
    logger.info("Removing stale uid_catalog records ...")

    portal = tool.aq_inner.aq_parent
    catalog = api.get_tool("uid_catalog", context=portal)
    types_tool = api.get_tool("portal_types", context=portal)

    # take a snapshot, the catalog is modified while repairing
    records = list(catalog._catalog.uids.items())
    total = len(records)
    stale = []
    skipped = 0

    for num, (path, rid) in enumerate(records):
        if num and num % 10000 == 0:
            logger.info("Checking uid_catalog record %s/%s" % (num, total))
        is_stale = is_stale_uid_catalog_path(types_tool, catalog, path, rid)
        if is_stale is None:
            skipped += 1
        elif is_stale:
            stale.append(path)

    logger.info("Found %s stale records out of %s" % (len(stale), total))
    if skipped:
        logger.info("Skipped %s records of an unknown portal type" % skipped)

    for path in stale:
        repair_uid_catalog_path(portal, catalog, path)

    logger.info("Removing stale uid_catalog records [DONE]")


@upgradestep(product, version)
def move_sample_add_form_layout(tool):
    """Move the layout of the Sample Add form to the senaite setup

    The order and the visibility of the fields of the Sample Add form are
    stored in an annotation. The form reads it from the senaite setup since
    the settings were moved there (#2821), but the annotation stayed in
    `bika_setup`, so the form fell back to the default layout.

    The layout is moved when the senaite setup has none, or an empty one,
    as the form creates an empty layout when it reads none. A layout saved
    in the senaite setup since is kept, as it is the one in use.
    """
    logger.info("Moving the layout of the Sample Add form ...")
    old_annotations = IAnnotations(api.get_bika_setup())
    new_annotations = IAnnotations(api.get_senaite_setup())

    layout = old_annotations.get(AR_CONFIGURATION_STORAGE)
    if not layout:
        logger.info("No layout in bika_setup [SKIP]")
    elif new_annotations.get(AR_CONFIGURATION_STORAGE):
        logger.warn("Layout in the senaite setup already, the one of "
                    "bika_setup is not used [SKIP]")
    else:
        items = copy.deepcopy(dict(layout))
        new_annotations[AR_CONFIGURATION_STORAGE] = OOBTree(items)
        del old_annotations[AR_CONFIGURATION_STORAGE]

    logger.info("Moving the layout of the Sample Add form [DONE]")


@upgradestep(product, version)
def restore_missing_uid_catalog_records(tool):
    """Catalog the objects that are missing in the uid_catalog

    `api.move_object` removed the uid_catalog record of a moved Dexterity
    object without adding a new one. Such an object is no longer found by
    its UID, and every reference to it looks broken.

    The UIDs of the other catalogs are compared with the ones of the
    uid_catalog, so only the objects behind a missing UID are woken up.
    Objects that do not belong into the uid_catalog and records of objects
    that no longer exist are left alone.
    """
    logger.info("Restoring missing uid_catalog records ...")

    portal = tool.aq_inner.aq_parent
    uid_catalog = api.get_tool("uid_catalog", context=portal)
    known = get_catalog_uids(uid_catalog)
    catalogs = list(iter_senaite_catalogs())
    catalogs.append(api.get_tool("portal_catalog", context=portal))
    restored = Counter()

    for catalog in catalogs:
        missing = get_catalog_uids(catalog) - known
        for uid in missing:
            obj = restore_uid_catalog_record(portal, uid_catalog, catalog, uid)
            if obj is not None:
                restored[api.get_portal_type(obj)] += 1
        known.update(missing)

    logger.info("Restored %s uid_catalog records: %s" % (
        sum(restored.values()), dict(restored)))
    logger.info("Restoring missing uid_catalog records [DONE]")


# Indexes the analyses are searched by: fields of their sample, whether
# their result is out of range, and who submitted it (id, type)
NEW_ANALYSIS_INDEXES = (
    ("getSamplePointUID", "FieldIndex"),
    ("getBatchUID", "FieldIndex"),
    ("getDateSampled", "DateIndex"),
    ("is_out_of_range", "BooleanIndex"),
    ("getSubmittedBy", "FieldIndex"),
)

# Metadata of the result: as a number, at a detection limit, against the
# range of its specification
NEW_ANALYSIS_COLUMNS = (
    "numeric_result",
    "detection_limit",
    "results_range",
    "is_out_of_range",
)


@upgradestep(product, version)
def index_analyses_by_sample_and_result(tool):
    """Index the analyses by fields of their sample and of their result

    Every analysis is loaded once and cataloged once, in the new indexes
    and the new metadata columns only. Filling each index on its own would
    load every analysis once per index.
    """
    catalog = api.get_tool(ANALYSIS_CATALOG)
    for index, index_type in NEW_ANALYSIS_INDEXES:
        add_catalog_index(catalog, index, "", index_type)
    for column in NEW_ANALYSIS_COLUMNS:
        add_catalog_column(catalog, column)

    indexes = [index for index, index_type in NEW_ANALYSIS_INDEXES]
    total = len(catalog)
    logger.info("Indexing %s analyses by sample and result ..." % total)
    for num, brain in enumerate(catalog.getAllBrains(), start=1):
        obj = get_loaded_object(brain, unrestricted=True)
        if obj is None:
            # a stale entry, or an object that cannot be loaded
            continue
        catalog.catalog_object(obj, brain.getPath(), idxs=indexes,
                               update_metadata=list(NEW_ANALYSIS_COLUMNS))
        # Keep the memory of a large catalog in bounds
        obj._p_deactivate()
        if num % 1000 == 0:
            logger.info("  ... indexed %s/%s analyses" % (num, total))
            transaction.savepoint(optimistic=True)
    logger.info("Indexing %s analyses by sample and result [DONE]" % total)


@upgradestep(product, version)
def remove_worksheet_template_columns(tool):
    """Drop the `getWorksheetTemplateUID` and `getWorksheetTemplateURL`
    metadata columns from `senaite_catalog_worksheet`

    None of them is used anymore: the worksheets listing displayed the title of
    the template with a link to it, resolved from the URL column, but the title
    is displayed as plain text now, same as the samples listing does with the
    title of the sample template.
    """
    catalog = api.get_tool(WORKSHEET_CATALOG, default=None)
    if catalog is None:
        return
    for column in ["getWorksheetTemplateUID", "getWorksheetTemplateURL"]:
        if del_column(catalog, column):
            logger.info("Dropped '%s' column from %s"
                        % (column, WORKSHEET_CATALOG))


@upgradestep(product, version)
def hide_legacy_viewlets(tool):
    """Hide the analytics, keywords, next/previous navigation and related
    items viewlets, which are not used in SENAITE, by reimporting the
    viewlets step.
    """
    portal = tool.aq_inner.aq_parent
    setup = portal.portal_setup
    logger.info("Hiding unused viewlets ...")
    setup.runImportStepFromProfile(profile, "viewlets")
    logger.info("Hiding unused viewlets [DONE]")


@upgradestep(product, version)
def remove_regulatory_inspector_role(tool):
    """Remove the obsolete 'RegulatoryInspector' role and group.

    The RegulatoryInspector role and the RegulatoryInspectors group are
    no longer used by SENAITE. This step removes them from existing
    installations:

    1. Drop the role from the portal_role_manager, which also clears
       every direct assignment of the role to a principal.
    2. Remove the RegulatoryInspectors group from portal_groups.
    3. Drop the role from the portal's known roles (`__ac_roles__`).

    Stale references left behind in workflow definitions or permission
    maps are inert once the role no longer exists.
    """
    role = "RegulatoryInspector"
    group_id = "RegulatoryInspectors"
    logger.info("Removing obsolete '%s' role ..." % role)

    # 1. drop the role + its assignments from the role manager
    acl = api.get_tool("acl_users")
    prm = getattr(acl, "portal_role_manager", None)
    if prm is not None and role in prm.listRoleIds():
        prm.removeRole(role)
        logger.info("Removed role '%s' from portal_role_manager" % role)

    # 2. remove the group
    portal_groups = api.get_tool("portal_groups")
    if portal_groups.getGroupById(group_id) is not None:
        portal_groups.removeGroup(group_id)
        logger.info("Removed group '%s'" % group_id)

    # 3. drop the role from the portal's known roles
    portal = api.get_portal()
    roles = list(portal.__ac_roles__)
    if role in roles:
        roles.remove(role)
        portal.__ac_roles__ = tuple(roles)
        logger.info("Removed role '%s' from portal roles" % role)


@upgradestep(product, version)
def reindex_organisation_title(tool):
    """Rebuild the `title` index in the setup and client catalogs with
    unicode keys.

    The organisation `title` indexer returned the raw `Name`, so a non-ASCII
    organisation name (Client, Supplier, Manufacturer, Laboratory) ended up as
    a byte-string key in the shared `title` FieldIndex. Any query on `title`
    then raised a UnicodeDecodeError when comparing the unicode query value
    against those keys. The indexer now normalizes to unicode; the index BTree
    must be cleared before reindexing (a plain per-object reindex would insert
    a unicode key next to the old byte-string keys and hit the same error), so
    `rebuild_index` clears and repopulates it with unicode keys only.
    """
    for catalog_id in [SETUP_CATALOG, CLIENT_CATALOG]:
        catalog = api.get_tool(catalog_id)
        logger.info("Rebuilding 'title' index on %s ..." % catalog_id)
        rebuild_index(catalog, "title")
    logger.info("Rebuilding 'title' index [DONE]")


@upgradestep(product, version)
def upgrade(tool):
    portal = tool.aq_inner.aq_parent
    ut = UpgradeUtils(portal)
    ver_from = ut.getInstalledVersion(product)

    if ut.isOlderVersion(product, version):
        logger.info("Skipping upgrade of {0}: {1} > {2}".format(
            product, ver_from, version))
        return True

    logger.info("Upgrading {0}: {1} -> {2}".format(product, ver_from, version))

    # -------- ADD YOUR STUFF BELOW --------

    # Before the steps that migrate content: they reindex what they
    # migrate and raise on an index with non-ascii byte strings
    index_text_as_unicode(tool)

    logger.info("{0} upgraded to version {1}".format(product, version))
    return True


def migrate_auditlog_to_dx(tool):
    """Move the AuditLog folder to the SENAITE setup as a Dexterity folder

    The AuditLog folder never holds content on its own: it only backs the
    audit log listing view. The audit snapshots live as annotations on the
    audited objects and are looked up through the auditlog catalog, not
    through this folder. It is therefore recreated rather than migrated:
    the legacy AT folder in `bika_setup` is removed and a fresh DX folder
    is created in the new SENAITE setup. The legacy AT `AuditLog` class is
    kept as a stub (`bika.lims.controlpanel.auditlog`) so the old folder
    still loads as a regular object and deletes cleanly here.

    Traversal to `setup/auditlog` returns this folder: BTreeFolder2 exposes
    its children via `__getattr__`, so the contained object is resolved
    before the per-object `auditlog` view. The per-object audit trail stays
    reachable through the explicit `@@auditlog` form.
    """
    logger.info("Convert AuditLog to Dexterity ...")

    # Flush *all* pending AT FTIs, not only the AuditLog one: the typeinfo
    # step below imports every type of the profile, and applying a DX FTI
    # over a type that is still Archetypes in the database fails with
    # `ValueError: undefined property 'add_permission'`
    remove_at_portal_types(tool, REMOVE_AT_TYPES)

    # re-import the DX FTIs
    import_typeinfo(tool, profile)

    # the legacy AT folder lived in `bika_setup`; the DX one now lives in
    # the new SENAITE setup
    bika_setup = api.get_setup()
    setup = api.get_senaite_setup()

    # remove the old AT folder and any half-created DX folder
    for container in [bika_setup, setup]:
        if "auditlog" in container.objectIds():
            auditlog = container._getOb("auditlog")
            uncatalog_object(auditlog)
            delete_object(auditlog)

    # create the new DX folder in the SENAITE setup. The type is only
    # allowed temporarily, so AuditLog does not show up in the setup's
    # "add" menu afterwards.
    with temporary_allow_type(setup, "AuditLog") as container:
        auditlog = api.create(
            container, "AuditLog", id="auditlog", title="Audit Log")
    auditlog.reindexObject()

    logger.info("Convert AuditLog to Dexterity [DONE]")


ORDERING_ORDER_KEY = "plone.folder.ordered.order"
ORDERING_POS_KEY = "plone.folder.ordered.pos"


def drop_ordering_annotations(portal_type, catalog, label):
    """Remove the legacy IOrdering annotations from every object of the
    given portal type.

    Types switched to `plone.folder.unordered.UnorderedOrdering` no
    longer maintain the default-ordering annotations:

      - `plone.folder.ordered.order` — a `PersistentList` of every
        child id, mutated on every `_setObject` via
        `DefaultOrdering.notifyAdded`. On a container with thousands
        of children this list grows to many tens of thousands of
        entries and, because `PersistentList` has no
        `_p_resolveConflict()`, every concurrent add collided on it
        and the conflict propagated all the way to the publisher's
        retry loop.

      - `plone.folder.ordered.pos` — companion `OIBTree` mapping
        child id -> position. No longer read by anything once the
        adapter is unordered.

    Removing both annotations after the adapter switch frees the
    storage they occupy and removes a stale hot-mutation bucket from
    the ZODB cache. The adapter override is what stops new writes
    from touching them; this step is hygiene.
    """
    brains = api.search({"portal_type": portal_type}, catalog)
    total = len(brains)
    logger.info(
        "Dropping IOrdering annotations from {} {}".format(total, label))

    cleaned = 0
    for num, brain in enumerate(brains, start=1):
        obj = api.get_object(brain)
        ann = IAnnotations(obj)
        had_order = ORDERING_ORDER_KEY in ann
        had_pos = ORDERING_POS_KEY in ann
        if not (had_order or had_pos):
            continue
        ann.pop(ORDERING_ORDER_KEY, None)
        ann.pop(ORDERING_POS_KEY, None)
        obj._p_changed = True
        cleaned += 1
        if num % 100 == 0:
            logger.info(
                "  ... processed {}/{} {} ({} cleaned)".format(
                    num, total, label, cleaned))
            transaction.savepoint()

    logger.info(
        "Dropped IOrdering annotations from {}/{} {}".format(
            cleaned, total, label))


def drop_client_ordering_annotations(tool):
    """Remove the legacy IOrdering annotations from every Client.

    See `drop_ordering_annotations` for the rationale. Clients were
    switched to `UnorderedOrdering` earlier in 2.7.0.
    """
    drop_ordering_annotations("Client", CLIENT_CATALOG, "clients")


def drop_instrument_ordering_annotations(tool):
    """Remove the legacy IOrdering annotations from every Instrument.

    Instruments hold one `AutoImportLog` per results import: both
    `senaite.core.astm.importer` and
    `senaite.core.exportimport.auto_import_results` create them
    inside the instrument. On a deployment with an active ASTM or
    auto-import feed the ordering annotation therefore grows without
    bound and is appended to on every single import.

    See `drop_ordering_annotations` for the rationale.
    """
    drop_ordering_annotations("Instrument", SETUP_CATALOG, "instruments")


@upgradestep(product, version)
def add_hazard_categories(tool):
    """Register the hazard categories field and metadata column.

    The new ``hazard_categories`` field on ``SampleType`` (DX)
    and the ``HazardCategories`` field on ``ReferenceDefinition``
    and ``ReferenceSample`` (AT) are picked up automatically by
    the schema machinery. Existing objects default to an empty
    list. The legacy ``Hazardous`` boolean is left untouched.
    Samples (``AnalysisRequest``) inherit their effective
    categories from the SampleType — no per-sample field.

    The vocabulary covers the 9 GHS pictograms plus 10 ISO 7010
    pictograms (biohazard, radioactive, non-ionising radiation,
    electricity, low temperature, hot content, magnetic field,
    hot surface, asphyxiating atmosphere, hot steam) for hazards
    that GHS does not address.

    Hazard pictograms are rendered in listings by reading the
    ``getHazardous`` and ``getHazardCategories`` metadata columns
    from the SampleType brain in the setup catalog (looked up by
    UID via the ``getSampleTypeUID`` FieldIndex on the sample
    catalog, already registered by the catalog setup step). This
    avoids touching every sample on each SampleType edit. The
    legacy ``getHazardous`` metadata column on the sample catalog
    is removed since the flag is now resolved exclusively via the
    SampleType brain.
    """
    logger.info("Adding hazard categories ...")
    sample_catalog = api.get_tool(SAMPLE_CATALOG)
    del_column(sample_catalog, "getHazardous")
    setup_catalog = api.get_tool(SETUP_CATALOG)
    add_column(setup_catalog, "getHazardCategories")
    add_column(setup_catalog, "getHazardous")
    sample_types = setup_catalog({"portal_type": "SampleType"})
    logger.info(
        "Refreshing metadata for %d SampleType(s) ...", len(sample_types))
    for brain in sample_types:
        obj = api.get_object(brain)
        # Metadata-only refresh: don't recompute every index.
        setup_catalog.catalog_object(
            obj, api.get_path(obj), idxs=[], update_metadata=1)
    logger.info("Adding hazard categories [DONE]")


@upgradestep(product, version)
def seed_detached_partition_backrefs(tool):
    """Seed annotation backrefs for already-detached partitions.

    The `DetachedFrom` field gained a `relationship` attribute so the
    UIDReferenceField now maintains backrefs on `setDetachedFrom`. Any
    detached partition created before this change has the forward UID
    pointer but no backref. Re-set the field to trigger backref
    maintenance on the link.
    """
    query = {
        "portal_type": "AnalysisRequest",
        "object_provides": IDetachedPartition.__identifier__,
    }
    brains = api.search(query, SAMPLE_CATALOG)
    total = len(brains)
    logger.info(
        "Seeding DetachedFrom backrefs for {} detached partitions".format(
            total))

    seeded = 0
    for num, brain in enumerate(brains, start=1):
        sample = get_loaded_object(brain)
        if sample is None:
            continue
        field = sample.getField("DetachedFrom")
        if field is None:
            continue
        target = field.get(sample)
        if target is None:
            continue
        # Re-setting via the field link API ensures the backref
        # annotation gets created on the target.
        field.link_reference(target, sample)
        seeded += 1
        if num % 100 == 0:
            logger.info("  ... seeded {}/{}".format(num, total))

    logger.info("Seeded DetachedFrom backrefs for {} samples".format(seeded))


@upgradestep(product, version)
def import_rolemap(tool):
    """Import rolemap step from profiles
    """
    portal = tool.aq_inner.aq_parent
    setup = portal.portal_setup

    setup.runImportStepFromProfile(profile, "rolemap")


@upgradestep(product, version)
def setup_reattach_transition(tool):
    """Register the new 'reattach' workflow transition.

    Re-imports the sample workflow so existing instances pick up
    the 'reattach' transition (guarded by the existing
    "Detach Sample Partition" permission) and the matching
    exit-transitions on the live sample states.
    """
    portal = tool.aq_inner.aq_parent
    setup = portal.portal_setup

    setup.runImportStepFromProfile(profile, "workflow")


@upgradestep(product, version)
def setup_duplicate_sample_transition(tool):
    """Register the new 'duplicate_sample' workflow transition.

    Re-imports the workflow (new transition guarded by the
    existing AddAnalysisRequest permission, plus exit-transitions
    on existing states). Duplicates use the regular
    AnalysisRequest ID format, so no ID-server template needs to
    be installed.
    """
    portal = tool.aq_inner.aq_parent
    setup = portal.portal_setup

    setup.runImportStepFromProfile(profile, "workflow")


@upgradestep(product, version)
def setup_dispose_transition(tool):
    """Register the new 'dispose' workflow transition and 'disposed' state.

    Re-imports the rolemap (new "Dispose Sample" permission, granted to
    LabManager and Manager) and the workflows so existing instances pick up
    the 'dispose' transition, the 'disposed' state and the matching
    exit-transitions on the live sample states, plus the generic 'locked'
    state and the 'lock'/'unlock' transitions of the analysis workflow. The
    transition stays unavailable until the 'Dispose workflow' is enabled in
    the setup.
    """
    portal = tool.aq_inner.aq_parent
    setup = portal.portal_setup

    setup.runImportStepFromProfile(profile, "rolemap")
    setup.runImportStepFromProfile(profile, "workflow")


@upgradestep(product, version)
def setup_dispatch_workflow(tool):
    """Set up the now-optional dispatch workflow for existing installations.

    Dispatch used to be always available. The workflow is now optional and
    disabled by default. Only if the installation already has dispatched
    samples we enable the workflow (to preserve the current behavior), mark
    those samples with the IDispatched marker interface (the dispatched
    viewlet and the analysis lock guard rely on it instead of the sample
    review_state) and lock their analyses, as a fresh dispatch would.
    """
    query = {
        "portal_type": "AnalysisRequest",
        "review_state": "dispatched",
    }
    brains = api.search(query, SAMPLE_CATALOG)
    total = len(brains)
    if not total:
        # No dispatched samples: leave the workflow disabled (opt-in)
        logger.info("No dispatched samples found, dispatch workflow stays "
                    "disabled")
        return

    # Enable the dispatch workflow to preserve the current behavior
    setup = api.get_senaite_setup()
    if setup:
        setup.setDispatchWorkflowEnabled(True)

    # Mark the dispatched samples and lock their analyses
    logger.info("Processing dispatched samples: {} to process".format(total))
    for num, brain in enumerate(brains):
        if num and num % 100 == 0:
            logger.info("Processing dispatched samples {}/{}"
                        .format(num, total))
        sample = get_loaded_object(brain)
        if sample is None:
            continue
        # Mark the sample first so the analysis lock guard allows the lock
        if not IDispatched.providedBy(sample):
            alsoProvides(sample, IDispatched)
        # Lock the analyses of the sample (as a fresh dispatch would)
        do_action_to_analyses(sample, "lock")
    logger.info("Processing dispatched samples [DONE]")


@upgradestep(product, version)
def remove_dashboard_registry_visibility(tool):
    """Remove legacy registry-based dashboard panel visibility

    The dashboard previously used a custom registry record
    'senaite.core.dashboard_panels_visibility' to store per-role
    visibility settings for each dashboard section. This was a
    hardcoded permission mapping that duplicated what Plone's
    standard role system already provides.

    The dashboard now uses a simple role check via DASHBOARD_ROLES
    instead of the registry. This step removes the stale registry
    record and re-imports the rolemap.
    """
    portal = tool.aq_inner.aq_parent
    setup = portal.portal_setup

    # Import rolemap
    setup.runImportStepFromProfile(profile, "rolemap")

    # Remove stale registry record
    from plone.registry.interfaces import IRegistry
    from zope.component import getUtility
    registry = getUtility(IRegistry)
    key = "senaite.core.dashboard_panels_visibility"
    if key in registry.records:
        del registry.records[key]
        logger.info("Removed registry record '%s'" % key)


@upgradestep(product, version)
def import_controlpanel(tool):
    """Import controlpanel step from profiles
    """
    portal = tool.aq_inner.aq_parent
    setup = portal.portal_setup
    setup.runImportStepFromProfile(profile, "controlpanel")


@upgradestep(product, version)
def import_registry(tool):
    """Import registry step from profiles
    """
    portal = tool.aq_inner.aq_parent
    setup = portal.portal_setup

    # XXX: The plone.app.registry step depends on the typeinfo step, which
    # causes this error if executed w/o AT portal type removal first:
    #
    # Traceback (innermost last):
    #   Module ZPublisher.WSGIPublisher, line 176, in transaction_pubevents
    #   Module ZPublisher.WSGIPublisher, line 385, in publish_module
    #   Module ZPublisher.WSGIPublisher, line 288, in publish
    #   Module ZPublisher.mapply, line 85, in mapply
    #   Module ZPublisher.WSGIPublisher, line 63, in call_object
    #   Module Products.GenericSetup.tool, line 1135, in manage_doUpgrades
    #   Module Products.GenericSetup.upgrade, line 185, in doStep
    #   Module senaite.core.upgrade, line 39, in wrap_func_args
    #   Module senaite.core.upgrade.v02_07_000, line 86, in import_registry
    #   Module Products.GenericSetup.tool, line 375, in runImportStepFromProfile
    #   Module Products.GenericSetup.tool, line 1323, in _doRunImportStep
    #    - __traceback_info__: typeinfo
    #   Module Products.CMFCore.exportimport.typeinfo, line 222, in importTypesTool
    #   Module Products.GenericSetup.utils, line 934, in importObjects
    #    - __traceback_info__: portal_types
    #   Module Products.GenericSetup.utils, line 930, in importObjects
    #    - __traceback_info__: types/Contact
    #   Module Products.GenericSetup.utils, line 530, in _importBody
    #   Module Products.CMFCore.exportimport.typeinfo, line 61, in _importNode
    #   Module Products.GenericSetup.utils, line 763, in _initProperties
    # ValueError: undefined property 'add_permission'
    remove_at_portal_types(tool, REMOVE_AT_TYPES)

    setup.runImportStepFromProfile(profile, "plone.app.registry")


@upgradestep(product, version)
def mark_invalidated_samples(tool):
    """Mark invalidated samples with IInvalidated interface
    """
    logger.info("Mark invalidated samples as IInvalidated ...")
    query = {"portal_type": "AnalysisRequest", "review_state": "invalid"}
    brains = api.search(query, SAMPLE_CATALOG)
    total = len(brains)
    for num, brain in enumerate(brains):
        if num and num % 100 == 0:
            logger.info("Flagging invalidated samples {0}/{1}"
                        .format(num, total))

        sample = get_loaded_object(brain)
        if sample is None or IInvalidated.providedBy(sample):
            continue

        alsoProvides(sample, IInvalidated)
        sample.reindexObject()
        sample._p_deactivate()

    logger.info("Mark invalidated samples as IInvalidated [DONE]")


@upgradestep(product, version)
def migrate_calculations_to_dx(tool):
    """Converts existing calculations to Dexterity
    """
    logger.info("Convert Calculations to Dexterity ...")

    # ensure old AT types are flushed first
    remove_at_portal_types(tool, REMOVE_AT_TYPES)

    # run required import steps
    import_typeinfo(tool, profile)
    tool.runImportStepFromProfile(profile, "workflow")

    # get the old container
    origin = api.get_setup().get("bika_calculations")
    if not origin:
        # old container is already gone
        return

    # get the destination container
    destination = get_setup_folder("calculations")

    # un-catalog the old container
    uncatalog_object(origin)

    # copy items from old -> new container
    objects = origin.objectValues()
    for num, src in enumerate(objects, start=1):
        migrate_calculation_to_dx(src, destination)
        if num % 100 == 0:
            transaction.savepoint()

    # copy snapshots for the container
    copy_snapshots(origin, destination)

    # remove old AT folder
    if len(origin) == 0:
        delete_object(origin)
    else:
        logger.warn("Cannot remove {}. Is not empty".format(origin))

    remove_calculations_from_repositorytool()
    link_calculation_backrefs()
    strip_calc_interims_from_services(tool)
    logger.info("Convert Calculations to Dexterity [DONE]")


def _delete_orphaned_reference(rc, ref):
    """Remove a Reference object whose source no longer exists.

    AT's _deleteReference returns early when getSourceObject() is None,
    leaving both the ZCatalog index entry and the Reference object itself
    in the ZODB. This function handles both:

    1. Uncatalogs the brain from rc._catalog so future getBackReferences
       calls do not find this entry.
    2. Deletes the Reference object from its annotation parent container
       to avoid leaving orphaned ZODB data.

    :param rc: The reference_catalog tool
    :param ref: The orphaned AT Reference object
    """
    try:
        path = "/".join(ref.getPhysicalPath())
        rc._catalog.uncatalog_object(path)
    except (AttributeError, KeyError, TypeError):
        pass
    try:
        parent = ref.aq_parent
        if parent is not None:
            parent._delObject(ref.id)
    except (AttributeError, KeyError, TypeError):
        pass


def migrate_calculation_to_dx(src, destination=None):
    """Migrate an AT profile to DX in the destination folder

    :param src: The source AT object
    :param destination: The destination folder. If `None`, the parent folder of
                        the source object is taken
    """
    # migrate the contents from the old AT container to the new one
    portal_type = "Calculation"

    if api.get_portal_type(src) != portal_type:
        logger.error("Not a '{}' object: {}".format(portal_type, src))
        return

    # Create the object if it does not exist yet
    src_id = src.getId()
    target_id = src_id

    # check if we migrate within the same folder
    if destination is None:
        # use a temporary ID for the migrated content
        target_id = tmpID()
        # set the destination to the source parent
        destination = api.get_parent(src)

    target = destination.get(target_id)
    if not target:
        # Don' use the api to skip the auto-id generation
        target = createContent(portal_type, id=target_id)
        destination._setObject(target_id, target)
        target = destination._getOb(target_id)

    # Manually set the fields
    # NOTE: always convert string values to unicode for dexterity fields!
    target.title = api.safe_unicode(src.Title() or "")
    target.description = api.safe_unicode(src.Description() or "")
    target.setPythonImports(src.getPythonImports() or [])
    target.setFormula(src.getFormula())
    target.setTestParameters(src.getTestParameters() or [])
    target.setTestResult(src.getTestResult() or "")
    target.setDependentServices(src.getDependentServices() or [])

    target_interims = []
    for src_interim in src.getInterimFields():
        interim = src_interim.copy()
        # ensure interim fields are unicode
        interim["unit"] = src_interim.get("unit") or ""
        interim["result_type"] = src_interim.get("result_type") or "numeric"
        interim["choices"] = src_interim.get("choices") or ""
        # AT uses 'wide'; DX IInterimField uses 'apply_wide'
        wide = interim.pop("wide", False)
        interim["apply_wide"] = bool(interim.pop("apply_wide", wide))
        # AT boolean subfields submitted via :records:ignore_empty are absent
        # when unchecked; normalise to explicit Python booleans so the DX
        # form renders them correctly.
        for key in ("allow_empty", "report", "hidden"):
            interim[key] = bool(src_interim.get(key, False))
        target_interims.append(interim)
    target.setInterimFields(target_interims)

    # Migrate the contents from AT to DX
    migrator = getMultiAdapter(
        (src, target), interface=IContentMigrator)

    # copy all (raw) attributes from the source object to the target
    migrator.copy_attributes(src, target)

    # copy the UID
    migrator.copy_uid(src, target)

    # NOTE: We need to create the correct snapshot versions based on the stored
    # versions of the repository tool
    # migrator.copy_snapshots(src, target)
    pr = api.get_tool("portal_repository")
    for record in pr.getHistory(src, oldestFirst=True):
        # get the calculation object
        obj = record.object
        # create a snapshot for this object
        snapshot = snap_api.take_snapshot(obj, store=False)
        snapshot["__metadata__"].update({
            "actor": obj.Creator() or "migrator",
            "modified": obj.modified().ISO(),
            "snapshot_created": obj.created().ISO(),
            "comments": "Migrated snapshot from AT version {0}".format(
                record.version_id),
        })
        # store the snapshot on the target object
        storage = snap_api.get_storage(target)
        # append the JSON snapshot to the storage
        storage.append(json.dumps(snapshot))

    # provide the IAuditable interface to the target object
    alsoProvides(target, IAuditable)

    # disable the IVersioned interface on the source object
    if IVersioned.providedBy(src):
        noLongerProvides(src, IVersioned)

    # copy creators
    migrator.copy_creators(src, target)

    # copy workflow history
    migrator.copy_workflow_history(src, target)

    # copy marker interfaces
    migrator.copy_marker_interfaces(src, target)

    # copy dates
    migrator.copy_dates(src, target)

    # uncatalog the source object
    migrator.uncatalog_object(src)

    # delete the old object
    migrator.delete_object(src)

    # change the ID *after* the original object was removed
    migrator.copy_id(src, target)

    # Stamp the snapshotted calculation data onto every Analysis that
    # referenced this Calculation via the old AT reference_catalog entry.
    # We set each field directly to avoid triggering the new setCalculation
    # side-effects (interim merging) on already-initialized analyses and to
    # avoid any dependency on the old Calculation AT field still existing.
    rc = api.get_tool("reference_catalog")
    refs = rc.getBackReferences(src, relationship="AnalysisCalculation")
    calc_uid = api.get_uid(target)
    calc_formula = target.getMinifiedFormula()
    calc_imports = json.dumps(target.getPythonImports() or [])
    calc_version = api.get_version(target) or 0
    stale_refs = 0
    for ref in refs:
        analysis = ref.getSourceObject()
        if not analysis:
            # Source Analysis no longer exists (deleted without proper
            # reference cleanup). AT's _deleteReference bails out when
            # sobj is None, so uncatalog the brain directly to prevent
            # this stale entry from appearing in future catalog queries.
            stale_refs += 1
            logger.debug(
                "Stale AnalysisCalculation ref skipped: {}".format(ref))
            _delete_orphaned_reference(rc, ref)
            continue
        analysis.getField("CalculationUID").set(analysis, calc_uid)
        analysis.getField("CalculationFormula").set(analysis, calc_formula)
        analysis.getField("CalculationImports").set(analysis, calc_imports)
        analysis.getField("CalculationVersion").set(analysis, calc_version)
        analysis.deleteReferences(relationship="AnalysisCalculation")
    if stale_refs:
        logger.warn(
            "Removed {} stale AnalysisCalculation ref(s) for: {}".format(
                stale_refs, api.get_path(src)))

    logger.info("Migrated Calculation from %s -> %s" % (src, target))


def strip_calc_interims_from_services(tool):
    """Remove from each AnalysisService the interim fields that are already
    defined by its assigned calculation.

    After the AT->DX Calculation migration the system uses a clean separation:
    calculation interims and service interims are stored independently.
    When a sample analysis is created, calc interims come first and
    service-only interims are appended. Services must therefore not carry
    duplicates of the calc interims.
    """
    logger.info("Strip calculation interims from analysis services ...")
    brains = api.search(
        {"portal_type": "AnalysisService"}, SETUP_CATALOG)
    total = len(brains)
    for num, brain in enumerate(brains):
        if num and num % 100 == 0:
            logger.info(
                "Processing services {}/{}".format(num, total))
            transaction.savepoint()
        service = api.get_object(brain)
        _strip_calc_interims(service)
        service._p_deactivate()
    logger.info(
        "Strip calculation interims from analysis services [DONE]")


def _strip_calc_interims(service):
    """Remove calc-sourced interims from a single service in-place."""
    calc = service.getCalculation()
    if not calc:
        return
    calc_keywords = {
        i.get("keyword") for i in calc.getInterimFields()
    }
    service_interims = service.getInterimFields()
    filtered = [
        i for i in service_interims
        if i.get("keyword") not in calc_keywords
    ]
    if len(filtered) == len(service_interims):
        return
    calc_interims = {i.get("keyword"): i for i in calc.getInterimFields()}
    for interim in service_interims:
        calc_interim = calc_interims.get(interim.get("keyword"))
        if calc_interim:
            log_interim_differences(service, interim, calc_interim)
    service.setInterimFields(filtered)
    logger.info(
        "Stripped {0} calc interim(s) from service '{1}'".format(
            len(service_interims) - len(filtered),
            api.get_title(service)))


def log_interim_differences(service, interim, calc_interim):
    """Log the keys in which the interim of the service differs from the
    interim of the calculation
    """
    keys = get_interim_differences(interim, calc_interim)
    if not keys:
        return
    logger.warning(
        "Removed interim '{0}' of service '{1}' that differs from the "
        "interim of its calculation in: {2}".format(
            interim.get("keyword"), api.get_path(service), ", ".join(keys)))


def get_interim_differences(interim, other):
    """Returns the sorted keys whose values differ between both interims
    """
    keys = set(interim.keys()) | set(other.keys())
    return sorted(key for key in keys
                  if (interim.get(key) or "") != (other.get(key) or ""))


def remove_calculations_from_repositorytool():
    """Remove Calculation from Repository Tool
    """
    logger.info("Remove auto versioning for Calculations ...")
    portal_type = "Calculation"

    rt = api.get_tool("portal_repository")
    mapping = rt._version_policy_mapping
    mapping.pop(portal_type, None)
    rt._version_policy_mapping = mapping
    versionable_types = rt.getVersionableContentTypes()
    if portal_type in versionable_types:
        versionable_types.remove(portal_type)
        rt.setVersionableContentTypes(versionable_types)

    logger.info("Remove auto versioning for Calculation... [DONE]")


def upgrade_catalog_modified_index(tool):
    """Update modified index in catalog
    """
    logger.info("Upgrade catalog modified index ...")
    portal = api.get_portal()

    # Get all catalogs that implement ISenaiteCatalogObject
    objects = portal.objectValues()
    cats = [cat for cat in objects if ISenaiteCatalogObject.providedBy(cat)]

    # Add the `modified` index and metadata
    for cat in cats:
        add_catalog_index(cat, "modified", "", "DateIndex")
        add_catalog_column(cat, "modified")

    logger.info("Upgrade catalog modified index [DONE]")
    logger.warn(
        "You may need to manually reindex the 'modified' index in existing "
        "catalogs as required."
    )


def update_analysis_catalog_indexes(tool):
    """Update analysis catalog indexes
    """
    logger.info("Update analysis catalog indexes ...")
    to_reindex = []
    catalog = api.get_tool(ANALYSIS_CATALOG)
    for record in ANALYSIS_INDEXES:
        if add_catalog_index(catalog, *record):
            to_reindex.append(record[0])

    for index_id in to_reindex:
        logger.info("Reindexing index '%s'" % index_id)
        catalog.reindexIndex(index_id, api.get_request())

    logger.info("Update analysis catalog indexes [DONE]")


def get_destination_folder(folder_id):
    """Returns the folder with the given name
    """
    portal = api.get_portal()
    folder = portal.get(folder_id)
    if not folder:
        logger.info(
            "Folder '{}' not found and will be create.".format(folder_id))
        if folder_id not in PORTAL_FOLDER_ITEMS:
            raise Exception(
                "Not found data for create folder by: {}".format(folder_id))

        items = [PORTAL_FOLDER_ITEMS[folder_id]]
        add_dexterity_items(portal, items)
        folder = portal.get(folder_id)
    return folder


def move_children(src, target):
    """Move the contents of the source object into the target object

    Cut and paste checks the permission to delete objects in the source,
    which the workflows of some containers grant to nobody (e.g. the client
    contacts acquire it from the clients folder). A migration has to move
    the contents whatever the permissions, as the worksheets and methods
    migrations do.
    """
    for child in src.objectValues():
        api.move_object(child, target, check_constraints=False)


@upgradestep(product, version)
def migrate_analysisspecs_to_dx(tool):
    """Converts existing Analysis Specifications to Dexterity
    """
    logger.info("Convert Analysis Specifications to Dexterity ...")

    # ensure old AT types are flushed first
    remove_at_portal_types(tool, REMOVE_AT_TYPES)

    # run required import steps
    tool.runImportStepFromProfile(profile, "typeinfo")
    tool.runImportStepFromProfile(profile, "workflow")

    query = {"portal_type": "AnalysisSpec"}
    brains = api.search(query, SETUP_CATALOG)
    total = len(brains)
    logger.info("Found {} AnalysisSpec objects to migrate".format(total))

    for num, brain in enumerate(brains, start=1):
        analysisspec = api.get_object(brain)
        if num % 100 == 0:
            logger.info("Progress: {}/{} specs migrated".format(num, total))
            transaction.savepoint()
        if not api.is_at_content(analysisspec):
            logger.info("[{}/{}] Already migrated: {}".format(
                num, total, api.get_path(analysisspec)))
            continue

        migrate_analysisspec_to_dx(analysisspec)

    logger.info("Convert Analysis Specifications to Dexterity [DONE]")


def migrate_analysisspec_to_dx(src, destination=None):
    """Migrate an AT AnalysisSpec to DX in the destination folder

    :param src: The source AT object
    :param destination: The destination folder. If `None`, the parent folder of
                        the source object is taken
    """
    portal_type = "AnalysisSpec"

    if api.get_portal_type(src) != portal_type:
        logger.error("Not a '{}' object: {}".format(portal_type, src))
        return

    # check if we migrate within the same folder
    if destination is None:
        target_id = tmpID()
        destination = api.get_parent(src)
    else:
        target_id = src.getId()

    target = destination.get(target_id)
    if not target:
        # Don't use api.create to skip auto-id generation
        target = createContent(portal_type, id=target_id)
        destination._setObject(target_id, target)
        target = destination._getOb(target_id)

    # Manually set the fields
    # NOTE: always convert string values to unicode for dexterity fields!
    target.title = api.safe_unicode(src.Title() or "")
    target.description = api.safe_unicode(src.Description() or "")
    target.setSampleType(src.getSampleType())

    # dynamic_analysis_spec: AT stores a UID via getRawDynamicAnalysisSpec()
    raw_dyn = src.getRawDynamicAnalysisSpec() \
        if hasattr(src, "getRawDynamicAnalysisSpec") else None
    if raw_dyn:
        target.dynamic_analysis_spec = \
            raw_dyn if isinstance(raw_dyn, list) else [raw_dyn]

    # results_range: AT stores list of dicts keyed by uid/keyword
    results_range = []
    for record in (src.getResultsRange() or []):
        uid = record.get("uid", "")
        # AT legacy records may use keyword instead of uid — resolve it
        if not uid:
            keyword = record.get("keyword", "")
            brains = api.search(
                {"portal_type": "AnalysisService", "getKeyword": keyword},
                SETUP_CATALOG)
            uid = brains[0].UID if brains else ""
        if not uid:
            continue
        results_range.append({
            "uid": uid,
            "min": record.get("min", ""),
            "max": record.get("max", ""),
            "warn_min": record.get("warn_min", ""),
            "warn_max": record.get("warn_max", ""),
            "min_operator": record.get("min_operator", "geq"),
            "max_operator": record.get("max_operator", "leq"),
            "hidemin": record.get("hidemin", ""),
            "hidemax": record.get("hidemax", ""),
            "rangecomment": record.get("rangecomment", ""),
        })
    target.results_range = results_range

    # Migrate the contents from AT to DX
    migrator = getMultiAdapter((src, target), interface=IContentMigrator)

    # copy all (raw) attributes from the source object to the target
    migrator.copy_attributes(src, target)

    # copy the UID
    migrator.copy_uid(src, target)

    # copy auditlog
    migrator.copy_snapshots(src, target)

    # copy creators
    migrator.copy_creators(src, target)

    # copy workflow history
    migrator.copy_workflow_history(src, target)

    # copy marker interfaces
    migrator.copy_marker_interfaces(src, target)

    # copy dates
    migrator.copy_dates(src, target)

    # uncatalog the source object
    migrator.uncatalog_object(src)

    # delete the old object
    migrator.delete_object(src)

    # change the ID *after* the original object was removed
    migrator.copy_id(src, target)

    logger.info("Migrated AnalysisSpec from %s -> %s" % (src, target))


@upgradestep(product, version)
def migrate_contacts_to_dx(tool):
    """Migrate Contact objects from Archetypes to Dexterity
    """
    logger.info("Migrating Contacts to Dexterity ...")

    # Ensure old AT types are flushed first
    remove_at_portal_types(tool, REMOVE_AT_TYPES)

    # run required import steps
    import_typeinfo(tool, profile)

    # Find all Contact objects (excluding LabContact and SupplierContact)
    query = {
        "portal_type": "Contact",
    }
    brains = api.search(query, CONTACT_CATALOG)
    total = len(brains)
    logger.info("Found {} Contact objects to migrate".format(total))

    for num, brain in enumerate(brains, start=1):
        # Get the object
        contact = api.get_object(brain)

        if num % 100 == 0:
            logger.info("Progress: {}/{} contacts migrated".format(num, total))
            transaction.savepoint()

        # Skip if already migrated to Dexterity
        if not api.is_at_content(contact):
            logger.info("[{}/{}] Already migrated: {}".format(
                num, total, api.get_path(contact)))
            continue

        migrate_contact_to_dx(contact)

    logger.info("Migrating Contacts to Dexterity [DONE]")


def migrate_person_fields(src, target):
    """Copy the fields every Person-based type has from AT to DX

    Shared by the migrators of the types that derive from `Person`, so the
    list of fields does not have to be kept in sync in several places.

    :param src: the source AT object
    :param target: the target DX object
    """
    # NOTE: always convert string values to unicode for dexterity fields!
    target.title = u""  # calculated
    target.description = u""  # not used
    target.salutation = api.safe_unicode(src.getSalutation() or "")
    target.firstname = api.safe_unicode(src.getFirstname() or "")
    target.middleinitial = api.safe_unicode(src.getMiddleinitial() or "")
    target.middlename = api.safe_unicode(src.getMiddlename() or "")
    target.surname = api.safe_unicode(src.getSurname() or "")
    target.username = api.safe_unicode(src.getUsername() or "")
    target.email_address = api.safe_unicode(src.getEmailAddress() or "")
    target.business_phone = api.safe_unicode(src.getBusinessPhone() or "")
    target.business_fax = api.safe_unicode(src.getBusinessFax() or "")
    target.home_phone = api.safe_unicode(src.getHomePhone() or "")
    target.mobile_phone = api.safe_unicode(src.getMobilePhone() or "")
    target.job_title = api.safe_unicode(src.getJobTitle() or "")
    target.department = api.safe_unicode(src.getDepartment() or "")

    # NOTE: Addresses behave differently in AT and DX
    physical_address = src.getPhysicalAddress() or {}
    if physical_address:
        address = to_dx_address(physical_address, PHYSICAL_ADDRESS)
        target.setPhysicalAddress(address)

    postal_address = src.getPostalAddress() or {}
    if postal_address:
        address = to_dx_address(postal_address, POSTAL_ADDRESS)
        target.setPostalAddress(address)


def migrate_contact_to_dx(src, destination=None):
    """Migrate an AT contact to DX in the destination folder

    :param src: The source AT object
    :param destination: The destination folder. If `None`, the parent folder of
                        the source object is taken
    """
    # migrate the contents from the old AT container to the new one
    portal_type = "Contact"

    if api.get_portal_type(src) != portal_type:
        logger.error("Not a '{}' object: {}".format(portal_type, src))
        return

    # Create the object if it does not exist yet
    src_id = src.getId()
    target_id = src_id

    # check if we migrate within the same folder
    if destination is None:
        # use a temporary ID for the migrated content
        target_id = tmpID()
        # set the destination to the source parent
        destination = api.get_parent(src)

    target = destination.get(target_id)
    if not target:
        # Don't use the api to skip the auto-id generation
        target = createContent(portal_type, id=target_id)
        destination._setObject(target_id, target)
        target = destination._getOb(target_id)

    # Manually set the fields
    migrate_person_fields(src, target)
    target.cc_contact = src.getRawCCContact() or []

    # Migrate the contents from AT to DX
    migrator = getMultiAdapter(
        (src, target), interface=IContentMigrator)

    # copy all (raw) attributes from the source object to the target
    migrator.copy_attributes(src, target)

    # copy the UID
    migrator.copy_uid(src, target)

    # copy auditlog
    migrator.copy_snapshots(src, target)

    # copy creators
    migrator.copy_creators(src, target)

    # copy workflow history
    migrator.copy_workflow_history(src, target)

    # copy marker interfaces
    migrator.copy_marker_interfaces(src, target)

    # copy dates
    migrator.copy_dates(src, target)

    # move eventual contents from source to target
    if api.is_folderish(src):
        move_children(src, target)

    # uncatalog the source object
    migrator.uncatalog_object(src)

    # delete the old object
    migrator.delete_object(src)

    # change the ID *after* the original object was removed
    migrator.copy_id(src, target)

    # Ensure user is correctly linked to the contact
    if target.getUsername():
        target.setUser(target.getUsername())

    logger.info("Migrated Contact from %s -> %s" % (src, target))


@upgradestep(product, version)
def migrate_suppliercontacts_to_dx(tool):
    """Migrate SupplierContact objects from Archetypes to Dexterity
    """
    logger.info("Migrating Supplier Contacts to Dexterity ...")

    # Ensure old AT types are flushed first
    remove_at_portal_types(tool, REMOVE_AT_TYPES)

    # run required import steps
    import_typeinfo(tool, profile)

    # whoever runs the upgrade, every supplier contact is migrated
    query = {"portal_type": "SupplierContact"}
    catalog = api.get_tool(CONTACT_CATALOG)
    brains = catalog.unrestrictedSearchResults(query)
    total = len(brains)
    logger.info("Found {} Supplier Contacts to migrate".format(total))

    for num, brain in enumerate(brains, start=1):
        contact = brain._unrestrictedGetObject()

        if num % 100 == 0:
            logger.info("Progress: {}/{} supplier contacts migrated".format(
                num, total))
            transaction.savepoint()

        # Skip if already migrated to Dexterity
        if not api.is_at_content(contact):
            logger.info("[{}/{}] Already migrated: {}".format(
                num, total, api.get_path(contact)))
            continue

        migrate_suppliercontact_to_dx(contact)

    logger.info("Migrating Supplier Contacts to Dexterity [DONE]")


def migrate_suppliercontact_to_dx(src):
    """Migrate an AT supplier contact to DX, in its own container

    Supplier contacts live inside their Supplier, that is Dexterity already,
    so there is no container to move here.

    :param src: The source AT object
    """
    portal_type = "SupplierContact"

    if api.get_portal_type(src) != portal_type:
        logger.error("Not a '{}' object: {}".format(portal_type, src))
        return

    # use a temporary ID, the original one is copied over at the end
    target_id = tmpID()
    destination = api.get_parent(src)

    target = destination.get(target_id)
    if not target:
        # Don't use the api to skip the auto-id generation
        target = createContent(portal_type, id=target_id)
        destination._setObject(target_id, target)
        target = destination._getOb(target_id)

    # `SupplierContact` adds no fields of its own to `Person`
    migrate_person_fields(src, target)

    # Migrate the contents from AT to DX
    migrator = getMultiAdapter((src, target), interface=IContentMigrator)

    # copy all (raw) attributes from the source object to the target
    migrator.copy_attributes(src, target)

    # copy the UID, so the references to this contact keep resolving
    migrator.copy_uid(src, target)

    # copy auditlog
    migrator.copy_snapshots(src, target)

    # copy creators
    migrator.copy_creators(src, target)

    # copy workflow history
    migrator.copy_workflow_history(src, target)

    # copy marker interfaces
    migrator.copy_marker_interfaces(src, target)

    # copy dates
    migrator.copy_dates(src, target)

    # uncatalog the source object
    migrator.uncatalog_object(src)

    # delete the old object
    migrator.delete_object(src)

    # change the ID *after* the original object was removed
    migrator.copy_id(src, target)

    target.reindexObject()

    logger.info("Migrated SupplierContact from %s -> %s" % (src, target))


@upgradestep(product, version)
def migrate_multifiles_to_dx(tool):
    """Migrate Multifile objects from Archetypes to Dexterity
    """
    logger.info("Migrating Multifiles to Dexterity ...")

    # Ensure old AT types are flushed first
    remove_at_portal_types(tool, REMOVE_AT_TYPES)

    # run required import steps
    import_typeinfo(tool, profile)

    # Find all Multifile objects
    query = {
        "portal_type": "Multifile",
    }
    brains = api.search(query, SETUP_CATALOG)
    total = len(brains)
    logger.info("Found {} Multifile objects to migrate".format(total))

    for num, brain in enumerate(brains, start=1):
        # Get the object
        multifile = api.get_object(brain)

        if num % 100 == 0:
            logger.info("Progress: {}/{} multifiles migrated".format(num, total))
            transaction.savepoint()

        # Skip if already migrated to Dexterity
        if not api.is_at_content(multifile):
            logger.info("[{}/{}] Already migrated: {}".format(
                num, total, api.get_path(multifile)))
            continue

        migrate_multifile_to_dx(multifile)

    logger.info("Migrating Multifiles to Dexterity [DONE]")


def migrate_multifile_to_dx(src, destination=None):
    """Migrate an AT multifile to DX in the destination folder

    :param src: The source AT object
    :param destination: The destination folder. If `None`, the parent folder of
                        the source object is taken
    """
    # migrate the contents from the old AT container to the new one
    portal_type = "Multifile"

    if api.get_portal_type(src) != portal_type:
        logger.error("Not a '{}' object: {}".format(portal_type, src))
        return

    # Create the object if it does not exist yet
    src_id = src.getId()
    target_id = src_id

    # check if we migrate within the same folder
    if destination is None:
        # use a temporary ID for the migrated content
        target_id = tmpID()
        # set the destination to the source parent
        destination = api.get_parent(src)

    target = destination.get(target_id)
    if not target:
        # Don't use the api to skip the auto-id generation
        target = createContent(portal_type, id=target_id)
        destination._setObject(target_id, target)
        target = destination._getOb(target_id)

    # Manually set the fields
    # NOTE: always convert string values to unicode for dexterity fields!
    target.title = u""  # calculated from document_id
    target.description = u""  # not used
    target.document_id = u(src.getDocumentID())
    target.document_version = u(src.getDocumentVersion())
    target.document_location = u(src.getDocumentLocation())
    target.document_type = u(src.getDocumentType())

    # Handle file field - convert AT BlobWrapper to DX NamedBlobFile
    file_field = src.getField("File")
    if file_field:
        file_data = file_field.get(src)
        if file_data:
            # Convert BlobWrapper to NamedBlobFile
            if isinstance(file_data, BlobWrapper):
                filename = file_data.getFilename()
                content_type = file_data.getContentType()
                data = file_data.data
                target.file = NamedBlobFile(
                    data=data,
                    filename=u(filename),
                    contentType=content_type
                )
            else:
                # Fallback for other types
                target.file = file_data

    # Migrate the contents from AT to DX
    migrator = getMultiAdapter(
        (src, target), interface=IContentMigrator)

    # copy all (raw) attributes from the source object to the target
    migrator.copy_attributes(src, target)

    # copy the UID
    migrator.copy_uid(src, target)

    # copy auditlog
    migrator.copy_snapshots(src, target)

    # copy creators
    migrator.copy_creators(src, target)

    # copy workflow history
    migrator.copy_workflow_history(src, target)

    # copy marker interfaces
    migrator.copy_marker_interfaces(src, target)

    # copy dates
    migrator.copy_dates(src, target)

    # move eventual contents from source to target
    if api.is_folderish(src):
        move_children(src, target)

    # uncatalog the source object
    migrator.uncatalog_object(src)

    # delete the old object
    migrator.delete_object(src)

    # change the ID *after* the original object was removed
    migrator.copy_id(src, target)

    logger.info("Migrated Multifile from %s -> %s" % (src, target))


def migrate_laboratory_to_dx(tool):
    """Migrates Laboratory to DX
    """
    logger.info("Convert Laboratory to Dexterity ...")

    remove_at_portal_types(tool, REMOVE_AT_TYPES)

    # run required import steps
    import_typeinfo(tool, profile)

    portal_type = "Laboratory"
    query = {
        "portal_type": portal_type,
    }
    brains = api.search(query, SETUP_CATALOG)

    if not brains:
        logger.warning("No Laboratory object found, skipping migration")
        return

    src = api.get_object(brains[0])

    # Check if already migrated
    if not api.is_at_content(src):
        logger.info(
            "Laboratory already migrated: {}".format(api.get_path(src)))
        return

    destination = api.get_senaite_setup()
    migrate_at_laboratory_to_dx(src, destination)

    logger.info("Convert Laboratory to Dexterity [DONE]")


def migrate_at_laboratory_to_dx(src, destination):
    """Create a DX Laboratory in `destination` from the AT `src`, copy all
    data over, remove the AT source and adopt its id. Returns the new DX
    Laboratory object.
    """
    portal_type = "Laboratory"
    src_id = api.get_id(src)
    target_id = tmpID()

    target = destination.get(src_id)
    if not target:
        # Don't use the api to skip the auto-id generation
        target = createContent(portal_type, id=target_id)
        destination._setObject(target_id, target)
        target = destination._getOb(target_id)

    # Manually set the fields
    # NOTE: always convert string values to unicode for dexterity fields!
    target.title = u(src.getName() or "")
    target.description = u(src.Description() or "")

    # Laboratory-specific fields
    target.lab_url = u(src.getLabURL() or "")
    target.supervisor = src.getRawSupervisor() or ""
    target.confidence = src.getConfidence() or None
    target.laboratory_accredited = bool(src.getLaboratoryAccredited())
    target.accreditation_body = u(src.getAccreditationBody() or "")
    target.accreditation_body_url = u(src.getAccreditationBodyURL() or "")
    target.accreditation = u(src.getAccreditation() or "")
    target.accreditation_reference = u(src.getAccreditationReference() or "")
    target.accreditation_body_logo = blob_to_named_file(
        src.getAccreditationBodyLogo(), default_filename=u"logo.png")
    target.accreditation_page_header = u(src.getAccreditationPageHeader() or "")

    # Organization fields (inherited from Organisation)
    target.tax_number = u(src.getTaxNumber() or "")
    target.phone = u(src.getPhone() or "")
    target.fax = u(src.getFax() or "")
    target.email = u(src.getEmailAddress() or "")
    target.account_type = u(src.getAccountType() or "")
    target.account_name = u(src.getAccountName() or "")
    target.account_number = u(src.getAccountNumber() or "")
    target.bank_name = u(src.getBankName() or "")
    target.bank_branch = u(src.getBankBranch() or "")

    # Copy addresses using the to_dx_address helper
    postal_address = src.getPostalAddress() or {}
    if postal_address:
        target.setPostalAddress(
            to_dx_address(postal_address, POSTAL_ADDRESS)
        )

    physical_address = src.getPhysicalAddress() or {}
    if physical_address:
        target.setPhysicalAddress(
            to_dx_address(physical_address, PHYSICAL_ADDRESS)
        )

    billing_address = src.getBillingAddress() or {}
    if billing_address:
        target.setBillingAddress(
            to_dx_address(billing_address, BILLING_ADDRESS)
        )

    # Migrate the contents from AT to DX
    migrator = getMultiAdapter(
        (src, target), interface=IContentMigrator)

    # copy all (raw) attributes from the source object to the target
    migrator.copy_attributes(src, target)

    # copy the UID
    migrator.copy_uid(src, target)

    # copy auditlog
    migrator.copy_snapshots(src, target)

    # copy creators
    migrator.copy_creators(src, target)

    # copy workflow history
    migrator.copy_workflow_history(src, target)

    # copy marker interfaces
    migrator.copy_marker_interfaces(src, target)

    # copy dates
    migrator.copy_dates(src, target)

    # uncatalog the source object
    migrator.uncatalog_object(src)

    # delete the old object
    migrator.delete_object(src)

    # Ensure Laboratory is allowed in its container before rename
    permanently_allow_type_for(api.get_portal_type(destination), portal_type)

    # change the ID *after* the original object was removed
    migrator.copy_id(src, target)

    target.reindexObject()

    logger.info("Migrated Laboratory from %s -> %s" % (src, target))
    return target


def get_laboratory_objects(containers):
    """Return all Laboratory objects contained in the given containers
    """
    laboratories = []
    for container in containers:
        if container is None:
            continue
        for object_id in list(container.objectIds()):
            obj = container._getOb(object_id, None)
            if obj is None:
                continue
            if api.get_portal_type(obj) == "Laboratory":
                laboratories.append(obj)
    return laboratories


def pick_primary_laboratory(setup, bika_setup):
    """Pick the Laboratory that holds the live data

    The former `SenaiteSetup.laboratory` property returned
    `bika_setup.laboratory`, so any data entered through the UI lives
    there. Fall back to the setup folder otherwise.
    """
    candidates = []
    if bika_setup is not None and "laboratory" in bika_setup.objectIds():
        candidates.append(bika_setup._getOb("laboratory"))
    if "laboratory" in setup.objectIds():
        candidates.append(setup._getOb("laboratory"))
    if "laboratory-1" in setup.objectIds():
        candidates.append(setup._getOb("laboratory-1"))
    # any other Laboratory as last resort
    candidates.extend(get_laboratory_objects([setup, bika_setup]))
    return candidates[0] if candidates else None


def consolidate_laboratory(tool):
    """Consolidate duplicate Laboratory objects into a single
    `setup/laboratory`

    The Laboratory was only half-moved into the DX `setup` folder: the
    bika.lims structure profile still created `bika_setup/laboratory`
    and `add_dexterity_setup_items` produced an empty `setup/laboratory-1`
    (the `laboratory` id was blocked by the former
    `SenaiteSetup.laboratory` property). This keeps the single
    data-bearing Laboratory, migrates it to DX inside `setup` if needed,
    removes the duplicates and ensures the canonical id `laboratory`.
    """
    logger.info("Consolidate Laboratory ...")

    setup = api.get_senaite_setup()
    bika_setup = api.get_bika_setup()

    primary = pick_primary_laboratory(setup, bika_setup)
    if primary is None:
        logger.warning("No Laboratory object found, nothing to consolidate")
        return

    primary_uid = api.get_uid(primary)

    # Remove every other Laboratory so the `laboratory` id becomes free
    for lab in get_laboratory_objects([setup, bika_setup]):
        if api.get_uid(lab) == primary_uid:
            continue
        logger.info("Removing duplicate Laboratory: %s" % api.get_path(lab))
        api.delete(lab, check_permissions=False)

    # Ensure the type is allowed in the setup folder
    permanently_allow_type_for(api.get_portal_type(setup), "Laboratory")

    # Ensure the primary is a DX object living in the setup folder
    if api.is_at_content(primary):
        primary = migrate_at_laboratory_to_dx(primary, setup)
    elif api.get_path(api.get_parent(primary)) != api.get_path(setup):
        primary = api.move_object(primary, setup, check_constraints=False)

    # Ensure the canonical id is `laboratory`
    if api.get_id(primary) != "laboratory":
        parent = api.get_parent(primary)
        parent.manage_renameObject(api.get_id(primary), "laboratory")
        primary = parent._getOb("laboratory")

    primary.reindexObject()
    logger.info("Consolidate Laboratory [DONE]: %s" % api.get_path(primary))


LABORATORY_IMAGE_FIELDS = (
    ("accreditation_body_logo", u"logo.png"),
)


@upgradestep(product, version)
def repair_laboratory_migration(tool):
    """Repair the Laboratory-to-DX migration

    Two issues need patching on already-migrated instances:

    1. Before #2902, the migration passed AT ImageField values straight
       through `blob_to_named_file` when they were not BlobWrapper
       instances. The raw `OFS.Image.Image` objects were assigned to
       the new `NamedBlobImage` field, which is neither None nor
       INamed; `plone.formwidget.namedfile` then crashes rendering
       the laboratory view or edit form.

    2. The new Laboratory FTI was missing the
       `IMultiCatalogBehavior` behavior, so the catalog multiplex
       processor refused to index it in any non-portal catalog. The
       result is that the laboratory is absent from
       `senaite_catalog_setup` and any code that resolves it through
       catalog (e.g. `SuperModel` lookups in impress) gets nothing.
    """
    logger.info("Repair laboratory migration ...")

    # Re-import typeinfo so the FTI picks up IMultiCatalogBehavior
    import_typeinfo(tool, profile)

    setup = api.get_senaite_setup()
    laboratory = setup.get("laboratory") if setup else None
    if laboratory is None:
        logger.info("No laboratory found, skipping repair")
        return

    # Re-wrap legacy OFS.Image values on the named-file fields
    for fieldname, default_filename in LABORATORY_IMAGE_FIELDS:
        repair_laboratory_image_field(
            laboratory, fieldname, default_filename)

    # Reindex so the multiplex processor now lands the laboratory in
    # senaite_catalog_setup (and the other catalogs mapped to it)
    laboratory.reindexObject()
    logger.info("Reindexed %s" % laboratory)

    logger.info("Repair laboratory migration [DONE]")


def repair_laboratory_image_field(laboratory, fieldname, default_filename):
    """Re-wrap a single image field if it holds a non-INamed legacy value
    """
    value = getattr(laboratory, fieldname, None)
    if value is None:
        return
    if INamed.providedBy(value):
        return
    named = blob_to_named_file(value, default_filename=default_filename)
    setattr(laboratory, fieldname, named)
    logger.info("Repaired %s.%s (%s -> %s)" % (
        laboratory, fieldname, type(value).__name__,
        type(named).__name__ if named is not None else None))


def to_dx_address(value, address_type=NAIVE_ADDRESS):
    return {
        "type": u(value.get("address_type") or address_type),
        "address": u(value.get("address") or ""),
        "zip": u(value.get("zip") or ""),
        "city": u(value.get("city") or ""),
        "subdivision1": u(value.get("state") or ""),
        "subdivision2": u(value.get("district") or ""),
        "country": u(value.get("country") or ""),
    }


@upgradestep(product, version)
def create_setup_contacts_folder(tool):
    """Create the Contacts container in the setup folder
    """
    logger.info("Creating Contacts container in setup folder ...")

    # Ensure old AT types are flushed first
    remove_at_portal_types(tool, REMOVE_AT_TYPES)

    # run required import steps
    import_typeinfo(tool, profile)
    tool.runImportStepFromProfile(profile, "actions")

    setup = api.get_senaite_setup()

    # Check if contacts folder already exists
    if not setup.get("contacts"):
        items = [("contacts", "Contacts", "Contacts")]
        add_dexterity_items(setup, items)
        logger.info("Contacts container created")
    else:
        logger.info("Contacts folder already exists [SKIP]")

    logger.info("Creating Contacts container in setup folder [DONE]")


@upgradestep(product, version)
def notify_upgrade(context):
    """Dummy func to force the call of before and after upgrade events
    """
    pass


@upgradestep(product, version)
def setup_custom_image_and_file_types(tool):
    """Setup custom File and Image types and add Attachments catalog
    """
    logger.info("Setup custom File and Image types ...")
    # Ensure old AT types are flushed first
    remove_at_portal_types(tool, REMOVE_AT_TYPES)
    portal = tool.aq_inner.aq_parent
    import_typeinfo(tool, profile)
    tool.runImportStepFromProfile(profile, "workflow")
    # Needed for the updated Client.xml action
    _run_import_step(portal, "typeinfo", "profile-bika.lims:default")
    setup_core_catalogs(portal)
    logger.info("Setup custom File and Image types [DONE]")


@upgradestep(product, version)
def link_contact_users(tool):
    """This upgrade step ensures that the client contacts are linked correctly
    to their users
    """
    logger.info("Link client contacts to users ...")
    query = {"portal_type": "Contact"}
    brains = api.search(query, CONTACT_CATALOG)
    total = len(brains)
    for num, brain in enumerate(brains):
        if num and num % 100 == 0:
            logger.info("Linking contacts to users {0}/{1}"
                        .format(num, total))
            transaction.savepoint()

        contact = api.get_object(brain)
        username = contact.getUsername()
        if not username:
            continue
        contact.setUser(username)
        logger.info("Linking user '{}' -> Contact '{}'"
                    .format(username, api.get_path(contact)))
        contact._p_deactivate()

    logger.info("Link client contacts to users [DONE]")


@upgradestep(product, version)
def migrate_setup_fields_to_dx(tool):
    """Migrate all setup fields from BikaSetup to SenaiteSetup
    """
    logger.info("Migrating setup fields from BikaSetup to SenaiteSetup ...")

    bika_setup = api.get_bika_setup()
    senaite_setup = api.get_senaite_setup()

    if not bika_setup or not senaite_setup:
        logger.warning("BikaSetup or SenaiteSetup not found [SKIP]")
        return

    # Mapping of AT field name -> DX field name
    # Format: (AT_field_name, DX_field_name, converter_function)
    fields_to_migrate = (
        # Security
        ("AutoLogOff", "auto_log_off", None),
        ("RestrictWorksheetUsersAccess", "restrict_worksheet_users_access",
         None),
        ("AllowToSubmitNotAssigned", "allow_to_submit_not_assigned", None),
        ("RestrictWorksheetManagement", "restrict_worksheet_management", None),
        ("EnableGlobalAuditlog", "enable_global_auditlog", None),
        # Accounting
        ("ShowPrices", "show_prices", None),
        ("Currency", "currency", None),
        ("DefaultCountry", "default_country", None),
        ("MemberDiscount", "member_discount", None),
        ("VAT", "vat", None),
        # Results Reports
        ("DecimalMark", "decimal_mark", None),
        ("ScientificNotationReport", "scientific_notation_report", None),
        ("MinimumResults", "minimum_results", None),
        # Analyses
        ("CategoriseAnalysisServices", "categorise_analysis_services", None),
        ("CategorizeSampleAnalyses", "categorize_sample_analyses", None),
        ("SampleAnalysesRequired", "sample_analyses_required", None),
        ("AllowManualResultCaptureDate", "allow_manual_result_capture_date",
         None),
        ("EnableARSpecs", "enable_ar_specs", None),
        ("ExponentialFormatThreshold", "exponential_format_threshold", None),
        ("ImmediateResultsEntry", "immediate_results_entry", None),
        ("EnableAnalysisRemarks", "enable_analysis_remarks", None),
        ("AutoVerifySamples", "auto_verify_samples", None),
        ("SelfVerificationEnabled", "self_verification_enabled", None),
        ("NumberOfRequiredVerifications", "number_of_required_verifications",
         None),
        ("TypeOfmultiVerification", "type_of_multi_verification", None),
        ("ResultsDecimalMark", "results_decimal_mark", None),
        ("ScientificNotationResults", "scientific_notation_results", None),
        ("RejectionReasons", "rejection_reasons", "rejection_reasons"),
        ("DefaultNumberOfARsToAdd", "default_number_of_ars_to_add", None),
        ("MaxNumberOfSamplesAdd", "max_number_of_samples_add", None),
        # Appearance
        ("WorksheetLayout", "worksheet_layout", None),
        ("ShowPartitions", "show_partitions", None),
        ("ShowLabNameInLogin", "show_lab_name_in_login", None),
        # Sampling
        ("PrintingWorkflowEnabled", "printing_workflow_enabled", None),
        ("SamplingWorkflowEnabled", "sampling_workflow_enabled", None),
        ("ScheduleSamplingEnabled", "schedule_sampling_enabled", None),
        ("DateSampledRequired", "date_sampled_required", None),
        ("AutoreceiveSamples", "autoreceive_samples", None),
        ("SamplePreservationEnabled", "sample_preservation_enabled", None),
        ("Workdays", "workdays", None),
        ("DefaultTurnaroundTime", "default_turnaround_time", "duration"),
        ("DefaultSampleLifetime", "default_sample_lifetime", "duration"),
        # Notifications
        ("EmailFromSamplePublication", "email_from_sample_publication", None),
        ("EmailBodySamplePublication", "email_body_sample_publication", None),
        ("AlwaysCCResponsiblesInReportEmail",
         "always_cc_responsibles_in_report_emails", None),
        ("NotifyOnSampleRejection", "notify_on_sample_rejection", None),
        ("EmailBodySampleRejection", "email_body_sample_rejection", None),
        ("InvalidationReasonRequired", "invalidation_reason_required", None),
        ("EmailBodySampleInvalidation", "email_body_sample_invalidation",
         None),
        # Sticker
        ("AutoPrintStickers", "auto_print_stickers", None),
        ("AutoStickerTemplate", "auto_sticker_template", None),
        ("SmallStickerTemplate", "small_sticker_template", None),
        ("LargeStickerTemplate", "large_sticker_template", None),
        ("DefaultNumberOfCopies", "default_number_of_copies", None),
        # ID Server
        ("IDFormatting", "id_formatting", None),
    )

    migrated = 0
    skipped = 0
    errors = 0

    for field_info in fields_to_migrate:
        at_field_name = field_info[0]
        dx_field_name = field_info[1]
        converter = field_info[2] if len(field_info) > 2 else None

        # Keep the current value of fields that are in the DX setup already
        if at_field_name in SETUP_FIELDS_IN_DX:
            logger.info("Field {} is in the senaite setup already "
                        "[SKIP]".format(at_field_name))
            skipped += 1
            continue

        # Get the AT field
        at_field = bika_setup.getField(at_field_name)
        if not at_field:
            logger.warning("AT field {} not found [SKIP]".format(
                at_field_name))
            skipped += 1
            continue

        # Get raw value from AT field
        try:
            raw_value = at_field.get(bika_setup)
        except Exception as e:
            logger.error("Error reading AT field {}: {} [SKIP]".format(
                at_field_name, str(e)))
            errors += 1
            continue

        # we use the same setter names as in the AT setup
        setter_name = "set{}".format(at_field_name)

        # Check if setter exists on SenaiteSetup
        setter = getattr(senaite_setup, setter_name, None)
        if not setter or not callable(setter):
            logger.warning("Setter {} not found on SenaiteSetup [SKIP]".format(
                setter_name))
            skipped += 1
            continue

        try:
            # Apply converter if specified
            converted_value = raw_value
            if converter == "duration":
                # Convert dict to timedelta
                if isinstance(raw_value, dict):
                    converted_value = dtime.to_timedelta(raw_value)
                elif not isinstance(raw_value, timedelta):
                    logger.warning(
                        "Expected dict or timedelta for {}, got {} [SKIP]".format(
                            at_field_name, type(raw_value)))
                    skipped += 1
                    continue
            elif converter == "rejection_reasons":
                # Special handling for RejectionReasons
                # Extract checkbox and reasons from RecordsField
                if raw_value and isinstance(raw_value, (list, tuple)):
                    if len(raw_value) > 0 and isinstance(raw_value[0], dict):
                        reasons_dict = raw_value[0]
                        # Set enable_rejection_workflow based on checkbox
                        checkbox = reasons_dict.get("checkbox", "")
                        senaite_setup.setEnableRejectionWorkflow(
                            checkbox == "on")
                        # Extract textfield-* values
                        textfield_keys = [k for k in reasons_dict.keys()
                                          if k.startswith("textfield-")]
                        sorted_keys = sorted(
                            textfield_keys,
                            key=lambda x: int(x.split("-")[1]))
                        converted_value = [
                            api.safe_unicode(reasons_dict[k])
                            for k in sorted_keys
                            if reasons_dict[k]
                        ]
                    else:
                        converted_value = []
                else:
                    converted_value = []

            # Set value on SenaiteSetup
            setter(converted_value)

            logger.info("Migrated {} -> {}: {}".format(
                at_field_name, dx_field_name, repr(converted_value)))
            migrated += 1

        except Exception as e:
            logger.error("Error migrating {} -> {}: {}".format(
                at_field_name, dx_field_name, str(e)))
            errors += 1

    logger.info("Migration summary: {} migrated, {} skipped, {} errors".format(
        migrated, skipped, errors))

    logger.info("Migrating setup fields [DONE]")


@upgradestep(product, version)
def migrate_arreport_to_resultsreport(tool):
    """Migrate ARReport from Archetypes to Dexterity ResultsReport
    """
    logger.info("Migrating ARReport to Dexterity ResultsReport ...")

    # Remove AT portal type and install DX portal type
    remove_at_portal_types(tool, REMOVE_AT_TYPES)
    import_typeinfo(tool, profile)
    tool.runImportStepFromProfile(profile, "workflow")

    # Update AnalysisRequest to allow ResultsReport as subobject
    permanently_allow_type_for("AnalysisRequest", "ResultsReport")

    # Find all ARReport objects
    catalog = api.get_tool(REPORT_CATALOG)
    query = {"portal_type": "ARReport"}
    brains = catalog(query)
    total = len(brains)
    logger.info("Found {} ARReport objects to migrate".format(total))

    for num, brain in enumerate(brains, start=1):
        # Get the object
        arreport = api.get_object(brain)

        if num % 1000 == 0:
            logger.info("Progress: {}/{} reports migrated".format(num, total))
            # NOTE: We do a full transaction commit to avoid the following
            # error during this upgrade:
            #
            # Traceback (innermost last):
            #   [...]
            #   Module ZEO.TransactionBuffer, line 56, in store
            # IOError: [Errno 28] No space left on device
            transaction.commit()

        # Skip if already migrated to Dexterity
        if not api.is_at_content(arreport):
            logger.info("[{}/{}] Already migrated: {}".format(
                num, total, api.get_path(arreport)))
            continue

        try:
            migrate_arreport_to_dx(arreport)
        except Exception as e:
            logger.error("Error migrating {}: {}".format(
                api.get_path(arreport), str(e)))
            continue

    logger.info("Migrating ARReport to Dexterity ResultsReport [DONE]")


def migrate_arreport_to_dx(src, destination=None):
    """Migrate an AT ARReport to DX ResultsReport in the destination folder

    :param src: The source AT object
    :param destination: The destination folder. If `None`, the parent folder
                        of the source object is taken
    """

    # migrate the contents from the old AT container to the new one
    old_portal_type = "ARReport"
    new_portal_type = "ResultsReport"

    if api.get_portal_type(src) != old_portal_type:
        logger.error("Not an '{}' object: {}".format(old_portal_type, src))
        return

    # Create the object if it does not exist yet
    src_id = src.getId()
    target_id = src_id

    # check if we migrate within the same folder
    if destination is None:
        # use a temporary ID for the migrated content
        target_id = tmpID()
        # set the destination to the source parent
        destination = api.get_parent(src)

    target = destination.get(target_id)
    if not target:
        # Don't use the api to skip the auto-id generation
        target = createContent(new_portal_type, id=target_id)
        destination._setObject(target_id, target)
        target = destination._getOb(target_id)

    # Manually set the fields
    # NOTE: always convert string values to unicode for dexterity fields!

    # Get Metadata (RecordField -> Dict)
    metadata = src.getMetadata()
    if metadata:
        # Store as plain dict
        target.metadata = metadata if isinstance(metadata, dict) else {}

    # Get SendLog (RecordsField -> DataGridField)
    sendlog = src.getSendLog()
    if sendlog:
        # Convert datetime fields to Python datetime (naive)
        sendlog_list = sendlog if isinstance(sendlog, list) else []
        for record in sendlog_list:
            if "email_send_date" in record and record["email_send_date"]:
                email_send_date = record.get("email_send_date")
                if email_send_date:
                    dt = dtime.to_dt(email_send_date)
                    record["email_send_date"] = dt
        target.send_log = sendlog_list

    # XXX: We removed the raw HTML field entirely from the DX content!
    # https://github.com/senaite/senaite.core/pull/2831#discussion_r2684057824
    # html = src.getHtml()

    # Get PDF file
    pdf_data = src.getPdf()
    if pdf_data:
        if isinstance(pdf_data, BlobWrapper):
            filename = pdf_data.getFilename() or "report.pdf"
            content_type = pdf_data.getContentType()
            data = pdf_data.data
            target.pdf = NamedBlobFile(
                data=data,
                filename=u(filename),
                contentType=content_type
            )

    # Get Recipients (RecordsField -> DataGridField)
    recipients = src.getRecipients()
    if recipients:
        target.recipients = recipients if isinstance(
            recipients, list) else []

    # Get DatePrinted
    date_printed = src.getDatePrinted()
    if date_printed:
        target.date_printed = dtime.to_dt(date_printed)

    # Migrate the contents from AT to DX
    migrator = getMultiAdapter(
        (src, target), interface=IContentMigrator)

    # copy all (raw) attributes from the source object to the target
    migrator.copy_attributes(src, target)

    # copy the UID
    migrator.copy_uid(src, target)

    # copy auditlog
    migrator.copy_snapshots(src, target)

    # copy creators
    migrator.copy_creators(src, target)

    # copy workflow history
    migrator.copy_workflow_history(src, target)

    # copy marker interfaces
    migrator.copy_marker_interfaces(src, target)

    # copy dates
    migrator.copy_dates(src, target)

    # move eventual contents from source to target
    if api.is_folderish(src):
        move_children(src, target)

    # uncatalog the source object
    migrator.uncatalog_object(src)

    # delete the old object
    migrator.delete_object(src)

    # change the ID *after* the original object was removed
    migrator.copy_id(src, target)

    # IMPORTANT:
    #
    # We set these values *after* the UID was copied to ensure that the
    # backreferences are correctly created on the sample!

    # Get the primary analysis request and migrate its backreference
    sample = src.getAnalysisRequest()

    if sample:
        target.setSample(api.get_uid(sample))

    # Get contained analysis requests and migrate their backreferences
    contained_samples = src.getContainedAnalysisRequests()
    if contained_samples:
        uids = [api.get_uid(ref) for ref in contained_samples if ref]
        target.setContainedSamples(uids)

    # Reindex the object
    target.reindexObject()

    logger.info("Migrated ARReport from %s -> %s" % (src, target))


@upgradestep(product, version)
def migrate_worksheets_to_dx(tool):
    """Convert existing worksheet templates to Dexterity
    """
    logger.info("Convert Worksheet's to Dexterity ...")

    # Delete rejected analysis and empty worksheets
    # before install new content type
    cleanup_rejected_worksheets()

    # get the current allowed types for portal
    portal = api.get_portal()
    pt = api.get_tool("portal_types")
    type_info = pt.getTypeInfo(portal)
    allowed_types = type_info.allowed_content_types

    # in case the upgrade step fails with partial migrated contents
    origin = portal.get("worksheets-old", None)

    # check if WS folder is AT
    ws_container = portal.get("worksheets", None)
    if ws_container is not None and api.is_at_content(ws_container):
        # temporarily append WorksheetFolder as an allowed type
        portal_type = "WorksheetFolder"
        if portal_type not in type_info.allowed_content_types:
            type_info.allowed_content_types = allowed_types + (portal_type,)

        # Rename old AT worksheets folder. Earlier steps may have removed
        # the AT type already, without it the folder cannot be renamed
        with temporary_type_info(portal_type, ws_container.meta_type):
            portal.manage_renameObject("worksheets", "worksheets-old")

        # restore the allowed_types
        type_info.allowed_content_types = allowed_types

        origin = portal.get("worksheets-old")

    # ensure old AT types are flushed first
    remove_at_portal_types(tool, REMOVE_AT_TYPES)

    # run required import steps
    import_typeinfo(tool, profile)
    tool.runImportStepFromProfile(profile, "workflow")
    tool.runImportStepFromProfile(profile, "rolemap")
    tool.runImportStepFromProfile(profile, "plone.app.registry")

    # get the destination container
    new_dx_folder = get_destination_folder("worksheets")

    # un-catalog the old container
    if origin:
        uncatalog_object(origin)

    # Find all AT Worksheet objects
    query = {"portal_type": "Worksheet"}
    brains = api.search(query, WORKSHEET_CATALOG)
    total = len(brains)
    logger.info("Found {} Worksheet objects to migrate".format(total))

    catalog = api.get_tool(WORKSHEET_CATALOG)
    problematic = []
    for num, brain in enumerate(brains, start=1):
        if num % 1000 == 0:
            logger.info(
                "Progress: {}/{} worksheets migrated".format(num, total))
            transaction.commit()
        brain_path = brain.getPath()
        worksheet = get_loaded_object(brain)
        if worksheet is None:
            logger.warn("Cannot get Worksheet at %s" % brain_path)
            catalog.uncatalog_object(brain_path)
            problematic.append(brain_path)
            continue
        migrate_worksheet_to_dx(worksheet, new_dx_folder)

    # remove old AT folder
    if origin and len(origin) == 0:
        portal.manage_delObjects(["worksheets-old"])

    if problematic:
        logger.warn(
            "Migration finished with {} skipped Worksheet(s):".format(
                len(problematic)))
        for path in problematic:
            logger.warn("  Stale brain removed, AT WS at: %s" % path)

    logger.info("Convert Worksheet's to Dexterity [DONE]")


def cleanup_rejected_worksheets():
    """Delete all rejected worksheets and RejectAnalysis
    """
    logger.info("Cleanup rejected worksheets...")

    rejected_analysis_query = {"portal_type": "RejectAnalysis"}
    for num, brain in enumerate(
            api.search(rejected_analysis_query, ANALYSIS_CATALOG)):
        if num and num % 100 == 0:
            transaction.savepoint()
        rejected_analysis = api.get_object(brain)
        api.delete(rejected_analysis, False)
        logger.info("Delete rejected analysis {}".format(rejected_analysis))

    rejected_worksheets = {
        "portal_type": "Worksheet",
        "review_state": "rejected",
    }
    for num, brain in enumerate(
            api.search(rejected_worksheets, WORKSHEET_CATALOG)):
        if num and num % 100 == 0:
            transaction.savepoint()
        ws = api.get_object(brain)
        if ws.objectValues():
            continue
        api.delete(ws, False)
        logger.info("Delete rejected worksheet {}".format(ws))

    logger.info("Cleanup rejected worksheets [DONE]")


def migrate_worksheet_to_dx(src, destination):
    """Migrate a Worksheet to DX in destination folder

    :param src: The source AT object
    :param destination: The destination folder
    """
    if not api.is_at_content(src):
        api.move_object(src, destination, check_constraints=False)
        logger.info("Already migrated: {}".format(api.get_path(src)))
        return

    target_id = tmpID()

    target = destination.get(target_id)
    if not target:
        # Don't use the api to skip the auto-id generation
        target = createContent("Worksheet", id=target_id)
        destination._setObject(target_id, target)
        target = destination._getOb(target_id)

    # Manually set the fields
    # NOTE: always convert string values to unicode for dexterity fields!
    target.title = u(src.Title() or "")
    target.description = u(src.Description() or "")
    target.worksheet_template = src.getRawWorksheetTemplate()
    target.method = src.getRawMethod()
    target.analyst = src.getAnalyst()
    target.instrument = src.getRawInstrument()
    target.results_layout = src.getResultsLayout()
    target.analyses = src.getAnalysesUIDs()

    # move layout
    layout = []
    for slot in src.getLayout():
        layout.append({
            "position": int(slot["position"]),
            "type": slot["type"],
            "container_uid": slot["container_uid"],
            "analysis_uid": slot["analysis_uid"],
        })
    target.layout_view = layout

    # move remarks
    remarks = []
    for remark_record in src.getRemarks():
        remarks.append({
            "id": remark_record.id,
            "user_id": remark_record.user_id,
            "user_name": remark_record.user_name,
            "created": dtime.to_dt(remark_record.created),
            "content": remark_record.content,
        })
    target.remarks = remarks

    # create backrefs storage for newly created Worksheet and
    # move there uids of Analyses dependendent on this worksheet
    key = "WorksheetAnalysis"
    for an in target.getAnalyses():
        old_an_backrefs = get_backreferences(an, relationship=key)
        an_new_storage = get_backref_storage(an)
        new_an_backrefs = an_new_storage[key] = PersistentList()
        for ref in old_an_backrefs:
            new_an_backrefs.append(api.get_uid(ref))

    # move Duplicate, Reject and Attachment to new worksheet
    for obj in src.objectValues():
        api.move_object(obj, target, False)

    # Migrate the contents from AT to DX
    migrator = getMultiAdapter((src, target), interface=IContentMigrator)

    # copy all (raw) attributes from the source object to the target
    migrator.copy_attributes(src, target)

    # copy the UID
    migrator.copy_uid(src, target)

    # copy auditlog
    migrator.copy_snapshots(src, target)

    # copy creators
    migrator.copy_creators(src, target)

    # copy workflow history
    migrator.copy_workflow_history(src, target)

    # copy marker interfaces
    migrator.copy_marker_interfaces(src, target)

    # copy dates
    migrator.copy_dates(src, target)

    # uncatalog the source object
    migrator.uncatalog_object(src)

    # delete the old object
    migrator.delete_object(src)

    # change the ID *after* the original object was removed
    migrator.copy_id(src, target)

    logger.info("Migrated Worksheet from %s -> %s" % (src, target))


def get_former_registry_value(name, default=None):
    """The value of a registry record the site may have from an earlier
    version, by the name of its field

    Unlike `get_registry_record`, a site that never had the record is no
    error: the default is returned without logging.

    :param name: the name of the field of the record
    :param default: what to return when the site has no such record
    """
    registry = getUtility(IRegistry)
    suffix = "." + name
    for key in registry.records.keys():
        if key.endswith(suffix):
            return registry[key]
    return default


@upgradestep(product, version)
def migrate_analysis_columns_to_setup(tool):
    """Migrate analysis columns order from registry to setup
    """
    logger.info(
        "Migrating analysis columns order to setup ..."
    )
    from senaite.core.vocabularies.setup import ANALYSIS_COLUMNS
    from senaite.core.vocabularies.setup import WORKSHEET_ANALYSIS_COLUMNS

    setup = api.get_senaite_setup()

    # Migrate sample view columns
    registry_sample = get_former_registry_value(
        "sampleview_analysis_columns_order", default=[]
    ) or []
    if registry_sample:
        all_keys = list(ANALYSIS_COLUMNS.keys())
        # append missing columns in their default order
        missing = [
            k for k in all_keys if k not in registry_sample
        ]
        migrated = tuple(registry_sample) + tuple(missing)
        setup.setSampleviewAnalysisColumnsOrder(migrated)
        logger.info(
            "Migrated sample view columns: %s" % list(migrated)
        )

    # Migrate worksheet view columns
    registry_ws = get_former_registry_value(
        "worksheetview_analysis_columns_order", default=[]
    ) or []
    if registry_ws:
        all_keys = list(WORKSHEET_ANALYSIS_COLUMNS.keys())
        # append missing columns in their default order
        missing = [
            k for k in all_keys if k not in registry_ws
        ]
        migrated = tuple(registry_ws) + tuple(missing)
        setup.setWorksheetviewAnalysisColumnsOrder(migrated)
        logger.info(
            "Migrated worksheet view columns: %s"
            % list(migrated)
        )

    logger.info(
        "Migrating analysis columns order to setup [DONE]"
    )


@upgradestep(product, version)
def reindex_labcontact_searchable_text(tool):
    """Reindex contact catalog indexes for LabContact and SupplierContact

    The listing_searchable_text, sortable_title and getParentUID adapters
    were only registered for the new DX Contact type
    (senaite.core.interfaces.IContact), causing the indexes to store no
    data for the legacy AT LabContact and SupplierContact types. Explicit
    ZCML registrations were added for bika.lims.interfaces.ILabContact and
    bika.lims.interfaces.ISupplierContact. This step reindexes the affected
    indexes so existing objects are correctly indexed.
    """
    indexes = [
        "listing_searchable_text",
        "sortable_title",
        "getParentUID",
    ]
    for index in indexes:
        logger.info(
            "Reindexing %s in contact catalog ..." % index
        )
        reindex_index(CONTACT_CATALOG, index)
        logger.info(
            "Reindexing %s in contact catalog [DONE]" % index
        )


@upgradestep(product, version)
def rebuild_title_indexes(tool):
    """Clear and rebuild the title FieldIndex on every SENAITE catalog

    #2901 reindexed the title index across all base catalogs so a new
    generic indexer could populate them with unicode keys. The reindex
    rewrites entries per docid but does not clear the BTree first, so
    pre-existing byte-string keys for non-ASCII titles remain. Any
    subsequent insert of a unicode key (e.g. when creating or editing
    a DX object whose title contains non-ASCII characters) then raises
    `UnicodeDecodeError: 'ascii' codec can't decode byte 0xc3` on
    BTree key comparison.

    Clearing the index before reindexing wipes all stale byte-string
    keys and lets the (post-#2901) indexer repopulate the BTree with
    a single unicode key type. Catalogs are discovered dynamically by
    walking the portal and filtering on `ISenaiteCatalogObject`, so
    custom catalogs registered by downstream add-ons are also covered.
    """
    logger.info("Rebuild title indexes ...")
    catalogs = list(iter_senaite_catalogs())
    total = len(catalogs)
    for num, catalog in enumerate(catalogs, start=1):
        logger.info(
            "Rebuilding title index on %s (%s/%s) ..." % (
                catalog.id, num, total))
        rebuild_index(catalog, "title")
    logger.info("Rebuild title indexes [DONE]")


@upgradestep(product, version)
def cleanup_sample_catalog(tool):
    """Clean up senaite_catalog_sample indexes and metadata columns

    - Remove obsolete FieldIndexes getProvince and getDistrict from the
      sample catalog. Client geography belongs on the client catalog and
      is not meaningful as a sample catalog index; reindexing is also
      not triggered when client address fields change.
    - Remove stale metadata columns from the sample catalog: getProvince,
      getDistrict, getClientURL, getTemplateURL, getPhysicalPath. URLs
      are fragile (hostname-dependent) and better resolved at render
      time via memoized UID lookups. getPhysicalPath is unused.
    """
    logger.info("Cleaning up sample catalog indexes and columns ...")

    catalog = api.get_tool(SAMPLE_CATALOG)

    # Remove obsolete indexes
    for idx in ["getDistrict", "getProvince"]:
        if del_index(catalog, idx):
            logger.info("Removed index '%s' from sample catalog" % idx)

    # Remove obsolete metadata columns
    obsolete_columns = [
        "getClientURL",
        "getDistrict",
        "getPhysicalPath",
        "getProvince",
        "getTemplateURL",
    ]
    for col in obsolete_columns:
        if del_column(catalog, col):
            logger.info(
                "Removed column '%s' from sample catalog" % col
            )

    logger.info("Cleaning up sample catalog indexes and columns [DONE]")


@upgradestep(product, version)
def setup_delete_remarks_permission(tool):
    """Register the new `senaite.core: Delete Remarks` permission by
    reimporting the rolemap. It is granted to LabManager / Manager (not
    LabClerk) and gates the deletion and restoration of sample remarks.
    """
    portal = tool.aq_inner.aq_parent
    setup = portal.portal_setup
    logger.info("Importing rolemap for 'Delete Remarks' permission ...")
    setup.runImportStepFromProfile(profile, "rolemap")
    logger.info("Importing rolemap for 'Delete Remarks' permission [DONE]")


@upgradestep(product, version)
def setup_sample_labels(tool):
    """Register ManageLabels permission and add labels KeywordIndex to
    senaite_catalog_sample. Reindex so labels on existing samples are
    queryable via the new index.
    """
    portal = tool.aq_inner.aq_parent
    setup = portal.portal_setup

    logger.info("Importing rolemap for ManageLabels permission ...")
    setup.runImportStepFromProfile(profile, "rolemap")

    logger.info("Adding 'labels' index to sample catalog ...")
    catalog = api.get_tool(SAMPLE_CATALOG)
    if add_catalog_index(catalog, "labels", "", "KeywordIndex"):
        logger.info("Reindexing 'labels' in sample catalog ...")
        reindex_index(SAMPLE_CATALOG, "labels")
        logger.info("Reindexing 'labels' in sample catalog [DONE]")

    logger.info("Adding 'getLabels' column to sample catalog ...")
    add_catalog_column(catalog, "getLabels")

    logger.info("Adding 'getColor' column to setup catalog ...")
    setup_catalog = api.get_tool(SETUP_CATALOG)
    add_catalog_column(setup_catalog, "getColor")
    # The pre-release of this PR used a bare 'color' attribute column;
    # drop it if present so the catalog reflects the final method-call
    # convention.
    if "color" in setup_catalog.schema():
        del_column(setup_catalog, "color")
    label_brains = setup_catalog(portal_type="Label")
    logger.info("Refreshing %s Label brains for color metadata "
                "and seeding rename-cascade baseline ..."
                % len(label_brains))
    # The label rename subscriber reads `PREVIOUS_TITLE_KEY` from
    # each Label's annotations to detect title changes; seed it for
    # every pre-existing Label so the *first* post-upgrade rename
    # actually cascades rather than being treated as the baseline.
    from senaite.core.config.labels import PREVIOUS_TITLE_KEY
    from zope.annotation.interfaces import IAnnotations
    for brain in label_brains:
        obj = api.get_object(brain, default=None)
        if obj is None:
            logger.warn("Could not wake Label brain '%s'" % brain.UID)
            continue
        # No idxs= so the metadata columns get refreshed too.
        obj.reindexObject()
        annotations = IAnnotations(obj)
        if PREVIOUS_TITLE_KEY not in annotations:
            annotations[PREVIOUS_TITLE_KEY] = api.safe_unicode(
                obj.title or u"")

    logger.info("Setup sample labels [DONE]")


@upgradestep(product, version)
def reindex_client_title(tool):
    """Does nothing, `index_text_as_unicode` rewrites getClientTitle

    This step used to clear the index and reindex every sample so that the
    keys of getClientTitle became unicode. `index_text_as_unicode`
    (2777 -> 2778) does that for every index that needs it, and without
    loading an object, so by the time an upgrade is through there is
    nothing left here to do. The step stays for the chain of versions.
    """
    logger.info("Reindexing getClientTitle: nothing to do, the keys are "
                "rewritten by the upgrade step to 2778")


@upgradestep(product, version)
def add_sample_catalog_indexes(tool):
    """Add new indexes to senaite_catalog_sample

    - getSampleTypeUID: FieldIndex for filtering samples by type UID.
    - getSamplePointUID: FieldIndex for filtering samples by sample point UID.
    - getAnalysesKeywords: KeywordIndex storing the keyword of every analysis
      contained in the sample and its partitions. Enables queries such as
      ``catalog(getAnalysesKeywords="glucose")`` to retrieve all samples that
      include a specific analysis.
    """
    logger.info("Adding new indexes to sample catalog ...")
    catalog = api.get_tool(SAMPLE_CATALOG)

    new_indexes = [
        ("getSampleTypeUID", "", "FieldIndex"),
        ("getSamplePointUID", "", "FieldIndex"),
        ("getAnalysesKeywords", "", "KeywordIndex"),
    ]
    for idx_id, idx_attr, idx_type in new_indexes:
        if add_catalog_index(catalog, idx_id, idx_attr, idx_type):
            logger.info("Reindexing '%s' in sample catalog ..." % idx_id)
            reindex_index(SAMPLE_CATALOG, idx_id)
            logger.info(
                "Reindexing '%s' in sample catalog [DONE]" % idx_id
            )

    logger.info("Adding new indexes to sample catalog [DONE]")


@upgradestep(product, version)
def add_sample_analyses_keywords_metadata(tool):
    """Expose getAnalysesKeywords as metadata in senaite_catalog_sample

    The getAnalysesKeywords KeywordIndex was added earlier. Storing the same
    value as metadata lets the samples listing display the contained analysis
    keywords (and host the keyword filter) without waking up each object.
    Refresh the metadata of existing samples so the column is populated.

    The column may exist already: `setup_core_catalogs` of an earlier step
    adds every column of the catalog definition, without a value for the
    existing samples. Therefore the samples without a value are refreshed
    whether the column was added here or before.
    """
    catalog = api.get_tool(SAMPLE_CATALOG)
    add_catalog_column(catalog, "getAnalysesKeywords")

    # whoever runs the upgrade, every sample counts
    query = {"portal_type": "AnalysisRequest"}
    brains = catalog.unrestrictedSearchResults(query)
    total = len(brains)
    logger.info("Refreshing getAnalysesKeywords metadata of %s samples ..."
                % total)
    for num, brain in enumerate(brains):
        if num and num % 1000 == 0:
            logger.info("Refreshed %s/%s samples ..." % (num, total))
            transaction.savepoint(optimistic=True)
        # the column of a sample without a value holds `Missing.Value`
        if isinstance(brain.getAnalysesKeywords, (list, tuple)):
            continue
        obj = get_loaded_object(brain, unrestricted=True)
        if obj is None:
            continue
        # Refresh only the getAnalysesKeywords metadata column via the partial
        # update_metadata support in BaseCatalog, instead of recomputing the
        # whole record (which re-runs expensive accessors like getProgress and
        # getAnalysesNum). idxs=[] means "no index": the getAnalysesKeywords
        # index already exists and its value is unchanged.
        catalog.catalog_object(obj, api.get_path(obj), idxs=[],
                               update_metadata=["getAnalysesKeywords"])
        obj._p_deactivate()
    logger.info("Refreshing getAnalysesKeywords metadata [DONE]")


@upgradestep(product, version)
def strip_global_client_role(tool):
    """Remove directly-assigned global 'Client' role from users.

    The 'Client' role is now granted dynamically by the
    ILocalRoleProvider in `senaite.core.security.clientrole` based on
    the user's `linked_client_uid` member property. A user with the
    role assigned directly through the portal role manager but no
    contact link has the Client landing page but no Owner role on any
    client folder, which is a half-configured state with no useful
    access.

    Iterate the principals assigned the 'Client' role via the portal
    role manager and remove the direct assignment. Users keep the
    role dynamically wherever their `linked_client_uid` matches.
    """
    logger.info("Stripping global 'Client' role from users ...")
    acl = api.get_tool("acl_users")
    prm = getattr(acl, "portal_role_manager", None)
    if prm is None:
        logger.warn(
            "No portal_role_manager available; nothing to strip")
        return

    principals = prm.listAssignedPrincipals("Client")
    total = len(principals)
    logger.info(
        "Found %s principals with directly-assigned 'Client' role"
        % total)

    removed = 0
    for principal_id, _title in principals:
        try:
            prm.removeRoleFromPrincipal("Client", principal_id)
        except KeyError:
            logger.warn(
                "Could not remove 'Client' from '%s'" % principal_id)
            continue
        removed += 1
        logger.info(
            "Removed direct 'Client' role from '%s'" % principal_id)

    logger.info(
        "Stripped global 'Client' role from %s/%s principals"
        % (removed, total))


CLIENT_TREE_CATALOGS = (
    "senaite_catalog_sample",
    "senaite_catalog_analysis",
    "senaite_catalog",
    "senaite_catalog_report",
    "senaite_catalog_attachments",
    "senaite_catalog_client",
    "senaite_catalog_setup",
    "senaite_catalog_worksheet",
)


@upgradestep(product, version)
def reindex_dx_client_aware_allowed_roles(tool):
    """Re-run `reindex_client_tree_allowed_roles` after the
    `IClientAwareMixin` interface mismatch was fixed.

    #2934 wired the new `allowedRolesAndUsers` indexer, the
    dynamic client-role provider, and this very reindex step
    against `bika.lims.interfaces.IClientAwareMixin` (the AT
    marker). The DX `ClientAwareMixin` base class in
    `senaite.core.content.mixins`, however, implements the
    separate `senaite.core.interfaces.IClientAwareMixin`. The
    `providedBy` check in the original step therefore
    silently rejected every DX descendant -- including
    `SamplePoint`, `SampleType`, and `AnalysisProfile` -- and
    none of them ever received the new `client:<uid>` token.
    Catalog queries from client users (e.g. the Excel-import
    sample-point lookup) returned no hits even though the
    objects exist and direct traversal works via the dynamic
    role provider.

    All four call sites now import `IClientAwareMixin` from
    `senaite.core.interfaces`.

    The reindex itself is left to `reindex_client_tree_allowed_roles_again`
    at the end of the upgrade: it visits every client-tree object, which
    takes long on a large site, and only its last run matters.
    """
    logger.info("Reindex of the client tree runs at the end of the "
                "upgrade [SKIP]")


@upgradestep(product, version)
def switch_to_dynamic_client_roles(tool):
    """Migrate persistent group/local-role access to the dynamic
    ILocalRoleProvider model.

    Three idempotent passes:

    1. Reindexing `allowedRolesAndUsers` on every client-tree object, so
       that it picks up the new stable `client:<client_uid>` token, is
       left to `reindex_client_tree_allowed_roles_again` at the end of
       the upgrade: only its last run matters.
    2. Backfill the `linked_client_uid` member property for every
       already-linked client contact, so the dynamic role provider can
       authorise those users without having to walk the catalog.
    3. Remove the orphan `auto_create_client_group` registry record
       (the field has been dropped from `IClientRegistry`).

    Existing per-client groups and persisted Owner local roles on the
    client folders are left untouched here; they are removed by the
    follow-up cleanup upgrade step.
    """
    portal = tool.aq_inner.aq_parent
    backfill_linked_client_uid()
    drop_auto_create_client_group_record(portal)


REINDEX_BATCH_SIZE = 100


def reindex_client_tree_allowed_roles():
    """Reindex `allowedRolesAndUsers` on every IClient + IClientAware
    object so they carry the new `client:<uid>` token.

    Bypasses `reindexObject` (and therefore the
    `CatalogMultiplexProcessor` queue) and writes the single index
    directly on every catalog the object lives in. Without this,
    the queue would re-fan the reindex to every mapped catalog at
    transaction-commit time, redo work that has just been done, and
    dominate the upgrade-step runtime on production-size datasets.

    Per-object: deactivate from the ZODB cache after the write to
    keep the cache from filling up over very large catalogs;
    savepoint every 5000 instead of every 500 because each item is
    a single index write with no metadata refresh.
    """
    from bika.lims.interfaces import IClient
    from senaite.core.interfaces import IClientAwareMixin

    logger.info("Reindexing allowedRolesAndUsers on client-tree content ...")
    seen = set()
    total = 0
    for catalog_id in CLIENT_TREE_CATALOGS:
        catalog = api.get_tool(catalog_id, default=None)
        if catalog is None:
            continue
        # Walk the paths of the catalog, never its entries: `searchAll`
        # reads the metadata records by position, which walks the record
        # buckets from the first one on every read the ZODB cache cannot
        # serve. On a catalog with more buckets than the cache holds, as
        # the analyses one in production, the walk repeats after every
        # savepoint and the step takes weeks instead of hours
        paths = list(catalog._catalog.uids.keys())
        for path in paths:
            if path in seen:
                continue
            seen.add(path)
            obj = get_loaded_object_by_path(path, unrestricted=True)
            if obj is None:
                continue
            if not (IClient.providedBy(obj)
                    or IClientAwareMixin.providedBy(obj)):
                continue
            for cat in api.get_catalogs_for(obj):
                cat.catalog_object(
                    obj,
                    idxs=["allowedRolesAndUsers"],
                    update_metadata=False)
            try:
                obj._p_deactivate()
            except Exception as exc:
                # `_p_deactivate` is a cache-eviction optimisation;
                # failures here are non-fatal and the reindex above
                # has already persisted. Log at debug for
                # troubleshooting but do not interrupt the upgrade.
                logger.debug(
                    "_p_deactivate failed on %r: %s" % (obj, exc))
            total += 1
            if total % REINDEX_BATCH_SIZE == 0:
                transaction.savepoint(optimistic=True)
            if total % 500 == 0:
                logger.info("  ... reindexed %s objects" % total)
            if total % 5000 == 0:
                transaction.savepoint(optimistic=True)
    logger.info(
        "Reindexed allowedRolesAndUsers on %s client-tree objects" % total)


def backfill_linked_client_uid():
    """Set the `linked_client_uid` and `linked_contact_uid` user
    properties for every existing client contact already linked to a
    user account.

    Both properties drive different parts of the runtime: the client
    UID is what the dynamic local-role provider in
    `senaite.core.security.clientrole` reads to grant access on the
    client tree, while the contact UID is the back-reference that
    resolves a logged-in user to their contact object. The link path
    in `Contact._linkUser` writes both, so existing links must carry
    both for parity.
    """
    from bika.lims.interfaces import IClient
    from senaite.core.content.contact import CLIENT_UID_KEY
    from senaite.core.content.contact import CONTACT_UID_KEY
    from senaite.core.content.contact import _set_user_property

    logger.info(
        "Backfilling `linked_client_uid` and `linked_contact_uid` "
        "on linked users ...")
    contacts = api.search({"portal_type": "Contact"}, CONTACT_CATALOG)
    updated = 0
    for brain in contacts:
        contact = api.get_object(brain)
        parent = contact.aq_parent
        if not IClient.providedBy(parent):
            continue
        user = contact.getUser()
        if user is None:
            continue
        _set_user_property(user, CLIENT_UID_KEY, api.get_uid(parent))
        _set_user_property(user, CONTACT_UID_KEY, api.get_uid(contact))
        updated += 1
    logger.info(
        "Backfilled linked UID properties on %s users" % updated)


def drop_auto_create_client_group_record(portal):
    """Delete the obsolete `auto_create_client_group` registry record.

    The setting moved out of the registry when client access switched
    to the dynamic role provider. Leaving the record behind would
    only confuse future readers.
    """
    registry = api.get_tool("portal_registry", default=None)
    if registry is None:
        return
    key = ("senaite.core.registry.schema.IClientRegistry."
           "auto_create_client_group")
    if key in registry.records:
        del registry.records[key]
        logger.info("Removed orphan registry record '%s'" % key)


@upgradestep(product, version)
def remove_client_manage_access_action(tool):
    """Drop the `manage_access` action from the Client FTI.

    The action linked to @@sharing on every Client; sharing on the
    client tree is now disabled because access is granted dynamically
    by the ILocalRoleProvider. Removing the action prevents admins
    from clicking through to the (now NotFound) view.
    """
    types_tool = api.get_tool("portal_types")
    fti = types_tool.getTypeInfo("Client")
    if fti is None:
        return
    actions = list(fti.listActions())
    target_indices = [str(i) for i, a in enumerate(actions)
                      if a.id == "manage_access"]
    if not target_indices:
        return
    fti.deleteActions(target_indices)
    logger.info("Removed 'manage_access' action from Client FTI")


@upgradestep(product, version)
def remove_legacy_client_groups(tool):
    """Remove the per-client group + Owner local-role grant on every
    Client.

    Pre-2.7 SENAITE auto-created a group per Client (`Client.GROUP_KEY`
    stored the id on the client object) and granted that group the
    local Owner role on the client folder. With #2934 client users get
    Owner + Client dynamically via the ILocalRoleProvider, so the
    legacy group and its persisted local-role grant are dead weight.

    For each Client:

    1. Find the stored group id and the matching group in
       portal_groups. Skip the client if no id is stored or the group
       no longer exists.
    2. Skip the client if the persisted group id no longer matches the
       client's own stored ``_client_group_id`` — protects against an
       admin who renamed the group manually.
    3. Remove the corresponding entry from ``__ac_local_roles__`` on
       the client folder via ``manage_delLocalRoles``. This triggers
       ``reindexObjectSecurity`` recursively so the stale
       ``user:<group_id>`` token drops out of ``allowedRolesAndUsers``
       on every descendant. One-time cost; the new ``client:<uid>``
       token added by #2934 already carries client access from here on.
    4. Remove the group from portal_groups.
    5. Clear the ``_client_group_id`` attribute on the client.
    """
    portal_groups = api.get_tool("portal_groups")
    clients = api.search({"portal_type": "Client"}, CLIENT_CATALOG)
    total = len(clients)
    removed_groups = 0
    cleared_local_roles = 0
    for num, brain in enumerate(clients, start=1):
        client = api.get_object(brain)
        if num % 50 == 0:
            logger.info("Cleaning client groups: %s/%s" % (num, total))
        group_id = getattr(client, "_client_group_id", None)
        if not group_id:
            continue
        if group_id in (client.__ac_local_roles__ or {}):
            client.manage_delLocalRoles([group_id])
            # `manage_delLocalRoles` only mutates `__ac_local_roles__`;
            # the catalog still carries the stale `user:<group_id>`
            # token on every descendant until reindexObjectSecurity
            # walks the subtree. Paying the cost once here is the whole
            # point of this upgrade step.
            client.reindexObjectSecurity()
            cleared_local_roles += 1
            logger.info(
                "Cleared Owner local role for group '%s' on client '%s'"
                % (group_id, client.getName()))
        group = portal_groups.getGroupById(group_id)
        if group is not None:
            portal_groups.removeGroup(group_id)
            removed_groups += 1
            logger.info(
                "Removed legacy client group '%s' for client '%s'"
                % (group_id, client.getName()))
        try:
            delattr(client, "_client_group_id")
        except AttributeError:
            pass
    logger.info(
        "Legacy client-group cleanup: %s groups removed, "
        "%s local-role grants cleared on %s clients"
        % (removed_groups, cleared_local_roles, total))


@upgradestep(product, version)
def drop_client_catalog_group_id_column(tool):
    """Drop the `getGroupId` metadata column from `senaite_catalog_client`.

    The column mirrored the legacy per-client group id. After the
    dynamic role provider replaces the group mechanism, the column is
    dead weight and every brain that still carries a stale value
    misleads any code that reads it.
    """
    catalog = api.get_tool("senaite_catalog_client", default=None)
    if catalog is None:
        return
    if del_column(catalog, "getGroupId"):
        logger.info(
            "Dropped 'getGroupId' column from senaite_catalog_client")


@upgradestep(product, version)
def remove_client_sharing_alias(tool):
    """Drop the `sharing` method alias from the Client FTI.

    The alias used to route `/<client>/sharing` to `@@sharing`. The
    `manage_access` action that exposed it was removed by
    `remove_client_manage_access_action`, but the alias itself kept
    the view reachable by direct URL. Sharing on the client tree is
    redundant now that access is granted dynamically.
    """
    types_tool = api.get_tool("portal_types")
    fti = types_tool.getTypeInfo("Client")
    if fti is None:
        return
    aliases = dict(fti.getMethodAliases() or {})
    if "sharing" not in aliases:
        return
    del aliases["sharing"]
    fti.setMethodAliases(aliases)
    logger.info("Removed 'sharing' method alias from Client FTI")


def remove_methods_from_sidebar():
    """Drop the `methods` folder from the sidebar navigation folders.

    The methods folder is moved from the portal root into the setup folder,
    so it is no longer a top-level folder eligible for the sidebar.
    """
    setup = api.get_senaite_setup()
    folders = list(setup.getSidebarFolders() or [])
    if "methods" not in folders:
        return
    folders = [folder for folder in folders if folder != "methods"]
    setup.setSidebarFolders(tuple(folders))
    logger.info("Removed 'methods' from the sidebar navigation folders")


@upgradestep(product, version)
def migrate_methods_to_dx(tool):
    """Converts existing methods to Dexterity and moves them from the portal
    root into the setup folder
    """
    logger.info("Convert Methods to Dexterity ...")

    # ensure old AT types are flushed first
    remove_at_portal_types(tool, REMOVE_AT_TYPES)

    # run required import steps
    import_typeinfo(tool, profile)
    tool.runImportStepFromProfile(profile, "workflow")

    # the methods folder is no longer a top-level sidebar folder
    remove_methods_from_sidebar()

    # get the old container from the portal root
    portal = api.get_portal()
    origin = portal.get("methods")
    if not origin:
        # old container is already gone
        return

    # get the destination container (under the new setup folder)
    destination = get_setup_folder("methods")

    # un-catalog the old container
    uncatalog_object(origin)

    # copy items from old -> new container
    objects = origin.objectValues()
    for num, src in enumerate(objects, start=1):
        migrate_method_to_dx(src, destination)
        if num % 100 == 0:
            transaction.savepoint()

    # copy snapshots for the container
    copy_snapshots(origin, destination)

    # remove old AT folder
    if len(origin) == 0:
        delete_object(origin)
    else:
        logger.warn("Cannot remove {}. Is not empty".format(origin))

    logger.info("Convert Methods to Dexterity [DONE]")


def migrate_method_to_dx(src, destination):
    """Migrate an AT Method to DX in the destination folder

    :param src: The source AT object
    :param destination: The destination folder
    """
    portal_type = "Method"

    if not api.is_at_content(src):
        # already migrated -> just move it to the new folder
        api.move_object(src, destination, check_constraints=False)
        logger.info("Already migrated: {}".format(api.get_path(src)))
        return

    if api.get_portal_type(src) != portal_type:
        logger.error("Not a '{}' object: {}".format(portal_type, src))
        return

    # origin and destination are different folders, so we can keep the ID
    src_id = src.getId()
    target = destination.get(src_id)
    if not target:
        # Don't use the api to skip the auto-id generation
        target = createContent(portal_type, id=src_id)
        destination._setObject(src_id, target)
        target = destination._getOb(src_id)

    # Manually set the fields
    # NOTE: always convert string values to unicode for dexterity fields!
    target.title = api.safe_unicode(src.Title() or "")
    target.description = api.safe_unicode(src.Description() or "")
    target.setMethodID(src.getMethodID() or "")
    target.setAccredited(src.getAccredited())
    target.setCalculations(src.getRawCalculations() or [])
    target.setCalculation(src.getRawCalculation())

    # instructions (AT html text -> DX rich text). The DX setter wraps plain
    # (html) strings into a rich text value.
    instructions = src.getInstructions()
    if instructions:
        target.setInstructions(api.safe_unicode(instructions))

    # method document (AT blob file -> DX named blob file)
    method_document = src.getMethodDocument()
    if method_document:
        named_file = blob_to_named_file(method_document)
        if named_file:
            target.setMethodDocument(named_file)

    # Migrate the contents from AT to DX
    migrator = getMultiAdapter((src, target), interface=IContentMigrator)

    # copy all (raw) attributes from the source object to the target
    migrator.copy_attributes(src, target)

    # copy the UID (keeps references from services/worksheets/instruments
    # valid)
    migrator.copy_uid(src, target)

    # Copy the Instrument back-references (relationship "InstrumentMethods").
    # They live in an annotation on the method and are NOT carried over by
    # `copy_attributes`, so `getRawInstruments` would otherwise return empty.
    src_backref_storage = get_at_backref_storage(src)
    if src_backref_storage:
        target_backref_storage = get_at_backref_storage(target)
        for relationship, uids in src_backref_storage.items():
            target_backref_storage[relationship] = PersistentList(uids)

    # copy auditlog
    migrator.copy_snapshots(src, target)

    # copy creators
    migrator.copy_creators(src, target)

    # copy workflow history
    migrator.copy_workflow_history(src, target)

    # copy marker interfaces
    migrator.copy_marker_interfaces(src, target)

    # copy dates
    migrator.copy_dates(src, target)

    # uncatalog the source object
    migrator.uncatalog_object(src)

    # delete the old object
    migrator.delete_object(src)

    # change the ID *after* the original object was removed
    migrator.copy_id(src, target)

    target.reindexObject()

    logger.info("Migrated Method from %s -> %s" % (src, target))


def to_reference_list(value):
    """Return a single valued partition reference as the list it is stored in

    :param value: the stored value, a bare UID or a list already
    :type value: str, list or None
    :returns: list with the UID, or an empty list
    :rtype: list
    """
    if isinstance(value, (list, tuple)):
        return list(value)
    return [value] if value else []


def fix_partition_record(record):
    """Return a partition record with its values in the stored types

    :param record: a single partition of a sample template
    :type record: dict
    :returns: the record with list references and a text partition id
    :rtype: dict
    """
    fixed = dict(record)
    fixed["part_id"] = u(record.get("part_id") or "")
    for name in PARTITION_REFERENCES:
        fixed[name] = to_reference_list(record.get(name))
    return fixed


def fix_service_record(record):
    """Return a service record with its partition id in the stored type

    :param record: a single service setting of a sample template
    :type record: dict
    :returns: the record with a text partition id
    :rtype: dict
    """
    fixed = dict(record)
    fixed["part_id"] = u(record.get("part_id") or "")
    return fixed


def fix_sampletemplate_records(tool):
    """Store the records of sample templates in the types the schema holds

    `setPartitions` stored the single valued reference sub-fields of a
    partition as the bare UID, where the record schema holds a list of one,
    and both setters stored the partition id as a native string, where the
    schema holds text. Every template that the 2.6.0 migration brought over
    from Archetypes went through those two setters, and its partitions read
    back the first character of a UID instead of the reference.
    """
    logger.info("Fixing the records of sample templates ...")
    brains = api.search({"portal_type": "SampleTemplate"}, SETUP_CATALOG)
    total = len(brains)
    for num, brain in enumerate(brains):
        if num and num % 100 == 0:
            logger.info("Fixing sample template records: %s/%s"
                        % (num, total))
        template = api.get_object(brain)
        partitions = list(getattr(template, "partitions", None) or [])
        services = list(getattr(template, "services", None) or [])
        fixed_partitions = [fix_partition_record(r) for r in partitions]
        fixed_services = [fix_service_record(r) for r in services]
        if fixed_partitions != partitions:
            template.partitions = fixed_partitions
        if fixed_services != services:
            template.services = fixed_services

    logger.info("Fixing the records of sample templates [DONE]")


@upgradestep(product, version)
def rename_attachments_catalog(tool):
    """Rename `senaite_attachments_catalog` to `senaite_catalog_attachments`.

    Every other SENAITE catalog is named `senaite_catalog_<name>`; this one
    was the only one that read `senaite_<name>_catalog`. The odd name was
    not only cosmetic: `CLIENT_TREE_CATALOGS` spelled it the regular way,
    so `api.get_tool` returned nothing for it and the client-tree reindex
    silently skipped the attachments of every client.

    The entries are carried over from the old catalog rather than rebuilt
    by walking the site: the objects to index are exactly the ones the old
    catalog holds, and a full walk would visit every object in the database
    to find a handful of attachments.
    """
    portal = api.get_portal()
    old_catalog_id = "senaite_attachments_catalog"
    old_catalog = portal.get(old_catalog_id)

    # create the new catalog with its indexes, columns and type mappings
    setup_core_catalogs(portal, catalog_classes=(AttachmentsCatalog,))
    catalog = api.get_tool(ATTACHMENTS_CATALOG)

    if old_catalog is None:
        if len(catalog):
            # this step ran already and the entries are in the new catalog
            logger.info("No '%s' to rename [SKIP]" % old_catalog_id)
            return

        # nothing to carry over, so the site walk is the only way to fill it
        logger.info("No '%s' to rename, rebuilding '%s' instead"
                    % (old_catalog_id, ATTACHMENTS_CATALOG))
        catalog.clearFindAndRebuild()
        return

    logger.info("Moving the entries of '%s' to '%s' ..."
                % (old_catalog_id, ATTACHMENTS_CATALOG))
    total = 0
    for brain in old_catalog.searchAll():
        obj = get_loaded_object(brain)
        if obj is None:
            # a stale entry of the catalog being dropped, or a damaged object
            continue
        catalog.catalog_object(obj)
        obj._p_deactivate()
        total += 1
        if total % 500 == 0:
            logger.info("  ... indexed %s objects" % total)
            transaction.savepoint(optimistic=True)

    # drop the old name from the type mappings before the catalog itself
    archetype_tool = api.get_tool("archetype_tool")
    for portal_type in ATTACHMENTS_TYPES:
        mapped = archetype_tool.getCatalogsByType(portal_type)
        mapped = [cat.getId() for cat in mapped]
        if old_catalog_id not in mapped:
            continue
        mapped.remove(old_catalog_id)
        archetype_tool.setCatalogsByType(portal_type, mapped)

    portal.manage_delObjects([old_catalog_id])
    logger.info("Moved %s objects to '%s' and removed '%s'"
                % (total, ATTACHMENTS_CATALOG, old_catalog_id))


@upgradestep(product, version)
def remove_calculation_interims_from_services(tool):
    """Remove the result variables of the services that are variables of the
    calculation of the service as well

    The migration of the calculations removed them once, but the form of the
    service accepted them again afterwards. The analysis takes the variables
    of the calculation from the calculation itself, so they were ignored.
    """
    strip_calc_interims_from_services(tool)


@upgradestep(product, version)
def rebuild_calculation_backrefs(tool):
    """Rebuild the back references between services and calculations

    The migration of the calculations to Dexterity did not keep them: neither
    the ones of the calculation to the services it is assigned to, nor the
    ones of the services to the calculations that use them in their formula.
    Without them, the services that depend on a service are not found.
    """
    link_calculation_backrefs()


def link_calculation_backrefs():
    """Link the back references between all services and calculations

    The existing ones are dropped first, so that back references to objects
    that do not exist anymore are removed as well.
    """
    logger.info("Linking back references of calculations ...")
    services = map(api.get_object, api.search(
        {"portal_type": "AnalysisService"}, SETUP_CATALOG))
    calculations = map(api.get_object, api.search(
        {"portal_type": "Calculation"}, SETUP_CATALOG))
    for service in services:
        get_backref_storage(service).pop(
            "CalculationDependentServices", None)
    for calculation in calculations:
        get_at_backref_storage(calculation).pop(
            "AnalysisServiceCalculation", None)
    for service in services:
        link_service_calculation_backref(service)
    for calculation in calculations:
        link_dependent_services_backrefs(calculation)
    logger.info("Linking back references of calculations [DONE]")


def link_service_calculation_backref(service):
    """Link the back reference of the calculation to the service it is
    assigned to (relationship `AnalysisServiceCalculation`)
    """
    calculation = service.getCalculation()
    if not calculation:
        return
    field = service.getField("Calculation")
    field.link_reference(calculation, service)


def link_dependent_services_backrefs(calculation):
    """Link the back references of the services the formula of the calculation
    uses to the calculation (relationship `CalculationDependentServices`)
    """
    field = api.get_fields(calculation).get("dependent_services")
    for service in calculation.getDependentServices():
        field.link_backref(service, calculation)


@upgradestep(product, version)
def reindex_setup_searchable_text(tool):
    """Reindex the searchable text of the setup items

    The titles of the calculation, the department, the sample point and the
    sample type an item references were not included, and the ones of
    referenced Dexterity contents were indexed as their representation.
    """
    logger.info("Reindexing the searchable text of the setup items ...")
    reindex_index(SETUP_CATALOG, "listing_searchable_text")
    logger.info("Reindexing the searchable text of the setup items [DONE]")


def take_laboratory_snapshot(tool):
    """Take a snapshot of the Laboratory as the base of its audit log

    The Dexterity Laboratory took no snapshots, and the ones copied from the
    AT Laboratory carry the field names of AT, e.g. `LabURL` for `lab_url`.
    Without a snapshot of the current state, the first edit would show no
    diff at all, or every field twice against the AT names. A Laboratory
    whose last snapshot has the Dexterity fields already is left alone.
    """
    logger.info("Taking a snapshot of the Laboratory ...")
    brains = api.search({"portal_type": "Laboratory"}, SETUP_CATALOG)
    if not brains:
        logger.warning("No Laboratory found, skipping the snapshot")
        return
    laboratory = api.get_object(brains[0])
    if api.is_at_content(laboratory):
        logger.warning("Laboratory is not migrated to Dexterity, skipping")
        return
    last = snap_api.get_last_snapshot(laboratory)
    if last and "lab_url" in last:
        logger.info("Laboratory has a Dexterity snapshot already")
        return
    snap_api.take_snapshot(
        laboratory, comments="Base of the audit log of the Laboratory")
    reindex_auditlog_object(laboratory)
    logger.info("Taking a snapshot of the Laboratory [DONE]")


def index_text_as_unicode(tool):
    """Rewrite the keys of the text indexes that hold byte strings

    The value of an Archetypes accessor is a byte string, the one of a
    Dexterity field is unicode, so an index could end up with keys of both
    types. Comparing them inside a BTree makes Python 2 decode the bytes as
    ascii, which raises on every key that holds a non-ASCII character.

    The documents are in the index already, so the keys are rewritten in
    place, without loading a single object. From there on the index is
    unicode and stays that way, see `senaite.core.catalog.indexable`.

    Every text index that still holds a byte string is rewritten, the plain
    ascii ones included: the wrapper hands out unicode from now on, so an
    index left as byte strings would raise on the first value with an
    umlaut.

    This has to run before the steps that migrate content to Dexterity.
    They reindex what they migrate, and an index that still holds non-ascii
    byte strings raises there, not here. The upgrade to 2.7.0 therefore
    calls it first, and a step of its own runs it for the sites that are
    past that point. Going through the keys of every index takes minutes on
    a large database, so it leaves a mark on the portal and returns right
    away where that mark is set.
    """
    portal = api.get_portal()
    if has_unicode_indexes(portal):
        logger.info("Text indexes are unicode already, skipping")
        return
    for catalog in portal.objectValues():
        if not ISenaiteCatalogObject.providedBy(catalog):
            continue
        for index in get_indexes_with_bytes(catalog):
            logger.info("Rewriting the keys of %s of %s ..." % (
                index, catalog.getId()))
            keys = convert_index_keys_to_unicode(catalog, index)
            logger.info("Rewriting the keys of %s of %s: %s keys [DONE]" % (
                index, catalog.getId(), keys))
    set_unicode_indexes(portal)


def get_indexes_with_bytes(catalog):
    """Returns the ids of the text indexes of the catalog whose keys are
    not safe to compare

    Two of them are not: an index that holds a byte string with a non-ASCII
    character, which raises today, and one that holds both types, where the
    first value with an umlaut lands on the wrong side of the comparison.
    Every index that still holds a byte string is rewritten, the plain ascii
    ones included. Leaving those alone looks cheaper and is a trap: the
    wrapper of `senaite.core.catalog.indexable` hands out unicode, so the
    first value with an umlaut would meet ascii byte strings in the BTree
    and raise.

    The ones the catalog keeps track of its objects with are left out, their
    type is not ours to change. They are the same ones the wrapper of
    `senaite.core.catalog.indexable` keeps its hands off.

    :param catalog: the catalog to look at
    :returns: list of index ids
    """
    indexes = []
    for index in catalog.Indexes.objectValues():
        if index.getId() in STRUCTURAL_NAMES:
            continue
        if index.__class__.__name__ not in TEXT_INDEX_TYPES:
            continue
        if has_bytes_keys(index):
            indexes.append(index.getId())
    return indexes


def has_bytes_keys(index):
    """Whether any key of the index is a byte string

    :param index: the index to look at
    :returns: True when the index has to be rewritten
    """
    for key in getattr(index, "_index", {}).keys():
        if isinstance(key, bytes):
            return True
    return False


def remove_duplicate_uid_catalog_records(tool):
    """Remove the records of a UID in the uid_catalog that do not point to
    its object

    `api.move_object` cataloged every moved object in the uid_catalog
    (#3096). An Archetypes object moved into a container with a temporary
    id, as the migrations to Dexterity do, is temporary for its own
    cataloging, so the record under the temporary path was never removed
    when the container got its final id. The object ended up with two
    records, and `api.get_object_by_uid` no longer found it.

    The record whose path points to the object is kept. When none does,
    all of them are kept and logged. An object whose record was taken over
    by the record of another UID is cataloged again.
    """
    logger.info("Removing duplicate uid_catalog records ...")

    # take a snapshot, the catalog is modified while repairing
    duplicates = get_duplicate_uids(api.get_tool("uid_catalog"))
    logger.info("Found %s UIDs with more than one record" % len(duplicates))

    removed = 0
    for uid in duplicates:
        removed += len(remove_duplicate_uid_catalog_records_of(uid))

    logger.info("Removing duplicate uid_catalog records: %s removed [DONE]"
                % removed)


def reapply_auto_log_off(tool):
    """Re-applies the automatic log-off setting

    The setting is stored as the `timeout` of the plone.session plugin, and
    the edit form of the setup never wrote it there: it stored the value of
    the schema field into the setup object, bypassing the mutator. The two
    have drifted apart on every instance where the setting was changed from
    the setup view since.

    The lifetime of the session is not changed by this step: the value in
    force is the one the plugin holds, and that is the one re-applied. A value
    typed into the setup view that never took effect is replaced by it, so
    that the view displays what the system actually does.
    """
    logger.info("Re-applying the automatic log-off ...")
    setup = api.get_senaite_setup()
    minutes = setup.getAutoLogOff()
    stored = api.to_int(getattr(setup, "auto_log_off", 0), default=0)
    if stored != minutes:
        logger.warn(
            "The automatic log-off of {} minutes from the setup view was "
            "never applied, and is replaced by the {} minutes in force"
            .format(stored, minutes))
    setup.setAutoLogOff(minutes)
    logger.info("Automatic log-off: {} minutes".format(minutes))
    logger.info("Re-applying the automatic log-off [DONE]")
