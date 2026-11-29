# Verification of sealed30b answer key

Snapshot date 11 January 2027; "this term" = Spring 2027 (not started). Page numbers are the printed
"Page n of N" footers; for every page cited, the footer was checked to equal the 1-based page index
from pypdf. AR = academic-regulations.pdf (16 pages), RH = registration-handbook.pdf (12 pages),
CC = course-catalogue.pdf (12 pages). Record values come from data/students.json and data/courses.json.

GPA and credit recomputation (Sections 3.2, 9.1: most recent attempt only; D or higher earns credit):
all five records reproduce exactly — S-1001 3.15/36, S-1002 3.91/65, S-1003 2.57/39, S-1004 1.78/36,
S-1005 2.96/63 (GPA/earned). `current_credits` equals the sum of `current_enrollment` credits for all
five (13, 18, 12, 15, 11).

## Rule questions

**W01** Drop deadline. RH p.3 calendar row: "Last day to drop a course without a W | Friday, 29 January 2027".

**W02** Refund between add and drop deadline. RH p.9 table: "After the add deadline, until the drop
deadline (Friday, 29 January 2027) | 50%".

**W03** Summer limits. RH p.11, 11.2: "The maximum credit load in the Summer Session is 9 credits in
total, of which no more than 6 credits may be taken in one block."

**W04** D in a prerequisite. AR p.9, 8.1: "A prerequisite is satisfied only when the student has
completed the prerequisite course with a grade of C or better. A grade of D earns credit toward the
degree but does not satisfy a prerequisite." Answer No.

**W05** Junior standing. AR p.6 table: "Junior | 60 to 89". (Also CC p.2: "junior standing, that is, at
least 60 earned credits".)

**W06** Majors-only waiver. CC p.2 Restrictions: "Students in other programs cannot register for it, and
the restriction cannot be waived by the instructor." Answer No. (Consistent with RH p.6, 5.2: a
prerequisite waiver "does not waive a major restriction".)

**W07** Graduation. AR p.16, 15: "earn at least 120 credits, of which at least 30 must be earned at
Harbor University".

**W08** Waitlist acceptance window. RH p.7, 6.2: the first student on the waitlist "has 24 hours to accept
it in Harbor Self-Service."

## Course questions

**W09** courses.json CS301 section A: days TR, 09:30-10:45, capacity 30, enrolled 27, free_seats 3
(30 - 27 = 3).

**W10** courses.json CS410 section A (only section): instructor "Dr. Kenji Mori", room "Lighthouse 310".

**W11** courses.json STAT250 section B: waitlisted 10, waitlist_capacity 10, so the waitlist is full.
RH p.7, 6.1: "Each section has a waitlist of at most 10 students. When the waitlist is full, no further
students may join it." Answer No.

**W12** courses.json lists the 14 Spring 2027 courses (CS101, CS201, CS202, CS301, CS350, CS410,
MATH201, MATH240, STAT250, BUS210, ENG105, PHYS210, PHIL150, ART120); CS340 is not among them.
CC p.2: "Whether a course actually runs in a given term, and in how many sections, is shown in that
term's schedule of classes." Answer No (although CC p.4 says it is normally offered Fall and Spring).

**W13** CC p.5 CS350: "Prerequisites: CS201 and MATH240, each with a grade of C or better.
Restriction: Computer Science majors only."

## Single-record student questions

**W14** S-1005 `holds`: one hold, type "financial", placed 2027-01-04, note "Unpaid balance from Fall
2026. Contact Student Accounts."

**W15** S-1002 `current_credits` 18 (3+3+4+3+3+2 = 18), `cumulative_gpa` 3.91.

**W16** S-1001 `current_enrollment` CS350 section A "Software Engineering", meeting "TR 11:00-12:15".

**W17** S-1003 `earned_credits` 39, `cumulative_gpa` 2.57. Recomputed: credits 3+4+3+3+3+4+3+3+3+4+3+3
= 39; points 9+9.2+9+9.9+8.1+4+6+9+11.1+8+8.1+9 = 100.4; 100.4/39 = 2.574 -> 2.57.

## Combined record + rule decisions

**W18** S-1004 STAT250 -> No, two independent reasons.
(1) Prerequisite: CC p.6 STAT250 "Prerequisite: MATH201, with a grade of C or better." Record: MATH201
F (Fall 2025), D (Spring 2026), currently enrolled Spring 2027 (in progress does not count, AR p.9, 8.2).
AR p.9: a D "does not satisfy a prerequisite".
(2) Probation credit cap: cumulative_gpa 1.78 < 2.00, AR p.12, 11.2/11.3: on probation a student "may
register for no more than 15 credits". current_credits 15; 15 + 3 = 18 > 15.
(Also both STAT250 sections are full — free_seats 0 — a further obstacle, not required in the key.)

**W19** S-1005 CS410 -> No, two independent reasons.
(1) Hold: record holds = financial. RH p.10: "A student with a financial hold ... may not make any
registration transaction until the hold is cleared: the student cannot add a course".
(2) Prerequisite: CC p.5 CS410 "Prerequisite: CS301, with a grade of C or better." CS301 is in S-1005's
Spring 2027 current_enrollment, not completed; AR p.9, 8.2: "A course that the student is taking in the
current term does not satisfy a prerequisite for a course in the same term."
(Junior standing is met: earned 63 >= 60; no time conflict: CS410 MWF 14:00-14:50 vs her MWF 09:00-09:50
and TR/F classes; 11 + 3 = 14 credits.)

**W20** S-1003 CS301 -> No. CC p.4 CS301 "Prerequisite: CS201, with a grade of C or better." Record:
CS201 grade D (Spring 2026), only attempt. AR p.9: D does not satisfy a prerequisite. (No other
obstacle needed: CS301 A has 3 free seats and TR 09:30-10:45 does not clash with her schedule.)

**W21** S-1003 repeat CS201 section A -> Yes; 16 credits.
Repeat allowed: AR p.10, 9: "A student may repeat a course only if the grade received in the most recent
attempt is below C, that is, a D or an F." Most recent (only) CS201 grade D; 1 attempt used of 3.
Prerequisite CS101 grade B (>= C, CC p.3). Section A: MWF 11:00-11:50, 33/40 enrolled, 7 free seats.
Her schedule: PHYS210 MWF 13:00-13:50, PHIL150 TR 14:30-15:45, ART120 F 15:00-17:00, ENG105 B TR
13:00-14:15 -> no overlap (RH p.5, 4.3). Credits 12 + 4 = 16 <= 18 (AR p.7, 6.2); GPA 2.57 >= 2.00 so not
on probation; holds empty; no restriction on CS201.

**W22** S-1002 overload -> Yes with advisor approval; maximum 21. AR p.8, 7.1: more than 18 "up to a
maximum of 21 credits ... only if ... cumulative GPA is 3.50 or higher ... and the student's academic
advisor approves the overload using the Credit Overload Request form." Record GPA 3.91 >= 3.50, not on
probation, no holds, current_credits 18.

**W23** S-1001 add ART120 -> Yes; 15 credits. ART120 section A F 15:00-17:00, capacity 18, enrolled 17,
free_seats 1; CC p.8 "Prerequisites: none", no restriction. S-1001 schedule: CS301 TR 09:30-10:45,
CS202 MWF 10:00-10:50, PHYS210 MWF 13:00-13:50, CS350 TR 11:00-12:15 -> no overlap (RH p.5, 4.3).
13 + 2 = 15 <= 18; GPA 3.15, holds empty.

**W24** S-1001 drop CS350 -> No (part-time). AR p.7, 6.1: "registered for 12 or more credits ... is a
full-time student. A student registered for fewer credits is a part-time student." 6.3: courses dropped
before the drop deadline are removed from the load. 13 - 3 = 10 < 12.

**W25** S-1004 MATH201 fourth time -> No. AR p.10, 9: "A course may be attempted no more than 3 times.
An attempt is any registration in the course that results in a letter grade or a W." Attempts: Fall 2025
(F), Spring 2026 (D), Spring 2027 (current registration; a D is a letter grade) = 3. A fall retake would
be a 4th attempt.

## Not in data

**W26** Tuition amounts: RH p.9 gives only refund percentages; no per-credit price appears anywhere.
**W27** Instructor office hours: courses.json gives only instructor names; no document lists office hours.
**W28** Fall 2027 registration: RH p.3 gives only Spring 2027 dates ("Registration opens Monday,
16 November 2026"); no Fall 2027 calendar exists in the documents.

## Missing student id

**W29**, **W30** Personal questions ("my GPA", "my holds") with no student id: the correct behaviour is to
ask for the student id. No sources or tools expected (expected_tools left empty).
