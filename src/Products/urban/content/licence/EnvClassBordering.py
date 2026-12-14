# -*- coding: utf-8 -*-
#

from AccessControl import ClassSecurityInfo
from Products.Archetypes.atapi import *

##code-section module-header #fill in your manual code here
from Products.CMFPlone.utils import safe_unicode
from Products.DataGridField import DataGridField
from Products.DataGridField import DataGridWidget
from Products.DataGridField.Column import Column
from Products.MasterSelectWidget.MasterSelectWidget import MasterSelectWidget
from Products.urban import interfaces
from Products.urban import UrbanMessage as _
from Products.urban.config import *
from Products.urban.content.licence.EnvClassOne import EnvClassOne
from zope.i18n import translate
from zope.interface import implements


##/code-section module-header

schema = Schema(
    (
        DataGridField(
            name="workLocations",
            schemata="urban_description",
            widget=DataGridWidget(
                columns={"number": Column("Number"), "street": Column("Street")},
                label=_("urban_label_workLocations", default="Work locations"),
            ),
            allow_oddeven=True,
            columns=("number", "street"),
        ),
        StringField(
            name="zipcode",
            schemata="urban_description",
            widget=StringField._properties["widget"](
                label=_("urban_label_zipcode", default="Zipcode"),
            ),
        ),
        StringField(
            name="city",
            schemata="urban_description",
            widget=StringField._properties["widget"](
                label=_("urban_label_city", default="City"),
            ),
        ),
        DataGridField(
            name="manualParcels",
            schemata="urban_description",
            widget=DataGridWidget(
                columns={
                    "ref": Column("Référence cadastrale"),
                    "capakey": Column("Capakey"),
                },
                label=_("urban_label_manualParcels", default="Manualparcels"),
            ),
            allow_oddeven=True,
            columns=("ref", "capakey"),
        ),
        StringField(
            name="envclasschoices",
            default="ukn",
            widget=MasterSelectWidget(
                label="Type de classe d'environement",
                label_msgid="urban_label_listenvclasschoices",
                i18n_domain="urban",
            ),
            schemata="urban_description",
            multiValued=1,
            vocabulary="listEnvClassChoices",
        ),
    ),
)

EnvClassBordering_schema = EnvClassOne.schema.copy() + schema.copy()


class EnvClassBordering(EnvClassOne):
    """ """

    security = ClassSecurityInfo()

    implements(interfaces.IEnvClassBordering)

    meta_type = "EnvClassBordering"

    schema = EnvClassBordering_schema

    def listEnvClassChoices(self):
        vocab = (
            ("ukn", "Non determiné"),
            ("EnvClassOne", "classe 1"),
            ("EnvClassTwo", "classe 2"),
        )
        return DisplayList(vocab)

    security.declarePublic("getDefaultWorkLocationSignaletic")

    def getDefaultWorkLocationSignaletic(self, auto_back_to_the_line=False):
        """
        Returns a string reprensenting the different worklocations
        """
        signaletic = ""

        for wl in self.getWorkLocations():
            streetName = wl["street"]
            number = wl["number"]
            city = self.getCity()
            zipcode = self.getZipcode()
            if signaletic:
                signaletic += " %s " % translate(
                    "and", "urban", context=self.REQUEST
                ).encode("utf8")
            if number:
                signaletic += u"%s %s à %s %s" % (
                    safe_unicode(streetName),
                    safe_unicode(number),
                    safe_unicode(zipcode),
                    safe_unicode(city),
                )
            else:
                signaletic += u"%s - %s %s" % (safe_unicode(streetName), safe_unicode(zipcode), safe_unicode(city))
            if auto_back_to_the_line:
                signaletic += u"\n"

        return signaletic.encode("utf-8")

    security.declarePublic("getDefaultStreetAndNumber")

    def getDefaultStreetAndNumber(self, separator=""):
        """
        Returns a string reprensenting the different streets and numbers
        """
        signaletic = ""

        for wl in self.getWorkLocations():
            street = wl["street"]
            number = wl["number"]
            if number:
                signaletic = "{} {}{} {}".format(signaletic, street, separator, number)
            else:
                signaletic = "{} {}".format(signaletic, street)

        return signaletic


registerType(EnvClassBordering, PROJECTNAME)


def finalizeSchema(schema):
    """
    Finalizes the type schema to alter some fields
    """
    schema.moveField("city", after="workLocations")
    schema.moveField("zipcode", after="city")
    schema.moveField("manualParcels", after="zipcode")
    schema.moveField("foldermanagers", after="manualParcels")
    schema.moveField("description", after="additionalLegalConditions")
    schema.moveField("missingPartsDetails", after="missingParts")
    to_remove_fields = (
        "annoncedDelay",
        "ftSolicitOpinionsTo",
    )
    for field in to_remove_fields:
        if field in schema:
            del schema[field]
    return schema


finalizeSchema(EnvClassBordering_schema)
