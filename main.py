from http.server import HTTPServer, BaseHTTPRequestHandler
from pathlib import Path
from urllib.parse import parse_qs
from datetime import datetime, timedelta
import json
import sqlite3
import hashlib
import secrets
import html
import csv
import io
import os
from database import create_database
import mimetypes

# ReportLab is used only for generating downloadable PDF reports.
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.enums import TA_CENTER, TA_LEFT
from reportlab.platypus import (
    SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle,
    PageBreak, KeepTogether
)
from reportlab.lib.units import mm


BASE_DIR = Path(__file__).resolve().parent
create_database()

HTML_FILE = BASE_DIR / "templates" / "index.html"
DASHBOARD_FILE = BASE_DIR / "templates" / "dashboard.html"
FUEL_FILE = BASE_DIR / "templates" / "fuel.html"
STOCK_FILE = BASE_DIR / "templates" / "stock.html"
CUSTOMER_FILE = BASE_DIR / "templates" / "customer.html"
BILLING_FILE = BASE_DIR / "templates" / "billing.html"
EMPLOYEE_FILE = BASE_DIR / "templates" / "employee.html"
REPORTS_FILE = BASE_DIR / "templates" / "reports.html"
THEME_FILE = BASE_DIR / "static" / "theme.css"
DB_FILE = BASE_DIR / "fuelx.db"

LOW_STOCK_LIMIT = 500
sessions = {}

# FUELX dark-gold visual theme, also used in generated PDFs.
PDF_BG = colors.HexColor("#090806")
PDF_PANEL = colors.HexColor("#14110d")
PDF_PANEL_ALT = colors.HexColor("#21190f")
PDF_GOLD = colors.HexColor("#ffd36b")
PDF_ORANGE = colors.HexColor("#ff9f36")
PDF_TEXT = colors.HexColor("#fff8ef")
PDF_MUTED = colors.HexColor("#b7aa9b")
PDF_LINE = colors.HexColor("#49351f")


def get_connection():
    conn = sqlite3.connect(DB_FILE)
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def send_html(handler, content, status=200):
    data = content.encode("utf-8")
    handler.send_response(status)
    handler.send_header("Content-Type", "text/html; charset=utf-8")
    handler.send_header("Content-Length", str(len(data)))
    handler.end_headers()
    handler.wfile.write(data)
    
def send_json(handler, data, status=200):
    response = json.dumps(data).encode("utf-8")

    handler.send_response(status)
    handler.send_header(
        "Content-Type",
        "application/json; charset=utf-8"
    )
    handler.send_header("Cache-Control", "no-store")
    handler.send_header("Content-Length", str(len(response)))
    handler.end_headers()
    handler.wfile.write(response)


DELETE_RULES = {
    "Fuel ID": ("/delete-fuel", "fuel_id", "Delete", 4),
    "Customer ID": ("/delete-customer", "customer_id", "Delete", 3),
    "Employee ID": ("/delete-employee", "employee_id", "Delete", 4),
    "Bill ID": ("/cancel-bill", "sale_id", "Cancel Bill", 7),
    "Sale ID": ("/cancel-bill", "sale_id", "Cancel Bill", 7),
}

DELETE_ROUTES = {
    "/delete-fuel": ("fuels", "fuel_id", "fuel_id", "/fuel"),
    "/delete-customer": ("customers", "customer_id", "customer_id", "/customers"),
    "/delete-employee": ("employees", "employee_id", "employee_id", "/employees"),
}

EDIT_URLS = {
    "fuel_id": "/edit-fuel",
    "customer_id": "/edit-customer",
    "employee_id": "/edit-employee",
}

UPDATE_PATHS = {
    "/update-fuel",
    "/update-customer",
    "/update-employee",
}

EDIT_CONFIG = {
    "fuel": {
        "table": "fuels", "id": "fuel_id", "back": "/fuel",
        "title": "Edit Fuel",
        "fields": [
            ("fuel_name", "Fuel Name", "text"),
            ("price", "Price Per Litre (Rs.)", "number"),
            ("stock", "Available Stock (Litres)", "number"),
        ],
    },
    "customer": {
        "table": "customers", "id": "customer_id", "back": "/customers",
        "title": "Edit Customer",
        "fields": [
            ("name", "Customer Name", "text"),
            ("phone", "Phone Number", "text"),
        ],
    },
    "employee": {
        "table": "employees", "id": "employee_id", "back": "/employees",
        "title": "Edit Employee",
        "fields": [
            ("name", "Employee Name", "text"),
            ("phone", "Phone Number", "text"),
            ("designation", "Designation", "text"),
        ],
    },
}


def themed_page(title, body):
    return f"""<!DOCTYPE html>
<html><head><meta charset="UTF-8"><title>FUELX | {html.escape(title)}</title></head>
<body style="margin:0;min-height:100vh;display:flex;align-items:center;justify-content:center;background:radial-gradient(circle at top left,#3a2008,#0d0905 60%);font-family:Arial,sans-serif;color:#fff;">
<div style="width:100%;max-width:460px;background:#1a1410;border:1px solid #3a2a18;border-radius:18px;padding:32px;box-shadow:0 20px 60px rgba(0,0,0,.5);">
<h2 style="margin-top:0;color:#ffd27a;">{title}</h2>{body}</div></body></html>"""


def action_cell(field, value, delete_html):
    edit_url = EDIT_URLS.get(field)
    edit_html = ""
    if edit_url:
        edit_html = (
            f'<a href="{edit_url}?id={value}" '
            'style="display:inline-flex;align-items:center;justify-content:center;'
            'height:32px;min-width:65px;padding:0 12px;box-sizing:border-box;'
            'background:#f59e0b;color:#1a1208;border-radius:6px;font-weight:600;'
            'text-decoration:none;font-size:13px;white-space:nowrap;">Edit</a>'
        )
    return (
        '<div style="display:flex;flex-direction:row;align-items:center;'
        'gap:8px;flex-wrap:nowrap;">' + edit_html +
        f'<div style="display:inline-flex;align-items:center;">{delete_html}</div></div>'
    )


def delete_form(action, field, value, label):
    message = (
        "Is bill ko cancel karna hai? Fuel stock wapas add ho jayega."
        if label == "Cancel Bill" else "Pakka delete karna hai?"
    )
    return f"""
<form method="POST" action="{action}" style="margin:0"
      onsubmit="return confirm('{message}');">
<input type="hidden" name="{field}" value="{value}">
<button type="submit" style="background:#dc2626;color:#fff;border:none;padding:6px 12px;border-radius:6px;cursor:pointer;font-weight:600;">{label}</button>
</form>"""


def make_table(headers, records, raw_columns=None):
    headers = list(headers)
    records = [list(row) for row in records]
    rule = DELETE_RULES.get(headers[0]) if headers else None

    if rule and len(headers) == rule[3]:
        action, field, label, _ = rule
        headers.append("Action")
        records = [
            row + [action_cell(field, row[0], delete_form(action, field, row[0], label))]
            for row in records
        ]
        raw_columns = set(raw_columns or ()) | {len(headers) - 1}

    raw_columns = set(raw_columns or ())
    header_html = "".join(f"<th>{html.escape(str(h))}</th>" for h in headers)
    rows_html = ""
    for record in records:
        rows_html += "<tr>"
        for index, value in enumerate(record):
            if index in raw_columns:
                rows_html += f"<td>{value}</td>"
            else:
                rows_html += f"<td>{html.escape(str(value))}</td>"
        rows_html += "</tr>"

    if not records:
        rows_html = (
            f"<tr><td colspan='{len(headers)}'>No records available.</td></tr>"
        )

    return f"<table border='1' cellpadding='10' cellspacing='0'><tr>{header_html}</tr>{rows_html}</table>"


def send_csv(handler, filename, headers, records):
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(headers)
    writer.writerows(records)
    data = output.getvalue().encode("utf-8-sig")

    handler.send_response(200)
    handler.send_header("Content-Type", "text/csv; charset=utf-8")
    handler.send_header("Content-Disposition", f'attachment; filename="{filename}"')
    handler.send_header("Content-Length", str(len(data)))
    handler.end_headers()
    handler.wfile.write(data)


def get_session_id(handler):
    cookie = handler.headers.get("Cookie", "")
    for item in cookie.split(";"):
        item = item.strip()
        if item.startswith("session="):
            return item.split("=", 1)[1]
    return ""


def is_logged_in(handler):
    return get_session_id(handler) in sessions


def redirect(handler, location):
    handler.send_response(303)
    handler.send_header("Location", location)
    handler.end_headers()


def pdf_value(value):
    if value is None or value == "":
        return "-"
    if isinstance(value, float):
        return f"{value:,.2f}"
    return str(value)


def make_pdf_table(headers, records, widths=None, font_size=8):
    """Create a dark-gold themed ReportLab table."""
    safe_rows = [[Paragraph(html.escape(str(h)), ParagraphStyle(
        "PDFHeader", fontName="Helvetica-Bold", fontSize=font_size,
        leading=font_size + 3, textColor=PDF_GOLD
    )) for h in headers]]

    cell_style = ParagraphStyle(
        "PDFCell", fontName="Helvetica", fontSize=font_size,
        leading=font_size + 3, textColor=PDF_TEXT, wordWrap="CJK"
    )

    for row in records:
        safe_rows.append([
            Paragraph(html.escape(pdf_value(value)), cell_style)
            for value in row
        ])

    if len(safe_rows) == 1:
        safe_rows.append([
            Paragraph("No records available.", cell_style)
            for _ in headers
        ])

    table = Table(safe_rows, colWidths=widths, repeatRows=1, hAlign="LEFT")
    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), PDF_PANEL_ALT),
        ("BACKGROUND", (0, 1), (-1, -1), PDF_PANEL),
        ("TEXTCOLOR", (0, 0), (-1, 0), PDF_GOLD),
        ("GRID", (0, 0), (-1, -1), 0.45, PDF_LINE),
        ("LINEBELOW", (0, 0), (-1, 0), 1.2, PDF_ORANGE),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LEFTPADDING", (0, 0), (-1, -1), 7),
        ("RIGHTPADDING", (0, 0), (-1, -1), 7),
        ("TOPPADDING", (0, 0), (-1, -1), 7),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1),
         [PDF_PANEL, colors.HexColor("#19140e")]),
    ]))
    return table


def send_pdf_report(handler, filename, title, sections, summary=None,
                    page_size=A4, landscape_mode=False):
    """Build and send a FUELX branded dark black-and-gold PDF."""
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=page_size,
        rightMargin=15 * mm,
        leftMargin=15 * mm,
        topMargin=25 * mm,
        bottomMargin=20 * mm,
        title=f"FUELX | {title}",
        author="FUELX Command Center",
    )

    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        "FuelxTitle", parent=styles["Title"], fontName="Helvetica-Bold",
        fontSize=21, leading=26, alignment=TA_LEFT,
        textColor=PDF_GOLD, spaceAfter=5
    )
    subtitle_style = ParagraphStyle(
        "FuelxSubtitle", parent=styles["Normal"], fontName="Helvetica",
        fontSize=8, leading=12, textColor=PDF_MUTED, spaceAfter=15
    )
    section_style = ParagraphStyle(
        "FuelxSection", parent=styles["Heading2"],
        fontName="Helvetica-Bold", fontSize=12, leading=16,
        textColor=PDF_ORANGE, spaceBefore=13, spaceAfter=8
    )
    small_style = ParagraphStyle(
        "FuelxSmall", parent=styles["Normal"],
        fontName="Helvetica", fontSize=8, leading=12,
        textColor=PDF_MUTED
    )

    story = [
        Paragraph("FUELX", ParagraphStyle(
            "Brand", parent=styles["Normal"], fontName="Helvetica-Bold",
            fontSize=10, textColor=PDF_ORANGE, tracking=3
        )),
        Paragraph(html.escape(title), title_style),
        Paragraph(
            "COMMAND CENTER  |  GENERATED " +
            datetime.now().strftime("%d %b %Y, %I:%M %p"),
            subtitle_style
        ),
    ]

    if summary:
        story.append(Paragraph("BUSINESS OVERVIEW", section_style))
        summary_rows = []
        for label, value in summary:
            summary_rows.append([
                Paragraph(html.escape(str(label)), small_style),
                Paragraph(html.escape(pdf_value(value)), ParagraphStyle(
                    "SummaryValue", parent=small_style,
                    fontName="Helvetica-Bold", textColor=PDF_GOLD
                ))
            ])
        summary_table = Table(summary_rows, colWidths=[doc.width * .55, doc.width * .45])
        summary_table.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, -1), PDF_PANEL),
            ("BOX", (0, 0), (-1, -1), .7, PDF_LINE),
            ("INNERGRID", (0, 0), (-1, -1), .35, PDF_LINE),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("LEFTPADDING", (0, 0), (-1, -1), 9),
            ("RIGHTPADDING", (0, 0), (-1, -1), 9),
            ("TOPPADDING", (0, 0), (-1, -1), 7),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
        ]))
        story.extend([summary_table, Spacer(1, 8)])

    for section_title, headers, records in sections:
        story.append(Paragraph(html.escape(section_title), section_style))
        story.append(make_pdf_table(headers, records, font_size=7 if landscape_mode else 8))
        story.append(Spacer(1, 7))

    def draw_page(canvas, document):
        canvas.saveState()
        width, height = page_size
        canvas.setFillColor(PDF_BG)
        canvas.rect(0, 0, width, height, fill=1, stroke=0)
        # Repaint the page background behind the already laid-out content.
        # The story is drawn after this callback by ReportLab's page template.
        canvas.setStrokeColor(PDF_LINE)
        canvas.setLineWidth(.6)
        canvas.line(15 * mm, 15 * mm, width - 15 * mm, 15 * mm)
        canvas.setFont("Helvetica", 7)
        canvas.setFillColor(PDF_MUTED)
        canvas.drawString(15 * mm, 10 * mm, "FUELX COMMAND CENTER  |  CONFIDENTIAL BUSINESS REPORT")
        canvas.drawRightString(width - 15 * mm, 10 * mm, f"PAGE {document.page}")
        canvas.restoreState()

    # Use a page callback that paints the dark background first, then the story.
    doc.build(story, onFirstPage=draw_page, onLaterPages=draw_page)
    data = buffer.getvalue()

    handler.send_response(200)
    handler.send_header("Content-Type", "application/pdf")
    handler.send_header("Content-Disposition", f'attachment; filename="{filename}"')
    handler.send_header("Content-Length", str(len(data)))
    handler.end_headers()
    handler.wfile.write(data)


def fetch_sales():
    conn = get_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT sales.sale_id, customers.name, fuels.fuel_name,
                   sales.quantity, sales.price_per_litre,
                   sales.total_amount, sales.sale_date
            FROM sales
            LEFT JOIN customers ON sales.customer_id = customers.customer_id
            INNER JOIN fuels ON sales.fuel_id = fuels.fuel_id
            ORDER BY sales.sale_id DESC
        """)
        rows = cursor.fetchall()
        return [
            (row[0], row[1] or "Walk-in Customer", row[2],
             row[3], row[4], row[5], row[6])
            for row in rows
        ]
    finally:
        conn.close()


def fetch_stock():
    conn = get_connection()
    try:
        return conn.execute("""
            SELECT fuel_id, fuel_name, price, stock
            FROM fuels ORDER BY fuel_id
        """).fetchall()
    finally:
        conn.close()


def fetch_customers():
    conn = get_connection()
    try:
        return conn.execute("""
            SELECT customer_id, name, phone
            FROM customers ORDER BY customer_id
        """).fetchall()
    finally:
        conn.close()


def fetch_employees():
    conn = get_connection()
    try:
        return conn.execute("""
            SELECT employee_id, name, phone, designation
            FROM employees ORDER BY employee_id
        """).fetchall()
    finally:
        conn.close()


def fetch_business_summary():
    conn = get_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT COUNT(*), COALESCE(SUM(total_amount), 0),
                   COALESCE(SUM(quantity), 0)
            FROM sales
        """)
        bills, revenue, quantity = cursor.fetchone()
        customers = cursor.execute("SELECT COUNT(*) FROM customers").fetchone()[0]
        employees = cursor.execute("SELECT COUNT(*) FROM employees").fetchone()[0]
        stock = cursor.execute(
            "SELECT COALESCE(SUM(stock), 0) FROM fuels"
        ).fetchone()[0]
        fuel_sales = cursor.execute("""
            SELECT fuels.fuel_name,
                   COALESCE(SUM(sales.quantity), 0),
                   COALESCE(SUM(sales.total_amount), 0)
            FROM fuels
            LEFT JOIN sales ON fuels.fuel_id = sales.fuel_id
            GROUP BY fuels.fuel_id, fuels.fuel_name
            ORDER BY fuels.fuel_name
        """).fetchall()
        stock_rows = cursor.execute("""
            SELECT fuel_name, price, stock
            FROM fuels ORDER BY fuel_name
        """).fetchall()
        return {
            "bills": bills, "revenue": revenue, "quantity": quantity,
            "customers": customers, "employees": employees, "stock": stock,
            "fuel_sales": fuel_sales, "stock_rows": stock_rows
        }
    finally:
        conn.close()

def fetch_dashboard_analytics():
    conn = get_connection()

    try:
        cursor = conn.cursor()

        today = datetime.now().date()

        # ---------------- DAILY SALES (LAST 7 DAYS) ----------------

        daily_dates = [
            today - timedelta(days=i)
            for i in range(6, -1, -1)
        ]

        daily_map = {
            date.strftime("%Y-%m-%d"): 0
            for date in daily_dates
        }

        start_date = daily_dates[0].strftime("%Y-%m-%d")
        end_date = today.strftime("%Y-%m-%d")

        cursor.execute("""
            SELECT date(sale_date), COALESCE(SUM(total_amount), 0)
            FROM sales
            WHERE date(sale_date) BETWEEN ? AND ?
            GROUP BY date(sale_date)
        """, (start_date, end_date))

        for sale_date, revenue in cursor.fetchall():
            if sale_date in daily_map:
                daily_map[sale_date] = round(float(revenue), 2)

        daily_labels = [
            date.strftime("%d %b")
            for date in daily_dates
        ]

        daily_values = [
            daily_map[date.strftime("%Y-%m-%d")]
            for date in daily_dates
        ]

        # ---------------- MONTHLY REVENUE (LAST 6 MONTHS) ----------------

        current_month = today.year * 12 + today.month - 1

        month_dates = []

        for i in range(5, -1, -1):
            month_index = current_month - i
            year = month_index // 12
            month = month_index % 12 + 1

            month_dates.append(
                datetime(year, month, 1).date()
            )

        monthly_map = {
            date.strftime("%Y-%m"): 0
            for date in month_dates
        }

        monthly_start = month_dates[0].strftime("%Y-%m-%d")

        cursor.execute("""
            SELECT strftime('%Y-%m', sale_date),
                   COALESCE(SUM(total_amount), 0)
            FROM sales
            WHERE date(sale_date) >= ?
              AND date(sale_date) <= ?
            GROUP BY strftime('%Y-%m', sale_date)
        """, (monthly_start, end_date))

        for month_key, revenue in cursor.fetchall():
            if month_key in monthly_map:
                monthly_map[month_key] = round(float(revenue), 2)

        monthly_labels = [
            date.strftime("%b %Y")
            for date in month_dates
        ]

        monthly_values = [
            monthly_map[date.strftime("%Y-%m")]
            for date in month_dates
        ]

        # ---------------- FUEL-WISE SALES ----------------

        cursor.execute("""
            SELECT fuels.fuel_name,
                   COALESCE(SUM(sales.quantity), 0)
            FROM sales
            INNER JOIN fuels
                ON sales.fuel_id = fuels.fuel_id
            GROUP BY fuels.fuel_id, fuels.fuel_name
            HAVING SUM(sales.quantity) > 0
            ORDER BY SUM(sales.quantity) DESC
        """)

        fuel_rows = cursor.fetchall()

        fuel_labels = [
            str(row[0])
            for row in fuel_rows
        ]

        fuel_values = [
            round(float(row[1]), 2)
            for row in fuel_rows
        ]

        return {
            "dailyLabels": daily_labels,
            "dailyRevenue": daily_values,
            "monthlyLabels": monthly_labels,
            "monthlyRevenue": monthly_values,
            "fuelLabels": fuel_labels,
            "fuelSales": fuel_values
        }

    finally:
        conn.close()

class FuelXHandler(BaseHTTPRequestHandler):

    def do_GET(self):
        requested_path = self.path.partition("?")[0]

        if requested_path == "/static/theme.css":
            try:
                css_content = THEME_FILE.read_bytes()
                self.send_response(200)
                self.send_header("Content-Type", "text/css; charset=utf-8")
                self.send_header("Content-Length", str(len(css_content)))
                self.send_header("Cache-Control", "no-cache")
                self.end_headers()
                self.wfile.write(css_content)
            except FileNotFoundError:
                self.send_error(404, "FUELX theme.css file not found")
            return
        
        if requested_path.startswith("/static/"):
            try:
                static_dir = (BASE_DIR / "static").resolve()
                file_path = (BASE_DIR / requested_path.lstrip("/")).resolve()

                if static_dir not in file_path.parents:
                    self.send_error(403, "Access denied")
                    return

                if not file_path.is_file():
                    self.send_error(404, "Static file not found")
                    return

                file_content = file_path.read_bytes()
                content_type = mimetypes.guess_type(str(file_path))[0]

                self.send_response(200)
                self.send_header(
                    "Content-Type",
                    content_type or "application/octet-stream"
                )
                self.send_header(
                    "Content-Length",
                    str(len(file_content))
                )
                self.end_headers()
                self.wfile.write(file_content)

            except Exception as error:
                print("Static file error:", error)
                self.send_error(500, "Unable to load static file")

            return

        # All CSV and PDF exports require an active admin session.
        export_routes = {
            "/export-sales", "/export-stock",
            "/export-customers", "/export-employees",
            "/pdf-sales", "/pdf-stock", "/pdf-customers",
            "/pdf-employees", "/pdf-summary"
        }
        if requested_path in export_routes:
            if not is_logged_in(self):
                redirect(self, "/")
                return
            try:
                self.handle_export(requested_path)
            except sqlite3.Error:
                self.send_error(500, "Report database error")
            except Exception as error:
                print("Report export error:", error)
                self.send_error(500, "Unable to generate report")
            return

        if requested_path.startswith("/edit-"):
            self.handle_edit_page()
            return

        if requested_path == "/":
            try:
                page = HTML_FILE.read_text(encoding="utf-8")

                query = parse_qs(self.path.partition("?")[2])

                if query.get("error") == ["1"]:
                    error_message = """
                    <div style="background:#fee2e2;color:#b91c1c;
                    border:1px solid #ef4444;padding:12px;
                    border-radius:8px;margin:12px 0;
                    text-align:center;font-weight:600;">
                    Incorrect username or password! Please try again.
                    </div>
                    """
                    page = page.replace("</body>", error_message + "</body>")

                send_html(self, page)

            except FileNotFoundError:
                self.send_error(404, "Login page not found")

            return
        if not is_logged_in(self):
            redirect(self, "/")
            return

        if requested_path == "/analytics-data":
            try:
                analytics = fetch_dashboard_analytics()
                send_json(self, analytics)
            except sqlite3.Error as error:
                print("Analytics database error:", error)
                send_json(
                    self,
                    {"error": "Unable to load analytics data"},
                    500
                )
            return

        if requested_path == "/dashboard":
            # yahan tumhara existing dashboard code
       
    

            if requested_path == "/dashboard":
                self.serve_template(DASHBOARD_FILE, "Dashboard not found")
            return

        if requested_path == "/fuel":
            self.serve_fuel()
            return

        if requested_path == "/stock":
            self.serve_stock()
            return

        if requested_path == "/customers":
            self.serve_customers()
            return

        if requested_path == "/billing":
            self.serve_billing()
            return

        if requested_path == "/employees":
            self.serve_employees()
            return

        if requested_path == "/sales":
            self.serve_sales()
            return

        if requested_path == "/reports":
            self.serve_reports()
            return

        if requested_path == "/logout":
            session_id = get_session_id(self)
            sessions.pop(session_id, None)
            self.send_response(303)
            self.send_header("Set-Cookie", "session=; Max-Age=0; Path=/")
            self.send_header("Location", "/")
            self.end_headers()
            return
        if requested_path == "/about":

            if not is_logged_in(self):
                redirect(self, "/")
                return

            try:
                send_html(self, (BASE_DIR / "templates" / "about.html").read_text(encoding="utf-8"))
            except FileNotFoundError:
                self.send_error(404, "About page not found")

            return       
        self.send_error(404, "Page not found")

    def serve_template(self, file_path, error_message):
        try:
            send_html(self, file_path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            self.send_error(404, error_message)

    def serve_fuel(self):
        try:
            page = FUEL_FILE.read_text(encoding="utf-8")
            conn = get_connection()
            try:
                fuels = conn.execute("""
                    SELECT fuel_id, fuel_name, price, stock
                    FROM fuels ORDER BY fuel_id
                """).fetchall()
            finally:
                conn.close()
            records = [
                [r[0], r[1], f"Rs. {r[2]:.2f}", f"{r[3]:.2f} Litres"]
                for r in fuels
            ]
            page = page.replace("Records will appear here.", make_table(
                ["Fuel ID", "Fuel Name", "Price Per Litre", "Available Stock"],
                records
            ))
            send_html(self, page)
        except FileNotFoundError:
            self.send_error(404, "Fuel page not found")
        except sqlite3.Error:
            self.send_error(500, "Fuel database error")

    def serve_stock(self):
        conn = None
        try:
            page = STOCK_FILE.read_text(encoding="utf-8")
            conn = get_connection()
            cursor = conn.cursor()

            fuels = cursor.execute("""
                SELECT fuel_id, fuel_name FROM fuels ORDER BY fuel_name
            """).fetchall()
            options = "".join(
                f'<option value="{r[0]}">{html.escape(str(r[1]))}</option>'
                for r in fuels
            ) or '<option value="">No fuel available</option>'

            stock_records = cursor.execute("""
                SELECT fuel_id, fuel_name, price, stock
                FROM fuels ORDER BY fuel_id
            """).fetchall()

            stock_rows, tank_cards, low_stock_fuels = [], [], []
            for fuel_id, fuel_name, price, available_stock in stock_records:
                status = "LOW STOCK" if available_stock < LOW_STOCK_LIMIT else "Normal"
                if available_stock < LOW_STOCK_LIMIT:
                    low_stock_fuels.append((fuel_name, available_stock))
                stock_rows.append([
                    fuel_id, fuel_name, f"Rs. {price:.2f}",
                    f"{available_stock:.2f} Litres", status
                ])

                name = str(fuel_name).strip().lower()
                if "biodiesel" in name:
                    capacity, liquid_class = 10000, "biodiesel"
                elif "diesel" in name:
                    capacity, liquid_class = 50000, "diesel"
                elif "petrol" in name:
                    capacity, liquid_class = 50000, "petrol"
                else:
                    capacity, liquid_class = None, "petrol"

                safe_name = html.escape(str(fuel_name))
                quantity = max(0.0, float(available_stock or 0))
                if capacity is not None:
                    percentage = min(100.0, quantity / capacity * 100)
                    fill_height = f"{percentage:.2f}%"
                    if quantity > capacity:
                        tank_status, status_color = "OVER CAPACITY", "#ff8b6b"
                    elif percentage <= 20:
                        tank_status, status_color = "LOW LEVEL", "#ff8b6b"
                    else:
                        tank_status, status_color = "NORMAL LEVEL", "#8bd5a5"
                    tank_cards.append(f"""
<div class="tank-card">
<div class="tank-name">{safe_name}</div>
<div class="tank-capacity">Tank Capacity: {capacity:,.0f} Litres</div>
<div class="tank"><div class="tank-fill {liquid_class}" style="height:{fill_height};"></div></div>
<div class="tank-percentage">{percentage:.1f}%</div>
<div class="tank-quantity">{quantity:,.2f} / {capacity:,.0f} Litres</div>
<div class="tank-status" style="color:{status_color};">{tank_status}</div>
</div>""")
                else:
                    tank_cards.append(f"""
<div class="tank-card"><div class="tank-name">{safe_name}</div>
<div class="tank-capacity">Capacity not configured</div>
<div class="tank-quantity">Available: {quantity:,.2f} Litres</div>
<div class="tank-status">SET CAPACITY</div></div>""")

            tank_visualization = "".join(tank_cards) or (
                '<p style="color:#aaa096;">No fuel records available to display tanks.</p>'
            )
            stock_table = make_table(
                ["Fuel ID", "Fuel Name", "Price Per Litre", "Available Stock", "Stock Status"],
                stock_rows
            )

            if low_stock_fuels:
                items = "".join(
                    f"<li><strong>{html.escape(str(name))}</strong>: {qty:.2f} Litres available "
                    f"(Warning limit: {LOW_STOCK_LIMIT} Litres)</li>"
                    for name, qty in low_stock_fuels
                )
                alert_html = f"""
<div style="color:#b91c1c;background:#fee2e2;border:1px solid #ef4444;padding:15px;margin-bottom:20px;">
<strong>LOW STOCK ALERT!</strong><p>The following fuel stock is below the warning limit of {LOW_STOCK_LIMIT} Litres:</p>
<ul>{items}</ul></div>"""
            else:
                alert_html = f"""
<div style="color:#166534;background:#dcfce7;border:1px solid #22c55e;padding:15px;margin-bottom:20px;">
<strong>Normal Stock</strong><p>All available fuel types have stock of {LOW_STOCK_LIMIT} Litres or above.</p></div>"""

            history = cursor.execute("""
                SELECT stock_history.history_id, fuels.fuel_name,
                       stock_history.quantity_added, stock_history.entry_date
                FROM stock_history
                INNER JOIN fuels ON stock_history.fuel_id = fuels.fuel_id
                ORDER BY stock_history.history_id DESC
            """).fetchall()
            history_table = make_table(
                ["History ID", "Fuel Name", "Quantity Added", "Date"],
                [[r[0], r[1], f"{r[2]:.2f} Litres", r[3]] for r in history]
            )
            conn.close()
            conn = None

            replacements = {
                "<!--FUEL_OPTIONS-->": options,
                "<!--TANK_VISUALIZATION-->": tank_visualization,
                "<!--STOCK_RECORDS-->": stock_table,
                "<!--STOCK_HISTORY-->": history_table,
                "<!--STOCK_ALERTS-->": alert_html,
            }
            for old, new in replacements.items():
                page = page.replace(old, new)
            send_html(self, page)
        except FileNotFoundError:
            self.send_error(404, "Stock page not found")
        except sqlite3.Error:
            self.send_error(500, "Stock database error")
        finally:
            if conn:
                conn.close()

    def serve_customers(self):
        try:
            page = CUSTOMER_FILE.read_text(encoding="utf-8")
            rows = fetch_customers()
            table = make_table(
                ["Customer ID", "Customer Name", "Phone Number"], rows
            )
            page = page.replace("<!--CUSTOMER_RECORDS-->", table)
            send_html(self, page)
        except FileNotFoundError:
            self.send_error(404, "Customer page not found")
        except sqlite3.Error:
            self.send_error(500, "Customer database error")

    def serve_billing(self):
        try:
            page = BILLING_FILE.read_text(encoding="utf-8")
            conn = get_connection()
            try:
                customers = conn.execute(
                    "SELECT customer_id, name FROM customers ORDER BY name"
                ).fetchall()
                fuels = conn.execute(
                    "SELECT fuel_id, fuel_name FROM fuels ORDER BY fuel_name"
                ).fetchall()
                sales = conn.execute("""
                    SELECT sales.sale_id, customers.name, fuels.fuel_name,
                           sales.quantity, sales.price_per_litre,
                           sales.total_amount, sales.sale_date
                    FROM sales
                    LEFT JOIN customers ON sales.customer_id = customers.customer_id
                    INNER JOIN fuels ON sales.fuel_id = fuels.fuel_id
                    ORDER BY sales.sale_id DESC LIMIT 20
                """).fetchall()
            finally:
                conn.close()

            customer_options = "".join(
                f'<option value="{r[0]}">{html.escape(str(r[1]))}</option>'
                for r in customers
            )
            fuel_options = "".join(
                f'<option value="{r[0]}">{html.escape(str(r[1]))}</option>'
                for r in fuels
            )
            sales_rows = [
                [r[0], r[1] or "Walk-in Customer", r[2], f"{r[3]:.2f} L",
                 f"Rs. {r[4]:.2f}", f"Rs. {r[5]:.2f}", r[6]]
                for r in sales
            ]
            sales_table = make_table(
                ["Bill ID", "Customer", "Fuel", "Quantity",
                 "Price/Litre", "Total Amount", "Date"],
                sales_rows
            )
            page = page.replace("<!--CUSTOMER_OPTIONS-->", customer_options)
            page = page.replace("<!--BILL_FUEL_OPTIONS-->", fuel_options)
            page = page.replace("<!--SALES_RECORDS-->", sales_table)
            send_html(self, page)
        except FileNotFoundError:
            self.send_error(404, "Billing page not found")
        except sqlite3.Error:
            self.send_error(500, "Billing database error")

    def serve_employees(self):
        try:
            page = EMPLOYEE_FILE.read_text(encoding="utf-8")
            rows = fetch_employees()
            table = make_table(
                ["Employee ID", "Employee Name", "Phone Number", "Designation"],
                rows
            )
            page = page.replace("<!--EMPLOYEE_RECORDS-->", table)
            send_html(self, page)
        except FileNotFoundError:
            self.send_error(404, "Employee page not found")
        except sqlite3.Error:
            self.send_error(500, "Employee database error")

    def serve_sales(self):
        try:
            sales_file = BASE_DIR / "templates" / "sales.html"
            page = sales_file.read_text(encoding="utf-8")
            sales = fetch_sales()
            rows = [
                [r[0], r[1], r[2], f"{r[3]:.2f} L",
                 f"Rs. {r[4]:.2f}", f"Rs. {r[5]:.2f}", r[6]]
                for r in sales
            ]
            table = make_table(
                ["Sale ID", "Customer", "Fuel", "Quantity",
                 "Price/Litre", "Total Amount", "Date"],
                rows
            )
            page = page.replace("<!--SALES_RECORDS-->", table)
            send_html(self, page)
        except FileNotFoundError:
            self.send_error(404, "Sales page not found")
        except sqlite3.Error:
            self.send_error(500, "Sales database error")

    def serve_reports(self):
        conn = None
        try:
            page = REPORTS_FILE.read_text(encoding="utf-8")
            data = fetch_business_summary()
            fuel_rows = [
                [r[0], f"{r[1]:.2f} Litres", f"Rs. {r[2]:.2f}"]
                for r in data["fuel_sales"]
            ]
            fuel_table = make_table(
                ["Fuel Name", "Quantity Sold", "Total Revenue"], fuel_rows
            )
            stock_rows = [
                [r[0], f"Rs. {r[1]:.2f}", f"{r[2]:.2f} Litres"]
                for r in data["stock_rows"]
            ]
            stock_table = make_table(
                ["Fuel Name", "Price Per Litre", "Available Stock"], stock_rows
            )
            replacements = {
                "<!--TOTAL_REVENUE-->": f"Rs. {data['revenue']:.2f}",
                "<!--TOTAL_BILLS-->": str(data["bills"]),
                "<!--TOTAL_FUEL_SOLD-->": f"{data['quantity']:.2f} L",
                "<!--AVAILABLE_STOCK-->": f"{data['stock']:.2f} L",
                "<!--TOTAL_CUSTOMERS-->": str(data["customers"]),
                "<!--TOTAL_EMPLOYEES-->": str(data["employees"]),
                "<!--FUEL_SALES_REPORT-->": fuel_table,
                "<!--STOCK_REPORT-->": stock_table,
            }
            for old, new in replacements.items():
                page = page.replace(old, new)
            send_html(self, page)
        except FileNotFoundError:
            self.send_error(404, "Reports template not found")
        except sqlite3.Error:
            self.send_error(500, "Reports database error")

    def handle_export(self, route):
        if route == "/export-sales":
            send_csv(self, "FUELX_Sales_Report.csv",
                     ["Sale ID", "Customer Name", "Fuel Name", "Quantity",
                      "Price Per Litre", "Total Amount", "Sale Date"],
                     fetch_sales())
            return

        if route == "/export-stock":
            send_csv(self, "FUELX_Stock_Report.csv",
                     ["Fuel ID", "Fuel Name", "Price Per Litre", "Available Stock"],
                     fetch_stock())
            return

        if route == "/export-customers":
            send_csv(self, "FUELX_Customer_Report.csv",
                     ["Customer ID", "Customer Name", "Phone Number"],
                     fetch_customers())
            return

        if route == "/export-employees":
            send_csv(self, "FUELX_Employee_Report.csv",
                     ["Employee ID", "Employee Name", "Phone Number", "Designation"],
                     fetch_employees())
            return

        if route == "/pdf-sales":
            rows = [
                [r[0], r[1], r[2], f"{r[3]:,.2f}", f"Rs. {r[4]:,.2f}",
                 f"Rs. {r[5]:,.2f}", r[6]]
                for r in fetch_sales()
            ]
            send_pdf_report(
                self, "FUELX_Sales_Report.pdf", "Sales Report",
                [("SALES TRANSACTIONS",
                  ["Sale ID", "Customer", "Fuel", "Quantity",
                   "Price/Litre", "Total", "Sale Date"], rows)],
                page_size=landscape(A4), landscape_mode=True
            )
            return

        if route == "/pdf-stock":
            rows = [
                [r[0], r[1], f"Rs. {r[2]:,.2f}", f"{r[3]:,.2f} Litres"]
                for r in fetch_stock()
            ]
            send_pdf_report(
                self, "FUELX_Stock_Report.pdf", "Stock Report",
                [("CURRENT FUEL INVENTORY",
                  ["Fuel ID", "Fuel Name", "Price/Litre", "Available Stock"], rows)]
            )
            return

        if route == "/pdf-customers":
            send_pdf_report(
                self, "FUELX_Customer_Report.pdf", "Customer Report",
                [("REGISTERED CUSTOMERS",
                  ["Customer ID", "Customer Name", "Phone Number"],
                  fetch_customers())]
            )
            return

        if route == "/pdf-employees":
            send_pdf_report(
                self, "FUELX_Employee_Report.pdf", "Employee Report",
                [("REGISTERED EMPLOYEES",
                  ["Employee ID", "Employee Name", "Phone Number", "Designation"],
                  fetch_employees())]
            )
            return

        if route == "/pdf-summary":
            data = fetch_business_summary()
            summary = [
                ("Total Revenue", f"Rs. {data['revenue']:,.2f}"),
                ("Total Bills", data["bills"]),
                ("Total Fuel Sold", f"{data['quantity']:,.2f} Litres"),
                ("Available Stock", f"{data['stock']:,.2f} Litres"),
                ("Total Customers", data["customers"]),
                ("Total Employees", data["employees"]),
            ]
            fuel_rows = [
                [r[0], f"{r[1]:,.2f} Litres", f"Rs. {r[2]:,.2f}"]
                for r in data["fuel_sales"]
            ]
            stock_rows = [
                [r[0], f"Rs. {r[1]:,.2f}", f"{r[2]:,.2f} Litres"]
                for r in data["stock_rows"]
            ]
            send_pdf_report(
                self, "FUELX_Business_Summary.pdf", "Business Summary",
                [
                    ("FUEL-WISE SALES PERFORMANCE",
                     ["Fuel Name", "Quantity Sold", "Total Revenue"], fuel_rows),
                    ("CURRENT STOCK STATUS",
                     ["Fuel Name", "Price/Litre", "Available Stock"], stock_rows),
                ],
                summary=summary
            )
            return

    def handle_edit_page(self):
        if not is_logged_in(self):
            redirect(self, "/")
            return

        path_part, _, query = self.path.partition("?")
        kind = path_part[len("/edit-"):]
        cfg = EDIT_CONFIG.get(kind)
        if not cfg:
            self.send_error(404, "Page not found")
            return

        try:
            record_id = int(parse_qs(query).get("id", ["0"])[0])
            columns = ", ".join(field[0] for field in cfg["fields"])
            conn = get_connection()
            try:
                row = conn.execute(
                    f"SELECT {columns} FROM {cfg['table']} WHERE {cfg['id']} = ?",
                    (record_id,)
                ).fetchone()
            finally:
                conn.close()
        except (ValueError, sqlite3.Error):
            self.send_error(400, "Invalid request")
            return

        if not row:
            send_html(self, themed_page(
                "Record not found",
                f'<a href="{cfg["back"]}" style="color:#ffd27a;">Go Back</a>'
            ), 404)
            return

        inputs = ""
        for (name, label, input_type), value in zip(cfg["fields"], row):
            extra = ' step="0.01" min="0"' if input_type == "number" else ""
            inputs += f"""
<label style="display:block;margin:14px 0 6px;color:#ffd27a;font-weight:bold;font-size:14px;">{label}</label>
<input type="{input_type}" name="{name}" value="{html.escape(str(value))}" required{extra}
style="width:100%;box-sizing:border-box;padding:12px;border-radius:10px;border:1px solid #4a3620;background:#120d08;color:#fff;font-size:15px;">"""
        body = f"""
<form method="POST" action="/update-{kind}">
<input type="hidden" name="{cfg['id']}" value="{record_id}">
{inputs}
<div style="display:flex;gap:10px;margin-top:24px;">
<button type="submit" style="flex:1;padding:13px;border:none;border-radius:10px;background:linear-gradient(90deg,#ffd166,#ff9f1c);color:#1a1208;font-weight:bold;font-size:15px;cursor:pointer;">Save Changes</button>
<a href="{cfg['back']}" style="flex:1;text-align:center;padding:13px;border-radius:10px;border:1px solid #4a3620;color:#fff;text-decoration:none;font-size:15px;">Cancel</a>
</div></form>"""
        send_html(self, themed_page(cfg["title"], body))

    def handle_update(self, form_data):
        if not is_logged_in(self):
            redirect(self, "/")
            return

        kind = self.path[len("/update-"):]
        cfg = EDIT_CONFIG[kind]
        conn = None
        try:
            record_id = int(form_data.get(cfg["id"], ["0"])[0])
            values = []
            for name, label, input_type in cfg["fields"]:
                raw = form_data.get(name, [""])[0].strip()
                if not raw:
                    raise ValueError(f"{label} khali nahi ho sakta.")
                if input_type == "number":
                    number = float(raw)
                    if name == "price" and number <= 0:
                        raise ValueError("Price 0 se zyada honi chahiye.")
                    if number < 0:
                        raise ValueError(f"{label} negative nahi ho sakta.")
                    values.append(number)
                else:
                    if name == "phone" and len(raw) > 20:
                        raise ValueError("Phone number bahut lamba hai.")
                    values.append(raw)

            assignments = ", ".join(f"{field[0]} = ?" for field in cfg["fields"])
            conn = get_connection()
            cursor = conn.cursor()
            cursor.execute(
                f"UPDATE {cfg['table']} SET {assignments} WHERE {cfg['id']} = ?",
                values + [record_id]
            )
            if cursor.rowcount != 1:
                raise ValueError("Record nahi mila.")
            conn.commit()
            conn.close()
            redirect(self, cfg["back"])
        except ValueError as error:
            if conn:
                conn.rollback()
                conn.close()
            send_html(self, themed_page(
                "Update nahi hua",
                f'<p style="color:#fca5a5;">{html.escape(str(error))}</p>'
                f'<a href="{cfg["back"]}" style="color:#ffd27a;">Go Back</a>'
            ), 400)
        except sqlite3.IntegrityError:
            if conn:
                conn.rollback()
                conn.close()
            send_html(self, themed_page(
                "Update nahi hua",
                '<p style="color:#fca5a5;">Ye value pehle se maujood hai (duplicate).</p>'
                f'<a href="{cfg["back"]}" style="color:#ffd27a;">Go Back</a>'
            ), 400)
        except sqlite3.Error:
            if conn:
                conn.rollback()
                conn.close()
            self.send_error(500, "Unable to update record")

    def handle_delete(self, form_data):
        if not is_logged_in(self):
            redirect(self, "/")
            return
        conn = None
        try:
            conn = get_connection()
            cursor = conn.cursor()
            if self.path == "/cancel-bill":
                sale_id = int(form_data.get("sale_id", ["0"])[0])
                sale = cursor.execute(
                    "SELECT fuel_id, quantity FROM sales WHERE sale_id = ?",
                    (sale_id,)
                ).fetchone()
                if not sale:
                    raise ValueError("Bill not found")
                cursor.execute(
                    "UPDATE fuels SET stock = stock + ? WHERE fuel_id = ?",
                    (sale[1], sale[0])
                )
                cursor.execute("DELETE FROM sales WHERE sale_id = ?", (sale_id,))
                referer = self.headers.get("Referer", "")
                back = "/sales" if referer.endswith("/sales") else "/billing"
            else:
                table, id_col, field, back = DELETE_ROUTES[self.path]
                record_id = int(form_data.get(field, ["0"])[0])
                cursor.execute(
                    f"DELETE FROM {table} WHERE {id_col} = ?",
                    (record_id,)
                )
            conn.commit()
            conn.close()
            redirect(self, back)
        except sqlite3.IntegrityError:
            if conn:
                conn.rollback()
                conn.close()
            send_html(self, """
<h2>Delete nahi ho sakta</h2>
<p>Is record se judi sales ya stock entries maujood hain.</p>
<a href="/dashboard">Back to Dashboard</a>""", 400)
        except ValueError:
            if conn:
                conn.rollback()
                conn.close()
            send_html(self, "<h2>Invalid request.</h2><a href='/dashboard'>Back to Dashboard</a>", 400)
        except sqlite3.Error:
            if conn:
                conn.rollback()
                conn.close()
            self.send_error(500, "Unable to delete record")

    def do_POST(self):
        content_length = int(self.headers.get("Content-Length", 0))
        body = self.rfile.read(content_length).decode("utf-8")
        form_data = parse_qs(body)

        if self.path == "/login":
            username = form_data.get("username", [""])[0].strip()
            password = form_data.get("password", [""])[0]
            password_hash = hashlib.sha256(password.encode("utf-8")).hexdigest()
            try:
                conn = get_connection()
                try:
                    admin = conn.execute("""
                        SELECT admin_id FROM admins
                        WHERE username = ? AND password = ?
                    """, (username, password_hash)).fetchone()
                finally:
                    conn.close()
            except sqlite3.Error:
                self.send_error(500, "Database error")
                return

            if admin:
                session_id = secrets.token_urlsafe(24)
                sessions[session_id] = admin[0]
                self.send_response(303)
                self.send_header(
                    "Set-Cookie",
                    f"session={session_id}; HttpOnly; Path=/; SameSite=Lax"
                )
                self.send_header("Location", "/dashboard")
                self.end_headers()
            else:
                 redirect(self, "/?error=1")
                 return

        if not is_logged_in(self):
            redirect(self, "/")
            return

        if self.path == "/add-fuel":
            fuel_name = form_data.get("fuel_name", [""])[0].strip()
            try:
                price = float(form_data.get("price", ["0"])[0])
                stock = float(form_data.get("stock", ["-1"])[0])
                if not fuel_name or price <= 0 or stock < 0:
                    raise ValueError
                conn = get_connection()
                try:
                    conn.execute("""
                        INSERT INTO fuels (fuel_name, price, stock)
                        VALUES (?, ?, ?)
                    """, (fuel_name, price, stock))
                    conn.commit()
                finally:
                    conn.close()
                redirect(self, "/fuel")
            except ValueError:
                send_html(self, "<h2>Invalid fuel details.</h2>", 400)
            except sqlite3.Error:
                self.send_error(500, "Unable to save fuel")
            return

        if self.path == "/add-stock":
            conn = None
            try:
                fuel_id = int(form_data.get("fuel_id", ["0"])[0])
                quantity = float(form_data.get("quantity", ["0"])[0])
                if fuel_id <= 0 or quantity <= 0:
                    raise ValueError
                conn = get_connection()
                cursor = conn.cursor()
                fuel = cursor.execute(
                    "SELECT fuel_id FROM fuels WHERE fuel_id = ?", (fuel_id,)
                ).fetchone()
                if not fuel:
                    raise ValueError
                cursor.execute(
                    "UPDATE fuels SET stock = stock + ? WHERE fuel_id = ?",
                    (quantity, fuel_id)
                )
                cursor.execute("""
                    INSERT INTO stock_history (fuel_id, quantity_added, entry_date)
                    VALUES (?, ?, datetime('now', 'localtime'))
                """, (fuel_id, quantity))
                conn.commit()
                conn.close()
                redirect(self, "/stock")
            except ValueError:
                if conn:
                    conn.close()
                send_html(self, "<h2>Invalid stock details.</h2><a href='/stock'>Go Back</a>", 400)
            except sqlite3.Error:
                if conn:
                    conn.rollback()
                    conn.close()
                self.send_error(500, "Unable to update stock")
            return

        if self.path == "/add-customer":
            name = form_data.get("customer_name", [""])[0].strip()
            phone = form_data.get("phone", [""])[0].strip()
            if not name or not phone or len(phone) > 20:
                send_html(self, "<h2>Please enter valid customer details.</h2>", 400)
                return
            conn = None
            try:
                conn = get_connection()
                conn.execute(
                    "INSERT INTO customers (name, phone) VALUES (?, ?)",
                    (name, phone)
                )
                conn.commit()
                conn.close()
                redirect(self, "/customers")
            except sqlite3.Error:
                if conn:
                    conn.rollback()
                    conn.close()
                self.send_error(500, "Unable to save customer")
            return

        if self.path == "/add-employee":
            name = form_data.get("employee_name", [""])[0].strip()
            phone = form_data.get("phone", [""])[0].strip()
            designation = form_data.get("designation", [""])[0].strip()
            if not name or not phone or not designation or len(phone) > 20:
                send_html(self, "<h2>Invalid employee details.</h2><a href='/employees'>Go Back</a>", 400)
                return
            conn = None
            try:
                conn = get_connection()
                conn.execute("""
                    INSERT INTO employees (name, phone, designation)
                    VALUES (?, ?, ?)
                """, (name, phone, designation))
                conn.commit()
                conn.close()
                redirect(self, "/employees")
            except sqlite3.Error:
                if conn:
                    conn.rollback()
                    conn.close()
                self.send_error(500, "Unable to save employee")
            return

        if self.path in UPDATE_PATHS:
            self.handle_update(form_data)
            return

        if self.path in DELETE_ROUTES or self.path == "/cancel-bill":
            self.handle_delete(form_data)
            return

        if self.path == "/generate-bill":
            conn = None
            try:
                customer_id = int(form_data.get("customer_id", ["0"])[0])
                fuel_id = int(form_data.get("fuel_id", ["0"])[0])
                quantity = float(form_data.get("quantity", ["0"])[0])
                if customer_id <= 0 or fuel_id <= 0 or quantity <= 0:
                    raise ValueError("Please enter valid billing details.")

                conn = get_connection()
                cursor = conn.cursor()
                cursor.execute("BEGIN IMMEDIATE")

                customer = cursor.execute(
                    "SELECT customer_id FROM customers WHERE customer_id = ?",
                    (customer_id,)
                ).fetchone()
                if not customer:
                    raise ValueError("Customer not found")

                fuel = cursor.execute(
                    "SELECT price, stock FROM fuels WHERE fuel_id = ?",
                    (fuel_id,)
                ).fetchone()
                if not fuel:
                    raise ValueError("Fuel not found")

                price, available_stock = fuel
                if quantity > available_stock:
                    raise ValueError("Insufficient fuel stock")

                total_amount = round(quantity * price, 2)
                cursor.execute("""
                    UPDATE fuels SET stock = stock - ?
                    WHERE fuel_id = ? AND stock >= ?
                """, (quantity, fuel_id, quantity))
                if cursor.rowcount != 1:
                    raise ValueError("Stock update failed")

                cursor.execute("""
                    INSERT INTO sales
                    (customer_id, fuel_id, quantity, price_per_litre, total_amount, sale_date)
                    VALUES (?, ?, ?, ?, ?, datetime('now', 'localtime'))
                """, (customer_id, fuel_id, quantity, price, total_amount))

                conn.commit()
                conn.close()
                redirect(self, "/billing")
            except ValueError as error:
                if conn:
                    conn.rollback()
                    conn.close()
                send_html(self, f"""
<h2>Billing Error</h2><p>{html.escape(str(error))}</p>
<a href="/billing">Go Back</a>""", 400)
            except sqlite3.Error:
                if conn:
                    conn.rollback()
                    conn.close()
                self.send_error(500, "Unable to generate bill")
            return

        self.send_error(404, "Page not found")


if __name__ == "__main__":

    PORT = int(os.environ.get("PORT", 8000))

    server = HTTPServer(("0.0.0.0", PORT), FuelXHandler)

    print("====================================")
    print("       FUELX SERVER STARTED")
    print("====================================")
    print(f"Server running on port: {PORT}")
    print("Local browser: http://127.0.0.1:8000")
    print("====================================")

    try:
        server.serve_forever()

    except KeyboardInterrupt:
        print("\nFUELX SERVER STOPPED")

    finally:
        server.server_close()
