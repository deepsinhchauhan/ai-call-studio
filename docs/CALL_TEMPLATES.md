# Reusable call templates — 3 December 2026

## Delivered behavior

**Call templates** is a new workspace destination. Create a custom setup or adapt the HR interview and sales qualification starters. A template contains its name, category, purpose, instructions, information to collect, expected outcome, language and optional greeting. Create, edit, duplicate and delete actions are included. Templates are persisted in a separate MySQL table and use the existing dashboard authentication.

Put `{{field_name}}` in the purpose, instructions, questions, greeting or outcome to introduce a changing field. The editor discovers it, lets you set a readable label and default, and shows a preview. Defaults can be saved once for repeated calls; empty defaults must be supplied when calling. HR includes company, role, date, time, timezone and interview location; sales includes company and product. Starters are editable suggestions, not automatically saved templates or real business data.

**New Call** shows the recipient number and optional contact name first, followed by compact template choices with a name, category and short purpose. **+ New template** opens the separate **Call instructions** screen. No instruction form is shown on the initial call screen. Saving automatically selects the new template and returns to the call form; canceling, closing or pressing Escape returns without changing the previous selection. In both cases recipient details are preserved. Changing fields stay in a collapsed disclosure when defaults are complete, and open when required values are missing. Changing the template keeps the recipient. The last used template is remembered within the signed-in session, while each new recipient starts blank.

The server resolves placeholders with one plain-text substitution pass, checks required values and expanded lengths, rejects malformed or unknown fields, and rejects a stale revision before reserving or dialing. Updates use revision checks to prevent overwriting another editor's changes. Each call stores its resolved instructions and source template ID/name independently. Editing or deleting the source never rewrites past calls. Call Details exposes the saved brief.

The isolated demo supports the same creation and reuse workflow in memory. Its network policy and API adapter continue to prevent real API access, AI usage and phone calls. Reset or reload clears demo templates.

## Responsive interface and visual review

The existing **Framed sheet** direction (seed 1118695889), waveform identity, IBM Plex Sans and muted communication palette were retained. No redraws, external font requests or new asset dependencies were needed. The library's saved setups lead the screen; purpose and collected information provide the substance of each setup. The call form prioritizes recipient inputs, followed by named template choices and their short briefs; detailed instruction authoring is a separate screen reached through the plus action. The editor pairs content with reusable defaults and a preview, stacking on phones. Modal header/actions remain separate from the scrolling form body. Focus trapping, Escape, focus return, inert backgrounds, loading, empty, error and retry states are included.

Functional browser checks covered **320, 390, 768, 1024, 1440 and 1920px**, including horizontal overflow, reachable fields and footer clearance. Screenshots of library, call form and editor were opened and reviewed at desktop, tablet and phone widths. The largest content answers the screen's question; edges align; categories use the established accent; template counts derive from the returned rows; empty libraries remain actionable. No fictional performance metrics or call records were introduced into the real dashboard.

The design skill's real-Chrome inspector ran on all three screens at **1440, 768 and 390px**. Each reported **0 failures and 0 warnings**. The two modal inspections allow only `covered-text`, because the deliberately inert page behind a modal is covered. Source lint reported 0 failures and one warning for the existing floating toast shadow; resting panels have no shadow. Visual fixtures and screenshots are ignored under `.artifacts/templates` and are excluded from deployment.

## Executed verification

| Check | Result |
| --- | --- |
| Python API, engine, bridge, deployment and template regressions | 226 passed; 3 MySQL tests run separately below |
| Real isolated MySQL tests | 3 passed |
| Frontend state tests | 11 passed |
| Browser checks across dashboard, demo, AI settings and templates | 67 distinct checks passed |
| Template library, call form and editor visual inspections | 0 failures, 0 warnings on each screen |
| JavaScript syntax and Git whitespace checks | Passed |

The browser suite initially passed all 64 then-existing checks. After the final changes, 58 dashboard/demo/template checks passed, and the additional demo-template check passed separately; the 8 unchanged AI-settings checks had passed in the full run. This covers 67 distinct browser cases. Python template tests cover dashboard-versus-engine authentication, create/read/update/delete, stale revisions, malformed placeholders, missing/unknown/oversized values, expansion limits, literal substitution, call snapshots and rejection before dialing. The real MySQL checks use disposable databases on port 13307 and prove persistence, start-of-call instruction delivery, preservation after edit/delete, repeatable additive migration and template backup.

The sandbox initially prevented browser/test child processes and denied pytest temporary paths. Local test commands were rerun with approved execution permissions and workspace-local pytest artifacts. One overlapping browser launch hit the test server's occupied port; it was rerun successfully after the other run ended. These were execution-environment issues. The only Python warning was the pre-existing `audioop` deprecation in the local VAD module.

## Release state

The new backend module and frontend script are included in both source release allowlists. Health checks cover the template API and script. The additive migration backs up an existing `call_templates` table, creates it when absent, and adds nullable source-template columns to calls. Existing history is retained; templates have no cascading relationship to calls.

Use the reviewed migration/deployment workflow before enabling this version on an existing installation. Template CRUD, source integrity, authentication and the fictional demo can be verified without originating a call. A consenting real cellular/provider acceptance call remains a separate live check.


## Recipient-first UI revision

The revised flow was checked in 60 distinct browser cases across the dashboard, demo and template workflows. It verifies the two initial recipient inputs, absence of instruction textareas, recipient-before-template order, template names and briefs, plus-to-editor navigation, save-and-select, cancel/Escape return, recipient preservation, unchanged calling controls, missing-variable validation and widths from 320 to 1920px. One dashboard mock initially copied a template ID into the call ID; the fixture was corrected and its call-specific hangup check passed on rerun. The other 59 cases passed in the main run. Backend behavior and schema did not change in this revision, so the earlier Python/MySQL verification remains applicable.

The revised call form and instruction screen were independently inspected in Chrome at 1440, 768 and 390px. Both reported 0 failures and 0 warnings; screenshots were opened at all three sizes. The modal-only covered-text allowance continues to apply to the inert background. Source lint has 0 failures and the existing floating-toast-shadow warning. Visual artifacts remain in `.artifacts/templates/recipient-inspect` and `.artifacts/templates/instructions-inspect`.


## Inline editing and confirmed deletion

Each saved template in New Call has a separate Edit action beside its name and brief. The action opens the existing editor without selecting that template or losing the recipient. Saving an edit to the currently selected template refreshes its revision and saved defaults, preserving per-call values that differ from the old defaults. Editing a different template keeps the original selection. Cancel and Escape restore the call form and focus the corresponding Edit action.

Delete template appears only in the editor for an existing template, never in the call picker, library list or new-template form. A custom in-app confirmation names the saved template and explains that past calls retain their original instructions. Keep template, the close control and Escape dismiss only the confirmation; Yes, delete is required before a DELETE request. Cancel sends no DELETE request. Confirm sends one request; the action remains disabled while pending, failed deletion leaves the editor available for retry, and duplicate invocations are ignored. Deleting the selected template clears its selection and changing fields, disables Start call, and keeps the recipient. A deletion completing after the editor is closed also reconciles the call picker. An unrelated selected template stays selected.

Five focused edit/delete cases passed three consecutive repetitions (15 successful executions). They cover updated revisions, preserved recipient/per-call values, unselected-template editing, canceled and confirmed deletion, deletion failure/retry, duplicate prevention and closing during a pending delete. All 74 distinct browser checks are verified: the full regression run passed 68, while 6 responsive checks initially stopped on an ambiguous Edit locator matching both the library and active dialog. Scoping those checks to the dialog resolved the ambiguity; all 6 passed on rerun at 320, 390, 768, 1024, 1440 and 1920px. The new isolated-demo test also verifies editing, canceled/confirmed deletion, retained recipient details and unchanged sample call history without API access.

The picker with Edit actions and the editor with Delete were inspected in Chrome at 1440, 768 and 390px: both have 0 failures and 0 warnings. Screenshots at every inspection width were opened and reviewed. Reports are in ignored `.artifacts/templates/edit-choice-inspect` and `.artifacts/templates/edit-delete-inspect`. The modal-only covered-text allowance applies to the inert background. Source lint and syntax/whitespace checks passed; the sole lint warning remains the existing floating toast shadow. Backend persistence, authentication and call-history behavior were not changed.


## Selection, data-retention fixes and custom confirmation

The reported selection defect was reproduced after clicking the template: a focus-within outline on the label stopped before Edit, while the row and radio carried their own outlines. Pointer selection now uses the row border alone. Keyboard focus has a deliberate outline around the complete row. Clicked and keyboard-focused screenshots were reviewed at 900px, and the clicked phone layout at 390px.

The additional bug review reproduced and fixed three issues before rerunning the regressions:

- Switching to another template and back discarded values entered for that call. Each call form now keeps a separate draft for each template revision and drops it when the template revision changes.
- Temporarily editing a placeholder erased its label/default. The editor retains field drafts while text is being edited, while only currently referenced fields are sent to the API.
- Changing an automatically recognized phone number retained the previous recipient name. Automatically filled names now clear when the destination changes; manually entered names remain.

Four invalid legacy bytes in the presentation script were also normalized to UTF-8 so missing-value dashes render correctly. All dashboard JS, CSS and HTML files were checked for valid UTF-8.

The browser-native template confirmation popup has been replaced by a styled in-app dialog. It is an accessible alertdialog with a named template, Keep template and Yes, delete buttons, safe initial focus, focus trapping and Escape handling. Cancel, close and Escape preserve the editor, selection and recipient. Only confirming starts deletion. The dialog uses the existing app typography, colors and panel radius and fits at 320 through 1920px. The existing native confirmation for deleting a call-history record is outside this template-specific change.

Final regression verification: 39 template/demo browser checks passed, followed by 40 dashboard/AI-settings checks, for 79 distinct successful cases. The four new focused regressions also passed after the three data bugs were reproduced. Source syntax, whitespace, UTF-8 and design lint passed; the only source lint warning is the existing floating toast shadow. Screenshots of pointer selection, keyboard focus and the confirmation at desktop, tablet and phone sizes were opened and reviewed. Visual reports and screenshots remain under ignored `.artifacts/templates`. Backend behavior and database schema did not change in this revision.

The final custom-confirmation Chrome inspector passed with 0 failures and 0 warnings at 1440, 768 and 390px. Only covered-text is allowed for the intentionally covered, inactive editor behind the modal. The final screenshots were opened at all three widths.


## Conditional call-picker copy

When no templates are available, the picker heading is No call templates yet and the only supporting copy is Use the + button to add your first set of instructions. The + New template action stays beside it; no duplicate empty block or generic selection subtitle is shown. Once a template exists, the Call templates heading and named choices appear. Deleting the last template returns to the empty state. Start call remains disabled until a template is selected. Loading failures retain a separate retry message rather than claiming that the library is empty.

All 25 template browser checks passed, including empty/populated transitions, required selection, error recovery and responsive layouts from 320 to 1920px. Desktop and phone screenshots of the empty state were reviewed.
