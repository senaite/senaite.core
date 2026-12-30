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

from AccessControl.Permissions import view as View
from bika.lims import api
from bika.lims.api.security import check_permission
from Products.Five.browser import BrowserView
from senaite.core import logger
from six.moves.urllib.parse import quote
from zExceptions import Unauthorized

# Content types the browser is allowed to display in place
INLINE_CONTENT_TYPES = (
    "image/gif",
    "image/jpeg",
    "image/png",
    "image/webp",
)


class ResolveAttachmentView(BrowserView):
    """Resolve Attachment by UID

    This view is used for attachment image links to attachments
    """

    def __init__(self, context, request):
        self.context = context
        self.request = request

    def __call__(self):
        uid = self.request.get("uid")
        attachment = self.get_attachment(uid)
        if attachment is None:
            logger.error("No attachment found for UID: '{}'".format(uid))
            return
        if not check_permission(View, attachment):
            raise Unauthorized("Not allowed to view this attachment")
        return self.download(attachment)

    def get_attachment(self, uid):
        """Returns the attachment for the given UID

        :param uid: UID of the attachment
        :returns: Attachment object or None
        """
        obj = api.get_object_by_uid(uid, default=None)
        if obj is None:
            return None
        if api.get_portal_type(obj) != "Attachment":
            return None
        return obj

    def get_attachment_info(self, attachment):
        """Returns a dictionary of attachment information
        """
        blob = attachment.getAttachmentFile()

        return {
            "data": blob.data,
            "content_type": blob.content_type,
            "filename": blob.filename,
            "last_modified": api.get_modification_date(attachment),
        }

    def get_content_disposition(self, content_type, filename):
        """Returns the value for the `Content-Disposition` header

        Only images are displayed in place. Any other file is offered as a
        download, so that the browser does not render it in the site.

        :param content_type: Content type of the file
        :param filename: Name of the file
        :returns: Header value
        """
        if content_type in INLINE_CONTENT_TYPES:
            return "inline"
        filename = api.to_utf8(filename or "attachment")
        return "attachment; filename*=UTF-8''{}".format(quote(filename))

    def download(self, attachment):
        info = self.get_attachment_info(attachment)
        data = info.get("data", "")
        content_type = info.get("content_type", "application/octet-stream")
        last_modified = info.get("last_modified")
        disposition = self.get_content_disposition(
            content_type, info.get("filename"))
        response = self.request.response
        set_header = response.setHeader
        set_header("Content-Type", "{}".format(content_type))
        set_header("Content-Length", len(data))
        set_header("Content-Disposition", disposition)
        set_header("X-Content-Type-Options", "nosniff")
        set_header("Last-Modified", last_modified)
        response.write(data)
