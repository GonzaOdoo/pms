# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
import logging
from datetime import timedelta

from odoo import api, fields, models

_logger = logging.getLogger(__name__)

UNPAID_BOOKING_HOURS = 24


class SaleOrder(models.Model):
    _inherit = "sale.order"

    @api.depends("partner_id", "website_id")
    def _compute_partner_invoice_id(self):
        """Invoice website orders to the customer, never to their parent company."""
        res = super()._compute_partner_invoice_id()
        for order in self.filtered("website_id"):
            partner = order.partner_id
            if partner not in (
                order.partner_invoice_id | order.partner_invoice_id.parent_id
            ):
                order.partner_invoice_id = partner
        return res

    @api.model
    def _cron_cancel_unpaid_bookings(self):
        """Release the dates of website bookings nobody paid for in time."""
        limit = fields.Datetime.now() - timedelta(hours=UNPAID_BOOKING_HOURS)
        orders = self.search(
            [
                ("website_id", "!=", False),
                ("state", "in", ("draft", "sent")),
                ("order_line.pms_reservation_id.stage_id.is_closed", "=", False),
                ("order_line.pms_reservation_id.create_date", "<=", limit),
            ]
        )
        for order in orders:
            try:
                with self.env.cr.savepoint():
                    # Skip an order that is being paid right now.
                    if order.try_lock_for_update():
                        order._cancel_unpaid_booking(limit)
            except Exception:
                _logger.exception("Could not cancel the unpaid booking %s", order.name)

    def _cancel_unpaid_booking(self, limit):
        """Cancel the order and its reservations if it is unpaid since ``limit``.

        The time counts from the last reservation or the last payment attempt still
        open. Reservations confirmed by the mutual are kept even if unpaid.
        """
        self.ensure_one()
        reservations = self.order_line.pms_reservation_id.filtered(
            lambda reservation: not reservation.stage_id.is_closed
        )
        unpaid_stages = self.env.ref("pms_sale.pms_stage_new") | self.env.ref(
            "pms_sale.pms_stage_booked"
        )
        transactions = self.transaction_ids
        if (
            not reservations
            or reservations.stage_id - unpaid_stages
            or transactions.filtered(lambda tx: tx.state in ("authorized", "done"))
        ):
            return False
        open_transactions = transactions.filtered(
            lambda tx: tx.state in ("draft", "pending")
        )
        if (
            max(
                reservations.mapped("create_date")
                + open_transactions.mapped("create_date")
            )
            > limit
        ):
            return False
        reservations.action_cancel()
        self._action_cancel()
        self.message_post(
            body=f"Reserva cancelada: pasaron {UNPAID_BOOKING_HOURS} horas sin pago."
        )
        return True
