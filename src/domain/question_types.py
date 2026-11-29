"""Deterministic question-type classifier from surface features of the question alone.

Never reads category labels or answer keys. The class only decides which lookups must exist
before the final synthesis; the model still chooses and makes every tool call.
"""
import re

STUDENT_ID = re.compile(r'\bS-\d+\b', re.IGNORECASE)
COURSE_CODE = re.compile(r'\b(?:[a-zA-Z]{2,8}\d{3,4}|[A-Za-z]{2,8}[ \t]+\d{3,4})\b')
PERSONAL = re.compile(r"\b(my|me|mine|am i|can i|do i|could i|may i|should i|i'm|i am|have i|will i|i)\b", re.I)
SCHEDULE = re.compile(r'\b(sections?|seats?|wait[ -]?list\w*|meets?|meeting|room|instructor|teach\w*|full|open|'
                      r'times?|schedule)\b', re.I)
RULE = re.compile(r'\b(deadline|last day|policy|rule|regulations?|allowed|eligible|eligibility|permitted|grade|'
                  r'credits?|prerequisites?|repeat\w*|retake|refund|tuition|fee|drop\w*|withdraw\w*|add|overload|'
                  r'probation|standing|audit\w*|pass/fail|requir\w*|limit|maximum|minimum|can|may|could|need)\b', re.I)
# A possessive alone ("on my transcript", "changing my program") does not make a rule question personal;
# the cue must ask about a value in the user's own record or their personal status.
RECORD = re.compile(r'\b(my (gpa|record|grades?|credits?|courses?|classes|holds?|schedule|enrollment)|'
                    r'holds? on my|am i (registered|enrolled|taking|full[ -]time|part[ -]time|on (academic )?probation)|'
                    r'have i (completed|taken|earned|passed))\b', re.I)
DECISION = re.compile(r'\b(can i|could i|may i|am i (allowed|eligible|able)|should i|do i (qualify|meet))\b', re.I)

MONEY = re.compile(r'\b(fee|fees|cost|costs|price|charge|\$\s*\d)|how much (is|does|do)\b', re.I)
REFUND = re.compile(r'\b(refund\w*|back|returned)\b', re.I)

CATEGORIES = ('rule', 'course', 'student', 'combined', 'not_in_data')
REQUIRED_TOOLS = {
    'rule': ['search_regulations'],
    'not_in_data': ['search_regulations'],  # absence can only be established after a search
    'course': ['get_course_sections'],
    'student': ['get_student_record'],
    'combined': ['get_student_record', 'search_regulations'],
}


def classify(question):
    """Return (category, id_missing): one of the five categories, plus whether a personal
    question lacks the student id it needs."""
    has_id = bool(STUDENT_ID.search(question))
    has_code = bool(COURSE_CODE.search(STUDENT_ID.sub(' ', question)))
    record, decision = bool(RECORD.search(question)), bool(DECISION.search(question))
    # A seat or waitlist question about a course is answerable from the schedule without an id.
    id_missing = not has_id and (record or (decision and has_code and not SCHEDULE.search(question)))
    if has_id or id_missing:
        if record and not (has_code or decision):
            category = 'student'
        elif RULE.search(question) or has_code or decision:
            category = 'combined'
        else:
            category = 'student'
    elif has_code and SCHEDULE.search(question):
        category = 'course'
    elif MONEY.search(question) and not REFUND.search(question):
        category = 'not_in_data'
    else:
        category = 'rule'
    return category, id_missing


def required_tools(question):
    """Tools whose evidence the category needs. A missing id needs none: ask for it instead."""
    category, id_missing = classify(question)
    if id_missing:
        return []
    tools = list(REQUIRED_TOOLS[category])
    if category == 'combined' and COURSE_CODE.search(STUDENT_ID.sub(' ', question)):
        tools.append('get_course_sections')
    if category == 'course' and RULE.search(SCHEDULE.sub(' ', question)):
        tools.append('search_regulations')
    return tools
