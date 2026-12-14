{
    "name": "Restaurant Reservations",
    "version": "17.0.1.0.0",
    "summary": "Table reservations for restaurants: availability, double-booking prevention, confirmations",
    "description": """
Restaurant Reservations
=======================
* Tables by area with capacity
* Reservations with a full workflow: draft, confirmed, seated, done, cancelled, no-show
* No double booking: overlapping reservations on the same table are refused
* Automatic table assignment (smallest free table that fits the party)
* Confirmation e-mail and printable PDF confirmation
* Cancellation wizard with reason, scheduled action for no-shows
* Calendar, kanban, list, pivot and graph views
""",
    "category": "Sales/Restaurant",
    "author": "Sirine Ayadi",
    "website": "https://github.com/sirine2907/restaurant_reservation",
    "license": "LGPL-3",
    "depends": ["mail", "contacts"],
    "data": [
        "security/restaurant_security.xml",
        "security/ir.model.access.csv",
        "data/ir_sequence_data.xml",
        "data/mail_template_data.xml",
        "data/ir_cron_data.xml",
        "wizard/reservation_cancel_wizard_views.xml",
        "views/restaurant_table_views.xml",
        "views/restaurant_reservation_views.xml",
        "views/menus.xml",
        "report/reservation_report.xml",
        "report/reservation_report_templates.xml",
    ],
    "demo": [
        "demo/restaurant_demo.xml",
    ],
    "application": True,
    "installable": True,
}
