Upgrade console: commit each step
---------------------------------

The upgrade console (`senaite-upgrade`) keeps all steps of a run in one
transaction. For a long upgrade, e.g. from 2.5 with more than a hundred
steps, `--commit-each` (or `autocommit on` in the console) commits every
successful step and stops at the first failing one. The failing step is
rolled back, so the profile stays at the last step that succeeded and the
next run continues from there.

Running this test from the buildout directory::

    bin/test test_textual_doctests -t UpgradeConsoleAutocommit


Test Setup
..........

Needed Imports:

    >>> import transaction
    >>> from senaite.core.scripts import _upgrade
    >>> from senaite.core.scripts._upgrade import UpgradeConsole

Variables:

    >>> portal = self.portal
    >>> setup = portal.portal_setup
    >>> profile_id = "senaite.core.tests:autocommit"

The console asks before it enters the post mortem debugger. Nobody answers
in a test:

    >>> _upgrade.ask = lambda *args, **kw: False
    >>> import senaite.core.scripts._console as console_module
    >>> console_module.ask = lambda *args, **kw: False

Functional Helpers:

    >>> class Step(object):
    ...     def __init__(self, dest, fail=False):
    ...         self.id = "step-%s" % dest
    ...         self.dest = (dest, )
    ...         self.fail = fail
    ...     def doStep(self, setup):
    ...         portal = setup.aq_parent
    ...         portal._autocommit_steps = getattr(
    ...             portal, "_autocommit_steps", ()) + (self.dest[0], )
    ...         if self.fail:
    ...             raise ValueError("step %s failed" % self.dest[0])

    >>> def info(dest, fail=False):
    ...     return {"step": Step(dest, fail), "ssource": "-",
    ...             "sdest": dest, "title": "Step %s" % dest}

    >>> def new_console(autocommit):
    ...     console = UpgradeConsole(portal.aq_parent, portal)
    ...     console.profile_id = profile_id
    ...     console.autocommit = autocommit
    ...     return console

    >>> def committed_steps():
    ...     transaction.abort()
    ...     return getattr(portal, "_autocommit_steps", ())

    >>> setup.setLastVersionForProfile(profile_id, ("1", ))
    >>> transaction.commit()


Each successful step is committed
.................................

    >>> console = new_console(autocommit=True)
    >>> console._run_infos([info("2"), info("3")])
    OK   - -> 2  Step 2 ...
         profile senaite.core.tests:autocommit now at version 2
         committed
    OK   - -> 3  Step 3 ...
         profile senaite.core.tests:autocommit now at version 3
         committed
    <BLANKLINE>
    2 of 2 step(s) succeeded in 0:00:00
    Slowest steps:
    ...

Nothing is left to commit:

    >>> console.dirty
    False

An abort keeps the changes of both steps and the version:

    >>> committed_steps()
    ('2', '3')

    >>> setup.getLastVersionForProfile(profile_id)
    ('3',)


The run stops at the first failing step
.......................................

    >>> console = new_console(autocommit=True)
    >>> console._run_infos([info("4"), info("5", fail=True), info("6")])
    OK   - -> 4  Step 4 ...
         profile senaite.core.tests:autocommit now at version 4
         committed
    FAIL - -> 5  Step 5 ...
    Traceback (most recent call last):
    ...
    ValueError: step 5 failed
    <BLANKLINE>
         rolled back to the state before this operation
         stopped: the steps before were committed, run again to continue from this step
    <BLANKLINE>
    1 of 3 step(s) succeeded in 0:00:00
    Slowest steps:
    ...

The change of the failing step is rolled back, the last step never ran, and
the profile stays at the last step that succeeded:

    >>> committed_steps()
    ('2', '3', '4')

    >>> setup.getLastVersionForProfile(profile_id)
    ('4',)


Without autocommit nothing is committed
.......................................

    >>> console = new_console(autocommit=False)
    >>> console._run_infos([info("5"), info("6")])
    OK   - -> 5  Step 5 ...
    ...
    2 of 2 step(s) succeeded in 0:00:00
    ...

    >>> console.dirty
    True

    >>> committed_steps()
    ('2', '3', '4')

    >>> setup.getLastVersionForProfile(profile_id)
    ('4',)


Switching autocommit in the console
...................................

    >>> console = new_console(autocommit=False)
    >>> console.do_autocommit("on")
    autocommit is on

    >>> console.prompt
    '(upgrade senaite.core.tests:autocommit autocommit) '

    >>> console.do_autocommit("off")
    autocommit is off

It is not switched on while changes are pending:

    >>> console.dirty = True
    >>> console.do_autocommit("on")
    Commit or abort the pending changes first.

    >>> console.autocommit
    False

Restore the prompts:

    >>> from senaite.core.scripts._console import ask
    >>> _upgrade.ask = ask
    >>> console_module.ask = ask
