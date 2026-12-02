# -*- coding: utf-8 -*-

from Acquisition import aq_inner
from Acquisition import aq_parent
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


def _get_notice_event_markers():
    """Return the event config marker interfaces used by incoming NOTICE handlers."""
    from Products.urban.browser.cron.notice import IncomingNoticeHandler

    markers = set()
    to_explore = [IncomingNoticeHandler]
    while to_explore:
        handler = to_explore.pop()
        to_explore.extend(handler.__subclasses__())
        if handler.event_config_marker:
            markers.add(handler.event_config_marker)
    return sorted(markers)


def _has_incoming_notice(urban_event):
    """Return True if the urban event was created from an incoming NOTICE notification."""
    annotations = IAnnotations(urban_event, None)
    if annotations is None:
        return False
    notice = annotations.get("notice_notification") or {}
    return bool(notice.get("incoming"))


def markLicencesCreatedViaNotice(context):
    """Mark licences created via NOTICE with ILicenceCreatedViaNoticeWS.

    Only urban events of a type created by the NOTICE cron and created after
    NOTICE_START_DATE are checked, instead of every licence of the instance.
    """
    catalog = api.portal.get_tool("portal_catalog")
    event_brains = catalog(
        object_provides=_get_notice_event_markers(),
        created={"query": NOTICE_START_DATE, "range": "min"},
    )
    total = len(event_brains)
    marked = 0
    for i, brain in enumerate(event_brains, 1):
        urban_event = brain.getObject()
        licence = aq_parent(aq_inner(urban_event))
        if (
            not ILicenceCreatedViaNoticeWS.providedBy(licence)
            and licence.created() >= NOTICE_START_DATE
            and _has_incoming_notice(urban_event)
        ):
            alsoProvides(licence, ILicenceCreatedViaNoticeWS)
            licence.reindexObject(idxs=["object_provides"])
            marked += 1
        if i % 200 == 0 or i == total:
            transaction.commit()
            licence._p_jar.cacheMinimize()
            logger.info("markLicencesCreatedViaNotice: %s/%s events checked", i, total)
    logger.info("markLicencesCreatedViaNotice: done, %s licences marked", marked)
