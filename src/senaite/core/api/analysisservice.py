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
# Copyright 2018-2024 by it's authors.
# Some rights reserved, see README and LICENSE.

import re

from bika.lims import api
from bika.lims import senaiteMessageFactory as _
from bika.lims.browser.fields.uidreferencefield import get_backreferences
from senaite.core.catalog import SETUP_CATALOG
from senaite.core.schema.uidreferencefield import get_backrefs


RX_SERVICE_KEYWORD = r"[^A-Za-z\w\d\-_]"


def get_calculation_dependants_for(service):
    """Collect all services which depend on this service

    :param service: Analysis Service Object/ZCatalog Brain
    :returns: List of services that depend on this service
    """

    def calc_dependants_gen(service, collector=None):
        """Generator for recursive resolution of dependant sevices.
        """

        # The UID of the service
        service_uid = api.get_uid(service)

        # maintain an internal dependency mapping
        if collector is None:
            collector = {}

        # Stop iteration if we processed this service already
        if service_uid in collector:
            raise StopIteration

        # Get the dependant calculations of the service
        # (calculations that use the service in their formula).
        calc_uids = get_backrefs(
            service, relationship="CalculationDependentServices")

        for calc_uid in calc_uids:
            # Get the calculation object, skip a stale back reference
            calc = api.get_object_by_uid(calc_uid, default=None)
            if calc is None:
                continue

            # Get the Analysis Services which have this calculation assigned
            dep_service_uids = get_backreferences(
                calc, relationship='AnalysisServiceCalculation')

            for dep_service_uid in dep_service_uids:
                dep_service = api.get_object_by_uid(
                    dep_service_uid, default=None)
                if dep_service is None:
                    continue

                # remember the dependent service
                collector[dep_service_uid] = dep_service

                # yield the dependent service
                yield dep_service

                # check the dependants of the dependant services
                for ddep_service in calc_dependants_gen(
                        dep_service, collector=collector):
                    yield ddep_service

    dependants = {}
    service = api.get_object(service)

    for dep_service in calc_dependants_gen(service):
        # Skip the initial (requested) service
        if dep_service == service:
            continue
        uid = api.get_uid(dep_service)
        dependants[uid] = dep_service

    return dependants


def get_calculation_dependencies_for(service):
    """Calculation dependencies of this service and the calculation of each
    dependent service (recursively).
    """

    def calc_dependencies_gen(service, collector=None):
        """Generator for recursive dependency resolution.
        """

        # The UID of the service
        service_uid = api.get_uid(service)

        # maintain an internal dependency mapping
        if collector is None:
            collector = {}

        # Stop iteration if we processed this service already
        if service_uid in collector:
            raise StopIteration

        # Get the calculation of the service.
        # The calculation comes either from an assigned method or the user
        # has set a calculation manually (see content/analysisservice.py).
        calculation = service.getCalculation()

        # Stop iteration if there is no calculation
        if not calculation:
            raise StopIteration

        # The services used in this calculation.
        # These are the actual dependencies of the used formula.
        dep_services = calculation.getDependentServices()
        for dep_service in dep_services:
            # get the UID of the dependent service
            dep_service_uid = api.get_uid(dep_service)

            # remember the dependent service
            collector[dep_service_uid] = dep_service

            # yield the dependent service
            yield dep_service

            # check the dependencies of the dependent services
            for ddep_service in calc_dependencies_gen(dep_service,
                                                      collector=collector):
                yield ddep_service

    dependencies = {}
    for dep_service in calc_dependencies_gen(service):
        # Skip the initial (requested) service
        if dep_service == service:
            continue
        uid = api.get_uid(dep_service)
        dependencies[uid] = dep_service

    return dependencies


def get_service_dependencies_for(service):
    """Calculate the dependencies for the given service.
    """

    dependants = get_calculation_dependants_for(service)
    dependencies = get_calculation_dependencies_for(service)

    return {
        "dependencies": dependencies.values(),
        "dependants": dependants.values(),
    }


def check_keyword(keyword, instance=None):
    """Checks if the given service keyword is valid and unique. Returns an
    error message if not valid. None otherwise
    """
    # Ensure the format is valid
    if re.findall(RX_SERVICE_KEYWORD, keyword):
        return _("Validation failed: keyword contains invalid characters")

    # Ensure no other service with this keyword exists
    brains = get_by_keyword(keyword)
    if instance and len(brains) > 1:
        return _("Validation failed: keyword is already in use")
    elif brains:
        return _("Validation failed: keyword is already in use")

    # Ensure the keyword is not used in calculations
    ref = "[{}]".format(keyword)
    cat = api.get_tool(SETUP_CATALOG)
    for calculation in cat(portal_type="Calculation"):
        calculation = api.get_object(calculation)
        if ref in calculation.getFormula():
            return _("Validation failed: keyword is already in use by "
                     "calculation '{}'").format(api.get_title(calculation))


def get_calculation_interim_keywords(calculation):
    """Returns the keywords of the interim fields of the calculation

    :param calculation: Calculation object, brain or UID, or None
    :returns: list of keywords
    """
    if not calculation:
        return []
    calculation = api.get_object(calculation)
    return [interim.get("keyword") for interim in
            calculation.getInterimFields()]


def check_interim(interim, calculation):
    """Checks if the interim field of a service is not a variable of the
    calculation of the service already. Returns an error message if it is,
    None otherwise

    The analysis takes the variables of the calculation from the calculation
    itself, so a result variable of the service with the same keyword would
    be ignored.

    :param interim: interim field of the service, a dict with a `keyword`
    :param calculation: Calculation object, brain or UID, or None
    """
    keyword = interim.get("keyword")
    if keyword not in get_calculation_interim_keywords(calculation):
        return None
    calculation = api.get_object(calculation)
    return _(
        "Validation failed: '${keyword}' is already a variable of the "
        "calculation '${calculation}'",
        mapping={
            "keyword": api.safe_unicode(keyword),
            "calculation": api.safe_unicode(api.get_title(calculation)),
        })


def get_services_for_calculation(calculation):
    """Returns the services the calculation is assigned to, sorted by title

    :param calculation: Calculation object, brain or UID
    :returns: list of service objects
    """
    calculation = api.get_object(calculation)
    uids = get_backreferences(
        calculation, relationship="AnalysisServiceCalculation")
    services = [api.get_object_by_uid(uid, default=None) for uid in uids]
    return sorted(filter(None, services), key=api.get_title)


def check_calculation_interim(interim, calculation):
    """Checks if the interim field of a calculation is not a result variable
    of a service the calculation is assigned to already. Returns an error
    message if it is, None otherwise

    This is the other side of `check_interim`: the analysis takes the
    variables of the calculation from the calculation itself, so the result
    variable of the service with the same keyword would be ignored.

    :param interim: interim field of the calculation, a dict with a `keyword`
    :param calculation: Calculation object, brain or UID
    """
    keyword = interim.get("keyword")
    for service in get_services_for_calculation(calculation):
        keywords = [field.get("keyword") for field in
                    service.getInterimFields()]
        if keyword not in keywords:
            continue
        return _(
            "Validation failed: '${keyword}' is already a result variable "
            "of the service '${service}', which uses this calculation",
            mapping={
                "keyword": api.safe_unicode(keyword),
                "service": api.safe_unicode(api.get_title(service)),
            })
    return None


def get_by_keyword(keyword, full_objects=False):
    """Returns an Analysis Service object for the given keyword, if any
    """
    query = {"portal_type": "AnalysisService", "getKeyword": keyword}
    brains = api.search(query, SETUP_CATALOG)
    if full_objects:
        return [api.get_object(brain) for brain in brains]
    return brains
