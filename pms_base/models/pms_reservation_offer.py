# Copyright (c) 2026
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
from odoo import api, fields, models
from odoo.exceptions import ValidationError


class PmsReservationOffer(models.Model):
    _name = "pms.reservation.offer"
    _description = "Reservation Offer"
    _order = "date_start desc, name"

    name = fields.Char(required=True)
    property_id = fields.Many2one(
        "pms.property",
        string="Property",
        required=True,
        ondelete="cascade",
        index=True,
    )
    target_type = fields.Selection(
        [
            ("property", "House reservation"),
            ("accommodation_type", "Room type"),
        ],
        string="Price Affected",
        required=True,
        default="property",
    )
    accommodation_type_id = fields.Many2one(
        "pms.accommodation.type",
        string="Room Type",
        ondelete="cascade",
        domain="[('property_id', '=', property_id)]",
    )
    date_start = fields.Date(string="Start Date", required=True)
    date_end = fields.Date(string="End Date", required=True)
    audience = fields.Selection(
        [("affiliates", "Affiliates"), ("all", "Everyone")],
        string="Applies To",
        required=True,
        default="all",
    )
    discount_type = fields.Selection(
        [
            ("percentage", "Percentage"),
            ("fixed", "Fixed Amount"),
            ("free_days", "Free Days"),
        ],
        string="Discount Type",
        required=True,
        default="percentage",
    )
    discount_value = fields.Float(string="Discount Value", required=True)
    requirement_type = fields.Selection(
        [
            ("days", "Minimum Stay (Days)"),
            ("people", "Minimum Number of People"),
            ("minimum_amount", "Minimum Amount"),
        ],
        string="Application Requirement",
        required=True,
    )
    requirement_value = fields.Float(string="Requirement Value", required=True)
    currency_id = fields.Many2one(
        "res.currency",
        string="Currency",
        required=True,
        default=lambda self: self.env.company.currency_id,
    )
    active = fields.Boolean(default=True)

    @api.constrains("property_id", "target_type", "accommodation_type_id")
    def _check_price_target(self):
        for offer in self:
            is_room_type_target = offer.target_type == "accommodation_type"
            if is_room_type_target and (
                not offer.accommodation_type_id
                or offer.property_id.property_type != "hotel"
                or offer.accommodation_type_id.property_id != offer.property_id
            ):
                raise ValidationError(
                    self.env._(
                        "A room type offer must target an accommodation type "
                        "belonging to the selected hotel."
                    )
                )
            if not is_room_type_target and offer.accommodation_type_id:
                raise ValidationError(
                    self.env._(
                        "A house reservation offer cannot target a room type."
                    )
                )
            if not is_room_type_target and offer.property_id.property_type == "hotel":
                raise ValidationError(
                    self.env._(
                        "Offers for a hotel must target one of its room types."
                    )
                )

    @api.constrains("date_start", "date_end")
    def _check_dates(self):
        for offer in self:
            if (
                offer.date_start
                and offer.date_end
                and offer.date_end < offer.date_start
            ):
                raise ValidationError(
                    self.env._("The end date must be on or after the start date.")
                )

    @api.constrains("discount_type", "discount_value")
    def _check_discount_value(self):
        for offer in self:
            if offer.discount_value <= 0:
                raise ValidationError(
                    self.env._("The discount value must be greater than zero.")
                )
            if (
                offer.discount_type == "percentage"
                and offer.discount_value > 100
            ):
                raise ValidationError(
                    self.env._("A percentage discount cannot exceed 100%.")
                )
            if (
                offer.discount_type == "free_days"
                and not offer.discount_value.is_integer()
            ):
                raise ValidationError(
                    self.env._("The number of free days must be a whole number.")
                )

    @api.constrains("requirement_type", "requirement_value")
    def _check_requirement_value(self):
        for offer in self:
            if offer.requirement_value <= 0:
                raise ValidationError(
                    self.env._("The application requirement must be greater than zero.")
                )
            if (
                offer.requirement_type in ("days", "people")
                and not offer.requirement_value.is_integer()
            ):
                raise ValidationError(
                    self.env._("Days and number of people must be whole numbers.")
                )
