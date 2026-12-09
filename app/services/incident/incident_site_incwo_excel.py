"""Real XLSX report: actual site/work-order pairs and separate unmapped orders."""

from io import BytesIO

from app.services.incident.incident_site_incwo_mapping import coordinate

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter


def _text(cell, value):
    cell.value = str(value if value is not None else "")
    cell.data_type = "s"  # Source values are text, never executable Excel formulas.


def _style(sheet, widths):
    sheet.freeze_panes = "A2"
    sheet.auto_filter.ref = None
    sheet.sheet_view.showGridLines = False
    sheet.print_title_rows = "1:1"
    sheet.print_options.horizontalCentered = True
    sheet.page_setup.orientation = "landscape"
    sheet.page_setup.paperSize = sheet.PAPERSIZE_A4
    sheet.page_setup.fitToWidth = 1
    sheet.page_setup.fitToHeight = 0
    sheet.sheet_properties.pageSetUpPr.fitToPage = True
    sheet.print_area = sheet.dimensions
    edge = Side(style="thin", color="FF000000")
    border = Border(left=edge, right=edge, top=edge, bottom=edge)
    for row in sheet:
        for cell in row:
            cell.border = border
            cell.font = Font(name="Huawei Sans", size=12, color="FF000000")
            cell.alignment = Alignment(
                horizontal="left" if cell.column in {2, 5, 6, 7} else "center",
                vertical="center",
                wrap_text=False,
            )
            if cell.row == 1:
                cell.fill = PatternFill("solid", fgColor="FF1A3A5C")
                cell.font = Font(name="Huawei Sans", size=12, bold=False, color="FFFFFFFF")
                cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=False)
            elif cell.row % 2 == 1:
                cell.fill = PatternFill("solid", fgColor="FFF5F7FA")
    sheet.row_dimensions[1].height = 26
    for index, width in enumerate(widths, 1):
        longest = max(
            len(str(sheet.cell(row, index).value or "")) for row in range(1, sheet.max_row + 1)
        )
        sheet.column_dimensions[get_column_letter(index)].width = min(max(width, longest + 4), 120)
    for index in range(2, sheet.max_row + 1):
        sheet.row_dimensions[index].height = 20


def build_excel(incident, sites, orders, site_rows, other_orders):
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Affected Sites"
    sheet.append(
        [
            "N\u00ba",
            "SITE_NAME",
            "SITE_CODE",
            "INC_WOID",
            "PROVINCE",
            "DISTRICT",
            "COMMUNE",
            "SITE_GRADE",
            "VIP",
            "Longitute",
            "Latitute",
        ]
    )
    for index, item in enumerate(site_rows, 1):
        sheet.append([index])
        values = [
            item["site_name"],
            item["site_code"],
            item["wo_id"] or "",
            item.get("province", ""),
            item.get("district", ""),
            item.get("commune", ""),
            item.get("site_grade", ""),
            item.get("vip", ""),
        ]
        for column, value in enumerate(values, 2):
            _text(sheet.cell(index + 1, column), value)
        sheet.cell(index + 1, 10).value = coordinate(item.get("longitude"), 180)
        sheet.cell(index + 1, 11).value = coordinate(item.get("latitude"), 90)
    _style(sheet, [7, 29, 17, 29, 22, 22, 22, 17, 12, 18, 18])

    summary = workbook.create_sheet("Incident Summary")
    summary.append(["Field", "Value"])
    for key, value in [
        ("Incident Reference", incident),
        ("Distinct Affected Sites", len(sites)),
        ("Linked INC-WO Count", len(orders)),
        ("Other Linked INC-WO Count", len(other_orders)),
        ("Mapping Rule", "Each work order is shown only at its actual assigned affected site."),
        ("Multiple INC-WOs", "A site with multiple work orders has one row per work order."),
        ("Sites without INC-WO", "Remain visible with a blank INC_WOID."),
        (
            "Other Linked INC-WOs",
            "Unassigned, unresolved, or outside the affected-site list; see separate sheet.",
        ),
    ]:
        summary.append([key, None])
        cell = summary.cell(summary.max_row, 2)
        if isinstance(value, int):
            cell.value = value
        else:
            _text(cell, value)
    _style(summary, [31, 90])

    other = workbook.create_sheet("Other Linked INC-WOs")
    other.append(
        [
            "No",
            "Incident Reference",
            "INC-WO ID",
            "Assigned Site Code",
            "Site Name",
            "INC-WO Status",
            "Reason",
        ]
    )
    for index, item in enumerate(other_orders, 1):
        other.append([index])
        values = [
            incident,
            item["wo_id"],
            item["site_code"],
            item["site_name"],
            item["wo_status"],
            item["reason"],
        ]
        for column, value in enumerate(values, 2):
            _text(other.cell(index + 1, column), value)
    _style(other, [7, 29, 29, 22, 29, 21, 58])
    stream = BytesIO()
    workbook.save(stream)
    workbook.close()
    return stream.getvalue()
