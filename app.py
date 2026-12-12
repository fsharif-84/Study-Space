import os
import secrets
from datetime import date
from functools import wraps

from flask import Flask, abort, flash, g, jsonify, redirect, render_template, request, session, url_for

from database import get_db, init_app
from models import (CLOSE_TIME, MAX_DAYS_AHEAD, OPEN_TIME, BookingService, NotFound, PermissionDenied,
                    ResourceService, StudySpaceError, UserService, ValidationError)


def create_app(test_config=None):
    app = Flask(__name__)
    app.config.from_mapping(
        SECRET_KEY=os.environ.get("STUDYSPACE_SECRET_KEY") or secrets.token_hex(32),
        DATABASE=os.environ.get("STUDYSPACE_DB") or os.path.join(app.root_path, "studyspace.db"),
        CSRF_ENABLED=True,
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
    )
    if test_config:
        app.config.update(test_config)
    init_app(app)
    register_hooks(app)
    register_routes(app)
    register_error_handlers(app)
    return app

def wants_json() -> bool:
    return request.path.startswith("/api/")


def safe_next(target):
    if target and target.startswith("/") and not target.startswith("//"):
        return target
    return None


def parse_day(value) -> str:
    try:
        return date.fromisoformat((value or "").strip()).isoformat()
    except ValueError:
        return date.today().isoformat()


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if g.user is None:
            if wants_json():
                return jsonify(error="Authentication required."), 401
            flash("Please log in to continue.", "error")
            return redirect(url_for("login", next=request.path))
        return view(*args, **kwargs)
    return wrapped


def admin_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not g.user.is_admin:
            abort(403)
        return view(*args, **kwargs)
    return login_required(wrapped)


def get_resource_or_404(resource_id):
    try:
        resource = ResourceService.get(get_db(), resource_id)
    except NotFound:
        abort(404)
    if not resource.is_active and not g.user.is_admin:
        abort(404)
    return resource

def register_hooks(app):
    @app.before_request
    def load_user():
        user_id = session.get("user_id")
        g.user = UserService.get(get_db(), user_id)
        if user_id and g.user is None:
            session.clear()

    @app.before_request
    def csrf_protect():
        if request.method == "POST" and app.config["CSRF_ENABLED"] and not wants_json():
            token = request.form.get("csrf_token", "")
            expected = session.get("csrf_token", "")
            if not token or not expected or not secrets.compare_digest(token, expected):
                abort(400, description="Your form expired or was missing its security token. Reload the page and try again.")

    @app.context_processor
    def template_helpers():
        def csrf_token():
            if "csrf_token" not in session:
                session["csrf_token"] = secrets.token_hex(16)
            return session["csrf_token"]

        return {
            "csrf_token": csrf_token,
            "current_user": g.get("user"),
            "today": date.today().isoformat(),
            "OPEN_TIME": OPEN_TIME,
            "CLOSE_TIME": CLOSE_TIME,
            "MAX_DAYS_AHEAD": MAX_DAYS_AHEAD,
        }

def register_routes(app):
    @app.route("/")
    def index():
        if g.user is None:
            return redirect(url_for("login"))
        return redirect(url_for("admin_dashboard" if g.user.is_admin else "resources"))

    @app.route("/register", methods=["GET", "POST"])
    def register():
        if g.user:
            return redirect(url_for("index"))
        if request.method == "POST":
            form = request.form
            try:
                user = UserService.register(get_db(), form.get("name"), form.get("email"),
                                            form.get("password"), form.get("confirm_password"))
            except ValidationError as exc:
                return render_template("register.html", error=str(exc), form=form), 400
            session.clear()
            session["user_id"] = user.id
            flash(f"Welcome, {user.name}! Your account is ready.", "success")
            return redirect(url_for("resources"))
        return render_template("register.html", form={})

    @app.route("/login", methods=["GET", "POST"])
    def login():
        if g.user:
            return redirect(url_for("index"))
        next_url = safe_next(request.values.get("next"))
        if request.method == "POST":
            user = UserService.authenticate(get_db(), request.form.get("email"), request.form.get("password"))
            if user is None:
                return render_template("login.html", error="Incorrect email or password.",
                                       form=request.form, next=next_url), 401
            session.clear()
            session["user_id"] = user.id
            default = url_for("admin_dashboard" if user.is_admin else "resources")
            return redirect(next_url or default)
        return render_template("login.html", form={}, next=next_url)

    @app.route("/logout", methods=["POST"])
    def logout():
        session.clear()
        flash("You have been logged out.", "success")
        return redirect(url_for("login"))

    @app.route("/resources")
    @login_required
    def resources():
        q = request.args.get("q", "").strip()
        kind = request.args.get("kind", "")
        items = ResourceService.search(get_db(), q, kind)
        return render_template("resources.html", resources=items, q=q, kind=kind)

    def render_detail(resource, day, form=None, error=None, status=200):
        bookings = ResourceService.availability(get_db(), resource.id, day)
        return render_template("resource_detail.html", resource=resource, day=day, bookings=bookings,
                               form=form or {}, error=error), status

    @app.route("/resources/<int:resource_id>")
    @login_required
    def resource_detail(resource_id):
        resource = get_resource_or_404(resource_id)
        return render_detail(resource, parse_day(request.args.get("date")))

    @app.route("/resources/<int:resource_id>/book", methods=["POST"])
    @login_required
    def book(resource_id):
        resource = get_resource_or_404(resource_id)
        form = request.form
        try:
            booking = BookingService.create(get_db(), g.user, resource_id, form.get("date"),
                                            form.get("start_time"), form.get("end_time"), form.get("purpose"))
        except StudySpaceError as exc:
            return render_detail(resource, parse_day(form.get("date")), form=form, error=str(exc),
                                 status=exc.status_code)
        if booking.status == "pending":
            flash(f"Request sent for {resource.name}. Equipment loans are confirmed once staff approve them.", "success")
        else:
            flash(f"Booked {resource.name} on {booking.booking_date}, {booking.start_time} to {booking.end_time}.", "success")
        return redirect(url_for("my_bookings"))

    @app.route("/my-bookings")
    @login_required
    def my_bookings():
        today = date.today().isoformat()
        bookings = BookingService.for_user(get_db(), g.user.id)
        upcoming = [b for b in bookings if b.is_active and b.booking_date >= today]
        history = [b for b in reversed(bookings) if b not in upcoming]
        return render_template("my_bookings.html", upcoming=upcoming, history=history)

    @app.route("/bookings/<int:booking_id>/cancel", methods=["POST"])
    @login_required
    def cancel_booking(booking_id):
        try:
            BookingService.cancel(get_db(), g.user, booking_id)
            flash("Booking cancelled.", "success")
        except NotFound:
            abort(404)
        except PermissionDenied:
            abort(403)
        except ValidationError as exc:
            flash(str(exc), "error")
        return redirect(safe_next(request.form.get("next")) or url_for("my_bookings"))

    @app.route("/admin")
    @admin_required
    def admin_dashboard():
        db = get_db()
        today = date.today()
        return render_template(
            "admin_dashboard.html",
            stats=ResourceService.dashboard_stats(db, today),
            utilization=ResourceService.utilization(db, today, 7),
            pending=BookingService.list_all(db, "pending")[:8],
        )

    @app.route("/admin/resources")
    @admin_required
    def admin_resources():
        items = ResourceService.search(get_db(), request.args.get("q", ""), request.args.get("kind", ""),
                                       include_inactive=True)
        return render_template("admin_resources.html", resources=items)

    def resource_form_data():
        data = request.form.to_dict()
        data["is_active"] = "is_active" in request.form
        return data

    @app.route("/admin/resources/new", methods=["GET", "POST"])
    @admin_required
    def admin_resource_new():
        if request.method == "POST":
            try:
                resource = ResourceService.create(get_db(), resource_form_data())
            except ValidationError as exc:
                return render_template("admin_resource_form.html", form=request.form, error=str(exc),
                                       resource=None), 400
            flash(f"Added {resource.name}.", "success")
            return redirect(url_for("admin_resources"))
        return render_template("admin_resource_form.html", form={"is_active": True, "capacity": 1}, resource=None)

    @app.route("/admin/resources/<int:resource_id>/edit", methods=["GET", "POST"])
    @admin_required
    def admin_resource_edit(resource_id):
        try:
            resource = ResourceService.get(get_db(), resource_id)
        except NotFound:
            abort(404)
        if request.method == "POST":
            try:
                resource = ResourceService.update(get_db(), resource_id, resource_form_data())
            except ValidationError as exc:
                return render_template("admin_resource_form.html", form=request.form, error=str(exc),
                                       resource=resource), 400
            flash(f"Saved changes to {resource.name}.", "success")
            return redirect(url_for("admin_resources"))
        return render_template("admin_resource_form.html", form=resource.to_dict(), resource=resource)

    @app.route("/admin/resources/<int:resource_id>/toggle", methods=["POST"])
    @admin_required
    def admin_resource_toggle(resource_id):
        try:
            resource = ResourceService.toggle(get_db(), resource_id)
        except NotFound:
            abort(404)
        state = "available for booking" if resource.is_active else "hidden from students"
        flash(f"{resource.name} is now {state}.", "success")
        return redirect(url_for("admin_resources"))

    @app.route("/admin/bookings")
    @admin_required
    def admin_bookings():
        status = request.args.get("status", "")
        return render_template("admin_bookings.html", bookings=BookingService.list_all(get_db(), status or None),
                               status=status)

    @app.route("/admin/bookings/<int:booking_id>/approve", methods=["POST"])
    @admin_required
    def admin_booking_approve(booking_id):
        try:
            booking = BookingService.approve(get_db(), booking_id)
            flash(f"Approved {booking.resource_name} for {booking.user_name}.", "success")
        except NotFound:
            abort(404)
        except ValidationError as exc:
            flash(str(exc), "error")
        return redirect(safe_next(request.form.get("next")) or url_for("admin_bookings"))

    @app.route("/admin/bookings/<int:booking_id>/cancel", methods=["POST"])
    @admin_required
    def admin_booking_cancel(booking_id):
        try:
            booking = BookingService.cancel(get_db(), g.user, booking_id)
            flash(f"Cancelled {booking.resource_name} for {booking.user_name}.", "success")
        except NotFound:
            abort(404)
        except ValidationError as exc:
            flash(str(exc), "error")
        return redirect(safe_next(request.form.get("next")) or url_for("admin_bookings"))

    @app.get("/api/resources")
    @login_required
    def api_resources():
        include = g.user.is_admin and request.args.get("include_inactive") == "1"
        items = ResourceService.search(get_db(), request.args.get("q", ""), request.args.get("kind", ""),
                                       include_inactive=include)
        return jsonify(count=len(items), resources=[r.to_dict() for r in items])

    @app.get("/api/resources/<int:resource_id>")
    @login_required
    def api_resource(resource_id):
        resource = get_resource_or_404(resource_id)
        day = parse_day(request.args.get("date"))
        slots = ResourceService.availability(get_db(), resource_id, day)
        return jsonify(resource=resource.to_dict(), date=day,
                       booked_slots=[{"start_time": b.start_time, "end_time": b.end_time, "status": b.status}
                                     for b in slots])

    @app.get("/api/bookings")
    @login_required
    def api_bookings():
        db = get_db()
        if g.user.is_admin:
            items = BookingService.list_all(db, request.args.get("status") or None)
        else:
            items = BookingService.for_user(db, g.user.id)
        return jsonify(count=len(items), bookings=[b.to_dict() for b in items])

    @app.post("/api/bookings")
    @login_required
    def api_create_booking():
        if not request.is_json:
            return jsonify(error="Request body must be JSON (Content-Type: application/json)."), 415
        data = request.get_json(silent=True) or {}
        try:
            resource_id = int(data.get("resource_id"))
        except (TypeError, ValueError):
            return jsonify(error="resource_id must be an integer."), 400
        try:
            booking = BookingService.create(get_db(), g.user, resource_id, data.get("date"),
                                            data.get("start_time"), data.get("end_time"), data.get("purpose"))
        except StudySpaceError as exc:
            return jsonify(error=str(exc)), exc.status_code
        return jsonify(booking=booking.to_dict()), 201


def register_error_handlers(app):
    def make_handler(code, title):
        def handler(error):
            message = getattr(error, "description", None) or title
            if wants_json():
                return jsonify(error=message), code
            return render_template("error.html", code=code, title=title, message=message), code
        return handler

    for code, title in [(400, "Bad request"), (403, "Access denied"), (404, "Page not found"),
                        (405, "Method not allowed"), (500, "Something went wrong")]:
        app.register_error_handler(code, make_handler(code, title))


if __name__ == "__main__":
    create_app().run(debug=os.environ.get("FLASK_DEBUG") == "1")
