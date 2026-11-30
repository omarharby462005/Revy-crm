from flask import Blueprint, flash, redirect, render_template, request, url_for
from flask_login import login_required

from services.domain.page_service import PageService


pages_bp = Blueprint("pages", __name__, url_prefix="/pages")


@pages_bp.route("/")
@login_required
def list_pages():
    page_service = PageService()
    pages, _ = page_service.get_all_pages()
    return render_template("pages/list.html", pages=pages)


@pages_bp.route("/create", methods=["GET", "POST"])
@login_required
def create_page():
    page_service = PageService()

    if request.method == "POST":
        platform_id = request.form.get("platform_id", type=int)
        page_id = request.form.get("page_id", "").strip()
        token = request.form.get("token", "").strip()

        if platform_id is None or platform_id <= 0 or not page_id or not token:
            flash("اختار المنصة واكتب معرّف الصفحة والتوكن.", "error")
        else:
            page, message = page_service.create_page(
                platform_id=platform_id,
                page_id=page_id,
                token=token,
            )
            if page is not None:
                flash(message, "success")
                return redirect(url_for("pages.list_pages"))

            flash(message, "error")

    platforms, _ = page_service.get_all_platforms()
    return render_template("pages/create.html", platforms=platforms)


@pages_bp.route("/<int:platform_id>/<page_id>/edit", methods=["GET", "POST"])
@login_required
def edit_page(platform_id, page_id):
    page_service = PageService(platform_id=platform_id, page_id=page_id)
    page, message = page_service.get_page()

    if not page:
        flash(message, "error")
        return redirect(url_for("pages.list_pages"))

    if request.method == "POST":
        token = request.form.get("token", "").strip()

        if not token:
            flash("اكتب التوكن الجديد.", "error")
        else:
            updated, message = page_service.update_page_token(token)
            if updated:
                flash(message, "success")
                return redirect(url_for("pages.list_pages"))

            flash(message, "error")

    return render_template("pages/edit.html", page=page)


@pages_bp.route("/<int:platform_id>/<page_id>/delete", methods=["POST"])
@login_required
def delete_page(platform_id, page_id):
    page_service = PageService(platform_id=platform_id, page_id=page_id)
    deleted, message = page_service.delete_page()

    flash(message, "success" if deleted else "error")
    return redirect(url_for("pages.list_pages"))