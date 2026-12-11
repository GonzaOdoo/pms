# Copyright (c) 2026
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
from odoo.exceptions import ValidationError

from .common import PmsBaseCase


class TestPmsReservationOffer(PmsBaseCase):
    def _offer_values(self, **overrides):
        values = {
            "name": "Summer offer",
            "property_id": self.property.id,
            "target_type": "property",
            "date_start": "2030-01-01",
            "date_end": "2030-01-31",
            "audience": "all",
            "discount_type": "percentage",
            "discount_value": 15,
            "requirement_type": "days",
            "requirement_value": 3,
        }
        values.update(overrides)
        return values

    def test_create_house_reservation_offer(self):
        offer = self.env["pms.reservation.offer"].create(self._offer_values())
        self.assertEqual(offer.property_id, self.property)
        self.assertFalse(offer.accommodation_type_id)

    def test_hotel_offer_requires_room_type_from_same_property(self):
        hotel = self.env["pms.property"].create(
            {
                "name": "Test Hotel",
                "owner_id": self.owner.id,
                "property_type": "hotel",
                "tz": "UTC",
            }
        )
        accommodation_type = self.env["pms.accommodation.type"].create(
            {"name": "Double", "property_id": hotel.id}
        )
        offer = self.env["pms.reservation.offer"].create(
            self._offer_values(
                property_id=hotel.id,
                target_type="accommodation_type",
                accommodation_type_id=accommodation_type.id,
            )
        )
        self.assertEqual(offer.accommodation_type_id, accommodation_type)

        with self.assertRaises(ValidationError):
            with self.env.cr.savepoint():
                self.env["pms.reservation.offer"].create(
                    self._offer_values(
                        property_id=hotel.id,
                        target_type="accommodation_type",
                    )
                )

    def test_offer_rejects_invalid_dates_and_discount(self):
        with self.assertRaises(ValidationError):
            with self.env.cr.savepoint():
                self.env["pms.reservation.offer"].create(
                    self._offer_values(
                        date_start="2030-02-01",
                        date_end="2030-01-31",
                    )
                )
        with self.assertRaises(ValidationError):
            with self.env.cr.savepoint():
                self.env["pms.reservation.offer"].create(
                    self._offer_values(discount_value=101)
                )
