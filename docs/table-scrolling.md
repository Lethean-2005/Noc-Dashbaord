# Large table scrolling

Large ordinary alarm and graph drilldowns now render a moving window of rows instead of keeping every cell in the live DOM. Tables with at least 300 uniform rows qualify. Twelve rows of overscan above the viewport reduce blank space during scrolling; DOM work is scheduled once per animation frame.

Search still checks every original record, including offscreen rows. Original nodes retain action handlers. Horizontal column widths, sticky headers and the full scrollbar range remain available. Printing restores all matching records. Server exports, queries, counts and update schedules are unchanged.

Small tables, grouped tables with multiple bodies, editable tables and uneven rows retain their original rendering. Cells keeps its existing renderer. The shared search also recognizes the POP impact note between the table and its header.

Verification: isolated Edge browser tests use 2,000 rows and check the final record, search, action buttons, resizing, table refresh, printing and safe fallback. This reduces DOM rendering work; it does not make slow database queries faster or guarantee a frame rate on every computer. No load test or production change is involved.

Run: `.venv/Scripts/python.exe -m pytest tests/test_table_scroll_browser.py -q`.
