"""V14: compare explicit claims about the user's own record with the record itself.

Only the record and returned rule text are used; each check states what the record shows.
"""
import re

from src.domain.tool_context import source_body

CODE = r'[A-Za-z]{2,8}\s?\d{3,4}'


def _threshold(passages, pattern):
    for p in passages:
        match = re.search(pattern, ' '.join(source_body(p.get('text', '')).split()))
        if match:
            return match, p
    return None, None


def premise_checks(question, student, passages):
    """Evidence lines for claims in the question that the record confirms or contradicts."""
    if not student:
        return []
    lines, q = [], question
    gpa = student.get('cumulative_gpa')
    if re.search(r'\b(on|under) (academic )?probation\b|\bcapped at \d+ credits\b', q, re.I) and gpa is not None:
        match, p = _threshold(passages, r'GPA falls below (\d+\.\d+)')
        if match:
            state = 'on probation' if gpa < float(match[1]) else 'not on probation (good standing)'
            lines.append(f"Premise check: the question assumes probation; the record shows cumulative GPA {gpa}, "
                         f"probation applies below {match[1]}, so the student is {state}. {p['citation']}")
        else:
            lines.append(f"Premise check: the question assumes probation; the record shows cumulative GPA {gpa}.")
    taken = {c['course'].upper(): c for c in student.get('completed_courses', [])}
    titles = {c.get('title', '').lower(): c for c in student.get('completed_courses', []) if c.get('title')}
    if re.search(r'\b(still )?need to take|have(n.t| not) taken|not taken yet\b', q, re.I):
        named = [''.join(m.split()).upper() for m in re.findall(CODE, q)]
        hits = [taken[c] for c in named if c in taken] + [c for t, c in titles.items() if t and t in q.lower()]
        for course in hits:
            lines.append(f"Premise check: the record already shows {course['course']} completed with {course['grade']} "
                         f"({course['term']}).")
    for code in re.findall(rf"(?:already (?:completed|passed|took|finished)|i(?:'ve| have) (?:completed|passed|taken|finished))\s+({CODE})", q, re.I):
        code = ''.join(code.split()).upper()
        if code not in taken:
            enrolled = any(e['course'] == code for e in student.get('current_enrollment', []))
            lines.append(f"Premise check: the record shows no completed attempt of {code}"
                         + (' (it is in current enrollment, not completed).' if enrolled else '.'))
    claim = re.search(r"\bi(?:'ve| have)(?: already)? (?:earned |got |completed )?(\d+) (?:earned )?credits\b", q, re.I)
    if claim and int(claim[1]) != student.get('earned_credits'):
        lines.append(f"Premise check: the question says {claim[1]} credits; the record shows {student.get('earned_credits')} "
                     f"earned credits and {student.get('current_credits')} registered credits.")
    gpa_claim = re.search(r'\bmy (?:cumulative )?gpa is (\d\.\d+)', q, re.I)
    if gpa_claim and gpa is not None and abs(float(gpa_claim[1]) - gpa) > 0.005:
        lines.append(f"Premise check: the question says GPA {gpa_claim[1]}; the record shows cumulative GPA {gpa}.")
    if re.search(r"\b(no holds|don'?t have (any )?holds?|without (any )?holds?)\b", q, re.I) and student.get('holds'):
        kinds = ', '.join(h.get('type', '') for h in student['holds'])
        lines.append(f"Premise check: the question assumes no holds; the record shows an active {kinds} hold.")
    standing = re.search(r"\bi'?m (?:a |now a )?(freshman|first-year|sophomore|junior|senior)\b", q, re.I)
    if standing:
        match, p = _threshold(passages, r'\|\s*Senior\s*\|\s*(\d+) or more\s*\|')
        lines.append(f"Premise check: the question says {standing[1].lower()} standing; the record shows "
                     f"{student.get('earned_credits')} earned credits." + (f" Senior standing needs {match[1]} or more. {p['citation']}" if match else ''))
    return lines


def premise_contradictions(question, student, passages):
    """V19: only the checks where the record contradicts the user's claim, as decisive 'No.' lines."""
    lines = []
    for line in premise_checks(question, student, passages):
        body = line.removeprefix('Premise check: ')
        confirmed = 'so the student is on probation' in body
        if not confirmed:
            lines.append('No. ' + body[0].upper() + body[1:])
    return list(dict.fromkeys(lines))
