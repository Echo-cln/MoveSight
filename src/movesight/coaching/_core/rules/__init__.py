"""Rule entry point. Every requested check produces an explicit result."""
from .side_view import evaluate_checks

__all__ = ["evaluate_checks"]
