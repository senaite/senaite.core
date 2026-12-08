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

from AccessControl import ClassSecurityInfo
from Products.Archetypes.public import DisplayList
from Products.CMFCore import permissions
from bika.lims import api
from bika.lims import senaiteMessageFactory as _
from bika.lims.interfaces import IAnalysisRequest
from bika.lims.interfaces import IDeactivable
from bika.lims.interfaces import IDuplicateAnalysis
from bika.lims.interfaces import IReferenceAnalysis
from bika.lims.interfaces import IReferenceSample
from bika.lims.interfaces import IRoutineAnalysis
from bika.lims.interfaces.analysis import IRequestAnalysis
from bika.lims.utils import to_int
from bika.lims.utils.analysis import create_duplicate
from bika.lims.utils.analysis import create_reference_analysis
from bika.lims.workflow import doActionFor
from bika.lims.workflow import isTransitionAllowed
from bika.lims.workflow.analysis.events import reindex_request
from plone.autoform import directives
from plone.supermodel import model
from senaite.core import logger
from senaite.core.catalog import ANALYSIS_CATALOG
from senaite.core.catalog import SAMPLE_CATALOG
from senaite.core.catalog import SENAITE_CATALOG
from senaite.core.catalog import SETUP_CATALOG
from senaite.core.catalog import WORKSHEET_CATALOG
from senaite.core.content.base import Container
from senaite.core.config.worksheet import DEFAULT_WORKSHEET_LAYOUT
from senaite.core.schema import UIDReferenceField
from senaite.core.schema.fields import DataGridField
from senaite.core.schema.fields import DataGridRow
from senaite.core.schema import TextLineField
from senaite.core.schema.remarksfield import RemarksField
from senaite.core.z3cform.widgets.remarks import RemarksWidget
from senaite.core.interfaces import IWorksheet
from senaite.core.interfaces import IWorksheetLayouts
from zope import schema
from zope.component import getUtilitiesFor
from zope.deprecation.deprecation import deprecate
from zope.interface import Interface
from zope.interface import implementer

ALL_ANALYSES_TYPES = "all"
ALLOWED_ANALYSES_TYPES = ["a", "b", "c", "d"]


def get_sample_id(analysis):
    """Returns the ID of the sample the analysis passed-in belongs to

    Supports both catalog brains and objects, so the sample can be resolved
    without waking up the analysis object when a brain is passed-in.

    Note `getRequestID` is only available for analyses that belong to a sample,
    those that implement `IRequestAnalysis` (routine analyses and duplicates),
    but not for reference analyses. Returns None when the sample cannot be
    resolved, so this function is safe for any type of analysis.

    :param analysis: analysis object or catalog brain
    :returns: the ID of the sample the analysis belongs to, or None
    """
    sample_id = getattr(analysis, "getRequestID", None)
    if callable(sample_id):
        # an object was passed-in, not a catalog brain
        sample_id = sample_id()
    # might be Missing.Value when the brain of an analysis without sample is
    # passed-in, cause the metadata column is shared by all analysis types
    return sample_id or None


def get_worksheet_layouts():
    """Getting additional layouts for Worksheet
    """
    layouts = []
    for name, utility in getUtilitiesFor(IWorksheetLayouts):
        [layouts.append(layout) for layout in utility.getResultLayouts()]

    return DisplayList(tuple(layouts))


class IWorksheetLayoutSchema(Interface):
    """Schema for worksheet layout
    """

    position = schema.Int(
        title=_(
            u"title_worksheet_layout_position",
            default=u"Position"
        ),
        required=False,
        default=1,
    )

    type = schema.Choice(
        title=_(
            u"title_worksheet_layout_analysis_type",
            default=u"Analysis Type"
        ),
        source="senaite.core.vocabularies.analysis_types",
        required=False,
        default=u"a",
    )

    container_uid = UIDReferenceField(
        title=_(
            u"title_worksheet_layout_container",
            default=u"Container"
        ),
        allowed_types=("ReferenceSample", "AnalysisRequest",),
        multi_valued=False,
        required=False,
    )

    analysis_uid = UIDReferenceField(
        title=_(
            u"title_worksheet_layout_analysis",
            default=u"Analysis"
        ),
        allowed_types=("Analysis", "DuplicateAnalysis", "ReferenceAnalysis",
                       "RejectAnalysis"),
        multi_valued=False,
        required=False,
    )


class IWorksheetSchema(model.Schema):
    """Worksheet schema interface
    """

    directives.omitted("title")
    title = TextLineField(
        title=_(
            u"title_worksheet_title",
            default=u"Name"
        ),
        required=True,
    )

    directives.omitted("description")
    description = schema.Text(
        title=_(
            u"title_worksheet_description",
            default=u"Description"
        ),
        required=False,
    )

    worksheet_template = UIDReferenceField(
        title=_(
            u"title_worksheet_worksheettemplate",
            default=u"Worksheet Template"
        ),
        allowed_types=("WorksheetTemplate",),
        multi_valued=False,
        required=False,
    )

    layout_view = DataGridField(
        title=_(
            u"title_worksheet_layout",
            default=u"Layout"
        ),
        value_type=DataGridRow(schema=IWorksheetLayoutSchema),
        default=[],
        required=False,
    )

    # all layout info lives in Layout; Analyses is used for back references.
    analyses = UIDReferenceField(
        title=_(
            u"title_worksheet_analyses",
            default=u"Analyses"
        ),
        allowed_types=("Analysis", "DuplicateAnalysis", "ReferenceAnalysis",),
        relationship="WorksheetAnalysis",
        multi_valued=True,
        required=True,
    )

    method = UIDReferenceField(
        title=_(
            u"title_worksheet_method",
            default=u"Method"
        ),
        allowed_types=("Method",),
        vocabulary="senaite.core.vocabularies.available_methods",
        multi_valued=False,
        required=False,
    )

    analyst = TextLineField(
        title=_(
            u"title_worksheet_analyst",
            default=u"Analyst"
        ),
        required=False,
        default=u""
    )

    # TODO Remove. Instruments must be assigned directly to each analysis.
    instrument = UIDReferenceField(
        title=_(
            u"title_worksheet_instrument",
            default=u"Instrument"
        ),
        allowed_types=("Instrument",),
        vocabulary="senaite.core.vocabularies.available_instruments",
        multi_valued=False,
        required=False,
    )

    directives.widget("remarks", RemarksWidget)
    remarks = RemarksField(
        title=_(
            u"title_worksheet_remarks",
            default=u"Remarks",
        ),
        required=False,
    )

    results_layout = schema.Choice(
        title=_(
            u"title_worksheet_results_layout",
            default=u"Results Layout"
        ),
        vocabulary="senaite.core.vocabularies.worksheet_layout",
        required=False,
        default=DEFAULT_WORKSHEET_LAYOUT,
    )


@implementer(IWorksheet, IWorksheetSchema, IDeactivable)
class Worksheet(Container):
    """Worksheet type
    """
    # Catalogs where this type will be catalogued
    _catalogs = [WORKSHEET_CATALOG]

    security = ClassSecurityInfo()

    @security.protected(permissions.View)
    def Title(self):
        accessor = self.accessor("title")
        title = accessor(self)
        if not title:
            title = api.get_id(self)
            mutator = self.mutator("title")
            mutator(self, title)
        return title

    @security.protected(permissions.View)
    def getWorksheetTemplate(self):
        accessor = self.accessor("worksheet_template")
        return accessor(self)

    @security.protected(permissions.View)
    def getRawWorksheetTemplate(self):
        accessor = self.accessor("worksheet_template", raw=True)
        return accessor(self)

    @security.protected(permissions.ModifyPortalContent)
    def setWorksheetTemplate(self, value):
        mutator = self.mutator("worksheet_template")
        mutator(self, value)

    # BBB: AT schema field property
    WorksheetTemplate = property(getWorksheetTemplate, setWorksheetTemplate)

    @security.protected(permissions.View)
    def getLayoutView(self):
        accessor = self.accessor("layout_view")
        return accessor(self)

    @security.protected(permissions.ModifyPortalContent)
    def setLayoutView(self, value):
        sorted_layout = sorted(value, key=lambda k: k["position"])
        mutator = self.mutator("layout_view")
        mutator(self, sorted_layout)

    # BBB: AT schema field property
    Layout = property(getLayoutView, setLayoutView)

    @security.protected(permissions.View)
    def getAnalyses(self):
        accessor = self.accessor("analyses")
        return accessor(self)

    @security.protected(permissions.View)
    def getRawAnalyses(self):
        """Return the UIDs of Analyses objects assigned, if any
        :returns: a list of UIDs
        :rtype: list
        """
        accessor = self.accessor("analyses", raw=True)
        return accessor(self)

    @security.protected(permissions.ModifyPortalContent)
    def setAnalyses(self, value):
        mutator = self.mutator("analyses")
        mutator(self, value)

    # BBB: AT schema field property
    Analyses = property(getAnalyses, setAnalyses)

    @security.protected(permissions.View)
    def getAnalyst(self):
        accessor = self.accessor("analyst")
        return accessor(self)

    @security.protected(permissions.ModifyPortalContent)
    def setAnalyst(self, value):
        for analysis in self.getAnalyses():
            analysis.setAnalyst(value)
        mutator = self.mutator("analyst")
        mutator(self, value)
        self.reindexObject()

    # BBB: AT schema field property
    Analyst = property(getAnalyst, setAnalyst)

    @security.protected(permissions.View)
    def getMethod(self):
        accessor = self.accessor("method")
        return accessor(self)

    @security.protected(permissions.ModifyPortalContent)
    def setMethod(self, value, override_analyses=False):
        """Sets the specified method to the Analyses from the
        Worksheet. Only sets the method if the Analysis
        allows to keep the integrity.
        If an analysis has already been assigned to a method, it won't
        be overriden. Returns the number of analyses affected.
        """
        analyses = [an for an in self.getAnalyses()
                    if (not an.getMethod() or
                        not an.getInstrument() or
                        override_analyses) and an.isMethodAllowed(value)]
        total = 0
        for an in analyses:
            success = False
            if an.isMethodAllowed(value):
                success = an.setMethod(value)
            if success is True:
                total += 1

        mutator = self.mutator("method")
        mutator(self, value)
        return total

    # BBB: AT schema field property
    Method = property(getMethod, setMethod)

    @security.protected(permissions.View)
    def getInstrument(self):
        accessor = self.accessor("instrument")
        return accessor(self)

    @security.protected(permissions.ModifyPortalContent)
    def setInstrument(self, instrument, override_analyses=False):
        """Assigns the specified analytical instrument to the analyses in this
        worksheet that are compatible with the instrument. The system will
        attempt to assign the first method supported by the instrument that is
        also compatible with each analysis.

        By default, the instrument and method assigned to the analysis won't be
        replaced unless the analysis does not have an instrument assigned yet
        or the parameter override_analyses is set to True. Analyses that are
        incompatible with the specified instrument will remain unchanged.
        """
        analyses = self.getAnalyses()
        instrument = api.get_object(instrument, default=None)

        # find out the methods supported by the instrument, if any
        supported_methods = instrument.getRawMethods() if instrument else []

        total = 0
        for an in analyses:

            if not override_analyses and an.getRawInstrument():
                # skip, no overwrite analysis if an instrument is set
                continue

            if not an.isInstrumentAllowed(instrument):
                # skip, instrument cannot run this analysis
                continue

            # assign the instrument
            an.setInstrument(instrument)
            total += 1

            if an.getRawMethod() in supported_methods:
                # the analysis method is supported by this instrument
                continue

            # reset and try to assign the first supported method
            allowed = an.getRawAllowedMethods()
            methods = list(filter(lambda m: m in allowed, supported_methods))
            method = methods[0] if methods else None
            an.setMethod(method)

        mutator = self.mutator("instrument")
        mutator(self, instrument)
        return total

    # BBB: AT schema field property
    Instrument = property(getInstrument, setInstrument)

    @security.protected(permissions.View)
    def getRemarks(self):
        accessor = self.accessor("remarks")
        return accessor(self)

    @security.protected(permissions.ModifyPortalContent)
    def setRemarks(self, value):
        mutator = self.mutator("remarks")
        mutator(self, value)

    # BBB: AT schema field property
    Remarks = property(getRemarks, setRemarks)

    @security.protected(permissions.View)
    def getResultsLayout(self):
        accessor = self.accessor("results_layout")
        return accessor(self)

    @security.protected(permissions.ModifyPortalContent)
    def setResultsLayout(self, value):
        mutator = self.mutator("results_layout")
        mutator(self, value)

    # BBB: AT schema field property
    ResultsLayout = property(getResultsLayout, setResultsLayout)

    def addAnalyses(self, analyses):
        """Adds a collection of analyses to the Worksheet at once
        """
        for analysis in analyses:
            self.addAnalysis(api.get_object(analysis), reindex=False)

        # reindex this worksheet once, after all the analyses are added
        self.reindexObject()

    def addAnalysis(self, analysis, position=None, reindex=True):
        """- add the analysis to self.Analyses().
           - position is overruled if a slot for this analysis' parent exists
           - if position is None, next available pos is used.

        :param analysis: the analysis to add
        :param position: the slot where the analysis has to be added
        :param reindex: whether to reindex this worksheet after the analysis is
            added. Set it to False when adding analyses in bulk and reindex the
            worksheet once, after all of them are added
        """
        uid = api.get_uid(analysis)

        # Cannot add an analysis if not open, unless a retest
        if api.get_review_status(self) not in ["open", "to_be_verified"]:
            retracted_uid = analysis.getRawRetestOf()
            if retracted_uid not in self.getRawAnalyses():
                return

        # Cannot add an analysis that is assigned already
        if analysis.getWorksheet():
            return

        # Just in case. Note we deal with UIDs here, so we do not need to wake
        # up all the analyses assigned to this worksheet
        uids = self.getRawAnalyses()
        if uid in uids:
            uids = filter(lambda u: u != uid, uids)
            self.setAnalyses(uids)
            # ???
            # self.updateLayout()

        # Cannot add an analysis if the assign transition is not possible
        # We need to bypass the guard's check for current context!
        api.get_request().set("ws_uid", api.get_uid(self))
        if not isTransitionAllowed(analysis, "assign"):
            return

        # Assign the instrument from the worksheet to the analysis, if possible
        instrument = self.getInstrument()
        if instrument and analysis.isInstrumentAllowed(instrument):
            # TODO Analysis Instrument + Method assignment
            methods = instrument.getMethods()
            if methods:
                # Set the first method assigned to the selected instrument
                analysis.setMethod(methods[0])
            analysis.setInstrument(instrument)
        elif not instrument:
            # If the ws doesn't have an instrument try to set the method
            method = self.getMethod()
            if method and analysis.isMethodAllowed(method):
                analysis.setMethod(method)

        # Assign the worksheet's analyst to the analysis
        # https://github.com/senaite/senaite.core/issues/1409
        analysis.setAnalyst(self.getAnalyst())

        # Transition analysis to "assigned"
        doActionFor(analysis, "assign")
        self.setAnalyses(uids + [uid])
        self.addToLayout(analysis, position)

        # Reindex the sample the analysis belongs to (and its ancestors). Note
        # `assigned_state` relies on the worksheet of the analysis, so this
        # has to be done once the analysis has been added to this worksheet
        reindex_request(analysis, idxs=["assigned_state"])

        # Try to rollback the worksheet to prevent inconsistencies
        self.rollback_to_open()

        # Reindex Analysis
        analysis.reindexObject()

        # Reindex Worksheet
        if reindex:
            self.reindexObject()

    def can_add_qc_analyses(self):
        """Returns whether blanks, controls and duplicates can be added

        A worksheet whose results are all submitted goes to "to_be_verified"
        on its own. Adding a reference or duplicate analysis there reopens it,
        the same way adding a routine analysis does
        """
        state = api.get_workflow_status_of(self)
        return state in ["open", "to_be_verified"]

    def rollback_to_open(self):
        """Transitions the worksheet back to "open" unless it is open already
        """
        if api.get_review_status(self) != "open":
            doActionFor(self, "rollback_to_open")

    def removeAnalysis(self, analysis):
        """Unassigns the analysis passed in from the worksheet.
        Delegates to 'unassign' transition for the analysis passed in
        """
        # We need to bypass the guard's check for current context!
        api.get_request().set("ws_uid", api.get_uid(self))
        if analysis.getWorksheet() == self:
            doActionFor(analysis, "unassign")

    def addReferenceAnalyses(self, reference, services, slot=None,
                             reindex=True):
        """ Creates and add reference analyses to the slot by using the
        reference sample and service uids passed in.
        If no destination slot is defined, the most suitable slot will be used,
        typically a new slot at the end of the worksheet will be added.
        :param reference: reference sample to which ref analyses belong
        :param service_uids: he uid of the services to create analyses from
        :param slot: slot where reference analyses must be stored
        :param reindex: whether to reindex this worksheet once the reference
            analyses are added. Set it to False when the caller reindexes the
            worksheet afterwards
        :return: the list of reference analyses added
        """
        service_uids = list()
        for service in services:
            if api.is_uid(service):
                service_uids.append(service)
            else:
                service_uids.append(api.get_uid(service))
        service_uids = list(set(service_uids))

        # Reference analyses can only be added while results are entered
        if not self.can_add_qc_analyses():
            return []

        slot_to = to_int(slot)
        if slot_to < 0:
            return []

        if not slot_to:
            # Find the suitable slot to add these references
            slot_to = self.get_suitable_slot_for_reference(reference)
            return self.addReferenceAnalyses(reference, service_uids, slot_to,
                                             reindex=reindex)

        processed = list()
        for analysis in self.get_analyses_at(slot_to):
            if api.get_review_status(analysis) != "retracted":
                service = analysis.getAnalysisService()
                processed.append(api.get_uid(service))
        query = dict(portal_type="AnalysisService", UID=service_uids,
                     sort_on="sortable_title")
        services = filter(lambda s: api.get_uid(s) not in processed,
                          api.search(query, SETUP_CATALOG))

        # Ref analyses from the same slot must have the same group id
        ref_gid = self.nextRefAnalysesGroupID(reference)
        ref_analyses = list()
        for service in services:
            service_obj = api.get_object(service)
            ref_analysis = self.add_reference_analysis(
                reference, service_obj, slot_to, ref_gid, reindex=False)
            if not ref_analysis:
                continue
            ref_analyses.append(ref_analysis)

        if ref_analyses:
            # the worksheet has results to enter again
            self.rollback_to_open()

        if reindex and ref_analyses:
            # reindex this worksheet once, after all the analyses are added
            self.reindexObject()

        return ref_analyses

    def add_reference_analysis(self, reference, service, slot, ref_gid=None,
                               reindex=True):
        """
        Creates a reference analysis in the destination slot (dest_slot) passed
        in, by using the reference and service_uid. If the analysis
        passed in is not an IReferenceSample or has dependent services, returns
        None. If no reference analyses group id (ref_gid) is set,
        the value will be generated automatically.
        :param reference: reference sample to create an analysis from
        :param service: the service object to create an analysis from
        :param slot: slot where the reference analysis must be stored
        :param ref_gid: the reference analyses group id to be set
        :param reindex: whether to refresh all the metadata of this worksheet
            after the reference analysis is added. Set it to False when adding
            reference analyses in bulk and reindex the worksheet once, after
            all of them are added
        :return: the reference analysis or None
        """
        if not reference or not service:
            return None

        if not IReferenceSample.providedBy(reference):
            logger.warning("Cannot create reference analysis from a non "
                           "reference sample: {}".format(reference.getId()))
            return None

        calc = service.getCalculation()
        if calc and calc.getDependentServices():
            logger.warning("Cannot create reference analyses with dependent"
                           "services: {}".format(service.getId()))
            return None

        # Create the reference analysis
        gid = ref_gid and ref_gid or self.nextRefAnalysesGroupID(reference)
        values = {"ReferenceAnalysesGroupID": gid, "Worksheet": self}
        ref_analysis = create_reference_analysis(reference, service, **values)

        # Add the reference analysis into the worksheet. Note we deal with UIDs
        # here, so we do not need to wake up all the analyses assigned
        self.setAnalyses(self.getRawAnalyses() + [api.get_uid(ref_analysis)])
        self.addToLayout(ref_analysis, slot)

        # TODO This shuldn't be necessary, but `getWorksheetUID` relies on
        #      backreference, while it should be the other way round.
        #      `getAnalyst` is affected as well, because in turn, it relies
        #      on `getWorksheet` to get the assigned analyst.
        ref_analysis.reindexObject(idxs=[
            "getWorksheetUID",
            "getAnalyst",
            "getReferenceAnalysesGroupID",  # used in `nextRefAnalysesGroupID`
        ])

        # Reindex
        if reindex:
            # Note this refreshes all the metadata of this worksheet as well,
            # cause `reindexObject` restricts the indexes, but not the columns
            self.reindexObject(idxs=["getAnalysesUIDs"])
        else:
            # Keep the analyses UIDs in sync only. The rest of the metadata is
            # refreshed when the caller reindexes this worksheet, once all the
            # analyses are added
            api.reindex(self, idxs=["getAnalysesUIDs"],
                        cols=["getAnalysesUIDs"])

        return ref_analysis

    def nextRefAnalysesGroupID(self, reference):
        """ Returns the next ReferenceAnalysesGroupID for the given reference
            sample. Gets the last reference analysis registered in the system
            for the specified reference sample and increments in one unit the
            suffix.
        """
        # TODO This hurts my eyes, @xispa cleanup this RefAnalysesGroupID asap
        prefix = reference.id + "-"
        if not IReferenceSample.providedBy(reference):
            # Not a ReferenceSample, so this is a duplicate
            prefix = reference.id + "-D"

        # Search for the group IDs in use for this reference sample. Note we
        # rely on a catalog search here, and not on the unique values of the
        # index, cause the latter bypasses the indexing queue and therefore it
        # does not see the reference analyses created within this transaction.
        # Note as well that ":" is the character that comes right after "9", so
        # the range covers all the group IDs made of this prefix and digits
        query = {
            "getReferenceAnalysesGroupID": {
                "query": [prefix, prefix + ":"],
                "range": "min:max",
            },
        }
        brains = api.search(query, ANALYSIS_CATALOG)
        ids = set([brain.getReferenceAnalysesGroupID for brain in brains])
        rr = re.compile("^" + prefix + r"[\d+]+$")
        ids = [int(i.split(prefix)[1]) for i in ids if i and rr.match(i)]
        ids.sort()
        _id = ids[-1] if ids else 0
        suffix = str(_id + 1).zfill(int(3))
        if not IReferenceSample.providedBy(reference):
            # Not a ReferenceSample, so this is a duplicate
            suffix = str(_id + 1).zfill(2)
        return "%s%s" % (prefix, suffix)

    def addDuplicateAnalyses(self, src_slot, dest_slot=None, reindex=True):
        """ Creates and add duplicate analyses from the src_slot to
        the dest_slot. If no destination slot is defined, the most suitable
        slot will be used, typically a new slot at the end of
        the worksheet will be added.
        :param src_slot: slot that contains the analyses to duplicate
        :param dest_slot: slot where the duplicate analyses must be stored
        :param reindex: whether to reindex this worksheet once the duplicate
            analyses are added. Set it to False when the caller reindexes the
            worksheet afterwards
        :return: the list of duplicate analyses added
        """
        # Duplicate analyses can only be added while results are entered
        if not self.can_add_qc_analyses():
            return []

        slot_from = to_int(src_slot, 0)
        if slot_from < 1:
            return []

        slot_to = to_int(dest_slot, 0)
        if slot_to < 0:
            return []

        if not slot_to:
            # Find the suitable slot to add these duplicates
            slot_to = self.get_suitable_slot_for_duplicate(slot_from)
            return self.addDuplicateAnalyses(src_slot, slot_to,
                                             reindex=reindex)

        processed = map(lambda an: api.get_uid(an.getAnalysis()),
                        self.get_analyses_at(slot_to))
        src_analyses = list()
        for analysis in self.get_analyses_at(slot_from):
            if api.get_uid(analysis) in processed:
                if api.get_workflow_status_of(analysis) != "retracted":
                    continue
            src_analyses.append(analysis)
        ref_gid = None
        duplicates = list()
        for analysis in src_analyses:
            duplicate = self.add_duplicate_analysis(analysis, slot_to,
                                                    reindex=False)
            if not duplicate:
                continue
            # All duplicates from the same slot must have the same group id
            ref_gid = ref_gid or duplicate.getReferenceAnalysesGroupID()
            duplicates.append(duplicate)

        if duplicates:
            # the worksheet has results to enter again
            self.rollback_to_open()

        if reindex and duplicates:
            # reindex this worksheet once, after all the analyses are added
            # Note duplicates are created inside this worksheet, so Dexterity's
            # `reindexOnModify` subscriber reindexes it on every duplicate
            # created, making this call redundant at the moment. We keep it
            # anyway, so the record of this worksheet does not depend on an
            # event fired somewhere else
            self.reindexObject()

        return duplicates

    def add_duplicate_analysis(self, src_analysis, destination_slot,
                               reindex=True):
        """
        Creates a duplicate of the src_analysis passed in. If the analysis
        passed in is not an IRoutineAnalysis, is retracted or has dependent
        services, returns None.If no reference analyses group id (ref_gid) is
        set, the value will be generated automatically.
        :param src_analysis: analysis to create a duplicate from
        :param destination_slot: slot where duplicate analysis must be stored
        :param reindex: whether to refresh all the metadata of this worksheet
            after the duplicate is added. Set it to False when adding duplicate
            analyses in bulk and reindex the worksheet once, after all of them
            are added
        :return: the duplicate analysis or None
        """
        if not src_analysis:
            return None

        if not IRoutineAnalysis.providedBy(src_analysis):
            logger.warning("Cannot create duplicate analysis from a non "
                           "routine analysis: {}".format(src_analysis.getId()))
            return None

        if api.get_review_status(src_analysis) == "retracted":
            logger.warning("Cannot create duplicate analysis from a retracted"
                           "analysis: {}".format(src_analysis.getId()))
            return None

        # TODO Workflow - Duplicate Analyses - Consider duplicates with deps
        # Removing this check from here and ensuring that duplicate.getSiblings
        # returns the analyses sorted by priority (duplicates from same
        # AR > routine analyses from same AR > duplicates from same WS >
        # routine analyses from same WS) should be almost enough
        calc = src_analysis.getCalculation()
        if calc and calc.getDependentServices():
            logger.warning("Cannot create duplicate analysis from an"
                           "analysis with dependent services: {}"
                           .format(src_analysis.getId()))
            return None

        # Create the duplicate
        duplicate = create_duplicate(src_analysis)

        # Add the duplicate into the worksheet. Note we deal with UIDs here,
        # so we do not need to wake up all the analyses assigned
        self.addToLayout(duplicate, destination_slot)
        self.setAnalyses(self.getRawAnalyses() + [api.get_uid(duplicate)])

        # TODO This shuldn't be necessary, but `getWorksheetUID` relies on
        #      backreference, while it should be the other way round.
        #      `getAnalyst` is affected as well, because in turn, it relies
        #      on `getWorksheet` to get the assigned analyst.
        duplicate.reindexObject(idxs=["getWorksheetUID", "getAnalyst"])

        # Reindex
        if reindex:
            # Note this refreshes all the metadata of this worksheet as well,
            # cause `reindexObject` restricts the indexes, but not the columns
            self.reindexObject(idxs=["getAnalysesUIDs"])
        else:
            # Keep the analyses UIDs in sync only. The rest of the metadata is
            # refreshed when the caller reindexes this worksheet, once all the
            # analyses are added
            api.reindex(self, idxs=["getAnalysesUIDs"],
                        cols=["getAnalysesUIDs"])

        return duplicate

    def get_suitable_slot_for_duplicate(self, src_slot):
        """Returns the suitable position for a duplicate analysis, taking into
        account if there is a WorksheetTemplate assigned to this worksheet.

        By default, returns a new slot at the end of the worksheet unless there
        is a slot defined for a duplicate of the src_slot in the worksheet
        template layout not yet used.

        :param src_slot:
        :return: suitable slot position for a duplicate of src_slot
        """
        slot_from = to_int(src_slot, 0)
        if slot_from < 1:
            return -1

        # Are the analyses from src_slot suitable for duplicates creation?
        container = self.get_container_at(slot_from)
        if not container or not IAnalysisRequest.providedBy(container):
            # We cannot create duplicates from analyses other than
            # routine ones, those that belong to an Analysis Request.
            return -1

        occupied = self.get_slot_positions(type="all")
        wst = self.getWorksheetTemplate()
        if not wst:
            # No worksheet template assigned, add a new slot at the end of
            # the worksheet with the duplicate there
            slot_to = max(occupied) + 1
            return slot_to

        # If there is a match with the layout defined in the Worksheet
        # Template, use that slot instead of adding a new one at the end of
        # the worksheet
        layout = wst.getTemplateLayout()
        for pos in layout:
            if pos["type"] != "d" or to_int(pos["dup"]) != slot_from:
                continue
            slot_to = int(pos["pos"])
            if slot_to in occupied:
                # Not an empty slot
                continue

            # This slot is empty, use it instead of adding a new
            # slot at the end of the worksheet
            return slot_to

        # Add a new slot at the end of the worksheet, but take into account
        # that a worksheet template is assigned, so we need to take care to
        # not override slots defined by its layout
        occupied.append(len(layout))
        slot_to = max(occupied) + 1
        return slot_to

    def get_suitable_slot_for_reference(self, reference):
        """Returns the suitable position for reference analyses, taking into
        account if there is a WorksheetTemplate assigned to this worksheet.

        By default, returns a new slot at the end of the worksheet unless there
        is a slot defined for a reference of the same type (blank or control)
        in the worksheet template's layout that hasn't been used yet.

        :param reference: ReferenceSample the analyses will be created from
        :return: suitable slot position for reference analyses
        """
        if not IReferenceSample.providedBy(reference):
            return -1

        occupied = self.get_slot_positions(type="all") or [0]
        wst = self.getWorksheetTemplate()
        if not wst:
            # No worksheet template assigned, add a new slot at the end of the
            # worksheet with the reference analyses there
            slot_to = max(occupied) + 1
            return slot_to

        # If there is a match with the layout defined in
        # the Worksheet Template, use that slot instead of adding
        # a new one at the end of the worksheet
        slot_type = reference.getBlank() and "b" or "c"
        layout = wst.getTemplateLayout()

        for pos in layout:
            if pos["type"] != slot_type:
                continue
            slot_to = int(pos["pos"])
            if slot_to in occupied:
                # Not an empty slot
                continue

            # This slot is empty, use it instead of adding a new slot at
            # the end of the worksheet
            return slot_to

        # Add a new slot at the end of the worksheet, but take into account
        # that a worksheet template is assigned, so we need to take care to
        # not override slots defined by its layout
        occupied.append(len(layout))
        slot_to = max(occupied) + 1
        return slot_to

    def get_duplicates_for(self, analysis):
        """Returns the duplicates from the current worksheet that were created
        by using the analysis passed in as the source

        :param analysis: routine analyses used as the source for the duplicates
        :return: a list of duplicates generated from the analysis passed in
        """
        if not analysis:
            return list()
        uid = api.get_uid(analysis)
        return filter(lambda dup: api.get_uid(dup.getAnalysis()) == uid,
                      self.getDuplicateAnalyses())

    def get_analyses_at(self, slot):
        """Returns the list of analyses assigned to the slot passed in,
        sorted by the positions they have within the slot.

        :param slot: the slot where the analyses are located
        :type slot: int
        :return: a list of analyses
        """

        # ensure we have an integer
        slot = to_int(slot)

        if slot < 1:
            return list()

        analyses = list()
        layout = self.getLayoutView()

        for pos in layout:
            layout_slot = to_int(pos["position"])
            uid = pos["analysis_uid"]
            if layout_slot != slot or not uid:
                continue
            analyses.append(api.get_object_by_uid(uid))

        return analyses

    def get_container_at(self, slot):
        """Returns the container object assigned to the slot passed in

        :param slot: the slot where the analyses are located
        :type slot: int
        :return: the container (analysis request, reference sample, etc.)
        """

        # ensure we have an integer
        slot = to_int(slot)

        if slot < 1:
            return None

        layout = self.getLayoutView()

        for pos in layout:
            layout_slot = to_int(pos["position"])
            uid = pos["container_uid"]
            if layout_slot != slot or not uid:
                continue
            return api.get_object_by_uid(uid)

        return None

    def get_slot_positions(self, type="a"):
        """Returns a list with the slots occupied for the type passed in.

        Allowed type of analyses are:

            'a'   (routine analysis)
            'b'   (blank analysis)
            'c'   (control)
            'd'   (duplicate)
            'all' (all analyses)

        :param type: type of the analysis
        :return: list of slot positions
        """
        if type not in ALLOWED_ANALYSES_TYPES and type != ALL_ANALYSES_TYPES:
            return list()

        layout = self.getLayoutView()
        slots = list()

        for pos in layout:
            if type != ALL_ANALYSES_TYPES and pos["type"] != type:
                continue
            slots.append(to_int(pos["position"]))

        # return a unique list of sorted slot positions
        return sorted(set(slots))

    def get_slot_position(self, container, type="a"):
        """Returns the slot where the analyses from the type and
        container passed in are located within the worksheet.

        :param container: the container in which the analyses are grouped
        :param type: type of the analysis
        :return: the slot position
        :rtype: int
        """
        if not container or type not in ALLOWED_ANALYSES_TYPES:
            return None
        uid = api.get_uid(container)
        layout = self.getLayoutView()

        for pos in layout:
            if pos["type"] != type or pos["container_uid"] != uid:
                continue
            return to_int(pos["position"])
        return None

    def get_analysis_type(self, instance):
        """Returns the string used in slots to differentiate amongst analysis
        types
        """
        if IDuplicateAnalysis.providedBy(instance):
            return "d"
        elif IReferenceAnalysis.providedBy(instance):
            return instance.getReferenceType()
        elif IRoutineAnalysis.providedBy(instance):
            return "a"
        return None

    def get_container_for(self, instance):
        """Returns the container id used in slots to group analyses
        """
        if IReferenceAnalysis.providedBy(instance):
            return api.get_uid(instance.getSample())
        return instance.getRequestUID()

    def get_slot_position_for(self, instance):
        """Returns the slot where the instance passed in is located.
        If not found, returns None
        """
        uid = api.get_uid(instance)
        slot = filter(lambda s: s["analysis_uid"] == uid, self.getLayoutView())
        if not slot:
            return None
        return to_int(slot[0]["position"])

    def resolve_available_slots(self, worksheet_template, type="a"):
        """Returns the available slots from the current worksheet that fits
        with the layout defined in the worksheet_template and type of analysis
        passed in.

        Allowed type of analyses are:

            'a' (routine analysis)
            'b' (blank analysis)
            'c' (control)
            'd' (duplicate)

        :param worksheet_template: the worksheet template to match against
        :param type: type of analyses to restrict that suit with the slots
        :return: a list of slots positions
        """
        if not worksheet_template or type not in ALLOWED_ANALYSES_TYPES:
            return list()

        ws_slots = self.get_slot_positions(type)
        layout = worksheet_template.getTemplateLayout()
        slots = list()

        for row in layout:
            # skip rows that do not match with the given type
            if row["type"] != type:
                continue

            slot = to_int(row["pos"])

            if slot in ws_slots:
                # We only want those that are empty
                continue

            slots.append(slot)
        return slots

    def get_containers_slots(self):
        """Returns a list of tuple (container_uid, slot)
        """
        layout = self.getLayoutView()
        return map(lambda lo: (lo["container_uid"], to_int(lo["position"])),
                   layout)

    def _apply_worksheet_template_routine_analyses(self, wst, analyses=None):
        """Add routine analyses to worksheet according to
        the worksheet template layout passed in w/o overwriting slots
        that are already filled.

        If the template passed in has an instrument assigned, only those
        routine analyses that allows the instrument will be added.

        If the template passed in has a method assigned, only those routine
        analyses that allows the method will be added

        :param wst: worksheet template used as the layout
        :param analyses: list of analyses
        :returns: None
        """
        # Get the services from the Worksheet Template
        service_uids = wst.getRawServices()
        if not service_uids:
            # No service uids assigned to this Worksheet Template, skip
            logger.warn("Worksheet Template {} has no services assigned"
                        .format(api.get_path(wst)))
            return

        if analyses is None:
            # Search for unassigned analyses
            query = {
                "portal_type": "Analysis",
                "getServiceUID": service_uids,
                "review_state": "unassigned",
                "sort_on": "getPrioritySortkey"
            }
            analyses = api.search(query, ANALYSIS_CATALOG)
            if not analyses:
                return
        else:
            assignable_analyses = []
            # filter assigned analyses and those that do not belong to the WST
            for analysis in analyses:
                analysis = api.get_object(analysis)
                # analysis must be unassigned
                if analysis.getWorksheetUID():
                    continue
                service_uid = analysis.getRawAnalysisService()
                # analysis must belong to the services of the WST
                if service_uid not in service_uids:
                    continue
                assignable_analyses.append(analysis)
            analyses = assignable_analyses

        # Available slots for routine analyses
        available_slots = self.resolve_available_slots(wst, "a")
        available_slots.sort(reverse=True)

        # If there is an instrument assigned to this Worksheet Template, take
        # only the analyses that allow this instrument into consideration.
        instrument = wst.getRawInstrument()

        # If there is method assigned to the Worksheet Template, take only the
        # analyses that allow this method into consideration.
        method = wst.getRawRestrictToMethod()

        # Map existing sample uids with slots
        samples_slots = dict(self.get_containers_slots())

        # Sample IDs that have a slot assigned in this worksheet. This allows
        # us to discard analyses that cannot be assigned (no slot left for
        # their sample) without waking up the object first
        slotted_ids = self.get_slotted_sample_ids(samples_slots.keys())

        new_analyses = []

        for analysis in analyses:
            sample_id = get_sample_id(analysis)

            if not available_slots and sample_id not in slotted_ids:
                # No slot left and this sample has no slot assigned. Maybe next
                # analysis is from a sample with a slot assigned, but there is
                # no need to wake this analysis up
                continue

            analysis = api.get_object(analysis)

            if instrument and not analysis.isInstrumentAllowed(instrument):
                # WST's Instrument does not supports this analysis
                continue

            if method and not analysis.isMethodAllowed(method):
                # WST's method does not supports this analysis
                continue

            # Get the slot where analyses from this sample are located
            sample_uid = analysis.getRequestUID()
            slot = samples_slots.get(sample_uid)
            if not slot:
                if len(available_slots) == 0:
                    # Maybe next analysis is from a sample with a slot assigned
                    continue

                # Pop next available slot
                slot = available_slots.pop()

                # Feed the samples_slots
                samples_slots[sample_uid] = slot
                slotted_ids.add(sample_id)

            # Keep track of the analyses to add
            new_analyses.append((analysis, sample_uid))

        # Add analyses to the worksheet. Reindexing of the worksheet is done
        # once, after the whole template is applied
        for analysis, sample_uid in new_analyses:
            slot = samples_slots[sample_uid]
            self.addAnalysis(analysis, slot, reindex=False)

    def get_slotted_sample_ids(self, container_uids):
        """Returns the IDs of the containers (samples) passed-in that have a
        slot assigned in this worksheet

        Resolution is done via catalog to avoid waking up objects.

        :param container_uids: UIDs of the containers from the layout
        :returns: set of container ids
        """
        uids = filter(api.is_uid, container_uids)
        if not uids:
            return set()

        query = {"UID": list(uids)}
        brains = api.search(query, SAMPLE_CATALOG)
        return set([api.get_id(brain) for brain in brains])

    def _resolve_reference_sample(self, reference_samples=None,
                                  service_uids=None):
        """Returns the reference sample from reference_samples passed in
        that fits better with the service uid requirements. This is,
        the reference sample that covers most (or all) of the service uids
        passed in and has less number of remaining service_uids.

        If no reference_samples are set, returns None

        If no service_uids are set, returns the first reference_sample

        :param reference_samples: list of reference samples
        :param service_uids: list of service uids
        :return: the reference sample that fits better with the service uids
        """
        if not reference_samples:
            return None, list()

        if not service_uids:
            # Since no service filtering has been defined, there is no need to
            # look for the best choice. Return the first one
            sample = reference_samples[0]
            spec_uids = sample.getSupportedServices(only_uids=True)
            return sample, spec_uids

        best_score = [0, 0]
        best_sample = None
        best_supported = None
        for sample in reference_samples:
            specs_uids = sample.getSupportedServices(only_uids=True)
            supported = [uid for uid in specs_uids if uid in service_uids]
            matches = len(supported)
            overlays = len(service_uids) - matches
            overlays = 0 if overlays < 0 else overlays

            if overlays == 0 and matches == len(service_uids):
                # Perfect match.. no need to go further
                return sample, supported

            if not best_sample \
                    or matches > best_score[0] \
                    or (matches == best_score[0] and overlays < best_score[1]):
                best_sample = sample
                best_score = [matches, overlays]
                best_supported = supported

        return best_sample, best_supported

    def _resolve_reference_samples(self, wst, type):
        """
        Resolves the slots and reference samples in accordance with the
        Worksheet Template passed in and the type passed in.
        Returns a list of dictionaries
        :param wst: Worksheet Template that defines the layout
        :param type: type of analyses ('b' for blanks, 'c' for controls)
        :return: list of dictionaries
        """
        if not type or type not in ["b", "c"]:
            return []

        sc = api.get_tool(SENAITE_CATALOG)
        wst_type = type == "b" and "blank_ref" or "control_ref"

        # We only want the reference samples that fit better with the type and
        # with the analyses defined in the Template. Note the services are the
        # same for all the slots, so they are resolved only once
        services = wst.getRawServices()

        # Cache of candidate reference samples per reference definition, cause
        # the same definition is often used in more than one slot
        candidates_by_definition = {}

        slots_sample = list()
        available_slots = self.resolve_available_slots(wst, type)
        wst_layout = wst.getTemplateLayout()
        for row in wst_layout:
            slot = int(row["pos"])
            if slot not in available_slots:
                continue

            ref_definition_uid = row.get(wst_type, None)
            if not ref_definition_uid:
                # Only reference analyses with reference definition can be used
                # in worksheet templates
                continue

            candidates = candidates_by_definition.get(ref_definition_uid)
            if candidates is None:
                samples = sc(portal_type="ReferenceSample",
                             review_state="current",
                             is_active=True,
                             getReferenceDefinitionUID=ref_definition_uid)

                candidates = list()
                for sample in samples:
                    obj = api.get_object(sample)
                    if (type == "b" and obj.getBlank()) or \
                            (type == "c" and not obj.getBlank()):
                        candidates.append(obj)

                candidates_by_definition[ref_definition_uid] = candidates

            sample, uids = self._resolve_reference_sample(candidates, services)
            if not sample:
                continue

            slots_sample.append({"slot": slot,
                                 "sample": sample,
                                 "supported_services": uids})

        return slots_sample

    def _apply_worksheet_template_reference_analyses(self, wst, type="all"):
        """
        Add reference analyses to worksheet according to the worksheet template
        layout passed in. Does not overwrite slots that are already filled.
        :param wst: worksheet template used as the layout
        """
        if type == "all":
            self._apply_worksheet_template_reference_analyses(wst, "b")
            self._apply_worksheet_template_reference_analyses(wst, "c")
            return

        if type not in ["b", "c"]:
            return

        references = self._resolve_reference_samples(wst, type)
        for reference in references:
            slot = reference["slot"]
            sample = reference["sample"]
            services = reference["supported_services"]
            self.addReferenceAnalyses(sample, services, slot, reindex=False)

    def applyWorksheetTemplate(self, wst, analyses=None):
        """ Add analyses to worksheet according to wst's layout.
            Will not overwrite slots which are filled already.
            If the selected template has an instrument assigned, it will
            only be applied to those analyses for which the instrument
            is allowed, the same happens with methods.

        :param wst: worksheet template used as the layout
        """
        wst = api.get_object(wst, default=None)

        # Store the Worksheet Template field
        self.setWorksheetTemplate(wst)

        if not wst:
            # Only the values that depend on the template are affected. Note we
            # do not rely on `reindexObject` here, cause it recomputes all the
            # metadata of this worksheet, and some of the columns are resolved
            # by waking up all the analyses assigned
            api.reindex(self,
                        idxs=["getWorksheetTemplateTitle"],
                        cols=["getWorksheetTemplateTitle"])
            return

        # Apply the template for routine analyses
        self._apply_worksheet_template_routine_analyses(
            wst, analyses=analyses)

        # Apply the template for duplicate analyses
        self._apply_worksheet_template_duplicate_analyses(wst)

        # Apply the template for reference analyses (blanks and controls)
        self._apply_worksheet_template_reference_analyses(wst)

        # Assign the instrument
        instrument = wst.getInstrument()
        if instrument:
            self.setInstrument(instrument, True)

        # Assign the method
        method = wst.getRestrictToMethod()
        if method:
            self.setMethod(method, True)

        # Reindex the worksheet once, instead of once per analysis added. Some
        # of the metadata of this worksheet (e.g. the number of analyses and
        # samples it contains) is resolved by waking up all the analyses
        # assigned, so reindexing on every single analysis added makes the
        # application of the template quadratic
        self.reindexObject()

    def _apply_worksheet_template_duplicate_analyses(self, wst):
        """Add duplicate analyses to worksheet according to
        the worksheet template layout passed in w/o overwrite slots
        that are already filled.

        If the slot where the duplicate must be located is available, but the
        slot where the routine analysis should be found is empty, no duplicate
        will be generated for that given slot.

        :param wst: worksheet template used as the layout
        :returns: None
        """
        wst_layout = wst.getTemplateLayout()

        for row in wst_layout:
            if row["type"] != "d":
                continue

            src_pos = to_int(row["dup"])
            dest_pos = to_int(row["pos"])

            self.addDuplicateAnalyses(src_pos, dest_pos, reindex=False)

    def getAnalystName(self):
        """Returns the name of the currently assigned analyst
        """
        analyst = self.getAnalyst()
        if not analyst:
            return ""
        props = api.get_user_properties(analyst)
        return props.get("fullname", "")

    def addToLayout(self, analysis, position=None):
        """ Adds the analysis passed in to the worksheet's layout
        """
        # TODO Redux
        layout = self.getLayoutView()
        container_uid = self.get_container_for(analysis)
        if IRequestAnalysis.providedBy(analysis) and \
                not IDuplicateAnalysis.providedBy(analysis):
            container_uids = map(lambda slot: slot["container_uid"], layout)
            if container_uid in container_uids:
                position = [int(slot["position"]) for slot in layout if
                            slot["container_uid"] == container_uid][0]
            elif not position:
                used_positions = [0, ] + [int(slot["position"]) for slot in
                                          layout]
                position = [pos for pos in range(1, max(used_positions) + 2)
                            if pos not in used_positions][0]

        an_type = self.get_analysis_type(analysis)
        slot = {
            "position": position,
            "type": an_type,
            "container_uid": container_uid,
            "analysis_uid": api.get_uid(analysis)
        }
        self.setLayoutView(layout + [slot])

    def purgeLayout(self):
        """ Purges the layout of not assigned analyses
        """
        uids = self.getRawAnalyses()
        layout = filter(lambda slot: slot.get("analysis_uid", None) in uids,
                        self.getLayoutView())
        self.setLayoutView(layout)

    def getQCAnalyses(self):
        """Return the Quality Control analyses.
        :returns: a list of QC analyses
        :rtype: list
        """
        qc_types = ["ReferenceAnalysis", "DuplicateAnalysis"]
        analyses = self.getAnalyses()
        return [a for a in analyses if a.portal_type in qc_types]

    def getDuplicateAnalyses(self):
        """Return the duplicate analyses assigned to the current worksheet
        :return: List of DuplicateAnalysis
        :rtype: list
        """
        ans = self.getAnalyses()
        duplicates = [an for an in ans if IDuplicateAnalysis.providedBy(an)]
        return duplicates

    def getReferenceAnalyses(self):
        """Return the reference analyses (controls) assigned to the current
        worksheet
        :return: List of reference analyses
        :rtype: list
        """
        ans = self.getAnalyses()
        references = [an for an in ans if IReferenceAnalysis.providedBy(an)]
        return references

    def getRegularAnalyses(self):
        """Return the analyses assigned to the current worksheet that are
        directly associated to an Analysis Request but are not QC analyses.
        This is all analyses that implement IRoutineAnalysis
        :return: List of regular analyses
        :rtype: list
        """
        qc_types = ["ReferenceAnalysis", "DuplicateAnalysis"]
        analyses = self.getAnalyses()
        return [a for a in analyses if a.portal_type not in qc_types]

    def getNumberOfQCAnalyses(self):
        """Returns the number of Quality Control analyses.
        :returns: number of QC analyses
        :rtype: int
        """
        return len(self.getQCAnalyses())

    def getNumberOfRegularAnalyses(self):
        """Returns the number of Regular analyses.
        :returns: number of analyses
        :rtype: int
        """
        return len(self.getRegularAnalyses())

    def getNumberOfQCSamples(self):
        """Returns the number of Quality Control samples.
        :returns: number of QC samples
        :rtype: int
        """
        qc_analyses = self.getQCAnalyses()
        qc_samples = [a.getSample().UID() for a in qc_analyses]
        # discarding any duplicate values
        return len(set(qc_samples))

    def getNumberOfRegularSamples(self):
        """Returns the number of regular samples.
        :returns: number of regular samples
        :rtype: int
        """
        analyses = self.getRegularAnalyses()
        samples = [a.getRequestUID() for a in analyses]
        # discarding any duplicate values
        return len(set(samples))

    def getProgressPercentage(self):
        """Returns the progress percentage of this worksheet
        """
        state = api.get_workflow_status_of(self)
        if state == "verified":
            return 100

        steps = 0
        query = dict(getWorksheetUID=api.get_uid(self))
        analyses = api.search(query, ANALYSIS_CATALOG)
        max_steps = len(analyses) * 2
        for analysis in analyses:
            an_state = analysis.review_state
            if an_state in ["rejected", "retracted", "cancelled"]:
                steps += 2
            elif an_state in ["verified", "published"]:
                steps += 2
            elif an_state == "to_be_verified":
                steps += 1
        if steps == 0:
            return 0
        if steps > max_steps:
            return 100
        return (steps * 100)/max_steps

    def getAnalysesUIDs(self):
        """Return the UIDs of Analyses objects assigned, if any
        :returns: a list of UIDs
        :rtype: list
        """
        return self.getRawAnalyses()

    @deprecate("Use getRawWorksheetTemplate instead")
    def getWorksheetTemplateUID(self):
        """Returns the template's UID assigned to this worksheet
        :returns: worksheet's UID
        :rtype: string
        """
        return self.getRawWorksheetTemplate()

    def getWorksheetTemplateTitle(self):
        """Returns the template's Title assigned to this worksheet
        :returns: worksheet's Title
        :rtype: string
        """
        wst = self.getWorksheetTemplate()
        if wst:
            return wst.Title()
        return ""
