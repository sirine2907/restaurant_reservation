import logging
from datetime import timedelta

from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError
from odoo.tools import format_datetime

_logger = logging.getLogger(__name__)

# States in which a reservation keeps its table busy.
BLOCKING_STATES = ("draft", "confirmed", "seated")
NO_SHOW_DELAY = timedelta(minutes=30)


def _default_date_start():
    """Next full hour, so a new reservation is never created in the past."""
    now = fields.Datetime.now()
    return now.replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)


class RestaurantReservation(models.Model):
    _name = "restaurant.reservation"
    _description = "Table Reservation"
    _inherit = ["mail.thread", "mail.activity.mixin"]
    _order = "date_start desc, id desc"

    name = fields.Char(string="Reference", required=True, readonly=True, copy=False, default=lambda self: _("New"))
    partner_id = fields.Many2one("res.partner", string="Customer", required=True, tracking=True, index=True)
    phone = fields.Char(related="partner_id.phone", readonly=False)
    email = fields.Char(related="partner_id.email", readonly=False)
    date_start = fields.Datetime(
        string="Arrival", required=True, tracking=True, index=True, default=lambda self: _default_date_start()
    )
    duration = fields.Float(default=2.0, help="Expected duration in hours.")
    date_end = fields.Datetime(string="Expected End", compute="_compute_date_end", store=True, index=True)
    guest_count = fields.Integer(string="Guests", required=True, default=2, tracking=True)
    table_id = fields.Many2one(
        "restaurant.table",
        string="Table",
        tracking=True,
        index=True,
        domain="[('capacity', '>=', guest_count), ('company_id', '=', company_id)]",
    )
    area = fields.Selection(related="table_id.area", store=True)
    occasion = fields.Selection(
        [
            ("birthday", "Birthday"),
            ("anniversary", "Anniversary"),
            ("business", "Business"),
            ("other", "Other"),
        ]
    )
    note = fields.Text(string="Special Requests")
    state = fields.Selection(
        [
            ("draft", "Draft"),
            ("confirmed", "Confirmed"),
            ("seated", "Seated"),
            ("done", "Done"),
            ("cancelled", "Cancelled"),
            ("no_show", "No-show"),
        ],
        default="draft",
        required=True,
        tracking=True,
        index=True,
        copy=False,
        group_expand="_group_expand_states",
    )
    cancel_reason = fields.Text(readonly=True, copy=False)
    user_id = fields.Many2one("res.users", string="Responsible", default=lambda self: self.env.user, tracking=True)
    company_id = fields.Many2one("res.company", required=True, default=lambda self: self.env.company)
    color = fields.Integer(compute="_compute_color")
    arrival_display = fields.Char(string="Arrival (short)", compute="_compute_arrival_display")

    _sql_constraints = [
        ("guest_count_positive", "CHECK(guest_count > 0)", "A reservation needs at least one guest."),
        ("duration_positive", "CHECK(duration > 0)", "The duration must be positive."),
    ]

    # ------------------------------------------------------------------
    # ORM
    # ------------------------------------------------------------------
    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get("name", _("New")) == _("New"):
                vals["name"] = self.env["ir.sequence"].next_by_code("restaurant.reservation") or _("New")
        return super().create(vals_list)

    @api.depends("date_start", "duration")
    def _compute_date_end(self):
        for reservation in self:
            if reservation.date_start:
                reservation.date_end = reservation.date_start + timedelta(hours=reservation.duration or 0)
            else:
                reservation.date_end = False

    @api.depends("date_start")
    @api.depends_context("tz", "lang")
    def _compute_arrival_display(self):
        """Short localized arrival label for kanban cards, e.g. 'Tue 15 Dec, 20:00'."""
        for reservation in self:
            reservation.arrival_display = (
                format_datetime(self.env, reservation.date_start, dt_format="EEE d MMM, HH:mm")
                if reservation.date_start
                else False
            )

    @api.depends("state")
    def _compute_color(self):
        colors = {"draft": 0, "confirmed": 10, "seated": 4, "done": 7, "cancelled": 1, "no_show": 2}
        for reservation in self:
            reservation.color = colors.get(reservation.state, 0)

    @api.model
    def _group_expand_states(self, states, domain, order):
        """Always show the main workflow columns in the kanban view."""
        return ["draft", "confirmed", "seated", "done"]

    @api.depends("name", "partner_id", "guest_count")
    def _compute_display_name(self):
        for reservation in self:
            partner = reservation.partner_id.name or ""
            reservation.display_name = f"{reservation.name} - {partner} ({reservation.guest_count}p)"

    # ------------------------------------------------------------------
    # Constraints
    # ------------------------------------------------------------------
    @api.constrains("guest_count", "table_id")
    def _check_capacity(self):
        for reservation in self:
            table = reservation.table_id
            if table and reservation.guest_count > table.capacity:
                raise ValidationError(
                    _(
                        "Table %(table)s seats %(capacity)s guests, not %(guests)s.",
                        table=table.name,
                        capacity=table.capacity,
                        guests=reservation.guest_count,
                    )
                )

    @api.constrains("table_id", "date_start", "duration", "state")
    def _check_no_double_booking(self):
        for reservation in self.filtered(lambda r: r.table_id and r.state in BLOCKING_STATES):
            overlapping = self.search(reservation._overlap_domain(reservation.table_id), limit=1)
            if overlapping:
                raise ValidationError(
                    _(
                        "Table %(table)s is already booked by %(other)s from %(start)s to %(end)s.",
                        table=reservation.table_id.name,
                        other=overlapping.name,
                        start=format_datetime(self.env, overlapping.date_start, dt_format="short"),
                        end=format_datetime(self.env, overlapping.date_end, dt_format="short"),
                    )
                )

    def _overlap_domain(self, tables):
        """Reservations on ``tables`` whose time slot overlaps this one."""
        self.ensure_one()
        return [
            ("id", "!=", self.id),
            ("table_id", "in", tables.ids),
            ("state", "in", BLOCKING_STATES),
            ("date_start", "<", self.date_end),
            ("date_end", ">", self.date_start),
        ]

    # ------------------------------------------------------------------
    # Table assignment
    # ------------------------------------------------------------------
    def _find_available_table(self):
        """Smallest table that fits the party and is free for the whole slot."""
        self.ensure_one()
        candidates = self.env["restaurant.table"].search(
            [("capacity", ">=", self.guest_count), ("company_id", "=", self.company_id.id)],
            order="capacity, sequence, id",
        )
        if not candidates:
            return candidates
        busy = self.search(self._overlap_domain(candidates)).table_id
        return (candidates - busy)[:1]

    def action_assign_table(self):
        for reservation in self:
            table = reservation._find_available_table()
            if not table:
                raise UserError(
                    _(
                        "No free table for %(guests)s guests at %(date)s.",
                        guests=reservation.guest_count,
                        date=format_datetime(self.env, reservation.date_start, dt_format="short"),
                    )
                )
            reservation.table_id = table

    # ------------------------------------------------------------------
    # Workflow
    # ------------------------------------------------------------------
    def _check_state(self, allowed, action_label):
        wrong = self.filtered(lambda r: r.state not in allowed)
        if wrong:
            raise UserError(
                _(
                    "Cannot %(action)s reservation(s) %(names)s in their current state.",
                    action=action_label,
                    names=", ".join(wrong.mapped("name")),
                )
            )

    def action_confirm(self):
        self._check_state(("draft",), _("confirm"))
        self.filtered(lambda r: not r.table_id).action_assign_table()
        self.write({"state": "confirmed"})
        self._send_confirmation_email()
        return True

    def action_seat(self):
        self._check_state(("confirmed",), _("seat"))
        self.write({"state": "seated"})
        return True

    def action_done(self):
        self._check_state(("seated",), _("close"))
        self.write({"state": "done"})
        return True

    def action_open_cancel_wizard(self):
        self._check_state(("draft", "confirmed"), _("cancel"))
        return {
            "type": "ir.actions.act_window",
            "name": _("Cancel Reservation"),
            "res_model": "restaurant.reservation.cancel.wizard",
            "view_mode": "form",
            "target": "new",
            "context": {"default_reservation_ids": self.ids},
        }

    def action_cancel(self, reason=None):
        self._check_state(("draft", "confirmed"), _("cancel"))
        self.write({"state": "cancelled", "cancel_reason": reason or False})
        if reason:
            for reservation in self:
                reservation.message_post(body=_("Cancelled: %s", reason))
        return True

    def action_draft(self):
        self._check_state(("cancelled", "no_show"), _("reset"))
        self.write({"state": "draft", "cancel_reason": False})
        return True

    def action_print_confirmation(self):
        return self.env.ref("restaurant_reservation.action_report_reservation").report_action(self)

    def _send_confirmation_email(self):
        template = self.env.ref("restaurant_reservation.mail_template_reservation_confirmed", raise_if_not_found=False)
        if not template:
            return
        for reservation in self.filtered("partner_id.email"):
            reservation.message_post_with_source(template, subtype_xmlid="mail.mt_comment")

    @api.model
    def _cron_mark_no_show(self):
        """Confirmed reservations whose guests did not arrive 30 minutes after the booked time."""
        late = self.search([("state", "=", "confirmed"), ("date_start", "<", fields.Datetime.now() - NO_SHOW_DELAY)])
        late.write({"state": "no_show"})
        if late:
            _logger.info("Marked %s reservation(s) as no-show", len(late))
        return late
