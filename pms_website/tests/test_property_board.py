from odoo.exceptions import AccessError
from odoo.tests import new_test_user, tagged

from odoo.addons.pms_base.tests.common import PmsBaseCase


@tagged("post_install", "-at_install")
class TestPropertyBoard(PmsBaseCase):
    def test_approval_lifecycle(self):
        prop = self.property
        prop.write({"setup_state": "draft", "is_published": False})
        self.assertEqual(prop.approval_state, "draft")
        # Una propiedad sin terminar no se puede aprobar.
        prop.action_approve()
        self.assertFalse(prop.is_published)

        prop.setup_state = "ready"
        self.assertEqual(prop.approval_state, "pending")

        prop.action_approve()
        self.assertTrue(prop.is_published)
        self.assertEqual(prop.approval_state, "published")

        # Si se despublica no vuelve a la cola de pendientes.
        prop.is_published = False
        self.assertEqual(prop.approval_state, "paused")

    def test_board_shows_every_state_with_pending_first(self):
        groups = (
            self.env["pms.property"]
            .with_context(read_group_expand=True)
            .formatted_read_group([], ["approval_state"], ["__count"])
        )
        self.assertEqual(
            [group["approval_state"] for group in groups],
            ["pending", "draft", "published", "paused"],
        )

    def test_portal_user_cannot_approve(self):
        user = new_test_user(self.env, login="portal", groups="base.group_portal")
        self.property.write({"setup_state": "ready", "is_published": False})
        with self.assertRaises(AccessError):
            self.property.with_user(user).action_approve()
        self.assertFalse(self.property.is_published)

    def test_board_menu(self):
        menu = self.env.ref("pms_base.menu_board")
        self.assertEqual(
            menu.action, self.env.ref("pms_website.action_pms_property_board")
        )
        # Con submenús, Odoo mostraría un desplegable en lugar del tablero.
        self.assertFalse(menu.child_id)
