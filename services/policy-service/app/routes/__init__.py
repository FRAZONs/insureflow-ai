from .admin import blp as admin_blp
from .internal import blp as internal_blp
from .policies import blp as policies_blp
from .products import blp as products_blp

BLUEPRINTS = [products_blp, policies_blp, admin_blp, internal_blp]
