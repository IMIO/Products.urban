# -*- coding: utf-8 -*-
from Products.urban.interfaces import IGenericLicence
from Products.urban.notice.address import NoticeAddress
from Products.urban.notice.base import NoticeElement
from Products.urban.notice.document import NoticeDocument
from Products.urban.notice.exceptions import NoEnabledEventConfigFoundException
from Products.urban.notice.parcel import NoticeParcel
from Products.urban.notice.party import NoticeParty
from Products.urban.notice.sender import NoticeSender
from Products.urban.utils import get_rubric_obj
from datetime import datetime
from lxml import etree
from plone import api


class NoticeNotification(NoticeElement):
    """Class that represent a notification from Notice Webservice"""

    _notice_keys = (
        "event_config",
        "event_configs",
        "licence",
        "notice_type",
        "send_date",
        "sender",
        "status",
        "reception_date",
        "status_date",
        "notification_subtype",
        "notification_type",
    )
    _excluded_keys = (
        "addresses",
        "container",
        "documents",
        "parcels",
        "parties",
        "decision_code",
        "original_application",
        "business_reference_denomination",
    )

    def __init__(self, service, json):
        self.service = service
        self.json = json

    @property
    def noticeId(self):
        """Return notice unique identifier"""
        return self._get_data("noticeIdentifier", "noticeId")

    @property
    def _last_status(self):
        """
        Return the last status
        beware: random order !
        """
        sorted_status = sorted(
            self._get_data("status", "status"), key=lambda x: x["date"]
        )
        return sorted_status[-1]

    @property
    def status(self):
        """Return the last notice notification status e.g. 'EN_ATTENTE_REPONSE'"""
        return self._last_status["code"]["code"]

    @property
    def status_date(self):
        """Return the last notice notification date"""
        raw_date = self._last_status["date"]
        return datetime.strptime(raw_date, "%Y-%m-%dT%H:%M:%S.%f").date()

    @property
    def notice_type(self):
        """Return notice notification type e.g. 'TRANSFERT_DOSSIER'"""
        return self._get_data("BO", "codeTypeNoticeBO")

    @property
    def notification_type(self):
        """Return notification type e.g. 'PEPU'"""
        return self._get_data("BO", "typeBO", "code")

    @property
    def notification_subtype(self):
        """Return notification subtype e.g. 'PE'"""
        return self._get_data("BO", "typeBOSubtype", "code")

    @property
    def referenceFT(self):
        if self.original_application == "TWICE" and self.notification_type in (
            "PE_PU",
            "ARTICLE65",
            "PPEIE",
            "REGISTRE_MODIFICATIONS",
            "CONSTITUTION_SURETE",
        ):
            return self._get_data("BO", "idBO")
        else:
            return None

    @property
    def referenceFT_PM(self):
        if (
            self.original_application == "TWICE"
            and self.notification_type == "PLANS_MODIFICATIFS"
        ):
            return self._get_data("BO", "idBO")
        else:
            return None

    @property
    def referenceDGATLP(self):
        if self.original_application == "GESPER":
            return self._get_data("BO", "idBO")
        else:
            return None

    @property
    def original_application(self):
        return self._get_data("BO", "applicationCodeBO")

    @property
    def type(self):
        """Return the portal type corresponding to notice subtype"""

        if not hasattr(self, "_licence_type"):
            self._licence_type = None

            if self.original_application == "GESPER":
                if self.notification_type == "UFD2_GESPER":
                    self._licence_type = "CODT_Article127"
            elif self.notice_type == "TRANSFERT_DOSSIER":
                if self.notification_type == "PE_PU":
                    if self.notification_subtype == "PU":
                        self._licence_type = "CODT_UniqueLicence"
                    elif self.notification_subtype == "PE":
                        # PE class is not yet available in TRANSFERT_DOSSIER
                        # => extract it from XML document
                        classe_elements = self._pj_formulaire_xml_tree.xpath(
                            "/dataStore/item/classe"
                        )
                        penv_classe = (
                            classe_elements[0].text
                            if len(classe_elements) == 1
                            else None
                        )
                        self._licence_type = {
                            "1": "EnvClassOne",
                            "2": "EnvClassTwo",
                            "3": "EnvClassThree",
                        }.get(penv_classe, None)
            elif self.notice_type == "DEMANDE_EP_EXTRA":
                self._licence_type = {
                    "PU": "CODT_UniqueBorderingLicence",
                    "PE": "EnvClassBordering",
                }.get(self.notification_subtype)
            elif self.notification_type == "ARTICLE65":
                self._licence_type = "Article65"
            elif self.notification_type == "PPEIE":
                self._licence_type = "MiscDemandEnvironment"
            else:
                existing_licence = self.licence
                if existing_licence:
                    self._licence_type = existing_licence.portal_type

        return self._licence_type

    @property
    def id(self):
        """Return a generated id"""
        return api.portal.get().generateUniqueId(self.type)

    @property
    def _specific_code(self):
        specific = {
            # Twice Default
            "TRANSFERT_DOSSIER": "ns3:TwiceDefaultRequest",
            "TRANSFERT_DOSSIER_PM": "ns3:TwiceDefaultRequest",
            "TRANSFERT_DOSSIER_DRC": "ns3:TwiceDefaultRequest",
            "NOTIF_COMPLETUDE1_IRRECEVABLE_COMMUNE": "ns3:TwiceDefaultRequest",
            "NOTIF_COMPLETUDE1_INCOMPLET_COMMUNE": "ns3:TwiceDefaultRequest",
            "NOTIF_COMPLETUDE1_NON_RECEVABLE_COMMUNE": "ns3:TwiceDefaultRequest",
            "NOTIF_COMPLETUDE2_IRRECEVABLE_COMMUNE": "ns3:TwiceDefaultRequest",
            "NOTIF_COMPLETUDE2_NON_RECEVABLE_COMMUNE": "ns3:TwiceDefaultRequest",
            "ARRET_PLAN_MODIF_COMMUNE": "ns3:TwiceDefaultRequest",
            "ARRET_PLAN_MODIF_COMMUNE_MANUELLE": "ns3:TwiceDefaultRequest",
            "PM_NOTIF_IRRECEVABLE_COMMUNE": "ns3:TwiceDefaultRequest",
            "NOTIFICATION_PROROGATION_COMMUNE": "ns3:TwiceDefaultRequest",
            "PM_PROROGATION_COURRIER_COMMUNE": "ns3:TwiceDefaultRequest",
            "ABANDON_COMMUNE": "ns3:TwiceDefaultRequest",
            "PM_ABANDON_COMMUNE": "ns3:TwiceDefaultRequest",
            "PM_ABANDON_COMMUNE_FTFD": "ns3:TwiceDefaultRequest",
            "ACTE_CESSION_COMMUNE": "ns3:TwiceDefaultRequest",
            "REVISION_CP_FT_ENVOI_COMMUNE": "ns3:TwiceDefaultRequest",
            "NOTIFICATION_RECEVABILITE_SANSEP_ART65_COMMUNE": "ns3:TwiceDefaultRequest",
            "NOTIFICATION_NON_RECEVABILITE_ART65_COMMUNE": "ns3:TwiceDefaultRequest",
            "ART65_ABANDON_COMMUNE": "ns3:TwiceDefaultRequest",
            "ACTE_CONSTITUTION_SURETE_COMMUNE": "ns3:TwiceDefaultRequest",
            "REC_AR_COMMUNE_DEPOT": "ns3:TwiceDefaultRequest",
            "REC_AR_COMMUNE": "ns3:TwiceDefaultRequest",
            # Public Survey
            "DEMANDE_EP": "ns3:PublicSurveyRequest",
            "DEMANDE_EP_DOSSIER_PRECEDENT": "ns3:PublicSurveyRequest",
            "DEMANDE_EP_EXTRA": "ns3:PublicSurveyRequest",
            "NOTIFICATION_RECEVABILITE_ART65_COMMUNE": "ns3:PublicSurveyRequest",
            "PM_EP_COURRIER_COMMUNE": "ns3:PublicSurveyRequest",
            # Summary Report
            "NOTIFICATION_RS_COMMUNE": "ns3:SummaryReportRequest",
            "NOTIFICATION_RS_COMMUNE_RETARD": "ns3:SummaryReportRequest",
            "NOTIFICATION_RS_COMMUNE_RETARD_SFD": "ns3:SummaryReportRequest",
            "NOTIFICATION_PAS_ENVOI_RS": "ns3:SummaryReportRequest",
            "NOTIFICATION_PAS_ENVOI_RS_SFD": "ns3:SummaryReportRequest",
            "PM_RS_PAS_ENVOYE": "ns3:SummaryReportRequest",
            "PM_ENVOI_RS_COMMUNE": "ns3:SummaryReportRequest",
            "PM_ENVOI_RS_HD_COMMUNE": "ns3:SummaryReportRequest",
            "PM_ENVOI_RS_HD_SFD_COMMUNE": "ns3:SummaryReportRequest",
            "PM_RS_PAS_ENVOYE_SFD": "ns3:SummaryReportRequest",
            "ART65_ENVOI_PROJET_COMMUNE": "ns3:SummaryReportRequest",
            "ART65_ENVOI_TARDIF_AVISFT_COURRIER_COMMUNE": "ns3:SummaryReportRequest",
            # Decision
            "NOTIFICATION_DECISION_COMMUNE": "ns3:DecisionRequest",
            "NOTIFICATION_DEC_RS_COMMUNE": "ns3:DecisionRequest",
            "NOTIFICATION_DECRS_REFUS_TACITE_COMMUNE": "ns3:DecisionRequest",
            "PM_ENVOI_DECISION_FT_COURRIER_COMMUNE": "ns3:DecisionRequest",
            "PM_REFUS_TACITE_COMMUNE": "ns3:DecisionRequest",
            "PM_RS_DECISION_COMMUNE": "ns3:DecisionRequest",
            "ART65_FTAC_DECISION_COURRIER_COMMUNE": "ns3:DecisionRequest",
            "ART65_AVIS_FT_COURRIER_COMMUNE": "ns3:DecisionRequest",
            "ART65_REFUS_TACITE_COURRIER_COMMUNE": "ns3:DecisionRequest",
            # Registre des modifications
            "NOTIFICATION_ABANDON_COMMUNE": "ns3:TwiceDefaultRequest",
            # Modification log
            "DECISION_REGISTRE_COMMUNE": "ns3:TwiceDefaultRequest",
            # Recours
            "RECEPTION_RECOURS_2_EME_INSTANCE": "ns3:GesperRequestInformationRequest",
        }
        return specific.get(self.notice_type)

    @property
    def reference(self):
        """Return the URBAN reference, if present"""
        return self._get_data(
            "specific", self._specific_code, "ns3:municipalityReference"
        )

    @property
    def _pj_formulaire_xml_tree(self):
        """Return XML tree with all data entered by residents in Mon Espace"""
        for document in self.documents:
            if (
                document.document_mimetype == "application/xml"
                and document.document_type_code == "PJ_FORMULAIRE"
            ):
                return etree.fromstring(document.document)
        raise ValueError("No PJ_FORMULAIRE XML document found")

    @property
    def rubrics(self):
        """Return the rubrics as a list of UIDs, if present"""
        parsed_rubrics = []
        found_uids = []
        missing_rubrics = []

        if self.notice_type == "TRANSFERT_DOSSIER":
            rubrique_elements = self._pj_formulaire_xml_tree.xpath(
                "/dataStore/projet/rubriques/item"
            )
            for rubrique in rubrique_elements:
                class_elements = rubrique.xpath("classe/text()")
                number_elements = rubrique.xpath("numRubrique")
                if class_elements and number_elements:
                    classe = class_elements[0]
                    number = number_elements[0].text
                    parsed_rubrics.append((classe, number))
        else:
            rubrique_elements = self._get_data(
                "specific", self._specific_code, "ns3:rubrics", "ns3:rubric"
            )
            for rubrique in rubrique_elements:
                classe = rubrique.get("ns4:classe", {}).get("code")
                number = rubrique.get("ns4:code")
                parsed_rubrics.append((classe, number))

        for (classe, number) in parsed_rubrics:
            number = number.replace(
                "-", ""
            )  # special case: `COV-01.01` => `COV01.01`
            rubric_obj = get_rubric_obj(classe, number)
            if rubric_obj:
                found_uids.append(rubric_obj.UID())
            else:
                missing_rubrics.append("classe {}, {}".format(classe, number))
        if missing_rubrics:
            raise ValueError(
                "cannot find these rubrics: {}".format(" | ".join(missing_rubrics))
            )
        return found_uids

    @property
    def reception_date(self):
        """Return the reception date"""
        raw_date = self._get_data("receptionDate")
        if raw_date:
            return datetime.strptime(raw_date[:19], "%Y-%m-%dT%H:%M:%S")

    @property
    def send_date(self):
        """Return the send date"""
        raw_date = self._get_data("sendDate")
        if raw_date:
            return datetime.strptime(raw_date[:19], "%Y-%m-%dT%H:%M:%S").date()

    @property
    def due_date(self):
        """Return the due date"""
        raw_date = self._get_data("dueDate")
        if raw_date:
            return datetime.strptime(raw_date[:19], "%Y-%m-%dT%H:%M:%S").date()

    @property
    def container(self):
        urban_folder = api.portal.get()["urban"]
        return getattr(urban_folder, "{0}s".format(self.type.lower()))

    @property
    def licence(self):
        """Return the licence, if there is already one"""
        catalog = api.portal.get_tool("portal_catalog")

        if self.reference:
            brains = catalog.unrestrictedSearchResults(
                getReference=self.reference,
                object_provides=IGenericLicence.__identifier__,
            )
            if brains:
                licence = brains[0].getObject()
                return licence

        if self.referenceFT:
            brains = catalog.unrestrictedSearchResults(
                referenceFT=self.referenceFT,
                object_provides=IGenericLicence.__identifier__,
            )
            if brains:
                licence = brains[0].getObject()
                return licence

        if self.referenceFT_PM:
            brains = catalog.unrestrictedSearchResults(
                referenceFT_PM=self.referenceFT_PM,
                object_provides=IGenericLicence.__identifier__,
            )
            if brains:
                licence = brains[0].getObject()
                return licence

        if self.referenceDGATLP:
            brains = catalog.unrestrictedSearchResults(
                referenceDGATLP=self.referenceDGATLP,
                object_provides=IGenericLicence.__identifier__,
            )
            if brains:
                licence = brains[0].getObject()
                return licence

        if self.business_reference_id:
            brains = catalog.unrestrictedSearchResults(
                business_reference_id=self.business_reference_id,
                object_provides=IGenericLicence.__identifier__,
                sort_on="modified",
                sort_order="descending",
            )
            if brains:
                licence = brains[0].getObject()
                return licence

        return None

    @property
    def event_configs(self):
        portal_urban_folder = api.portal.get().urban.portal_urban
        licence_type_folder = getattr(
            portal_urban_folder, "{0}".format(self.type.lower())
        )
        return getattr(licence_type_folder, "eventconfigs")

    def event_config(self, interface_identifier):
        """
        Return the event config for a given marker interface identifier.
        """
        for brain in api.content.find(
            context=self.event_configs,
            portal_type="EventConfig",
            review_state="enabled",
        ):
            config = brain.getObject()
            config_event_types = config.eventType or []
            if interface_identifier in config_event_types:
                return config

        raise NoEnabledEventConfigFoundException(
            interface_identifier,
            self.type,
        )

    @property
    def licenceSubject(self):
        """Return subject of the folder"""
        return self._get_data("subjectNotice")

    @property
    def foldermanagers(self):
        urban_tool = api.portal.get_tool("portal_urban")
        foldermanagers = getattr(urban_tool, "foldermanagers")
        obj = getattr(foldermanagers, "notice")
        return [obj] if obj else []

    @property
    def sender(self):
        """Return sender"""
        return NoticeSender(self.service, self.json["sender"])

    @property
    def parcels(self):
        """Return parcels"""
        return [
            NoticeParcel(self.service, p)
            for p in self._get_data("parcels", "parcel") or []
        ]

    @property
    def parties(self):
        """Return parties"""
        return [
            NoticeParty(self.service, p)
            for p in self._get_data("parties", "part") or []
        ]

    @property
    def business_reference_id(self):
        return self._get_data("businessReference", "id")

    @property
    def business_reference_denomination(self):
        return self._get_data("businessReference", "denomination")

    @property
    def addresses(self):
        """Return work locations"""
        return [
            NoticeAddress(self.service, a)
            for a in self._get_data("addresses", "address") or []
        ]

    @property
    def documents(self):
        """Return documents"""
        return [
            NoticeDocument(self.service, d, self.noticeId)
            for d in self._get_data("documents", "document") or []
        ]

    @property
    def workLocations(self):
        """Initialize workLocations"""
        return []

    @property
    def proposed_decision_code(self):
        """Return proposed decision code from a SummaryReportRequest"""
        return self._get_data(
            "specific", "ns3:SummaryReportRequest", "ns3:proposedDecisionCode", "code"
        )

    @property
    def decision_code(self):
        """Return decision code from a DecisionRequest"""

        if self.original_application == "TWICE":
            return self._get_data(
                "specific", self._specific_code, "ns3:decisionCode", "code"
            )
        if self.original_application == "GESPER" and self.notice_type in (
            "DECISION_GESPER_1_ERE_INSTANCE",
            "DECISION_GESPER_2_EME_INSTANCE",
        ):
            for document in self.documents:
                if document.document_type_code in (
                    "UFD2_DEMAT_DECISION_FD",
                    "UFD2_DECISION_FD_OCTROI",
                    "UFD2_DECISION_FD_REFUSEE",
                ):
                    return document.document_type_code

        return None
