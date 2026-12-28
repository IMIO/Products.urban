# -*- coding: utf-8 -*-
from DateTime import DateTime
from Products.Archetypes.event import ObjectInitializedEvent
from Products.CMFPlone.utils import safe_unicode
from Products.Five import BrowserView
from Products.urban import UrbanMessage as _
from Products.urban.contentrules.notice import NoticeImportFailedEvent
from Products.urban.contentrules.notice import NoticeImportSucceededEvent
from Products.urban.interfaces import IBaseBuildLicence
from Products.urban.interfaces import IEnvironmentBase
from Products.urban.interfaces import ILicenceCreatedViaNoticeWS
from Products.urban.notice.exceptions import ErrorProcessingNotificationException
from Products.urban.notice.exceptions import FailedGettingRecentNotificationsException
from Products.urban.notice.exceptions import NoImplementationFoundException
from Products.urban.notice.exceptions import NoLicenceFoundException
from Products.urban.notice.exceptions import NotificationAlreadyHandledException
from Products.urban.services import notice
from Products.urban.utils import is_same_person
from StringIO import StringIO
from datetime import datetime
from plone import api
from plone.api.exc import InvalidParameterError
from plone.i18n.normalizer import idnormalizer
from plone.stringinterp.interfaces import IContextWrapper
from random import randint
from time import sleep
from zope.annotation.interfaces import IAnnotations
from zope.event import notify
from zope.i18n import translate
from zope.interface import alsoProvides
from zope.lifecycleevent import ObjectModifiedEvent

import logging
import transaction


logger = logging.getLogger("urban: Notice Cron")


class ImportFromNoticeView(BrowserView):
    """Get new notification from Notice API"""

    last_import_date_key = (
        "Products.urban.browser.notice_settings.INoticeSettings.last_import_date"
    )
    failed_notifications_key = (
        "Products.urban.browser.notice_settings.INoticeSettings.failed_notifications"
    )
    successful_notice_events_to_notify_by_email_key = "Products.urban.browser.notice_settings.INoticeSettings.successful_notice_events_to_notify_by_email"

    def __call__(self):

        self._initialize()
        if not self.notice_service.is_setup:
            logger.info(u"Skipping NOTICe cron import (not set up)")
            return "OK"

        self._add_random_sleep()
        self.notify_successful_imports_from_previous_tick()
        self._retry_failed_notifications()
        self._process_fresh_notifications()
        self._save_progress()
        return "OK"

    def _initialize(self):
        """Initialize service and configuration values."""

        self.notice_service = notice.WebserviceNotice()
        self.retry_failed_notifications = self.request.form.get("retry") == "1"
        self.last_import_date = (
            api.portal.get_registry_record(
                self.last_import_date_key,
                default=datetime(2000, 1, 1),
            )
            or datetime(2000, 1, 1)
        )
        self.latest_successful_date = self.last_import_date
        self.failed_notifications = (
            api.portal.get_registry_record(
                self.failed_notifications_key,
                default=[],
            )
            or []
        )
        self.already_handled_notifications = []

    def _add_random_sleep(self):
        """
        Add a random sleep to cron-based requests, to avoid swarming the NOTICe API.
        TEMPORARY FIX !
        """

        if not self.retry_failed_notifications:
            delay = randint(1, 1800)
            logger.info(u"Delaying NOTICe cron call by %s seconds", delay)
            sleep(delay)

    def notify_successful_imports_from_previous_tick(self):
        """
        Triggers successful NOTICe content rule on events previously imported.

        Origin of this method:
            in case of a ConflictError after the cron tick,
            the changes can be lost and the cron task restarts from nothing.
            The problem is that a successful import email has already been sent to users.
            Differing this action avoids this,
            as queued event objects to notify are checked for existence first.

        Warning:
            there is always a risk of losing emails if they are sent too quickly.
        Temporary solution:
            the sleep call after a successful content rule execution.
        """
        events_to_notify = (
            api.portal.get_registry_record(
                self.successful_notice_events_to_notify_by_email_key,
                default=[],
            )
            or []
        )
        handled_events = []

        for event_path in events_to_notify:
            event = api.content.get(path=event_path)
            if not event:
                handled_events.append(event_path)
                logger.warning(
                    "Skipping notification of missing NOTICe event: %s", event_path
                )
            else:
                annotations = IAnnotations(event)
                key = "notice_notification"
                notice = annotations.get(key, {})
                incoming = notice.get("incoming", {})
                notice_id = incoming.get("notice_id")
                notice_type = incoming.get("notice_type")

                try:
                    args = {
                        "notice_id": notice_id,
                        "notice_type": translate(
                            notice_type, "urban", context=self.request
                        ),
                    }
                    event_wrapper = IContextWrapper(event)(**args)
                    notify(NoticeImportSucceededEvent(event_wrapper))
                    handled_events.append(event_path)
                    logger.info(
                        "Triggered notification of successfully imported NOTICe event: %s",
                        event_path,
                    )
                    sleep(
                        5
                    )  # reduces risk of losing emails (happens when sending them too quickly)
                except Exception:
                    logger.exception(
                        u"Failed to emit NoticeImportSucceededEvent for notice_id=%s",
                        notice_id,
                    )

        leftover_events = [
            event_path
            for event_path in events_to_notify
            if event_path not in handled_events
        ]
        if events_to_notify != leftover_events:
            api.portal.set_registry_record(
                self.successful_notice_events_to_notify_by_email_key,
                leftover_events,
            )
        logger.info("Notified successfully imported NOTICe events")

    def _retry_failed_notifications(self):
        """Retry processing of previously failed notifications, if requested."""
        if not self.retry_failed_notifications or not self.failed_notifications:
            return

        logger.info(u"Retrying %d failed notifications", len(self.failed_notifications))
        remaining_failed = []

        for failed_notice_id in self.failed_notifications:
            if failed_notice_id in self.already_handled_notifications:
                continue
            self.already_handled_notifications.append(failed_notice_id)
            savepoint = transaction.savepoint()
            try:
                self._handle_notification(failed_notice_id)
                logger.info(u"Retried notification %s succeeded", failed_notice_id)
            except NotificationAlreadyHandledException:
                savepoint.rollback()
                logger.warning(
                    u"Ignoring import of existing notification %s",
                    failed_notice_id,
                )
            except Exception as exc:
                savepoint.rollback()
                custom_exc = ErrorProcessingNotificationException(
                    failed_notice_id, exc, retry=True
                )
                logger.exception(
                    u"%s",
                    custom_exc,
                )
                self._notify_import_error(
                    failed_notice_id,
                    error_message=custom_exc.get_error_report(),
                )
                remaining_failed.append(failed_notice_id)

        api.portal.set_registry_record(
            self.failed_notifications_key,
            remaining_failed,
        )
        self.failed_notifications = remaining_failed

    def _process_fresh_notifications(self):
        """Process new notifications from the Notice API."""

        fresh_notifications = self._get_notice_notifications()
        for notification in fresh_notifications:

            notice_id = notification["noticeId"]
            notif_last_status_date = datetime.strptime(
                notification["status"]["date"][0:26],
                "%Y-%m-%dT%H:%M:%S.%f",
            )
            if notif_last_status_date <= self.last_import_date:
                continue

            if notice_id in self.failed_notifications:
                continue

            if notice_id in self.already_handled_notifications:
                continue
            self.already_handled_notifications.append(notice_id)

            savepoint = transaction.savepoint()
            try:
                self._handle_notification(notice_id)
                if notif_last_status_date > self.latest_successful_date:
                    self.latest_successful_date = notif_last_status_date
                logger.info(u"Notification %s succeeded", notice_id)
            except NotificationAlreadyHandledException:
                savepoint.rollback()
                logger.warning(
                    u"Ignoring import of existing notification %s",
                    notice_id,
                )
            except Exception as exc:
                savepoint.rollback()
                custom_exc = ErrorProcessingNotificationException(notice_id, exc)
                logger.exception(
                    u"%s",
                    custom_exc,
                )
                self._notify_import_error(
                    notice_id,
                    error_message=custom_exc.get_error_report(),
                )
                self.failed_notifications.append(notice_id)

    def _save_progress(self):
        """Save the progress markers and failed notifications."""

        if self.latest_successful_date > self.last_import_date:
            api.portal.set_registry_record(
                self.last_import_date_key,
                self.latest_successful_date,
            )
            logger.info(
                u"Updated last_import_date to %s",
                self.latest_successful_date.isoformat(),
            )

        api.portal.set_registry_record(
            self.failed_notifications_key,
            self.failed_notifications,
        )
        if self.failed_notifications:
            logger.warning(
                u"%d notification(s) recorded as failed", len(self.failed_notifications)
            )

    def _get_notice_notifications(self):
        notifications = []
        try:
            notifications = self.notice_service.get_notifications()
        except Exception as exc:
            custom_exc = FailedGettingRecentNotificationsException(exc)
            logger.exception(
                u"%s",
                custom_exc,
            )
            self._notify_import_error(
                error_message=custom_exc.get_error_report(),
            )
        return notifications

    def _notify_import_error(self, notice_id="", error_message=""):
        try:
            args = {
                "notice_id": notice_id,
                "notice_error": error_message,
            }
            urban_folder = api.portal.get().urban
            event_wrapper = IContextWrapper(urban_folder)(**args)
            notify(NoticeImportFailedEvent(event_wrapper))
        except Exception:
            logger.exception(
                u"Failed to emit NoticeImportFailedEvent for notice_id=%s",
                notice_id,
            )

    def _handle_notification(self, notice_id):
        handler = None
        detailed_notification = self.notice_service.get_notification(
            notice_id,
        )

        # TWICE (PE/PU, PM)

        if detailed_notification.notice_type == "TRANSFERT_DOSSIER":
            handler = NewLicenceHandler
        elif detailed_notification.notice_type == "TRANSFERT_DOSSIER_DRC":
            handler = MissingPartDepositHandler
        elif detailed_notification.notice_type == "TRANSFERT_DOSSIER_PM":
            handler = ModificationDepositHandler
        elif detailed_notification.notice_type == "NOTIF_COMPLETUDE1_INCOMPLET_COMMUNE":
            handler = IncompleteHandler
        elif detailed_notification.notice_type in (
            "NOTIF_COMPLETUDE1_IRRECEVABLE_COMMUNE",
            "NOTIF_COMPLETUDE1_NON_RECEVABLE_COMMUNE",
            "NOTIF_COMPLETUDE2_IRRECEVABLE_COMMUNE",
            "NOTIF_COMPLETUDE2_NON_RECEVABLE_COMMUNE",
            "PM_NOTIF_IRRECEVABLE_COMMUNE",
        ):
            handler = InadmissibleHandler
        elif detailed_notification.notice_type in (
            "DEMANDE_EP",
            "DEMANDE_EP_DOSSIER_PRECEDENT",
        ):
            handler = PublicSurveyHandler
        elif detailed_notification.notice_type == "DEMANDE_EP_EXTRA":
            handler = BorderingPublicSurveyHandler
        elif detailed_notification.notice_type in (
            "NOTIFICATION_PROROGATION_COMMUNE",
            "PM_PROROGATION_COURRIER_COMMUNE",
        ):
            handler = DeadlineExtensionHandler
        elif detailed_notification.notice_type in (
            "ABANDON_COMMUNE",
            "PM_ABANDON_COMMUNE",
            "PM_ABANDON_COMMUNE_FTFD",
            "ABANDON_COMMUNE_MANUELLE",
            "PM_ABANDON_COMMUNE_EP",
            "PM_ABANDON_COMMUNE_EP_FTFD",
        ):
            handler = AbandonHandler
        elif detailed_notification.notice_type in (
            "NOTIFICATION_RS_COMMUNE",
            "NOTIFICATION_RS_COMMUNE_RETARD",
            "NOTIFICATION_RS_COMMUNE_RETARD_SFD",
            "NOTIFICATION_PAS_ENVOI_RS",
            "NOTIFICATION_PAS_ENVOI_RS_SFD",
            "PM_RS_PAS_ENVOYE",
            "PM_RS_PAS_ENVOYE_SFD",
            "PM_ENVOI_RS_HD_COMMUNE",
            "PM_ENVOI_RS_HD_SFD_COMMUNE",
            "PM_ENVOI_RS_COMMUNE",
        ):
            handler = SummaryReportHandler
        elif detailed_notification.notice_type in (
            "NOTIFICATION_DECISION_COMMUNE",
            "NOTIFICATION_DEC_RS_COMMUNE",
            "NOTIFICATION_DECRS_REFUS_TACITE_COMMUNE",
            "PM_ENVOI_DECISION_FT_COURRIER_COMMUNE",
            "PM_RS_DECISION_COMMUNE",
            "PM_REFUS_TACITE_COMMUNE",
        ):
            handler = DecisionSPWHandler
        elif detailed_notification.notice_type in (
            "ARRET_PLAN_MODIF_COMMUNE",
            "ARRET_PLAN_MODIF_COMMUNE_MANUELLE",
        ):
            handler = StopForAmendedPlansHandler

        # Article 65

        elif detailed_notification.notice_type == "REVISION_CP_FT_ENVOI_COMMUNE":
            handler = SpecialConditionsRevisionDepositHandler

        elif detailed_notification.notice_type in (
            "NOTIFICATION_RECEVABILITE_ART65_COMMUNE",
            "NOTIFICATION_RECEVABILITE_SANSEP_ART65_COMMUNE",
        ):
            handler = SpecialConditionsPublicSurveyHandler

        elif (
            detailed_notification.notice_type
            == "NOTIFICATION_NON_RECEVABILITE_ART65_COMMUNE"
        ):
            handler = SpecialConditionsInadmissibleHandler

        elif detailed_notification.notice_type in (
            "ART65_ENVOI_PROJET_COMMUNE",
            "ART65_ENVOI_TARDIF_AVISFT_COURRIER_COMMUNE",
        ):
            handler = SpecialConditionsRevisionProjectHandler

        elif detailed_notification.notice_type in (
            "ART65_FTAC_DECISION_COURRIER_COMMUNE",
            "ART65_AVIS_FT_COURRIER_COMMUNE",
            "ART65_REFUS_TACITE_COURRIER_COMMUNE",
        ):
            handler = SpecialConditionsDecisionSPWHandler

        elif detailed_notification.notice_type == "ART65_ABANDON_COMMUNE":
            handler = SpecialConditionsAbandonHandler
        elif detailed_notification.notice_type == "ACTE_CONSTITUTION_SURETE_COMMUNE":
            handler = ProvisionOfSecurityHandler

        # PPEIE

        elif detailed_notification.notice_type == "PPEIE_DESIGNATION_COMMUNES":
            handler = PPEIEDesignationHandler

        # RECOURS ARNE

        elif detailed_notification.notice_type in (
            "REC_AR_COMMUNE_DEPOT",
            "REC_AR_COMMUNE",
        ):
            handler = RecourseDepositHandler

        # GESPER

        elif detailed_notification.notice_type in (
            "DEMANDE_AVIS_OBLIGATOIRE_PLAN_INITIAL_1_ERE_INSTANCE",
            # "DEMANDE_AVIS_OBLIGATOIRE_PLAN_INITIAL_2_EME_INSTANCE",
            # "DEMANDE_AVIS_OBLIGATOIRE_PLAN_MODIFIE_2_EME_INSTANCE",
            "DEMANDE_AVIS_FACULTATIF_PLAN_INITIAL_1_ERE_INSTANCE",
            # "DEMANDE_AVIS_FACULTATIF_PLAN_INITIAL_2_EME_INSTANCE",
            # "DEMANDE_AVIS_FACULTATIF_PLAN_MODIFIE_2_EME_INSTANCE",
        ):
            handler = GesperPublicSurveyHandler
        elif detailed_notification.notice_type in (
            "DEMANDE_ENQUETE_PUBLIQUE_PLAN_INITIAL_1_ERE_INSTANCE",
            # "DEMANDE_ENQUETE_PUBLIQUE_PLAN_INITIAL_2_EME_INSTANCE",
            # "DEMANDE_ENQUETE_PUBLIQUE_PLAN_MODIFIE_2_EME_INSTANCE",
        ):
            handler = GesperPublicSurveyHandler
        elif detailed_notification.notice_type in (
            "DEMANDE_ANNONCE_PROJET_PLAN_INITIAL_1_ERE_INSTANCE",
            # "DEMANDE_ANNONCE_PROJET_PLAN_INITIAL_2_EME_INSTANCE",
            # "DEMANDE_ANNONCE_PROJET_PLAN_MODIFIE_2_EME_INSTANCE",
        ):
            handler = GesperPublicSurveyHandler
        elif detailed_notification.notice_type in (
            "DEMANDE_AVIS_OBLIGATOIRE_PLAN_MODIFIE_1_ERE_INSTANCE",
            "DEMANDE_AVIS_FACULTATIF_PLAN_MODIFIE_1_ERE_INSTANCE",
            "DEMANDE_ENQUETE_PUBLIQUE_PLAN_MODIFIE_1_ERE_INSTANCE",
            "DEMANDE_ANNONCE_PROJET_PLAN_MODIFIE_1_ERE_INSTANCE",
            "PM_EP_COURRIER_COMMUNE",
        ):
            handler = GesperAmendedPlansSPWHandler
        elif detailed_notification.notice_type in (
            "DECISION_GESPER_1_ERE_INSTANCE",
            # "DECISION_GESPER_2_EME_INSTANCE",
        ):
            handler = GesperDecisionSPWHandler
        elif detailed_notification.notice_type in (
            "NOTIF_LIBRE_AVEC_REPONSE_1_ERE_INSTANCE",
            "NOTIF_LIBRE_SANS_REPONSE_1_ERE_INSTANCE",
            "NOTIF_LIBRE_AVEC_REPONSE_2_EME_INSTANCE",
            "NOTIF_LIBRE_SANS_REPONSE_2_EME_INSTANCE",
        ):
            handler = GesperFreeNotificationSPWHandler
        elif detailed_notification.notice_type in ("ACTE_CESSION_COMMUNE",):
            handler = CessionSpwHandler
        elif detailed_notification.notice_type == "NOTIFICATION_ABANDON_COMMUNE":
            handler = AbandonRegisterModificationSpwHandler
        elif detailed_notification.notice_type == "RECEPTION_RECOURS_2_EME_INSTANCE":
            handler = ReceptionRecourseHandler
        else:
            raise NoImplementationFoundException(detailed_notification.notice_type)

        if handler:
            handler(detailed_notification, self.request).process()


class IncomingNoticeHandler(object):
    event_config_marker = None
    create_licence_if_missing = False
    # Set to False when the event config TALCondition only forbids manual
    # creation (e.g. "python: False") and must not block the NOTICe import
    check_event_creation = True

    def __init__(self, notification, request):
        self.notification = notification
        self.request = request
        self.licence = notification.licence
        self.event = None

    def process(self):
        if self.licence:
            self.ensure_no_duplicates()
            self.update_licence()
        elif self.create_licence_if_missing:
            self.create_licence()
        else:
            raise NoLicenceFoundException(
                self.notification.reference,
                self.notification.referenceFT,
                self.notification.referenceFT_PM,
                self.notification.referenceDGATLP,
            )
        self.create_incoming_event()
        self.import_documents()
        self.do_licence_transition()
        self.enqueue_successful_import_notification()

    def create_licence(self):
        self.licence = api.content.create(
            container=self.notification.container, **self.notification.serialize()
        )
        alsoProvides(self.licence, ILicenceCreatedViaNoticeWS)
        if IBaseBuildLicence.providedBy(self.licence):
            self.licence.setUsage("not_applicable")
        if IEnvironmentBase.providedBy(self.licence):
            self.licence.setValidityDelay(None)
        self.licence.setFoldermanagers(
            self.notification.foldermanagers
        )  # Must be set manually, serialized value is ignored at creation

        self.import_parties()
        self.import_parcels()
        self.import_addresses()

        self.licence._p_changed = 1
        notify(ObjectInitializedEvent(self.licence))
        self.licence.reindexObject()

    def import_parties(self):
        for party in self.notification.parties:
            api.content.create(container=self.licence, **party.serialize())

    def import_parcels(self):
        for parcel in self.notification.parcels:
            if not parcel.parcel:
                data = {
                    translate(_("CaPaKey"), context=self.request): parcel.capakey,
                    translate(
                        _("urban_label_division"), context=self.request
                    ): parcel.division,
                    translate(
                        _("urban_label_section"), context=self.request
                    ): parcel.section,
                    translate(
                        _("urban_label_radical"), context=self.request
                    ): parcel.radical,
                    translate(_("urban_label_bis"), context=self.request): parcel.bis,
                    translate(
                        _("urban_label_exposant"), context=self.request
                    ): parcel.exposant,
                    translate(
                        _("urban_label_puissance"), context=self.request
                    ): parcel.puissance,
                }
                self._add_error(_("Can not find a parcel"), data)
                continue
            api.content.create(container=self.licence, **parcel.serialize())

    def import_addresses(self):
        for address in self.notification.addresses:
            data = {
                translate(
                    _("urban_label_street"), context=self.request
                ): address.notice_street,
                translate(
                    _("urban_label_locality"), context=self.request
                ): address.locality,
                translate(
                    _("municipality"), context=self.request
                ): address.municipality,
                translate(
                    _("urban_label_zipCode"), context=self.request
                ): address.postCode,
                translate(
                    _("urban_label_number"), context=self.request
                ): address.number,
            }
            if not address.address:
                self._add_error(_("Can not find an address"), data)
                continue
            if len(address.address) > 1:
                self._add_error(_("Multiple results for an address"), data)
                continue
            self.licence.workLocations += (address.serialize(),)
            self.licence._p_changed = 1

    def create_incoming_event(self):
        event_config = self.notification.event_config(self.event_config_marker)
        self.event = self.licence.createUrbanEvent(
            event_config, check_creation=self.check_event_creation
        )
        self.fill_incoming_event()
        api.content.transition(self.event, to_state="closed")

    def fill_incoming_event(self):
        event_date = DateTime(str(self.notification.reception_date))
        self.event.setEventDate(event_date)

        self.event.store_incoming_notice(
            self.notification.noticeId,
            self.notification.notice_type,
            self.notification.reception_date,
        )

    def set_decision_from_code(self, decision_code, mapping_decision_terms):
        available_terms = self.event.Vocabulary("decision")[0].keys()
        for term in mapping_decision_terms.get(decision_code, []):
            if term in available_terms:
                self.event.setDecision(term)
                return term
        self.event.setDescription(u"Décision: {}".format(decision_code))
        return None

    def import_documents(self):
        for document in self.notification.documents:
            # A notification may carry several documents with the same filename:
            # let plone.api suffix the id (-1, -2, ...) instead of raising BadRequest
            at_file = api.content.create(
                container=self.event, safe_id=True, **document.serialize()
            )
            data_wrapper = StringIO(document.document)
            data_wrapper.filename = document.filename
            at_file.setFile(data_wrapper)
            at_file.setContentType(document.document_mimetype)

    @property
    def desired_licence_state(self):
        """Leave empty if the licence state is already appropriate"""
        return ""

    def do_licence_transition(self):
        if self.desired_licence_state:
            try:
                api.content.transition(
                    self.licence,
                    to_state=self.desired_licence_state,
                    comment=self._notification_transition_comment,
                )
            except InvalidParameterError:
                logger.warning(
                    "While handling notification %s, couldn't transition licence %s to state %s",
                    self.notification.noticeId,
                    self.licence.absolute_url_path(),
                    self.desired_licence_state,
                )

    def update_licence(self):
        self.set_reference_ft()
        self.set_reference_ft_pm()
        self.set_reference_dgatlp()

    def set_reference_ft(self):
        try:
            licence_ref = self.licence.getReferenceFT()
        except (AttributeError, KeyError):
            return

        notification_ref = self.notification.referenceFT
        if notification_ref and licence_ref != notification_ref:
            self.licence.setReferenceFT(notification_ref)
            self.licence.reindexObject(idxs=["referenceFT"])

    def set_reference_ft_pm(self):
        try:
            licence_ref = self.licence.getReferenceFT_PM()
        except (AttributeError, KeyError):
            return

        notification_ref = self.notification.referenceFT_PM
        if notification_ref and licence_ref != notification_ref:
            self.licence.setReferenceFT_PM(notification_ref)
            self.licence.reindexObject(idxs=["referenceFT_PM"])

    def set_reference_dgatlp(self):
        try:
            licence_ref = self.licence.getReferenceDGATLP()
        except (AttributeError, KeyError):
            return

        notification_ref = self.notification.referenceDGATLP
        if notification_ref and licence_ref != notification_ref:
            self.licence.setReferenceDGATLP(notification_ref)
            self.licence.reindexObject(idxs=["referenceDGATLP"])

    def ensure_no_duplicates(self):
        """Make sure that no event pertaining to this notification already exists in this licence"""
        all_licence_events = sorted(
            self.licence.getAllEvents(), key=lambda e: e.created()
        )
        for event in all_licence_events:
            annotations = IAnnotations(event)
            key = "notice_notification"
            notice = annotations.get(key, {})
            incoming = notice.get("incoming", {})
            if self.notification.noticeId == incoming.get("notice_id"):
                raise NotificationAlreadyHandledException(event)

    def _add_error(self, msg, serialized_data):
        error = _(
            u"<p>${msg} for informations: ${data}</p>",
            mapping={
                "msg": msg,
                "data": u", ".join(
                    [u"{0}: {1}".format(k, v) for k, v in serialized_data.items()]
                ),
            },
        )
        description_field = self.licence.getField("description")
        old_description = description_field.getRaw(self.licence)
        new_description = old_description + translate(
            error, context=self.request
        ).encode("utf8")
        description_field.set(self.licence, new_description)
        self.licence._p_changed = 1

    @property
    def _notification_transition_comment(self):
        msg = _(
            u"NOTICe notification n° ${noticeId}",
            mapping={
                "noticeId": self.notification.noticeId,
            },
        )
        return translate(msg, context=self.request)

    def enqueue_successful_import_notification(self):
        successful_notice_events_to_notify_by_email_key = "Products.urban.browser.notice_settings.INoticeSettings.successful_notice_events_to_notify_by_email"
        portal_physical_path = api.portal.get().getPhysicalPath()
        event_physical_path = self.event.getPhysicalPath()
        relative_path = event_physical_path[len(portal_physical_path) :]
        event_path = "/" + "/".join(relative_path)

        events_to_notify = (
            api.portal.get_registry_record(
                successful_notice_events_to_notify_by_email_key,
                default=[],
            )
            or []
        )

        if event_path not in events_to_notify:
            events_to_notify.append(event_path)
            api.portal.set_registry_record(
                successful_notice_events_to_notify_by_email_key,
                events_to_notify,
            )


class NewLicenceHandler(IncomingNoticeHandler):
    event_config_marker = "Products.urban.interfaces.IDepositEvent"
    create_licence_if_missing = True
    # Folders transferred through Notice are submitted online via MonEspace
    deposit_type = "digital"

    def fill_incoming_event(self):
        super(NewLicenceHandler, self).fill_incoming_event()
        self.event.setDepositType(self.deposit_type)


class MissingPartDepositHandler(IncomingNoticeHandler):
    event_config_marker = "Products.urban.interfaces.IMissingPartDepositEvent"

    @property
    def desired_licence_state(self):
        return "deposit"


class ModificationDepositHandler(IncomingNoticeHandler):
    event_config_marker = "Products.urban.interfaces.IModificationDepositEvent"

    @property
    def desired_licence_state(self):
        return "deposit"


class SpecialConditionsRevisionDepositHandler(IncomingNoticeHandler):
    event_config_marker = (
        "Products.urban.interfaces.ISpecialConditionsRevisionDepositEvent"
    )
    create_licence_if_missing = True

    @property
    def desired_licence_state(self):
        return "deposit"


class InadmissibleHandler(IncomingNoticeHandler):
    event_config_marker = "Products.urban.interfaces.IRefusedIncompletenessEvent"

    @property
    def desired_licence_state(self):
        return "inacceptable"


class SpecialConditionsInadmissibleHandler(InadmissibleHandler):
    create_licence_if_missing = True


class IncompleteHandler(IncomingNoticeHandler):
    event_config_marker = "Products.urban.interfaces.IMissingPartEvent"

    @property
    def desired_licence_state(self):
        return "incomplete"


class PublicSurveyHandler(IncomingNoticeHandler):
    event_config_marker = "Products.urban.interfaces.IAcknowledgmentEvent"

    @property
    def desired_licence_state(self):
        return "complete"


class SpecialConditionsPublicSurveyHandler(PublicSurveyHandler):
    create_licence_if_missing = True


class BorderingPublicSurveyHandler(IncomingNoticeHandler):
    event_config_marker = "Products.urban.interfaces.IAcknowledgmentEvent"
    create_licence_if_missing = True

    # numeric PJ_FORMULAIRE <classe> values => procedureChoice vocabulary key
    procedure_choice_aliases = {
        "1": "class_1",
        "2": "class_2",
    }

    def create_licence(self):
        super(BorderingPublicSurveyHandler, self).create_licence()
        self.set_procedure_choice()

    @staticmethod
    def _normalize(value):
        """'Article 65' / 'article65' / 'Temporaire' => 'article65' / 'temporaire'"""
        normalized = idnormalizer.normalize(safe_unicode(value))
        return normalized.replace(u"-", u"").replace(u"_", u"")

    def _find_procedure_choice(self, raw_value):
        """Match the XML value against the licence procedureChoice vocabulary
        (keys or labels, as defined in the code by listProcedureChoices)."""
        vocabulary = self.licence.listProcedureChoices()
        raw_value = raw_value.strip()
        alias = self.procedure_choice_aliases.get(raw_value)
        if alias in vocabulary.keys():
            return alias
        normalized = self._normalize(raw_value)
        for key in vocabulary.keys():
            if key == "ukn":
                continue
            label = vocabulary.getValue(key)
            if normalized in (self._normalize(key), self._normalize(label)):
                return key
        return None

    def set_procedure_choice(self):
        """Encode 'choix de la procédure' from the <classe> element of the
        PJ_FORMULAIRE XML document, for both bordering licences:
        - CODT_UniqueBorderingLicence: Classe 1 / Classe 2 / Article 65
        - EnvClassBordering: Classique / Temporaire / Article65
        """
        try:
            classe_elements = self.notification._pj_formulaire_xml_tree.xpath(
                "/dataStore/item/classe"
            )
        except ValueError:
            # no PJ_FORMULAIRE document: keep default value
            return
        if len(classe_elements) != 1 or not classe_elements[0].text:
            return
        procedure_choice = self._find_procedure_choice(classe_elements[0].text)
        if not procedure_choice:
            logger.warning(
                u"NOTICe bordering licence %s: unknown procedure choice %r",
                self.licence.absolute_url_path(),
                classe_elements[0].text,
            )
            return
        self.licence.setProcedureChoice([procedure_choice])
        notify(ObjectModifiedEvent(self.licence))

    def import_parties(self):
        super(BorderingPublicSurveyHandler, self).import_parties()

        business_name = self.notification.business_reference_denomination
        if business_name:
            api.content.create(
                container=self.licence,
                type="Corporation",
                title=business_name,
                denomination=business_name,
            )

    def import_addresses(self):
        addresses = self.notification.addresses
        if addresses:
            first_address = addresses[0]
            self.licence.setZipcode(first_address.postCode)
            self.licence.setCity(first_address.municipality)
            self.licence.setWorkLocations(
                [
                    {"number": address.number, "street": address.notice_street}
                    for address in addresses
                ]
            )
            self.licence._p_changed = 1

    def import_parcels(self):
        self.licence.setManualParcels(
            [
                {"ref": "", "capakey": parcel.capakey}
                for parcel in self.notification.parcels
            ]
        )

    @property
    def desired_licence_state(self):
        return "complete"


class DeadlineExtensionHandler(IncomingNoticeHandler):
    event_config_marker = "Products.urban.interfaces.IProrogationEvent"

    def update_licence(self):
        super(DeadlineExtensionHandler, self).update_licence()

        # set prorogation field (if it's activated)
        if self.licence.attributeIsUsed("prorogation"):
            self.licence.getField("prorogation").set(self.licence, True)
            notify(ObjectModifiedEvent(self.licence))
            self.licence.reindexObject()


class AbandonHandler(IncomingNoticeHandler):
    event_config_marker = "Products.urban.interfaces.IForcedEndEvent"

    @property
    def desired_licence_state(self):
        return "retired"


class SpecialConditionsAbandonHandler(AbandonHandler):
    create_licence_if_missing = True


class SummaryReportHandler(IncomingNoticeHandler):
    event_config_marker = "Products.urban.interfaces.IDecisionProjectFromSPWEvent"
    # existing externaldecisions terms kept their historical ids, map the
    # NOTICE codes to them (new terms are created with the NOTICE code as id)
    external_decision_mapping = {
        "FAVORABLE": "favorable",
        "DEFAVORABLE": "defavorable",
        "FAVORABLE_CONDITIONS": "favorable-conditionnel",
        "FAVORABLE_PARTIEL": "FAVORABLE_PARTIEL",
    }

    @property
    def desired_licence_state(self):
        return "final_decision_in_progress"

    def fill_incoming_event(self):
        super(SummaryReportHandler, self).fill_incoming_event()

        if self.notification.due_date:
            event_date = DateTime(str(self.notification.due_date))
            self.event.setUltimeDate(event_date)

        decision_code = self.notification.proposed_decision_code
        if decision_code:
            mapped_value = self.external_decision_mapping.get(decision_code)
            if mapped_value is not None:
                self.event.setExternalDecision(mapped_value)
            else:
                msg = _(
                    u"Proposed opinion: ${decision_code}",
                    mapping={"decision_code": decision_code},
                )
                self.event.setDescription(translate(msg, context=self.request))


class SpecialConditionsRevisionProjectHandler(SummaryReportHandler):
    event_config_marker = (
        "Products.urban.interfaces.ISpecialConditionsRevisionProjectEvent"
    )
    create_licence_if_missing = True


class DecisionSPWHandler(IncomingNoticeHandler):
    event_config_marker = "Products.urban.interfaces.IWalloonRegionDecisionEvent"

    def fill_incoming_event(self):
        super(DecisionSPWHandler, self).fill_incoming_event()

        if self.notification.decision_code:
            # set decision (octroi / refus)
            mapping_decision_terms = {
                "OCTROI": ["octroi", "favorable"],
                "REFUS": ["refus", "defavorable"],
            }
            self.set_decision_from_code(
                self.notification.decision_code, mapping_decision_terms
            )

    @property
    def desired_licence_state(self):
        decision_code = self.notification.decision_code
        if decision_code:
            mapping_decision_states = {
                "OCTROI": "accepted",
                "REFUS": "refused",
            }
            return mapping_decision_states.get(decision_code, "")
        else:
            return ""


class SpecialConditionsDecisionSPWHandler(DecisionSPWHandler):
    event_config_marker = (
        "Products.urban.interfaces.ISpecialConditionsRevisionDecisionEvent"
    )
    create_licence_if_missing = True


class StopForAmendedPlansHandler(IncomingNoticeHandler):
    event_config_marker = "Products.urban.interfaces.IIntentionToSubmitAmendedPlans"

    @property
    def desired_licence_state(self):
        return "suspension"


class PPEIEDesignationHandler(IncomingNoticeHandler):
    event_config_marker = "Products.urban.interfaces.IDesignationEvent"
    create_licence_if_missing = True


class ProvisionOfSecurityHandler(IncomingNoticeHandler):
    event_config_marker = "Products.urban.interfaces.IProvisionOfSecurity"


class RecourseDepositHandler(IncomingNoticeHandler):
    event_config_marker = "Products.urban.interfaces.IRecourseEvent"

    @property
    def desired_licence_state(self):
        return "recourse_in_progress"


class GesperPublicSurveyHandler(IncomingNoticeHandler):
    event_config_marker = "Products.urban.interfaces.IAcknowledgmentEvent"
    create_licence_if_missing = True

    @property
    def desired_licence_state(self):
        return "complete"


class GesperDecisionSPWHandler(IncomingNoticeHandler):
    event_config_marker = "Products.urban.interfaces.IWalloonRegionDecisionEvent"
    create_licence_if_missing = True

    def fill_incoming_event(self):
        super(GesperDecisionSPWHandler, self).fill_incoming_event()

        decision_code = self.notification.decision_code
        if decision_code:
            mapping_decision_terms = {
                "UFD2_DEMAT_DECISION_FD": ["octroi", "favorable"],
                "UFD2_DECISION_FD_OCTROI": ["octroi", "favorable"],
                "UFD2_DECISION_FD_REFUSEE": ["refus", "defavorable"],
            }
            self.set_decision_from_code(decision_code, mapping_decision_terms)

    @property
    def desired_licence_state(self):
        decision_code = self.notification.decision_code
        if decision_code:
            mapping_decision_states = {
                "UFD2_DEMAT_DECISION_FD": "accepted",
                "UFD2_DECISION_FD_OCTROI": "accepted",
                "UFD2_DECISION_FD_REFUSEE": "refused",
            }
            return mapping_decision_states.get(decision_code, "")
        else:
            return ""


class GesperAmendedPlansSPWHandler(IncomingNoticeHandler):
    event_config_marker = "Products.urban.interfaces.IAmendedPlansAcknowledgmentEvent"
    create_licence_if_missing = True

    @property
    def desired_licence_state(self):
        return "complete"


class GesperFreeNotificationSPWHandler(IncomingNoticeHandler):
    event_config_marker = "Products.urban.interfaces.IFreeNotificationEvent"
    create_licence_if_missing = True


class CessionSpwHandler(IncomingNoticeHandler):
    event_config_marker = "Products.urban.interfaces.ICessionEvent"

    def update_licence(self):
        super(CessionSpwHandler, self).update_licence()
        self.set_transfer_of_licence()
        self.import_new_applicant()

    def set_transfer_of_licence(self):
        if self.licence.getField("isTransferOfLicence") is None:
            return
        self.licence.setIsTransferOfLicence(True)

    def import_new_applicant(self):
        # Without parties, every applicant would be disabled
        if not self.notification.parties:
            raise ValueError(
                "No party found in notification {0}".format(self.notification.noticeId)
            )
        portal_workflow = api.portal.get_tool("portal_workflow")
        existing_applicants = self.licence.getApplicants()
        disabled_applicants = self.licence.get_applicants_history()
        self.new_applicants = []

        # Create only the missing parties
        for party in self.notification.parties:
            party_data = party.serialize()
            applicant = None
            for existing_applicant in existing_applicants:
                if is_same_person(existing_applicant, party_data):
                    applicant = existing_applicant
            # Enable again a previously disabled applicant instead of
            # creating a duplicate
            if applicant is None:
                for disabled_applicant in disabled_applicants:
                    if is_same_person(disabled_applicant, party_data):
                        transitions = [
                            t["id"]
                            for t in portal_workflow.getTransitionsFor(
                                disabled_applicant
                            )
                        ]
                        if "enable" in transitions:
                            api.content.transition(
                                obj=disabled_applicant, transition="enable"
                            )
                            applicant = disabled_applicant
                            break
            if applicant is None:
                applicant = api.content.create(container=self.licence, **party_data)
            self.new_applicants.append(applicant)

        # Disable only the applicants no longer in the notification
        for existing_applicant in existing_applicants:
            if existing_applicant not in self.new_applicants:
                transitions = [
                    t["id"]
                    for t in portal_workflow.getTransitionsFor(existing_applicant)
                ]
                if "disable" in transitions:
                    api.content.transition(obj=existing_applicant, transition="disable")

    def fill_incoming_event(self):
        super(CessionSpwHandler, self).fill_incoming_event()
        if self.new_applicants:
            self.event.setNewOperator(self.new_applicants)

    def process(self):
        super(CessionSpwHandler, self).process()
        notify(ObjectModifiedEvent(self.licence))


class AbandonRegisterModificationSpwHandler(IncomingNoticeHandler):
    event_config_marker = "Products.urban.interfaces.IAbandonEvent"


class ReceptionRecourseHandler(IncomingNoticeHandler):
    event_config_marker = "Products.urban.interfaces.IAppealDepositEvent"
    # The recourse event config is "python: False" to forbid manual creation
    check_event_creation = False

    @property
    def desired_licence_state(self):
        return "recourse_in_progress"
