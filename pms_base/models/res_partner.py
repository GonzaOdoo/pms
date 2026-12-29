# Copyright (c) 2021 Open Source Integrators
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
from odoo import fields, models


class ResPartner(models.Model):
    _inherit = "res.partner"

    is_property = fields.Boolean(string="Is a Property")
    # Not the parent company: a child contact is invoiced to its parent and shares
    # the parent's orders and addresses in the portal.
    mutual_id = fields.Many2one(
        "res.partner",
        string="Mutual",
        help="Mutual this customer is affiliated to.",
        index=True,
        ondelete="set null",
    )
