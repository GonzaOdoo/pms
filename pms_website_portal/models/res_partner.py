from odoo import Command, api, fields, models
from odoo.exceptions import AccessError, UserError

PROVIDER_GROUP = "pms_website_portal.group_provider"


class ResPartner(models.Model):
    _inherit = "res.partner"

    is_house_provider = fields.Boolean(
        string="Es mutual",
        default=False,
        help="Identifica a las mutuales que ofrecen alojamientos.",
    )
    mutual_access_state = fields.Selection(
        [
            ("none", "Sin acceso"),
            ("invited", "Invitada"),
            ("active", "Activa"),
        ],
        string="Acceso al panel",
        compute="_compute_mutual_access_state",
        compute_sudo=True,
    )

    @api.depends("user_ids.active", "user_ids.all_group_ids", "user_ids.login_date")
    def _compute_mutual_access_state(self):
        group = self.env.ref(PROVIDER_GROUP)
        for partner in self:
            users = partner.user_ids.filtered(
                lambda user: user.active and group in user.all_group_ids
            )
            if not users:
                partner.mutual_access_state = "none"
            elif any(user.login_date for user in users):
                partner.mutual_access_state = "active"
            else:
                partner.mutual_access_state = "invited"

    def _get_mutual_portal_line(self):
        """Línea del asistente estándar de portal para este contacto.

        Los botones se pueden llamar por RPC: el permiso se valida acá, antes de
        cualquier sudo, para que un usuario del portal no se dé acceso solo.
        """
        self.ensure_one()
        if not self.env.user.has_group("base.group_partner_manager"):
            raise AccessError(
                self.env._("No tenés permiso para administrar el acceso de mutuales.")
            )
        self.check_access("write")
        wizard = self.env["portal.wizard"].create(
            {"partner_ids": [Command.set(self.ids)]}
        )
        return wizard.user_ids

    def _mutual_access_notification(self, message):
        return {
            "type": "ir.actions.client",
            "tag": "display_notification",
            "params": {
                "type": "success",
                "message": message,
                "next": {"type": "ir.actions.act_window_close"},
            },
        }

    def action_grant_mutual_access(self):
        line = self._get_mutual_portal_line()
        if self.is_property or self.parent_id or self.mutual_id:
            raise UserError(
                self.env._(
                    "El acceso se da al contacto principal de la mutual, no a una "
                    "propiedad, un contacto secundario ni un afiliado."
                )
            )
        if line.is_internal:
            raise UserError(
                self.env._("Este contacto pertenece a un usuario interno de Odoo.")
            )
        if line.is_portal:
            # Ya entra al portal: solo le falta el permiso del panel.
            message = self.env._("%s ya puede usar el panel de mutuales.", self.name)
        else:
            line.action_grant_access()
            message = self.env._("Se envió la invitación a %s.", self.email)
        # Se busca en lugar de usar user_ids, que puede estar en caché sin el
        # usuario recién creado.
        user = self.env["res.users"].sudo().search(
            [("partner_id", "=", self.id)], limit=1
        )
        user.write(
            {"group_ids": [Command.link(self.env.ref(PROVIDER_GROUP).id)]}
        )
        self.is_house_provider = True
        return self._mutual_access_notification(message)

    def action_resend_mutual_invitation(self):
        self._get_mutual_portal_line().action_invite_again()
        return self._mutual_access_notification(
            self.env._("Se envió la invitación a %s.", self.email)
        )

    def action_revoke_mutual_access(self):
        line = self._get_mutual_portal_line()
        user = line.user_id
        # Archiva al usuario; el contacto sigue marcado como mutual.
        line.action_revoke_access()
        user.sudo().write(
            {"group_ids": [Command.unlink(self.env.ref(PROVIDER_GROUP).id)]}
        )
        return self._mutual_access_notification(
            self.env._("Se quitó el acceso de %s.", self.name)
        )
