---
name: professional-identity-matching
description: Rules for deciding whether two people records are the same person. Use when changing app/people/identity.py.
---
A person is (company, normalized full name). Never merge similar names; flag same surname plus same first initial as possible duplicate. Former and board/advisor titles are not current employees.
Validate: tests test_identical_names_not_merged, test_former_employee_not_current, test_possible_duplicates_flagged_not_merged.
