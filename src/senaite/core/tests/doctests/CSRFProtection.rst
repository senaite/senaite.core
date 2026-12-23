CSRF Protection
---------------

SENAITE keeps the automatic CSRF protection of plone.protect. A request of a
logged-in user that writes to the database must carry a valid authenticator,
whatever its method is. Without it, plone.protect discards the changes of the
request, and sends a GET request that answers with a page to a confirmation
page.

The SENAITE registry control panel serves as an example below.

Running this test from the buildout directory::

    bin/test test_textual_doctests -t CSRFProtection


Test Setup
..........

Needed Imports:

    >>> import transaction
    >>> from bika.lims import api
    >>> from plone.app.testing import setRoles
    >>> from plone.app.testing import TEST_USER_ID
    >>> from plone.protect.interfaces import IDisableCSRFProtection
    >>> from senaite.core.interfaces import ISenaiteCore
    >>> from senaite.core.registry import get_registry_record
    >>> from six.moves.urllib.parse import urlencode

Functional Helpers:

    >>> def open_page(view):
    ...     browser.open("{}/{}".format(portal_url, view))
    ...     return browser.url.replace(portal_url + "/", "", 1)

    >>> def open_controlpanel():
    ...     browser.open(controlpanel_url)
    ...     return browser.getForm(id="form", index=0)

    >>> def get_collapse_qc():
    ...     transaction.begin()
    ...     return get_registry_record(collapse_qc)

    >>> def set_collapse_qc(form, collapse):
    ...     control = form.getControl(name=collapse_qc_widget)
    ...     control.value = collapse and ["selected"] or []

    >>> def get_save_query(form, authenticator=None):
    ...     fields = [(name, api.safe_unicode(value).encode("utf-8"))
    ...               for name, value
    ...               in form._form.submit_fields("form.buttons.save")
    ...               if name != "_authenticator"]
    ...     if authenticator:
    ...         fields.append(("_authenticator", authenticator))
    ...     return urlencode(fields)

Variables:

    >>> portal = self.portal
    >>> portal_url = portal.absolute_url()
    >>> controlpanel_url = portal_url + "/@@senaite-controlpanel"
    >>> collapse_qc = "sampleview_collapse_qc_analysis_table"
    >>> collapse_qc_widget = (
    ...     "form.widgets.ISampleViewRegistry.%s:list" % collapse_qc)

A site manager sees every control panel:

    >>> setRoles(portal, TEST_USER_ID, ["Manager"])
    >>> transaction.commit()
    >>> browser = self.getBrowser()


The browser layer
.................

The browser layer of SENAITE does not disable the protection:

    >>> ISenaiteCore.isOrExtends(IDisableCSRFProtection)
    False


Open the control panels
.......................

A page that only reads needs no authenticator, and the control panels only
read when they are opened. If one wrote, plone.protect would send the user to
a confirmation page instead. CMFCore, for example, rewrites the `icon_expr` of
a control panel that has no expression type, such as `string:`, when it lists
the control panels:

    >>> print(open_page("@@overview-controlpanel"))
    @@overview-controlpanel

    >>> print(open_page("@@lims-setup"))
    @@lims-setup

    >>> print(open_page("@@senaite-controlpanel"))
    @@senaite-controlpanel


Save with the authenticator
...........................

The form carries the authenticator of the user:

    >>> get_collapse_qc()
    True

    >>> form = open_controlpanel()
    >>> form.getControl(name="_authenticator").value != ""
    True

The site manager saves the form as usual:

    >>> set_collapse_qc(form, False)
    >>> form.getControl(name="form.buttons.save").click()
    >>> "Changes saved" in browser.contents
    True

    >>> get_collapse_qc()
    False


Save with a wrong authenticator
...............................

plone.protect discards the changes of the POST request. It does so after the
form has run, so the request gets the usual answer of the form, and the error
only goes to the log:

    >>> form = open_controlpanel()
    >>> set_collapse_qc(form, True)
    >>> form.getControl(name="_authenticator").value = "invalid"
    >>> form.getControl(name="form.buttons.save").click()

    >>> get_collapse_qc()
    False


Save on a GET request
.....................

Send the values of the form in the query string of a GET request, with the
save button and without the authenticator:

    >>> form = open_controlpanel()
    >>> set_collapse_qc(form, True)
    >>> token = form.getControl(name="_authenticator").value
    >>> query = get_save_query(form)
    >>> query_with_token = get_save_query(form, authenticator=token)
    >>> "form.buttons.save=Save" in query
    True

plone.protect discards the change and asks the user to confirm the action:

    >>> print(open_page("@@senaite-controlpanel?" + query))
    @@confirm-action?...

    >>> get_collapse_qc()
    False

The same request with the authenticator of the user saves the form:

    >>> print(open_page("@@senaite-controlpanel?" + query_with_token))
    @@senaite-controlpanel

    >>> get_collapse_qc()
    True
