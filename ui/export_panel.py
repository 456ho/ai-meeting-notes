"""내보내기: HTML, DOCX, PDF, Markdown, TXT, CSV."""

import html as html_mod
import json
import csv
import io
from pathlib import Path
from datetime import datetime


def _speaker_name(speakers, speaker_id):
    if speaker_id is None:
        return ""
    sp = speakers.get(speaker_id)
    if sp is None:
        return ""
    return sp.get("display_name") or sp.get("label") or ""


def export_meeting(db, meeting_id, fmt, output_path):
    m = db.get_meeting(meeting_id)
    if not m:
        raise ValueError("회의를 찾을 수 없습니다")

    try:
        utterances = db.get_utterances(meeting_id)
    except Exception:
        utterances = []
    try:
        speakers = {s["id"]: s for s in db.get_speakers(meeting_id)}
    except Exception:
        speakers = {}
    summary = db.get_latest_summary(meeting_id, "final")
    if summary is None:
        summary = db.get_latest_summary(meeting_id, "realtime")
    if summary is None:
        summary = db.get_latest_summary(meeting_id, "user")

    summary_data = None
    if summary:
        try:
            content = summary["content"]
            summary_data = json.loads(content) if isinstance(content, str) else content
        except (json.JSONDecodeError, TypeError):
            if isinstance(summary.get("content"), str) and summary["content"].strip():
                summary_data = {"_raw_text": summary["content"]}

    if fmt == "html":
        return _export_html(m, utterances, speakers, summary_data, output_path)
    elif fmt == "markdown":
        return _export_markdown(m, utterances, speakers, summary_data, output_path)
    elif fmt == "txt":
        return _export_txt(m, utterances, speakers, output_path)
    elif fmt == "csv":
        return _export_csv(m, utterances, speakers, summary_data, output_path)
    elif fmt == "docx":
        return _export_docx(m, utterances, speakers, summary_data, output_path)
    elif fmt == "pdf":
        return _export_pdf(m, utterances, speakers, summary_data, output_path)
    else:
        raise ValueError(f"지원하지 않는 형식: {fmt}")


def _fmt_time(seconds):
    m, s = divmod(int(seconds), 60)
    h, m = divmod(m, 60)
    if h > 0:
        return f"{h:d}:{m:02d}:{s:02d}"
    return f"{m:02d}:{s:02d}"


def _export_html(m, utterances, speakers, summary, path):
    title = html_mod.escape(m.get("title", "회의록"))
    created = (m.get("created_at") or "")[:16]
    duration = m.get("duration", 0)
    dur_str = ""
    if duration and duration > 0:
        dm, ds = divmod(int(duration), 60)
        dur_str = f" · {dm}분 {ds}초"

    html = f"""<!DOCTYPE html>
<html lang="ko">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title>
<style>
  :root {{
    --bg: #ffffff;
    --fg: #37352f;
    --fg-secondary: #787774;
    --fg-muted: #b4b4b0;
    --accent: #2383e2;
    --accent-bg: rgba(35,131,226,0.06);
    --border: #e9e9e7;
    --card-bg: #f7f6f3;
    --warn: #eb5757;
    --success: #0f7b0f;
    --mono: 'SF Mono', 'Fira Code', 'Consolas', monospace;
    --sans: -apple-system, 'Segoe UI', 'Malgun Gothic', 'Apple SD Gothic Neo', sans-serif;
  }}
  @media (prefers-color-scheme: dark) {{
    :root {{
      --bg: #1b1b1b;
      --fg: rgba(255,255,255,0.85);
      --fg-secondary: rgba(255,255,255,0.45);
      --fg-muted: rgba(255,255,255,0.25);
      --accent: #2383e2;
      --accent-bg: rgba(35,131,226,0.08);
      --border: rgba(255,255,255,0.08);
      --card-bg: rgba(255,255,255,0.03);
      --warn: #ff6b6b;
    }}
  }}
  * {{ margin: 0; padding: 0; box-sizing: border-box; }}
  body {{
    font-family: var(--sans);
    max-width: 780px;
    margin: 0 auto;
    padding: 48px 24px 80px;
    background: var(--bg);
    color: var(--fg);
    line-height: 1.65;
    font-size: 15px;
  }}
  h1 {{
    font-size: 28px;
    font-weight: 700;
    letter-spacing: -0.02em;
    margin-bottom: 6px;
  }}
  .meta {{
    color: var(--fg-secondary);
    font-size: 13px;
    margin-bottom: 32px;
  }}
  h2 {{
    font-size: 18px;
    font-weight: 600;
    color: var(--fg);
    margin: 32px 0 12px;
    padding-bottom: 6px;
    border-bottom: 1px solid var(--border);
  }}
  p {{ margin: 8px 0; }}
  ul {{ padding-left: 20px; margin: 8px 0; }}
  li {{ margin: 4px 0; }}
  .summary-box {{
    background: var(--accent-bg);
    border-radius: 6px;
    padding: 14px 18px;
    margin: 16px 0;
    border-left: 3px solid var(--accent);
  }}
  .summary-box b {{ color: var(--accent); }}
  table {{
    width: 100%;
    border-collapse: collapse;
    margin: 12px 0;
    font-size: 14px;
  }}
  th {{
    text-align: left;
    padding: 10px 12px;
    background: var(--card-bg);
    font-weight: 600;
    font-size: 12px;
    text-transform: uppercase;
    letter-spacing: 0.04em;
    color: var(--fg-secondary);
    border-bottom: 1px solid var(--border);
  }}
  td {{
    padding: 8px 12px;
    border-bottom: 1px solid var(--border);
    vertical-align: top;
  }}
  .transcript-line {{
    display: flex;
    gap: 10px;
    padding: 6px 0;
    border-bottom: 1px solid var(--border);
  }}
  .transcript-line:last-child {{ border-bottom: none; }}
  .ts {{
    color: var(--accent);
    font-family: var(--mono);
    font-size: 12px;
    min-width: 48px;
    padding-top: 2px;
    flex-shrink: 0;
    user-select: none;
  }}
  .spk {{
    font-weight: 600;
    min-width: 60px;
    flex-shrink: 0;
    font-size: 14px;
  }}
  .txt {{ font-size: 14px; color: var(--fg); }}
  .unresolved {{ color: var(--warn); }}
  .badge {{
    display: inline-block;
    font-size: 11px;
    padding: 2px 8px;
    border-radius: 3px;
    font-weight: 500;
  }}
  .badge-pending {{ background: rgba(232,163,23,0.12); color: #e8a317; }}
  .badge-done {{ background: rgba(15,123,15,0.1); color: var(--success); }}
  .raw-summary {{
    white-space: pre-wrap;
    background: var(--card-bg);
    border-radius: 6px;
    padding: 16px;
    font-size: 14px;
    line-height: 1.7;
  }}
  @media print {{
    body {{ max-width: 100%; padding: 20px; }}
    .transcript-line {{ break-inside: avoid; }}
  }}
</style>
</head>
<body>
<h1>{title}</h1>
<p class="meta">{created}{dur_str}</p>
"""

    if summary:
        raw_text = summary.get("_raw_text")
        if raw_text:
            html += f'<div class="raw-summary">{html_mod.escape(raw_text)}</div>\n'
        else:
            overview = summary.get("overview", {})
            if overview.get("summary"):
                html += f'<div class="summary-box"><b>핵심 요약</b><br>{html_mod.escape(overview["summary"])}</div>\n'
            participants = overview.get("participants", [])
            if participants:
                html += f'<p><b>참석자:</b> {html_mod.escape(", ".join(participants))}</p>\n'

            for item in summary.get("agenda_items", []):
                html += f"<h2>{html_mod.escape(item.get('topic', ''))}</h2>\n"
                if item.get("background"):
                    html += f"<p style='color:var(--fg-secondary)'>{html_mod.escape(item['background'])}</p>\n"
                if item.get("discussion"):
                    html += f"<p>{html_mod.escape(item['discussion'])}</p>\n"
                if item.get("result"):
                    html += f'<p><b>결과:</b> {html_mod.escape(item["result"])}</p>\n'

            decisions = summary.get("decisions", [])
            if decisions:
                html += "<h2>결정사항</h2><ul>\n"
                for d in decisions:
                    status = d.get("status", "")
                    badge = f' <span class="badge badge-done">{html_mod.escape(status)}</span>' if status else ""
                    html += f"<li>{html_mod.escape(d.get('decision', ''))}{badge}</li>\n"
                html += "</ul>\n"

            actions = summary.get("action_items", [])
            if actions:
                html += "<h2>후속 조치</h2>\n<table><tr><th>할 일</th><th>담당</th><th>기한</th><th>상태</th></tr>\n"
                for a in actions:
                    st = a.get("status", "pending")
                    cls = "badge-done" if st in ("done", "완료") else "badge-pending"
                    html += (f"<tr><td>{html_mod.escape(a.get('task',''))}</td>"
                             f"<td>{html_mod.escape(a.get('assignee') or '-')}</td>"
                             f"<td>{html_mod.escape(a.get('deadline') or '-')}</td>"
                             f'<td><span class="badge {cls}">{html_mod.escape(st)}</span></td></tr>\n')
                html += "</table>\n"

            unresolved = summary.get("unresolved", [])
            if unresolved:
                html += '<h2 class="unresolved">미결 사항</h2><ul>\n'
                for u in unresolved:
                    html += f"<li>{html_mod.escape(u.get('issue', ''))}</li>\n"
                html += "</ul>\n"

    if utterances:
        html += "<h2>녹취록</h2>\n"
        for u in utterances:
            name = _speaker_name(speakers, u.get("speaker_id"))
            text = u.get("corrected_text") or u.get("original_text") or ""
            ts = _fmt_time(u.get("start_time", 0))
            spk_part = f'<span class="spk">{html_mod.escape(name)}</span>' if name else ""
            html += (f'<div class="transcript-line">'
                     f'<span class="ts">{ts}</span>'
                     f'{spk_part}'
                     f'<span class="txt">{html_mod.escape(text)}</span>'
                     f'</div>\n')

    html += "</body></html>"
    Path(path).write_text(html, encoding="utf-8")
    return path


def _export_markdown(m, utterances, speakers, summary, path):
    lines = [f"# {m.get('title', '회의록')}\n"]
    created = (m.get("created_at") or "")[:16]
    lines.append(f"*{created}*\n")

    if summary:
        raw_text = summary.get("_raw_text")
        if raw_text:
            lines.append(f"\n> {raw_text}\n")
        else:
            overview = summary.get("overview", {})
            if overview.get("summary"):
                lines.append(f"\n> **핵심 요약:** {overview['summary']}\n")

            for item in summary.get("agenda_items", []):
                lines.append(f"\n## {item.get('topic', '')}")
                if item.get("discussion"):
                    lines.append(item["discussion"])
                if item.get("result"):
                    lines.append(f"\n**결과:** {item['result']}")

            decisions = summary.get("decisions", [])
            if decisions:
                lines.append("\n## 결정사항")
                for d in decisions:
                    status = f" `{d.get('status', '')}`" if d.get("status") else ""
                    lines.append(f"- {d.get('decision', '')}{status}")

            actions = summary.get("action_items", [])
            if actions:
                lines.append("\n## 후속 조치")
                lines.append("| 할 일 | 담당 | 기한 | 상태 |")
                lines.append("|-------|------|------|------|")
                for a in actions:
                    lines.append(f"| {a.get('task','')} | {a.get('assignee') or '-'} | {a.get('deadline') or '-'} | {a.get('status','pending')} |")

            unresolved = summary.get("unresolved", [])
            if unresolved:
                lines.append("\n## 미결 사항")
                for u in unresolved:
                    lines.append(f"- ⚠️ {u.get('issue', '')}")

    if utterances:
        lines.append("\n---\n\n## 녹취록\n")
        for u in utterances:
            name = _speaker_name(speakers, u.get("speaker_id"))
            text = u.get("corrected_text") or u.get("original_text") or ""
            ts = _fmt_time(u.get("start_time", 0))
            spk = f" **{name}:** " if name else " "
            lines.append(f"`{ts}`{spk}{text}")

    Path(path).write_text("\n".join(lines), encoding="utf-8")
    return path


def _export_txt(m, utterances, speakers, path):
    lines = [
        m.get("title", "회의록"),
        (m.get("created_at") or "")[:16],
        "=" * 40,
        "",
    ]
    for u in utterances:
        name = _speaker_name(speakers, u.get("speaker_id"))
        text = u.get("corrected_text") or u.get("original_text") or ""
        ts = _fmt_time(u.get("start_time", 0))
        spk = f" {name}: " if name else " "
        lines.append(f"[{ts}]{spk}{text}")
    Path(path).write_text("\n".join(lines), encoding="utf-8")
    return path


def _export_csv(m, utterances, speakers, summary, path):
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.writer(f)
        if summary and not summary.get("_raw_text"):
            actions = summary.get("action_items", [])
            if actions:
                writer.writerow(["할 일", "담당", "기한", "상태"])
                for a in actions:
                    writer.writerow([
                        a.get("task", ""),
                        a.get("assignee") or "",
                        a.get("deadline") or "",
                        a.get("status", "pending"),
                    ])
                writer.writerow([])

        writer.writerow(["시간", "화자", "내용"])
        for u in utterances:
            name = _speaker_name(speakers, u.get("speaker_id"))
            text = u.get("corrected_text") or u.get("original_text") or ""
            ts = _fmt_time(u.get("start_time", 0))
            writer.writerow([ts, name, text])
    return path


def _export_docx(m, utterances, speakers, summary, path):
    try:
        from docx import Document
        from docx.shared import Pt, RGBColor
        from docx.enum.text import WD_ALIGN_PARAGRAPH
    except ImportError:
        raise ImportError("python-docx 패키지가 필요합니다: pip install python-docx")

    doc = Document()
    style = doc.styles['Normal']
    font = style.font
    font.name = 'Malgun Gothic'
    font.size = Pt(11)

    doc.add_heading(m.get("title", "회의록"), level=1)
    doc.add_paragraph((m.get("created_at") or "")[:16])

    if summary:
        raw_text = summary.get("_raw_text")
        if raw_text:
            doc.add_paragraph(raw_text)
        else:
            overview = summary.get("overview", {})
            if overview.get("summary"):
                p = doc.add_paragraph()
                p.add_run("핵심 요약: ").bold = True
                p.add_run(overview["summary"])

            for item in summary.get("agenda_items", []):
                doc.add_heading(item.get("topic", ""), level=2)
                if item.get("discussion"):
                    doc.add_paragraph(item["discussion"])
                if item.get("result"):
                    p = doc.add_paragraph()
                    p.add_run("결과: ").bold = True
                    p.add_run(item["result"])

            decisions = summary.get("decisions", [])
            if decisions:
                doc.add_heading("결정사항", level=2)
                for d in decisions:
                    doc.add_paragraph(
                        f"{d.get('decision', '')} [{d.get('status', '')}]",
                        style="List Bullet",
                    )

            actions = summary.get("action_items", [])
            if actions:
                doc.add_heading("후속 조치", level=2)
                table = doc.add_table(rows=1, cols=4)
                table.style = 'Light Grid Accent 1'
                hdr = table.rows[0].cells
                hdr[0].text = "할 일"
                hdr[1].text = "담당"
                hdr[2].text = "기한"
                hdr[3].text = "상태"
                for a in actions:
                    row = table.add_row().cells
                    row[0].text = a.get("task", "")
                    row[1].text = a.get("assignee") or "-"
                    row[2].text = a.get("deadline") or "-"
                    row[3].text = a.get("status", "pending")

    if utterances:
        doc.add_heading("녹취록", level=2)
        for u in utterances:
            name = _speaker_name(speakers, u.get("speaker_id"))
            text = u.get("corrected_text") or u.get("original_text") or ""
            ts = _fmt_time(u.get("start_time", 0))
            p = doc.add_paragraph()
            run_ts = p.add_run(f"[{ts}] ")
            run_ts.font.color.rgb = RGBColor(0x23, 0x83, 0xe2)
            run_ts.font.size = Pt(10)
            if name:
                run_name = p.add_run(f"{name}: ")
                run_name.bold = True
            p.add_run(text)

    doc.save(path)
    return path


def _export_pdf(m, utterances, speakers, summary, path):
    html_path = str(path).rsplit(".", 1)[0] + ".html"
    _export_html(m, utterances, speakers, summary, html_path)

    try:
        from weasyprint import HTML
        HTML(filename=html_path).write_pdf(path)
        try:
            Path(html_path).unlink(missing_ok=True)
        except Exception:
            pass
    except ImportError:
        Path(path).write_text(
            f"PDF 내보내기에는 weasyprint가 필요합니다.\n"
            f"대신 HTML 파일이 생성되었습니다: {html_path}\n"
            f"브라우저에서 열어 PDF로 인쇄하세요.",
            encoding="utf-8",
        )

    return path
