from odoo import SUPERUSER_ID, api


def migrate(cr, version):
    """Marca como mutual a los contactos que ya tenían acceso al panel."""
    env = api.Environment(cr, SUPERUSER_ID, {})
    group = env.ref("pms_website_portal.group_provider")
    users = env["res.users"].search(
        [("group_ids", "in", group.id), ("share", "=", True)]
    )
    users.partner_id.commercial_partner_id.is_house_provider = True
