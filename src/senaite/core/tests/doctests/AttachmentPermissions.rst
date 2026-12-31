Attachment permissions
----------------------

Attachments are resolved by their UID for the images of the results
interpretation, and they are managed in the attachments section of a sample.
Both views only handle the attachments the current user is allowed to see or
to manage.

Running this test from the buildout directory:

    bin/test test_textual_doctests -t AttachmentPermissions


Test Setup
..........

Imports:

    >>> from DateTime import DateTime
    >>> from bika.lims import api
    >>> from bika.lims.utils.analysisrequest import create_analysisrequest
    >>> from bika.lims.workflow import doActionFor as do_action_for
    >>> from plone import api as ploneapi
    >>> from plone.app.testing import TEST_USER_ID
    >>> from plone.app.testing import TEST_USER_NAME
    >>> from plone.app.testing import TEST_USER_PASSWORD
    >>> from plone.app.testing import login
    >>> from plone.app.testing import logout
    >>> from plone.app.testing import setRoles
    >>> from six import StringIO
    >>> from zExceptions import Unauthorized
    >>> from zope.annotation.interfaces import IAnnotations

Variables:

    >>> portal = self.portal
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

    >>> def new_sample(client, contact, services=None):
    ...     values = {
    ...         "Client": client.UID(),
    ...         "Contact": contact.UID(),
    ...         "DateSampled": date_now,
    ...         "SampleType": sampletype.UID(),
    ...     }
    ...     uids = map(api.get_uid, services or [service])
    ...     sample = create_analysisrequest(client, request, values, uids)
    ...     do_action_for(sample, "receive")
    ...     return sample

    >>> def resolve(uid):
    ...     request.form["uid"] = uid
    ...     response = request.response
    ...     response.headers.clear()
    ...     response.stdout = StringIO()
    ...     view = api.get_view("resolve_attachment", portal, request)
    ...     view()
    ...     return response

The view remembers the permissions of the user for the request, which is the
same for all users in this test:

    >>> def attachments_view(sample, **form):
    ...     IAnnotations(request).pop("plone.memoize", None)
    ...     request.form.clear()
    ...     request.form.update(form)
    ...     request.environ["HTTP_REFERER"] = api.get_url(sample)
    ...     return api.get_view("attachments_view", sample, request)

    >>> def exists(uid):
    ...     return api.get_object_by_uid(uid, default=None) is not None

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

Each sample gets an image, the sample of the second client a web page as
well:

    >>> image_a = sample_a.createAttachment("GIF89a", "image.gif")
    >>> image_b = sample_b.createAttachment("GIF89a", "image.gif")
    >>> page_b = sample_b.createAttachment(
    ...     "<script>alert(1)</script>", "page.html")
    >>> image_b.getAttachmentFile().setContentType("image/gif")
    >>> page_b.getAttachmentFile().setContentType("text/html")

    >>> uid_image_a = api.get_uid(image_a)
    >>> uid_image_b = api.get_uid(image_b)
    >>> uid_page_b = api.get_uid(page_b)


Resolve an attachment
.....................

A lab manager gets the image, to be displayed in place:

    >>> response = resolve(uid_image_b)
    >>> response.getHeader("Content-Type")
    'image/gif'
    >>> response.getHeader("Content-Disposition")
    'inline'

Any other file is offered as a download, so that the browser does not render
it in the site:

    >>> response = resolve(uid_page_b)
    >>> response.getHeader("Content-Type")
    'text/html; charset=utf-8'
    >>> response.getHeader("Content-Disposition")
    "attachment; filename*=UTF-8''page.html"
    >>> response.getHeader("X-Content-Type-Options")
    'nosniff'

Only attachments are resolved:

    >>> response = resolve(api.get_uid(sample_b))
    >>> response.getHeader("Content-Disposition") is None
    True

The user of the second client gets the image of the own sample:

    >>> login(portal, "user-b")
    >>> response = resolve(uid_image_b)
    >>> response.getHeader("Content-Disposition")
    'inline'

The user of the first client does not:

    >>> login(portal, "user-a")
    >>> resolve(uid_image_b)
    Traceback (most recent call last):
    ...
    Unauthorized: Not allowed to view this attachment

Neither does a visitor without a login:

    >>> logout()
    >>> resolve(uid_image_b)
    Traceback (most recent call last):
    ...
    Unauthorized: Not allowed to view this attachment


Access the attachments view
...........................

The view to manage the attachments requires the permission to view the
sample. A lab manager can access it:

    >>> login(portal, TEST_USER_NAME)
    >>> sample_b.restrictedTraverse("@@attachments_view") is not None
    True

The user of the first client cannot access the view of the sample of the
second client:

    >>> login(portal, "user-a")
    >>> sample_b.restrictedTraverse("@@attachments_view")
    Traceback (most recent call last):
    ...
    Unauthorized: ...

Neither can a visitor without a login:

    >>> logout()
    >>> sample_b.restrictedTraverse("@@attachments_view")
    Traceback (most recent call last):
    ...
    Unauthorized: ...


Manage the attachments of a sample
..................................

A lab manager can remove an attachment of the sample:

    >>> login(portal, TEST_USER_NAME)
    >>> view = attachments_view(
    ...     sample_a, attachments=[{"UID": uid_image_a, "delete": True}])
    >>> url = view.action_update()
    >>> exists(uid_image_a)
    False

An attachment of another sample is refused:

    >>> view = attachments_view(
    ...     sample_a, attachments=[{"UID": uid_image_b, "delete": True}])
    >>> view.action_update()
    Traceback (most recent call last):
    ...
    Unauthorized: Not allowed to update this attachment

    >>> exists(uid_image_b)
    True

Only the fields of the attachments section are updated, the file is kept:

    >>> view = attachments_view(sample_b, attachments=[{
    ...     "UID": uid_image_b,
    ...     "AttachmentKeys": "chart",
    ...     "AttachmentFile": "changed"}])
    >>> url = view.action_update()
    >>> image_b.getAttachmentKeys()
    'chart'
    >>> image_b.getAttachmentFile().data
    'GIF89a'

The attachment of an analysis can be removed as long as the analysis can be
edited. A sample with two analyses, one of them with an attachment:

    >>> service_2 = api.create(bika_setup.bika_analysisservices,
    ...     "AnalysisService", title="Ca", Category=category, Keyword="Ca")
    >>> sample_c = new_sample(client_a, contact_a, [service, service_2])
    >>> analysis_c = sample_c.getAnalyses(full_objects=True)[0]
    >>> image_c = sample_c.createAttachment("GIF89a", "image.gif")
    >>> sample_c.setAttachment([])
    >>> analysis_c.setAttachment([image_c])
    >>> uid_image_c = api.get_uid(image_c)

While the analysis can be edited, the lab manager is allowed to delete its
attachment:

    >>> view = attachments_view(sample_c)
    >>> view.can_delete_attachment(uid_image_c)
    True

Once the result is submitted, the analysis cannot be edited anymore, while the
sample is still open:

    >>> analysis_c.setResult("7")
    >>> submitted = do_action_for(analysis_c, "submit")
    >>> api.get_review_status(analysis_c)
    'to_be_verified'
    >>> api.get_review_status(sample_c)
    'sample_received'

The lab manager is allowed to delete attachments of the sample, but not the
attachment of this analysis:

    >>> view = attachments_view(
    ...     sample_c, attachments=[{"UID": uid_image_c, "delete": True}])
    >>> view.can_delete_attachments()
    True
    >>> view.can_delete_attachment(uid_image_c)
    False
    >>> view.action_update()
    Traceback (most recent call last):
    ...
    Unauthorized: Not allowed to delete this attachment

    >>> exists(uid_image_c)
    True

A new attachment can only be assigned to an analysis of the sample:

    >>> analysis_b = sample_b.getAnalyses(full_objects=True)[0]
    >>> attachments_a = len(client_a.objectValues("Attachment"))
    >>> view = attachments_view(
    ...     sample_a, AttachmentFile_file="data",
    ...     Analysis=api.get_uid(analysis_b))
    >>> view.action_add()
    Traceback (most recent call last):
    ...
    Unauthorized: Not allowed to add attachments to this analysis

    >>> analysis_b.getAttachment()
    []

No attachment was created for the refused request:

    >>> len(client_a.objectValues("Attachment")) == attachments_a
    True

The user of the second client has no permission to manage the attachments of
the own sample:

    >>> login(portal, "user-b")
    >>> view = attachments_view(
    ...     sample_b, attachments=[{"UID": uid_image_b, "delete": True}])
    >>> view.action_update()
    Traceback (most recent call last):
    ...
    Unauthorized: Not allowed to update attachments

    >>> view = attachments_view(sample_b, AttachmentFile_file="data")
    >>> view.action_add()
    Traceback (most recent call last):
    ...
    Unauthorized: Not allowed to add attachments

    >>> login(portal, TEST_USER_NAME)
    >>> exists(uid_image_b)
    True


Add an attachment in a worksheet
................................

A worksheet with the analysis of the first sample:

    >>> analysis_a = sample_a.getAnalyses(full_objects=True)[0]
    >>> worksheet = api.create(portal.worksheets, "Worksheet")
    >>> worksheet.addAnalyses([analysis_a])

A new attachment can only be assigned to an analysis of the worksheet:

    >>> view = attachments_view(
    ...     worksheet, AttachmentFile_file="data",
    ...     Analysis=api.get_uid(analysis_b))
    >>> view.action_add_to_ws()
    Traceback (most recent call last):
    ...
    Unauthorized: Not allowed to add attachments to this analysis

    >>> analysis_b.getAttachment()
    []

    >>> view = attachments_view(
    ...     worksheet, AttachmentFile_file="data",
    ...     Analysis=api.get_uid(analysis_a))
    >>> url = view.action_add_to_ws()
    >>> len(analysis_a.getAttachment())
    1

The user of a client has no permission to add attachments to a worksheet:

    >>> login(portal, "user-a")
    >>> view = attachments_view(
    ...     worksheet, AttachmentFile_file="data",
    ...     Analysis=api.get_uid(analysis_a))
    >>> view.action_add_to_ws()
    Traceback (most recent call last):
    ...
    Unauthorized: Not allowed to add attachments

    >>> login(portal, TEST_USER_NAME)
    >>> len(analysis_a.getAttachment())
    1

Neither the user of a client nor a visitor without a login can access the
view of the worksheet:

    >>> login(portal, "user-a")
    >>> worksheet.restrictedTraverse("@@attachments_view")
    Traceback (most recent call last):
    ...
    Unauthorized: ...

    >>> logout()
    >>> worksheet.restrictedTraverse("@@attachments_view")
    Traceback (most recent call last):
    ...
    Unauthorized: ...

    >>> login(portal, TEST_USER_NAME)
