from wpgis.m3_intake import find_header_sheet


def test_workbook_search_skips_intro_sheets_without_id_column():
    sheets = [("intro", ["title", "notes"]), ("data", ["name", "机构 ID", "status"])]
    assert find_header_sheet(sheets, "机构ID") == "data"
