# -*- coding: utf-8 -*-

from Products.Five import BrowserView
from Products.Five.browser.pagetemplatefile import ViewPageTemplateFile
from imio.pm.wsclient.config import WS4PMCLIENT_ANNOTATION_KEY
from zope.annotation import IAnnotations


class WSDelibUtilsView(BrowserView):

    template = ViewPageTemplateFile("templates/ws_delib_utils.pt")

    def __call__(self):
        if self.request.form.get("form.submitted", False):
            self.set_ws_annotation()

        return self.template()

    @property
    def annotations(self):
        return IAnnotations(self.context)

    def get_ws_annotation(self):
        return self.annotations.get(WS4PMCLIENT_ANNOTATION_KEY, [])

    def set_ws_annotation(self):
        form = self.request.form
        to_remove = set(int(i) for i in form.get("to_remove", []))
        annotations = [
            annot
            for index, annot in enumerate(self.get_ws_annotation())
            if index not in to_remove
        ]
        add_annot = form.get("add-annot")
        if add_annot and add_annot not in annotations:
            annotations.append(add_annot)
        self.annotations[WS4PMCLIENT_ANNOTATION_KEY] = annotations
