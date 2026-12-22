# Threat model

ClaimCV runs on one person's computer and holds a CV, contact details and drafts.

| Threat | Protection | Test |
|---|---|---|
| Another website calls the local API | Host and Origin checks, no CORS | `test_other_sites_cannot_reach_the_api` |
| A posting or board address makes the server fetch an internal address | Three fixed hosts, no redirects, size limit | `test_only_known_boards_are_contacted`, `test_board_failures_have_codes` |
| A posting contains script | Stored as text, rendered as text, strict CSP | `test_html_export_escapes` |
| A posting tells the model to lie | Posting is marked as data; the draft is checked by rules afterwards | `test_remaining_violations_are_shown` |
| A key leaks | Read from the environment only, hidden in `repr`, never returned or logged | `test_model_errors_do_not_leak` |
| Contact details reach a model | Name is filled in locally; the prompt has no e-mail or phone | `test_contact_details_never_reach_the_model` |
| A hostile evidence file | Safe YAML loader, no aliases, size limit | `test_hostile_yaml_is_refused` |

Not covered: other users or malware on the same computer, a public deployment (there is no login), encryption of the database, and private details that you write into the text of a fact. Those facts are sent to the model if you use one.

Report a vulnerability as described in [SECURITY.md](../SECURITY.md).
