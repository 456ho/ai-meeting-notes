import html as html_mod
import re
from datetime import datetime
from pathlib import Path


def _md_to_html(md_text):
    """Minimal markdown-to-HTML: headings, bold, lists, tables."""
    lines = md_text.split("\n")
    out = []
    in_table = False
    in_ul = False

    for raw in lines:
        line = raw.rstrip()

        # close open list if line is not a list item
        if in_ul and not re.match(r"^[-*]\s", line.lstrip()):
            out.append("</ul>")
            in_ul = False

        # table rows
        if "|" in line and line.strip().startswith("|"):
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            if all(set(c) <= set("- :") for c in cells):
                continue
            tag = "th" if not in_table else "td"
            if not in_table:
                out.append('<table><thead><tr>')
                in_table = True
            else:
                if tag == "td" and out[-1] == "</thead><tbody>":
                    pass
                out.append("<tr>")
            for c in cells:
                out.append(f"<{tag}>{html_mod.escape(c)}</{tag}>")
            out.append("</tr>")
            if tag == "th":
                out.append("</thead><tbody>")
            continue
        elif in_table:
            out.append("</tbody></table>")
            in_table = False

        # headings
        m = re.match(r"^(#{1,3})\s+(.*)", line)
        if m:
            lvl = len(m.group(1))
            out.append(f"<h{lvl}>{html_mod.escape(m.group(2))}</h{lvl}>")
            continue

        # unordered list
        m = re.match(r"^[-*]\s+(.*)", line.lstrip())
        if m:
            if not in_ul:
                out.append("<ul>")
                in_ul = True
            text = m.group(1)
            text = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", text)
            out.append(f"<li>{text}</li>")
            continue

        # paragraph
        if line.strip():
            text = html_mod.escape(line)
            text = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", text)
            out.append(f"<p>{text}</p>")
        else:
            out.append("")

    if in_ul:
        out.append("</ul>")
    if in_table:
        out.append("</tbody></table>")
    return "\n".join(out)


_TEMPLATE = """\
<!DOCTYPE html>
<html lang="ko">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{title} — Meeting Notes</title>
<style>
*{{margin:0;padding:0;box-sizing:border-box}}
body{{font-family:'Pretendard',-apple-system,'Segoe UI',sans-serif;
  background:#0f0f1a;color:#e2e8f0;line-height:1.7;padding:2rem}}
.container{{max-width:800px;margin:0 auto}}
.header{{border-bottom:1px solid #2d2d44;padding-bottom:1.5rem;margin-bottom:2rem}}
.header h1{{font-size:1.75rem;color:#f1f5f9;margin-bottom:.5rem}}
.meta{{display:flex;gap:1.5rem;color:#94a3b8;font-size:.875rem}}
.meta span{{display:flex;align-items:center;gap:.35rem}}
.badge{{display:inline-block;background:#7c3aed33;color:#a78bfa;
  padding:.15rem .6rem;border-radius:9999px;font-size:.75rem;font-weight:600}}
.section{{background:#1e1e2e;border-radius:12px;padding:1.5rem;margin-bottom:1.25rem;
  border:1px solid #2d2d44}}
.section h2{{font-size:1.15rem;color:#c4b5fd;margin-bottom:1rem;
  display:flex;align-items:center;gap:.5rem}}
.section ul{{padding-left:1.25rem}}
.section li{{margin-bottom:.5rem;color:#cbd5e1}}
.section p{{color:#cbd5e1;margin-bottom:.5rem}}
table{{width:100%;border-collapse:collapse;margin-top:.5rem}}
th{{text-align:left;padding:.5rem .75rem;background:#2d2d44;color:#a78bfa;
  font-size:.8rem;text-transform:uppercase;letter-spacing:.05em}}
td{{padding:.5rem .75rem;border-bottom:1px solid #2d2d44;color:#cbd5e1}}
.transcript{{max-height:400px;overflow-y:auto;background:#16162a;border-radius:8px;
  padding:1rem;font-size:.85rem;line-height:1.9;color:#94a3b8}}
.transcript .ts{{color:#7c3aed;font-weight:600;margin-right:.5rem}}
.footer{{text-align:center;color:#475569;font-size:.75rem;margin-top:2rem;
  padding-top:1rem;border-top:1px solid #1e1e2e}}
</style>
</head>
<body>
<div class="container">
  <div class="header">
    <h1>{title}</h1>
    <div class="meta">
      <span>{date}</span>
      <span>{duration}</span>
      <span class="badge">AI 요약</span>
    </div>
  </div>
  <div class="summary-content">{summary_html}</div>
  <div class="section">
    <h2>전체 녹취록</h2>
    <div class="transcript">{transcript_html}</div>
  </div>
  <div class="footer">Meeting Recorder로 생성됨</div>
</div>
</body>
</html>
"""


def export_html(title, transcript_text, summary_md, duration_sec, output_path):
    now = datetime.now()
    date_str = now.strftime("%Y년 %m월 %d일 %H:%M")
    mins = int(duration_sec // 60)
    secs = int(duration_sec % 60)
    dur_str = f"{mins}분 {secs}초"

    summary_html = _md_to_html(summary_md)

    t_lines = transcript_text.split("\n")
    t_html_parts = []
    for ln in t_lines:
        m = re.match(r"\[(\d{2}:\d{2})\]\s*(.*)", ln)
        if m:
            t_html_parts.append(
                f'<div><span class="ts">{m.group(1)}</span>{html_mod.escape(m.group(2))}</div>'
            )
        elif ln.strip():
            t_html_parts.append(f"<div>{html_mod.escape(ln)}</div>")

    page = _TEMPLATE.format(
        title=html_mod.escape(title),
        date=date_str,
        duration=dur_str,
        summary_html=summary_html,
        transcript_html="\n".join(t_html_parts),
    )

    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(page, encoding="utf-8")
    return path
