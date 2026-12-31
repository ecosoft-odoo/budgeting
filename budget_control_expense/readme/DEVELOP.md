An expense is both the document and the line of its budget: it has no
`_doc_rel`. Modules on top of this one extend the methods of `hr.expense`.

**Expense reports.** A module adding `hr.expense.sheet` needs no code for
the commitments and the budget checks when the report submits, approves,
refuses and resets its expenses with their own methods: the expenses are
checked together. What is left is to show the report:

- `sheet_id` on `expense.budget.move`, and the name of the report in its
  `_compute_reference()`, in `_compute_source_document()` of
  `account.budget.move` and in `_get_document_number()` of
  `budget.commit.forward`.
- `recompute_budget_move()` and `close_budget_move()` of the report call
  those of its expenses.
- `_docline_rel = "expense_line_ids"` and `_docline_type = "expense"` on
  the report, for the modules checking the budget of a document.
- Do not set `_doc_rel = "sheet_id"` on the expense: an expense without
  report could not commit, and a report is approved after its expenses,
  too late for their commitment date.

**Another budget table**, e.g. `advance.budget.move`, inheriting
`expense.budget.move`, for the expenses that are advances:

- Let the internal users read it (`ir.access`): else a new computation
  does not see its former moves, keeps them and commits twice.
- Give `alt_budget_move_model` and `alt_budget_move_field` in context to
  `recompute_budget_move()`, `close_budget_move()`, `commit_budget()` and
  `check_budget()` of these expenses only. Never to their `write()` or to
  the posting of journal entries: journal items read the context too.
- `_compute_commit()` is stored: choose the table by the expense, not by
  the context.
- `_can_batch_budget_precommit()` is false when there are such expenses.
- Leave them out of `uncommit_expense_budget()`, which journal entries
  call: their entries do not affect the budget.
- Their draft journal entry follows a commitment forward with
  `_forward_draft_entry()`, as in `_do_forward_commit()` and
  `_do_approve()`.
- Their page goes after the page `budget_commit` of the expense form.

**Returning another commitment**, e.g. the one of the advance that an
expense clears: extend `recompute_budget_move()`, after `super()`, and
`_uncommit_origin_budget()` of `budget.period`, with `doc_type`
`expense`, for the check before the submission.
