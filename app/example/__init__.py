"""Example feature (T-5): delete this package when you build your own app.

It shows the two entitlement patterns end to end:
- a yes/no entitlement gating routes (`@entitled(FEATURE_KEY)`), and
- a number limit enforced by counting the user's rows in the app's own database.

To delete it: see README "Delete the example feature".
"""

from app.example.routes import bp

__all__ = ["bp"]
