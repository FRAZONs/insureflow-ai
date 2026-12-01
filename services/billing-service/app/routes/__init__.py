from .admin import blp as admin_blp
from .invoices import blp as invoices_blp
from .payments import blp as payments_blp

BLUEPRINTS = [payments_blp, invoices_blp, admin_blp]
