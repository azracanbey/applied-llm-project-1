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


def explicit_student_course(question):
    """Return an unambiguous pair of identifiers from the current user message."""
    students = {m.upper() for m in re.findall(r'\bS-\d+\b', question, re.I)}
    # A space-separated department must be uppercase to avoid phrases like "Spring 2027".
    course_tokens = re.findall(r'\b(?:[a-zA-Z]{2,8}\d{3,4}|[A-Z]{2,8}[ \t]+\d{3,4})\b', question)
    courses = {''.join(code.split()).upper() for code in course_tokens}
    if len(students) != 1 or len(courses) != 1:
        return None
    return next(iter(students)), next(iter(courses))


def missing_followup_tools(pair, payloads):
    """Offer missing sources after reading this student's record. No tool is dispatched here."""
    if not pair:
        return {}
    student, course = pair
    if not any(p.get('student', {}).get('student_id') == student for p in payloads):
        return {}
    missing = {}
    if not any(p.get('passages') for p in payloads):
        missing['search_regulations'] = f'search_regulations for {course} catalogue prerequisites and applicable rules'
    if not any(p.get('course', {}).get('code') == course for p in payloads):
        missing['get_course_sections'] = f'get_course_sections for {course}'
    return missing


def followup_tool_request(missing):
    if not missing:
        return ''
    return ("Continue the original question using the record already returned. "
            "For a question answered fully by that record, give the answer now. "
            "For a registration decision, request the missing evidence using the available functions: "
            + '; '.join(missing.values()) + '.')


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
