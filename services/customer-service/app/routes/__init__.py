from .admin import blp as admin_blp
from .customers import blp as customers_blp
from .internal import blp as internal_blp

BLUEPRINTS = [customers_blp, admin_blp, internal_blp]
