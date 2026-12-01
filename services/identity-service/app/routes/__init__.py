from .admin import blp as admin_blp
from .auth import blp as auth_blp
from .internal import blp as internal_blp
from .users import blp as users_blp

BLUEPRINTS = [auth_blp, users_blp, admin_blp, internal_blp]
