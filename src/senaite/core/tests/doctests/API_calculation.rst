API Calculation
---------------

The calculation API evaluates the formulas of calculations. A formula refers
to the values it is calculated with by placeholders: the keyword of an interim
field or of a service in square brackets, e.g. `[Ca] + [Mg]`, optionally with
the suffix of a value of a dependency, e.g. `[Ca.LDL]`. The values are bound
to the formula as data and never become part of its text, so a value cannot
add code to the formula.

Running this test from the buildout directory::

    bin/test test_textual_doctests -t API_calculation


Test Setup
..........

Needed Imports:

    >>> from senaite.core.api.calculation import *


Reading a formula
.................

A formula may be stored on several lines. `minify_formula` puts it on one line;
spaces within the formula, e.g. in a string, stay as they are:

    >>> minify_formula("[Ca]\n+\t[Mg]")
    '[Ca] + [Mg]'

    >>> minify_formula('"a  b" if [x] else ""')
    '"a  b" if [x] else ""'

`get_placeholders` returns the keys of the placeholders of a formula, each once
and in their order:

    >>> get_placeholders("[Ca] + [Ca.LDL] + [Mg] * [Ca]")
    ['Ca', 'Ca.LDL', 'Mg']

    >>> get_placeholders("1 + 2")
    []

`get_keyword` returns the keyword of a placeholder, without the suffix of a
value of a dependency:

    >>> get_keyword("Ca.LDL")
    'Ca'

    >>> get_keyword("Ca")
    'Ca'

`get_keywords` returns the keywords of the interim fields and services a
formula refers to:

    >>> get_keywords("[Ca] + [Ca.LDL] + [Mg]")
    ['Ca', 'Mg']


Globals of a formula
....................

A formula is evaluated without the builtins of Python, only with a set of
harmless functions and the `math` module:

    >>> globs = get_globals()
    >>> globs["__builtins__"] is None
    True

    >>> globs["math"]
    <module 'math' from '...'>

    >>> "__import__" in globs or "open" in globs or "eval" in globs
    False

The globals are a new mapping each time, so a change does not leak into the
next formula:

    >>> globs["min"] = None
    >>> get_globals()["min"]
    <built-in function min>

Keyword arguments are added to the globals:

    >>> get_globals(answer=42)["answer"]
    42

The Python imports of a calculation add a member of a module:

    >>> imports = [{"module": "math", "function": "floor"}]
    >>> get_globals(imports)["floor"]
    <built-in function floor>

`get_import` returns the member of one import, and an import that does not
exist is an error:

    >>> get_import({"module": "math", "function": "ceil"})
    <built-in function ceil>

    >>> get_globals([{"module": "math", "function": "nope"}])
    Traceback (most recent call last):
    ...
    ImportError: Could not find member nope of module math

`get_module_member` returns the member of a module, or `None`:

    >>> get_module_member("math", "ceil")
    <built-in function ceil>

    >>> get_module_member("math", "nope") is None
    True

    >>> get_module_member("no.such.module", "ceil") is None
    True

The names these helpers had before are still there:

    >>> getGlobals is get_globals and getModuleMember is get_module_member
    True


What a calculation may import
.............................

The Python imports of a calculation may name only the modules the site
allows. A new site allows the mathematical ones:

    >>> sorted(get_allowed_modules())
    ['cmath', 'decimal', 'fractions', 'math', 'scipy.special', 'scipy.stats']

    >>> is_allowed_module("math")
    True

    >>> is_allowed_module("json")
    False

Some modules reach the system, the interpreter or the database. A calculation
may never import from them, nor from their submodules:

    >>> is_forbidden_module("os")
    True

    >>> is_forbidden_module("os.path")
    True

    >>> is_forbidden_module("osmosis")
    False

The import is checked before anything is imported, as importing a module runs
its code:

    >>> get_import({"module": "os", "function": "system"})
    Traceback (most recent call last):
    ...
    UnsafeFormula: A calculation must not import from os

    >>> get_import({"module": "math", "function": "__doc__"})
    Traceback (most recent call last):
    ...
    UnsafeFormula: A calculation must not import __doc__

    >>> calculate_formula("system('id')", {},
    ...                   [{"module": "os", "function": "system"}])
    'Unsafe formula: A calculation must not import from os'

A site manager allows more modules in the registry of the site:

    >>> from senaite.core.api import dtime
    >>> from plone.registry.interfaces import IRegistry
    >>> from zope.component import getUtility
    >>> registry = getUtility(IRegistry)
    >>> registry[IMPORT_MODULES_RECORD] = ["math", "json"]
    >>> is_allowed_module("json")
    True

    >>> get_import({"module": "json", "function": "dumps"})
    <function dumps at ...>

A member that is a module is refused, as a module leads to any other one,
e.g. to the forbidden ones:

    >>> get_import({"module": "json", "function": "decoder"})
    Traceback (most recent call last):
    ...
    UnsafeFormula: A calculation must not import the module json.decoder

And so is an attribute that is a module, e.g. of a module or of an object
from a module:

    >>> get_formula_attribute(dtime, "os")
    Traceback (most recent call last):
    ...
    UnsafeFormula: A formula must not use the module os

`numpy` reads and writes files, so a new site does not allow it. When a site
manager allows it, its functions that read or write files are refused, before
anything is imported:

    >>> registry[IMPORT_MODULES_RECORD] = ["math", "numpy"]
    >>> get_import({"module": "numpy", "function": "save"})
    Traceback (most recent call last):
    ...
    UnsafeFormula: A calculation must not import save

And so are the attributes that read or write files or reach the memory, e.g.
of the arrays `numpy` and `scipy` return. A stand-in for `numpy` shows it, as
`numpy` may not be installed:

    >>> import sys
    >>> import math
    >>> import types
    >>> class Array(tuple):
    ...     ctypes = None
    ...     def tofile(self, path):
    ...         pass

    >>> fake_numpy = types.ModuleType("numpy")
    >>> fake_numpy.array = Array
    >>> real_numpy = sys.modules.get("numpy")
    >>> sys.modules["numpy"] = fake_numpy

    >>> imports = [{"module": "numpy", "function": "array"}]
    >>> calculate_formula("array((1,)).tofile('/tmp/out')", {}, imports)
    'Unsafe formula: A formula must not use tofile'

    >>> calculate_formula("array((1,)).ctypes", {}, imports)
    'Unsafe formula: A formula must not use ctypes'

    >>> calculate_formula("len(array((1, 2)))", {}, imports)
    2

    >>> if real_numpy is None:
    ...     del sys.modules["numpy"]
    ... else:
    ...     sys.modules["numpy"] = real_numpy

A forbidden module stays forbidden, even when the site lists it:

    >>> registry[IMPORT_MODULES_RECORD] = ["math", "os"]
    >>> is_allowed_module("os")
    False

An add-on provides a module for calculations by registering it as
`ICalculationModule`, with its dotted name. The module is not forbidden then,
although its package is:

    >>> from senaite.core.interfaces import ICalculationModule
    >>> from zope.component import getGlobalSiteManager
    >>> gsm = getGlobalSiteManager()
    >>> gsm.registerUtility(dtime, ICalculationModule,
    ...                     name="senaite.core.api.dtime")

    >>> is_forbidden_module("senaite.core.api.dtime")
    False

Only the module registered, not its package nor its submodules:

    >>> is_forbidden_module("senaite.core.api")
    True

    >>> is_forbidden_module("senaite.core.api.dtime.other")
    True

As any other module, a calculation imports from it only when the site allows
it:

    >>> is_allowed_module("senaite.core.api.dtime")
    False

    >>> registry[IMPORT_MODULES_RECORD] = ["math", "senaite.core.api.dtime"]
    >>> is_allowed_module("senaite.core.api.dtime")
    True

    >>> get_import({"module": "senaite.core.api.dtime", "function": "to_dt"})
    <function to_dt at ...>

But only the functions the module defines itself, not what it imports:

    >>> get_import({"module": "senaite.core.api.dtime",
    ...             "function": "get_tool"})
    Traceback (most recent call last):
    ...
    UnsafeFormula: A calculation may import only the functions of senaite.core.api.dtime

    >>> get_import({"module": "senaite.core.api.dtime",
    ...             "function": "DateTime"})
    Traceback (most recent call last):
    ...
    UnsafeFormula: A calculation may import only the functions of senaite.core.api.dtime

    >>> get_import({"module": "senaite.core.api.dtime", "function": "os"})
    Traceback (most recent call last):
    ...
    UnsafeFormula: A calculation must not import the module os

    >>> gsm.unregisterUtility(dtime, ICalculationModule,
    ...                       name="senaite.core.api.dtime")
    True
    >>> is_allowed_module("senaite.core.api.dtime")
    False

    >>> registry[IMPORT_MODULES_RECORD] = list(CALCULATION_IMPORT_MODULES)

A package may export the functions of its submodules. A calculation imports
them from the package when the package lists them in its `__all__`:

    >>> import math
    >>> import types
    >>> package = types.ModuleType("calcpkg")
    >>> submodule = types.ModuleType("calcpkg.geometry")

    >>> def area(radius):
    ...     return math.pi * radius ** 2
    >>> def erase(radius):
    ...     return None
    >>> area.__module__ = erase.__module__ = "calcpkg.geometry"

    >>> submodule.area = package.area = area
    >>> submodule.erase = package.erase = erase
    >>> package.geometry = submodule
    >>> package.__all__ = ["area"]
    >>> sys.modules["calcpkg"] = package
    >>> sys.modules["calcpkg.geometry"] = submodule

    >>> gsm.registerUtility(package, ICalculationModule, name="calcpkg")
    >>> registry[IMPORT_MODULES_RECORD] = ["math", "calcpkg"]

    >>> get_import({"module": "calcpkg", "function": "area"})
    <function area at ...>

    >>> calculate_formula("round(area(1), 2)", {},
    ...                   [{"module": "calcpkg", "function": "area"}])
    3.14

A function of a submodule the package does not list stays refused:

    >>> get_import({"module": "calcpkg", "function": "erase"})
    Traceback (most recent call last):
    ...
    UnsafeFormula: A calculation may import only the functions of calcpkg

The imports validator of a calculation decides the same when it is saved:

    >>> from senaite.core.content.calculation import ICalculationSchema
    >>> from senaite.core.validators.imports import ImportsValidator
    >>> validator = ImportsValidator(
    ...     None, None, None, ICalculationSchema["imports"], None)

    >>> validator.validate([{"module": u"calcpkg", "function": u"area"}])

    >>> validator.validate([{"module": u"calcpkg", "function": u"erase"}])
    Traceback (most recent call last):
    ...
    Invalid: Row 1: Calculations must not import 'erase' from 'calcpkg'

And so does a listed function from outside the package, or a submodule:

    >>> import json
    >>> package.dumps = json.dumps
    >>> package.__all__ = ["area", "dumps", "geometry"]

    >>> get_import({"module": "calcpkg", "function": "dumps"})
    Traceback (most recent call last):
    ...
    UnsafeFormula: A calculation may import only the functions of calcpkg

    >>> get_import({"module": "calcpkg", "function": "geometry"})
    Traceback (most recent call last):
    ...
    UnsafeFormula: A calculation must not import the module calcpkg.geometry

The submodule itself is not provided for calculations:

    >>> is_allowed_module("calcpkg.geometry")
    False

    >>> gsm.unregisterUtility(package, ICalculationModule, name="calcpkg")
    True
    >>> del sys.modules["calcpkg"]
    >>> del sys.modules["calcpkg.geometry"]
    >>> registry[IMPORT_MODULES_RECORD] = list(CALCULATION_IMPORT_MODULES)


    >>> registry[IMPORT_MODULES_RECORD] = list(CALCULATION_IMPORT_MODULES)

An add-on allows its module with `allow_module`, also when the record is
not there yet, e.g. before the upgrade step of SENAITE that adds it:

    >>> del registry.records[IMPORT_MODULES_RECORD]
    >>> allow_module("json")
    >>> is_allowed_module("json")
    True
    >>> is_allowed_module("math")
    True

But never a forbidden one:

    >>> allow_module("os")
    Traceback (most recent call last):
    ...
    ValueError: Calculations must not import from os

    >>> registry[IMPORT_MODULES_RECORD] = list(CALCULATION_IMPORT_MODULES)


Binding values to a formula
...........................

`bind_values` replaces each placeholder by the name of a variable and returns
the expression together with its variables:

    >>> expression, variables = bind_values("[Ca] + [Mg]", {"Ca": 1.0, "Mg": 2.0})
    >>> expression
    'formula_value0 + formula_value1'

    >>> sorted(variables.items())
    [('formula_value0', 1.0), ('formula_value1', 2.0)]

A placeholder used twice is one variable:

    >>> expression, variables = bind_values("[Ca] * [Ca]", {"Ca": 3.0})
    >>> expression
    'formula_value0 * formula_value0'

Dotted placeholders refer to a value of a dependency, and the named
placeholders of the string formatting formulas were evaluated with before
still work:

    >>> expression, variables = bind_values(
    ...     "[Ca.LDL] + get_result(%(context_uid)s)",
    ...     {"Ca.LDL": 0.5, "context_uid": "abc"})
    >>> expression
    'formula_value1 + get_result(formula_value0)'

    >>> sorted(variables.items())
    [('formula_value0', 'abc'), ('formula_value1', 0.5)]

A placeholder without a value is an error:

    >>> bind_values("[Ca] + [Mg]", {"Ca": 1.0})
    Traceback (most recent call last):
    ...
    KeyError: 'Mg'


Evaluating a formula
....................

`evaluate_formula` binds the values and evaluates the formula:

    >>> evaluate_formula("[Ca] + [Mg]", {"Ca": 5.5, "Mg": 3.25})
    8.75

Numbers are used with their full precision:

    >>> evaluate_formula("[a] * 1", {"a": 1.23456789})
    1.23456789

String values are compared as strings:

    >>> formula = '"ok" if [var] == "example" else "no"'
    >>> evaluate_formula(formula, {"var": "example"})
    'ok'

    >>> evaluate_formula(formula, {"var": "other"})
    'no'

A value is never code, whatever text it holds:

    >>> formula = '"ok" if [var] == "example" else [var]'
    >>> evaluate_formula(formula, {"var": '"+str(1 + 1)+"'})
    '"+str(1 + 1)+"'

    >>> evaluate_formula(formula, {"var": "__import__('os').getcwd()"})
    "__import__('os').getcwd()"

The Python imports of the calculation are available to the formula:

    >>> imports = [{"module": "math", "function": "floor"}]
    >>> evaluate_formula("floor([Ca] + [Mg])", {"Ca": 5.6, "Mg": 3.3}, imports)
    8.0

A formula stored on several lines is evaluated on one:

    >>> evaluate_formula("[a]\n+\t[b]", {"a": 1, "b": 2})
    3

A formula that fails raises one of `FORMULA_ERRORS`:

    >>> for formula in ("[a] / 0", "[a] +", "nope([a])", "[a] + 'x'"):
    ...     try:
    ...         evaluate_formula(formula, {"a": 1})
    ...     except FORMULA_ERRORS as error:
    ...         print(type(error).__name__)
    ZeroDivisionError
    SyntaxError
    NameError
    TypeError


What a formula must not do
..........................

The globals of a formula hold no builtins of Python, but that alone does not
keep a formula in: through the internals of any object, e.g. `__class__` or
`__subclasses__`, a formula could reach the whole interpreter.
`check_formula` refuses a formula that uses an attribute starting with an
underscore or a name starting with two:

    >>> check_formula("[Ca] + [Mg]")

    >>> check_formula("().__class__.__bases__[0].__subclasses__()")
    Traceback (most recent call last):
    ...
    UnsafeFormula: A formula must not use __subclasses__

    >>> check_formula("[Ca]._module")
    Traceback (most recent call last):
    ...
    UnsafeFormula: A formula must not use _module

    >>> check_formula("__import__('os')")
    Traceback (most recent call last):
    ...
    UnsafeFormula: A formula must not use __import__

Neither may a formula use the attributes that lead from an object to the
frames, the code or the globals of the interpreter, e.g. of a generator, a
frame or a function:

    >>> check_formula("[x for x in [1]].gi_frame")
    Traceback (most recent call last):
    ...
    UnsafeFormula: A formula must not use gi_frame

    >>> check_formula("floor.f_back")
    Traceback (most recent call last):
    ...
    UnsafeFormula: A formula must not use f_back

    >>> check_formula("floor.func_globals")
    Traceback (most recent call last):
    ...
    UnsafeFormula: A formula must not use func_globals

    >>> check_formula("floor.im_func")
    Traceback (most recent call last):
    ...
    UnsafeFormula: A formula must not use im_func

`evaluate_formula` compiles a formula with RestrictedPython, so every
attribute a formula reads at all goes through `get_formula_attribute`, which
refuses the same attributes, whatever way a formula gets to them:

    >>> get_formula_attribute(math, "func_globals")
    Traceback (most recent call last):
    ...
    UnsafeFormula: A formula must not use func_globals

    >>> get_formula_attribute(math, "pi") == math.pi
    True

A formula may format a text, e.g. to put several results into one:

    >>> evaluate_formula('"{:.0f} / {:.0f}".format([a], [b])', {"a": 370.4, "b": 0})
    '370 / 0'

    >>> evaluate_formula('"{0} {x:.1f}".format([a], x=[b])', {"a": 1, "b": 2})
    '1 2.0'

    >>> evaluate_formula('str.format("{:.2f}", [a])', {"a": 1})
    '1.00'

But the fields of the text must not read attributes or items, because the
`format` method reads them itself, without any check:

    >>> evaluate_formula('"{0.__class__}".format([a])', {"a": 1})
    Traceback (most recent call last):
    ...
    UnsafeFormula: A formula must not use the field 0.__class__

A formula cannot write an item field, its brackets are a placeholder, but
the check refuses it as well:

    >>> from senaite.core.api.calculation import format_text
    >>> format_text("{0[0]}", "text")
    Traceback (most recent call last):
    ...
    UnsafeFormula: A formula must not use the field 0[0]

An item field reaches a formula with a text from a value instead, e.g. from
an interim field of a text type, and the formula refuses it then:

    >>> evaluate_formula("[t].format([a])", {"t": u"{0[0]}", "a": u"ab"})
    Traceback (most recent call last):
    ...
    UnsafeFormula: A formula must not use the field 0[0]

The check of a formula, as the calculation runs it when it is saved,
refuses such a field already:

    >>> from senaite.core.api.calculation import check_formula
    >>> check_formula('"{0.real}".format([a])')
    Traceback (most recent call last):
    ...
    UnsafeFormula: A formula must not use the field 0.real

    >>> check_formula('"{:.0f} / {:.0f}".format([a], [b])')

An invalid format text is no unsafe one, it fails when the formula is
evaluated:

    >>> check_formula('"{".format([a])')

Neither through the text type, which takes the text as its first argument,
nor in a field of the format spec:

    >>> evaluate_formula('str.format("{0.__class__}", [a])', {"a": 1})
    Traceback (most recent call last):
    ...
    UnsafeFormula: A formula must not use the field 0.__class__

    >>> evaluate_formula('"{:{0.__class__}}".format([a])', {"a": 1})
    Traceback (most recent call last):
    ...
    UnsafeFormula: A formula must not use the field 0.__class__

Lambdas, comprehensions and the functions of a module keep working:

    >>> evaluate_formula("sum([v * 2 for v in [[a], [b]]])", {"a": 1, "b": 2})
    6

    >>> evaluate_formula("(lambda v: v + 1)([a])", {"a": 1})
    2

    >>> evaluate_formula("round(math.sqrt([a]), 2)", {"a": 2})
    1.41

A formula with placeholders, the older named placeholders, imports and the
attributes of a module stays allowed:

    >>> check_formula("floor([Ca] * math.pi) + get_result(%(context_uid)s)")

A formula that is not valid is a syntax error:

    >>> check_formula("[Ca] +")
    Traceback (most recent call last):
    ...
    SyntaxError: unexpected EOF while parsing

`evaluate_formula` checks every formula before it evaluates it, also one that
was stored before the check existed:

    >>> evaluate_formula("[a] if ().__class__ else 0", {"a": 1})
    Traceback (most recent call last):
    ...
    UnsafeFormula: A formula must not use __class__

`UnsafeFormula` is a `ValueError`, so it is one of `FORMULA_ERRORS` and an
analysis with such a formula gets no result instead of an error page:

    >>> issubclass(UnsafeFormula, FORMULA_ERRORS)
    True

    >>> calculate_formula("().__class__", {})
    'Unsafe formula: A formula must not use __class__'


Values of an analysis
.....................

`get_interim_value` returns the value of an interim field as a formula reads
it: a number, a text for an interim of a string type, or `None` when the
interim has no value:

    >>> get_interim_value({"keyword": "a", "value": "1.5"})
    1.5

    >>> get_interim_value({"keyword": "a", "value": "ok", "result_type": "string"})
    u'ok'

    >>> get_interim_value({"keyword": "a", "value": ""}) is None
    True

The value of a numeric interim must be a number:

    >>> get_interim_value({"keyword": "a", "value": "ok"})
    Traceback (most recent call last):
    ...
    ValueError: The value of a is not a number

`get_dependency_values` returns the result of a dependency and its limits, by
the keys a formula refers to them:

    >>> class Dependency(object):
    ...     def getKeyword(self): return "Ca"
    ...     def getLowerDetectionLimit(self): return "0.1"
    ...     def getUpperDetectionLimit(self): return "100"
    ...     def getLowerLimitOfQuantification(self): return "0.5"
    ...     def getUpperLimitOfQuantification(self): return "90"
    ...     def isBelowLowerDetectionLimit(self): return False
    ...     def isAboveUpperDetectionLimit(self): return False
    ...     def isBelowLimitOfQuantification(self): return True
    ...     def isAboveLimitOfQuantification(self): return False

    >>> values = get_dependency_values(Dependency(), 0.3)
    >>> for key in sorted(values):
    ...     print("{} {}".format(key, values[key]))
    Ca 0.3
    Ca.ABOVEUDL 0
    Ca.ABOVEULOQ 0
    Ca.BELOWLDL 0
    Ca.BELOWLLOQ 1
    Ca.BELOWLOQ 1
    Ca.LDL 0.1
    Ca.LLOQ 0.5
    Ca.LOQ 0.5
    Ca.RESULT 0.3
    Ca.UDL 100.0
    Ca.ULOQ 90.0

    >>> evaluate_formula("[Ca] * 2 if [Ca.BELOWLOQ] else [Ca]", values)
    0.6


Test parameters
...............

The test parameters of a calculation are entered as text. `to_test_value`
turns them into what the formula reads: numbers stay numbers, whole numbers
integers, anything else text without the quotes it may be written in:

    >>> to_test_value("5")
    5

    >>> to_test_value("5.5")
    5.5

    >>> to_test_value(10)
    10

    >>> to_test_value("'uncertain'")
    u'uncertain'

    >>> to_test_value("text")
    u'text'

`unquote` removes matching quotes only:

    >>> unquote('"quoted"')
    'quoted'

    >>> unquote("'mixed\"")
    '\'mixed"'

`calculate_formula` calculates the test result of a calculation:

    >>> formula = "[Comment] if [Comment] == 'uncertain' else [Ca] + [Mg]"
    >>> calculate_formula(formula, {"Ca": "5", "Mg": "5", "Comment": "'uncertain'"})
    u'uncertain'

    >>> calculate_formula(formula, {"Ca": "5", "Mg": "5", "Comment": "certain"})
    10.0

A test value is never code either:

    >>> formula = "[Comment] if [Comment] == 'x' else 'no'"
    >>> calculate_formula(formula, {"Comment": "x' or str(1 + 1) or 'x"})
    'no'

Incomplete test parameters leave the result blank:

    >>> calculate_formula("[Ca] + [Mg]", {"Ca": "1"})
    ''

Errors are returned as text, for the test result field to show:

    >>> calculate_formula("[Ca] / [Mg]", {"Ca": "1", "Mg": "0"})
    'Division by 0: float division by zero'

    >>> calculate_formula("[Ca] +", {"Ca": "1"})
    'Syntax Error: unexpected EOF while parsing'

    >>> calculate_formula("nope([Ca])", {"Ca": "1"})
    "Unspecified exception: name 'nope' is not defined"

    >>> calculate_formula("floor([Ca])", {"Ca": "1"},
    ...                   [{"module": "math", "function": "nope"}])
    'Import Error: Could not find member nope of module math'


Calculation previews
....................

Whole-number inputs retain fractions during division. An unused blank field
does not prevent the preview from displaying a result.

    >>> formula = "([Mass] / [Total]) * 100"
    >>> values = {"Mass": "10", "Total": "20", "unused": ""}
    >>> calculate_formula(formula, values)
    50.0

Only the inputs are converted. Constant expressions retain Python 2 division
and explicit floor division still rounds down.

    >>> calculate_formula("10 / 20 * 100")
    0
    >>> calculate_formula("[Mass] // [Total]", values)
    0.0

The edit form fills new test parameters from the interim fields.

    >>> from senaite.core.browser.form.adapters import calculation as adapter
    >>> def preview(form):
    ...     editor = adapter.EditForm(None, None)
    ...     data = editor.update_test_parameters({"form": form})
    ...     return {item["name"]: item["value"] for item in data["updates"]}
    >>> form = {adapter.FIELD_FORMULA: formula}
    >>> for index, keyword in enumerate(("Mass", "Total")):
    ...     prefix = "form.widgets.interim_fields.{}.widgets.".format(index)
    ...     form[prefix + "keyword"] = keyword
    ...     form[prefix + "value"] = values[keyword]
    >>> updates = preview(form)
    >>> updates[adapter.FIELD_TEST_VALUE.format(0)]
    '10'
    >>> updates[adapter.FIELD_TEST_VALUE.format(1)]
    '20'
    >>> updates[adapter.FIELD_TEST_RESULT]
    50.0

An edited value takes precedence over the interim default, even when zero.

    >>> form[adapter.FIELD_TEST_KEYWORD.format(0)] = "Mass"
    >>> form[adapter.FIELD_TEST_VALUE.format(0)] = "15"
    >>> preview(form)[adapter.FIELD_TEST_RESULT]
    75.0
    >>> form[adapter.FIELD_TEST_VALUE.format(0)] = 0
    >>> preview(form)[adapter.FIELD_TEST_RESULT]
    0.0
    >>> preview({adapter.FIELD_FORMULA: ""})[adapter.FIELD_TEST_RESULT]
    ''

The saved test result agrees with the preview.

    >>> from senaite.core.content.calculation import Calculation
    >>> from senaite.core.content.calculation import ICalculationSchema
    >>> class TestCalculation(Calculation):
    ...     def accessor(self, name):
    ...         return ICalculationSchema[name].get
    ...     def mutator(self, name):
    ...         return ICalculationSchema[name].set
    >>> calc = TestCalculation("test-calculation")
    >>> calc.formula = formula
    >>> calc.test_parameters = [{"keyword": k, "value": values[k]}
    ...                         for k in ("Mass", "Total")]
    >>> calc.imports = []
    >>> calc.setTestResult("")
    >>> calc.getTestResult()
    '50.0'
