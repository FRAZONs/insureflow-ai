from .admin import blp as admin_blp
from .internal import blp as internal_blp
from .pricing_rules import blp as pricing_rules_blp
from .quotes import blp as quotes_blp

BLUEPRINTS = [quotes_blp, pricing_rules_blp, admin_blp, internal_blp]
