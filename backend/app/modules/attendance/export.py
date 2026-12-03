import csv
from datetime import datetime
from io import BytesIO, StringIO

from openpyxl import Workbook
from openpyxl.styles import Font
from openpyxl.utils import get_column_letter

from app.core.timezone import DEFAULT_TIMEZONE, to_local
from app.modules.attendance.schemas import RecapDailyItem, RecapEmployeeSummary

STATUS_LABELS: dict[str, str] = {
    "present": "Hadir (Tepat Waktu)",
    "late": "Hadir (Terlambat)",
    "early_leave": "Hadir (Pulang Cepat)",
    "late_and_early_leave": "Hadir (Terlambat & Pulang Cepat)",
    "incomplete": "Absensi Belum Lengkap",
    "absent": "Tidak Hadir",
    "invalid_rejected": "Ditolak / Tidak Sah",
    "permission": "Izin",
    "sick": "Sakit",
    "annual_leave": "Cuti",
    "holiday": "Hari Libur",
    "unscheduled": "Tidak Dijadwalkan",
    "scheduled": "Terjadwal",
}

VERIFICATION_LABELS: dict[str, str] = {
    "location_verified": "Terverifikasi Lokasi",
    "manually_approved": "Disetujui Manual",
    "needs_spv_review": "Perlu Tinjauan SPV",
    "rejected": "Ditolak / Tidak Sah",
}


def _fmt_local_dt(dt: datetime | None, tz_name: str | None) -> str:
    if dt is None:
        return "-"
    local_dt = to_local(dt, tz_name or DEFAULT_TIMEZONE)
    return local_dt.strftime("%Y-%m-%d %H:%M")


def _fmt_local_time(dt: datetime | None, tz_name: str | None) -> str:
    if dt is None:
        return "-"
    local_dt = to_local(dt, tz_name or DEFAULT_TIMEZONE)
    return local_dt.strftime("%H:%M")


def _fit_columns(ws) -> None:
    for col_idx, column_cells in enumerate(ws.columns, start=1):
        max_len = 0
        for cell in column_cells:
            val_len = len(str(cell.value or ""))
            if val_len > max_len:
                max_len = val_len
        ws.column_dimensions[get_column_letter(col_idx)].width = min(max(max_len + 3, 12), 42)


def generate_recap_xlsx(
    summaries: list[RecapEmployeeSummary],
    daily_details: list[RecapDailyItem],
) -> bytes:
    wb = Workbook()
    bold_font = Font(bold=True)

    ws_summary = wb.active
    ws_summary.title = "Ringkasan Karyawan"
    summary_headers = [
        "Kode Karyawan",
        "Nama Karyawan",
        "Tim",
        "Hari Terjadwal",
        "Hadir",
        "Terlambat (Hari)",
        "Pulang Cepat (Hari)",
        "Total Terlambat (Menit)",
        "Total Pulang Cepat (Menit)",
        "Sakit",
        "Izin",
        "Cuti",
        "Belum Lengkap",
        "Tidak Hadir",
        "Ditolak",
        "Total Durasi Kerja Kotor (Menit)",
    ]
    ws_summary.append(summary_headers)
    for cell in ws_summary[1]:
        cell.font = bold_font

    for row in summaries:
        ws_summary.append(
            [
                row.employee_code or "-",
                row.full_name,
                row.team_name or "-",
                row.total_scheduled_days,
                row.total_present_days,
                row.total_late_days,
                row.total_early_leave_days,
                row.total_late_minutes,
                row.total_early_leave_minutes,
                row.total_sick_days,
                row.total_permission_days,
                row.total_annual_leave_days,
                row.total_incomplete_days,
                row.total_absent_days,
                row.total_rejected_days,
                row.total_gross_work_minutes,
            ]
        )
    _fit_columns(ws_summary)

    ws_daily = wb.create_sheet(title="Detail Harian")
    daily_headers = [
        "Tanggal",
        "Kode Karyawan",
        "Nama Karyawan",
        "Tim (Snapshot)",
        "Lokasi (Snapshot)",
        "Jadwal Masuk",
        "Jadwal Pulang",
        "Jam Masuk Aktual",
        "Jam Pulang Aktual",
        "Durasi Kotor (Menit)",
        "Terlambat (Menit)",
        "Pulang Cepat (Menit)",
        "Status Kehadiran",
        "Status Verifikasi",
        "Catatan Khusus",
    ]
    ws_daily.append(daily_headers)
    for cell in ws_daily[1]:
        cell.font = bold_font

    for item in daily_details:
        ws_daily.append(
            [
                item.work_date.isoformat(),
                item.employee_code or "-",
                item.full_name,
                item.team_name or "-",
                item.location_name or "-",
                _fmt_local_time(item.scheduled_start_at, item.location_timezone),
                _fmt_local_time(item.scheduled_end_at, item.location_timezone),
                _fmt_local_dt(item.clock_in_at, item.location_timezone),
                _fmt_local_dt(item.clock_out_at, item.location_timezone),
                item.gross_work_minutes if item.gross_work_minutes is not None else "-",
                item.late_minutes,
                item.early_leave_minutes,
                STATUS_LABELS.get(item.attendance_status, item.attendance_status),
                VERIFICATION_LABELS.get(item.verification_status, "-")
                if item.verification_status
                else "-",
                item.special_note or "-",
            ]
        )
    _fit_columns(ws_daily)

    stream = BytesIO()
    wb.save(stream)
    stream.seek(0)
    return stream.getvalue()


def generate_recap_csv(daily_details: list[RecapDailyItem]) -> bytes:
    buffer = StringIO()
    writer = csv.writer(buffer)
    writer.writerow(
        [
            "Tanggal",
            "Kode Karyawan",
            "Nama Karyawan",
            "Tim (Snapshot)",
            "Lokasi (Snapshot)",
            "Jadwal Masuk",
            "Jadwal Pulang",
            "Jam Masuk Aktual",
            "Jam Pulang Aktual",
            "Durasi Kotor (Menit)",
            "Terlambat (Menit)",
            "Pulang Cepat (Menit)",
            "Status Kehadiran",
            "Status Verifikasi",
            "Catatan Khusus",
        ]
    )
    for item in daily_details:
        writer.writerow(
            [
                item.work_date.isoformat(),
                item.employee_code or "-",
                item.full_name,
                item.team_name or "-",
                item.location_name or "-",
                _fmt_local_time(item.scheduled_start_at, item.location_timezone),
                _fmt_local_time(item.scheduled_end_at, item.location_timezone),
                _fmt_local_dt(item.clock_in_at, item.location_timezone),
                _fmt_local_dt(item.clock_out_at, item.location_timezone),
                item.gross_work_minutes if item.gross_work_minutes is not None else "",
                item.late_minutes,
                item.early_leave_minutes,
                STATUS_LABELS.get(item.attendance_status, item.attendance_status),
                VERIFICATION_LABELS.get(item.verification_status, "")
                if item.verification_status
                else "",
                item.special_note or "",
            ]
        )
    return ("\ufeff" + buffer.getvalue()).encode("utf-8")
