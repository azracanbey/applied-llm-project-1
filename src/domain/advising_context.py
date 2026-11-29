"""Evidence selection for the small chat model. Inputs come from actual MCP calls."""
import re

from src.domain.evidence import extract_course_requirements
from src.domain.tool_context import explicit_student_course, missing_followup_tools, source_body


# Query vocabulary points to document headings. Facts and cutoffs come from passages.
TOPICS = (
    (r'\brepeat|retak|attempt|same course', ('Repeating courses',)),
    (r'overload|maximum.*credit|credit.*(?:maximum|limit)|more.*credit|additional.*credit', ('Maximum credit load', 'Eligibility')),
    (r'(?:full|part)[ -]time', ('Full-time and part-time status',)),
    (r'wait[ -]?list', ('Joining a waitlist',)),
    (r'\bhold', ('Holds',)),
    (r'probation', ('Academic probation', 'Conditions of probation')),
    (r'standing|earned credit', ('Class standing',)),
    (r'time conflict|overlap', ('Time conflicts',)),
    (r'refund|tuition.*back', ('Tuition refunds',)),
    (r'final grad|grade.*releas', ('Reporting of grades',)),
)


def topic_headings(text):
    return [h for pattern, headings in TOPICS if re.search(pattern, text, re.I) for h in headings]


def section_name(headings):
    return re.sub(r'^\d+(?:\.\d+)*\.?\s+', '', headings[-1]) if headings else ''


def augment_hits(query, hits, corpus):
    return augment_hits_with_sources(query, hits, corpus)[0]


def document_key(d):
    return (d.metadata['document'], d.metadata['page'], d.page_content)


def augment_hits_with_sources(query, hits, corpus):
    """The augmented results plus the keys of documents added only through a cross-reference."""
    codes = {c.upper() for c in re.findall(r'\b[A-Za-z]{2,8}\d{3,4}\b', query)}
    preferred = topic_headings(query)
    if codes:
        preferred += ['Letter grades', 'Meaning of a prerequisite']
    entries = [d for d in corpus if section_name(d.metadata.get('headings', [])).split(' ')[0] in codes]
    if any('standing' in d.page_content.lower() for d in entries):
        preferred.append('Class standing')
    deps = [d for h in dict.fromkeys(preferred) for d in corpus
            if section_name(d.metadata.get('headings', [])) == h]
    results = {}
    for d in [*entries, *deps, *hits]:
        results.setdefault(document_key(d), d)
    cross = set()
    for d in referenced_sections(hits, corpus):
        if document_key(d) not in results:
            results[document_key(d)] = d
            cross.add(document_key(d))
    return list(results.values()), cross


MAX_REFERENCED_SECTIONS = 2
MAX_PASSAGES_PER_SECTION = 3


def referenced_sections(hits, corpus):
    """V11: follow 'Section N' cross-references written in the returned passages themselves
    (e.g. a credit-limit rule pointing to the probation section) to that section's passages."""
    wanted = []
    for d in hits:
        for number in re.findall(r'\bSection (\d+)\b', d.page_content):
            key = (d.metadata['document'], number)
            if key not in wanted:
                wanted.append(key)
    present = {(d.metadata['document'], (d.metadata.get('headings') or [''])[0].split('.')[0]) for d in hits}
    added = []
    for document, number in wanted[:MAX_REFERENCED_SECTIONS]:
        if (document, number) in present:
            continue  # V17: the referenced section is already represented; more of it only dilutes.
        section = [d for d in corpus if d.metadata['document'] == document
                   and (d.metadata.get('headings') or [''])[0].startswith(f'{number}.')]
        added.extend(section[:MAX_PASSAGES_PER_SECTION])
    return added


def followup(question, payloads):
    pair = explicit_student_course(question)
    missing = missing_followup_tools(pair, payloads)
    students = [p['student'] for p in payloads if p.get('student')]
    courses = [p['course'] for p in payloads if p.get('course')]
    if any(p.get('passages') for p in payloads):
        return missing
    subjects = topic_headings(question)
    if pair and students:
        subjects.extend(['prerequisites', 'time conflicts', 'probation credit limit'])
        if students[-1].get('holds'):
            subjects.append('holds')
    if (students or courses) and subjects:
        query = ' '.join(dict.fromkeys(([pair[1]] if pair else []) + subjects))
        missing['search_regulations'] = f'search_regulations with query "{query}"'
    return missing


def schedule_conflicts(section, enrollment):
    """Return overlapping enrolled sections and whether all times were comparable."""
    conflicts = []
    known = enrollment is not None
    day_pattern = r'[MTWRFSU]+'
    time_pattern = r'(?:[01]\d|2[0-3]):[0-5]\d'
    if not (re.fullmatch(day_pattern, section.get('days', '')) and
            all(re.fullmatch(time_pattern, section.get(k, '')) for k in ('start', 'end')) and
            section['start'] < section['end']):
        return conflicts, False
    for item in enrollment or []:
        meeting = re.fullmatch(fr'({day_pattern}) ({time_pattern})-({time_pattern})', item.get('meeting', ''))
        if not meeting or meeting[2] >= meeting[3]:
            known = False
        elif set(meeting[1]) & set(section['days']) and section['start'] < meeting[3] and meeting[2] < section['end']:
            conflicts.append(item)
    return conflicts, known


def policy_text(p):
    return source_body(p['text'])


def case_evidence(question, payloads, comparisons):
    """Extract the portions used for cross-source reasoning, with their own provenance."""
    pair = explicit_student_course(question)
    student = next((p['student'] for p in payloads if p.get('student') and
                    (not pair or p['student']['student_id'] == pair[0])), {})
    course = next((p['course'] for p in payloads if p.get('course') and
                   (not pair or p['course']['code'] == pair[1])), {})
    passages = [p for data in payloads for p in data.get('passages',[])]
    by_heading = {section_name(p.get('headings', [])): p for p in passages}
    result = []
    def add(text, p=None):
        result.append(f"{text} {p['citation']}" if p else text)
    for comp in comparisons:
        if not pair or (comp['student_id'],comp['course_code']) != pair:
            continue
        for check in comp['checks']:
            if check['status'] != 'not_met':
                continue
            ref = check['source']
            citation = f"[{ref['document']}, p. {ref['page']}]"
            add(f"No. Registration blocked by {check['criterion']}. {citation}")
            if check['criterion'] == 'required_program':
                add(f"{course['code']} is restricted to {check['required']} majors only. Student's program: {check['observed']}. {citation}")
            for item in check.get('details', []):
                if item['status'] == 'not_met' and not item['completed_attempts']:
                    add(f"{item['course_code']} not completed" + (" (in progress)." if item['currently_enrolled'] else "."))
    for name,p in by_heading.items():
        body = ' '.join(policy_text(p).split())
        if name == 'Class standing' and student and 'earned_credits' in student:
            credits = student['earned_credits']
            for label, low, high in re.findall(r'\|\s*(\w+)\s*\|\s*(\d+) to (\d+)\s*\|',body):
                if int(low) <= credits <= int(high):
                    add(f'{credits} earned credits gives {label} standing.', p)
        elif name == 'Academic probation' and student:
            match = re.search(r'GPA falls below (\d+\.\d+)',body)
            if match and student.get('cumulative_gpa') is not None and student['cumulative_gpa'] < float(match[1]):
                add(f"Recorded GPA {student['cumulative_gpa']} is below the probation threshold of {match[1]}.", p)
                cond = by_heading.get('Conditions of probation')
                if cond:
                    match = re.search(r'no more than (\d+) credits',policy_text(cond))
                    if match:
                        add(f"Probation maximum {match[1]} credits. Current load {student['current_credits']} credits.",cond)
        elif name == 'Holds' and student.get('holds'):
            for hold in student['holds']:
                if hold['type'].lower() + ' hold' in body.lower() and 'cannot add a course' in body:
                    add(f"No. Active {hold['type']} hold prevents adding a course until cleared.", p)
        elif name == 'Full-time and part-time status' and student:
            match = re.search(r'(\d+) or more credits in a Fall or Spring term is a full-time',body)
            if match and re.search(r'Fall|Spring',student.get('current_term','')):
                value = student['current_credits']
                status = 'Full-time' if value >= int(match[1]) else 'Part-time'
                add(f"{status}. Registered for {value} credits. Full-time requires {match[1]} or more credits.", p)
    # Per-section arithmetic is kept separate from registration policy.
    if course.get('sections') and all(s['free_seats']==0 for s in course['sections']):
        add('All listed sections are full.')
    return '\n'.join(result)


def load_comparison(question, student, course, passages):
    """Compare a proposed registration against limits that actually appear in the evidence."""
    proposed = course.get('credits')
    if proposed is None and re.search(r'\b(add|additional|more|another|extra)\b', question, re.I):
        delta = re.search(r'\b(\d+)[ -]credit\b', question, re.I)
        if delta:
            proposed = int(delta[1])
    if not isinstance(proposed, int) or not isinstance(student.get('current_credits'),int):
        return []
    if not re.search(r'fall|spring',student.get('current_term',''),re.I):
        return []
    current = student['current_credits']
    total = current + proposed
    notes = [f'Proposed load: {current} + {proposed} = {total} credits.']
    for p in passages:
        body = ' '.join(policy_text(p).split())
        normal = re.search(r'maximum normal credit load .*? is (\d+) credits',body,re.I)
        if normal:
            maximum = int(normal[1])
            relation = 'exceeds' if total > maximum else 'is within'
            notes.append(f"{total} credits {relation} the normal limit of {maximum} credits. {p['citation']}")
        overload = re.search(r'more than (\d+) credits, up to a maximum of (\d+) credits',body)
        threshold = re.search(r'cumulative GPA is (\d+(?:\.\d+)?) or higher',body)
        gpa = student.get('cumulative_gpa')
        if overload and threshold and gpa is not None and 'advisor approves' in body and int(overload[1]) < total <= int(overload[2]):
            qualifies = gpa >= float(threshold[1])
            notes.append(f"Proposed {total} credits. Recorded GPA {gpa} {'meets' if qualifies else 'falls below'} "
                         f"the required GPA of {threshold[1]} or higher. Advisor approval required for this overload. {p['citation']}")
    notes.extend(probation_cap(student, total, passages))
    return list(dict.fromkeys(notes))


def probation_cap(student, total, passages):
    """V11: the probation credit cap from the returned rule text, applied to the proposed load."""
    gpa = student.get('cumulative_gpa')
    bodies = [(p, ' '.join(policy_text(p).split())) for p in passages]
    threshold = next((float(m[1]) for _, body in bodies
                      for m in [re.search(r'GPA falls below (\d+\.\d+)', body)] if m), None)
    cap = next(((int(m[1]), p) for p, body in bodies if 'probation' in body.lower()
                for m in [re.search(r'no more than (\d+) credits', body)] if m), None)
    if gpa is None or threshold is None or cap is None or gpa >= threshold:
        return []
    limit, source = cap
    if total > limit:
        return [f"No. Recorded GPA {gpa} is below {threshold}, so the student is on probation; the proposed "
                f"{total} credits exceed the probation maximum of {limit} credits. {source['citation']}"]
    return [f"Recorded GPA {gpa} is below {threshold} (probation); {total} credits is within the probation "
            f"maximum of {limit} credits. {source['citation']}"]


def decision_card(question, payloads, comparisons):
    """Lead with verified cross-source facts; retain source snippets for incidental questions."""
    pair = explicit_student_course(question)
    student = next((p['student'] for p in payloads if p.get('student') and
                    (not pair or p['student']['student_id'] == pair[0])), {})
    course = next((p['course'] for p in payloads if p.get('course') and
                   (not pair or p['course']['code'] == pair[1])), {})
    passages = [s for p in payloads for s in p.get('passages',[])]
    headings = topic_headings(question)
    if pair:
        headings.append('Meaning of a prerequisite')
    chosen = [s for s in passages if section_name(s.get('headings', [])) in headings
              or (pair and section_name(s.get('headings',[])).split(' ')[0] == pair[1])]
    if not chosen:
        chosen = passages[:3]
    lines = []
    for s in chosen:
        lines.append(f"{s['citation']} {policy_text(s)}")
    if course:
        codes = list(course.get('sections', []))
        for row in codes:
            left = row['waitlist_capacity'] - row['waitlisted']
            lines.append(f"Section {row['section']} ({row['days']} {row['start']}-{row['end']}): {row['free_seats']} free seats, "
                         f"waitlist {row['waitlisted']} of {row['waitlist_capacity']}, {left} waitlist spaces available.")
            conflicts, _ = schedule_conflicts(row, student.get('current_enrollment'))
            for item in conflicts:
                lines.append(f"Section {row['section']}: time conflict with {item['course']}-{item['section']}.")
        if codes and all(r['free_seats']==0 for r in codes):
            lines.append(f"All {len(codes)} sections are full. Immediate registration is unavailable.")
    if student:
        lines.append(f"Record {student['student_id']}: {student['program']}, {student['earned_credits']} earned credits, "
                     f"{student['current_credits']} registered credits, GPA {student['cumulative_gpa']}.")
        lines.extend(load_comparison(question, student, course, passages))
        if pair:
            for r in extract_course_requirements(passages):
                if r['course_code'] == pair[1]:
                    include = {pair[1], *(r['prerequisites'] or [])}
                    for item in student['completed_courses']:
                        if item['course'] in include:
                            lines.append(f"Completed {item['course']} with {item['grade']} ({item['term']}).")
        for comp in comparisons:
            if pair and (comp['student_id'],comp['course_code']) == pair:
                for check in comp['checks']:
                    for d in check.get('details',[]):
                        if d['status'] == 'not_met':
                            for a in d['completed_attempts']:
                                lines.append(f"Grade requirement failed: {a['grade']} in {d['course_code']}; required {check['minimum_grade']} or better.")
    lines.append(case_evidence(question, payloads, comparisons))
    return '\n'.join(dict.fromkeys(line for line in lines if line))


def verification_notes(question, payloads):
    """Validate numeric requests and distinguish section conflicts from course-wide blocks."""
    students = [p['student'] for p in payloads if p.get('student')]
    courses = [p['course'] for p in payloads if p.get('course')]
    passages = [s for p in payloads for s in p.get('passages', [])]
    by_heading = {section_name(p.get('headings',[])): p for p in passages}
    notes = []
    if len(students) == len(courses) == 1 and explicit_student_course(question):
        student, course = students[0], courses[0]
        for row in course['sections']:
            conflicts, known = schedule_conflicts(row, student.get('current_enrollment'))
            if known and not conflicts and row['free_seats'] > 0:
                notes.append(f"Section {row['section']} ({row['days']} {row['start']}-{row['end']}): {row['free_seats']} free seats and no timetable conflict.")
        repeat = by_heading.get('Repeating courses')
        attempts = [a for a in student['completed_courses'] if a['course'] == course['code']]
        if repeat and len(attempts)==1:
            body = ' '.join(policy_text(repeat).split())
            below = re.search(r'below ([A-F]), that is, a ([A-F]) or an? ([A-F])', body)
            limit = re.search(r'attempted no more than (\d+) times',body)
            if below and limit and attempts[0]['grade'] in below.groups()[1:] and len(attempts) < int(limit[1]):
                notes.append(f"Repeat-grade and attempt conditions met: one recorded attempt with {attempts[0]['grade']}, below {below[1]}; "
                             f"maximum {limit[1]} attempts. {repeat['citation']}")
    if re.search(r'\b(price|cost|fee|dollars|how much)\b',question,re.I) and not re.search('refund|back|percent',question,re.I):
        if passages and not any(re.search(r'\$\s*\d|\b\d+(?:\.\d+)?\s*(?:USD|dollars)\b',policy_text(p),re.I) for p in passages):
            notes.append('No monetary price is given in the returned passages. The documents and records do not specify the requested price.')
    if re.search(r'\b(date|when)\b',question,re.I):
        topics = topic_headings(question)
        specific = [p for h,p in by_heading.items() if h in topics]
        if specific and not any(re.search(r'\b(?:January|February|March|April|May|June|July|August|September|October|November|December)\b|\d{4}-\d\d-\d\d',policy_text(p),re.I) for p in specific):
            notes.append('The topic-specific passages give no exact date. Cite a date only when its named event matches the question.')
    return '\n'.join(notes)


def decisive_facts(question, payloads, comparisons):
    """Keep the observed value, its implication and its source in the same sentence."""
    pair = explicit_student_course(question)
    passages = [s for p in payloads for s in p.get('passages',[])]
    students = {p['student']['student_id']: p['student'] for p in payloads if p.get('student')}
    courses = {p['course']['code']: p['course'] for p in payloads if p.get('course')}
    stu = students.get(pair[0], {}) if pair else next(iter(students.values()), {})
    course = courses.get(pair[1], {}) if pair else next(iter(courses.values()), {})
    notes = []
    for comp in comparisons:
        if not pair or (comp['student_id'],comp['course_code']) != pair:
            continue
        for ch in comp['checks']:
            if ch['status'] != 'not_met':
                continue
            src = ch['source']
            cite = f"[{src['document']}, p. {src['page']}]"
            if ch['criterion'] == 'required_program':
                notes.append(f"No. The student is a {ch['observed']} major. {pair[1]} is restricted to {ch['required']} majors only. {cite}")
            if ch['criterion'] == 'minimum_earned_credits':
                notes.append(f"No. The record shows {ch['observed']} earned credits, below the {ch['required']} required for {pair[1]}. {cite}")
            if ch['criterion'] == 'completed_prerequisites':
                for detail in ch['details']:
                    if detail['status'] != 'not_met':
                        continue
                    code = detail['course_code']
                    attempts = detail['completed_attempts']
                    reason = ('the record shows ' + ', '.join(a['grade'] for a in attempts) + f' in {code}') if attempts else (
                        f'{code} is in progress and has not been completed' if detail['currently_enrolled'] else f'no completed attempt in {code} is recorded')
                    notes.append(f"No. {pair[1]} requires {code} with {ch['minimum_grade']} or better; {reason}. {cite}")
    for row in course.get('sections', []):
        conflicts, known = schedule_conflicts(row, stu.get('current_enrollment'))
        status = 'full' if row['free_seats']==0 else f"{row['free_seats']} free seats"
        wait = f"waitlist {row['waitlisted']} of {row['waitlist_capacity']}"
        if row['waitlisted']>=row['waitlist_capacity']:
            wait += ' (waitlist full)'
        schedule = ', time conflict with ' + ', '.join(f"{i['course']}-{i['section']}" for i in conflicts) if conflicts else ''
        if known and not conflicts:
            schedule = ', fits the recorded schedule'
        notes.append(f"Section {row['section']} ({row['days']} {row['start']}-{row['end']}): {status}, {wait}{schedule}.")
    if course.get('sections') and all(s['free_seats']==0 for s in course['sections']):
        notes.append(f"All sections of {course['code']} are full; no immediate seat can be added.")
    notes.extend(load_comparison(question, stu, course, passages))
    for p in passages:
        if section_name(p.get('headings',[])) == 'Holds' and stu.get('holds') and 'cannot add a course' in ' '.join(policy_text(p).split()):
            for hold in stu['holds']:
                if hold['type'] + ' hold' in policy_text(p):
                    notes.append(f"No. An active {hold['type']} hold prevents registration until cleared. {p['citation']}")
    # V11: every unmet requirement first, before seats, timetable and load facts.
    ordered = [n for n in notes if n.startswith('No.')] + [n for n in notes if not n.startswith('No.')]
    return '\n'.join(dict.fromkeys(ordered))


def withdrawal_status_question(question):
    return (explicit_student_course(question) is not None
            and re.search(r'\b(drop|dropping|withdraw|withdrawing)\b', question, re.I)
            and re.search(r'\b(full|part)[ -]time\b', question, re.I))


def status_lookup(question, payloads):
    """A hypothetical withdrawal needs the actual enrollment and the status rule."""
    if not withdrawal_status_question(question):
        return followup(question, payloads)
    student_id, _ = explicit_student_course(question)
    if not any(p.get('student', {}).get('student_id') == student_id for p in payloads):
        return {'get_student_record': f'look up the enrollment and credits for {student_id}'}
    if not any(section_name(s['headings']) == 'Full-time and part-time status'
               for p in payloads for s in p.get('passages', [])):
        return {'search_regulations': 'search for the undergraduate full-time and part-time status credit threshold'}
    return {}


def arithmetic_notes(question, payloads):
    """Compute evidence for section comparisons and a single proposed withdrawal."""
    courses = {p['course']['code']: p['course'] for p in payloads if p.get('course')}
    students = {p['student']['student_id']: p['student'] for p in payloads if p.get('student')}
    notes = []
    if len(courses) == 1 and re.search(r'\b(seats?|spaces?|places?)\b', question, re.I):
        course = next(iter(courses.values()))
        rows = course.get('sections', [])
        comparison = re.search(r'\b(more|fewer|difference|compare)\b', question, re.I)
        future = re.search(r'\b(will|future|tomorrow|next week|first day)\b', question, re.I)
        waitlist = re.search(r'wait[ -]?list', question, re.I)
        if not (comparison or future or waitlist):
            rows = []  # Simple current-seat lookups retain the audit response path.
        for row in rows:
            if not waitlist:
                notes.append(f"{course['code']} section {row['section']}: {row['free_seats']} immediate seats as of the schedule snapshot.")
                continue
            notes.append(f"{course['code']} section {row['section']}: {row['free_seats']} immediate seats; "
                         f"{row['waitlisted']} of {row['waitlist_capacity']} waitlist places occupied, "
                         f"{row['waitlist_capacity'] - row['waitlisted']} unused.")
        if future:
            notes.append("Future seat counts (a later date or the first day of class): unknown; the data contains only the schedule snapshot.")
        if len(rows) == 2 and re.search(r'\b(more|fewer|difference|compare)\b', question, re.I):
            low, high = sorted(rows, key=lambda row: row['free_seats'])
            notes.append(f"Open-seat difference: section {high['section']} minus section {low['section']} "
                         f"= {high['free_seats']} - {low['free_seats']} = {high['free_seats'] - low['free_seats']}.")
    pair = explicit_student_course(question)
    if not pair or pair[0] not in students or not re.search(r'\b(drop|dropping|withdraw|withdrawing)\b', question, re.I):
        return notes
    student = students[pair[0]]
    enrollment = [r for r in student.get('current_enrollment', []) if r['course'] == pair[1]]
    if len(enrollment) != 1 or not re.search(r'\b(credits?|load|full[ -]time|part[ -]time)\b', question, re.I):
        return notes
    current, removed = student['current_credits'], enrollment[0]['credits']
    projected = current - removed
    notes.append(f"If this withdrawal occurs, the load changes from {current} to {projected} credits "
                 f"({current} minus {removed} for {pair[1]}).")
    if re.search(r'fall|spring', student.get('current_term', ''), re.I):
        for p in (s for payload in payloads for s in payload.get('passages', [])):
            threshold = re.search(r'(\d+) or more credits in a Fall or Spring term is a full-time student',
                                  ' '.join(policy_text(p).split()), re.I)
            if threshold:
                status = 'full-time' if projected >= int(threshold[1]) else 'part-time'
                notes.append(f"Under the undergraduate rule the projected {projected} credits is {status}; "
                             f"full-time minimum {threshold[1]}. {p['citation']}")
                before = 'full-time' if current >= int(threshold[1]) else 'part-time'
                change = 'unchanged' if before == status else 'changed'
                notes.append(f"Before: {before} ({current}). After: {status} ({projected}). Status: {change}.")
                break
    return notes
