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

import os
import os.path
import tempfile
import traceback
from collections import OrderedDict

from AccessControl import getSecurityManager
from AccessControl.Permissions import view as View
from bika.lims import api
from bika.lims import logger
from bika.lims import senaiteMessageFactory as _
from bika.lims.api import security
from bika.lims.browser import BrowserView
from bika.lims.utils import createPdf
from bika.lims.utils import to_int
from plone.protect.authenticator import isAnonymousUser
from plone.resource.utils import queryResourceDirectory
from Products.CMFPlone.utils import safe_unicode
from Products.Five.browser.pagetemplatefile import ViewPageTemplateFile
from senaite.app.supermodel import SuperModel
from senaite.core.interfaces import IGetStickerTemplates
from senaite.core.vocabularies.stickers import get_sticker_templates
from zExceptions import Unauthorized
from zope.component import getAdapters
from zope.component.interfaces import ComponentLookupError


class StickerView(BrowserView):
    """Invoked via URL on an object or list of objects from the types
       AnalysisRequest, Sample or ReferenceSample.

       Renders a preview for the objects, a control to allow the user to
       select the sticker template to be invoked and print.

       In order to create a sticker inside an Add-on you have to create a
       directory inside the resource directory

       This defines the resource folder to look for:

       - path: addon/stickers/configure.zcml
           ...
           **Defining stickers for samples and partitions
           <plone:static
             directory="templates"
             type="stickers"
             name="ADDON stickers" />
           ...

       This is how to add general stickers for samples:

       - addon/stickers/templates/

           -- code_39_40x20mm.{css,pt}
           -- other_{sample,ar,partition}_stickers_...

       This is the way to create specific sticker for a content type.

       Note that in this case the directory '/worksheet' should contain the
       sticker templates for worksheet objects.

       - addon/stickers/templates/worksheet
           -- code_...mm.{css,pt}
           -- other_worksheet_stickers_...
    """
    template = ViewPageTemplateFile("templates/stickers_preview.pt")
    stickers_template = ViewPageTemplateFile("templates/stickers.pt")

    def __init__(self, context, request):
        super(StickerView, self).__init__(context, request)
        self.context = context
        self.request = request
        self.current_item = None

    def __call__(self):
        if isAnonymousUser(getSecurityManager().getUser()):
            raise Unauthorized("Login required")

        # Need to generate a PDF with the stickers?
        if self.request.form.get("pdf", "0") == "1":
            response = self.request.response
            response.setHeader("Content-type", "application/pdf")
            response.setHeader("Content-Disposition", "inline")
            response.setHeader("filename", "sticker.pdf")
            pdfstream = self.pdf_from_post()
            return pdfstream

        if not self.get_items():
            logger.warning(
                "Cannot print stickers: no items specified in request")
            self.request.response.redirect(self.context.absolute_url())
            return

        return self.template()

    @property
    def filter_by_type(self):
        """Returns the filter type from the request

        If filter by type is given in the request, only the templates under the
        path with the type name will be given as vocabulary.

        Example:
        If filter_by_type=='worksheet', only *.pt files under a folder with
        filter_by_type as name will be displayed.
        """
        return self.request.get("filter_by_type")

    @property
    def items(self):
        """Returns the selected items from the request
        """
        return self.get_items()

    def get_items(self):
        """Returns a list of SuperModel items
        """
        uids = self.get_uids()
        items = map(lambda uid: SuperModel(uid), uids)
        return self._resolve_number_of_copies(items)

    def get_back_url(self):
        """Calculate the Back URL
        """
        url = api.get_url(self.context)
        portal_type = api.get_portal_type(self.context)
        redirect_contexts = ["Client", "AnalysisRequest", "Samples", "Batch"]
        if portal_type not in redirect_contexts:
            parent = api.get_parent(self.context)
            url = api.get_url(parent)
        # redirect to direct results entry
        setup = api.get_senaite_setup()
        if setup.getImmediateResultsEntry():
            url = "{}/multi_results?uids={}".format(
                url, ",".join(self.get_uids()))
        return url

    def get_uids(self):
        """Parse the UIDs from the request `items` parameter
        """
        uids = filter(None, self.request.get("items", "").split(","))
        if not uids:
            return [api.get_uid(self.context)]
        if not all(map(self.can_view, uids)):
            raise Unauthorized("Not allowed to view these items")
        return uids

    def can_view(self, uid):
        """Checks if the current user is allowed to view the object

        :param uid: UID of the object to print the sticker for
        :returns: True if the object exists and the user is allowed to view it
        """
        obj = api.get_object_by_uid(uid, default=None)
        if obj is None:
            return False
        return security.check_permission(View, obj)

    def get_sticker_template_adapters(self):
        """Query the adapters for IGetStickerTemplates

        Stickers printed from a listing are rendered on the container (e.g. the
        Samples folder), that has no adapter registered, while the items to
        print do have one. Therefore, fall back to the adapters of the items
        when the context itself provides none.

        :returns: list of (name, adapter) tuples
        """
        adapters = self.query_sticker_template_adapters(self.context)
        if adapters:
            return adapters
        return self.get_items_sticker_template_adapters()

    def query_sticker_template_adapters(self, obj):
        """Query the IGetStickerTemplates adapters registered for an object

        :param obj: the object to look the adapters up for
        :returns: list of (name, adapter) tuples
        """
        try:
            return list(getAdapters((obj, ), IGetStickerTemplates))
        except ComponentLookupError:
            logger.debug("No IGetStickerTemplates adapters found for %s."
                         % api.get_path(obj))
            return []

    def get_items_sticker_template_adapters(self):
        """Return the IGetStickerTemplates adapters of the items to print

        :returns: list of (name, adapter) tuples
        """
        adapters = []
        for uid in self.get_uids():
            obj = api.get_object_by_uid(uid, default=None)
            if obj is None:
                continue
            adapters.extend(self.query_sticker_template_adapters(obj))
        return adapters

    def get_available_templates(self):
        """Returns a list of available sticker templates

        Each list item is a dictionary with the following structure:

            {
                "id": <template_id>,
                "title": <teamplate_title>,
                "selected: True/False",
            }

        :returns: list of template info records
        """
        templates = []

        adapters = self.get_sticker_template_adapters()
        has_adapter = len(adapters) > 0
        # Gather all templates offered by the registered adapters
        for name, adapter in adapters:
            templates += adapter(self.request)

        if templates:
            # several items can share the same adapter and templates
            return self.uniquify_templates(templates)

        # A context with no sticker adapter at all must not be offered the
        # whole catalog: return nothing unless an explicit type filter narrows
        # the templates down to a subfolder. Contexts that do have an adapter
        # (even one returning no templates) keep falling back below.
        if not has_adapter and not self.filter_by_type:
            return templates

        # No adapter templates: fall back to the on-disk sticker templates,
        # scoped by the type filter when given.
        selected_template = self.get_selected_template()
        for temp in get_sticker_templates(filter_by_type=self.filter_by_type):
            out = temp
            out["selected"] = temp.get("id", "") == selected_template
            templates.append(out)

        return templates

    def uniquify_templates(self, templates):
        """Remove duplicate template records, preserving the order

        A template that is selected takes precedence over the same template
        coming from another adapter without the selected flag set.

        :param templates: list of template info records
        :returns: list of template info records without duplicates
        """
        unique = OrderedDict()
        for template in templates:
            template_id = template.get("id")
            existing = unique.get(template_id)
            if existing and existing.get("selected"):
                continue
            unique[template_id] = template
        return list(unique.values())

    def getSelectedTemplateCSS(self):
        """Looks for the CSS file from the selected template and return its
           contents.

        If the selected template is default.pt, looks for a file named
        default.css in the stickers path and return its contents. If no CSS
        file found, retrns an empty string
        """
        template = self.get_selected_template()
        # Look for the CSS
        content = ""
        if template.find(":") >= 0:
            # A template from another add-on
            prefix, template = template.split(":")
            templates_dir = self._getStickersTemplatesDirectory(prefix)
            if not os.path.exists(templates_dir):
                return
            css = "{0}.css".format(template[:-3])
            if css in os.listdir(templates_dir):
                path = "%s/%s.css" % (templates_dir, template[:-3])
                if os.path.isfile(path):
                    with open(path, "r") as content_file:
                        content = content_file.read()
        else:
            this_dir = os.path.dirname(os.path.abspath(__file__))
            templates_dir = os.path.join(this_dir, "templates/stickers/")
            # Only use the directory asked in "filter_by_type"
            if self.filter_by_type:
                templates_dir = templates_dir + "/" + self.filter_by_type
            path = "%s/%s.css" % (templates_dir, template[:-3])
            if os.path.isfile(path):
                with open(path, "r") as content_file:
                    content = content_file.read()
        return content

    def render_stickers(self):
        """Render the outer stickers template

        NOTE: We wrapped the outer sticker template into a separate template to
              allow subclasses easier overrides.
        """
        return self.stickers_template()

    def render_sticker(self, item):
        """Renders the next available sticker.

        Uses the template specified in the request ('template' parameter) by
        default. If no template defined in the request, uses the default
        template set by default in Setup > Stickers.

        If the template specified doesn't exist, uses the default bika.lims'
        Code_128_1x48mm.pt template (was sticker_small.pt).
        """
        self.current_item = item
        templates_dir = "templates/stickers"
        embedt = self.get_selected_template()
        if not embedt:
            return "<div class='text-center py-5'>{}</div>".format(
                _("Please select a sticker template"))
        if embedt.find(":") >= 0:
            prefix, embedt = embedt.split(":")
            templates_dir = self._getStickersTemplatesDirectory(prefix)
            if not os.path.exists(templates_dir):
                return
        elif self.filter_by_type:
            templates_dir = "/".join([templates_dir, self.filter_by_type])
        fullpath = os.path.join(templates_dir, embedt)

        try:
            embed = ViewPageTemplateFile(fullpath)
            return embed(self, item=item)
        except Exception:
            exc = traceback.format_exc()
            msg = "<div class='error'>{} - {} '{}':<pre>{}</pre></div>".format(
                item.id, _("Failed to load sticker"), embedt, exc)
            return msg

    def getItemsURL(self):
        """Used in stickers_preview.pt
        """
        req_items = self.get_uids()
        req_items = req_items or [api.get_uid(self.context)]
        req = "{}?items={}".format(self.request.URL, ",".join(req_items))
        return req

    def _getStickersTemplatesDirectory(self, resource_name):
        """Returns the paths for the directory containing the css and pt files
        for the stickers deppending on the filter_by_type.

        :param resource_name: The name of the resource folder.
        :type resource_name: string
        :returns: a string as a path
        """
        templates_dir =\
            queryResourceDirectory("stickers", resource_name).directory
        if self.filter_by_type:
            templates_dir = templates_dir + "/" + self.filter_by_type
        return templates_dir

    def pdf_from_post(self):
        """Returns a pdf stream with the stickers
        """
        html = self.request.form.get("html")
        style = self.request.form.get("style")
        reporthtml = "<html><head>{0}</head><body>{1}</body></html>"
        reporthtml = reporthtml.format(style, html)
        reporthtml = safe_unicode(reporthtml).encode("utf-8")
        pdf_fn = tempfile.mktemp(suffix=".pdf")
        pdf_file = createPdf(htmlreport=reporthtml, outfile=pdf_fn)
        return pdf_file

    def _resolve_number_of_copies(self, items):
        """For the given objects generate as many copies as the desired number
        of stickers.

        :param items: list of objects whose stickers are going to be previewed.
        :type items: list
        :returns: list containing n copies of each object in the items list
        :rtype: list
        """
        copied_items = []
        for obj in items:
            for copy in range(self.get_copies_count()):
                copied_items.append(obj)
        return copied_items

    def get_copies_count(self):
        """Return the copies_count number request parameter

        :returns: the number of copies for each sticker as stated
        in the request
        :rtype: int
        """
        setup = api.get_senaite_setup()
        default_num = setup.getDefaultNumberOfCopies()
        request_num = self.request.form.get("copies_count")
        return to_int(request_num, default_num)

    def get_selected_template(self):
        """Return the selected template
        """
        template_id = self.request.get("template")
        if template_id:
            return template_id

        if self.filter_by_type:
            templates = get_sticker_templates(
                filter_by_type=self.filter_by_type)
            template_id = templates[0].get("id", "") if templates else ""
            if template_id:
                return template_id

        adapters = self.get_sticker_template_adapters()
        for name, adapter in adapters:
            default_template = getattr(adapter, "default_template", None)
            if not default_template:
                continue
            return default_template

        # rely on the default setup template
        setup = api.get_senaite_setup()
        size = self.request.get("size", "")
        if size == "small":
            return setup.getSmallStickerTemplate()
        elif size == "large":
            return setup.getLargeStickerTemplate()
        auto_sticker_tpl = setup.getAutoStickerTemplate()
        if not auto_sticker_tpl:
            # Handle an edge case when the LIMS setup has not been saved yet
            templates = get_sticker_templates(
                filter_by_type=self.filter_by_type)
            return templates[0].get("id", "") if templates else ""
        return auto_sticker_tpl
