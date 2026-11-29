"""Conservative source parsing and record comparisons, not an answer lookup.

Numbers, course codes, grade cutoffs and programs come from returned passages.
Unrecognized grammar or conflicting evidence stays unknown. Passing these checks
never establishes full registration eligibility (other policies may apply).
"""
import re

COURSE = r'[A-Z]{2,8}\d{3,4}'


def source_of(passage):
    return {'document': passage['document'], 'page': passage['page']}


def extract_course_requirements(passages):
    requirements = []
    seen = set()
    for passage in passages:
        headings = passage.get('headings', [])
        if not headings or not re.match(r'^' + COURSE + r'\b', headings[-1]):
            continue
        code = headings[-1].split()[0]
        key = (code, passage['document'], passage['page'], passage['text'])
        if key in seen:
            continue
        seen.add(key)
        item = {'course_code': code, 'source': source_of(passage), 'quotes': [],
                'prerequisites': None, 'prerequisite_operator': None, 'minimum_grade': None,
                'minimum_earned_credits': None, 'required_program': None, 'unparsed': []}
        for line in passage['text'].splitlines():
            line = line.strip()
            match = re.match(r'^Prerequisites?:\s*(.+)$', line)
            if match:
                item['quotes'].append(line)
                value = match[1]
                if re.fullmatch(r'none\.?', value, re.I):
                    item['prerequisites'] = []
                    item['prerequisite_operator'] = 'all'
                    continue
                parsed = re.fullmatch(
                    r'(' + COURSE + r'(?:\s+(?:and|or)\s+' + COURSE + r')*),\s*'
                    r'(?:each\s+)?with a grade of ([A-Z][+-]?) or better\.?', value)
                if parsed and not (' and ' in parsed[1] and ' or ' in parsed[1]):
                    item['prerequisites'] = re.findall(COURSE, parsed[1])
                    item['prerequisite_operator'] = 'any' if ' or ' in parsed[1] else 'all'
                    item['minimum_grade'] = parsed[2]
                else:
                    item['unparsed'].append(line)
            elif line.startswith('Restriction:'):
                item['quotes'].append(line)
                value = line.partition(':')[2].strip()
                credits = re.fullmatch(r'[^()]+standing\s*\((\d+) or more earned credits\)\.?', value)
                program = re.fullmatch(r'([A-Za-z][A-Za-z &-]+) majors only\.?', value)
                if credits:
                    item['minimum_earned_credits'] = int(credits[1])
                elif program:
                    item['required_program'] = program[1].strip()
                else:
                    item['unparsed'].append(line)
        if item['prerequisites'] is None:
            item['unparsed'].append('No recognized prerequisite declaration in this passage.')
        requirements.append(item)
    return requirements


def extract_grade_policy(passages):
    points = {}
    alternatives = set()
    sources = []
    conflicting = set()
    for passage in passages:
        text = passage.get('text', '')
        found = False
        if re.search(r'\|\s*Grade\s*\|\s*Grade points\s*\|', text, re.I):
            for grade, number in re.findall(r'^\|\s*([A-Z][+-]?)\s*\|\s*(\d+(?:\.\d+)?)\s*\|', text, re.M):
                value = float(number)
                if grade in points and points[grade] != value:
                    conflicting.add(grade)
                points[grade] = value
                found = True
        # Only explicit positive satisfaction statements, never a failing grade
        # mentioned next to a negated prerequisite rule.
        for grade, qualifier in re.findall(r'\bA grade of ([A-Z][+-]?)\s+([^.]*)\bsatisfies a prerequisite\.', text):
            if not re.search(r"\b(no|not|never|cannot|unless|except|without)\b|n't", qualifier, re.I):
                alternatives.add(grade)
                found = True
        if found and source_of(passage) not in sources:
            sources.append(source_of(passage))
    for grade in conflicting:
        points.pop(grade, None)
    return {'grade_points': points, 'accepted_alternative_grades': sorted(alternatives),
            'sources': sources, 'conflicting_grades': sorted(conflicting)}


def prerequisite_check(student, rule, grade_policy):
    codes = rule['prerequisites']
    if codes is None:
        return {'criterion': 'completed_prerequisites', 'status': 'unknown',
                'reason': 'Prerequisite wording was not fully parsed.', 'source': rule['source']}
    details = []
    for code in codes:
        attempts = [a for a in student.get('completed_courses', []) if a.get('course') == code]
        current = any(a.get('course') == code for a in student.get('current_enrollment', []))
        if 'completed_courses' not in student:
            status = 'unknown'
        elif not attempts:
            status = 'not_met'
        else:
            outcomes = []
            for attempt in attempts:
                grade = attempt.get('grade')
                cutoff = rule['minimum_grade']
                points = grade_policy['grade_points']
                if grade in grade_policy['accepted_alternative_grades'] or (grade is not None and grade == cutoff):
                    outcomes.append(True)
                elif grade in points and cutoff in points:
                    outcomes.append(points[grade] >= points[cutoff])
                else:
                    outcomes.append(None)
            if outcomes and all(v is True for v in outcomes):
                status = 'met'
            elif outcomes and all(v is False for v in outcomes):
                status = 'not_met'
            else:
                # Repeated attempts with conflicting outcomes require repeat policy.
                status = 'unknown'
        details.append({'course_code': code, 'completed_attempts': attempts,
                        'currently_enrolled': current, 'status': status})
    statuses = [d['status'] for d in details]
    if rule['prerequisite_operator'] == 'any' and statuses:
        status = 'met' if 'met' in statuses else 'unknown' if 'unknown' in statuses else 'not_met'
    else:
        status = 'not_met' if 'not_met' in statuses else 'unknown' if 'unknown' in statuses else 'met'
    return {'criterion': 'completed_prerequisites', 'status': status, 'details': details,
            'reason': ('Grade ordering, repeat-attempt policy or completion evidence is unresolved.' if status == 'unknown' else None),
            'minimum_grade': rule['minimum_grade'], 'operator': rule['prerequisite_operator'],
            'source': rule['source'], 'grade_policy_sources': grade_policy['sources']}


def compare_record(student, rule, grade_policy):
    checks = [prerequisite_check(student, rule, grade_policy)]
    minimum = rule['minimum_earned_credits']
    if minimum is not None:
        observed = student.get('earned_credits')
        valid_number = isinstance(observed, (int, float)) and not isinstance(observed, bool)
        checks.append({'criterion': 'minimum_earned_credits', 'observed': observed,
                       'required': minimum, 'operator': '>=', 'source': rule['source'],
                       'status': ('met' if observed >= minimum else 'not_met') if valid_number else 'unknown'})
    if rule['required_program'] is not None:
        observed = student.get('program')
        normalize = lambda value: ' '.join(value.casefold().split())
        status = ('met' if normalize(observed) == normalize(rule['required_program']) else 'not_met') \
            if isinstance(observed, str) else 'unknown'
        checks.append({'criterion': 'required_program', 'observed': observed,
                       'required': rule['required_program'], 'status': status, 'source': rule['source']})
    if rule['unparsed']:
        checks.append({'criterion': 'unparsed_conditions', 'status': 'unknown',
                       'text': rule['unparsed'], 'source': rule['source']})
    return {'student_id': student.get('student_id'), 'course_code': rule['course_code'],
            'checks': checks, 'scope': 'Only extracted course-entry requirements; other rules and waivers are not resolved.',
            'full_eligibility_established': False}


def build_comparisons(payloads, passages):
    """Join only actual tool outputs in this question, never a model's guesses."""
    students = {p['student']['student_id']: p['student'] for p in payloads
                if isinstance(p.get('student'), dict) and p['student'].get('student_id')}
    requested_courses = {p['course']['code'] for p in payloads
                         if isinstance(p.get('course'), dict) and p['course'].get('code')}
    rules = extract_course_requirements(passages)
    grade_policy = extract_grade_policy(passages)
    comparisons = []
    for code in sorted(requested_courses):
        matching = [r for r in rules if r['course_code'] == code]
        # Conflicting or split course entries need a fuller source review.
        signatures = {repr({k:v for k,v in r.items() if k not in ('source','quotes')}) for r in matching}
        if len(signatures) > 1:
            for student in students.values():
                comparisons.append({'student_id': student['student_id'], 'course_code': code,
                                    'checks': [{'criterion':'conflicting_course_requirements','status':'unknown'}],
                                    'full_eligibility_established': False})
            continue
        if matching:
            for student in students.values():
                comparisons.append(compare_record(student, matching[0], grade_policy))
        else:
            for student in students.values():
                comparisons.append({'student_id': student['student_id'], 'course_code': code,
                                    'checks': [{'criterion': 'course_requirements_not_retrieved', 'status': 'unknown'}],
                                    'full_eligibility_established': False})
    return comparisons


def render_schedule_only(payloads):
    """A schedule is evidence of availability, never a personal eligibility record."""
    rows = []
    for payload in payloads:
        course = payload.get('course')
        if not isinstance(course, dict) or not course.get('code'):
            continue
        rows.append(f"{course['code']}: {course.get('title', '')}; credits: {course.get('credits', 'not supplied')}.")
        if not course.get('sections'):
            rows.append('No sections are listed in the returned schedule.')
        for section in course.get('sections', []):
            rows.append(f"- Section {section.get('section')}: {section.get('days')} "
                        f"{section.get('start')}-{section.get('end')}; {section.get('room', '')}; "
                        f"instructor: {section.get('instructor', 'not supplied')}; "
                        f"capacity: {section.get('capacity')}; enrolled: {section.get('enrolled')}; "
                        f"free seats: {section.get('free_seats')}; waitlisted: {section.get('waitlisted')}/"
                        f"{section.get('waitlist_capacity')}.")
    if not rows:
        return None
    return ('\n'.join(rows) + '\n\nThese are schedule facts only. Personal eligibility has not been established. '
            'For a personal eligibility check, the student id, student record and applicable regulations are needed; '
            'provide your student id if it has not already been supplied.')


def render_record_blockers(comparisons, payloads=()):
    """Render record/source mismatches or unresolved checks, never approval.

    This deliberately states recorded requirements rather than inferring the
    absence of waivers/appeals from a missing field. Raw model prose stays in trace.
    """
    rows = []
    unknown_rows = []
    met_rows = []
    for comparison in comparisons:
        for check in comparison['checks']:
            prefix = f"{comparison['student_id']} / {comparison['course_code']}"
            if check['status'] == 'met':
                detail = f"recorded {check.get('observed')}; required {check.get('operator', '=')} {check.get('required')}" \
                    if 'observed' in check else 'the extracted completed-prerequisite condition is met'
                source = check.get('source')
                citation = f" [{source['document']}, p. {source['page']}]" if source else ''
                met_rows.append(f"- {prefix}: {detail}.{citation}")
            if check['status'] == 'unknown':
                source = check.get('source')
                citation = f" [{source['document']}, p. {source['page']}]" if source else ''
                unknown_rows.append(f"- {prefix}: {check['criterion']} is not established by the available evidence.{citation}")
            if check['status'] != 'not_met':
                continue
            source = check['source']
            citation = f"[{source['document']}, p. {source['page']}]"
            prefix = f"{comparison['student_id']} / {comparison['course_code']}"
            if check['criterion'] == 'minimum_earned_credits':
                rows.append(f"- {prefix}: recorded earned credits = {check['observed']}; required >= {check['required']}. {citation}")
            elif check['criterion'] == 'required_program':
                rows.append(f"- {prefix}: recorded program = {check['observed']}; required program = {check['required']}. {citation}")
            elif check['criterion'] == 'completed_prerequisites':
                failed = [d['course_code'] for d in check['details'] if d['status'] == 'not_met']
                policy_citations = ' '.join(f"[{p['document']}, p. {p['page']}]" for p in check['grade_policy_sources'])
                rows.append(f"- {prefix}: the recorded completed courses/grades do not satisfy the {check['operator']} prerequisite condition for {', '.join(failed)} (minimum grade: {check['minimum_grade']}). Current enrollment is not a completed attempt. {citation} {policy_citations}".rstrip())
    if not rows and not unknown_rows:
        return None
    availability = []
    matched = {c['course_code'] for c in comparisons}
    for payload in payloads:
        course = payload.get('course', {})
        if course.get('code') not in matched:
            continue
        for section in course.get('sections', []):
            availability.append(f"- {course['code']} section {section.get('section')}: "
                                f"{section.get('days')} {section.get('start')}-{section.get('end')}; "
                                f"free seats: {section.get('free_seats')}; "
                                f"waitlisted: {section.get('waitlisted')}/{section.get('waitlist_capacity')}.")
    schedule = '\n\nCourse schedule facts:\n' + '\n'.join(availability) if availability else ''
    failure_text = 'The available record does not satisfy these retrieved course requirements:\n' + '\n'.join(rows) if rows else ''
    unknown_text = 'These checks remain unresolved, rather than passed or failed:\n' + '\n'.join(unknown_rows) if unknown_rows else ''
    met_text = 'Supported checks:\n' + '\n'.join(met_rows) if met_rows else ''
    details = '\n\n'.join(part for part in [failure_text, met_text, unknown_text] if part)
    return (details + schedule + '\n\nThis checks recorded course-entry conditions only. '
            'Waivers, exceptions and other registration conditions have not all been established; '
            'seat availability alone does not establish eligibility.')
