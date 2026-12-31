from odoo.tests import HttpCase, tagged

# PNG de 1x1
PIXEL = (
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAA"
    "AABJRU5ErkJggg=="
)


@tagged("post_install", "-at_install")
class TestProviderPortal(HttpCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        env = cls.env
        group = env.ref("pms_website_portal.group_provider")
        portal = env.ref("base.group_portal")
        cls.rtype = env["pms.room.type"].create({"name": "Doble"})
        cls.mutual = {}
        for key in ("a", "b"):
            partner = env["res.partner"].create({"name": f"Mutual {key.upper()}"})
            user = env["res.users"].with_context(no_reset_password=True).create({
                "name": f"Operador {key.upper()}", "login": f"op_{key}", "password": f"op_{key}",
                "partner_id": partner.id, "group_ids": [(6, 0, [portal.id, group.id])],
            })
            prop = env["pms.property"].create({
                "name": f"Hotel {key.upper()}", "owner_id": partner.id,
                "company_id": env.company.id, "tz": "UTC", "max_nights": 30,
            })
            room = env["pms.room"].create({"name": f"Hab {key.upper()}1", "property_id": prop.id, "type_id": cls.rtype.id})
            res = env["pms.reservation"].create({
                "property_id": prop.id,
                "partner_id": env["res.partner"].create({"name": f"Cliente {key}"}).id,
                "start": "2030-01-10 12:00:00", "stop": "2030-01-12 10:00:00",
            })
            cls.mutual[key] = {"user": user, "partner": partner, "prop": prop, "room": room, "res": res}
        # portal común (no proveedor)
        cls.client_user = env["res.users"].with_context(no_reset_password=True).create({
            "name": "Cliente", "login": "cli", "password": "cli",
            "group_ids": [(6, 0, [portal.id])],
        })

    def _get(self, path, login="op_a"):
        self.authenticate(login, login)
        return self.url_open(path)

    def _post(self, path, data, login="op_a"):
        self.authenticate(login, login)
        data = dict(data, csrf_token=self.csrf_token())
        return self.url_open(path, data=data, allow_redirects=False)

    def _start_wizard(self, name, property_type, login="op_a"):
        response = self._post(
            "/my/properties/wizard/start",
            {"name": name, "property_type": property_type},
            login=login,
        )
        self.assertEqual(response.status_code, 303)
        property_id = int(
            response.headers["Location"]
            .split("/my/properties/")[1]
            .split("/")[0]
        )
        return self.env["pms.property"].browse(property_id)

    def test_wizard_draft_can_be_resumed_and_is_private(self):
        own_draft = self._start_wizard("Borrador A", "house")
        self.assertEqual(
            self._get(f"/my/properties/{own_draft.id}/wizard/address").status_code,
            200,
        )
        foreign_draft = self._start_wizard("Borrador B", "hotel", login="op_b")
        self.assertEqual(
            self._get(f"/my/properties/{foreign_draft.id}/wizard/address").status_code,
            404,
        )

    def test_wizard_property_photos_step_is_optional(self):
        prop = self._start_wizard("Propiedad con fotos", "house")
        self._post(
            f"/my/properties/{prop.id}/wizard/address/save",
            {"street": "Calle 1", "city": "Salta"},
        )
        response = self._get(f"/my/properties/{prop.id}/wizard/photos")
        self.assertEqual(response.status_code, 200)
        self.assertIn('name="images"', response.text)
        self.assertIn('enctype="multipart/form-data"', response.text)

        response = self._post(f"/my/properties/{prop.id}/wizard/photos/save", {})
        self.assertEqual(response.status_code, 303)
        prop.invalidate_recordset()
        self.assertEqual(prop.setup_step, "amenities")

    def test_dashboard_replaces_portal_for_provider(self):
        r = self._get("/my")
        self.assertEqual(r.status_code, 200)
        self.assertIn("ts-app", r.text)
        self.assertIn('href="/my/offers/new"', r.text)
        self.assertNotIn("amu-footer", r.text)
        self.assertNotIn("amu-whatsapp", r.text)
        self.assertIn("Hotel A", r.text + self._get("/my/properties").text)

    def test_panel_pages_show_their_action_buttons(self):
        for path, href in (
            ("/my", "/my/offers/new"),
            ("/my/offers", "/my/offers/new"),
            ("/my/properties", "/my/properties/new"),
            ("/my/accommodation-types", "/my/accommodation-types/new"),
            ("/my/rooms", "/my/rooms/new"),
        ):
            with self.subTest(path=path):
                self.assertEqual(self._get(path).text.count(f'href="{href}"'), 1)
        self.assertIn("Guardar y salir", self._get("/my/offers/new").text)
        prop = self.mutual["a"]["prop"]
        self.assertIn(
            f'href="/my/offers/new?property_id={prop.id}"',
            self._get(f"/my/offers?property_id={prop.id}").text,
        )

    def test_non_provider_goes_to_profile(self):
        r = self._get("/my", login="cli")
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.url.endswith("/my/profile"))
        self.assertIn("amu-profile", r.text)
        self.assertNotIn("ts-app", r.text)
        self.assertNotIn("Panel mutual", r.text)

    def test_provider_user_menu_links_to_panel(self):
        r = self._get("/my/profile")
        self.assertEqual(r.status_code, 200)
        self.assertIn("amu-profile", r.text)
        self.assertIn("Panel mutual", r.text)

    def test_isolation_between_mutuals(self):
        a, b = self.mutual["a"], self.mutual["b"]
        listing = self._get("/my/properties").text
        self.assertIn("Hotel A", listing)
        self.assertNotIn("Hotel B", listing)
        self.assertEqual(self._get(f"/my/properties/{b['prop'].id}").status_code, 404)
        self.assertEqual(self._get(f"/my/rooms/{b['room'].id}").status_code, 404)
        self.assertEqual(self._get(f"/my/reservations/{b['res'].id}").status_code, 404)
        self.assertEqual(self._get(f"/my/reservations/{a['res'].id}").status_code, 200)
        self.assertNotIn("Cliente b", self._get("/my/reservations").text)

    def test_create_property_forces_owner(self):
        prop = self._start_wizard("Cabaña Nueva", "house")
        self.assertEqual(prop.setup_state, "draft")
        self.assertFalse(prop.is_published)
        self._post(
            f"/my/properties/{prop.id}/wizard/address/save",
            {"street": "Calle 1", "city": "Salta"},
        )
        self._post(f"/my/properties/{prop.id}/wizard/photos/save", {})
        self._post(
            f"/my/properties/{prop.id}/wizard/amenities/save",
            {
                "area": "55,5",
                "no_of_guests": "4",
                "min_nights": "1",
                "max_nights": "30",
            },
        )
        self._post(
            f"/my/properties/{prop.id}/wizard/inventory/save",
            {"bedroom_count": "2", "bathroom_count": "1"},
        )
        self._post(
            f"/my/properties/{prop.id}/wizard/rate/save",
            {"reservation_name": "Tarifa estándar", "price": "120"},
        )
        self._post(f"/my/properties/{prop.id}/wizard/complete", {})
        prop.invalidate_recordset()
        self.assertEqual(prop.owner_id, self.mutual["a"]["partner"])
        self.assertEqual(prop.area, 55.5)
        self.assertEqual(prop.max_nights, 30)
        self.assertEqual(prop.property_type, "house")
        self.assertEqual(prop.setup_state, "ready")
        self.assertFalse(prop.accommodation_type_ids)
        self.assertFalse(prop.reservation_ids.accommodation_type_id)

    def test_property_address_country_and_state_are_editable(self):
        state = self.env["res.country.state"].search([], limit=1)
        self.assertTrue(state)
        country = state.country_id

        prop = self.mutual["a"]["prop"]
        response = self._get(f"/my/properties/{prop.id}")
        self.assertEqual(response.status_code, 200)
        self.assertIn('name="country_id"', response.text)
        self.assertIn('name="state_id"', response.text)

        response = self._post(
            "/my/properties/save",
            {
                "property_id": prop.id,
                "name": prop.name,
                "street": "Calle 2",
                "city": "Salta",
                "zip": "4400",
                "country_id": str(country.id),
                "state_id": str(state.id),
                "area": "80",
                "no_of_guests": "4",
                "min_nights": "1",
                "max_nights": "30",
            },
        )
        self.assertEqual(response.status_code, 303)
        prop.invalidate_recordset()
        self.assertEqual(prop.country_id, country)
        self.assertEqual(prop.state_id, state)

        draft = self._start_wizard("Propiedad con ubicación", "house")
        response = self._get(f"/my/properties/{draft.id}/wizard/address")
        self.assertEqual(response.status_code, 200)
        self.assertIn('name="country_id"', response.text)
        self.assertIn('name="state_id"', response.text)
        response = self._post(
            f"/my/properties/{draft.id}/wizard/address/save",
            {
                "street": "Calle 3",
                "city": "Salta",
                "country_id": str(country.id),
                "state_id": str(state.id),
            },
        )
        self.assertEqual(response.status_code, 303)
        draft.invalidate_recordset()
        self.assertEqual(draft.country_id, country)
        self.assertEqual(draft.state_id, state)

    def test_hotel_wizard_creates_type_then_rooms_and_rate(self):
        prop = self._start_wizard("Hotel Nuevo", "hotel")
        self._post(
            f"/my/properties/{prop.id}/wizard/address/save",
            {"street": "Calle 2", "city": "Salta"},
        )
        self._post(f"/my/properties/{prop.id}/wizard/photos/save", {})
        self._post(
            f"/my/properties/{prop.id}/wizard/amenities/save",
            {
                "area": "120",
                "no_of_guests": "30",
                "min_nights": "1",
                "max_nights": "30",
            },
        )
        inventory_page = self._get(
            f"/my/properties/{prop.id}/wizard/inventory"
        )
        self.assertEqual(inventory_page.status_code, 200)
        self.assertIn("Agregar tipo de habitación", inventory_page.text)
        type_form = self._get(
            f"/my/accommodation-types/new?property_id={prop.id}&return_wizard=1"
        )
        self.assertIn('name="quantity"', type_form.text)
        self.assertIn('name="return_wizard" value="1"', type_form.text)
        invalid_response = self._post(
            "/my/accommodation-types/save",
            {
                "property_id": prop.id,
                "return_wizard": "1",
                "name": "Sin habitaciones",
                "capacity": "2",
                "bedroom_count": "1",
                "bathroom_count": "1",
                "area": "25",
                "quantity": "0",
            },
        )
        self.assertIn(
            "return_wizard=1&msg=error",
            invalid_response.headers["Location"],
        )
        self.assertFalse(prop.accommodation_type_ids)
        type_response = self._post(
            "/my/accommodation-types/save",
            {
                "property_id": prop.id,
                "return_wizard": "1",
                "name": "Doble",
                "capacity": "2",
                "bedroom_count": "1",
                "bathroom_count": "1",
                "area": "25",
                "quantity": "2",
            },
        )
        self.assertIn(
            f"/my/properties/{prop.id}/wizard/inventory",
            type_response.headers["Location"],
        )
        prop.invalidate_recordset()
        accommodation_type = prop.accommodation_type_ids.filtered(
            lambda item: item.name == "Doble"
        )
        self.assertEqual(accommodation_type.name, "Doble")
        self.assertEqual(
            accommodation_type.room_ids.filtered("active").mapped("name"),
            ["Doble 1", "Doble 2"],
        )
        inventory_page = self._get(
            f"/my/properties/{prop.id}/wizard/inventory"
        )
        self.assertIn("Doble", inventory_page.text)
        self.assertIn("Doble 1", self._get("/my/rooms?property_id=%s" % prop.id).text)
        second_type_response = self._post(
            "/my/accommodation-types/save",
            {
                "property_id": prop.id,
                "return_wizard": "1",
                "name": "Suite",
                "capacity": "3",
                "bedroom_count": "1",
                "bathroom_count": "1",
                "area": "35",
                "quantity": "1",
            },
        )
        self.assertIn(
            f"/my/properties/{prop.id}/wizard/inventory",
            second_type_response.headers["Location"],
        )
        prop.invalidate_recordset()
        self.assertEqual(
            len(prop.accommodation_type_ids.filtered("active")),
            2,
        )
        self.assertEqual(
            len(prop.room_ids.filtered("active")),
            3,
        )
        self._post(
            f"/my/properties/{prop.id}/wizard/inventory/save",
            {"inventory_action": "continue"},
        )
        self._post(
            f"/my/properties/{prop.id}/wizard/rate/save",
            {"reservation_name": "Tarifa doble", "price": "150"},
        )
        self._post(f"/my/properties/{prop.id}/wizard/complete", {})
        prop.invalidate_recordset()
        self.assertEqual(prop.setup_state, "ready")
        self.assertEqual(prop.property_type, "hotel")
        self.assertEqual(len(accommodation_type.room_ids.filtered("active")), 2)
        self.assertEqual(accommodation_type.room_ids.mapped("capacity"), [2, 2])
        self.assertEqual(accommodation_type.room_ids.mapped("area"), [25, 25])
        self.assertEqual(accommodation_type.price, 150)
        self.assertTrue(accommodation_type.has_custom_price)
        self.assertEqual(
            prop.reservation_ids.filtered(
                lambda offer: offer.accommodation_type_id == accommodation_type
            ).price,
            150,
        )
        type_listing = self._get(
            f"/my/accommodation-types?property_id={prop.id}"
        )
        self.assertIn("150", type_listing.text)

    def test_accommodation_type_creation_has_optional_rate_and_inherits_to_rooms(self):
        prop = self._start_wizard("Hotel Tipo", "hotel")
        amenity = self.env["pms.amenity"].create({"name": "Baño privado"})
        response = self._post(
            "/my/accommodation-types/save",
            {
                "property_id": prop.id,
                "name": "Suite",
                "capacity": "3",
                "bedroom_count": "2",
                "bathroom_count": "1",
                "area": "40",
                "quantity": "1",
                "amenity_ids": [str(amenity.id)],
            },
        )
        self.assertEqual(response.status_code, 303)
        accommodation_type = self.env["pms.accommodation.type"].search(
            [("property_id", "=", prop.id)]
        )
        self.assertFalse(accommodation_type.has_custom_price)
        self.assertFalse(
            prop.reservation_ids.filtered(
                lambda offer: offer.accommodation_type_id == accommodation_type
            )
        )
        room = self.env["pms.room"].search([("name", "=", "Suite 1")])
        self.assertEqual(room.accommodation_type_id, accommodation_type)
        self.assertEqual(room.capacity, 3)
        self.assertEqual(room.area, 40)
        self.assertIn(amenity, room.amenity_ids)

    def test_accommodation_type_custom_price_is_saved_and_listed(self):
        prop = self._start_wizard("Hotel con tarifa", "hotel")
        self._post(
            "/my/accommodation-types/save",
            {
                "property_id": prop.id,
                "name": "Suite con tarifa",
                "capacity": "2",
                "bedroom_count": "1",
                "bathroom_count": "1",
                "area": "30",
                "quantity": "1",
                "price": "85",
            },
        )
        accommodation_type = self.env["pms.accommodation.type"].search(
            [("property_id", "=", prop.id)]
        )
        self.assertEqual(accommodation_type.price, 85)
        self.assertTrue(accommodation_type.has_custom_price)
        listing = self._get(f"/my/accommodation-types?property_id={prop.id}")
        self.assertIn("85", listing.text)

    def test_cannot_edit_or_room_into_foreign_property(self):
        b = self.mutual["b"]
        r = self._post("/my/properties/save", {"property_id": b["prop"].id, "name": "Hackeado"})
        self.assertEqual(r.status_code, 404)
        self.assertEqual(b["prop"].name, "Hotel B")
        r = self._post("/my/rooms/save", {"name": "Intrusa", "property_id": b["prop"].id})
        self.assertEqual(r.headers["Location"].split("?")[0].rsplit("/", 1)[-1], "rooms")
        self.assertFalse(self.env["pms.room"].search([("name", "=", "Intrusa")]))

    def test_room_create(self):
        a = self.mutual["a"]
        r = self._post("/my/rooms/save", {"name": "Suite", "property_id": a["prop"].id, "capacity": "4"})
        self.assertEqual(r.status_code, 303)
        room = self.env["pms.room"].search([("name", "=", "Suite")])
        self.assertEqual((room.property_id, room.capacity), (a["prop"], 4))
        self.assertEqual(room.type_id, self.env.ref("pms_base.pms_room_type_bed"))

    def test_room_form_hides_space_type_and_edit_keeps_it(self):
        a = self.mutual["a"]
        room = self.env["pms.room"].search([("property_id", "=", a["prop"].id)], limit=1)
        space_type = self.env["pms.room.type"].create({"name": "Espacio especial"})
        room.type_id = space_type
        for path in ("/my/rooms/new", f"/my/rooms/{room.id}"):
            response = self._get(path)
            self.assertEqual(response.status_code, 200)
            self.assertNotIn('name="type_id"', response.text)
        self._post(
            "/my/rooms/save",
            {
                "room_id": room.id,
                "name": "Renombrada",
                "property_id": a["prop"].id,
                "capacity": "3",
            },
        )
        self.env.invalidate_all()
        self.assertEqual((room.name, room.type_id), ("Renombrada", space_type))

    def test_room_and_accommodation_type_create_links_preserve_property_filter(self):
        prop = self.mutual["a"]["prop"]

        rooms = self._get(f"/my/rooms?property_id={prop.id}")
        self.assertEqual(rooms.status_code, 200)
        self.assertIn(
            f'href="/my/rooms/new?property_id={prop.id}"',
            rooms.text,
        )

        room_form = self._get(f"/my/rooms/new?property_id={prop.id}")
        self.assertEqual(room_form.status_code, 200)
        self.assertIn(f'value="{prop.id}"', room_form.text)
        self.assertIn("selected", room_form.text)

        room_form_unfiltered = self._get("/my/rooms/new")
        self.assertEqual(room_form_unfiltered.status_code, 200)
        self.assertIn("Selecciona una propiedad", room_form_unfiltered.text)

        accommodation_types = self._get(
            f"/my/accommodation-types?property_id={prop.id}"
        )
        self.assertEqual(accommodation_types.status_code, 200)
        self.assertIn(
            f'href="/my/accommodation-types/new?property_id={prop.id}"',
            accommodation_types.text,
        )

        accommodation_type_form = self._get(
            f"/my/accommodation-types/new?property_id={prop.id}"
        )
        self.assertEqual(accommodation_type_form.status_code, 200)
        self.assertIn(f'value="{prop.id}"', accommodation_type_form.text)
        self.assertIn("selected", accommodation_type_form.text)

    def test_reservation_actions(self):
        a, b = self.mutual["a"], self.mutual["b"]
        r = self._post(f"/my/reservations/{a['res'].id}/book", {})
        self.assertEqual(r.status_code, 303)
        self.assertEqual(a["res"].stage_id, self.env.ref("pms_sale.pms_stage_booked"))
        self.assertEqual(self._post(f"/my/reservations/{b['res'].id}/cancel", {}).status_code, 404)
        self.assertEqual(self._post(f"/my/reservations/{a['res'].id}/borrar", {}).status_code, 404)
        self.assertNotEqual(b["res"].stage_id, self.env.ref("pms_sale.pms_stage_cancelled"))

    def test_provider_can_create_and_manage_reservation_offers(self):
        a = self.mutual["a"]
        response = self._post(
            "/my/offers/save",
            {
                "name": "Oferta casa",
                "property_id": a["prop"].id,
                "target_type": "property",
                "date_start": "2030-01-01",
                "date_end": "2030-01-31",
                "audience": "affiliates",
                "discount_type": "percentage",
                "discount_value": "15",
                "requirement_type": "days",
                "requirement_value": "3",
            },
        )
        self.assertEqual(response.status_code, 303)
        house_offer = self.env["pms.reservation.offer"].search(
            [("name", "=", "Oferta casa")]
        )
        self.assertEqual(house_offer.property_id, a["prop"])
        self.assertEqual(self._get("/my/offers").status_code, 200)
        house_form = self._get(f"/my/offers/new?property_id={a['prop'].id}")
        self.assertEqual(house_form.status_code, 200)

        hotel = self.env["pms.property"].create(
            {
                "name": "Hotel de mutual A",
                "owner_id": a["partner"].id,
                "property_type": "hotel",
                "company_id": self.env.company.id,
                "tz": "UTC",
            }
        )
        accommodation_type = self.env["pms.accommodation.type"].create(
            {"name": "Doble estándar", "property_id": hotel.id}
        )
        hotel_form = self._get(f"/my/offers/new?property_id={hotel.id}")
        self.assertEqual(hotel_form.status_code, 200)
        self.assertIn("Doble estándar", hotel_form.text)
        response = self._post(
            "/my/offers/save",
            {
                "name": "Oferta habitación",
                "property_id": hotel.id,
                "target_type": "accommodation_type",
                "accommodation_type_id": accommodation_type.id,
                "date_start": "2030-02-01",
                "date_end": "2030-02-28",
                "audience": "all",
                "discount_type": "free_days",
                "discount_value": "1",
                "requirement_type": "minimum_amount",
                "requirement_value": "100",
            },
        )
        self.assertEqual(response.status_code, 303)
        hotel_offer = self.env["pms.reservation.offer"].search(
            [("name", "=", "Oferta habitación")]
        )
        self.assertEqual(hotel_offer.accommodation_type_id, accommodation_type)
        self.assertEqual(self._get(f"/my/offers/{hotel_offer.id}").status_code, 200)

        response = self._post(
            f"/my/offers/{house_offer.id}/delete",
            {},
        )
        self.assertEqual(response.status_code, 303)
        self.assertFalse(house_offer.exists())

    def test_provider_can_create_offer_through_wizard(self):
        prop = self.mutual["a"]["prop"]
        response = self._get(f"/my/offers/new?property_id={prop.id}")
        self.assertEqual(response.status_code, 200)
        self.assertIn("Precio afectado", response.text)

        response = self._post(
            "/my/offers/wizard/discount",
            {
                "name": "Oferta guiada",
                "property_id": prop.id,
                "target_type": "property",
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn("Configura el descuento y su vigencia", response.text)

        response = self._post(
            "/my/offers/wizard/requirements",
            {
                "name": "Oferta guiada",
                "property_id": prop.id,
                "target_type": "property",
                "date_start": "2030-01-01",
                "date_end": "2030-01-31",
                "audience": "all",
                "discount_type": "percentage",
                "discount_value": "10",
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn("¿Qué requisito debe cumplir la reserva?", response.text)

        response = self._post(
            "/my/offers/save",
            {
                "wizard": "1",
                "name": "Oferta guiada",
                "property_id": prop.id,
                "target_type": "property",
                "date_start": "2030-01-01",
                "date_end": "2030-01-31",
                "audience": "all",
                "discount_type": "percentage",
                "discount_value": "10",
                "requirement_type": "days",
                "requirement_value": "2",
            },
        )
        self.assertEqual(response.status_code, 303)
        self.assertTrue(
            self.env["pms.reservation.offer"].search(
                [("name", "=", "Oferta guiada"), ("property_id", "=", prop.id)]
            )
        )

    def test_provider_cannot_create_offer_for_another_mutual(self):
        foreign_offer = self.env["pms.reservation.offer"].create(
            {
                "name": "Oferta privada",
                "property_id": self.mutual["b"]["prop"].id,
                "target_type": "property",
                "date_start": "2030-01-01",
                "date_end": "2030-01-31",
                "audience": "all",
                "discount_type": "percentage",
                "discount_value": 10,
                "requirement_type": "days",
                "requirement_value": 2,
            }
        )
        before = self.env["pms.reservation.offer"].search_count([])
        self.assertEqual(self._get(f"/my/offers/{foreign_offer.id}").status_code, 404)
        response = self._post(
            "/my/offers/save",
            {
                "name": "Oferta ajena",
                "property_id": self.mutual["b"]["prop"].id,
                "target_type": "property",
                "date_start": "2030-01-01",
                "date_end": "2030-01-31",
                "audience": "all",
                "discount_type": "percentage",
                "discount_value": "10",
                "requirement_type": "days",
                "requirement_value": "2",
            },
        )
        self.assertEqual(response.status_code, 303)
        self.assertEqual(self.env["pms.reservation.offer"].search_count([]), before)

    def test_non_provider_cannot_open_offer_panel(self):
        self.assertEqual(self._get("/my/offers", login="cli").status_code, 404)

    def test_affiliate_client_by_email(self):
        client = self.client_user.partner_id
        client.email = "Cliente@Example.com"
        mutual = self.mutual["a"]["partner"]
        self.mutual["b"]["partner"].email = "op_b@example.com"
        # La página no muestra clientes ajenos.
        self.assertNotIn("Cliente@Example.com", self._get("/my/affiliates").text)

        for email, message in (
            ("no-es-un-email", "email válido"),
            ("nadie@example.com", "No encontramos"),
            ("%@example.com", "No encontramos"),
            # Las otras mutuales no son afiliables.
            ("op_b@example.com", "No encontramos"),
        ):
            response = self._post("/my/affiliates/add", {"email": email})
            self.assertEqual(response.status_code, 200)
            self.assertIn(message, response.text)
        self.assertFalse(self.mutual["b"]["partner"].mutual_id)

        response = self._post("/my/affiliates/add", {"email": " cliente@example.com "})
        self.assertEqual(response.status_code, 303)
        self.assertEqual(client.mutual_id, mutual)
        self.assertEqual(client.commercial_partner_id, client)
        remove_url = f"/my/affiliates/{client.id}/remove"
        self.assertIn(remove_url, self._get("/my/affiliates").text)
        response = self._post("/my/affiliates/add", {"email": "cliente@example.com"})
        self.assertIn("ya está en tu lista", response.text)

        # Otra mutual no lo ve, no se lo puede llevar ni lo puede quitar.
        self.assertNotIn(remove_url, self._get("/my/affiliates", login="op_b").text)
        response = self._post(
            "/my/affiliates/add", {"email": "cliente@example.com"}, login="op_b"
        )
        self.assertIn("No encontramos", response.text)
        self.assertEqual(self._post(remove_url, {}, login="op_b").status_code, 404)
        self.assertEqual(client.mutual_id, mutual)

        self._post(remove_url, {})
        self.assertFalse(client.mutual_id)

    def test_affiliate_client_by_login(self):
        self.client_user.login = "cliente@example.com"
        self.client_user.partner_id.email = "otro@example.com"
        self._post("/my/affiliates/add", {"email": "cliente@example.com"})
        self.assertEqual(
            self.client_user.partner_id.mutual_id, self.mutual["a"]["partner"]
        )

    def test_client_cannot_manage_affiliates(self):
        self.client_user.partner_id.email = "cliente@example.com"
        self.assertEqual(self._get("/my/affiliates", login="cli").status_code, 404)
        response = self._post(
            "/my/affiliates/add", {"email": "cliente@example.com"}, login="cli"
        )
        self.assertEqual(response.status_code, 404)
        self.assertFalse(self.client_user.partner_id.mutual_id)

    def test_rejected_property_shows_reason_and_can_be_resubmitted(self):
        prop = self.mutual["a"]["prop"]
        self.assertIn("En revisión", self._get("/my/properties").text)
        prop._reject("Faltan fotos del baño")

        listing = self._get("/my/properties").text
        self.assertIn("Rechazada", listing)
        self.assertIn("Faltan fotos del baño", listing)
        self.assertIn("Faltan fotos del baño", self._get(f"/my/properties/{prop.id}").text)

        # Otra mutual no puede reenviarla.
        url = f"/my/properties/{prop.id}/resubmit"
        self.assertEqual(self._post(url, {}, login="op_b").status_code, 404)
        self.assertEqual(prop.approval_state, "rejected")

        self.assertEqual(self._post(url, {}).status_code, 303)
        prop.invalidate_recordset()
        self.assertEqual(prop.approval_state, "pending")
        self.assertEqual(self._post(url, {}).status_code, 404)

    def test_accommodation_type_can_be_edited(self):
        prop = self.mutual["a"]["prop"]
        prop.property_type = "hotel"
        Type = self.env["pms.accommodation.type"]
        wifi = self.env["pms.amenity"].create({"name": "Wifi"})
        Type.create({"name": "Doble", "property_id": prop.id, "capacity": 2})
        suite = Type.create({"name": "Suite", "property_id": prop.id, "capacity": 2})
        room = self.env["pms.room"].create(
            {
                "name": "Suite 1",
                "property_id": prop.id,
                "type_id": self.rtype.id,
                "accommodation_type_id": suite.id,
                "capacity": 2,
            }
        )
        url = f"/my/accommodation-types/{suite.id}"
        values = {
            "accommodation_type_id": suite.id,
            "name": "Suite familiar",
            "capacity": "4",
            "bedroom_count": "2",
            "bathroom_count": "1",
            "area": "45",
            "amenity_ids": [str(wifi.id)],
            "reservation_name": "Tarifa alta",
            "price": "90",
        }

        self.assertIn(url, self._get("/my/accommodation-types").text)
        self.assertIn('value="Suite"', self._get(url).text)
        response = self._post("/my/accommodation-types/save", values)
        self.assertIn("msg=saved", response.headers["Location"])
        self.env.invalidate_all()
        self.assertEqual((suite.name, suite.capacity), ("Suite familiar", 4))
        self.assertEqual((room.name, room.capacity, room.area), ("Suite 1", 4, 45))
        self.assertEqual(room.amenity_ids, wifi)
        self.assertEqual(suite.room_ids, room)
        rate = prop.reservation_ids.filtered(
            lambda item: item.accommodation_type_id == suite
        )
        self.assertEqual((rate.name, rate.price), ("Tarifa alta", 90))

        # Cambiar el precio actualiza la misma tarifa; vaciarlo la quita.
        self._post("/my/accommodation-types/save", dict(values, price="100"))
        self.env.invalidate_all()
        self.assertEqual(rate.price, 100)
        self._post("/my/accommodation-types/save", dict(values, price=""))
        self.env.invalidate_all()
        self.assertFalse(rate.exists())
        self.assertFalse(suite.has_custom_price)

        # Nombre repetido en la misma propiedad.
        response = self._post(
            "/my/accommodation-types/save", dict(values, name="Doble")
        )
        self.assertIn("msg=error", response.headers["Location"])

        # Otra mutual no puede verlo ni modificarlo.
        self.assertEqual(self._get(url, login="op_b").status_code, 404)
        response = self._post(
            "/my/accommodation-types/save", dict(values, name="X"), login="op_b"
        )
        self.assertEqual(response.status_code, 404)
        self.env.invalidate_all()
        self.assertEqual(suite.name, "Suite familiar")

    def test_saving_a_property_shows_confirmation_instead_of_form(self):
        prop = self.mutual["a"]["prop"]
        done = f"/my/properties/{prop.id}/done"
        values = {"property_id": prop.id, "name": "Hotel A", "max_nights": "30"}
        form_marker = 'action="/my/properties/save"'
        resubmit = f"/my/properties/{prop.id}/resubmit"

        response = self._post("/my/properties/save", values)
        self.assertTrue(response.headers["Location"].endswith(f"{done}?result=saved"))
        page = self._get(f"{done}?result=saved").text
        self.assertIn("Guardado con éxito", page)
        self.assertIn("Volver al inicio", page)
        self.assertNotIn(form_marker, page)
        self.assertNotIn(resubmit, page)

        # Rechazada: ofrece reenviarla, y después de reenviarla ya no.
        prop._reject("Faltan fotos")
        self._post("/my/properties/save", values)
        self.assertIn(resubmit, self._get(f"{done}?result=saved").text)
        response = self._post(resubmit, {})
        self.assertTrue(
            response.headers["Location"].endswith(f"{done}?result=resubmitted")
        )
        page = self._get(f"{done}?result=resubmitted").text
        self.assertIn("Propiedad enviada para aprobación", page)
        self.assertNotIn(resubmit, page)

        self.assertEqual(self._get(done, login="op_b").status_code, 404)

    def test_ownership_is_checked_even_with_broader_access(self):
        """Otro grupo que dé acceso a todo no habilita a editar lo ajeno."""
        a, b = self.mutual["a"], self.mutual["b"]
        a["user"].group_ids += self.env.ref("pms_base.group_pms_manager")
        prop, room, res = b["prop"], b["room"], b["res"]
        image = self.env["pms.property.image"].create(
            {"name": "Foto B", "property_id": prop.id, "image_1920": PIXEL}
        )
        stage = res.stage_id

        for path in (
            f"/my/properties/{prop.id}",
            f"/my/rooms/{room.id}",
            f"/my/reservations/{res.id}",
        ):
            self.assertEqual(self._get(path).status_code, 404, path)
        for path, data in (
            ("/my/properties/save", {"property_id": prop.id, "name": "Hackeado"}),
            (f"/my/properties/{prop.id}/images/{image.id}/delete", {}),
            (f"/my/reservations/{res.id}/cancel", {}),
        ):
            self.assertEqual(self._post(path, data).status_code, 404, path)
        self._post(
            "/my/rooms/save",
            {
                "room_id": room.id,
                "name": "Hackeada",
                "property_id": a["prop"].id,
            },
        )
        self.env.invalidate_all()
        self.assertEqual(prop.name, "Hotel B")
        self.assertEqual(room.name, "Hab B1")
        self.assertEqual(res.stage_id, stage)
        self.assertTrue(image.exists())

        # Lo propio se sigue pudiendo editar.
        self.assertEqual(self._get(f"/my/properties/{a['prop'].id}").status_code, 200)
