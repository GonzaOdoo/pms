import base64
import io
import json
import logging
import math
import os
from datetime import timedelta

from PIL import Image, UnidentifiedImageError

from odoo import fields, http
from odoo.exceptions import AccessError, ValidationError
from odoo.http import request
from odoo.tools import email_normalize

from odoo.addons.portal.controllers.portal import CustomerPortal

_logger = logging.getLogger(__name__)
GROUP = "pms_website_portal.group_provider"
WIZARD_STEPS = ("address", "photos", "amenities", "inventory", "rate", "review")
MAX_PROPERTY_IMAGES = 20
MAX_PROPERTY_IMAGE_UPLOADS = 10
MAX_PROPERTY_IMAGE_SIZE = 10 * 1024 * 1024

# Acciones de reserva que el proveedor puede disparar desde el panel.
RESERVATION_ACTIONS = {
    "book": ("action_book", "Reserva marcada como reservada"),
    "confirm": ("action_confirm", "Reserva confirmada"),
    "check_in": ("action_check_in", "Check-in registrado"),
    "check_out": ("action_check_out", "Check-out registrado"),
    "cancel": ("action_cancel", "Reserva cancelada"),
}
FLASH = {
    "saved": "Cambios guardados",
    "created": "Registro creado",
    "affiliated": "Afiliado agregado",
    "unaffiliated": "El cliente ya no está afiliado",
    "error": "Revisá los datos: falta un campo obligatorio o hay un valor inválido",
    "rate_in_use": "No se puede quitar una tarifa que ya está asociada a reservas.",
    "image_error": (
        "Cargá hasta 10 imágenes JPG, PNG o WebP por vez, de máximo 10 MB "
        "cada una. La propiedad admite 20 imágenes."
    ),
}

# Títulos de la pantalla que se muestra al terminar de cargar o editar una propiedad.
PROPERTY_DONE = {
    "saved": "Guardado con éxito",
    "completed": "Propiedad cargada con éxito",
    "resubmitted": "Propiedad enviada para aprobación",
}


def _is_provider():
    return request.env.user.has_group(GROUP)


def _to_float(value):
    if value in (None, ""):
        return 0.0
    try:
        result = float(str(value).replace(",", "."))
        return result if math.isfinite(result) else None
    except (TypeError, ValueError):
        return None


def _to_int(value):
    if value in (None, ""):
        return 0
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


class ProviderPortalHome(CustomerPortal):
    """Reemplaza /my por el panel del proveedor.

    Los usuarios que no son proveedores van a "Mi perfil" (pms_website).
    """

    @http.route(
        ["/my", "/my/home"], type="http", auth="user", website=True, readonly=True
    )
    def home(self, **kw):
        if not _is_provider():
            return super().home(**kw)
        return ProviderPanel()._dashboard()


class ProviderPanel(http.Controller):
    # ---------------------------------------------------------------- helpers
    def _values(self, active, title, **extra):
        values = {
            "ts_active": active,
            "ts_title": title,
            "ts_msg": FLASH.get(request.params.get("msg")),
            "ts_fullscreen": False,
        }
        values.update(extra)
        return values

    def _own(self, model, record_id, operation="read"):
        """Devuelve el registro solo si es de la mutual del usuario y además
        ir.access lo deja operar sobre él.

        La pertenencia se valida acá porque ir.access suma los permisos de todos
        los grupos: con pms_website_sale, cualquier usuario del portal puede leer
        todas las propiedades.

        Para pms.property se usa "read": al heredar de res.partner (_inherits),
        Odoo 20 exige también permiso de escritura sobre res.partner, que el
        proveedor no tiene. La lectura ya está limitada a sus propiedades."""
        record = request.env[model].browse(record_id).exists()
        if not record:
            return None
        owner_field = "owner_id" if model == "pms.property" else "property_id.owner_id"
        mutual = request.env.user.commercial_partner_id
        if (
            not request.env[model]
            .sudo()
            .with_context(active_test=False)
            .search_count(
                [("id", "=", record.id), (owner_field, "child_of", mutual.id)]
            )
        ):
            return None
        try:
            record.check_access(operation)
        except AccessError:
            return None
        return record

    def _redirect(self, path, msg):
        separator = "&" if "?" in path else "?"
        return request.redirect(f"{path}{separator}msg={msg}")

    def _wizard_path(self, prop, step=None):
        return f"/my/properties/{prop.id}/wizard/{step or prop.setup_step}"

    def _provider_properties(self):
        return request.env["pms.property"].sudo().search(
            [("owner_id", "child_of", request.env.user.commercial_partner_id.id)],
            order="name",
        )

    def _wizard_property(self, property_id, step):
        if step not in WIZARD_STEPS:
            return None
        prop = self._own("pms.property", property_id)
        if not prop or prop.setup_state != "draft":
            return None
        return prop

    def _wizard_values(self, prop, step, **extra):
        current_index = WIZARD_STEPS.index(prop.setup_step or WIZARD_STEPS[0])
        values = self._values(
            "properties",
            "Configurar propiedad",
            ts_fullscreen=True,
            prop=prop,
            wizard_step=step,
            wizard_steps=[
                {
                    "key": key,
                    "label": label,
                    "url": self._wizard_path(prop, key),
                    "active": key == step,
                    "complete": index < current_index,
                    "disabled": index > current_index,
                }
                for index, (key, label) in enumerate(
                    zip(
                        WIZARD_STEPS,
                        (
                            "Dirección",
                            "Fotos",
                            "Servicios",
                            "Habitaciones",
                            "Tarifas",
                            "Revisión",
                        ),
                    )
                )
            ],
        )
        values.update(extra)
        return values

    def _address_form_values(self, prop):
        country_model = request.env["res.country"].sudo()
        state_model = request.env["res.country.state"].sudo()
        return {
            "countries": country_model.search([], order="name"),
            "states": state_model.search(
                [("country_id", "=", prop.country_id.id)], order="name"
            )
            if prop.country_id
            else state_model,
        }

    def _address_location_vals(self, post):
        country_id = _to_int(post.get("country_id"))
        state_id = _to_int(post.get("state_id"))
        if country_id is None or state_id is None:
            return None

        country = request.env["res.country"].sudo().browse(country_id).exists()
        state = request.env["res.country.state"].sudo().browse(state_id).exists()
        if (country_id and not country) or (state_id and not state):
            return None
        if state and (not country or state.country_id != country):
            return None
        return {
            "country_id": country.id or False,
            "state_id": state.id or False,
        }

    def _save_property_images(self, prop, uploads):
        files = [upload for upload in uploads if upload and upload.filename]
        if not files:
            return True
        existing_count = len(prop.sudo().image_ids)
        if (
            len(files) > MAX_PROPERTY_IMAGE_UPLOADS
            or existing_count + len(files) > MAX_PROPERTY_IMAGES
        ):
            return False

        image_values = []
        for upload in files:
            content = upload.stream.read(MAX_PROPERTY_IMAGE_SIZE + 1)
            if not content or len(content) > MAX_PROPERTY_IMAGE_SIZE:
                return False
            try:
                with Image.open(io.BytesIO(content)) as image:
                    if image.format not in ("JPEG", "PNG", "WEBP"):
                        return False
                    image.verify()
            except (
                UnidentifiedImageError,
                OSError,
                SyntaxError,
                ValueError,
                EOFError,
                Image.DecompressionBombError,
            ):
                return False
            name = os.path.basename(upload.filename.replace("\\", "/")).strip()
            image_values.append(
                {
                    "name": name[:255] or "Imagen",
                    "image_1920": base64.b64encode(content).decode("ascii"),
                    "property_id": prop.id,
                }
            )

        request.env["pms.property.image"].sudo().create(image_values)
        return True

    # -------------------------------------------------------------- afiliados
    def _find_affiliable_client(self, email):
        """Cliente del portal sin mutual que usa exactamente ese email."""
        Users = request.env["res.users"].sudo()
        domain = [
            ("all_group_ids", "in", request.env.ref("base.group_portal").id),
            ("all_group_ids", "not in", request.env.ref(GROUP).id),
            ("partner_id.mutual_id", "=", False),
        ]
        # El login manda: a diferencia del email, el cliente no lo puede cambiar.
        user = Users.search([("login", "=", email)] + domain) or Users.search(
            [("partner_id.email_normalized", "=", email)] + domain
        )
        return user.partner_id if len(user) == 1 else None

    def _render_affiliates(self, q="", email="", error=None):
        domain = [("mutual_id", "=", request.env.user.commercial_partner_id.id)]
        if q:
            domain += ["|", ("name", "ilike", q), ("email", "ilike", q)]
        return request.render(
            "pms_website_portal.page_affiliates",
            self._values(
                "affiliates",
                "Afiliados",
                affiliates=request.env["res.partner"]
                .sudo()
                .search(domain, order="name"),
                q=q,
                email=email,
                error=error,
            ),
        )

    @http.route("/my/affiliates", type="http", auth="user", website=True)
    def affiliates(self, q="", **kw):
        if not _is_provider():
            return request.not_found()
        return self._render_affiliates(q=q.strip())

    @http.route(
        "/my/affiliates/add",
        type="http",
        auth="user",
        website=True,
        methods=["POST"],
    )
    def affiliates_add(self, email="", **post):
        if not _is_provider():
            return request.not_found()
        email = email.strip()
        normalized = email_normalize(email)
        if not normalized:
            return self._render_affiliates(
                email=email, error="Ingresá un email válido."
            )
        mutual = request.env.user.commercial_partner_id
        partner = self._find_affiliable_client(normalized)
        if not partner:
            own = (
                request.env["res.partner"]
                .sudo()
                .search_count(
                    [
                        ("mutual_id", "=", mutual.id),
                        "|",
                        ("email_normalized", "=", normalized),
                        ("user_ids.login", "=", normalized),
                    ]
                )
            )
            # No se aclara si la cuenta existe pero pertenece a otra mutual.
            return self._render_affiliates(
                email=email,
                error="Ese cliente ya está en tu lista de afiliados."
                if own
                else "No encontramos un cliente disponible para afiliar con ese "
                "email. Revisá que esté bien escrito y que ya tenga cuenta en el "
                "portal.",
            )
        partner.mutual_id = mutual
        return self._redirect("/my/affiliates", "affiliated")

    @http.route(
        "/my/affiliates/<int:partner_id>/remove",
        type="http",
        auth="user",
        website=True,
        methods=["POST"],
    )
    def affiliates_remove(self, partner_id, **post):
        if not _is_provider():
            return request.not_found()
        partner = (
            request.env["res.partner"]
            .sudo()
            .search(
                [
                    ("id", "=", partner_id),
                    ("mutual_id", "=", request.env.user.commercial_partner_id.id),
                ]
            )
        )
        if not partner:
            return request.not_found()
        partner.mutual_id = False
        return self._redirect("/my/affiliates", "unaffiliated")

    # -------------------------------------------------------------- dashboard
    def _dashboard(self):
        env = request.env
        Reservation = env["pms.reservation"].sudo()
        today = fields.Datetime.now()
    
        owner_id = env.user.partner_id.id
    
        open_domain = [
            ("stage_id.is_closed", "=", False),
            ("property_id.owner_id", "=", owner_id),
        ]
    
        pending = Reservation.search_count(
            open_domain + [("stage_id.sequence", "<=", 20)]
        )
    
        soon = Reservation.search_count(
            open_domain + [
                ("start", ">=", today),
                ("start", "<=", today + timedelta(days=7)),
            ]
        )
    
        values = self._values(
            "dashboard",
            "Panel",
            n_properties=env["pms.property"].search_count([
                ("owner_id", "=", owner_id),
            ]),
            n_rooms=env["pms.room"].search_count([
                ("property_id.owner_id", "=", owner_id),
            ]),
            n_pending=pending,
            n_soon=soon,
            upcoming=Reservation.search(open_domain, limit=8),
        )
    
        return request.render("pms_website_portal.page_dashboard", values)

    # ------------------------------------------------------------- propiedades
    @http.route("/my/properties", type="http", auth="user", website=True)
    def properties(self, q="", **kw):
        if not _is_provider():
            return request.not_found()
    
        partner = request.env.user.commercial_partner_id

        domain = [("owner_id", "child_of", partner.id)]
    
        if q:
            domain.append(("name", "ilike", q))
    
        props = request.env["pms.property"].sudo().search(
            domain, order="id desc", limit=80
        )
    
        return request.render(
            "pms_website_portal.page_properties",
            self._values("properties", "Propiedades", properties=props, q=q),
        )
        
    @http.route("/my/properties/new", type="http", auth="user", website=True)
    def property_new(self, **kw):
        if not _is_provider():
            return request.not_found()
        return request.render(
            "pms_website_portal.page_property_wizard_type",
            self._values(
                "properties", "Nueva propiedad", ts_fullscreen=True
            ),
        )

    @http.route(
        "/my/properties/wizard/start",
        type="http",
        auth="user",
        website=True,
        methods=["POST"],
    )
    def property_wizard_start(self, **post):
        if not _is_provider():
            return request.not_found()
        name = (post.get("name") or "").strip()
        property_type = post.get("property_type")
        if not name or property_type not in ("house", "hotel", "camping"):
            return self._redirect("/my/properties/new", "error")
        user = request.env.user
        prop = request.env["pms.property"].sudo().create(
            {
                "name": name,
                "owner_id": user.commercial_partner_id.id,
                "company_id": request.env.company.id,
                "tz": user.tz or "America/Argentina/Buenos_Aires",
                "property_type": property_type,
                "setup_state": "draft",
                "setup_step": "address",
                "max_nights": 30,
                "is_published": False,
            }
        )
        return request.redirect(self._wizard_path(prop))

    @http.route(
        "/my/properties/<int:property_id>/wizard/<string:step>",
        type="http",
        auth="user",
        website=True,
    )
    def property_wizard_step(self, property_id, step, **kw):
        if not _is_provider():
            return request.not_found()
        prop = self._wizard_property(property_id, step)
        if not prop:
            return request.not_found()
        current_index = WIZARD_STEPS.index(prop.setup_step or WIZARD_STEPS[0])
        if WIZARD_STEPS.index(step) > current_index:
            return request.redirect(self._wizard_path(prop))
        accommodation_type = prop.sudo().accommodation_type_ids[:1]
        values = self._wizard_values(
            prop,
            step,
            accommodation_type=accommodation_type,
            accommodation_types=prop.sudo().accommodation_type_ids.filtered("active")
            if prop.property_type == "hotel"
            else request.env["pms.accommodation.type"],
            reservation_offer=prop.reservation_ids.filtered(
                lambda offer: (
                    offer.accommodation_type_id
                    == accommodation_type
                    if prop.property_type == "hotel"
                    else not offer.accommodation_type_id
                )
            )[:1],
        )
        if step == "amenities":
            values["amenities"] = request.env["pms.amenity"].search(
                [("active", "=", True)], order="name"
            )
        elif step == "address":
            values.update(self._address_form_values(prop))
        return request.render(
            "pms_website_portal.page_property_wizard_step",
            values,
        )

    @http.route(
        "/my/properties/<int:property_id>/wizard/<string:step>/save",
        type="http",
        auth="user",
        website=True,
        methods=["POST"],
    )
    def property_wizard_save(self, property_id, step, **post):
        _logger.info("Start save!")
        if not _is_provider():
            return request.not_found()
        prop = self._wizard_property(property_id, step)
        if not prop:
            return request.not_found()
        current_index = WIZARD_STEPS.index(prop.setup_step or WIZARD_STEPS[0])
        step_index = WIZARD_STEPS.index(step)
        if step_index > current_index:
            return request.redirect(self._wizard_path(prop))
        vals = {}
        if step == "address":
            _logger.info("Step address")
            vals = {
                "street": (post.get("street") or "").strip(),
                "street2": (post.get("street2") or "").strip(),
                "city": (post.get("city") or "").strip(),
                "zip": (post.get("zip") or "").strip(),
            }
            location_vals = self._address_location_vals(post)
            if location_vals is None:
                return self._redirect(self._wizard_path(prop, step), "error")
            vals.update(location_vals)
            _logger.info(vals)
            if not vals["street"] or not vals["city"]:
                return self._redirect(self._wizard_path(prop, step), "error")
        elif step == "amenities":
            area = _to_float(post.get("area"))
            no_of_guests = _to_int(post.get("no_of_guests"))
            min_nights = _to_int(post.get("min_nights"))
            max_nights = _to_int(post.get("max_nights"))
            max_nights = 30 if max_nights in (None, 0) else max_nights
            if (
                area is None
                or no_of_guests is None
                or min_nights is None
                or area < 0
                or no_of_guests <= 0
                or min_nights < 0
                or max_nights < 1
                or min_nights > max_nights
            ):
                return self._redirect(self._wizard_path(prop, step), "error")
            vals = {
                "area": area,
                "no_of_guests": no_of_guests,
                "min_nights": min_nights,
                "max_nights": max_nights,
                "amenity_ids": [
                    (
                        6,
                        0,
                        request.env["pms.amenity"]
                        .sudo()
                        .search(
                            [
                                ("active", "=", True),
                                (
                                    "id",
                                    "in",
                                    [
                                        _to_int(value)
                                        for value in request.httprequest.form.getlist(
                                            "amenity_ids"
                                        )
                                    ],
                                ),
                            ]
                        )
                        .ids,
                    )
                ],
            }
        elif step == "photos":
            if not self._save_property_images(
                prop, request.httprequest.files.getlist("images")
            ):
                return self._redirect(self._wizard_path(prop, step), "image_error")
        elif step == "inventory":
            if prop.property_type in ("house", "camping"):
                bedroom_count = _to_int(post.get("bedroom_count"))
                bathroom_count = _to_int(post.get("bathroom_count"))
                if (
                    bedroom_count is None
                    or bathroom_count is None
                    or bedroom_count < 0
                    or bathroom_count < 0
                ):
                    return self._redirect(self._wizard_path(prop, step), "error")
                vals = {
                    "bedroom_count": bedroom_count,
                    "bathroom_count": bathroom_count,
                }
            else:
                if post.get("inventory_action") != "continue":
                    return self._redirect(self._wizard_path(prop, step), "error")
                if not prop.sudo().accommodation_type_ids.filtered("active"):
                    return self._redirect(self._wizard_path(prop, step), "error")
        elif step == "rate":
            name = (post.get("reservation_name") or "").strip()
            price_value = post.get("price")
            price = _to_float(price_value) if price_value not in (None, "") else None
            if (
                (price_value not in (None, "") and (price is None or price < 0))
                or (prop.property_type != "hotel" and price is None)
            ):
                return self._redirect(self._wizard_path(prop, step), "error")
            accommodation_type = (
                prop.sudo().accommodation_type_ids[:1]
                if prop.property_type == "hotel"
                else request.env["pms.accommodation.type"]
            )
            if price is not None:
                if not name:
                    return self._redirect(self._wizard_path(prop, step), "error")
                product = request.env.ref(
                    "pms_sale.product_product_reservation",
                    raise_if_not_found=False,
                )
                if not product:
                    return self._redirect(self._wizard_path(prop, step), "error")
                offer_domain = [
                    ("property_id", "=", prop.id),
                    ("accommodation_type_id", "=", accommodation_type.id or False),
                ]
                offer = request.env["pms.property.reservation"].sudo().search(
                    offer_domain, limit=1
                )
                offer_vals = {
                    "name": name,
                    "product_id": product.id,
                    "property_id": prop.id,
                    "accommodation_type_id": accommodation_type.id or False,
                    "price": price,
                }
                if accommodation_type:
                    offer_vals["currency_id"] = accommodation_type.currency_id.id
                if offer:
                    offer.write(offer_vals)
                else:
                    request.env["pms.property.reservation"].sudo().create(offer_vals)
            elif prop.property_type == "hotel" and accommodation_type:
                offer = request.env["pms.property.reservation"].sudo().search(
                    [
                        ("property_id", "=", prop.id),
                        ("accommodation_type_id", "=", accommodation_type.id),
                    ],
                    limit=1,
                )
                if offer:
                    used_by_reservations = request.env[
                        "pms.reservation"
                    ].sudo().search_count([("reservation_type_id", "=", offer.id)])
                    if used_by_reservations:
                        return self._redirect(
                            self._wizard_path(prop, step), "rate_in_use"
                        )
                    offer.unlink()
            if prop.property_type == "hotel" and accommodation_type:
                accommodation_type.sudo().write(
                    {
                        "price": price or 0.0,
                        "has_custom_price": price is not None,
                    }
                )
        if vals:
            prop.sudo().write(vals)
        next_index = max(current_index, step_index + 1)
        next_step = WIZARD_STEPS[next_index]
        prop.sudo().write({"setup_step": next_step})
        return request.redirect(self._wizard_path(prop, next_step))

    @http.route(
        "/my/properties/<int:property_id>/wizard/complete",
        type="http",
        auth="user",
        website=True,
        methods=["POST"],
    )
    def property_wizard_complete(self, property_id, **post):
        if not _is_provider():
            return request.not_found()
        prop = self._own("pms.property", property_id)
        if not prop or prop.setup_state != "draft":
            return request.not_found()
        if prop.setup_step != "review" or not prop.street or not prop.city:
            return request.redirect(self._wizard_path(prop))
        if prop.property_type == "hotel":
            accommodation_types = prop.sudo().accommodation_type_ids.filtered(
                lambda item: item.active and item.room_ids.filtered("active")
            )
            if not accommodation_types:
                return request.redirect(self._wizard_path(prop, "inventory"))
        elif not prop.reservation_ids.filtered(
            lambda offer: not offer.accommodation_type_id
        ):
            return request.redirect(self._wizard_path(prop, "rate"))
        prop.sudo().write({"setup_state": "ready"})
        return self._redirect_property_done(prop, "completed")

    def _redirect_property_done(self, prop, result):
        return request.redirect(f"/my/properties/{prop.id}/done?result={result}")

    @http.route(
        "/my/properties/<int:property_id>/done", type="http", auth="user", website=True
    )
    def property_done(self, property_id, result="saved", **kw):
        """Confirmación sin formulario, para que quede claro que ya se guardó."""
        prop = self._own("pms.property", property_id) if _is_provider() else None
        if not prop:
            return request.not_found()
        if prop.setup_state == "draft":
            return request.redirect(self._wizard_path(prop))
        return request.render(
            "pms_website_portal.page_property_done",
            self._values(
                "properties",
                PROPERTY_DONE.get(result, PROPERTY_DONE["saved"]),
                prop=prop.sudo(),
            ),
        )

    @http.route("/my/properties/<int:property_id>", type="http", auth="user", website=True)
    def property_edit(self, property_id, **kw):
        prop = self._own("pms.property", property_id) if _is_provider() else None
        if not prop:
            return request.not_found()
        if prop.setup_state == "draft":
            return request.redirect(self._wizard_path(prop))
        return request.render(
            "pms_website_portal.page_property_form",
            self._values(
                "properties",
                prop.name,
                prop=prop,
                rejection_reason=self._rejected_property(property_id)
                .rejection_reason,
                **self._address_form_values(prop),
            ),
        )

    def _rejected_property(self, property_id):
        """Propiedad rechazada de la mutual (con sudo), vacía si es de otra."""
        return self._provider_properties().filtered(
            lambda item: item.id == property_id
            and item.approval_state == "rejected"
        )

    @http.route(
        "/my/properties/<int:property_id>/resubmit",
        type="http",
        auth="user",
        website=True,
        methods=["POST"],
    )
    def property_resubmit(self, property_id, **post):
        if not _is_provider():
            return request.not_found()
        prop = self._rejected_property(property_id)
        if not prop:
            return request.not_found()
        prop._resubmit_for_approval(request.env.user.partner_id)
        return self._redirect_property_done(prop, "resubmitted")

    @http.route(
        "/my/properties/states",
        type="http",
        auth="user",
        website=True,
        methods=["GET"],
    )
    def property_states(self, country_id=0, **kw):
        if not _is_provider():
            return request.not_found()
        country_id = _to_int(country_id)
        country = (
            request.env["res.country"].sudo().browse(country_id).exists()
            if country_id
            else None
        )
        if country_id is None or (country_id and not country):
            return request.not_found()
        states = request.env["res.country.state"].sudo().search(
            [("country_id", "=", country.id if country else False)],
            order="name",
        )
        return request.make_response(
            json.dumps([{"id": state.id, "name": state.name} for state in states]),
            headers=[("Content-Type", "application/json")],
        )

    @http.route(
        "/my/properties/<int:property_id>/images/<int:image_id>/delete",
        type="http",
        auth="user",
        website=True,
        methods=["POST"],
    )
    def property_image_delete(self, property_id, image_id, **post):
        if not _is_provider():
            return request.not_found()
        prop = self._own("pms.property", property_id)
        if not prop:
            return request.not_found()
        image = request.env["pms.property.image"].sudo().search(
            [("id", "=", image_id), ("property_id", "=", prop.id)],
            limit=1,
        )
        if not image:
            return request.not_found()
        image.unlink()
        if prop.setup_state == "draft":
            return request.redirect(self._wizard_path(prop, "photos"))
        return self._redirect(f"/my/properties/{prop.id}", "saved")

    @http.route(
        "/my/properties/save",
        type="http", auth="user", website=True, methods=["POST"],
    )
    def property_save(self, property_id=0, **post):
        if not _is_provider():
            return request.not_found()
        name = (post.get("name") or "").strip()
        max_nights = _to_int(post.get("max_nights"))
        if max_nights is None:
            return self._redirect("/my/properties", "error")
        vals = {
            "name": name,
            "street": (post.get("street") or "").strip(),
            "city": (post.get("city") or "").strip(),
            "zip": (post.get("zip") or "").strip(),
            "area": _to_float(post.get("area")),
            "no_of_guests": _to_int(post.get("no_of_guests")),
            "min_nights": _to_int(post.get("min_nights")),
            # pms_sale rechaza toda reserva si max_nights es 0 (valor por defecto)
            "max_nights": max_nights or 30,
        }
        location_vals = self._address_location_vals(post)
        if location_vals is None:
            return self._redirect("/my/properties", "error")
        vals.update(location_vals)
        if not name or any(value is None for value in vals.values()):
            return self._redirect("/my/properties", "error")
        property_id = _to_int(property_id)
        if property_id:
            prop = self._own("pms.property", property_id)
            if not prop:
                return request.not_found()
            if not self._save_property_images(
                prop, request.httprequest.files.getlist("images")
            ):
                return self._redirect(f"/my/properties/{prop.id}", "image_error")
            # Validado con el usuario; se escribe con sudo porque la
            # propiedad delega nombre y dirección en res.partner.
            prop.sudo().write(vals)
            return self._redirect_property_done(prop, "saved")
        return request.redirect("/my/properties/new")

    # ------------------------------------------------------------ habitaciones
    @http.route("/my/accommodation-types", type="http", auth="user", website=True)
    def accommodation_types(self, property_id=0, **kw):
        if not _is_provider():
            return request.not_found()
        properties = self._provider_properties()
        property_id = _to_int(property_id)
        prop = properties.filtered(lambda item: item.id == property_id)[:1]
        domain = [("property_id", "in", properties.ids)]
        if prop:
            domain.append(("property_id", "=", prop.id))
        types = request.env["pms.accommodation.type"].sudo().search(
            domain, order="property_id, sequence, name"
        )
        return request.render(
            "pms_website_portal.page_accommodation_types",
            self._values(
                "accommodation_types",
                "Tipos de alojamiento",
                accommodation_types=types,
                properties=properties,
                filter_property=prop.id if prop else 0,
            ),
        )

    @http.route(
        "/my/accommodation-types/new",
        type="http",
        auth="user",
        website=True,
    )
    def accommodation_type_new(self, property_id=0, **kw):
        if not _is_provider():
            return request.not_found()
        properties = self._provider_properties()
        property_id = _to_int(property_id)
        prop = properties.filtered(lambda item: item.id == property_id)[:1]
        return request.render(
            "pms_website_portal.page_accommodation_type_form",
            self._values(
                "accommodation_types",
                "Nuevo tipo de alojamiento",
                accommodation_type=None,
                property=prop,
                properties=properties,
                amenities=request.env["pms.amenity"].search(
                    [("active", "=", True)], order="name"
                ),
                return_wizard=kw.get("return_wizard") == "1",
            ),
        )

    @http.route(
        "/my/accommodation-types/<int:type_id>",
        type="http",
        auth="user",
        website=True,
    )
    def accommodation_type_edit(self, type_id, **kw):
        accommodation_type = (
            self._own("pms.accommodation.type", type_id) if _is_provider() else None
        )
        if not accommodation_type:
            return request.not_found()
        accommodation_type = accommodation_type.sudo()
        prop = accommodation_type.property_id
        return request.render(
            "pms_website_portal.page_accommodation_type_form",
            self._values(
                "accommodation_types",
                "Editar tipo de alojamiento",
                accommodation_type=accommodation_type,
                rate=self._accommodation_type_rates(accommodation_type)[:1],
                property=prop,
                properties=prop,
                amenities=request.env["pms.amenity"].search(
                    [("active", "=", True)], order="name"
                ),
                return_wizard=kw.get("return_wizard") == "1"
                and prop.setup_state == "draft",
            ),
        )

    def _accommodation_type_rates(self, accommodation_type):
        return request.env["pms.property.reservation"].sudo().search(
            [
                ("property_id", "=", accommodation_type.property_id.id),
                ("accommodation_type_id", "=", accommodation_type.id),
            ]
        )

    @http.route(
        "/my/accommodation-types/save",
        type="http",
        auth="user",
        website=True,
        methods=["POST"],
    )
    def accommodation_type_save(self, **post):
        if not _is_provider():
            return request.not_found()
        type_id = _to_int(post.get("accommodation_type_id"))
        accommodation_type = None
        if type_id:
            accommodation_type = self._own("pms.accommodation.type", type_id)
            if not accommodation_type:
                return request.not_found()
            accommodation_type = accommodation_type.sudo()
            # Un tipo existente no cambia de propiedad.
            prop = accommodation_type.property_id
        else:
            prop_id = _to_int(post.get("property_id"))
            prop = self._provider_properties().filtered(
                lambda item: item.id == prop_id
            )[:1]
        name = (post.get("name") or "").strip()
        capacity = _to_int(post.get("capacity"))
        bedroom_count = _to_int(post.get("bedroom_count"))
        bathroom_count = _to_int(post.get("bathroom_count"))
        area = _to_float(post.get("area"))
        price_raw = post.get("price")
        price = _to_float(price_raw) if price_raw not in (None, "") else None
        quantity = _to_int(post.get("quantity"))
        return_wizard = post.get("return_wizard") == "1"
        error_path = "/my/accommodation-types"
        if prop:
            error_path = (
                f"/my/accommodation-types/{accommodation_type.id}"
                if accommodation_type
                else f"/my/accommodation-types/new?property_id={prop.id}"
            )
            if return_wizard:
                error_path += f"{'&' if '?' in error_path else '?'}return_wizard=1"
        if (
            not prop
            or not name
            or capacity is None
            or capacity < 1
            or bedroom_count is None
            or bedroom_count < 0
            or bathroom_count is None
            or bathroom_count < 0
            or area is None
            or area < 0
            or (price_raw not in (None, "") and (price is None or price < 0))
            or (
                not accommodation_type
                and prop.property_type == "hotel"
                and (quantity is None or quantity < 1)
            )
            or (
                return_wizard
                and (
                    prop.property_type != "hotel"
                    or prop.setup_state != "draft"
                )
            )
        ):
            return self._redirect(error_path, "error")
        # Los archivados también ocupan el nombre.
        if (
            request.env["pms.accommodation.type"]
            .sudo()
            .with_context(active_test=False)
            .search_count(
                [
                    ("property_id", "=", prop.id),
                    ("name", "=", name),
                    ("id", "!=", type_id or 0),
                ]
            )
        ):
            return self._redirect(error_path, "error")
        product = False
        if price is not None:
            product = request.env.ref(
                "pms_sale.product_product_reservation", raise_if_not_found=False
            )
            if not product:
                return self._redirect(error_path, "error")
        amenity_ids = [
            _to_int(value)
            for value in request.httprequest.form.getlist("amenity_ids")
        ]
        amenities = request.env["pms.amenity"].sudo().search(
            [("active", "=", True), ("id", "in", amenity_ids)]
        )
        if accommodation_type:
            return self._accommodation_type_update(
                accommodation_type,
                {
                    "name": name,
                    "capacity": capacity,
                    "bedroom_count": bedroom_count,
                    "bathroom_count": bathroom_count,
                    "area": area,
                    "price": price or 0.0,
                    "has_custom_price": price is not None,
                    "amenity_ids": [(6, 0, amenities.ids)],
                },
                product,
                (post.get("reservation_name") or "").strip() or f"Tarifa {name}",
                error_path,
                return_wizard,
            )
        room_type = False
        if prop.property_type == "hotel":
            room_type = request.env.ref(
                "pms_base.pms_room_type_bed", raise_if_not_found=False
            )
            if not room_type:
                return self._redirect(error_path, "error")
        accommodation_type = request.env["pms.accommodation.type"].sudo().create(
            {
                "name": name,
                "property_id": prop.id,
                "capacity": capacity,
                "bedroom_count": bedroom_count,
                "bathroom_count": bathroom_count,
                "area": area,
                "price": price or 0.0,
                "has_custom_price": price is not None,
                "amenity_ids": [(6, 0, amenities.ids)],
            }
        )
        if room_type:
            rooms = request.env["pms.room"].sudo()
            existing_names = set(
                rooms.with_context(active_test=False)
                .search([("property_id", "=", prop.id)])
                .mapped("name")
            )
            room_values = []
            room_number = 1
            while len(room_values) < quantity:
                room_name = f"{name} {room_number}"
                if room_name not in existing_names:
                    existing_names.add(room_name)
                    room_values.append(
                        {
                            "name": room_name,
                            "property_id": prop.id,
                            "type_id": room_type.id,
                            "accommodation_type_id": accommodation_type.id,
                            "capacity": capacity,
                            "area": area,
                            "amenity_ids": [(6, 0, amenities.ids)],
                        }
                    )
                room_number += 1
            rooms.create(room_values)
        if price is not None:
            request.env["pms.property.reservation"].sudo().create(
                {
                    "name": (post.get("reservation_name") or "").strip()
                    or f"Tarifa {name}",
                    "product_id": product.id,
                    "property_id": prop.id,
                    "accommodation_type_id": accommodation_type.id,
                    "currency_id": accommodation_type.currency_id.id,
                    "price": price,
                }
            )
        if return_wizard:
            inventory_index = WIZARD_STEPS.index("inventory")
            current_index = WIZARD_STEPS.index(
                prop.setup_step or WIZARD_STEPS[0]
            )
            if current_index < inventory_index:
                prop.sudo().write({"setup_step": "inventory"})
            return request.redirect(self._wizard_path(prop, "inventory"))
        return self._redirect(
            f"/my/accommodation-types?property_id={prop.id}", "created"
        )

    def _accommodation_type_update(
        self, accommodation_type, vals, product, rate_name, error_path, return_wizard
    ):
        """Guarda un tipo existente (con sudo y ya validado), su tarifa y sus
        habitaciones."""
        prop = accommodation_type.property_id
        rates = self._accommodation_type_rates(accommodation_type)
        if vals["has_custom_price"]:
            rate_vals = {
                "name": rate_name,
                "product_id": product.id,
                "property_id": prop.id,
                "accommodation_type_id": accommodation_type.id,
                "currency_id": accommodation_type.currency_id.id,
                "price": vals["price"],
            }
            if rates:
                rates[0].write(rate_vals)
            else:
                rates.create(rate_vals)
        elif rates:
            if request.env["pms.reservation"].sudo().search_count(
                [("reservation_type_id", "in", rates.ids)]
            ):
                return self._redirect(error_path, "rate_in_use")
            rates.unlink()
        accommodation_type.write(vals)
        # Las habitaciones heredan estos datos de su tipo, igual que al crearlas.
        accommodation_type.with_context(active_test=False).room_ids.write(
            {key: vals[key] for key in ("capacity", "area", "amenity_ids")}
        )
        if return_wizard:
            return request.redirect(self._wizard_path(prop, "inventory"))
        return self._redirect(
            f"/my/accommodation-types?property_id={prop.id}", "saved"
        )

    # ---------------------------------------------------------------- ofertas
    @http.route("/my/offers", type="http", auth="user", website=True)
    def offers(self, property_id=0, **kw):
        if not request.env.user.has_group(GROUP):
            return request.not_found()
        properties = self._provider_properties()
        property_id = _to_int(property_id)
        prop = properties.filtered(lambda item: item.id == property_id)[:1]
        domain = [("property_id", "in", properties.ids)]
        if prop:
            domain.append(("property_id", "=", prop.id))
        offers = request.env["pms.reservation.offer"].search(
            domain, order="date_start desc, id desc"
        )
        return request.render(
            "pms_website_portal.page_offers",
            self._values(
                "offers",
                "Ofertas de reservas",
                offers=offers,
                properties=properties,
                filter_property=prop.id if prop else 0,
            ),
        )

    @http.route("/my/offers/new", type="http", auth="user", website=True)
    def offer_new(self, property_id=0, **kw):
        if not request.env.user.has_group(GROUP):
            return request.not_found()
        properties = self._provider_properties()
        property_id = _to_int(property_id)
        prop = properties.filtered(lambda item: item.id == property_id)[:1]
        if property_id and not prop:
            return request.not_found()
        return self._render_offer_wizard(
            1,
            {"property_id": prop.id if prop else 0},
        )

    def _render_offer_wizard(self, step, state, error=False):
        properties = self._provider_properties()
        property_id = _to_int(state.get("property_id"))
        prop = properties.filtered(lambda item: item.id == property_id)[:1]
        accommodation_types = request.env["pms.accommodation.type"].sudo().search(
            [("property_id", "=", prop.id)] if prop else [("id", "=", 0)],
            order="sequence, name",
        )
        selected_accommodation_type = accommodation_types.filtered(
            lambda item: item.id
            == _to_int(state.get("accommodation_type_id"))
        )[:1]
        values = self._values(
            "offers",
            "Nueva oferta",
            ts_fullscreen=True,
            wizard_step=step,
            wizard_state=state,
            property=prop,
            properties=properties,
            accommodation_types=accommodation_types,
            selected_accommodation_type=selected_accommodation_type,
        )
        if error:
            values["ts_msg"] = FLASH["error"]
        return request.render("pms_website_portal.page_offer_wizard", values)

    def _offer_wizard_target(self, post):
        property_id = _to_int(post.get("property_id"))
        prop = self._provider_properties().filtered(
            lambda item: item.id == property_id
        )[:1]
        if not prop:
            return None
        name = (post.get("name") or "").strip()
        target_type = (
            "accommodation_type"
            if prop.property_type == "hotel"
            else "property"
        )
        accommodation_type_id = _to_int(post.get("accommodation_type_id"))
        accommodation_type = (
            request.env["pms.accommodation.type"]
            .sudo()
            .browse(accommodation_type_id)
            .exists()
            if accommodation_type_id
            else request.env["pms.accommodation.type"]
        )
        if (
            not name
            or post.get("target_type") != target_type
            or (
                target_type == "accommodation_type"
                and (
                    not accommodation_type
                    or accommodation_type.property_id != prop
                )
            )
            or (target_type == "property" and accommodation_type)
        ):
            return None
        return {
            "name": name,
            "property_id": prop.id,
            "target_type": target_type,
            "accommodation_type_id": accommodation_type.id or False,
        }

    @http.route(
        "/my/offers/wizard/discount",
        type="http",
        auth="user",
        website=True,
        methods=["POST"],
    )
    def offer_wizard_discount(self, **post):
        if not request.env.user.has_group(GROUP):
            return request.not_found()
        state = self._offer_wizard_target(post)
        if not state:
            return self._redirect("/my/offers", "error")
        return self._render_offer_wizard(2, state)

    @http.route(
        "/my/offers/wizard/back",
        type="http",
        auth="user",
        website=True,
        methods=["POST"],
    )
    def offer_wizard_back(self, **post):
        if not request.env.user.has_group(GROUP):
            return request.not_found()
        state = self._offer_wizard_target(post)
        if not state:
            return self._redirect("/my/offers", "error")
        try:
            step = int(post.get("back_step", "1"))
        except ValueError:
            return request.not_found()
        if step not in (1, 2):
            return request.not_found()
        state.update(post)
        return self._render_offer_wizard(step, state)

    @http.route(
        "/my/offers/wizard/requirements",
        type="http",
        auth="user",
        website=True,
        methods=["POST"],
    )
    def offer_wizard_requirements(self, **post):
        if not request.env.user.has_group(GROUP):
            return request.not_found()
        state = self._offer_wizard_target(post)
        if not state:
            return self._redirect("/my/offers", "error")
        try:
            date_start = fields.Date.to_date(post.get("date_start"))
            date_end = fields.Date.to_date(post.get("date_end"))
        except (TypeError, ValueError):
            date_start = date_end = None
        discount_value = _to_float(post.get("discount_value"))
        audience = post.get("audience")
        discount_type = post.get("discount_type")
        if (
            not date_start
            or not date_end
            or date_end < date_start
            or audience not in ("affiliates", "all")
            or discount_type not in ("percentage", "fixed", "free_days")
            or discount_value is None
            or discount_value <= 0
            or (discount_type == "percentage" and discount_value > 100)
            or (
                discount_type == "free_days"
                and not discount_value.is_integer()
            )
        ):
            return self._render_offer_wizard(2, post, error=True)
        state.update(
            {
                "date_start": date_start.isoformat(),
                "date_end": date_end.isoformat(),
                "audience": audience,
                "discount_type": discount_type,
                "discount_value": discount_value,
            }
        )
        return self._render_offer_wizard(3, state)

    @http.route("/my/offers/<int:offer_id>", type="http", auth="user", website=True)
    def offer_edit(self, offer_id, **kw):
        if not request.env.user.has_group(GROUP):
            return request.not_found()
        offer = self._own("pms.reservation.offer", offer_id)
        if not offer:
            return request.not_found()
        return self._render_offer_form(
            self._provider_properties(), offer.property_id, offer
        )

    def _render_offer_form(self, properties, prop, offer):
        accommodation_types = request.env["pms.accommodation.type"].sudo().search(
            [("property_id", "=", prop.id)] if prop else [("id", "=", 0)],
            order="sequence, name",
        )
        return request.render(
            "pms_website_portal.page_offer_form",
            self._values(
                "offers",
                "Editar oferta" if offer else "Nueva oferta",
                offer=offer,
                properties=properties,
                property=prop,
                accommodation_types=accommodation_types,
            ),
        )

    @http.route(
        "/my/offers/save",
        type="http",
        auth="user",
        website=True,
        methods=["POST"],
    )
    def offer_save(self, **post):
        if not request.env.user.has_group(GROUP):
            return request.not_found()
        offer_id = _to_int(post.get("offer_id"))
        offer = (
            self._own("pms.reservation.offer", offer_id, "write")
            if offer_id
            else None
        )
        if offer_id and not offer:
            return request.not_found()
        property_id = _to_int(post.get("property_id"))
        prop = self._provider_properties().filtered(
            lambda item: item.id == property_id
        )[:1]
        accommodation_type_id = _to_int(post.get("accommodation_type_id"))
        accommodation_type = (
            request.env["pms.accommodation.type"]
            .sudo()
            .browse(accommodation_type_id)
            .exists()
            if accommodation_type_id
            else request.env["pms.accommodation.type"]
        )
        discount_value = _to_float(post.get("discount_value"))
        requirement_value = _to_float(post.get("requirement_value"))
        name = (post.get("name") or "").strip()
        date_start = post.get("date_start")
        date_end = post.get("date_end")
        target_type = post.get("target_type")
        audience = post.get("audience")
        discount_type = post.get("discount_type")
        requirement_type = post.get("requirement_type")
        try:
            date_start = fields.Date.to_date(date_start)
            date_end = fields.Date.to_date(date_end)
        except (TypeError, ValueError):
            return self._redirect("/my/offers", "error")
        if (
            not prop
            or not name
            or not date_start
            or not date_end
            or target_type not in ("property", "accommodation_type")
            or audience not in ("affiliates", "all")
            or discount_type not in ("percentage", "fixed", "free_days")
            or requirement_type not in ("days", "people", "minimum_amount")
            or discount_value is None
            or requirement_value is None
            or (
                target_type == "accommodation_type"
                and (
                    not accommodation_type
                    or accommodation_type.property_id != prop
                )
            )
            or (target_type == "property" and accommodation_type)
            or (offer and offer.property_id != prop)
        ):
            if post.get("wizard") == "1" and prop:
                return self._render_offer_wizard(3, post, error=True)
            return self._redirect("/my/offers", "error")
        if (
            post.get("wizard") == "1"
            and (
                requirement_value <= 0
                or (
                    requirement_type in ("days", "people")
                    and not requirement_value.is_integer()
                )
            )
        ):
            return self._render_offer_wizard(3, post, error=True)
        vals = {
            "name": name,
            "property_id": prop.id,
            "target_type": target_type,
            "accommodation_type_id": accommodation_type.id or False,
            "date_start": date_start,
            "date_end": date_end,
            "audience": audience,
            "discount_type": discount_type,
            "discount_value": discount_value,
            "requirement_type": requirement_type,
            "requirement_value": requirement_value,
        }
        try:
            if offer:
                offer.write(vals)
                return self._redirect(f"/my/offers/{offer.id}", "saved")
            offer = request.env["pms.reservation.offer"].create(vals)
        except ValidationError:
            if post.get("wizard") == "1":
                return self._render_offer_wizard(3, post, error=True)
            return self._redirect("/my/offers", "error")
        return self._redirect(f"/my/offers/{offer.id}", "created")

    @http.route(
        "/my/offers/<int:offer_id>/delete",
        type="http",
        auth="user",
        website=True,
        methods=["POST"],
    )
    def offer_delete(self, offer_id, **post):
        if not request.env.user.has_group(GROUP):
            return request.not_found()
        offer = self._own("pms.reservation.offer", offer_id, "unlink")
        if not offer:
            return request.not_found()
        offer.unlink()
        return self._redirect("/my/offers", "saved")

    @http.route("/my/rooms", type="http", auth="user", website=True)
    def rooms(self, property_id=0, **kw):
        if not _is_provider():
            return request.not_found()
        properties = self._provider_properties()
        domain = [("property_id", "in", properties.ids)]
        property_id = _to_int(property_id)
        prop = properties.filtered(lambda item: item.id == property_id)[:1]
        if prop:
            domain.append(("property_id", "=", property_id))
        rooms = request.env["pms.room"].search(domain, limit=200)
        return request.render(
            "pms_website_portal.page_rooms",
            self._values(
                "rooms", "Habitaciones", rooms=rooms,
                properties=properties,
                filter_property=prop.id if prop else 0,
            ),
        )

    @http.route("/my/rooms/new", type="http", auth="user", website=True)
    def room_new(self, **kw):
        if not _is_provider():
            return request.not_found()
        properties = self._provider_properties()
        property_id = _to_int(kw.get("property_id"))
        prop = properties.filtered(lambda item: item.id == property_id)[:1]
        accommodation_types = request.env["pms.accommodation.type"].sudo().search(
            [("property_id", "=", prop.id)] if prop else [("id", "=", 0)]
        )
        selected_type_id = _to_int(kw.get("accommodation_type_id"))
        selected_type = accommodation_types.filtered(
            lambda item: item.id == selected_type_id
        )[:1]
        return request.render(
            "pms_website_portal.page_room_form",
            self._values(
                "rooms", "Nueva habitación", room=None,
                properties=properties,
                accommodation_types=accommodation_types,
                selected_accommodation_type=selected_type,
                property=prop,
            ),
        )

    @http.route("/my/rooms/<int:room_id>", type="http", auth="user", website=True)
    def room_edit(self, room_id, **kw):
        room = self._own("pms.room", room_id) if _is_provider() else None
        if not room:
            return request.not_found()
        env = request.env
        properties = self._provider_properties()
        return request.render(
            "pms_website_portal.page_room_form",
            self._values(
                "rooms", room.name, room=room,
                properties=properties,
                accommodation_types=env["pms.accommodation.type"].sudo().search(
                    [("property_id", "=", room.property_id.id)]
                ),
                property=room.property_id,
            ),
        )

    @http.route("/my/rooms/save", type="http", auth="user", website=True, methods=["POST"])
    def room_save(self, room_id=0, **post):
        if not _is_provider():
            return request.not_found()
        name = (post.get("name") or "").strip()
        prop = self._own("pms.property", _to_int(post.get("property_id")))
        accommodation_type = request.env["pms.accommodation.type"].sudo().browse(
            _to_int(post.get("accommodation_type_id"))
        ).exists()
        if (
            not name
            or not prop
            or (
                accommodation_type
                and accommodation_type.property_id != prop
            )
            or (prop.property_type == "hotel" and not accommodation_type)
        ):
            return self._redirect("/my/rooms", "error")
        vals = {
            "name": name,
            "property_id": prop.id,
            "accommodation_type_id": accommodation_type.id or False,
            "capacity": accommodation_type.capacity
            if accommodation_type
            else _to_int(post.get("capacity")),
            "area": accommodation_type.area
            if accommodation_type
            else _to_float(post.get("area")),
            "amenity_ids": [(6, 0, accommodation_type.amenity_ids.ids)]
            if accommodation_type
            else False,
        }
        if vals["amenity_ids"] is False:
            vals.pop("amenity_ids")
        if any(value is None for value in vals.values()) or vals["capacity"] < 0:
            return self._redirect("/my/rooms", "error")
        room_id = _to_int(room_id)
        if room_id:
            room = self._own("pms.room", room_id, "write")
            if not room:
                return request.not_found()
            room.sudo().write(vals)
            return self._redirect(f"/my/rooms/{room.id}", "saved")
        # El tipo de espacio es obligatorio en el modelo, pero el panel no lo pide.
        room_type = request.env.ref(
            "pms_base.pms_room_type_bed", raise_if_not_found=False
        )
        if not room_type:
            return self._redirect("/my/rooms", "error")
        vals["type_id"] = room_type.id
        room = request.env["pms.room"].sudo().create(vals)
        return self._redirect(f"/my/rooms/{room.id}", "created")

    # ---------------------------------------------------------------- reservas
    @http.route("/my/reservations", type="http", auth="user", website=True)
    def reservations(self, stage=0, q="", **kw):
        if not _is_provider():
            return request.not_found()
        env = request.env
        domain = []
        stage = _to_int(stage)
        if stage:
            domain.append(("stage_id", "=", stage))
        if q:
            domain.append(("name", "ilike", q))
        return request.render(
            "pms_website_portal.page_reservations",
            self._values(
                "reservations", "Administrar reservas",
                reservations=env["pms.reservation"].search(domain, limit=100),
                stages=env["pms.stage"].search([("stage_type", "=", "reservation")]),
                filter_stage=stage, q=q,
            ),
        )

    @http.route("/my/reservations/<int:reservation_id>", type="http", auth="user", website=True)
    def reservation(self, reservation_id, **kw):
        res = self._own("pms.reservation", reservation_id) if _is_provider() else None
        if not res:
            return request.not_found()
        return request.render(
            "pms_website_portal.page_reservation",
            self._values("reservations", res.name, res=res, actions=RESERVATION_ACTIONS),
        )

    @http.route(
        "/my/reservations/<int:reservation_id>/<string:action>",
        type="http", auth="user", website=True, methods=["POST"],
    )
    def reservation_action(self, reservation_id, action, **post):
        res = self._own("pms.reservation", reservation_id, "write") if _is_provider() else None
        if not res or action not in RESERVATION_ACTIONS:
            return request.not_found()
        getattr(res.sudo(), RESERVATION_ACTIONS[action][0])()
        return self._redirect(f"/my/reservations/{res.id}", "saved")
