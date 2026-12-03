from datetime import date, datetime, time, timezone
from io import BytesIO
import uuid

from openpyxl import load_workbook

from app.modules.attendance.export import generate_recap_csv, generate_recap_xlsx
from app.modules.attendance.schemas import RecapDailyItem, RecapEmployeeSummary
from app.modules.attendance.service import calculate_haversine_distance_meters
from app.modules.schedules.service import _compute_shift_window_utc


def test_haversine_distance_zero_and_known_distance() -> None:
    assert calculate_haversine_distance_meters(-6.2088, 106.8456, -6.2088, 106.8456) == 0.0
    distance = calculate_haversine_distance_meters(-6.2088, 106.8456, -6.2098, 106.8456)
    assert 105.0 <= distance <= 120.0


def test_compute_shift_window_overnight_wib() -> None:
    start_at, end_at = _compute_shift_window_utc(
        date(2026, 12, 3),
        time(22, 0),
        time(7, 0),
        "Asia/Jakarta",
    )
    assert start_at == datetime(2026, 12, 3, 15, 0, tzinfo=timezone.utc)
    assert end_at == datetime(2026, 12, 4, 0, 0, tzinfo=timezone.utc)


def test_export_recap_xlsx_two_sheets_and_csv() -> None:
    uid = uuid.uuid4()
    summaries = [
        RecapEmployeeSummary(
            user_id=uid,
            employee_code="EMP001",
            full_name="Karyawan Demo",
            team_name="Tim Operasional Pusat",
            total_scheduled_days=1,
            total_present_days=1,
            total_late_days=1,
            total_late_minutes=15,
            total_gross_work_minutes=480,
        )
    ]
    daily = [
        RecapDailyItem(
            work_date=date(2026, 12, 3),
            user_id=uid,
            employee_code="EMP001",
            full_name="Karyawan Demo",
            team_name="Tim Operasional Pusat",
            location_name="Kantor Pusat Jakarta",
            location_timezone="Asia/Jakarta",
            scheduled_start_at=datetime(2026, 12, 3, 1, 0, tzinfo=timezone.utc),
            scheduled_end_at=datetime(2026, 12, 3, 10, 0, tzinfo=timezone.utc),
            clock_in_at=datetime(2026, 12, 3, 1, 15, tzinfo=timezone.utc),
            clock_out_at=datetime(2026, 12, 3, 9, 15, tzinfo=timezone.utc),
            gross_work_minutes=480,
            late_minutes=15,
            early_leave_minutes=0,
            attendance_status="late",
            verification_status="location_verified",
        )
    ]
    xlsx_bytes = generate_recap_xlsx(summaries, daily)
    wb = load_workbook(BytesIO(xlsx_bytes))
    assert wb.sheetnames == ["Ringkasan Karyawan", "Detail Harian"]
    assert wb["Ringkasan Karyawan"].cell(row=2, column=2).value == "Karyawan Demo"
    assert wb["Detail Harian"].cell(row=2, column=13).value == "Hadir (Terlambat)"

    csv_text = generate_recap_csv(daily).decode("utf-8-sig")
    assert "Karyawan Demo" in csv_text
    assert "Hadir (Terlambat)" in csv_text
