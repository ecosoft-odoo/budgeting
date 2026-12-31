This module adds an option on tier definitions to check the budget of the
document:

- when the validation is requested, so the requester knows before the reviewers
  that the budget is not sufficient
- when the tier is validated, as the budget may be consumed since the request

The check does not reserve the budget: it is committed when the document is
confirmed.

Bills and invoices are checked as on posting: vendor credit notes and customer
invoices, which return the budget, are not. Lines with *Not Affect Budget* are not
checked either.
