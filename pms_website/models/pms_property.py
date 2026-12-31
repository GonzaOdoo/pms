# Copyright (c) 2021 Gray Matter Logic
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
from urllib.parse import urlencode

from markupsafe import Markup

from odoo import api, fields, models
from odoo.exceptions import UserError
from odoo.tools import plaintext2html
from odoo.tools.translate import html_translate


class PmsProperty(models.Model):
    _name = "pms.property"
    _inherit = ["pms.property", "website.published.mixin", "website.multi.mixin"]

    approval_state = fields.Selection(
        [
            ("pending", "Por aprobar"),
            ("rejected", "Rechazadas"),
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
    # Solo usuarios internos: cualquier usuario del portal puede leer propiedades.
    # El panel se lo muestra a la mutual dueña.
    rejection_reason = fields.Text(
        string="Motivo del rechazo", copy=False, groups="base.group_user"
    )

    @api.depends(
        "setup_state", "is_published", "published_date", "rejection_reason"
    )
    def _compute_approval_state(self):
        for pms_property in self:
            if pms_property.setup_state != "ready":
                pms_property.approval_state = "draft"
            elif pms_property.is_published:
                pms_property.approval_state = "published"
            elif pms_property.published_date:
                # Ya se aprobó alguna vez y después se despublicó.
                pms_property.approval_state = "paused"
            elif pms_property.rejection_reason:
                pms_property.approval_state = "rejected"
            else:
                pms_property.approval_state = "pending"

    def action_approve(self):
        self.check_access("write")
        self.filtered(
            lambda pms_property: pms_property.approval_state in ("pending", "rejected")
        ).write({"is_published": True, "rejection_reason": False})

    def action_open_reject_wizard(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": self.env._("Rechazar propiedad"),
            "res_model": "pms.property.reject",
            "view_mode": "form",
            "target": "new",
            "context": {"default_property_id": self.id},
        }

    def _reject(self, reason):
        """Rechaza la propiedad y le avisa a la mutual por correo.

        El aviso se publica en el chatter para que quede en el historial.
        """
        self.ensure_one()
        self.check_access("write")
        reason = (reason or "").strip()
        if not reason:
            raise UserError(self.env._("Indicá el motivo del rechazo."))
        if self.approval_state != "pending":
            raise UserError(
                self.env._("Solo se pueden rechazar propiedades por aprobar.")
            )
        self.rejection_reason = reason
        body = Markup("<p>%s</p>%s<p>%s</p>") % (
            self.env._(
                "Revisamos la propiedad %s y necesita correcciones antes de "
                "publicarse. Motivo:",
                self.name,
            ),
            Markup(plaintext2html(reason)),
            self.env._(
                "Cuando esté corregida, volvé a enviarla para aprobación desde "
                "tu panel."
            ),
        )
        url = self._get_owner_panel_url()
        if url:
            body += Markup('<p><a href="%s">%s</a></p>') % (
                url,
                self.env._("Ver la propiedad en el panel"),
            )
        self.message_post(
            body=body,
            subject=self.env._("Tu propiedad %s necesita correcciones", self.name),
            message_type="comment",
            subtype_xmlid="mail.mt_comment",
            partner_ids=self.owner_id.ids,
        )

    def _get_owner_panel_url(self):
        """URL donde la mutual edita la propiedad (la define el panel)."""
        return False

    def _resubmit_for_approval(self, author):
        """Vuelve a poner una propiedad rechazada en la cola del operador."""
        self.ensure_one()
        self.rejection_reason = False
        self.message_post(
            body=self.env._("La mutual volvió a enviar la propiedad para aprobación."),
            author_id=author.id,
            subtype_xmlid="mail.mt_note",
        )

    def _compute_website_url(self):
        for pms_property in self:
            if pms_property.id:
                pms_property.website_url = (
                    f"/property/{self.env['ir.http']._slug(pms_property)}"
                )

    def google_map_link(self, embed=False):
        """Google Maps on the address of the property, False without an address."""
        partner = self.sudo().partner_id
        parts = [partner.street, partner.city, partner.state_id.name]
        if not any(parts):
            return False
        parts.append(partner.country_id.name)
        params = {"q": ", ".join(part for part in parts if part)}
        if embed:
            params.update({"z": 15 if partner.street else 12, "output": "embed"})
        return "https://maps.google.com/maps?" + urlencode(params)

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
