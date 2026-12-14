from datetime import datetime, timedelta

from freezegun import freeze_time
from psycopg2 import IntegrityError

from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import TransactionCase, new_test_user, tagged
from odoo.tools import mute_logger


@tagged("post_install", "-at_install")
class TestReservation(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env = cls.env(context=dict(cls.env.context, tracking_disable=True))
        cls.host = new_test_user(
            cls.env, login="host", groups="base.group_user,restaurant_reservation.group_restaurant_user"
        )
        Table = cls.env["restaurant.table"]
        cls.table_2 = Table.create({"name": "Test T2", "capacity": 2, "sequence": 1})
        cls.table_4 = Table.create({"name": "Test T4", "capacity": 4, "sequence": 2})
        cls.table_8 = Table.create({"name": "Test T8", "capacity": 8, "sequence": 3})
        # Keep the tests independent from demo tables.
        Table.search([("id", "not in", (cls.table_2 | cls.table_4 | cls.table_8).ids)]).active = False

        cls.customer = cls.env["res.partner"].create({"name": "Amira", "email": "amira@example.com"})
        cls.slot = datetime(2030, 6, 1, 19, 0)

    def _reserve(self, guests=2, table=None, start=None, **vals):
        return (
            self.env["restaurant.reservation"]
            .with_user(self.host)
            .create(
                {
                    "partner_id": self.customer.id,
                    "date_start": start or self.slot,
                    "guest_count": guests,
                    "table_id": table.id if table else False,
                    **vals,
                }
            )
        )

    # ------------------------------------------------------------------
    # Basics
    # ------------------------------------------------------------------
    def test_reference_and_end_date(self):
        reservation = self._reserve(duration=1.5)
        self.assertTrue(reservation.name.startswith("RES/"))
        self.assertEqual(reservation.date_end, self.slot + timedelta(hours=1, minutes=30))

    def test_guest_count_must_be_positive(self):
        with self.assertRaises(IntegrityError), mute_logger("odoo.sql_db"), self.env.cr.savepoint():
            self._reserve(guests=0)

    def test_table_capacity_is_enforced(self):
        with self.assertRaises(ValidationError):
            self._reserve(guests=5, table=self.table_4)

    # ------------------------------------------------------------------
    # Double booking
    # ------------------------------------------------------------------
    def test_overlapping_reservation_is_refused(self):
        self._reserve(table=self.table_4)
        with self.assertRaises(ValidationError):
            self._reserve(table=self.table_4, start=self.slot + timedelta(hours=1))

    def test_back_to_back_reservations_are_allowed(self):
        self._reserve(table=self.table_4)  # 19:00 -> 21:00
        second = self._reserve(table=self.table_4, start=self.slot + timedelta(hours=2))
        self.assertEqual(second.table_id, self.table_4)

    def test_cancelled_reservation_frees_the_table(self):
        first = self._reserve(table=self.table_4)
        first.action_cancel(reason="Customer called")
        second = self._reserve(table=self.table_4)
        self.assertEqual(second.table_id, self.table_4)
        self.assertEqual(first.cancel_reason, "Customer called")

    def test_reset_to_draft_checks_availability_again(self):
        first = self._reserve(table=self.table_4)
        first.action_cancel()
        self._reserve(table=self.table_4)
        with self.assertRaises(ValidationError):
            first.action_draft()

    # ------------------------------------------------------------------
    # Table assignment
    # ------------------------------------------------------------------
    def test_confirm_assigns_smallest_free_table(self):
        couple = self._reserve(guests=2)
        couple.action_confirm()
        self.assertEqual(couple.table_id, self.table_2)
        self.assertEqual(couple.state, "confirmed")

        second_couple = self._reserve(guests=2)
        second_couple.action_confirm()
        self.assertEqual(second_couple.table_id, self.table_4, "T2 is taken, next smallest is T4")

    def test_no_table_available(self):
        self._reserve(guests=8, table=self.table_8)
        big_group = self._reserve(guests=6)
        with self.assertRaises(UserError):
            big_group.action_confirm()
        self.assertEqual(big_group.state, "draft")

    # ------------------------------------------------------------------
    # Workflow
    # ------------------------------------------------------------------
    def test_full_workflow(self):
        reservation = self._reserve(table=self.table_4)
        reservation.action_confirm()
        reservation.action_seat()
        self.assertTrue(self.table_4.is_occupied)
        self.assertIn(self.table_4, self.env["restaurant.table"].search([("is_occupied", "=", True)]))
        reservation.action_done()
        self.assertEqual(reservation.state, "done")
        self.assertFalse(self.table_4.is_occupied)

    def test_invalid_transitions(self):
        reservation = self._reserve(table=self.table_4)
        with self.assertRaises(UserError):
            reservation.action_seat()
        with self.assertRaises(UserError):
            reservation.action_done()
        reservation.action_confirm()
        with self.assertRaises(UserError):
            reservation.action_confirm()

    def test_confirmation_email_is_sent(self):
        reservation = self._reserve(table=self.table_4)
        reservation.action_confirm()
        message = reservation.message_ids.filtered(lambda m: "is confirmed" in (m.body or ""))
        self.assertTrue(message, "The confirmation e-mail must be posted in the chatter")
        self.assertIn(self.customer, message.partner_ids)

    def test_cancel_wizard(self):
        reservation = self._reserve(table=self.table_4)
        action = reservation.action_open_cancel_wizard()
        wizard = (
            self.env[action["res_model"]]
            .with_user(self.host)
            .with_context(action["context"])
            .create({"reason": "restaurant", "details": "Private event"})
        )
        wizard.action_confirm_cancel()
        self.assertEqual(reservation.state, "cancelled")
        self.assertIn("Private event", reservation.cancel_reason)

    def test_cron_marks_no_shows(self):
        late = self._reserve(table=self.table_4)
        late.action_confirm()
        on_time = self._reserve(table=self.table_8)
        on_time.action_confirm()
        on_time.action_seat()
        with freeze_time(self.slot + timedelta(minutes=45)):
            self.env["restaurant.reservation"]._cron_mark_no_show()
        self.assertEqual(late.state, "no_show")
        self.assertEqual(on_time.state, "seated")

    # ------------------------------------------------------------------
    # Security & report
    # ------------------------------------------------------------------
    def test_host_cannot_manage_tables_or_delete(self):
        with self.assertRaises(AccessError):
            self.env["restaurant.table"].with_user(self.host).create({"name": "Nope", "capacity": 2})
        reservation = self._reserve()
        with self.assertRaises(AccessError):
            reservation.with_user(self.host).unlink()

    def test_confirmation_report_renders(self):
        reservation = self._reserve(table=self.table_4, note="Window seat please")
        html, _report_type = self.env["ir.actions.report"]._render_qweb_html(
            "restaurant_reservation.action_report_reservation", reservation.ids
        )
        html = html.decode()
        self.assertIn(reservation.name, html)
        self.assertIn("Window seat please", html)
