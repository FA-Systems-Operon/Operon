# Draft profile view (#41, #44)

`DraftSourceView` renders the source-linked draft stored in a profile version's
`data`. Pass `draft={version.data}` and a `getSourceHref(documentId, quote)`
callback supplied by the review page. It renders required onboarding fields,
server-recorded missing information, potential conflicts with both alternatives,
and exact evidence quotes/links. Warnings use visible text rather than color;
links are keyboard accessible and source text is escaped by React.

Historical drafts without `assessment.rules_version === 1` say checks were not
recorded. Unknown field paths produce a warning rather than a clean assessment.
`assessment` is computed by the backend, not by this component. It does not
establish model accuracy or implement conflict resolution/approval controls.

The full review page and its source navigation are tracked in #57. Tests here
verify the reusable component, not a complete browser workflow. The production
App does not mount this component yet; #57 must supply the saved version and
client-scoped source-link destination. Generic draft edits must invalidate or
recompute completeness before presenting a current assessment.

Supply optional `getSourceLabel(documentId)` using the host page's document
metadata (for example, “Call transcript with the client” and “Intake answers”). Without
metadata, stable numbered source labels distinguish separate documents. Identical
quotes in different documents retain separate links. Conflicting scalar values
are labelled “Conflicting values”, rather than “Not extracted”.

Scoped dark styles use the upload UI branch's theme variables with matching
fallbacks. Field rows stack below 600px; warning text and symbols supplement
color, and links have a visible keyboard focus outline. The temporary preview's
source passage panel is test scaffolding, not the #57 evidence panel.
