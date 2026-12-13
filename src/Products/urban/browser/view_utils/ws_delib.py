# -*- coding: utf-8 -*-

from Products.Five import BrowserView
from Products.Five.browser.pagetemplatefile import ViewPageTemplateFile
from imio.pm.wsclient.config import WS4PMCLIENT_ANNOTATION_KEY
from plone.protect import CheckAuthenticator
from plone.protect import PostOnly
from zExceptions import BadRequest
from zope.annotation import IAnnotations

import re


PATTERN = re.compile(r"^[A-Za-z0-9_.-]+$")


class WSDelibUtilsView(BrowserView):

    template = ViewPageTemplateFile("templates/ws_delib_utils.pt")

    def __call__(self):
        if self.request.form.get("form.submitted", False):
            PostOnly(self.request)
            CheckAuthenticator(self.request)
            self.set_ws_annotation()
            return self.request.response.redirect(
                "{}/@@ws-delib-utils".format(self.context.absolute_url())
            )

        return self.template()

    @property
    def annotations(self):
        return IAnnotations(self.context)

    def get_ws_annotation(self):
        return self.annotations.get(WS4PMCLIENT_ANNOTATION_KEY, [])

    def get_add_annot(self):
        value = self.request.form.get("add-annot", "")
        if not isinstance(value, basestring):
            raise BadRequest("add-annot must be a single value")
        value = value.strip()
        if value and not PATTERN.match(value):
            raise BadRequest("Invalid annotation value: {!r}".format(value))
        return value

    def set_ws_annotation(self):
        form = self.request.form
        add_annot = self.get_add_annot()
        to_remove = set(int(i) for i in form.get("to_remove", []))
        annotations = [
            annot
            for index, annot in enumerate(self.get_ws_annotation())
            if index not in to_remove
        ]
        if add_annot and add_annot not in annotations:
            annotations.append(add_annot)
        if annotations != list(self.get_ws_annotation()):
            self.annotations[WS4PMCLIENT_ANNOTATION_KEY] = annotations
