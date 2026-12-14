from odoo import api, fields, models


class RestaurantTable(models.Model):
    _name = "restaurant.table"
    _description = "Restaurant Table"
    _order = "area, sequence, name"

    name = fields.Char(required=True)
    sequence = fields.Integer(default=10)
    active = fields.Boolean(default=True)
    company_id = fields.Many2one("res.company", required=True, default=lambda self: self.env.company)
    capacity = fields.Integer(required=True, default=4, help="Maximum number of guests.")
    area = fields.Selection(
        [("inside", "Inside"), ("terrace", "Terrace"), ("private", "Private Room")],
        required=True,
        default="inside",
    )
    color = fields.Integer()
    note = fields.Text()
    reservation_ids = fields.One2many("restaurant.reservation", "table_id")
    upcoming_count = fields.Integer(string="Upcoming", compute="_compute_upcoming_count")
    is_occupied = fields.Boolean(
        string="Occupied Now",
        compute="_compute_is_occupied",
        search="_search_is_occupied",
        help="A reservation is currently seated at this table.",
    )

    _sql_constraints = [
        ("capacity_positive", "CHECK(capacity > 0)", "The capacity of a table must be positive."),
        ("name_company_uniq", "unique(name, company_id)", "A table with this name already exists."),
    ]

    @api.depends("reservation_ids.state", "reservation_ids.date_start")
    def _compute_upcoming_count(self):
        data = self.env["restaurant.reservation"]._read_group(
            [
                ("table_id", "in", self.ids),
                ("state", "in", ("draft", "confirmed")),
                ("date_start", ">=", fields.Datetime.now()),
            ],
            ["table_id"],
            ["__count"],
        )
        counts = {table.id: count for table, count in data}
        for table in self:
            table.upcoming_count = counts.get(table.id, 0)

    @api.depends("reservation_ids.state")
    def _compute_is_occupied(self):
        occupied = self._occupied_table_ids()
        for table in self:
            table.is_occupied = table.id in occupied

    def _search_is_occupied(self, operator, value):
        if operator not in ("=", "!="):
            raise NotImplementedError("Only = and != are supported.")
        positive = (operator == "=") == bool(value)
        return [("id", "in" if positive else "not in", list(self._occupied_table_ids()))]

    def _occupied_table_ids(self):
        seated = self.env["restaurant.reservation"].search([("state", "=", "seated")])
        return set(seated.table_id.ids)

    @api.depends("name", "capacity")
    def _compute_display_name(self):
        for table in self:
            table.display_name = f"{table.name} ({table.capacity}p)" if table.name else ""

    def action_view_reservations(self):
        self.ensure_one()
        action = self.env["ir.actions.act_window"]._for_xml_id("restaurant_reservation.action_restaurant_reservation")
        action["domain"] = [("table_id", "=", self.id)]
        action["context"] = {"default_table_id": self.id, "search_default_upcoming": 1}
        return action
