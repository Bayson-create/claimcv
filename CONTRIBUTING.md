# Contributing · 参与贡献

```
python -m venv .venv && . .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
cd web && npm ci && npm run build && cd ..
claimcv serve --demo
```

Before a pull request: `ruff check . && ruff format . && mypy && pytest && python evals/run.py`. For the interface: `cd web && npm run e2e`.

- **A wrong verdict is the most useful report.** Add the sentence to `evals/dev.json` first, then change the rule. Never tune on `evals/heldout.json`.
- `core` does no I/O.
- Text for people goes into both `en.json` and `zh.json`. A missing key fails the build.
- Use fictional people. Do not commit a real CV.

中文提问和提交都可以。判断有误的句子最有价值：先加进 `evals/dev.json`，再改规则；不要用 `evals/heldout.json` 调整规则。请使用虚构人物，不要提交真实简历。

By taking part you agree to the [code of conduct](CODE_OF_CONDUCT.md).
