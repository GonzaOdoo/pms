# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""Booking flow: property page -> guest details -> payment -> voucher."""

import re
from datetime import datetime
from urllib.parse import quote, urlencode

from babel.dates import format_date
from werkzeug.exceptions import NotFound

from odoo import fields, http
from odoo.exceptions import UserError
from odoo.fields import Domain
from odoo.http import request
from odoo.tools import email_normalize
from odoo.tools.misc import formatLang

from odoo.addons.website_sale.models.website import CART_SESSION_CACHE_KEY

from .website import PmsWebsiteSale, WebsiteSale

MAX_GUESTS = 50
SELECTION_KEYS = ("date_start", "date_end", "adults", "children", "rooms", "offer")


class BookingError(Exception):
    """Abort the booking and roll back everything it created."""


def _to_int(value, default=0):
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _text(params, key):
    value = params.get(key)
    return value.strip() if isinstance(value, str) else ""


def _parse_date(value):
    try:
        return datetime.strptime(value or "", "%Y-%m-%d")
    except (TypeError, ValueError):
        return None


def _short_date(value):
    return format_date(value, "EEE d MMM", locale="es").replace(".", "")


def _date_range(start, end):
    nights = (end - start).days
    return "{} – {} · {} {}".format(
        _short_date(start), _short_date(end), nights, "noche" if nights == 1 else "noches"
    )


def _guests_label(adults, children):
    label = f"{adults} {'adulto' if adults == 1 else 'adultos'}"
    if children:
        label += f" · {children} {'chico' if children == 1 else 'chicos'}"
    return label


class PmsBooking(PmsWebsiteSale):
    # ------------------------------------------------------------------
    # Quote
    # ------------------------------------------------------------------

    def _parse_rooms(self, property_rec, value):
        """Turn ``"<type id>:<quantity>,..."`` into ``[(room option, quantity)]``."""
        quantities = {}
        for chunk in str(value or "").split(","):
            type_id, _sep, quantity = chunk.partition(":")
            type_id, quantity = _to_int(type_id), _to_int(quantity)
            if type_id and quantity > 0:
                quantities[type_id] = quantity
        return [
            (option, quantities[option["accommodation_type"].id])
            for option in self._get_hotel_room_options(property_rec)
            if option["accommodation_type"].id in quantities
        ]

    def _distribute_guests(self, units, adults, children):
        """Spread the guests over the units, adults first. False if they do not fit."""
        for unit in units:
            unit["adults"] = unit["children"] = 0
        for kind, count in (("adults", adults), ("children", children)):
            for _index in range(count):
                free = [
                    unit
                    for unit in units
                    if not unit["capacity"]
                    or unit["adults"] + unit["children"] < unit["capacity"]
                ]
                if not free:
                    return False
                target = min(free, key=lambda u: u["adults"] + u["children"])
                target[kind] += 1
        return True

    def _get_cart_booking_lines(self, property_rec):
        """Lines of the current cart that already book this property."""
        return request.cart.order_line.filtered(
            lambda line: line.pms_reservation_id.property_id == property_rec
        )

    def _get_booking_quote(self, property_rec, params):
        """Validate a selection and price it.

        The result always has ``available``; ``error`` explains a refusal.
        """

        def refuse(message):
            return {"available": False, "error": message}

        start = _parse_date(params.get("date_start"))
        end = _parse_date(params.get("date_end"))
        if not start or not end:
            return refuse("Elegí las fechas de llegada y salida.")
        if start.date() < fields.Date.context_today(request.env.user):
            return refuse("La fecha de llegada ya pasó.")
        nights = (end - start).days
        if nights < 1:
            return refuse("La salida debe ser posterior a la llegada.")
        if property_rec.min_nights and nights < property_rec.min_nights:
            return refuse(f"La estadía mínima es de {property_rec.min_nights} noches.")
        if property_rec.max_nights and nights > property_rec.max_nights:
            return refuse(f"La estadía máxima es de {property_rec.max_nights} noches.")

        adults = _to_int(params.get("adults"), 1)
        children = _to_int(params.get("children"))
        if adults < 1 or children < 0:
            return refuse("Tiene que viajar al menos un adulto.")
        if adults + children > MAX_GUESTS:
            return refuse(f"Podés reservar para hasta {MAX_GUESTS} personas.")

        # The dates held by the customer's own unpaid cart are not a conflict.
        own_reservations = self._get_cart_booking_lines(property_rec).pms_reservation_id
        if own_reservations:
            request.update_context(pms_exclude_reservation_ids=own_reservations.ids)

        units = []
        if property_rec.property_type == "hotel":
            selection = self._parse_rooms(property_rec, params.get("rooms"))
            if not selection:
                return refuse("Elegí al menos una habitación.")
            availability = self._check_hotel_availability(
                property_rec,
                [
                    {
                        "accommodation_type_id": option["accommodation_type"].id,
                        "reservation_type_id": option["offer"].id,
                        "quantity": quantity,
                    }
                    for option, quantity in selection
                ],
                start,
                end,
            )
            if not availability["available"]:
                return refuse("No hay habitaciones suficientes para esas fechas.")
            for option, quantity in selection:
                units += [
                    {
                        "name": option["accommodation_type"].name,
                        "accommodation_type_id": option["accommodation_type"].id,
                        "offer": option["offer"],
                        "price": option["price"],
                        "currency": option["currency"],
                        "capacity": option["max_guests"] or 0,
                    }
                    for _index in range(quantity)
                ]
            if adults < len(units):
                return refuse("Cada habitación necesita al menos un adulto.")
        else:
            offers = [
                item["offer"] for item in self._effective_reservation_types(property_rec)
            ]
            offer_id = _to_int(params.get("offer"))
            offer = next(
                (item for item in offers if not offer_id or item.id == offer_id), None
            )
            if not offer:
                return refuse("La tarifa elegida no está disponible.")
            if not (
                request.env["pms.reservation"]
                .sudo()
                .is_accommodation_type_available(property_rec.id, False, start, end)
            ):
                return refuse("No está disponible para esas fechas.")
            units.append(
                {
                    "name": property_rec.name,
                    "accommodation_type_id": False,
                    "offer": offer,
                    "price": offer.price,
                    "currency": offer.currency_id,
                    "capacity": property_rec.no_of_guests or 0,
                }
            )

        if not self._distribute_guests(units, adults, children):
            capacity = sum(unit["capacity"] for unit in units)
            return refuse(f"Tu selección admite hasta {capacity} huéspedes.")

        return {
            "available": True,
            "start": start,
            "end": end,
            "nights": nights,
            "adults": adults,
            "children": children,
            "units": units,
            **self._get_quote_amounts(units, nights),
        }

    def _get_quote_amounts(self, units, nights):
        """Price the stay the way the order lines will be."""
        currency = units[0]["currency"] or request.env.company.currency_id
        partner = request.env.user.partner_id
        groups = {}
        total = 0.0
        for unit in units:
            product = unit["offer"].product_id
            taxes = request.fiscal_position.map_tax(
                product.taxes_id._filter_taxes_by_company(request.env.company)
            )
            total += taxes.compute_all(
                unit["price"],
                currency=currency,
                quantity=nights,
                product=product,
                partner=partner,
            )["total_included"]
            group = groups.setdefault(
                (unit["accommodation_type_id"], unit["offer"].id),
                {"unit": unit, "quantity": 0},
            )
            group["quantity"] += 1

        def money(amount):
            return formatLang(request.env, amount, currency_obj=currency)

        nights_label = f"{nights} {'noche' if nights == 1 else 'noches'}"
        lines = []
        subtotal = 0.0
        for group in groups.values():
            unit, quantity = group["unit"], group["quantity"]
            amount = unit["price"] * nights * quantity
            subtotal += amount
            label = f"{money(unit['price'])} × {nights_label}"
            if unit["accommodation_type_id"]:
                rooms = f" × {quantity}" if quantity > 1 else ""
                label = f"{unit['name']}{rooms} · {nights_label}"
            lines.append({"label": label, "amount": money(amount)})
        taxes_amount = total - subtotal
        lines.append(
            {
                "label": "Impuestos",
                "amount": (
                    "Incluidos"
                    if currency.is_zero(taxes_amount)
                    else money(taxes_amount)
                ),
            }
        )
        return {"lines": lines, "total": money(total)}

    @http.route(
        "/property/<int:property_id>/quote",
        type="jsonrpc",
        auth="public",
        website=True,
        methods=["POST"],
    )
    def property_quote(self, property_id, **params):
        result = self._get_booking_quote(
            self._get_bookable_property(property_id), params
        )
        return {
            key: result[key]
            for key in ("available", "error", "nights", "lines", "total")
            if key in result
        }

    # ------------------------------------------------------------------
    # Guest details page
    # ------------------------------------------------------------------

    def _get_bookable_property(self, property_id):
        property_rec = (
            request.env["pms.property"]
            .sudo()
            .search(
                Domain.AND(
                    [
                        [("id", "=", property_id)],
                        self._get_published_properties_domain(),
                    ]
                ),
                limit=1,
            )
        )
        if not property_rec:
            raise NotFound()
        return property_rec

    def _get_guest_slots(self, quote_values):
        """One entry per room with the inputs of the people sleeping in it."""
        rooms = []
        adult_number = child_number = 0
        for room_index, unit in enumerate(quote_values["units"]):
            slots = []
            for index in range(unit["adults"] + unit["children"]):
                is_child = index >= unit["adults"]
                if is_child:
                    child_number += 1
                    label = f"Chico {child_number}"
                else:
                    adult_number += 1
                    label = f"Adulto {adult_number}"
                slots.append(
                    {
                        "key": f"guest_{room_index}_{index}",
                        "label": label,
                        "is_child": is_child,
                        # The first adult is the person who books.
                        "is_holder": room_index == 0 and index == 0,
                    }
                )
            rooms.append({"name": unit["name"], "slots": slots})
        return rooms

    def _read_booking_form(self, rooms, post):
        """Return ``(contact values, guests per room, errors by field)``."""
        errors = {}
        contact = {
            key: _text(post, key)
            for key in (
                "first_name",
                "last_name",
                "document",
                "email",
                "phone",
                "special_requests",
            )
        }
        for key, message in (
            ("first_name", "Completá tu nombre."),
            ("last_name", "Completá tu apellido."),
            ("phone", "Dejanos un teléfono de contacto."),
        ):
            if not contact[key]:
                errors[key] = message
        contact["document"] = re.sub(r"[\s.\-]", "", contact["document"])
        if not re.fullmatch(r"\d{6,11}", contact["document"]):
            errors["document"] = "Ingresá un DNI válido, solo números."
        if not email_normalize(contact["email"]):
            errors["email"] = "Ingresá un email válido."
        if not post.get("terms"):
            errors["terms"] = "Tenés que aceptar los términos para continuar."

        guests_by_room = []
        for room in rooms:
            guests = []
            for slot in room["slots"]:
                if slot["is_holder"]:
                    guests.append(
                        {
                            "name": f"{contact['first_name']} {contact['last_name']}",
                            "phone": contact["phone"],
                            "email": contact["email"],
                        }
                    )
                    continue
                name = _text(post, slot["key"])
                if not name:
                    errors[slot["key"]] = "Completá el nombre."
                guest = {"name": name}
                if slot["is_child"]:
                    age = _to_int(post.get(f"{slot['key']}_age"), -1)
                    if not 0 <= age <= 17:
                        errors[f"{slot['key']}_age"] = "Edad de 0 a 17."
                    guest.update(is_child=True, age=age)
                guests.append(guest)
            guests_by_room.append(guests)
        return contact, guests_by_room, errors

    def _book_quote(self, property_rec, quote_values, contact, guests_by_room):
        """Replace the cart's booking for this property with the quoted one."""
        units = quote_values["units"]
        params = {
            "date_start": quote_values["start"].strftime("%Y-%m-%d"),
            "date_end": quote_values["end"].strftime("%Y-%m-%d"),
        }
        if property_rec.property_type == "hotel":
            accommodations = {}
            for unit, guests in zip(units, guests_by_room, strict=True):
                accommodations.setdefault(
                    unit["accommodation_type_id"],
                    {
                        "accommodation_type_id": unit["accommodation_type_id"],
                        "reservation_type_id": unit["offer"].id,
                        "rooms": [],
                    },
                )["rooms"].append({"guests": guests})
            params["accommodations"] = list(accommodations.values())
        else:
            params["reservation_type_id"] = units[0]["offer"].id
            params["guests"] = guests_by_room[0]

        # Outside the savepoint: the session keeps a reference to the cart.
        if not request.cart:
            request.env.website._create_cart()
        try:
            with request.env.cr.savepoint():
                self._get_cart_booking_lines(property_rec).unlink()
                result = self._process_booking(property_rec.id, **params)
                if result.get("error"):
                    raise BookingError(result["error"])
                reservations = self._get_cart_booking_lines(
                    property_rec
                ).pms_reservation_id.sorted("id")
                for reservation, unit in zip(reservations, units, strict=True):
                    reservation.write(
                        {
                            "adults": unit["adults"],
                            "children": unit["children"],
                            "contact_name": (
                                f"{contact['first_name']} {contact['last_name']}"
                            ),
                            "contact_document": contact["document"],
                            "contact_phone": contact["phone"],
                            "contact_email": contact["email"],
                            "special_requests": contact["special_requests"],
                        }
                    )
        except (BookingError, UserError) as error:
            return str(error)
        partner = request.env.user.partner_id.sudo()
        if not partner.phone:
            partner.phone = contact["phone"]
        return None

    @http.route(
        "/property/<int:property_id>/reserve",
        type="http",
        auth="public",
        website=True,
        methods=["GET", "POST"],
        sitemap=False,
    )
    def property_reserve(self, property_id, **post):
        property_rec = self._get_bookable_property(property_id)
        query = urlencode({key: post[key] for key in SELECTION_KEYS if post.get(key)})
        if request.env.user._is_public():
            target = f"/property/{property_id}/reserve?{query}"
            return request.redirect(f"/web/login?redirect={quote(target, safe='')}")

        property_url = f"{property_rec.website_url}?{query}"
        quote_values = self._get_booking_quote(property_rec, post)
        if not quote_values["available"]:
            # The property page prices the same selection and shows the reason.
            return request.redirect(f"{property_url}#book")

        rooms = self._get_guest_slots(quote_values)
        partner = request.env.user.partner_id
        first_name, _sep, last_name = (partner.name or "").partition(" ")
        form = {
            "first_name": first_name,
            "last_name": last_name,
            "email": partner.email or "",
            "phone": partner.phone or "",
        }
        errors = {}
        booking_error = None
        if request.httprequest.method == "POST":
            form = post
            contact, guests_by_room, errors = self._read_booking_form(rooms, post)
            if not errors:
                booking_error = self._book_quote(
                    property_rec, quote_values, contact, guests_by_room
                )
                if not booking_error:
                    return request.redirect("/shop/checkout?try_skip_step=true")

        return request.render(
            "pms_website_sale.booking_details",
            {
                "property": property_rec,
                "property_url": property_url,
                "selection": {key: post.get(key, "") for key in SELECTION_KEYS},
                "booking_quote": quote_values,
                "date_label": _date_range(quote_values["start"], quote_values["end"]),
                "guests_label": _guests_label(
                    quote_values["adults"], quote_values["children"]
                ),
                "rooms": rooms,
                "mutual": partner.sudo().mutual_id,
                "form": form,
                "errors": errors,
                "booking_error": booking_error,
            },
        )


class PmsBookingShop(WebsiteSale):
    @http.route()
    def shop_payment_confirmation(self, **post):
        """Show the travel voucher when the whole order is a booking."""
        order = (
            request.env["sale.order"]
            .sudo()
            .browse(request.session.get("sale_last_order_id"))
            .exists()
        )
        lines = order.order_line.filtered(lambda line: not line.display_type)
        reservations = lines.pms_reservation_id
        if not reservations or lines.filtered(lambda line: not line.pms_reservation_id):
            return super().shop_payment_confirmation(**post)

        transaction = order.get_portal_last_transaction()
        if order.state == "cancel":
            status = "cancelled"
        elif not order.amount_total or transaction.state in ("authorized", "done"):
            status = "confirmed"
        elif transaction.state == "pending":
            status = "pending"
        else:
            status = "failed"
            # Odoo already dropped the cart: give it back so paying can be retried.
            if order.state == "draft":
                request.session[CART_SESSION_CACHE_KEY] = order.id
        values = self._prepare_shop_payment_confirmation_values(order)
        values.update(
            {
                "booking_status": status,
                "bookings": [
                    {
                        "property": property_rec,
                        "codes": ", ".join(records.mapped("name")),
                        "rooms": ", ".join(
                            records.accommodation_type_id.mapped("name")
                        ),
                        "date_label": _date_range(records[0].start, records[0].stop),
                        "guests_label": _guests_label(
                            sum(records.mapped("adults"))
                            or sum(records.mapped("no_of_guests")),
                            sum(records.mapped("children")),
                        ),
                    }
                    for property_rec, records in reservations.grouped(
                        "property_id"
                    ).items()
                ],
            }
        )
        return request.render("pms_website_sale.booking_confirmation", values)
