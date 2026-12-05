# -*- coding: utf-8 -*-

from DateTime import DateTime
from Products.urban.interfaces import ILicenceCreatedViaNoticeWS
from plone import api
from zope.annotation.interfaces import IAnnotations
from zope.interface import alsoProvides

import logging
import transaction


logger = logging.getLogger("urban: notice")


# NOTICE cron handling is released since Products.urban 2.9.0 (2026-01-20)
NOTICE_START_DATE = DateTime("2026-01-01")

# Licence types that the NOTICE cron can create
NOTICE_LICENCE_TYPES = (
    "Article65",
    "CODT_Article127",
    "CODT_UniqueBorderingLicence",
    "CODT_UniqueLicence",
    "EnvClassBordering",
    "EnvClassOne",
    "EnvClassThree",
    "EnvClassTwo",
)


def _has_incoming_notice(urban_event):
    """Return True if the urban event was created from an incoming NOTICE notification."""
    annotations = IAnnotations(urban_event, None)
    if annotations is None:
        return False
    notice = annotations.get("notice_notification") or {}
    return bool(notice.get("incoming"))


def markLicencesCreatedViaNotice(context):
    """Mark licences created via NOTICE with ILicenceCreatedViaNoticeWS.

    Only licences of a type the NOTICE cron can create, created after
    NOTICE_START_DATE and not already marked are checked, instead of every
    licence of the instance.
    Urban events are not indexed in the catalog , so the
    query is done on licences and their events are read with getAllEvents().
    """
    catalog = api.portal.get_tool("portal_catalog")
    already_marked = set(
        brain.getPath()
        for brain in catalog(object_provides=ILicenceCreatedViaNoticeWS.__identifier__)
    )
    licence_brains = [
        brain
        for brain in catalog(
            portal_type=NOTICE_LICENCE_TYPES,
            created={"query": NOTICE_START_DATE, "range": "min"},
        )
        if brain.getPath() not in already_marked
    ]
    total = len(licence_brains)
    marked = 0
    for i, brain in enumerate(licence_brains, 1):
        licence = brain.getObject()
        if any(_has_incoming_notice(event) for event in licence.getAllEvents()):
            alsoProvides(licence, ILicenceCreatedViaNoticeWS)
            licence.reindexObject(idxs=["object_provides"])
            marked += 1
        if i % 200 == 0 or i == total:
            transaction.commit()
            licence._p_jar.cacheMinimize()
            logger.info(
                "markLicencesCreatedViaNotice: %s/%s licences checked", i, total
            )
    logger.info("markLicencesCreatedViaNotice: done, %s licences marked", marked)
