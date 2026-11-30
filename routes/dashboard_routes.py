from hmac import compare_digest
from secrets import token_urlsafe

from flask import (
    Blueprint,
    abort,
    current_app,
    flash,
    redirect,
    render_template,
    request,
    session,
    url_for,
)

from flask_login import login_required
from sqlalchemy.exc import SQLAlchemyError

from models.models import (
    CompanyInfo,
    OurSolution,
    Reference,
    Maintenance,
    db,
)


dashboard_bp = Blueprint(
    "dashboard",
    __name__,
    url_prefix="/dashboard"
)


# ==================================================
# Dashboard Overview
# ==================================================

@dashboard_bp.get("/")
@login_required
def index():
    company = db.session.get(CompanyInfo, 1)

    solutions = (
        OurSolution.query
        .order_by(OurSolution.id)
        .all()
    )

    references = (
        Reference.query
        .order_by(Reference.id)
        .all()
    )

    maintenance_requests = _list_maintenance_requests()

    return render_template(
        "dashboard/index.html",
        company=company,
        delete_token=_dashboard_token(),
        solutions=solutions,
        references=references,
        maintenance_requests=maintenance_requests,
        maintenance_count=len(maintenance_requests),
    )


# ==================================================
# Maintenance Requests
# ==================================================

@dashboard_bp.get("/maintenance")
@login_required
def maintenance():
    return render_template(
        "dashboard/maintenance.html",
        maintenance_requests=_list_maintenance_requests(),
        delete_token=_dashboard_token(),
    )


def _list_maintenance_requests():
    return Maintenance.query.order_by(Maintenance.id.desc()).all()


@dashboard_bp.post("/maintenance/<int:request_id>/status")
@login_required
def update_maintenance_status(request_id):
    _require_dashboard_token("dashboard_token")

    if request.form.get("status") != "done":
        abort(400)

    maintenance_request = db.session.get(Maintenance, request_id)
    if maintenance_request is None:
        abort(404)

    if maintenance_request.status != "done":
        maintenance_request.status = "done"
        if _commit_changes():
            flash("Maintenance request marked done.", "success")

    if request.form.get("view") == "maintenance":
        return redirect(url_for("dashboard.maintenance"), code=303)

    return redirect(url_for("dashboard.index", _anchor="maintenance"), code=303)


# ==================================================
# Company Information
# ==================================================

@dashboard_bp.route("/company-info", methods=["GET", "POST"])
@login_required
def company_info():

    company = db.session.get(CompanyInfo, 1)

    if request.method == "GET":

        description = (
            company.description
            if company is not None
            else ""
        )

        return render_template(
            "dashboard/company_info.html",
            description=description
        )

    description = request.form.get("description", "").strip()

    if not description:

        flash(
            "Enter a company description before saving.",
            "error"
        )

        return render_template(
            "dashboard/company_info.html",
            description=description
        ), 400

    if company is None:

        db.session.add(
            CompanyInfo(
                id=1,
                description=description
            )
        )

    else:
        company.description = description

    if not _commit_changes():

        return render_template(
            "dashboard/company_info.html",
            description=description
        ), 500

    flash("Company profile saved.", "success")

    return redirect(
        url_for("dashboard.company_info")
    )


# ==================================================
# Our Solutions
# ==================================================

@dashboard_bp.post("/solutions")
@login_required
def add_solution():

    service_name = request.form.get(
        "service_name", ""
    ).strip()

    feature = request.form.get(
        "feature", ""
    ).strip()

    if not service_name or len(service_name) > 150 or not feature:

        flash(
            "Enter a service name up to 150 characters and its features.",
            "error"
        )

    else:

        db.session.add(
            OurSolution(
                service_name=service_name,
                feature=feature
            )
        )

        if _commit_changes():
            flash("Service added.", "success")

    return redirect(
        url_for("dashboard.index", _anchor="solutions")
    )


# ==================================================
# Advertising Settings
# ==================================================

@dashboard_bp.post("/solutions/<int:solution_id>/advertising")
@login_required
def update_solution_advertising(solution_id):

    _require_dashboard_token("dashboard_token")

    advertised = request.form.get(
        "is_advertised", "0"
    )

    if advertised not in {"0", "1"}:
        abort(400)

    solution = db.session.get(
        OurSolution,
        solution_id
    )

    if solution is None:

        flash(
            "Service not found.",
            "error"
        )

    else:

        solution.is_advertised = advertised == "1"

        if _commit_changes():

            flash(
                "Advertising settings saved.",
                "success"
            )

    return redirect(
        url_for("dashboard.index", _anchor="solutions")
    )


# ==================================================
# References
# ==================================================

@dashboard_bp.post("/references")
@login_required
def add_reference():

    project_name = request.form.get(
        "project_name", ""
    ).strip()

    description = request.form.get(
        "description", ""
    ).strip()

    if not project_name or len(project_name) > 150 or not description:

        flash(
            "Enter a project name up to 150 characters and its description.",
            "error"
        )

    else:

        db.session.add(
            Reference(
                project_name=project_name,
                description=description
            )
        )

        if _commit_changes():
            flash("Project added.", "success")

    return redirect(
        url_for("dashboard.index", _anchor="references")
    )


# ==================================================
# Delete Solutions
# ==================================================

@dashboard_bp.post("/solutions/<int:solution_id>/delete")
@login_required
def delete_solution(solution_id):

    return _delete_record(
        OurSolution,
        solution_id,
        "Service",
        "solutions"
    )


# ==================================================
# Delete References
# ==================================================

@dashboard_bp.post("/references/<int:reference_id>/delete")
@login_required
def delete_reference(reference_id):

    return _delete_record(
        Reference,
        reference_id,
        "Project",
        "references"
    )


# ==================================================
# Security
# ==================================================

def _dashboard_token():
    token = session.get("dashboard_delete_token")
    if token is None:
        token = token_urlsafe(32)
        session["dashboard_delete_token"] = token
    return token


def _require_dashboard_token(form_field):

    expected_token = session.get(
        "dashboard_delete_token"
    )

    provided_token = request.form.get(
        form_field, ""
    )

    if not expected_token or not compare_digest(
        provided_token.encode(),
        expected_token.encode()
    ):
        abort(400)


# ==================================================
# Shared Delete Function
# ==================================================

def _delete_record(model, record_id, label, section):

    _require_dashboard_token("delete_token")

    record = db.session.get(model, record_id)

    if record is None:

        flash(
            f"{label} not found.",
            "error"
        )

    else:

        db.session.delete(record)

        if _commit_changes():

            flash(
                f"{label} deleted.",
                "success"
            )

    return redirect(
        url_for("dashboard.index", _anchor=section)
    )


# ==================================================
# Database Transaction
# ==================================================

def _commit_changes() -> bool:

    try:

        db.session.commit()

    except SQLAlchemyError:

        db.session.rollback()

        current_app.logger.exception(
            "Could not save dashboard changes"
        )

        flash(
            "Could not save your changes. Try again.",
            "error"
        )

        return False

    return True
