from odoo import fields, models


class PmsPropertyReject(models.TransientModel):
    _name = "pms.property.reject"
    _description = "Rechazar propiedad"

    property_id = fields.Many2one(
        "pms.property", string="Propiedad", required=True, ondelete="cascade"
    )
    owner_id = fields.Many2one(related="property_id.owner_id", string="Mutual")
    owner_email = fields.Char(related="property_id.owner_id.email", string="Email")
    reason = fields.Text(string="Motivo del rechazo", required=True)

    def action_confirm(self):
        self.ensure_one()
        self.property_id._reject(self.reason)
        return {"type": "ir.actions.act_window_close"}
