from odoo.exceptions import AccessError, UserError
from odoo.tests import TransactionCase, new_test_user, tagged


@tagged("post_install", "-at_install")
class TestMutualAccess(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.group = cls.env.ref("pms_website_portal.group_provider")
        # Operador sin permisos para administrar usuarios.
        cls.operator = new_test_user(
            cls.env,
            login="operador_mutuales",
            groups="base.group_user,base.group_partner_manager",
        )
        cls.partner = cls.env["res.partner"].create(
            {"name": "Mutual Nueva", "is_company": True, "email": "nueva@example.com"}
        )

    def _users(self):
        self.env.invalidate_all()
        return (
            self.env["res.users"]
            .with_context(active_test=False)
            .search([("partner_id", "=", self.partner.id)])
        )

    def test_grant_resend_revoke_and_grant_again(self):
        partner = self.partner.with_user(self.operator)
        self.assertEqual(partner.mutual_access_state, "none")

        partner.action_grant_mutual_access()
        user = self._users()
        self.assertEqual(user.login, "nueva@example.com")
        self.assertTrue(user._is_portal())
        self.assertIn(self.group, user.group_ids)
        self.assertFalse(user.has_group("pms_base.group_pms_manager"))
        self.assertTrue(self.partner.is_house_provider)
        self.assertEqual(partner.mutual_access_state, "invited")

        partner.action_resend_mutual_invitation()

        partner.action_revoke_mutual_access()
        self.env.invalidate_all()
        self.assertFalse(user.active)
        self.assertNotIn(self.group, user.group_ids)
        self.assertTrue(self.partner.is_house_provider)
        self.assertEqual(partner.mutual_access_state, "none")

        partner.action_grant_mutual_access()
        self.assertEqual(self._users(), user)
        self.assertTrue(user.active)
        self.assertIn(self.group, user.group_ids)

    def test_existing_portal_user_only_gets_the_group(self):
        user = new_test_user(
            self.env, login="cliente_portal", groups="base.group_portal"
        )
        user.partner_id.with_user(self.operator).action_grant_mutual_access()
        self.assertIn(self.group, user.group_ids)

    def test_grant_is_rejected(self):
        partner = self.partner.with_user(self.operator)
        self.partner.email = False
        with self.assertRaises(UserError):
            partner.action_grant_mutual_access()
        self.operator.login = "nueva@example.com"
        self.partner.email = "nueva@example.com"
        with self.assertRaises(UserError):
            partner.action_grant_mutual_access()
        with self.assertRaises(UserError):
            self.operator.partner_id.with_user(
                self.operator
            ).action_grant_mutual_access()

    def test_portal_user_cannot_grant_access_to_itself(self):
        user = new_test_user(
            self.env, login="cliente_portal", groups="base.group_portal"
        )
        with self.assertRaises(AccessError):
            user.partner_id.with_user(user).action_grant_mutual_access()
        self.assertNotIn(self.group, user.group_ids)
