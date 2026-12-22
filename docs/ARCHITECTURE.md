# Architecture

English · [简体中文](ARCHITECTURE.zh-CN.md)

```
web (React)      cli
      \          /
      api       /
        \      /
        service ──── store (SQLite) · sources (job boards) · llm (optional) · export
           |
          core      no I/O, no clock, no network
```

`core` holds all judgement. It may import only a fixed list of standard modules and pydantic; `tests/test_core.py` reads the source and fails if that changes. Everything around it can be replaced.

## How a sentence gets its verdict

1. `text.sentences` splits the draft and keeps offsets, so the interface can mark the original text.
2. Layout, greetings and honest gaps ("I have not used Kubernetes") are not claims.
3. A sentence is split into clauses. A clause about the employer is checked against the posting; the rest against the evidence.
4. Atoms are extracted: quantities with their unit, skills, names, roles.
5. Every atom must exist in the evidence. A missing one **blocks**.
6. The atoms must come from one item. A mix, an added bound ("more than"), an absolute or a weak overlap asks for **review**.
7. The result carries fact references and reason codes. Text is produced from `locales/*.json`, which the command line and the web app share.

The posting is never evidence: a skill that exists only there is blocked with its own reason.

## The model is a writer, not a judge

`llm.Writer` sends facts and the posting, receives a draft, and runs it through `check_text`. Violations go back at most three times. The best draft is stored together with whatever is still wrong.

## State

Profiles and drafts are append-only versions. A write names the version it is based on; a stale write gets HTTP 409 and nothing is lost.
