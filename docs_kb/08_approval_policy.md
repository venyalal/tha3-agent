# Approval Policy

## 1. Scope
This policy governs how a promo plan produced by the Planner/Analyst/
Critic agents becomes a final, exportable plan.

## 2. Human approval required
No calendar file (.ics) or plan document (.docx) may be generated
until a human has explicitly approved the plan. The document tools
raise an ApprovalRequired error if asked to write a file for a plan
that has not been approved.

## 3. What the human reviews
Before approving, the human should see: the simulated baseline and
promo units, promo spend, gross margin, incremental profit, and any
Critic findings (margin floor breach, discount limit breach, missing
citation).

## 4. Rejection
If the human rejects a plan, no files are written and the plan is
returned to the Planner with the rejection reason attached.
