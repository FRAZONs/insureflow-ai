from .admin import blp as admin_blp
from .claims import blp as claims_blp
from .internal import blp as internal_blp

BLUEPRINTS = [claims_blp, admin_blp, internal_blp]
