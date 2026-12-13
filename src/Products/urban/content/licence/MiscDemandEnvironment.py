# -*- coding: utf-8 -*-

from AccessControl import ClassSecurityInfo
from Products.Archetypes.atapi import *
from Products.CMFDynamicViewFTI.browserdefault import BrowserDefaultMixin
from Products.urban import interfaces
from Products.urban import UrbanMessage as _
from Products.urban.config import *
from Products.urban.content.licence.MiscDemand import (
    finalizeSchema as finalizeSchema_miscdemand,
)
from Products.urban.content.licence.MiscDemand import MiscDemand

##code-section module-header #fill in your manual code here
from Products.urban.utils import setOptionalAttributes
from Products.urban.utils import setSchemataForInquiry
from zope.interface import implements


optional_fields = [
    "architects",
    "patrimony",
    "archeological_site",
    "protection_zone",
    "regional_inventory_building",
    "small_popular_patrimony",
    "communal_inventory",
    "regional_inventory",
    "patrimony_analysis",
    "patrimony_architectural_complex",
    "patrimony_site",
    "patrimony_archaeological_map",
    "patrimony_project_gtoret_1ha",
    "patrimony_monument",
    "patrimony_observation",
    "classification_order_scope",
    "general_disposition",
    "noApplication",
    "shouldNumerotateBuildings",
    "habitationsBeforeLicence",
    "additionalHabitationsAsked",
    "additionalHabitationsGiven",
    "habitationsAfterLicence",
    "mayNeedLocationLicence",
]
##/code-section module-header

schema = Schema(
    (
        StringField(
            name="referenceFT",
            widget=StringField._properties["widget"](
                size=30,
                label=_("urban_label_referenceFT", default="Referenceft"),
            ),
            schemata="urban_description",
        ),
    ),
)

##code-section after-local-schema #fill in your manual code here
##/code-section after-local-schema

MiscDemandEnvironment_schema = (
    BaseFolderSchema.copy()
    + getattr(MiscDemand, "schema", Schema(())).copy()
    + schema.copy()
)

setOptionalAttributes(MiscDemandEnvironment_schema, optional_fields)

##code-section after-schema #fill in your manual code here
# put the fields coming from Inquiry in a specific schemata
setSchemataForInquiry(MiscDemandEnvironment_schema)
##/code-section after-schema


class MiscDemandEnvironment(BaseFolder, MiscDemand, BrowserDefaultMixin):
    """ """

    security = ClassSecurityInfo()
    implements(interfaces.IMiscDemandEnvironment)

    meta_type = "MiscDemandEnvironment"
    _at_rename_after_creation = True

    schema = MiscDemandEnvironment_schema

    ##code-section class-header #fill in your manual code here
    schemata_order = ["urban_description", "urban_road", "urban_location"]
    ##/code-section class-header


registerType(MiscDemandEnvironment, PROJECTNAME)
# end of class MiscDemandEnvironment


##code-section module-footer
def finalizeSchema(schema, folderish=False, moveDiscussion=True):
    """
    Finalizes the type schema to alter some fields
    """
    schema.moveField("referenceFT", after="reference")
    return schema


finalizeSchema_miscdemand(MiscDemandEnvironment_schema)
finalizeSchema(MiscDemandEnvironment_schema)
##/code-section module-footer
