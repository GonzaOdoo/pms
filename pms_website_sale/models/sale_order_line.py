# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
from odoo import models


class SaleOrderLine(models.Model):
    _inherit = "sale.order.line"

    def _get_line_header(self):
        """Name what is being booked instead of the generic reservation product."""
        reservation = self.pms_reservation_id
        if not reservation.property_id:
            return super()._get_line_header()
        parts = [reservation.property_id.name, reservation.accommodation_type_id.name]
        return " · ".join(part for part in parts if part)
