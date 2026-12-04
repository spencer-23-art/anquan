"""Text extraction shared by both original and manually framed ID scans."""
import re
from statistics import median


def extract_id_address(rows):
    if not rows:
        return ''
    tolerance = max(5, median(max(p[1] for p in r[0]) - min(p[1] for p in r[0]) for r in rows) * .6)
    groups = []
    for row in sorted(rows, key=lambda r: min(p[1] for p in r[0])):
        y = min(p[1] for p in row[0])
        if not groups or y - groups[-1][0] > tolerance:
            groups.append((y, [row]))
        else:
            groups[-1][1].append(row)
    ordered = [row for _, group in groups for row in sorted(group, key=lambda r: min(p[0] for p in r[0]))]
    parts = []
    started = False
    for row in ordered:
        text = re.sub(r'\s+', '', str(row[1]))
        label = re.search(r'住[址扯][：:]?', text)
        if label:
            started = True
            text = text[label.end():]
        elif not started:
            continue
        if re.search(r'公民|身份|号码|\d{17}[\dXx]', text):
            break
        if text:
            parts.append(text)
        if len(parts) >= 5:
            break
    return ''.join(parts)[:300]
