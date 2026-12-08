from Products.urban.browser.licence.miscdemandview import MiscDemandView


class MiscDemandEnvironmentView(MiscDemandView):

    def getMacroViewName(self):
        return "miscdemandenvironment-macros"
