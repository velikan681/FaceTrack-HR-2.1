import csv
from datetime import date, datetime
from io import StringIO

from flask import Blueprint, Response, current_app, flash, redirect, render_template, request, url_for
from sqlalchemy.exc import SQLAlchemyError

from ..extensions import db
from ..models import Attendance, Employee
from ..services.analytics_service import (
    build_daily_report,
    build_department_monthly_summary,
    build_monthly_report,
    format_worked_hours,
)
from ..utils import login_required, parse_time_string


reports_bp = Blueprint("reports", __name__, url_prefix="/reports")


def _parse_report_filters():
    today = date.today()

    selected_date_raw = (request.args.get("date") or today.isoformat()).strip()
    selected_month_raw = (request.args.get("month") or today.strftime("%Y-%m")).strip()
    employee_id_raw = (request.args.get("employee_id") or "").strip()

    try:
        selected_date = datetime.strptime(selected_date_raw, "%Y-%m-%d").date()
    except ValueError:
        selected_date = today
        selected_date_raw = today.isoformat()

    try:
        selected_month = datetime.strptime(selected_month_raw, "%Y-%m")
        year, month = selected_month.year, selected_month.month
    except ValueError:
        year, month = today.year, today.month
        selected_month_raw = today.strftime("%Y-%m")

    employee_id = int(employee_id_raw) if employee_id_raw.isdigit() else None
    return selected_date, selected_date_raw, selected_month_raw, year, month, employee_id


def _parse_datetime_field(work_date: date, field_name: str):
    raw_value = (request.form.get(field_name) or "").strip()
    if not raw_value:
        return None
    try:
        parsed_time = datetime.strptime(raw_value, "%H:%M").time()
    except ValueError:
        return None
    return datetime.combine(work_date, parsed_time)


def _csv_response(filename: str, rows: list[dict], fieldnames: list[str]) -> Response:
    buffer = StringIO()
    writer = csv.DictWriter(buffer, fieldnames=fieldnames, extrasaction="ignore")
    writer.writeheader()
    writer.writerows(rows)
    return Response(
        "\ufeff" + buffer.getvalue(),
        mimetype="text/csv",
        headers={"Content-Disposition": f"attachment; filename={filename}"},
    )


@reports_bp.route("/")
@login_required
def index():
    selected_date, selected_date_raw, selected_month_raw, year, month, employee_id = _parse_report_filters()

    daily_report = build_daily_report(selected_date, employee_id)
    monthly_report = build_monthly_report(year, month, employee_id)
    department_summary = build_department_monthly_summary(year, month)
    employees = Employee.query.filter_by(is_active=True).order_by(Employee.full_name.asc()).all()

    return render_template(
        "reports/index.html",
        daily_report=daily_report,
        monthly_report=monthly_report,
        department_summary=department_summary,
        employees=employees,
        selected_date=selected_date_raw,
        selected_month=selected_month_raw,
        selected_employee_id=employee_id,
    )


@reports_bp.route("/manual", methods=["POST"])
@login_required
def save_manual_attendance():
    employee_id_raw = (request.form.get("employee_id") or "").strip()
    work_date_raw = (request.form.get("work_date") or "").strip()
    note = (request.form.get("note") or "").strip() or None
    return_date = request.form.get("return_date") or work_date_raw
    return_month = request.form.get("return_month") or date.today().strftime("%Y-%m")
    return_employee_id = request.form.get("return_employee_id") or ""

    if not employee_id_raw.isdigit():
        flash("Choose an employee for manual attendance update.", "warning")
        return redirect(url_for("reports.index", date=return_date, month=return_month, employee_id=return_employee_id))

    try:
        work_date = datetime.strptime(work_date_raw, "%Y-%m-%d").date()
    except ValueError:
        flash("Invalid attendance date.", "warning")
        return redirect(url_for("reports.index", date=return_date, month=return_month, employee_id=return_employee_id))

    employee = Employee.query.filter_by(id=int(employee_id_raw), is_active=True).first()
    if not employee:
        flash("Employee was not found.", "warning")
        return redirect(url_for("reports.index", date=return_date, month=return_month, employee_id=return_employee_id))

    check_in = _parse_datetime_field(work_date, "check_in")
    check_out = _parse_datetime_field(work_date, "check_out")
    mark_absent = request.form.get("mark_absent") == "1"

    try:
        record = Attendance.query.filter_by(employee_id=employee.id, work_date=work_date).first()

        if mark_absent:
            if record:
                db.session.delete(record)
                db.session.commit()
            flash("Attendance record removed; employee is marked absent for that day.", "info")
            return redirect(url_for("reports.index", date=return_date, month=return_month, employee_id=return_employee_id))

        if not check_in and not check_out and not note:
            flash("Add check-in, check-out, or note before saving.", "warning")
            return redirect(url_for("reports.index", date=return_date, month=return_month, employee_id=return_employee_id))

        if record is None:
            record = Attendance(employee_id=employee.id, work_date=work_date)
            db.session.add(record)

        record.check_in = check_in
        record.check_out = check_out
        record.note = note
        record.worked_hours = format_worked_hours(check_in, check_out)
        late_after = parse_time_string(current_app.config.get("LATE_AFTER", "09:15"))
        record.is_late = bool(check_in and check_in.time() > late_after)

        db.session.commit()
        flash("Attendance record saved.", "success")
    except SQLAlchemyError as exc:
        db.session.rollback()
        flash(f"Database error while saving attendance: {exc}", "danger")

    return redirect(url_for("reports.index", date=return_date, month=return_month, employee_id=return_employee_id))


@reports_bp.route("/export/daily.csv")
@login_required
def export_daily_csv():
    selected_date, _, _, _, _, employee_id = _parse_report_filters()
    report = build_daily_report(selected_date, employee_id)
    rows = []
    for row in report["rows"]:
        employee = row["employee"]
        rows.append(
            {
                "date": selected_date.isoformat(),
                "employee": employee.full_name,
                "department": employee.department.name if employee.department else "No department",
                "status": row["status"],
                "check_in": row["check_in"].strftime("%H:%M:%S") if row["check_in"] else "",
                "check_out": row["check_out"].strftime("%H:%M:%S") if row["check_out"] else "",
                "worked_hours": row["worked_hours"],
                "is_late": "yes" if row["is_late"] else "no",
                "note": row["note"] or "",
            }
        )
    return _csv_response(
        f"daily-attendance-{selected_date.isoformat()}.csv",
        rows,
        ["date", "employee", "department", "status", "check_in", "check_out", "worked_hours", "is_late", "note"],
    )


@reports_bp.route("/export/monthly.csv")
@login_required
def export_monthly_csv():
    _, _, selected_month_raw, year, month, employee_id = _parse_report_filters()
    report = build_monthly_report(year, month, employee_id)
    rows = []
    for row in report["rows"]:
        employee = row["employee"]
        rows.append(
            {
                "month": selected_month_raw,
                "employee": employee.full_name,
                "department": employee.department.name if employee.department else "No department",
                "present_days": row["present_days"],
                "late_days": row["late_days"],
                "absences": row["absences"],
                "total_hours": row["total_hours"],
                "open_sessions": row["open_sessions"],
            }
        )
    return _csv_response(
        f"monthly-attendance-{selected_month_raw}.csv",
        rows,
        ["month", "employee", "department", "present_days", "late_days", "absences", "total_hours", "open_sessions"],
    )
