Sticker permissions
-------------------

The sticker view renders the stickers of the objects passed in, and turns the
HTML of the preview into a PDF. It requires a login and the permission to view
the objects, and the PDF only includes resources of this site.

Running this test from the buildout directory:

    bin/test test_textual_doctests -t StickerPermissions


Test Setup
..........

Imports:

    >>> import os
    >>> import tempfile
    >>> from DateTime import DateTime
    >>> from bika.lims import api
    >>> from bika.lims.utils import get_local_path
    >>> from bika.lims.utils import senaite_url_fetcher
    >>> from bika.lims.utils.analysisrequest import create_analysisrequest
    >>> from plone import api as ploneapi
    >>> from plone.app.testing import TEST_USER_ID
    >>> from plone.app.testing import TEST_USER_NAME
    >>> from plone.app.testing import TEST_USER_PASSWORD
    >>> from plone.app.testing import login
    >>> from plone.app.testing import logout
    >>> from plone.app.testing import setRoles
    >>> from zExceptions import Unauthorized

Variables:

    >>> portal = self.portal
    >>> portal_url = portal.absolute_url()
    >>> request = self.request
    >>> setup = portal.setup
    >>> bika_setup = portal.bika_setup
    >>> date_now = DateTime().strftime("%Y-%m-%d")

Functional helpers:

    >>> def new_client(name, client_id):
    ...     client = api.create(portal.clients, "Client",
    ...                         Name=name, ClientID=client_id)
    ...     contact = api.create(client, "Contact",
    ...                          Firstname=name, Surname="Contact")
    ...     user = ploneapi.user.create(
    ...         email="{}@example.com".format(client_id.lower()),
    ...         username="user-{}".format(client_id.lower()),
    ...         password=TEST_USER_PASSWORD)
    ...     contact.setUser(user)
    ...     return client, contact

    >>> def new_sample(client, contact):
    ...     values = {
    ...         "Client": client.UID(),
    ...         "Contact": contact.UID(),
    ...         "DateSampled": date_now,
    ...         "SampleType": sampletype.UID(),
    ...     }
    ...     return create_analysisrequest(
    ...         client, request, values, [service.UID()])

    >>> def sticker_view(context, **form):
    ...     request.form.clear()
    ...     request.form.update(form)
    ...     for key in ("items", "pdf", "html", "style"):
    ...         request.other.pop(key, None)
    ...     return api.get_view("sticker", context, request)

Test user:

    >>> setRoles(portal, TEST_USER_ID, ["Manager", "LabManager"])

Setup objects:

    >>> sampletype = api.create(setup.sampletypes, "SampleType",
    ...     Prefix="water", MinimumVolume="100 ml")
    >>> category = api.create(setup.analysiscategories, "AnalysisCategory",
    ...     title="Water")
    >>> service = api.create(bika_setup.bika_analysisservices,
    ...     "AnalysisService", title="PH", Category=category, Keyword="PH")

Two clients, each with a contact that is linked to a user, and a sample:

    >>> client_a, contact_a = new_client("Alpha", "A")
    >>> client_b, contact_b = new_client("Beta", "B")
    >>> sample_a = new_sample(client_a, contact_a)
    >>> sample_b = new_sample(client_b, contact_b)
    >>> uid_sample_a = api.get_uid(sample_a)
    >>> uid_sample_b = api.get_uid(sample_b)

A file of the server with a secret:

    >>> secret = tempfile.NamedTemporaryFile(suffix=".txt")
    >>> secret.write("secret")
    >>> secret.flush()
    >>> secret_url = "file://{}".format(secret.name)


Resources of the PDF
....................

The request of the tests has no host:

    >>> request.environ["HTTP_HOST"] = "nohost"

A `data:` URL holds its content itself and is fetched:

    >>> resource = senaite_url_fetcher("data:text/plain;base64,aGVsbG8=")
    >>> sorted(resource.keys())
    [...'string'...]

A resource of this site is fetched by its path:

    >>> get_local_path(portal_url)
    '/plone'

    >>> get_local_path(api.get_url(client_a)) == api.get_path(client_a)
    True

A file of the server is not a resource of this site:

    >>> get_local_path(secret_url) is None
    True

    >>> senaite_url_fetcher(secret_url)
    Traceback (most recent call last):
    ...
    ValueError: Not a resource of this site, refused to fetch 'file://...'

Neither is the resource of another host, also when its path exists in this
site:

    >>> get_local_path("http://example.com/image.png") is None
    True

    >>> get_local_path("http://example.com/plone/clients") is None
    True

    >>> senaite_url_fetcher("http://localhost:8080/manage")
    Traceback (most recent call last):
    ...
    ValueError: Not a resource of this site, refused to fetch 'http://...'

Nor a URL with another scheme:

    >>> get_local_path("ftp://nohost/plone") is None
    True


Access the sticker view
.......................

A lab manager gets the stickers of the samples of both clients:

    >>> items = ",".join([uid_sample_a, uid_sample_b])
    >>> view = sticker_view(portal.samples, items=items)
    >>> len(view.get_items())
    2

The PDF is rendered without the file of the server. An attachment would be
embedded in the PDF as a compressed file:

    >>> style = '<link rel="attachment" href="{}">'.format(secret_url)
    >>> view = sticker_view(portal, pdf="1", html="<p>Sticker</p>", style=style)
    >>> pdf = view()
    >>> pdf[:4]
    '%PDF'
    >>> "EmbeddedFile" in pdf
    False

The user of the first client gets the stickers of the own sample, but not
those of the sample of the second client:

    >>> login(portal, "user-a")
    >>> view = sticker_view(client_a, items=uid_sample_a)
    >>> len(view.get_items())
    1

    >>> view = sticker_view(client_a, items=items)
    >>> view()
    Traceback (most recent call last):
    ...
    Unauthorized: Not allowed to view these items

A visitor without a login gets nothing:

    >>> logout()
    >>> view = sticker_view(portal, items=uid_sample_b)
    >>> view()
    Traceback (most recent call last):
    ...
    Unauthorized: Login required

    >>> view = sticker_view(portal, pdf="1", html="<p>Sticker</p>", style=style)
    >>> view()
    Traceback (most recent call last):
    ...
    Unauthorized: Login required

    >>> login(portal, TEST_USER_NAME)
    >>> secret.close()
