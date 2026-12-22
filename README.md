<h1 align="center">ClaimCV</h1>
<p align="center"><b>Job applications where every claim has a receipt.</b></p>
<p align="center">English · <a href="https://github.com/Bayson-create/claimcv/blob/main/README.zh-CN.md">简体中文</a></p>

![A cover letter in ClaimCV. The sentence with a wrong number is marked, and a line joins it to the fact that contradicts it.](https://raw.githubusercontent.com/Bayson-create/claimcv/main/docs/screenshot-en.png)

AI writes a good cover letter in seconds, and in the third paragraph it says you cut costs by 45%. It was 38%.
ClaimCV checks every sentence of a letter or CV against a file of facts that you wrote, and shows the fact behind each one.

```
$ claimcv check letter.md --evidence profile.yaml

ok At Tidewatch Systems, I rebuilt the alert pipeline on Kafka and cut median alert latency from 9 minutes to 40 seconds.  [tidewatch.1]
x  I also reduced PostgreSQL storage cost by 45% by partitioning 2.1 billion sensor rows.  [tidewatch.2]
     - 45% is not in your evidence
?  At Fennmark Energy, I led the move from manual releases to CI/CD, which took release time from 3 days to 40 seconds.  [fennmark.2]
     - Parts of this come from different places
```

## Try it

```
pipx install claimcv
claimcv serve --demo
```

This opens a fictional applicant with three job postings. You need Python 3.10 or later. You do not need an account, an API key or a model.

## What it does

- **Checks claims with rules, not with another model.** Numbers, units, skills, employers, roles, years of experience, reversed directions ("from 40 seconds to 9 minutes") and results stitched together from two jobs.
- **Compares a posting with your evidence** and tells you when a job is not worth the evening.
- **Writes a first draft offline** from your own facts, in English or Chinese. Connect a model if you want better prose; its draft goes through the same check and is sent back until the claims hold or three rounds are used.
- **Reads public job boards** on Greenhouse, Lever and Ashby, and keeps the postings that fit.
- **Exports** to Word, HTML and Markdown. A draft with blocked claims needs an explicit override, and the override is recorded.

It never sends an application for you.

## Your evidence

```yaml
name: Mira Halvorsen
items:
  - id: tidewatch
    kind: work
    title: { en: Senior Backend Engineer, zh: 高级后端工程师 }
    org: { en: Tidewatch Systems, zh: 潮望系统 }
    start: 2023-02
    end: present
    skills: [Python, PostgreSQL, Kafka]
    facts:
      - en: Reduced PostgreSQL storage cost by 38% by partitioning 2.1 billion sensor rows.
        zh: 对 21 亿行传感器数据做分区，把 PostgreSQL 存储成本降低 38%。
```

One language is enough. Have a [JSON Resume](https://jsonresume.org)? `claimcv import-resume resume.json profile.yaml`

## How accurate is it?

| Set | Unsupported sentences caught | Supported sentences flagged |
|---|---|---|
| **Blind** (written by a separate AI model session, measured once, never tuned on) | **39 of 50 (78%)** | **12 of 50 (24%)** |
| Nurse and analyst (separate AI sessions, later used for tuning) | 69 of 70 | 2 of 70 |
| Development and held-out (by the author) | 56 of 60 | 0 of 40 |

Trust the first row. "Caught" means blocked or marked for review; 4 of the 12 false alarms were blocked, the others only marked for review. The first version did well on the author's own sentences (25 of 30, no false alarms) and badly on a stranger's (18 of 30, and 15 false alarms on 30 true sentences). That is why the blind set exists. All sentences are fictional and were written with AI assistance, so expect different numbers on your own letter.

What it still misses are mostly changes of meaning without a wrong number or name. **Verified means "nothing contradicts your evidence", not "true".** Run it yourself: `python evals/run.py`.

If ClaimCV gets a sentence wrong, [report it](https://github.com/Bayson-create/claimcv/issues/new?template=wrong_verdict.yml). Every report becomes a test.

## Use a model (optional)

Any OpenAI-compatible service works, including a local one:

```
CLAIMCV_LLM_BASE_URL=http://localhost:11434/v1
CLAIMCV_LLM_MODEL=qwen3
CLAIMCV_LLM_API_KEY=            # only for hosted services
```

Your name, e-mail address and phone number are not sent. Your facts and the posting are.

## Use it in a script

`claimcv check` returns 1 when a claim is blocked, 2 when it cannot run, and `--format json` prints offsets, verdicts and reasons.

## What it does not do yet

- It cannot read a PDF or Word CV. Type your facts once, or import JSON Resume.
- The job list has no search or filter. The best matches come first.
- It guesses title, employer and place of a pasted posting, so look at them before you save.

## Privacy and security

Data stays in one SQLite file in `~/.claimcv`. There is no telemetry. The server listens on localhost, refuses requests from other sites, and contacts only three fixed job-board hosts and the model you configure. There is no login, so do not put it on a public address. See the [threat model](https://github.com/Bayson-create/claimcv/blob/main/docs/THREAT_MODEL.md).

## Contribute

[Architecture](https://github.com/Bayson-create/claimcv/blob/main/docs/ARCHITECTURE.md) · [Decisions](https://github.com/Bayson-create/claimcv/blob/main/docs/DECISIONS.md) · [Contributing](https://github.com/Bayson-create/claimcv/blob/main/CONTRIBUTING.md) · [MIT licence](https://github.com/Bayson-create/claimcv/blob/main/LICENSE)
