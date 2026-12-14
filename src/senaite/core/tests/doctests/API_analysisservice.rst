API Analysis Service
--------------------

The `api_analysisservice` modue provides single functions for single purposes
especifically related with analyses services.

Running this test from the buildout directory::

    bin/test test_textual_doctests -t API_AnalysisService

Test Setup
..........

Needed Imports::

    >>> from bika.lims import api
    >>> from senaite.core.api.analysisservice import get_calculation_dependencies_for
    >>> from senaite.core.api.analysisservice import get_calculation_dependants_for

Variables::

    >>> portal = self.portal
    >>> request = self.request
    >>> setup = portal.bika_setup
    >>> senaite_setup = portal.setup
    >>> calculations = senaite_setup.calculations
    >>> analysisservices = setup.bika_analysisservices

Test user::

We need certain permissions to create and access objects used in this test,
so here we will assume the role of Lab Manager.

    >>> from plone.app.testing import TEST_USER_ID
    >>> from plone.app.testing import setRoles
    >>> setRoles(portal, TEST_USER_ID, ['Manager',])


Calculation Dependencies
........................

Calculations can reference analysis services by *Keyword* in their *Formula*.

The referenced Analysis Services of the calculation are then dependencies of
the Analysis Service which has the Calculation assigned.

The dependencies of an Analysis Service can be retrieved by the API function
`get_calculation_dependencies_for`.


Create some Analysis Services with unique Keywords:

    >>> Ca = api.create(analysisservices, "AnalysisService", title="Calcium", Keyword="Ca")
    >>> Mg = api.create(analysisservices, "AnalysisService", title="Magnesium", Keyword="Mg")
    >>> Cu = api.create(analysisservices, "AnalysisService", title="Copper", Keyword="Cu")
    >>> Fe = api.create(analysisservices, "AnalysisService", title="Iron", Keyword="Fe")
    >>> Au = api.create(analysisservices, "AnalysisService", title="Aurum", Keyword="Au")
    >>> Test1 = api.create(analysisservices, "AnalysisService", title="Calculated Test Service 1", Keyword="Test1")
    >>> Test2 = api.create(analysisservices, "AnalysisService", title="Calculated Test Service 2", Keyword="Test2")

None of these services has so far any calculation dependencies:

    >>> any(map(get_calculation_dependencies_for, [Ca, Mg, Cu, Fe, Au, Test1, Test2]))
    False

Create a calculation, which references the `Ca` and `Mg` services, and link the
calculation to the `Test1` service:

    >>> calc1 = api.create(calculations, "Calculation", title="Calculation 1")
    >>> calc1.setFormula("[Ca] + [Mg]")
    >>> Test1.setCalculation(calc1)

The `Test1` service depends now on `Ca` and `Mg`:

    >>> deps = get_calculation_dependencies_for(Test1)
    >>> sorted(map(lambda d: d.getKeyword(), deps.values()))
    ['Ca', 'Mg']

Now we add `Fe` to the calculation:

    >>> calc1.setFormula("[Ca] + [Mg] + [Fe]")

The `Test1` service depends now on `Fe` as well:

    >>> deps = get_calculation_dependencies_for(Test1)
    >>> sorted(map(lambda d: d.getKeyword(), deps.values()))
    ['Ca', 'Fe', 'Mg']

Now we create a calculation which doubles the results of the calculated `Test1`
service and assign it to the `Test2` service:

    >>> calc2 = api.create(calculations, "Calculation", title="Calculation 2")
    >>> calc2.setFormula("[Test1] * 2")
    >>> Test2.setCalculation(calc2)

The `Test2` service depends now on the `Test1` service:

    >>> deps = get_calculation_dependencies_for(Test2)
    >>> sorted(map(lambda d: d.getKeyword(), deps.values()))
    ['Test1']


Calculation Dependants
......................

To get all Analysis Services which depend on a specific Analysis Service, the
API provides the function `get_calculation_dependants_for`.

The Analysis Service `Test1` references `Ca`, `Mg` and `Fe` by its calculation:

    >>> Test1.getCalculation().getFormula()
    '[Ca] + [Mg] + [Fe]'

Therefore, the dependant service of `Ca`, `Mg` and `Fe` is `Test1`

    >>> deps = get_calculation_dependants_for(Ca)
    >>> sorted(map(lambda d: d.getKeyword(), deps.values()))
    ['Test1']

    >>> deps = get_calculation_dependants_for(Mg)
    >>> sorted(map(lambda d: d.getKeyword(), deps.values()))
    ['Test1']

    >>> deps = get_calculation_dependants_for(Fe)
    >>> sorted(map(lambda d: d.getKeyword(), deps.values()))
    ['Test1']

The Analysis Service `Test2` doubles the calculated result from `Test1`:

    >>> Test2.getCalculation().getFormula()
    '[Test1] * 2'

Therefore, `Test2` is a dependant of `Test1`:

    >>> deps = get_calculation_dependants_for(Test1)
    >>> sorted(map(lambda d: d.getKeyword(), deps.values()))
    ['Test2']


Checking edge cases
...................

The assigned calculation of `Test2` doubles the value of `Test1`:

    >>> Test2.getCalculation().getFormula()
    '[Test1] * 2'

But what happens when the calculation references `Test2` as well?

    >>> Test2.getCalculation().setFormula("[Test1] * [Test2]")
    >>> Test2.getCalculation().getFormula()
    '[Test1] * [Test2]'

Checking the dependants of `Test2` should not cause an infinite recursion:

    >>> deps = get_calculation_dependants_for(Test2)
    >>> sorted(map(lambda d: d.getKeyword(), deps.values()))
    []


Calculation variables
.....................

The analysis takes the variables (interim fields) of its calculation from the
calculation itself. A result variable of the service with the keyword of a
calculation variable would be ignored, so the service must not define it.

    >>> from senaite.core.api.analysisservice import check_interim
    >>> from senaite.core.api.analysisservice import get_calculation_interim_keywords

Create a calculation with two variables:

    >>> calc2 = api.create(calculations, "Calculation", title="Calculation 2")
    >>> calc2.setInterimFields([
    ...     {"keyword": "x_A", "title": "Variable A", "value": "1"},
    ...     {"keyword": "x_B", "title": "Variable B", "value": "2"},
    ... ])
    >>> calc2.setFormula("[x_A] + [x_B]")

    >>> get_calculation_interim_keywords(calc2)
    ['x_A', 'x_B']

    >>> get_calculation_interim_keywords(api.get_uid(calc2))
    ['x_A', 'x_B']

    >>> get_calculation_interim_keywords(None)
    []

A result variable with another keyword is fine:

    >>> check_interim({"keyword": "x_C", "title": "Variable C"}, calc2) is None
    True

But not one with the keyword of a calculation variable:

    >>> message = check_interim({"keyword": "x_A", "title": "Other"}, calc2)
    >>> api.to_utf8(api.safe_unicode(message))
    "Validation failed: '${keyword}' is already a variable of the calculation '${calculation}'"
    >>> message.mapping["keyword"], message.mapping["calculation"]
    (u'x_A', u'Calculation 2')

Without calculation, every result variable is fine:

    >>> check_interim({"keyword": "x_A", "title": "Other"}, None) is None
    True

The validator of the result variables of a service applies this check with the
calculation submitted in the same form:

    >>> from bika.lims.validators import InterimFieldsValidator
    >>> service = api.create(analysisservices, "AnalysisService", title="Sum", Keyword="Sum")
    >>> field = service.getField("InterimFields")

    >>> def validate(interims, calculation):
    ...     request.form["InterimFields"] = interims
    ...     request.form["Calculation"] = calculation
    ...     request[service.getId() + "InterimFields"] = False
    ...     validator = InterimFieldsValidator()
    ...     return validator(interims[0]["keyword"], instance=service, field=field)

    >>> validate([{"keyword": "x_C", "title": "Variable C"}], api.get_uid(calc2))
    True

    >>> validate([{"keyword": "x_A", "title": "Other"}], api.get_uid(calc2))
    "Validation failed: 'x_A' is already a variable of the calculation 'Calculation 2'"

Without a calculation in the form, the service may use the keyword, with the
title the other calculations use for it:

    >>> validate([{"keyword": "x_A", "title": "Variable A"}], "")
    True

The upgrade step removes the result variables that are calculation variables
from the services:

    >>> from senaite.core.upgrade.v02_07_000 import _strip_calc_interims
    >>> service.setCalculation(calc2)
    >>> service.setInterimFields([
    ...     {"keyword": "x_A", "title": "Other", "value": "5"},
    ...     {"keyword": "x_C", "title": "Variable C", "value": "3"},
    ... ])
    >>> _strip_calc_interims(service)
    >>> [interim.get("keyword") for interim in service.getInterimFields()]
    ['x_C']

The other way round, a calculation must not get a variable that a service it
is assigned to has as a result variable already. `check_calculation_interim`
returns the message:

    >>> from senaite.core.api.analysisservice import check_calculation_interim
    >>> message = check_calculation_interim({"keyword": "x_C"}, calc2)
    >>> message.mapping["keyword"], message.mapping["service"]
    (u'x_C', u'Sum')

    >>> check_calculation_interim({"keyword": "x_D"}, calc2) is None
    True

The validator of the variables of a calculation applies this check:

    >>> from senaite.core.content.calculation import ICalculationSchema
    >>> from senaite.core.validators.interimfields import InterimFieldsValidator as CalculationInterimsValidator
    >>> from z3c.form.error import MultipleErrors

    >>> def validate_calculation(calculation, interims):
    ...     field = ICalculationSchema["interim_fields"]
    ...     validator = CalculationInterimsValidator(
    ...         calculation, request, None, field, None)
    ...     try:
    ...         validator.validate(interims)
    ...     except MultipleErrors as error:
    ...         return [message for row, name, message in error.errors]
    ...     return True

    >>> interims = calc2.getInterimFields()
    >>> validate_calculation(calc2, interims)
    True

    >>> validate_calculation(calc2, interims + [{"keyword": "x_C", "title": "Variable C"}])
    ["Validation failed: 'x_C' is already a result variable of the service 'Sum', which uses this calculation"]


Back references of calculations
...............................

The dependants of a service are found through the back references between
services and calculations. The migration of the calculations to Dexterity did
not keep them, and an upgrade step links them again.

    >>> from bika.lims.browser.fields.uidreferencefield import get_storage
    >>> from senaite.core.schema.uidreferencefield import get_backref_storage
    >>> from senaite.core.upgrade.v02_07_000 import link_calculation_backrefs

    >>> Pb = api.create(analysisservices, "AnalysisService", title="Lead", Keyword="Pb")
    >>> PbX2 = api.create(analysisservices, "AnalysisService", title="Lead doubled", Keyword="PbX2")
    >>> calc_pb = api.create(calculations, "Calculation", title="Double Lead")
    >>> calc_pb.setFormula("[Pb] * 2")
    >>> PbX2.setCalculation(calc_pb)

    >>> deps = get_calculation_dependants_for(Pb)
    >>> sorted(map(lambda d: d.getKeyword(), deps.values()))
    ['PbX2']

Remove the back references, as the migration left them:

    >>> get_storage(calc_pb).pop("AnalysisServiceCalculation")
    [...]
    >>> get_backref_storage(Pb).pop("CalculationDependentServices")
    [...]

    >>> get_calculation_dependants_for(Pb)
    {}

Link them again:

    >>> link_calculation_backrefs()

    >>> deps = get_calculation_dependants_for(Pb)
    >>> sorted(map(lambda d: d.getKeyword(), deps.values()))
    ['PbX2']

A back reference to a calculation that does not exist anymore is skipped when
the dependants are searched, and removed when the back references are linked
again:

    >>> get_backref_storage(Pb)["CalculationDependentServices"].append("0" * 32)
    >>> deps = get_calculation_dependants_for(Pb)
    >>> sorted(map(lambda d: d.getKeyword(), deps.values()))
    ['PbX2']

Linking them twice does not duplicate them:

    >>> link_calculation_backrefs()
    >>> list(get_storage(calc_pb)["AnalysisServiceCalculation"]) == [api.get_uid(PbX2)]
    True
    >>> list(get_backref_storage(Pb)["CalculationDependentServices"]) == [api.get_uid(calc_pb)]
    True


Services of a calculation
.........................

The services a calculation is assigned to are returned by
`get_services_for_calculation`, sorted by their title:

    >>> from senaite.core.api.analysisservice import get_services_for_calculation

    >>> calc3 = api.create(calculations, "Calculation", title="Calculation 3")
    >>> get_services_for_calculation(calc3)
    []

    >>> Zn = api.create(analysisservices, "AnalysisService", title="Zinc", Keyword="Zn")
    >>> Ag = api.create(analysisservices, "AnalysisService", title="Argentum", Keyword="Ag")
    >>> Zn.setCalculation(calc3)
    >>> Ag.setCalculation(calc3)

    >>> map(api.get_title, get_services_for_calculation(calc3))
    ['Argentum', 'Zinc']

The calculation can be passed by its UID as well:

    >>> map(api.get_title, get_services_for_calculation(api.get_uid(calc3)))
    ['Argentum', 'Zinc']

A service that gets another calculation is not returned anymore:

    >>> Zn.setCalculation(calc1)
    >>> map(api.get_title, get_services_for_calculation(calc3))
    ['Argentum']

Inactive services are returned as well:

    >>> from bika.lims.workflow import doActionFor
    >>> success = doActionFor(Ag, "deactivate")
    >>> api.is_active(Ag)
    False
    >>> map(api.get_title, get_services_for_calculation(calc3))
    ['Argentum']
