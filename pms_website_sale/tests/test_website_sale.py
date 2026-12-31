# Copyright (c) 2024 Gray Matter Logic
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
import json
from datetime import datetime, timedelta
from urllib.parse import urlencode

from lxml import html

from odoo.tests import HttpCase, tagged


@tagged("post_install", "-at_install")
class TestWebsiteSaleControllers(HttpCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.website = cls.env.ref("website.default_website")
        cls.product = cls.env.ref("pms_sale.product_product_reservation")
        cls.partner_owner = cls.env["res.partner"].create({"name": "Website Owner"})
        cls.property = cls.env["pms.property"].create(
            {
                "name": "Website Sale Property",
                "owner_id": cls.partner_owner.id,
                "website_id": cls.website.id,
                "is_published": True,
                "website_published": True,
                "city": "Boston",
                "no_of_guests": 6,
                "min_nights": 1,
                "max_nights": 14,
            }
        )
        cls.reservation_type = cls.env["pms.property.reservation"].create(
            {
                "name": "Nightly Rate",
                "product_id": cls.product.id,
                "price": 120.0,
                "property_id": cls.property.id,
            }
        )
        cls.global_reservation_type = cls.env["pms.property.reservation"].create(
            {
                "name": "Global Rate",
                "product_id": cls.product.id,
                "price": 99.0,
            }
        )
        cls.category = cls.env["pms.website.category"].create({"name": "City Stays"})
        cls.property.property_category_ids = cls.category
        today = datetime.now()
        cls.dates_free = (
            (today + timedelta(days=60)).strftime("%Y-%m-%d"),
            (today + timedelta(days=65)).strftime("%Y-%m-%d"),
        )
        cls.dates_blocked = (
            (today + timedelta(days=70)).strftime("%Y-%m-%d"),
            (today + timedelta(days=75)).strftime("%Y-%m-%d"),
        )
        cls.dates_cart = (
            (today + timedelta(days=80)).strftime("%Y-%m-%d"),
            (today + timedelta(days=85)).strftime("%Y-%m-%d"),
        )

    def _jsonrpc(self, url, params):
        return self.url_open(
            url,
            data=json.dumps(
                {"jsonrpc": "2.0", "method": "call", "params": params}
            ).encode(),
            headers={"Content-Type": "application/json"},
        )

    def test_property_listing_page(self):
        image = self.env["pms.property.image"].create(
            {
                "name": "Listing image",
                "image_1920": (
                    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwC"
                    "AAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
                ),
                "property_id": self.property.id,
            }
        )
        self.authenticate(None, None)
        response = self.url_open("/property")
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Website Sale Property", response.content)
        self.assertIn(b"amu-property-end", response.content)
        self.assertIn(b"Capacidad m\xc3\xa1xima:", response.content)
        self.assertIn(b"2 personas", response.content)
        self.assertIn(self.property.website_url.encode(), response.content)
        self.assertIn(b"amu-property-price", response.content)
        self.assertIn(b"por noche", response.content)
        self.assertIn(b"Ver disponibilidad", response.content)
        self.assertNotIn("Cabañas Bahía Manzano".encode(), response.content)
        self.assertIn(
            f"/web/image/pms.property.image/{image.id}/image_1024".encode(),
            response.content,
        )
        self.assertIn(b"amu-property-results-header", response.content)
        self.assertNotIn(b"Mejor para familias", response.content)
        for sort in (b"price_asc", b"price_desc", b"newest", b"name"):
            self.assertIn(b'value="%s"' % sort, response.content)
        self.assertIn(b"Ver mapa", response.content)
        self.assertNotIn(b"data-results-view", response.content)
        self.assertIn(b"class=\"amu-property-grid\"", response.content)
        self.assertIn(b"amu-property-filters", response.content)
        self.assertIn("¿Con quién vas?".encode(), response.content)
        self.assertIn(b"En familia", response.content)
        self.assertIn(b"amu-amenity-filters", response.content)

    def test_property_rates_use_general_fallback_on_directory_and_detail(self):
        self.env["pms.accommodation.type"].create(
            [
                {
                    "name": "Custom Room",
                    "property_id": self.property.id,
                    "price": 150,
                    "has_custom_price": True,
                },
                {
                    "name": "General Rate Room",
                    "property_id": self.property.id,
                },
            ]
        )
        self.authenticate(None, None)
        response = self.url_open("/properties")
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"120", response.content)
        self.assertIn(b"Reservar", response.content)

        response = self.url_open(self.property.website_url)
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"150", response.content)
        self.assertIn(b"120", response.content)
        self.assertIn(b"Reservar", response.content)

    def test_property_listing_hides_setup_drafts(self):
        self.env["pms.property"].create(
            {
                "name": "Unfinished Property",
                "owner_id": self.partner_owner.id,
                "website_id": self.website.id,
                "is_published": True,
                "setup_state": "draft",
                "city": "Boston",
            }
        )
        self.authenticate(None, None)
        response = self.url_open("/property")
        self.assertEqual(response.status_code, 200)
        self.assertNotIn(b"Unfinished Property", response.content)

    def test_property_search_by_city(self):
        self.authenticate(None, None)
        response = self.url_open("/property?search=Boston")
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Website Sale Property", response.content)

    def test_location_suggestions_and_search_without_city(self):
        state = self.env["res.country.state"].search([], limit=1)
        self.assertTrue(state)
        country = state.country_id
        self.property.write(
            {"country_id": country.id, "state_id": state.id}
        )
        cityless_property = self.env["pms.property"].create(
            {
                "name": "Property Without City",
                "owner_id": self.partner_owner.id,
                "website_id": self.website.id,
                "is_published": True,
                "country_id": country.id,
                "state_id": state.id,
                "no_of_guests": 6,
                "min_nights": 1,
                "max_nights": 14,
            }
        )
        self.authenticate(None, None)

        suggestions_response = self.url_open("/property/locations")
        self.assertEqual(suggestions_response.status_code, 200)
        suggestions = json.loads(suggestions_response.content)
        self.assertIn(
            {
                "label": state.name,
                "country_id": country.id,
                "state_id": state.id,
                "city": "",
            },
            suggestions,
        )

        response = self.url_open(
            "/property?"
            + urlencode(
                {
                    "search": state.name,
                    "location_country_id": country.id,
                    "location_state_id": state.id,
                }
            )
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn(cityless_property.name.encode(), response.content)
        self.assertNotIn(b"Website Sale Property", response.content)

        response = self.url_open(
            "/property?"
            + urlencode(
                {
                    "search": f"{state.name}, Boston",
                    "location_country_id": country.id,
                    "location_state_id": state.id,
                    "location_city": "Boston",
                }
            )
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Website Sale Property", response.content)
        self.assertNotIn(cityless_property.name.encode(), response.content)

    def test_property_search_by_guest_count(self):
        self.authenticate(None, None)
        response = self.url_open("/property?guest_select=6")
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Website Sale Property", response.content)

    def test_property_search_filters_by_property_type(self):
        hotel = self.env["pms.property"].create(
            {
                "name": "Boston Hotel",
                "owner_id": self.partner_owner.id,
                "website_id": self.website.id,
                "is_published": True,
                "city": "Boston",
                "property_type": "hotel",
            }
        )
        self.authenticate(None, None)

        response = self.url_open("/property?search=Boston&property_type=hotel")

        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Boston Hotel", response.content)
        self.assertNotIn(b"Website Sale Property", response.content)

    def test_property_search_filters_by_amenity(self):
        amenity = self.env["pms.amenity"].create({"name": "Private garden"})
        self.property.amenity_ids = [(4, amenity.id)]
        self.env["pms.property"].create(
            {
                "name": "Boston Without Garden",
                "owner_id": self.partner_owner.id,
                "website_id": self.website.id,
                "is_published": True,
                "city": "Boston",
            }
        )
        self.authenticate(None, None)

        response = self.url_open(
            f"/property?search=Boston&amenity_ids={amenity.id}"
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Website Sale Property", response.content)
        self.assertNotIn(b"Boston Without Garden", response.content)

    def test_property_search_displays_and_preserves_filters(self):
        amenity = self.env["pms.amenity"].create({"name": "Private balcony"})
        self.authenticate(None, None)

        response = self.url_open(
            f"/property?search=Boston&date_start=2026-10-12&date_end=2026-12-15"
            f"&guest_select=3&property_type=house&amenity_ids={amenity.id}"
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn(b'name="search"', response.content)
        self.assertIn(b'data-location-search', response.content)
        self.assertIn(b'name="location_country_id"', response.content)
        self.assertIn(b'name="location_state_id"', response.content)
        self.assertIn(b'name="location_city"', response.content)
        self.assertIn(b'name="date_start"', response.content)
        self.assertIn(b'name="date_end"', response.content)
        self.assertIn(b'placeholder="Llegada"', response.content)
        self.assertIn(b'value="12/10/2026"', response.content)
        self.assertIn(b'value="15/12/2026"', response.content)
        self.assertIn(b'data-calendar="start"', response.content)
        self.assertIn(b'data-calendar="end"', response.content)
        self.assertIn(b'name="guest_select"', response.content)
        self.assertIn(b'name="amenity_ids"', response.content)
        self.assertIn(b'data-remove-filter="amenity"', response.content)
        self.assertIn(b"Private balcony", response.content)

    def test_property_search_hides_parent_with_children(self):
        self.env["pms.property"].create(
            {
                "name": "Child Unit",
                "owner_id": self.partner_owner.id,
                "parent_id": self.property.id,
                "website_id": self.website.id,
                "is_published": True,
                "website_published": True,
                "city": "Boston",
            }
        )
        self.authenticate(None, None)
        response = self.url_open("/property?search=Boston")
        self.assertEqual(response.status_code, 200)
        self.assertNotIn(b"Website Sale Property", response.content)
        self.assertIn(b"Child Unit", response.content)

    def test_property_search_by_category(self):
        self.authenticate(None, None)
        slug = self.env["ir.http"]._slug(self.category)
        response = self.url_open(f"/property/category/{slug}")
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Website Sale Property", response.content)

    def test_property_search_excludes_booked_dates(self):
        stage_confirmed = self.env.ref("pms_sale.pms_stage_confirmed")
        self.env["pms.reservation"].create(
            {
                "property_id": self.property.id,
                "start": self.dates_blocked[0],
                "stop": self.dates_blocked[1],
                "stage_id": stage_confirmed.id,
            }
        )
        self.authenticate(None, None)
        start = datetime.strptime(self.dates_blocked[0], "%Y-%m-%d").strftime(
            "%d/%m/%Y"
        )
        end = datetime.strptime(self.dates_blocked[1], "%Y-%m-%d").strftime("%d/%m/%Y")
        response = self.url_open(
            f"/property?date_start={self.dates_blocked[0]}"
            f"&date_end={self.dates_blocked[1]}"
        )
        self.assertEqual(response.status_code, 200)
        self.assertNotIn(b"Website Sale Property", response.content)

        legacy_response = self.url_open(f"/property?date_range={start} - {end}")
        self.assertEqual(legacy_response.status_code, 200)
        self.assertNotIn(b"Website Sale Property", legacy_response.content)

    def test_search_filters_rooms_guests_pets_and_work(self):
        hotel = self.env["pms.property"].create(
            {
                "name": "Searchable Hotel",
                "owner_id": self.partner_owner.id,
                "website_id": self.website.id,
                "is_published": True,
                "website_published": True,
                "city": "Boston",
                "property_type": "hotel",
                "no_of_guests": 8,
            }
        )
        accommodation_type = self.env["pms.accommodation.type"].create(
            {
                "name": "Double",
                "property_id": hotel.id,
                "capacity": 2,
            }
        )
        for room_name in ("Search Room 1", "Search Room 2"):
            self.env["pms.room"].create(
                {
                    "name": room_name,
                    "property_id": hotel.id,
                    "type_id": self.env.ref("pms_base.pms_room_type_bed").id,
                    "accommodation_type_id": accommodation_type.id,
                }
            )
        hotel.amenity_ids = [
            (
                6,
                0,
                [
                    self.env.ref("pms_base.pms_amenity_pets_allowed").id,
                    self.env.ref("pms_base.pms_amenity_dedicated_workspace").id,
                ],
            )
        ]
        self.authenticate(None, None)

        response = self.url_open(
            "/property?adults=2&children=2&rooms=2&guest_select=4&work=1&pets=1"
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Searchable Hotel", response.content)
        self.assertIn(b"2 adultos", response.content)
        self.assertIn(b"2 ni\xc3\xb1os", response.content)
        self.assertIn(b"2 habitaciones", response.content)
        self.assertRegex(response.text, r'name="work"[^>]*value="1"')
        self.assertRegex(response.text, r'name="pets"[^>]*value="1"')

        too_many_rooms = self.url_open(
            "/property?adults=2&children=2&rooms=3&guest_select=4"
        )
        self.assertNotIn(b"Searchable Hotel", too_many_rooms.content)

    def _search_cards(self, **params):
        """Cards of the results page: [(property name, price block text)]."""
        response = self.url_open(f"/property?{urlencode(params)}")
        self.assertEqual(response.status_code, 200)
        return [
            (
                card.xpath(".//h2")[0].text_content().strip(),
                " ".join(
                    card.xpath(".//*[contains(@class, 'amu-property-end')]")[0]
                    .text_content()
                    .split()
                ),
            )
            for card in html.fromstring(response.content).xpath(
                "//article[contains(@class, 'amu-property-card')]"
            )
        ]

    def test_search_map_links_use_the_address(self):
        self.property.write({"street": "Calle 123", "city": "Maptown"})
        self.authenticate(None, None)
        page = html.fromstring(self.url_open("/property?search=Maptown").content)
        card_link = page.xpath("//a[@class='amu-property-map']/@href")[0]
        self.assertIn("Calle+123%2C+Maptown", card_link)
        header_link = page.xpath("//a[@class='amu-results-action']/@href")[0]
        self.assertIn("q=Maptown", header_link)

    def test_search_shows_cheapest_matching_price_and_sorts(self):
        self.product.taxes_id = False
        self.property.write({"city": "Quotetown"})
        hotel = self.env["pms.property"].create(
            {
                "name": "Quote Hotel",
                "owner_id": self.partner_owner.id,
                "website_id": self.website.id,
                "is_published": True,
                "city": "Quotetown",
                "property_type": "hotel",
            }
        )
        for name, capacity, price in (
            ("Single", 1, 40),
            ("Double", 2, 70),
            ("Suite", 4, 310),
        ):
            accommodation_type = self.env["pms.accommodation.type"].create(
                {
                    "name": name,
                    "property_id": hotel.id,
                    "capacity": capacity,
                    "price": price,
                    "has_custom_price": True,
                }
            )
            self.env["pms.room"].create(
                {
                    "name": name,
                    "property_id": hotel.id,
                    "type_id": self.env.ref("pms_base.pms_room_type_bed").id,
                    "accommodation_type_id": accommodation_type.id,
                }
            )
        self.authenticate(None, None)

        # Two people do not fit in the cheapest room.
        cards = self._search_cards(search="Quotetown", adults=2)
        self.assertEqual(
            [name for name, _price in cards], ["Quote Hotel", "Website Sale Property"]
        )
        self.assertIn("Desde", cards[0][1])
        self.assertIn("70", cards[0][1])
        self.assertNotIn("40", cards[0][1])
        self.assertNotIn("Desde", cards[1][1])
        self.assertIn("120", cards[1][1])

        cards = self._search_cards(search="Quotetown", adults=2, sort="price_desc")
        self.assertEqual(cards[0][0], "Website Sale Property")

        # Only the suite hosts four people: a single price, for the whole stay.
        cards = dict(
            self._search_cards(
                search="Quotetown",
                adults=2,
                children=2,
                date_start=self.dates_free[0],
                date_end=self.dates_free[1],
            )
        )
        self.assertIn("5 noches · 4 personas", cards["Quote Hotel"])
        self.assertNotIn("Desde", cards["Quote Hotel"])
        self.assertRegex(cards["Quote Hotel"], r"1.?550")
        self.assertIn("600", cards["Website Sale Property"])

    def test_check_availability_missing_dates(self):
        self.authenticate(None, None)
        response = self._jsonrpc(
            f"/property/{self.property.id}/check_availability",
            {"date_start": "", "date_end": ""},
        )
        result = response.json()["result"]
        self.assertFalse(result["available"])
        self.assertEqual(result["error"], "Missing dates")

    def test_check_availability_invalid_dates(self):
        self.authenticate(None, None)
        response = self._jsonrpc(
            f"/property/{self.property.id}/check_availability",
            {"date_start": "invalid", "date_end": "2025-01-01"},
        )
        result = response.json()["result"]
        self.assertFalse(result["available"])
        self.assertEqual(result["error"], "Invalid dates")

    def test_add_to_cart_invalid_dates(self):
        self.authenticate("admin", "admin")
        response = self._jsonrpc(
            f"/property/{self.property.id}/add_to_cart",
            {
                "date_start": "bad-date",
                "date_end": self.dates_cart[1],
                "reservation_type_id": self.reservation_type.id,
                "guests": [{"name": "Guest"}],
            },
        )
        result = response.json()["result"]
        self.assertEqual(result["error"], "Invalid dates")

    def test_add_to_cart_invalid_reservation_type(self):
        self.authenticate("admin", "admin")
        response = self._jsonrpc(
            f"/property/{self.property.id}/add_to_cart",
            {
                "date_start": self.dates_cart[0],
                "date_end": self.dates_cart[1],
                "reservation_type_id": 0,
                "guests": [{"name": "Guest"}],
            },
        )
        result = response.json()["result"]
        self.assertEqual(result["error"], "Invalid reservation type")

    def test_add_to_cart_no_guests(self):
        self.authenticate("admin", "admin")
        response = self._jsonrpc(
            f"/property/{self.property.id}/add_to_cart",
            {
                "date_start": self.dates_cart[0],
                "date_end": self.dates_cart[1],
                "reservation_type_id": self.reservation_type.id,
                "guests": [{"name": "   "}],
            },
        )
        result = response.json()["result"]
        self.assertEqual(result["error"], "At least one guest is required")

    def test_add_to_cart_property_not_found(self):
        self.authenticate("admin", "admin")
        response = self._jsonrpc(
            "/property/999999/add_to_cart",
            {
                "date_start": self.dates_cart[0],
                "date_end": self.dates_cart[1],
                "reservation_type_id": self.reservation_type.id,
                "guests": [{"name": "Guest"}],
            },
        )
        result = response.json()["result"]
        self.assertEqual(result["error"], "Property not found")
        self.assertEqual(result["redirect"], "/property")

    def test_house_detail_uses_property_reservation_only(self):
        self.authenticate("admin", "admin")
        slug = self.env["ir.http"]._slug(self.property)
        response = self.url_open(f"/property/{slug}")
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Reserva de la propiedad", response.content)
        self.assertNotIn(b"Global Rate", response.content)

    def test_hotel_uses_general_rates_for_types_without_a_specific_rate(self):
        self.property.property_type = "hotel"
        accommodation_type = self.env["pms.accommodation.type"].create(
            {
                "name": "Double Room",
                "property_id": self.property.id,
                "capacity": 2,
            }
        )
        self.env["pms.room"].create(
            {
                "name": "Double Room 1",
                "property_id": self.property.id,
                "type_id": self.env.ref("pms_base.pms_room_type_bed").id,
                "accommodation_type_id": accommodation_type.id,
            }
        )
        self.authenticate("admin", "admin")
        slug = self.env["ir.http"]._slug(self.property)
        response = self.url_open(f"/property/{slug}")

        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Double Room", response.content)
        self.assertIn(b"120", response.content)
        self.assertIn(b"Aplica tarifa general", response.content)
        self.assertIn(b'data-booking-flow="hotel"', response.content)
        self.assertIn(b"data-hotel-type-row", response.content)
        self.assertIn(b"data-hotel-room-quantity", response.content)
