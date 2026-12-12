# -*- coding: utf-8 -*-

from Acquisition import aq_inner
from Acquisition import aq_parent
from HTMLParser import HTMLParser
from Products.ATContentTypes.interfaces.file import IATFile
from Products.urban.config import URBAN_ENVIRONMENT_TYPES
from Products.urban.config import URBAN_TYPES
from Products.urban.interfaces import IGenericLicence
from Products.urban.interfaces import IUrbanDoc
from datetime import datetime
from imio.schedule.utils import tuple_to_interface
from plone import api
from zope.annotation import IAnnotations
from zope.component import getMultiAdapter

import hashlib
import pkg_resources
import random
import string
import time
import os


WIDGET_DATE_END_YEAR = datetime.now().year + 25


def getCurrentFolderManager():
    """
    Returns the current FolderManager initials or object
    """
    portal_urban = api.portal.get_tool("portal_urban")
    foldermanagers = portal_urban.foldermanagers
    current_user_id = api.user.get_current().getId()
    for foldermanager in foldermanagers.objectValues("FolderManager"):
        if foldermanager.getPloneUserId() == current_user_id:
            return foldermanager
    return None


def getLicenceSchema(licencetype):
    if licencetype not in URBAN_TYPES:
        return None
    types_tool = api.portal.get_tool("portal_types")
    type_info = types_tool.getTypeInfo(licencetype)
    metatype = type_info.getProperty("content_meta_type")
    module_name = "Products.urban.content.licence.%s" % metatype
    attribute = "%s_schema" % metatype
    module = __import__(module_name, fromlist=[attribute])
    return getattr(module, attribute)


def moveElementAfter(object_to_move, container, attr_name, attr_value_to_match):
    new_position = container.getObjectPosition(object_to_move.getId())
    contents = container.objectValues()
    indexes = range(len(contents))
    indexes.reverse()
    for i in indexes:
        if (
            getattr(contents[i], attr_name) == attr_value_to_match
            and object_to_move != contents[i]
        ):
            new_position = 1 + container.getObjectPosition(contents[i].getId())
            container.moveObjectToPosition(object_to_move.getId(), new_position)
            return


def generatePassword(length):
    return "".join(
        random.choice(string.ascii_letters + string.digits) for x in range(length)
    )


def getMd5Signature(data):
    md5 = hashlib.md5(data)
    return md5.hexdigest()


def setOptionalAttributes(schema, optional_fields):
    """
    This method set the optional attribute and widget condition on schema fields listed
    in optional_fields
    """
    for fieldname in optional_fields:
        field = schema.get(fieldname)
        if field is not None:
            setattr(field, "optional", True)
            field.widget.setCondition("python: here.attributeIsUsed('%s')" % fieldname)


def setSchemataForInquiry(schema):
    """
    Put the the fields coming from Inquiry in a specific schemata
    """
    from Products.urban.content.Inquiry import Inquiry

    _setSchemataForInquiry(schema, Inquiry)


def setSchemataForCODT_Inquiry(schema):
    """
    Put the the fields coming from Inquiry in a specific schemata
    """
    from Products.urban.content.CODT_Inquiry import CODT_Inquiry

    _setSchemataForInquiry(schema, CODT_Inquiry)


def setSchemataForCODT_UniqueLicenceInquiry(schema):
    """
    Put the the fields coming from Inquiry in a specific schemata
    """
    from Products.urban.content.CODT_UniqueLicenceInquiry import (
        CODT_UniqueLicenceInquiry,
    )

    _setSchemataForInquiry(schema, CODT_UniqueLicenceInquiry)


def _setSchemataForInquiry(schema, inquiry_class):
    """
    Put the the fields coming from Inquiry in a specific schemata
    """
    inquiryFields = inquiry_class.schema.filterFields(isMetadata=False)
    for inquiryField in inquiryFields:
        if inquiryField.__name__ in ["id", "title"]:
            continue
        if schema[inquiryField.getName()].schemata == "default":
            schema[inquiryField.getName()].schemata = "urban_inquiry"


# class and function to strip a text from all its HTML tags
class MLStripper(HTMLParser):
    def __init__(self):
        self.reset()
        self.fed = []

    def handle_data(self, d):
        self.fed.append(d)

    def get_data(self):
        return "".join(self.fed)


def strip_tags(html):
    s = MLStripper()
    s.feed(html)
    return s.get_data()


def getLicenceFolderId(licencetype):
    return "{}s".format(licencetype.lower())


def getAllLicenceFolderIds():
    return [getLicenceFolderId(licencetype) for licencetype in URBAN_TYPES]


def getUrbanOnlyLicenceFolderIds():
    return [
        getLicenceFolderId(licencetype)
        for licencetype in URBAN_TYPES
        if licencetype not in URBAN_ENVIRONMENT_TYPES
    ]


def getEnvironmentLicenceFolderIds():
    return [getLicenceFolderId(licencetype) for licencetype in URBAN_ENVIRONMENT_TYPES]


def getLicenceFolder(licencetype):
    portal = api.portal.getSite()
    urban = portal.urban
    folder_id = getLicenceFolderId(licencetype)
    licence_folder = getattr(urban, folder_id)
    return licence_folder


def get_rubric_obj(classe, number):
    rubrics_folder = api.portal.get_tool("portal_urban").rubrics
    brains = api.content.find(context=rubrics_folder, id=number)
    for brain in brains:
        obj = brain.getObject()
        if obj.getNumber() == number and obj.getExtraValue() == classe:
            return obj


def removeItems(liste, items):
    [liste.remove(i) for i in items if liste.count(i)]
    return liste


def getSchemataFields(context, displayed_fields, schemata="", exclude=[]):
    def isDisplayable(field):
        if (
            hasattr(field, "optional")
            and field.optional
            and field.getName() not in displayed_fields
        ):
            return False
        if field.getName() in exclude:
            return False
        if not field.widget.visible:
            return False
        if field.widget.visible.get("view", None) not in [True, "visible"]:
            return False
        if not field.checkPermission("r", context):
            return False
        return True

    context = aq_inner(context)
    schema = context.__class__.schema
    fields = [
        field for field in schema.getSchemataFields(schemata) if isDisplayable(field)
    ]

    return fields


def get_interface_by_path(interface_path):
    """ """
    splitted_path = interface_path.split(".")
    interface_tuple = (".".join(splitted_path[0:-1]), splitted_path[-1])
    return tuple_to_interface(interface_tuple)


def is_attachment(obj):
    """ """
    is_file = IATFile.providedBy(obj)
    is_doc = IUrbanDoc.providedBy(obj)
    is_attachment = is_file and not is_doc
    return is_attachment


def get_ws_plonemeeting(obj):
    """Get the PloneMeeting client for the given object.
    Returns None if the object is not linked to a PloneMeeting's item."""
    annotations = IAnnotations(obj)
    if "imio.pm.wsclient-sent_to" not in annotations:
        return
    request = api.portal.getRequest()
    portal_state = getMultiAdapter((obj, request), name=u"plone_portal_state")
    ws4pmSettings = getMultiAdapter(
        (portal_state.portal(), request), name="ws4pmclient-settings"
    )
    return ws4pmSettings


def get_ws_meetingitem_infos(
    urban_event, extra_attributes=False, query_hook=None, first=False
):
    """Get the PloneMeeting's item linked to the given urban_event. Use extra_attributes
    to get the full item (not recommended). query_hook is a function that can be used to customize the query.
    If first is True, only the first item is returned."""
    ws4pmSettings = get_ws_plonemeeting(urban_event)
    if not ws4pmSettings:
        return []
    annotations = IAnnotations(urban_event)
    config_id = annotations["imio.pm.wsclient-sent_to"][0]
    query = {"externalIdentifier": urban_event.UID(), "config_id": config_id}
    if extra_attributes:
        query.update(
            {
                "extra_include": "meeting,config",
                "extra_include_config_metadata_fields": "title",
                "fullobjects": "True",
            }
        )
    if query_hook:
        query_hook(query)
    items = ws4pmSettings._rest_searchItems(query)
    return items[0] if first else items


def run_entry_points(group, name, *args, **kwargs):
    for entrypoint in pkg_resources.iter_entry_points(group=group, name=name):
        plugin = entrypoint.load()
        return plugin(*args, **kwargs)


def convert_to_utf8(string):
    try:
        return string.encode("utf-8")
    except UnicodeDecodeError:
        return string


def now():
    return datetime.now()


def get_licence_context(context, get_all_object=False, max_recurence=5):
    context_licence = IGenericLicence.providedBy(context)
    parent = context
    output = [context]
    if context_licence:
        return output
    count = 0
    error = False
    while not context_licence:
        parent = aq_parent(parent)
        context_licence = IGenericLicence.providedBy(parent)
        if get_all_object:
            output.append(parent)
        else:
            output = [parent]
        if count >= max_recurence:
            error = True
            break
        count += 1
    if error:
        return None
    return output


def cache_key_30min(func, *args, **kwargs):
    return (func.__name__, time.time() // (60 * 30), args, kwargs)


def find_address(term, exact_match=False):
    """Find an address based on a term"""
    if not term:
        return
    terms = term.strip().split()
    urban_config = api.portal.get_tool("portal_urban")
    path = "/".join(urban_config.streets.getPhysicalPath())

    if exact_match is True:
        title = term
    else:
        title = " AND ".join(["%s*" % x for x in terms])

    kwargs = {
        "Title": title,
        "sort_on": "sortable_title",
        "sort_order": "reverse",
        "path": path,
        "object_provides": [
            "Products.urban.interfaces.IStreet",
            "Products.urban.interfaces.ILocality",
        ],
        "review_state": "enabled",
    }

    catalog = api.portal.get_tool("portal_catalog")
    brains = catalog(**kwargs)

    suggestions = [{"text": b.Title, "id": b.UID} for b in brains]
    return suggestions


def cache_key_5min(func, *args, **kwargs):
    return (func.__name__, time.time() // (60 * 5), args, kwargs)


def add_missing_capakey_in_registry(capakey):
    interface = "Products.urban.interfaces.IMissingCapakey"
    registry = api.portal.get_registry_record(interface)
    if capakey in registry:
        return
    registry.append(capakey.decode("utf-8"))
    api.portal.set_registry_record(interface, registry)


def find_address(term, exact_match=False):
    """Find an address based on a term"""
    if not term:
        return
    terms = term.strip().split()
    urban_config = api.portal.get_tool("portal_urban")
    path = "/".join(urban_config.streets.getPhysicalPath())

    if exact_match is True:
        title = term
    else:
        title = " AND ".join(["%s*" % x for x in terms])

    kwargs = {
        "Title": title,
        "sort_on": "sortable_title",
        "sort_order": "reverse",
        "path": path,
        "object_provides": [
            "Products.urban.interfaces.IStreet",
            "Products.urban.interfaces.ILocality",
        ],
        "review_state": "enabled",
    }

    catalog = api.portal.get_tool("portal_catalog")
    brains = catalog(**kwargs)

    suggestions = [{"text": b.Title, "id": b.UID} for b in brains]
    return suggestions


def set_default_optional_field(fieldname):
    """Set an optional field for all licences types"""
    portal = api.portal.get()
    portal_urban = portal.get("portal_urban")
    updated = []
    for urban_type in URBAN_TYPES:
        licence_config = portal_urban.getLicenceConfig(
            portal,
            urbanConfigId=urban_type,
        )
        if licence_config is None:
            # This can happen during developments
            continue
        allowed_values = licence_config.listUsedAttributes().keys()
        if fieldname not in allowed_values:
            continue
        values = licence_config.getUsedAttributes()
        if fieldname in values:
            continue
        licence_config.setUsedAttributes(values + (fieldname,))
        updated.append(urban_type)
    return updated


def switch_config_folder(config_file, base_folder="dashboard/config"):
    current_path = os.path.dirname(os.path.abspath(__file__))
    config = os.environ.get("URBAN_DASHBOARD_CONFIGS", "classic")
    return os.path.normpath(
        os.path.join(
            current_path,
            base_folder,
            config,
            str(config_file)
        )
    )


def set_eventconfig_optional_field(config_folder, event_portal_type, fieldnames):
    """Set an optional field for all matching event config
    fieldnames parameter must be a list of fieldname"""
    portal = api.portal.get()
    portal_urban = portal.get("portal_urban")
    updated = []
    if not isinstance(fieldnames, list):
        raise ValueError("List expected for 'fieldnames'")
    event_configs = portal_urban[config_folder]["eventconfigs"]
    for event_config in event_configs.listFolderContents():
        if event_config.eventPortalType != event_portal_type:
            continue
        added_values = ()
        for fieldname in fieldnames:
            if fieldname not in event_config.activatedFields:
                added_values += (fieldname, )
        if added_values:
            event_config.activatedFields += added_values
            updated.append(event_config.absolute_url())
    return updated


WIDGET_DATE_END_YEAR = datetime.now().year + 25


def is_same_person(applicant, party_data):
    """Return True if the licence applicant matches the given party data.

    Identity is only confirmed by the national register or BCE number,
    a name match is not enough as two different people can share a name.
    """
    party_type = party_data.get("type")
    if applicant.portal_type != party_type:
        return False
    if party_type == "Corporation":
        number_field = "bceNumber"
    else:
        number_field = "nationalRegister"

    old_number = only_digits(applicant.getField(number_field).get(applicant))
    new_number = only_digits(party_data.get(number_field))
    return bool(old_number) and old_number == new_number


def only_digits(value):
    """Return only the digits of value, e.g. '85.07.30-033.61' -> '85073003361'"""
    return "".join(c for c in (value or "") if c.isdigit())
