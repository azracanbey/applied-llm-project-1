"""Model-facing views of MCP results. The original payload stays in the trace."""
import csv
import io
import json
import re


def record_lines(record):
    """Write repeated, equally shaped objects as CSV, with one header per table."""
    lines = []
    # Show scalar facts before the transcript and section tables.
    for name, value in sorted(record.items(), key=lambda item: isinstance(item[1], list) and bool(item[1])):
        if isinstance(value, list) and value and all(isinstance(row, dict) for row in value):
            fields = list(value[0])
            if fields and all(row.keys() == value[0].keys() for row in value):
                buf = io.StringIO(newline='')
                writer = csv.writer(buf, lineterminator='\n')
                writer.writerow(fields)
                for row in value:
                    writer.writerow(cell if isinstance(cell, str) else json.dumps(cell, ensure_ascii=False)
                                    for cell in (row[key] for key in fields))
                lines.append(f'{name}:\n{buf.getvalue().rstrip()}')
                continue
        lines.append(f'{name}: {json.dumps(value, ensure_ascii=False)}')
    return lines


def source_body(text):
    if text.startswith('Document: ') and '\n\n' in text:
        return text.split('\n\n',1)[1]
    return text


def section_label(headings):
    """Mark heading numbers with § so a section number is not read as a quantity."""
    return ' > '.join(re.sub(r'^(\d+(?:\.\d+)*)\.?\s+', r'§\1 ', h) for h in headings)


def evidence_text(data):
    if 'error' in data:
        return json.dumps(data, ensure_ascii=False)
    if isinstance(data.get('student'), dict):
        return '\n'.join([f"Student record as of {data.get('as_of', 'unspecified')}",
                          *record_lines(data['student'])])
    if isinstance(data.get('course'), dict):
        course = dict(data['course'])
        sections = []
        for row in course.get('sections', []):
            row = dict(row)
            capacity, occupied = row.get('waitlist_capacity'), row.get('waitlisted')
            if type(capacity) is int and type(occupied) is int and 0 <= occupied <= capacity:
                row['free_waitlist_places'] = capacity - occupied
            sections.append(row)
        if 'sections' in course:
            course['sections'] = sections
        return '\n'.join([f"Course schedule for {data.get('term', 'unspecified')} as of {data.get('as_of', 'unspecified')}",
                          *record_lines(course)])
    if 'passages' in data:
        sections = []
        for p in data['passages']:
            heading = ' > '.join(p.get('headings', []))
            prefix = f"Document: {p['document']}\nSection: {heading}\n\n"
            body = p.get('text', '').removeprefix(prefix)
            sections.append(f"[{p['document']}, p. {p['page']}] {section_label(p.get('headings', []))}\n{body}")
        return '\n\n'.join(sections) or 'Search returned no passages.'
    return json.dumps(data, ensure_ascii=False)


def message_text(content) -> str:
    if isinstance(content, str):
        return content
    return '\n'.join(block.get('text', '') for block in content if isinstance(block, dict))


def returned_payloads(content) -> list[dict]:
    """Decode actual tool JSON blocks, never generated answer text."""
    payloads = []
    blocks = [content] if isinstance(content, str) else content
    for block in blocks:
        text = block if isinstance(block, str) else block.get('text', '')
        try:
            data = json.loads(text)
        except (ValueError, TypeError):
            continue
        if not isinstance(data, dict):
            continue
        payloads.append(data)
    return payloads
