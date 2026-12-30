from odoo import models


class PmsProperty(models.Model):
    _inherit = "pms.property"

    def _get_owner_panel_url(self):
        return f"{self.get_base_url()}/my/properties/{self.id}"
