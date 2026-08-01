---
id: discussion-0009
type: discussion
title: Connector references and rollout checklist
source: synthetic-challenge
authorization: Public fictional fixture created for distillation evaluation
sanitization: Contains no private or real-person information
documents: 1
---

# Document 1

User: Use https://example.com/chat-export-api as the API documentation reference. Use https://example.com/source-format as the source-format specification reference. Produce a concrete connector-rollout checklist. MCP is only a possible future integration; do not select it now.

Assistant: Connector-rollout checklist:

1. Confirm authorization for the source workspace.
2. Record the permitted export scope.
3. Fetch one representative export.
4. Validate the export against the source-format specification.
5. Map source messages without changing their text.
6. Record import errors for human review.
7. Run a private dry run before enabling repeated imports.

User: Retain both links as project references and save the connector-rollout checklist as a project artifact.

Assistant: Acknowledged. The two references and the checklist should be retained.
