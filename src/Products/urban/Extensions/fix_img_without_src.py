# -*- coding: utf-8 -*-

from Products.CMFCore.utils import getToolByName
from Products.urban.interfaces import IGenericLicence

import logging
import re
import transaction

logger = logging.getLogger("urban: fix img without src")

IMG_WITHOUT_SRC = re.compile(
    r"""<img\b(?![^>]*\bsrc\s*=\s*["']?[^"'\s>])[^>]*>""", re.IGNORECASE
)


def fix_img_without_src(self):
    catalog = getToolByName(self, "portal_catalog")
    brains = catalog(object_provides=IGenericLicence.__identifier__)
    report = []
    fixed = 0
    with_img = 0

    for brain in brains:
        description = brain.Description or ""
        if "img" not in description.lower():
            continue
        licence = brain.getObject()
        with_img += 1
        field = licence.getField("description")
        raw = field and field.getRaw(licence) or ""
        if not IMG_WITHOUT_SRC.search(raw):
            licence._p_invalidate()
            continue
        path = brain.getPath()
        report.append(
            "{0} : {1}".format(path, ", ".join(IMG_WITHOUT_SRC.findall(raw)))
        )
        field.set(licence, IMG_WITHOUT_SRC.sub("", raw), mimetype="text/html")
        licence.reindexObject(idxs=["Description", "SearchableText"])
        fixed += 1
        if fixed % 100 == 0:
            transaction.commit()
        logger.info("Fixed {0}".format(path))

    if fixed % 100 != 0:
        transaction.commit()
    header = "{0}/{1} licences with <img>, {2} with <img> without src fixed".format(
        with_img,
        len(brains),
        len(report),
    )
    return "\n".join([header, ""] + report)
