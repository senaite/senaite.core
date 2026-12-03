Number of samples of a batch
----------------------------

The batches listing shows the number of samples of each batch. Partitions are
not counted, as the listing of samples does not show them either, and neither
are samples that are cancelled, invalid or rejected.

Running this test from the buildout directory:

    bin/test test_textual_doctests -t BatchNumberOfSamples


Test Setup
..........

Needed Imports:

    >>> from bika.lims import api
    >>> from bika.lims.utils.analysisrequest import create_analysisrequest
    >>> from bika.lims.utils.analysisrequest import create_partition
    >>> from bika.lims.workflow import doActionFor as do_action_for
    >>> from DateTime import DateTime
    >>> from plone.app.testing import setRoles
    >>> from plone.app.testing import TEST_USER_ID

Variables:

    >>> portal = self.portal
    >>> request = self.request
    >>> setup = portal.setup
    >>> bikasetup = portal.bika_setup

We need to create some basic objects for the test:

    >>> setRoles(portal, TEST_USER_ID, ["LabManager", "Manager"])
    >>> client = api.create(portal.clients, "Client", Name="Happy Hills",
    ...                     ClientID="HH")
    >>> contact = api.create(client, "Contact", Firstname="Rita",
    ...                      Lastname="Mohale")
    >>> sampletype = api.create(setup.sampletypes, "SampleType",
    ...                         title="Water", Prefix="W")
    >>> labcontact = api.create(bikasetup.bika_labcontacts, "LabContact",
    ...                         Firstname="Lab", Lastname="Manager")
    >>> department = api.create(setup.departments, "Department",
    ...                         title="Chemistry", Manager=labcontact)
    >>> category = api.create(setup.analysiscategories, "AnalysisCategory",
    ...                       title="Metals", Department=department)
    >>> Cu = api.create(bikasetup.bika_analysisservices, "AnalysisService",
    ...                 title="Copper", Keyword="Cu", Category=category.UID())

    >>> batch = api.create(portal.batches, "Batch", title="Test batch")

Helper to create a sample in the batch:

    >>> def new_sample():
    ...     values = {
    ...         "Client": client.UID(),
    ...         "Contact": contact.UID(),
    ...         "DateSampled": DateTime(),
    ...         "SampleType": sampletype.UID(),
    ...         "Batch": batch.UID(),
    ...     }
    ...     return create_analysisrequest(client, request, values, [Cu.UID()])


Samples of the batch
....................

A batch without samples has none:

    >>> batch.getNumberOfSamples()
    0

Every sample of the batch is counted:

    >>> sample1 = new_sample()
    >>> sample2 = new_sample()
    >>> sample3 = new_sample()
    >>> batch.getNumberOfSamples()
    3

Partitions are not counted:

    >>> success = do_action_for(sample1, "receive")
    >>> partition = create_partition(sample1, request, sample1.getAnalyses())
    >>> partition.getBatch() == batch
    True

    >>> batch.getNumberOfSamples()
    3

Cancelled samples are not counted:

    >>> success = do_action_for(sample2, "cancel")
    >>> api.get_review_status(sample2)
    'cancelled'

    >>> batch.getNumberOfSamples()
    2

Rejected samples are not counted:

    >>> setup.setEnableRejectionWorkflow(True)
    >>> success = do_action_for(sample3, "reject")
    >>> api.get_review_status(sample3)
    'rejected'

    >>> batch.getNumberOfSamples()
    1

Invalid samples are not counted, but their retests are:

    >>> sample4 = new_sample()
    >>> success = do_action_for(sample4, "receive")
    >>> bikasetup.setSelfVerificationEnabled(True)
    >>> for analysis in sample4.getAnalyses(full_objects=True):
    ...     analysis.setResult(12)
    ...     submitted = do_action_for(analysis, "submit")
    ...     verified = do_action_for(analysis, "verify")
    >>> bikasetup.setSelfVerificationEnabled(False)

    >>> batch.getNumberOfSamples()
    2

    >>> success = do_action_for(sample4, "invalidate")
    >>> api.get_review_status(sample4)
    'invalid'

    >>> retest = sample4.getRetest()
    >>> retest.getBatch() == batch
    True

    >>> batch.getNumberOfSamples()
    2
