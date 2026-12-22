# Decisions

**Rules decide, a model does not.** A model that checks a model shares its blind spots, costs money and gives a different answer tomorrow. Rules are testable and explain themselves. The price: changes of meaning can slip through. The accuracy table shows how many.

**Three outcomes instead of two.** Blocking everything uncertain teaches people to ignore the tool. Only a missing or contradicted fact blocks; doubt asks a person.

**Evidence is a text file.** YAML can be read, diffed and kept without ClaimCV.

**Exact references instead of embeddings.** Facts are few (tens, not thousands), so a direct comparison is enough and shows precisely which fact was used.

**Fixed job-board hosts.** Fetching any pasted address would let a web page aim the server at the local network. Three public APIs cover many companies; everything else can be pasted.

**No automatic applications.** Mass submissions hurt applicants and recruiters, and no rule can take responsibility for sending.

**SQLite and one process.** The product serves one person. A queue, a cache and a second database would add failure modes and no value.

**Existing projects.** [Resume-Matcher](https://github.com/srbhr/Resume-Matcher), [career-ops](https://github.com/career-ops-hq/career-ops) and [job-ops](https://github.com/DaKheera47/job-ops) help to tailor, track and apply. ClaimCV covers a different step: proving what the text says. Its check reads plain Markdown, so it can be used after any of them.
