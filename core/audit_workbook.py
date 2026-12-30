"""Excel workbook for the free content audit template.

One builder makes both the blank download (frontend/vendors/downloads/content-audit-template.xlsx,
written by scripts/build_audit_template.py) and the copy that the content inventory tool fills with
a site's own pages, so the two can never have different columns. Nothing is written to disk here.
"""

import io
import re
from datetime import date, datetime

import xlsxwriter

MAX_ROWS = 2000
LAST_ROW = MAX_ROWS + 1  # row 1 is the header
FACTS = ["Yes", "No", "Not sure"]
DECISIONS = ["Keep", "Update", "Merge", "Remove"]
STATUSES = ["To do", "In progress", "Done"]

# (heading, width, what goes in it)
COLUMNS = [
    ("Page address", 58, "The full address of one page. One row per page."),
    ("Last changed", 14, "The date the page or its sitemap gives. Many sites publish a wrong date here, so use it to sort, not to decide."),
    ("Visits, 12 months", 12, "Copied from your analytics. Leave it empty if you do not have it."),
    ("Owner", 18, "The person who can say whether the page is right. A name, not a department."),
    ("Facts correct?", 13, "Yes, No or Not sure, after reading the page against a source you trust."),
    ("What is wrong or missing", 44, "The exact sentence, price, name or step, so somebody else can fix it."),
    ("Decision", 12, "Keep, Update, Merge or Remove."),
    ("Send visitors to", 40, "For Merge and Remove: the page that takes over, so you can redirect the old address to it. Write \"none\" if no page does."),
    ("Status", 12, "To do, In progress or Done. Done means the live page has been checked."),
    ("Checked on", 13, "The day the page was last compared with its source."),
    ("Check again on", 14, "The day this page is due for another look. It turns yellow once that day has come."),
]
HEADINGS = [column[0] for column in COLUMNS]

# Real rows from our own site. The changes are in CHANGELOG.md; /pricing was read and needed none.
EXAMPLE_ROWS = [
    ("https://staleaway.com/for/nonprofits", date(2026, 12, 24), "Rasul", "No", "Search description said the app is free. It costs $5.99 a month after a 7-day trial.", "Update", "", "Done", date(2026, 12, 24), date(2027, 3, 24)),
    ("https://staleaway.com/tools/content-review-planner", date(2026, 12, 24), "Rasul", "No", "Linked to the sign-up page, which closed on December 23.", "Update", "", "Done", date(2026, 12, 24), date(2027, 3, 24)),
    ("https://staleaway.com/blog/find-your-website-sitemap", date(2026, 12, 28), "Rasul", "Not sure", "Webflow steps last checked on October 13. Webflow's help page did not open for our checking tool.", "Update", "", "To do", date(2026, 12, 28), date(2027, 1, 18)),
    ("https://staleaway.com/blog/website-content-review-checklist", date(2026, 12, 28), "Rasul", "Yes", "Seven broad questions. Readers need specific checks they can tick.", "Update", "", "Done", date(2026, 12, 28), date(2027, 1, 18)),
    ("https://staleaway.com/pricing", date(2026, 12, 23), "Rasul", "Yes", "", "Keep", "", "Done", date(2026, 12, 30), date(2027, 3, 30)),
]

# Excel reports a damaged file when a link target is not a well-formed address.
_LINKABLE = re.compile(r"https?://(?:[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?\.)+[A-Za-z0-9-]{2,63}(?:/[A-Za-z0-9._~!$&'()*+,;=:@%/-]*)?(?:\?[A-Za-z0-9._~!$&'()*+,;=:@%/?-]*)?")
_BAD_ESCAPE = re.compile(r"%(?![0-9A-Fa-f]{2})")
_NOT_XML = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]")


def _linkable(url: str) -> bool:
    return len(url) <= 1000 and bool(_LINKABLE.fullmatch(url)) and not _BAD_ESCAPE.search(url)


def build_audit_workbook(pages=(), *, created: datetime | None = None) -> bytes:
    """Return .xlsx bytes. ``pages`` holds (address, last changed date or None) pairs."""
    pages = list(pages)[:MAX_ROWS]
    buffer = io.BytesIO()
    book = xlsxwriter.Workbook(
        buffer, {"in_memory": True, "strings_to_formulas": False, "strings_to_urls": False, "strings_to_numbers": False}
    )
    book.set_properties({"title": "Content audit template", "author": "Staleaway", "comments": "https://staleaway.com/tools/content-audit-template", "created": created or datetime.now()})
    base = {"font_name": "Arial", "font_size": 10, "valign": "top"}
    styles = {
        "head": book.add_format({**base, "bold": True, "font_color": "#FFFFFF", "bg_color": "#14171A", "text_wrap": True, "valign": "vcenter"}),
        "text": book.add_format({**base, "text_wrap": True}),
        "date": book.add_format({**base, "num_format": "yyyy-mm-dd", "align": "left"}),
        "number": book.add_format({**base, "num_format": "#,##0", "align": "left"}),
        "link": book.add_format({**base, "font_color": "#0A5C3A", "underline": 1}),
        "bold": book.add_format({**base, "bold": True}),
        "title": book.add_format({**base, "bold": True, "font_size": 16}),
        "due": book.add_format({"bg_color": "#FFF1A1"}),
        "wrong": book.add_format({"bg_color": "#FFF1A1"}),
        "done": book.add_format({"bg_color": "#E3F3EA"}),
        "missing": book.add_format({"bg_color": "#FAD7D3"}),
    }

    audit = book.add_worksheet("Audit")
    summary = book.add_worksheet("Summary")
    example = book.add_worksheet("Example")
    guide = book.add_worksheet("How to use")

    _set_up_table(audit, styles, LAST_ROW)
    for row, (url, changed) in enumerate(pages, start=1):
        _write_address(audit, row, url, styles)
        if changed and changed.year > 1900:  # Excel has no earlier dates
            audit.write_datetime(row, 1, datetime(changed.year, changed.month, changed.day), styles["date"])

    _set_up_table(example, styles, len(EXAMPLE_ROWS) + 1)
    for row, values in enumerate(EXAMPLE_ROWS, start=1):
        url, changed, owner, facts, wrong, decision, target, status, checked, again = values
        _write_address(example, row, url, styles)
        for column, value in ((1, changed), (9, checked), (10, again)):
            example.write_datetime(row, column, datetime(value.year, value.month, value.day), styles["date"])
        for column, value in ((3, owner), (4, facts), (5, wrong), (6, decision), (7, target), (8, status)):
            if value:
                example.write_string(row, column, value, styles["text"])

    _write_summary(summary, styles, len(pages))
    _write_guide(guide, styles, bool(pages))
    book.close()
    return buffer.getvalue()


def _write_address(sheet, row, url, styles):
    url = _NOT_XML.sub("", url)
    if _linkable(url):
        sheet.write_url(row, 0, url, styles["link"], url)
    else:
        sheet.write_string(row, 0, url, styles["text"])


def _set_up_table(sheet, styles, last_row):
    formats = {1: "date", 2: "number", 9: "date", 10: "date"}
    for index, (heading, width, _) in enumerate(COLUMNS):
        sheet.set_column(index, index, width, styles[formats.get(index, "text")])
        sheet.write_string(0, index, heading, styles["head"])
    sheet.set_row(0, 32)
    sheet.freeze_panes(1, 1)
    sheet.autofilter(0, 0, last_row - 1, len(COLUMNS) - 1)
    sheet.set_landscape()
    sheet.fit_to_pages(1, 0)
    sheet.repeat_rows(0)
    for column, choices in ((4, FACTS), (6, DECISIONS), (8, STATUSES)):
        sheet.data_validation(
            1, column, last_row - 1, column,
            {"validate": "list", "source": choices, "error_title": "Pick from the list", "error_message": "Use one of: " + ", ".join(choices) + "."},
        )
    # Relative to row 2, the first page row.
    rules = [
        (4, '=$E2="No"', "wrong"),
        (7, '=AND(OR($G2="Merge",$G2="Remove"),$H2="")', "missing"),
        (8, '=$I2="Done"', "done"),
        (10, '=AND($K2<>"",$K2<=TODAY())', "due"),
    ]
    for column, formula, style in rules:
        sheet.conditional_format(1, column, last_row - 1, column, {"type": "formula", "criteria": formula, "format": styles[style]})


def _write_summary(sheet, styles, page_count):
    sheet.set_column(0, 0, 46)
    sheet.set_column(1, 1, 12)
    sheet.write_string(0, 0, "Where the audit stands", styles["title"])

    def span(letter):
        # From the heading down, so rows added or deleted at the top stay inside the range.
        return f"Audit!${letter}$1:${letter}${LAST_ROW}"

    rows = [("Pages listed", f"=COUNTA({span('A')})-1", page_count)]
    rows.append(("Pages without a decision", f"=COUNTA({span('A')})-COUNTIFS({span('A')},\"?*\",{span('G')},\"?*\")", page_count))
    rows += [(f"Decision: {name}", f'=COUNTIF({span("G")},"{name}")', 0) for name in DECISIONS]
    rows.append(("Facts wrong", f'=COUNTIF({span("E")},"No")', 0))
    rows.append(("Nobody could confirm the facts", f'=COUNTIF({span("E")},"Not sure")', 0))
    rows.append(("Merge or Remove without a page to send visitors to", f'=COUNTIFS({span("G")},"Merge",{span("H")},"")+COUNTIFS({span("G")},"Remove",{span("H")},"")', 0))
    rows.append(("Done", f'=COUNTIF({span("I")},"Done")', 0))
    rows.append(("Due for another check today or earlier", f'=COUNTIF({span("K")},"<="&TODAY())', 0))
    for row, (label, formula, value) in enumerate(rows, start=2):
        sheet.write_string(row, 0, label, styles["text"])
        sheet.write_formula(row, 1, formula, styles["bold"], value)


def _write_guide(sheet, styles, filled):
    sheet.set_column(0, 0, 26)
    sheet.set_column(1, 1, 92)
    sheet.set_landscape()
    sheet.fit_to_pages(1, 0)
    sheet.write_string(0, 0, "How to use this workbook", styles["title"])
    first = (
        "The Audit tab lists the pages from your sitemap. Delete the rows you do not want to review."
        if filled
        else "Paste your page addresses into the first column of the Audit tab, one per row. "
        "https://staleaway.com/tools/content-audit-template can list them for you from your sitemap."
    )
    steps = [
        first,
        "Give every row an owner. Start with the pages people act on: prices, contact details, how to buy, apply or book.",
        "Open each page and compare its facts with a source you trust. Write what is wrong in a way somebody else can fix.",
        "Pick a decision. For Merge and Remove, fill in where visitors should go, or \"none\". That cell stays red until you do.",
        "Mark a row Done only after you have looked at the live page.",
        "Set the date for the next check before you close the row. It turns yellow when the day comes.",
    ]
    row = 2
    for number, step in enumerate(steps, start=1):
        sheet.write_string(row, 0, f"Step {number}", styles["bold"])
        sheet.write_string(row, 1, step, styles["text"])
        row += 1
    row += 1
    sheet.write_string(row, 0, "Column", styles["head"])
    sheet.write_string(row, 1, "What goes in it", styles["head"])
    for heading, _, meaning in COLUMNS:
        row += 1
        sheet.write_string(row, 0, heading, styles["bold"])
        sheet.write_string(row, 1, meaning, styles["text"])
    row += 2
    sheet.write_string(row, 0, "Example tab", styles["bold"])
    sheet.write_string(row, 1, "Five real rows from staleaway.com, December 2026. The Summary tab does not count them.", styles["text"])
    row += 1
    sheet.write_string(row, 0, "Size", styles["bold"])
    sheet.write_string(row, 1, f"Lists, colors and the Summary tab cover {MAX_ROWS:,} pages.", styles["text"])
