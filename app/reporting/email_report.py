"""Formats consolidated daily and failure email reports in HTML and plain text."""

from __future__ import annotations

import html

from app.reporting.daily_report import DailyReportData


def render_daily_email(report: DailyReportData) -> tuple[str, str, str]:
    """Return (subject, plain_body, html_body) for the daily report."""
    subject = f"AI JobAgent Daily Internship Report \u2013 {report.report_date_str}"

    plain_lines = [
        subject,
        "=" * len(subject),
        "",
        f"Total opportunities discovered today: {report.total_discovered}",
        f"Newly discovered opportunities: {report.newly_discovered}",
        f"Verified open opportunities: {report.verified_open}",
        f"Strong Matches (75-100): {report.strong_matches}",
        f"Stretch Opportunities (55-74): {report.stretch_opportunities}",
        f"Government & Academic Research: {report.research_and_gov}",
        f"Paid opportunities: {report.paid_count}",
        f"Unpaid opportunities: {report.unpaid_count}",
        f"Approaching deadlines: {report.urgent_deadlines}",
        "",
        f"Google Sheets Tracker: {report.sheets_url or 'Not synced (dry-run/local)'}",
        f"Google Drive Resumes: {report.drive_resumes_url or 'Not synced (dry-run/local)'}",
        "",
        "TOP 10 RANKED OPPORTUNITIES",
        "-" * 30,
    ]
    if report.newly_discovered == 0:
        plain_lines.insert(
            3,
            "Note: No new verified remote-from-India opportunities were discovered today.",
        )

    if not report.top_10:
        plain_lines.append("No verified open opportunities in tracker yet.")
    else:
        for idx, job in enumerate(report.top_10, 1):
            plain_lines.append(
                f"{idx}. {job.organization} — {job.internship_title} "
                f"[Score: {job.overall_score:.1f}/100 | {job.match_classification}]"
            )
            plain_lines.append(
                f"   Stipend: {job.stipend} | Duration: {job.duration} | "
                f"Deadline: {job.application_deadline or 'Not specified'}"
            )
            plain_lines.append(f"   Apply: {job.direct_application_link}")
            if job.resume_pdf_link:
                plain_lines.append(f"   Tailored Resume PDF: {job.resume_pdf_link}")

    if report.eligibility_warnings:
        plain_lines.extend(["", "IMPORTANT ELIGIBILITY WARNINGS", "-" * 30])
        plain_lines.extend(f"- {w}" for w in report.eligibility_warnings)

    if report.errors:
        plain_lines.extend(["", "SOURCE / EXECUTION WARNINGS", "-" * 30])
        plain_lines.extend(f"- {e}" for e in report.errors)

    plain_body = "\n".join(plain_lines)

    # HTML rendering
    rows_html = []
    for idx, job in enumerate(report.top_10, 1):
        resume_cell = (
            f'<a href="{html.escape(job.resume_pdf_link)}">Download PDF</a>'
            if job.resume_pdf_link
            else "N/A"
        )
        apply_cell = (
            f'<a href="{html.escape(job.direct_application_link)}">Apply Link</a>'
            if job.direct_application_link
            else "N/A"
        )
        rows_html.append(
            f"<tr>"
            f"<td>{idx}</td>"
            f"<td><strong>{html.escape(job.organization)}</strong></td>"
            f"<td>{html.escape(job.internship_title)}</td>"
            f"<td>{job.overall_score:.1f} ({html.escape(job.match_classification)})</td>"
            f"<td>{html.escape(job.stipend)}</td>"
            f"<td>{html.escape(job.duration)}</td>"
            f"<td>{html.escape(job.application_deadline or 'Not specified')}</td>"
            f"<td>{apply_cell}</td>"
            f"<td>{resume_cell}</td>"
            f"</tr>"
        )

    warnings_html = ""
    if report.eligibility_warnings:
        items = "".join(f"<li>{html.escape(w)}</li>" for w in report.eligibility_warnings)
        warnings_html = f"<h3>Important Eligibility Warnings</h3><ul>{items}</ul>"

    errors_html = ""
    if report.errors:
        items = "".join(f"<li>{html.escape(e)}</li>" for e in report.errors)
        errors_html = f"<h3>Execution / Source Notices</h3><ul>{items}</ul>"

    no_new_banner = (
        "<p><em>No new verified remote-from-India opportunities were discovered today.</em></p>"
        if report.newly_discovered == 0
        else ""
    )

    html_body = f"""<!DOCTYPE html>
<html>
<body style="font-family: Arial, sans-serif; color: #1f2937; line-height: 1.5;">
  <h2>{html.escape(subject)}</h2>
  {no_new_banner}
  <ul>
    <li><strong>Total discovered today:</strong> {report.total_discovered}</li>
    <li><strong>Newly discovered:</strong> {report.newly_discovered}</li>
    <li><strong>Verified open opportunities:</strong> {report.verified_open}</li>
    <li><strong>Strong Matches (75–100):</strong> {report.strong_matches}</li>
    <li><strong>Stretch Opportunities (55–74):</strong> {report.stretch_opportunities}</li>
    <li><strong>Government &amp; Academic Research:</strong> {report.research_and_gov}</li>
    <li><strong>Paid opportunities:</strong> {report.paid_count}</li>
    <li><strong>Unpaid opportunities:</strong> {report.unpaid_count}</li>
    <li><strong>Approaching deadlines:</strong> {report.urgent_deadlines}</li>
  </ul>
  <p>
    <a href="{html.escape(report.sheets_url)}">Open Google Sheets Master Tracker</a>
    &nbsp;|&nbsp;
    <a href="{html.escape(report.drive_resumes_url)}">Open Google Drive Resumes Folder</a>
  </p>
  <h3>Top 10 Ranked Opportunities</h3>
  <table border="1" cellpadding="6" cellspacing="0" style="border-collapse: collapse; width: 100%; font-size: 13px;">
    <thead style="background-color: #f3f4f6;">
      <tr>
        <th>#</th><th>Organization</th><th>Role</th><th>Score</th>
        <th>Stipend</th><th>Duration</th><th>Deadline</th><th>Apply</th><th>Tailored Resume</th>
      </tr>
    </thead>
    <tbody>
      {''.join(rows_html) if rows_html else '<tr><td colspan="9">No verified open opportunities yet.</td></tr>'}
    </tbody>
  </table>
  {warnings_html}
  {errors_html}
  <p style="font-size: 12px; color: #6b7280;">
    AI JobAgent never submits applications automatically. Review and apply directly via the official links.
  </p>
</body>
</html>"""
    return subject, plain_body, html_body


def render_failure_email(date_str: str, error_message: str) -> tuple[str, str, str]:
    """Generate an honest failure notification email when a run aborts."""
    subject = f"[FAILED] AI JobAgent Daily Run \u2013 {date_str}"
    plain = (
        f"AI JobAgent encountered an error during the daily run on {date_str}.\n\n"
        f"Error: {error_message}\n\n"
        "Existing tracker records and spreadsheets were preserved without corruption."
    )
    html_body = (
        f"<h2>{html.escape(subject)}</h2>"
        f"<p><strong>Error:</strong> {html.escape(error_message)}</p>"
        "<p>Existing database records and Google Sheets data were preserved.</p>"
    )
    return subject, plain, html_body
