# Copyright (c) 2021 Gray Matter Logic
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
import werkzeug.urls

from odoo import api, fields, models
from odoo.tools.translate import html_translate


class PmsProperty(models.Model):
    _name = "pms.property"
    _inherit = ["pms.property", "website.published.mixin", "website.multi.mixin"]

    approval_state = fields.Selection(
        [
            ("pending", "Por aprobar"),
            ("draft", "En carga"),
            ("published", "Activas"),
            ("paused", "Pausadas"),
        ],
        string="Estado de aprobación",
        compute="_compute_approval_state",
        store=True,
        index=True,
        # Muestra todas las columnas del tablero, en este orden.
        group_expand=True,
    )

    @api.depends("setup_state", "is_published", "published_date")
    def _compute_approval_state(self):
        for pms_property in self:
            if pms_property.setup_state != "ready":
                pms_property.approval_state = "draft"
            elif pms_property.is_published:
                pms_property.approval_state = "published"
            elif pms_property.published_date:
                # Ya se aprobó alguna vez y después se despublicó.
                pms_property.approval_state = "paused"
            else:
                pms_property.approval_state = "pending"

    def action_approve(self):
        self.check_access("write")
        self.filtered(
            lambda pms_property: pms_property.approval_state == "pending"
        ).write({"is_published": True})

    def _compute_website_url(self):
        for pms_property in self:
            if pms_property.id:
                pms_property.website_url = (
                    f"/property/{self.env['ir.http']._slug(pms_property)}"
                )

    def google_map_link(self):
        property_partner = self.sudo().partner_id
        property_partner.geo_localize()
        params = {
            "q": (
                f"{property_partner.partner_latitude}"
                f", {property_partner.partner_longitude}"
            ),
            "z": 10,
        }
        return "https://maps.google.com/maps?" + werkzeug.urls.url_encode(params)

    property_category_ids = fields.Many2many(
        string="Categories",
        required=False,
        comodel_name="pms.website.category",
        relation="property_category_rel",
    )
    website_description1 = fields.Html(
        "Property Description",
        sanitize_attributes=False,
        translate=html_translate,
        sanitize_form=False,
    )
    website_description2 = fields.Html(
        "Property Description 2",
        sanitize_attributes=False,
        translate=html_translate,
        sanitize_form=False,
    )
