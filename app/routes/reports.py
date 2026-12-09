"""Compatibility redirect for retired Custom Dashboard bookmarks."""
from flask import Blueprint, redirect, url_for

reports_bp = Blueprint("reports", __name__)


@reports_bp.route("/", strict_slashes=False)
def index():
    return redirect(url_for("dashboard.index"))
