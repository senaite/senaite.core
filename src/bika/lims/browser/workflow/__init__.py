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

import collections
import six
import time

from AccessControl import getSecurityManager
from AccessControl.Permissions import view as View
from bika.lims import api
from bika.lims import bikaMessageFactory as _
from bika.lims import logger
from bika.lims.api import security
from bika.lims.interfaces import IWorkflowActionAdapter
from bika.lims.interfaces import IWorkflowActionUIDsAdapter
from bika.lims.workflow import doActionFor as do_action_for
from plone.protect.authenticator import isAnonymousUser
from Products.DCWorkflow.Guard import Guard
from zExceptions import Unauthorized
from zope.component import queryMultiAdapter
from zope.interface import implements


def get_guard_without_expression(transition):
    """Returns a guard with the permissions, roles and groups of the guard
    of the transition, but without its expression

    :param transition: Transition definition of a workflow
    :returns: Guard, or None if the transition has no guard
    """
    guard = transition.guard
    if guard is None:
        return None
    plain = Guard()
    plain.permissions = guard.permissions
    plain.roles = guard.roles
    plain.groups = guard.groups
    return plain


def is_transition_permitted(obj, action):
    """Checks if the current user is allowed to do the transition in the
    current state of the object

    The expression of the guard is not evaluated: it may depend on values
    that are saved right before the transition, e.g. the result of an
    analysis on submit. Use this to decide if such values can be saved.

    :param obj: Content object
    :param action: ID of the transition
    :returns: True if the state of the object has the transition and the
        user holds the permissions, roles and groups its guard requires
    """
    wf_tool = api.get_tool("portal_workflow")
    sm = getSecurityManager()
    for workflow in wf_tool.getWorkflowsFor(obj):
        state = workflow._getWorkflowStateOf(obj)
        if state is None or action not in state.transitions:
            continue
        transition = workflow.transitions.get(action)
        if transition is None:
            continue
        guard = get_guard_without_expression(transition)
        if guard is None or guard.check(sm, workflow, obj):
            return True
    return False


class RequestContextAware(object):

    def __init__(self, context, request):
        self.context = context
        self.request = request
        self.back_url = self.context.absolute_url()

    def redirect(self, redirect_url=None, message=None, level="info"):
        """Redirect with a message
        """
        if redirect_url is None:
            redirect_url = self.get_redirect_url()
        if message is not None:
            self.add_status_message(message, level)
        return self.request.response.redirect(redirect_url)

    def get_redirect_url(self):
        """Lookup the redirect URL
        """
        # Allow to set redirect_url in the request
        redirect_url = self.request.get("redirect_url")
        if not redirect_url:
            # fall back to view attribute
            return self.back_url
        return redirect_url

    def add_status_message(self, message, level="info"):
        """Set a portal status message
        """
        return self.context.plone_utils.addPortalMessage(message, level)

    def get_uids(self):
        """Returns a uids list of the objects this action must be performed
        against to. If no values for uids param found in the request, returns
        the uid of the current context
        """
        uids = self.get_uids_from_request()
        if not uids and api.is_object(self.context):
            uids = [api.get_uid(self.context)]
        return uids

    def get_uids_from_request(self):
        """Returns a list of uids from the request
        """
        uids = self.request.get("uids", "")
        if isinstance(uids, six.string_types):
            uids = uids.split(",")
        unique_uids = collections.OrderedDict().fromkeys(uids).keys()
        return filter(api.is_uid, unique_uids)

    def get_action(self):
        """Returns the action to be taken from the request. Returns None if no
        action is found
        """
        action = self.request.get("workflow_action_id", None)
        action = self.request.get("workflow_action", action)
        if not action:
            return None

        # A condition in the form causes Plone to sometimes send two actions
        # This usually happens when the previous action was not managed properly
        # and the request was not able to complete, so the previous form value
        # is kept, together with the new one.
        if type(action) in (list, tuple):
            actions = list(set(action))
            if len(actions) > 0:
                logger.warn("Multiple actions in request: {}. Fallback to '{}'"
                            .format(repr(actions), actions[-1]))
            action = actions[-1]
        return action


class WorkflowActionHandler(RequestContextAware):
    """Handler in charge of processing workflow action requests from views and
    if necessary, delegates actions to third-party subscribers/adapters.
    """
    def __init__(self, context, request):
        super(WorkflowActionHandler, self).__init__(context, request)

        # TODO This "context_uid" dance is probably no longer necessary
        self.request["context_uid"] = ""
        if api.is_object(self.context):
            self.request["context_uid"] = api.get_uid(self.context)

    def get_objects(self, uids):
        """Returns the objects for the UIDs, in the same order

        :param uids: UIDs of the objects the action is done against
        :returns: List of objects
        :raises Unauthorized: if the current user is not allowed to view
            one of the objects
        """
        objects = []
        for uid in uids:
            obj = api.get_object_by_uid(uid, default=None)
            if obj is None:
                continue
            if not security.check_permission(View, obj):
                raise Unauthorized("Not allowed to view this object")
            objects.append(obj)
        return objects

    def __call__(self):
        if isAnonymousUser(getSecurityManager().getUser()):
            raise Unauthorized("Login required")

        # Get the id of the action to be performed
        action = self.get_action()
        if not action:
            return self.redirect(message=_("No action defined."), level="error")

        # Get the UIDs of the objects the action needs to be done against
        uids = self.get_uids()
        if not uids:
            return self.redirect(message=_("No items selected."),
                                 level="warning")

        # Find out if there is an adapter registered for the current context
        # able to handle the requested action
        adapter_name = "workflow_action_{}".format(action)
        adapter = queryMultiAdapter((self.context, self.request),
                                    interface=IWorkflowActionAdapter,
                                    name=adapter_name)
        if not adapter:
            # No adapter found, use the generic one
            adapter = WorkflowActionGenericAdapter(self.context, self.request)
        else:
            adapter_module = adapter.__module__
            adapter_class = adapter.__class__.__name__
            logger.info("Action '{}' managed by {}.{}"
                        .format(action, adapter_module, adapter_class))

        # Only handle objects the user is allowed to view
        objects = self.get_objects(uids)

        # Handle the action
        if IWorkflowActionUIDsAdapter.providedBy(adapter):
            return adapter(action, map(api.get_uid, objects))

        return adapter(action, objects)


class WorkflowActionGenericAdapter(RequestContextAware):
    """General purpose adapter for processing workflow action requests
    """
    implements(IWorkflowActionAdapter)

    def __call__(self, action, objects):
        """Performs the given action to the objects passed in
        """
        transitioned = self.do_action(action, objects)
        if not transitioned:
            return self.redirect(message=_("No changes made."), level="warning")

        # TODO Here we could handle subscriber adapters here?

        # Redirect the user to success page
        return self.success(transitioned)

    def do_action(self, action, objects):
        """Performs the workflow transition passed in and returns the list of
        objects that have been successfully transitioned
        """

        start = time.time()
        transitioned = []
        for obj in objects:
            obj = api.get_object(obj)
            success, message = do_action_for(obj, action)
            if success:
                transitioned.append(obj)

        end = time.time()
        logger.info("Action '{}' for {} objects took {:.2f}s".format(
            action, len(transitioned), end-start))
        return transitioned

    def get_permitted(self, action, objects):
        """Returns the objects the current user is allowed to do the action
        for, see `is_transition_permitted`

        Adapters that save values before the transition takes place use
        this to leave the other objects untouched.
        """
        return filter(lambda obj: is_transition_permitted(obj, action),
                      objects)

    def is_context_only(self, objects):
        """Returns whether the action applies to the current context only
        """
        if len(objects) > 1:
            return False
        return self.context in objects

    def success(self, objects, message=None):
        """Redirects the user to success page with informative message
        """
        if self.is_context_only(objects):
            return self.redirect(message=_("Changes saved."))

        ids = map(api.get_id, objects)
        if not message:
            message = _("Saved items: {}").format(", ".join(ids))
        return self.redirect(message=message)

    def get_form_value(self, form_key, object_brain_uid, default=None):
        """Returns a value from the request's form for the given uid, if any
        """
        if form_key not in self.request.form:
            return default

        uid = object_brain_uid
        if not api.is_uid(uid):
            uid = api.get_uid(object_brain_uid)

        values = self.request.form.get(form_key)
        if isinstance(values, list):
            if len(values) == 0:
                return default
            if len(values) > 1:
                logger.warn("Multiple set of values for {}".format(form_key))
            values = values[0]

        return values.get(uid, default)
