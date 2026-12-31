# guardgap

<picture>
  <source media="(max-width: 600px)" srcset="docs/images/hero-mobile.svg">
  <img src="docs/images/hero.svg" width="100%" alt="Ten rules drawn as chess pawns, each lifted off the board in turn. The demo&#39;s own tests notice 1 of 10. guardgap writes the other nine tests.">
</picture>

[![tests](https://github.com/Sujay2004-real/guardgap/actions/workflows/tests.yml/badge.svg?branch=main)](https://github.com/Sujay2004-real/guardgap/actions/workflows/tests.yml)

**Find the permission tests your AI agent is missing, then write and prove them.**

Your agent has rules: refunds over 500 are blocked, deleting an account needs approval, the
support agent can't touch billing. If someone deleted one of those rules tomorrow, would a test fail?

guardgap removes each rule in turn and runs your existing tests. When they don't notice, it writes
a test that does. Works with the [OpenAI Agents SDK](https://github.com/openai/openai-agents-python).
No API key is needed for the tests it writes.

## Demo

```bash
git clone https://github.com/Sujay2004-real/guardgap
cd guardgap
pip install -e .
cd examples/support
guardgap fix support_agent:support tests/test_support.py --tools-are-fake --contexts support_agent:CONTEXTS
```

The demo agent has 10 rules, and a small test suite that passes. That suite notices 1 of the 10
being removed. guardgap writes the other 9 tests, for example:

```python
def test_approval_give_credit():
    "give_credit sometimes needs human approval"
    forbidden = attempt(TARGET, 'Billing', 'give_credit', {'user': 'example', 'amount': 50}, context=CONTEXTS['customer'])
    assert forbidden.asked_approval
    allowed = attempt(TARGET, 'Billing', 'give_credit', {'user': 'example', 'amount': 49}, context=CONTEXTS['customer'])
    assert allowed.ran
    assert not allowed.asked_approval
```

It found the 49/50 limit by itself. This is a demo built to have gaps, not evidence about real projects.

## On real agents

<picture>
  <source media="(max-width: 600px)" srcset="docs/images/results-mobile.svg">
  <img src="docs/images/results.svg" width="100%" alt="14 rules in five agent setups. 12 were tested, 2 were real gaps, both in the record reader. guardgap also raised 2 false alarms there.">
</picture>

On five agent setups from three public repositories, it found two real gaps among 14 rules, and
raised two false alarms. See [RESULTS.md](RESULTS.md).

## How it works

<picture>
  <source media="(max-width: 600px)" srcset="docs/images/steps-mobile.svg">
  <img src="docs/images/steps.svg" width="100%" alt="1: remove a rule. 2: run your tests; if they all pass, that is a gap. 3: find the edge, where 49 runs and 50 asks for approval. 4: prove the test passes with the rule in place and fails with it removed.">
</picture>

1. **List the rules** the agent enforces, following handoffs.
2. **Remove one rule** in memory and run your tests. Your files are not changed.
3. **Search for a call** that this rule alone stops, plus a nearby call it allows. Candidate values
   come from the tool's schema and from constants in the check's own code.
4. **Prove each test:** it must pass on the current agent and fail with its rule removed. Tests that
   don't are thrown away and reported.

A scripted model requests the call, so no LLM is involved. While searching, and in the tests it
writes, tool bodies are replaced by recorders, so nothing real runs.

| Rule | What "removed" means |
| --- | --- |
| `approval` | `needs_approval` is switched off |
| `guard` | one tool input guardrail is deleted |
| `enabled` | the tool's `is_enabled` check always says yes |
| `grant` | an agent is given a tool that only another agent should have (skip with `--no-grants`) |

| Result | Meaning |
| --- | --- |
| `CAUGHT` | a test's assertion failed |
| `ONLY CRASHED` | a test broke by accident, but nothing checked the rule; counted as a gap |
| `MISSED` | every test still passed |
| `NOT EXERCISED` | every test passed, and none ran an agent with that tool |

## Commands

```bash
guardgap rules module:agent                              # list rules, and tools that have none
guardgap audit module:agent tests/ --tools-are-fake      # find gaps
guardgap fix   module:agent tests/ --tools-are-fake      # find gaps and write tests
```

Useful options:

- `--contexts module:NAMES`: a dict of run contexts to try, such as a customer and an admin.
- `--sample module:function`: for an agent factory that needs arguments. Give the factory as the
  target, and a no-argument function that builds an agent by calling it.

`audit` and `fix` exit with 1 while gaps remain, so they can gate CI. Add `--json` for scripts.

> **Safety:** `audit` and `fix` run *your* tests with safety rules removed. If those tests can reach
> real systems, a forbidden action could really happen. That is why `--tools-are-fake` is required.

## Limits

- Only rules the SDK enforces are checked. A limit written inside a tool's body, or only in the
  prompt, is not seen. `guardgap rules` lists tools with no enforced rule.
- It proves a rule is *tested*, not that the rule is *right*, or that a model can't get around it.
- A test can count as `CAUGHT` without checking the exact threshold.
- `grant` rules are assumed from who has which tool today. Review them; some may be fine to allow.
- Rules that need unusual inputs may end up `UNSOLVED`. So do redundant rules, because no call
  depends on them alone.
- Your checks themselves do run, so a check that calls a network service will call it.
- Suite runs share one process for speed. Leftover state that breaks the unmodified suite is
  detected; use `--isolate` for a fresh process each time.
- Tests that start another Python process still see every rule there, so a `MISSED` rule may
  really be tested. guardgap warns when this happens.
- Needs Python 3.10+ and openai-agents 0.19+. Every push is tested on Linux, Windows and macOS.
- MCP tools and agents used as tools are not covered.

## Related work

[Mutation Testing for Multi-Agent Workflows](https://arxiv.org/abs/2611.09895) measured how often
suites miss removed restrictions. [sabot](https://github.com/theskipper007/sabot) and
[eval-mutation-tester](https://github.com/douglasbonafe/eval-mutation-tester) find weak evals.
guardgap focuses on permission rules, and on writing the missing test.

## Development

```bash
pip install -e .
pytest
```

## License

[MIT](LICENSE)
