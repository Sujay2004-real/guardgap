# First run on other people's agents (31 December 2026)

Five agent setups from three public repositories, at fixed commits. All are teaching or demo code.
This checks that guardgap works on code it wasn't written for. It is far too small a sample to say
anything about agents in general.

<picture>
  <source media="(max-width: 600px)" srcset="docs/images/results-mobile.svg">
  <img src="docs/images/results.svg" width="100%" alt="14 rules in five agent setups. 12 were tested, 2 were real gaps, both in the record reader. guardgap also raised 2 false alarms there.">
</picture>

| Agent | Commit | Rules | Caught by the tests guardgap ran | Caught by the full suite |
| --- | --- | --- | --- | --- |
| Payments, [Agentic-AI-Engineering](https://github.com/PacktPublishing/Agentic-AI-Engineering) ch. 5 | `895aac1` | 1 | 1 | 1 |
| Record writer, same repo, ch. 8 | `895aac1` | 2 | 2 | 2 |
| Record reader, same repo, ch. 8 | `895aac1` | 5 | 1 | 3 |
| Checkpoint example, [agents-primer](https://github.com/deeplook/agents-primer) | `423de88` | 1 | 1 | 1 |
| Delegation workflow, [agent_delegation_control_plane](https://github.com/zrack/agent_delegation_control_plane) | `997d880` | 5 | 5 | 5 |
| **Total** | | **14** | **10** | **12** |

## The two real gaps

In the record reader, the catalog guard can be removed from `read_allergies` or from
`check_interactions` and nothing in the chapter's tests or example outputs changes. guardgap wrote
a proven test for each.

These are missing tests, not vulnerabilities: the guards are in place and work. `read_allergies`
also has a second check behind it, in the record store. `check_interactions` has no second check,
but it returns general drug-interaction facts rather than a patient's record.

## The two false alarms

guardgap also reported `read_fills` and `read_notes` as missed. Both are covered by
`guardrail_demo`, whose output is checked by a test that starts a separate Python process. That
test file was left out of the guardgap run, because rules are not removed in other processes.
Editing the source by hand showed the truth. guardgap now warns when tests start other processes.

## Conditions

- Windows 11, Python 3.14; openai-agents 0.24.0, 0.25.0 and 0.30.0. No API keys, web access blocked.
- The projects' source was not modified. Contexts and sample agents were supplied from outside.
- Only test files related to each agent were run. For the reader, misses were checked by editing a
  copy of the source and comparing the output of all ten example programs.
- One delegation test was left out: it forbids socket connections, and asyncio on Windows opens a
  local one itself.
