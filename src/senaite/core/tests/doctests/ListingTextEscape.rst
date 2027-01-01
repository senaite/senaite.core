Text in links and listings
--------------------------

A listing renders the value of a column as HTML. Text that a user has entered
is escaped, so that it is displayed as text and not interpreted as markup.

Running this test from the buildout directory:

    bin/test test_textual_doctests -t ListingTextEscape


Test Setup
..........

Imports:

    >>> from DateTime import DateTime
    >>> from bika.lims import api
    >>> from bika.lims.browser.clientfolder import ClientFolderContentsView
    >>> from bika.lims.utils import get_email_link
    >>> from bika.lims.utils import get_link
    >>> from bika.lims.utils import get_link_for
    >>> from bika.lims.utils import get_phone_link
    >>> from bika.lims.utils.analysisrequest import create_analysisrequest
    >>> from plone import api as ploneapi
    >>> from plone.app.testing import TEST_USER_ID
    >>> from plone.app.testing import setRoles
    >>> from senaite.core.browser.clients.client.contacts.view import \
    ...     ClientContactsView
    >>> from senaite.core.browser.samples.view import SamplesView

Variables:

    >>> portal = self.portal
    >>> request = self.request
    >>> setup = portal.setup
    >>> bika_setup = portal.bika_setup
    >>> date_now = DateTime().strftime("%Y-%m-%d")
    >>> markup = "<img src=x onerror=alert(1)>"
    >>> escaped = "&lt;img src=x onerror=alert(1)&gt;"

Functional helpers:

    >>> def get_item(view, uid):
    ...     items = view.folderitems()
    ...     return filter(lambda item: item["uid"] == uid, items)[0]

Test user:

    >>> setRoles(portal, TEST_USER_ID, ["Manager", "LabManager"])


Links
.....

The text of a link is escaped:

    >>> get_link("http://example.com", value=markup, csrf=False)
    u'<a href="http://example.com" >&lt;img src=x onerror=alert(1)&gt;</a>'

    >>> get_link("http://example.com", value="Salt & Pepper", csrf=False)
    u'<a href="http://example.com" >Salt &amp; Pepper</a>'

And so is the target of a link:

    >>> get_link('x" onmouseover="alert(1)', value="Link")
    u'<a href="x&quot; onmouseover=&quot;alert(1)" >Link</a>'

Markup that does not come from user input, e.g. an icon, can be passed in
without escaping:

    >>> get_link("info", value="<i class='icon'></i>", escape=False)
    u'<a href="info" ><i class=\'icon\'></i></a>'

The links to an email address and to a phone number are escaped as well:

    >>> get_email_link(markup)
    u'<a href="mailto:&lt;img src=x onerror=alert(1)&gt;"
    >&lt;img src=x onerror=alert(1)&gt;</a>'

    >>> escaped in get_phone_link(markup)
    True
    >>> markup in get_phone_link(markup)
    False


Clients listing
...............

A client with markup in its name and in its contact details:

    >>> client = api.create(portal.clients, "Client",
    ...     title=markup, ClientID=markup, Phone=markup, Fax=markup)

    >>> escaped in get_link_for(client)
    True
    >>> markup in get_link_for(client)
    False

The listing displays the name, the ID, the phone and the fax as text:

    >>> view = ClientFolderContentsView(portal.clients, request)
    >>> view.before_render()
    >>> item = get_item(view, api.get_uid(client))
    >>> columns = ["title", "ClientID", "Phone", "Fax"]
    >>> all(map(lambda col: escaped in item["replace"][col], columns))
    True
    >>> any(map(lambda col: markup in item["replace"][col], columns))
    False


Samples listing
...............

A sample with markup in the fields the client fills in, registered by a user
with markup in the name:

    >>> user = ploneapi.user.get(userid=TEST_USER_ID)
    >>> user.setMemberProperties({"fullname": markup})

    >>> sampletype = api.create(setup.sampletypes, "SampleType",
    ...     Prefix="water", MinimumVolume="100 ml")
    >>> category = api.create(setup.analysiscategories, "AnalysisCategory",
    ...     title="Water")
    >>> service = api.create(bika_setup.bika_analysisservices,
    ...     "AnalysisService", title="PH", Category=category, Keyword="PH")
    >>> contact = api.create(client, "Contact",
    ...     Firstname="Client", Surname="Contact")
    >>> values = {
    ...     "Client": client.UID(),
    ...     "Contact": contact.UID(),
    ...     "DateSampled": date_now,
    ...     "SampleType": sampletype.UID(),
    ...     "ClientOrderNumber": markup,
    ...     "ClientReference": markup,
    ...     "ClientSampleID": markup,
    ... }
    >>> sample = create_analysisrequest(
    ...     client, request, values, [service.UID()])

The listing displays them as text, and the names of the client and of the
user too:

    >>> view = SamplesView(portal.samples, request)
    >>> view.roles = ["Manager"]
    >>> view.member = ploneapi.user.get_current()
    >>> item = get_item(view, api.get_uid(sample))
    >>> columns = [
    ...     "getClientOrderNumber", "getClientReference", "getClientSampleID",
    ...     "Client", "ClientID", "Creator"]
    >>> all(map(lambda col: escaped in item["replace"][col], columns))
    True
    >>> any(map(lambda col: markup in item["replace"][col], columns))
    False

The values themselves are not changed:

    >>> item["getClientOrderNumber"] == markup
    True


Contacts listing
................

A contact of the client with markup in the name and in the phone numbers:

    >>> contact = api.create(client, "Contact", Firstname=markup,
    ...     Surname="Contact", BusinessPhone=markup, MobilePhone=markup)

The listing displays them as text:

    >>> view = ClientContactsView(client, request)
    >>> item = get_item(view, api.get_uid(contact))
    >>> columns = ["getFullname", "getBusinessPhone", "getMobilePhone"]
    >>> all(map(lambda col: escaped in item["replace"][col], columns))
    True
    >>> any(map(lambda col: markup in item["replace"][col], columns))
    False
