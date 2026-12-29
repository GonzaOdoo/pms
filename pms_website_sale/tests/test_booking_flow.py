# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
from datetime import timedelta
from urllib.parse import parse_qs, urlparse

from lxml import html

from odoo import fields
from odoo.tests import JsonRpcException, tagged

from odoo.addons.payment.tests.http_common import PaymentHttpCommon


@tagged("post_install", "-at_install")
class TestBookingFlow(PaymentHttpCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.product = cls.env.ref("pms_sale.product_product_reservation")
        cls.product.taxes_id = False
        cls.mutual = cls.env["res.partner"].create(
            {"name": "Mutual Test", "is_company": True}
        )
        cls.traveller = cls.env["res.users"].create(
            {
                "name": "Ana Gómez",
                "login": "booking_traveller",
                "password": "booking_traveller",
                "email": "ana@example.com",
                "group_ids": [(6, 0, cls.env.ref("base.group_portal").ids)],
            }
        )
        cls.traveller.partner_id.write(
            {
                # A parent company must not end up being invoiced.
                "parent_id": cls.mutual.id,
                "mutual_id": cls.mutual.id,
                "type": "other",
                "street": "Calle 1",
                "city": "Mendoza",
                "zip": "5500",
                "country_id": cls.env.ref("base.ar").id,
                "state_id": cls.env.ref("base.state_ar_m").id,
                "phone": "2611234567",
            }
        )
        cls.house = cls._create_property("Casa Test", no_of_guests=4, min_nights=2)
        cls.house_offer = cls._create_offer(cls.house, 100)
        cls.hotel = cls._create_property("Hotel Test", property_type="hotel")
        cls._create_offer(cls.hotel, 50)
        cls.double = cls._create_room_type("Doble", capacity=2, rooms=2)
        cls.single = cls._create_room_type("Single", capacity=1, rooms=1)
        today = fields.Date.today()
        cls.dates = {
            "date_start": str(today + timedelta(days=30)),
            "date_end": str(today + timedelta(days=33)),
        }
        cls.contact = {
            "first_name": "Ana",
            "last_name": "Gómez",
            "document": "30.123.456",
            "email": "ana@example.com",
            "phone": "2611234567",
            "special_requests": "Llegamos tarde",
            "terms": "1",
        }

    @classmethod
    def _create_property(cls, name, **values):
        return cls.env["pms.property"].create(
            {
                "name": name,
                "owner_id": cls.mutual.id,
                "min_nights": 1,
                "max_nights": 30,
                "website_published": True,
                **values,
            }
        )

    @classmethod
    def _create_offer(cls, property_rec, price):
        return cls.env["pms.property.reservation"].create(
            {
                "name": "Tarifa",
                "product_id": cls.product.id,
                "property_id": property_rec.id,
                "price": price,
            }
        )

    @classmethod
    def _create_room_type(cls, name, capacity, rooms):
        room_type = cls.env["pms.accommodation.type"].create(
            {"name": name, "property_id": cls.hotel.id, "capacity": capacity}
        )
        cls.env["pms.room"].create(
            [
                {
                    "name": f"{name} {index}",
                    "property_id": cls.hotel.id,
                    "type_id": cls.env.ref("pms_base.pms_room_type_bed").id,
                    "accommodation_type_id": room_type.id,
                }
                for index in range(rooms)
            ]
        )
        return room_type

    def _login(self):
        self.authenticate("booking_traveller", "booking_traveller")

    def _quote(self, property_rec, **params):
        return self.make_jsonrpc_request(
            f"/property/{property_rec.id}/quote",
            {**self.dates, "adults": "2", "children": "0", **params},
        )

    def _reserve_url(self, property_rec):
        return f"/property/{property_rec.id}/reserve"

    def _get_details(self, property_rec, **params):
        return self.url_open(
            self._reserve_url(property_rec),
            params={**self.dates, "adults": "2", "children": "0", **params},
        )

    def _submit(self, property_rec, selection, answers):
        """Submit the form as rendered, filling in ``answers``."""
        page = self._get_details(property_rec, **selection)
        form = html.fromstring(page.text).get_element_by_id("pmsBookingDetails")
        return self.url_open(
            self._reserve_url(property_rec),
            data={**dict(form.form_values()), **answers},
            allow_redirects=False,
        )

    def _reservations(self, property_rec):
        return self.env["pms.reservation"].search(
            [("property_id", "=", property_rec.id)], order="id"
        )

    def test_quote_prices_the_stay(self):
        quote = self._quote(self.house)
        self.assertTrue(quote["available"])
        self.assertEqual(quote["nights"], 3)
        self.assertIn("300", quote["total"])
        self.assertEqual(quote["lines"][-1]["amount"], "Incluidos")

    def test_quote_adds_taxes_like_the_order(self):
        self.product.taxes_id = self.env["account.tax"].create(
            {
                "name": "IVA 21",
                "amount": 21,
                "price_include_override": "tax_excluded",
                "company_id": self.env.company.id,
            }
        )
        self._login()
        quote = self._quote(self.house)
        self.assertIn("363", quote["total"])
        self._submit(self.house, {}, {**self.contact, "guest_0_1": "Beto"})
        order = self._reservations(self.house).sale_order_id
        self.assertEqual(order.amount_total, 363)

    def test_quote_refusals(self):
        short_stay = str(
            fields.Date.to_date(self.dates["date_start"]) + timedelta(days=1)
        )
        cases = [
            ({"date_start": ""}, "fechas"),
            ({"date_start": "2020-01-01"}, "ya pasó"),
            ({"date_end": short_stay}, "mínima"),
            ({"adults": "0"}, "adulto"),
            ({"adults": "3", "children": "2"}, "hasta 4"),
            ({"adults": "99999999"}, "hasta 50"),
            ({"offer": "999999"}, "tarifa"),
        ]
        for params, message in cases:
            with self.subTest(params=params):
                quote = self._quote(self.house, **params)
                self.assertFalse(quote["available"])
                self.assertIn(message, quote["error"])

    def test_quote_hotel_refusals(self):
        for rooms, message in [
            ("", "al menos una"),
            (f"{self.double.id}:3", "suficientes"),
            (f"{self.double.id}:2,{self.single.id}:1", "un adulto"),
            (f"{self.single.id}:1", "hasta 1"),
            ("abc,:,5:x", "al menos una"),
        ]:
            with self.subTest(rooms=rooms):
                quote = self._quote(self.hotel, rooms=rooms)
                self.assertFalse(quote["available"])
                self.assertIn(message, quote["error"])

    def test_unpublished_property_is_not_bookable(self):
        self.house.website_published = False
        with self.assertRaises(JsonRpcException):
            self._quote(self.house)
        self._login()
        self.assertEqual(self._get_details(self.house).status_code, 404)

    def test_public_user_logs_in_and_keeps_the_selection(self):
        response = self.url_open(
            self._reserve_url(self.house),
            params={**self.dates, "adults": "3"},
            allow_redirects=False,
        )
        location = urlparse(response.headers["Location"])
        self.assertEqual(location.path, "/web/login")
        target = urlparse(parse_qs(location.query)["redirect"][0])
        self.assertEqual(target.path, self._reserve_url(self.house))
        self.assertEqual(parse_qs(target.query)["adults"], ["3"])
        self.assertEqual(
            parse_qs(target.query)["date_start"], [self.dates["date_start"]]
        )

    def test_property_page_shows_the_panel(self):
        page = self.url_open(self.hotel.website_url).text
        self.assertIn('id="pmsBooking"', page)
        self.assertIn("data-hotel-room-quantity", page)
        self.assertNotIn("pmsBookingModal", page)

    def test_details_page_is_prefilled(self):
        self._login()
        page = self._get_details(self.house, children="1")
        self.assertEqual(page.status_code, 200)
        for text in ("Confirmá tu reserva", "Mutual Test", "ana@example.com", "Chico 1"):
            self.assertIn(text, page.text)

    def test_invalid_details_do_not_book(self):
        self._login()
        response = self._submit(
            self.house,
            {"children": "1"},
            {**self.contact, "document": "abc", "email": "x", "guest_0_2_age": "40"},
        )
        self.assertEqual(response.status_code, 200)
        for text in ("DNI válido", "email válido", "Completá el nombre", "0 a 17"):
            self.assertIn(text, response.text)
        # What was already typed is kept.
        self.assertIn("Llegamos tarde", response.text)
        self.assertFalse(self._reservations(self.house))

    def test_house_booking(self):
        self._login()
        response = self._submit(
            self.house,
            {"children": "1"},
            {
                **self.contact,
                "guest_0_1": "Beto",
                "guest_0_2": "Cami",
                "guest_0_2_age": "9",
            },
        )
        self.assertIn("/shop/checkout", response.headers["Location"])
        reservation = self._reservations(self.house)
        self.assertEqual(len(reservation), 1)
        self.assertEqual((reservation.adults, reservation.children), (2, 1))
        self.assertEqual(reservation.contact_document, "30123456")
        self.assertEqual(reservation.special_requests, "Llegamos tarde")
        self.assertEqual(
            reservation.guest_ids.mapped("name"), ["Ana Gómez", "Beto", "Cami"]
        )
        self.assertEqual(reservation.guest_ids.filtered("is_child").age, 9)
        self.assertEqual(reservation.sale_order_id.amount_total, 300)
        self.assertEqual(
            reservation.sale_order_id.partner_invoice_id, self.traveller.partner_id
        )

        payment = self.url_open("/shop/checkout?try_skip_step=true")
        self.assertEqual(urlparse(payment.url).path, "/shop/payment")
        self.assertIn("Cómo pagás", payment.text)
        self.assertIn("Casa Test", payment.text)

    def test_hotel_booking_spreads_guests(self):
        self._login()
        self._submit(
            self.hotel,
            {
                "adults": "3",
                "children": "1",
                "rooms": f"{self.double.id}:2,{self.single.id}:1",
            },
            {
                **self.contact,
                "guest_0_1": "Cami",
                "guest_0_1_age": "4",
                "guest_1_0": "Beto",
                "guest_2_0": "Dani",
            },
        )
        reservations = self._reservations(self.hotel)
        self.assertEqual(len(reservations), 3)
        self.assertEqual(len(reservations.room_id), 3)
        self.assertEqual(reservations.mapped("adults"), [1, 1, 1])
        self.assertEqual(sum(reservations.mapped("children")), 1)
        for reservation in reservations:
            self.assertLessEqual(
                reservation.no_of_guests, reservation.accommodation_type_id.capacity
            )
        self.assertEqual(reservations.sale_order_id.amount_total, 450)

    def test_going_back_replaces_the_unpaid_booking(self):
        self._login()
        answers = {**self.contact, "guest_0_1": "Beto"}
        self._submit(self.house, {}, answers)
        first = self._reservations(self.house)
        self.assertTrue(self._quote(self.house)["available"])
        self._submit(self.house, {}, answers)
        active = self._reservations(self.house).filtered(
            lambda item: not item.stage_id.is_closed
        )
        self.assertEqual(len(active), 1)
        self.assertNotEqual(active, first)
        self.assertEqual(active.sale_order_id.amount_total, 300)

        # Somebody else still sees the dates as taken.
        self.authenticate(None, None)
        self.assertFalse(self._quote(self.house)["available"])

    def test_confirmation_follows_the_payment(self):
        self._login()
        self._submit(self.house, {}, {**self.contact, "guest_0_1": "Beto"})
        self.url_open("/shop/checkout?try_skip_step=true")
        reservation = self._reservations(self.house)
        order = reservation.sale_order_id

        page = self.url_open("/shop/confirmation").text
        self.assertIn("Todavía falta el pago", page)
        self.assertNotIn("Reserva confirmada", page)
        retry = self.url_open("/shop/payment")
        self.assertIn("Cómo pagás", retry.text)

        transaction = self._create_transaction(
            "redirect",
            amount=order.amount_total,
            currency_id=order.currency_id.id,
            partner_id=order.partner_id.id,
            sale_order_ids=[(6, 0, order.ids)],
        ).with_context(payment_safe_write=True)
        transaction._set_pending()
        self.assertIn(
            "Recibimos tu reserva", self.url_open("/shop/confirmation").text
        )
        transaction._set_done()
        page = self.url_open("/shop/confirmation").text
        self.assertIn("Reserva confirmada", page)
        self.assertIn(reservation.name, page)

    def _book_house(self):
        self._login()
        self._submit(self.house, {}, {**self.contact, "guest_0_1": "Beto"})
        return self._reservations(self.house)

    def _age(self, records, hours):
        """Pretend the records were created ``hours`` ago."""
        self.env.flush_all()
        self.env.cr.execute(
            f"UPDATE {records._table} SET create_date = %s WHERE id = ANY(%s)",
            [fields.Datetime.now() - timedelta(hours=hours), records.ids],
        )
        records.invalidate_recordset()

    def _pay(self, order):
        return self._create_transaction(
            "redirect",
            amount=order.amount_total,
            currency_id=order.currency_id.id,
            partner_id=order.partner_id.id,
            sale_order_ids=[(6, 0, order.ids)],
        ).with_context(payment_safe_write=True)

    def test_unpaid_booking_expires_after_24_hours(self):
        reservation = self._book_house()
        order = reservation.sale_order_id
        self._age(reservation, 23)
        self.env["sale.order"]._cron_cancel_unpaid_bookings()
        self.assertFalse(reservation.stage_id.is_closed)

        self._age(reservation, 25)
        self.env.ref(
            "pms_website_sale.ir_cron_cancel_unpaid_bookings"
        ).method_direct_trigger()
        self.assertEqual(
            reservation.stage_id, self.env.ref("pms_sale.pms_stage_cancelled")
        )
        self.assertEqual(order.state, "cancel")
        self.assertEqual(self.url_open("/shop/payment").status_code, 200)
        self.authenticate(None, None)
        self.assertTrue(self._quote(self.house)["available"])

    def test_announced_transfer_restarts_the_24_hours(self):
        reservation = self._book_house()
        order = reservation.sale_order_id
        self.url_open("/shop/checkout?try_skip_step=true")
        self.url_open("/shop/payment")
        transaction = self._pay(order)
        transaction._set_pending()
        self._age(reservation, 40)
        self._age(transaction, 20)
        self.env["sale.order"]._cron_cancel_unpaid_bookings()
        self.assertFalse(reservation.stage_id.is_closed)

        self._age(transaction, 25)
        self.env["sale.order"]._cron_cancel_unpaid_bookings()
        self.assertTrue(reservation.stage_id.is_closed)
        self.assertIn(
            "Esta reserva se canceló", self.url_open("/shop/confirmation").text
        )

    def test_paid_or_confirmed_bookings_do_not_expire(self):
        reservation = self._book_house()
        transaction = self._pay(reservation.sale_order_id)
        transaction._set_done()
        self._age(reservation, 48)
        self._age(transaction, 48)
        self.env["sale.order"]._cron_cancel_unpaid_bookings()
        self.assertFalse(reservation.stage_id.is_closed)

        transaction.unlink()
        reservation.action_confirm()
        self.env["sale.order"]._cron_cancel_unpaid_bookings()
        self.assertFalse(reservation.stage_id.is_closed)
