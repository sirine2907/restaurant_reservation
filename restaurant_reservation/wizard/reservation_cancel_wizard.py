from odoo import fields, models


class ReservationCancelWizard(models.TransientModel):
    _name = "restaurant.reservation.cancel.wizard"
    _description = "Cancel Reservations"

    reservation_ids = fields.Many2many("restaurant.reservation", string="Reservations", required=True)
    reason = fields.Selection(
        [
            ("customer", "Cancelled by the customer"),
            ("restaurant", "Restaurant closed / overbooked"),
            ("duplicate", "Duplicate booking"),
            ("other", "Other"),
        ],
        required=True,
        default="customer",
    )
    details = fields.Text()

    def action_confirm_cancel(self):
        self.ensure_one()
        reason = dict(self._fields["reason"]._description_selection(self.env))[self.reason]
        if self.details:
            reason = f"{reason} - {self.details}"
        self.reservation_ids.action_cancel(reason=reason)
        return {"type": "ir.actions.act_window_close"}
