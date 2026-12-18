# How I reconcile facility ownership

The sales risk is sending a rep to the wrong decision maker. I treat a false ownership change as more costly than an unresolved lead, especially when a past operator still owes money.

## What I found

The December 18 read-only comparison covered 35 listings and 121 CRM accounts. It yielded 22 matches, 12 proposed changes for listed sites and one unresolved multi-account site. Three additional Bellhaven children were absent from the directory. These are snapshot counts before this review session. The earlier version had already been used on this sandbox.

| Recommendation | Count | Reason to review |
| --- | ---: | --- |
| Rename | 3 | Consistent premises, care and parent. Only one also has a matching phone. |
| Create a successor and link prior account | 2 | Revenue and open AR are both positive. |
| Reparent directly | 1 | No protected balance. Verify the apparent operator and name change together. |
| Retire a duplicate | 1 | One of two copies matches the published phone. |
| Correct ZIP | 1 | Same phone and street. Check the billing address convention. |
| Create a facility | 4 | Three lack a candidate. One has a local namesake with different contact details. |
| Flag ownership for review | 3 | A missing listing cannot establish a sale or closure. |

## How I matched

I follow pagination and community links, including links from the homepage. I check the published directory count and the CRM total and reject duplicate IDs. The scraper keeps all care offerings and the published phone.

I normalize street suffixes and directional terms. State plus city or ZIP narrows the street and name search. Exact phones and same-state full names add candidates that a street search can miss. A high address score only gets a record onto the comparison list. The decision also considers competing matches, parent, account status, phone, care and financial history.

Chesterton’s phone, normalized street, ZIP, care and parent support a rename. In Owosso I would keep the copy with the directory phone. Both records have the same normalized address, name, care and parent, and the losing copy has no billing history. The proposed update marks it Inactive and sets duplicate_of_account to the survivor. Kettering has three plausible records and no matching phone. I would verify the operator before picking any of them. A PO box can be a valid billing address, so I leave it intact when the name, phone and parent agree.

For Marietta and Tiffin I would preserve the original parent and balances, create and verify the current account under Bellhaven, and set only chow_current_account on the original. If either billing measure is zero, a direct move is eligible after identity review. Missing or invalid values stop the move.

## Reruns and limits

The daily job only reads. Approval rechecks current evidence before writing, then reads the changed record back. An unchanged rejection stays suppressed. A failed or interrupted write blocks further attempts until reconciled. The sandbox cannot guarantee an atomic create and link. My next changes would be a guided recovery flow, independent operator evidence for ambiguous rebrands and a verified way to represent multiple care offerings. I map Memory Support to Memory Care and Short-Term Rehabilitation & Nursing to Skilled Nursing when creating single-service records.

## AI use

I used Codex to adapt my existing Constellation interface, inspect the scraper and matching rules, build the approval flow, and generate tests and this writeup. Checks included comparing the directory and CRM snapshots, testing both sides of the billing rule, interrupting a simulated transfer and re-running decisions against a disposable copy. The pipeline makes no model calls. Reviewers decide which changes to apply.
