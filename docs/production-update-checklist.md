# Production update checklist

1. From the production dashboard terminal, press Ctrl+C and wait for shutdown.
   The updated launcher stops its worker too. Older launchers may leave the
   worker running. From that installation's folder, request a graceful stop:

   ```cmd
   .venv\Scripts\python.exe worker.py --stop
   .venv\Scripts\python.exe worker.py --status
   ```

   Confirm shutdown before copying data. If shutdown times out, inspect the
   running work; do not assume that closing the browser stops the application.

2. Back up the stopped production installation. Preserve its .env and instance
   folder, including databases, delivery ledgers and settings. Preserve the
   production .venv; do not copy the development virtual environment over it.

3. Copy the updated application code. The full application includes Cells.
   Do not copy development .env, instance, logs, .venv, .git or test caches.
   Keep the old code backup for recovery; do not overwrite it with new code.

4. If dependencies changed, install them using production's Python environment:

   ```cmd
   .venv\Scripts\python.exe -m pip install -r requirements.txt
   ```

5. Run scripts\start_dashboard.bat. Confirm the worker starts successfully.
   Then check from the production installation folder:

   ```cmd
   .venv\Scripts\python.exe worker.py --status
   ```

6. Confirm a recent heartbeat, no job errors, and successful cache updates.
   Source cache jobs honor their configured intervals (normally 300 seconds);
   the faster alarm job retains its shorter interval. For five-second badge
   polling, set DASHBOARD_LIVE_INTERVAL_SECONDS=5 in production .env and
   restart the web process. Notification schedules remain separate.

7. Check Overall Dashboard counts, one VIP/Mentor cleared alarm, IP/POP
   drill-down values and Cells cache refreshed time. Refresh an open Cells
   page to see new cache contents. Its measured hour can remain unchanged
   when ClickHouse has no newer shared vendor hour.

Successful local tests do not guarantee source database speed in production.
If updates fail, preserve logs and the existing instance data for diagnosis.
Do not delete delivery ledgers or enable notification settings as a repair.
