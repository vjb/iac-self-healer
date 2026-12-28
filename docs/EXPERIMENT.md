# The experiment

Written on 2026-12-27, before any real model was called. **It has not been run.** Anyone who runs it should commit any
change to this plan first, and change nothing here afterwards.

## Question

When an AI-written template is wrong, does sending the tools' errors back help more than simply asking again?

## Method

Ten tasks, in `tasks/`. For each one:

1. A test-writing model gets the task text and writes hidden tests. The tests must fail on an empty template, pass on a
   known correct one, and catch each of three or four deliberate faults. After three failed tries the task is dropped.
   All suites are fixed before the builder is asked anything.
2. A different model, the builder, answers the task. That first answer is the **one shot** result.
3. If it is wrong, two arms carry on from it separately, with up to three more tries each:
   - **Plain retry** sends the original request again and says nothing about the failure.
   - **Full loop** sends the request, the last answer and the safe feedback.

Both arms stop at the first fully correct answer. This is repeated three times for each task, so 30 first answers.

An answer is **solved** when it parses, has no cfn-lint errors, breaks no house rule, deploys to moto and passes every
hidden test. Anything less is not solved. All arms are told the task and the house rules in the same words.

The models, limits and prices are in `experiment.toml`.

## Measure and pass mark

The measure is the share of answers solved, averaged over tasks. The loop **passes** if both are true:

- it solves at least 15 percentage points more than plain retry;
- an exact one-sided sign-flip test over the tasks gives p of 0.05 or less. This asks how often a lead at least this big
  would appear by luck if the two arms were equally good; 0.05 means one time in twenty.

If either is false, the result is **not shown**. The result is **inconclusive**, whatever the numbers, if:

- fewer than 8 tasks end up with valid hidden tests;
- the first try alone solves under 10% or over 90%;
- moto itself, not the template, was the reason for failure in more than 5% of answers.

The one-shot rate is reported too, but beating it proves little: more tries nearly always beat one. `healer/verdict.py`
holds these rules as code.

## What it can't tell us

- Ten tasks only show a large difference. The loop must win on at least five of them to reach p of 0.05.
- Both retry arms stop when the hidden tests pass. Real users have no such signal, so the solve rates are kinder than
  real life, equally for both arms.
- moto imitates AWS and skips some features. Nothing is deployed to AWS.
- The tasks were written for this project and may not be typical.

## Cost

`python -m healer estimate` works it out without calling anything. On 2026-12-28, with the models in `experiment.toml`:

| | Test writer | Builder | Total |
|---|---|---|---|
| Likely | 15 calls, 80,000 tokens | 90 calls, 236,000 tokens | $0.86 |
| Every try used, every answer as long as allowed | 30 calls, 780,000 tokens | 210 calls, 3.2 million tokens | $6.15 |

The likely row is a guess about how often models fail and how long they answer. The second row counts a token for every
byte we write, which is more than real texts use, and leaves out failed calls. It is above the $5.90 ceiling, so a run
where nearly everything goes wrong would stop early and give no result.

**The spending limit is careful, but it is not a guarantee.** It is worked out from listed prices. Before each call the
run adds the most that call should cost, and stops if the total could pass the limit given with `--max-usd`. Failed
calls that might have been billed, and replies with missing or odd usage figures, count at their highest price. If a
reply still costs more than expected and passes the limit, it is kept and the run stops there. The hard stop is a credit
limit set on the OpenRouter key itself, so set one before a run.

`run` refuses a limit above $5.90. That ceiling is `ceiling_usd` in `experiment.toml`, and changing it is a deliberate
edit.

## Record

A run saves its raw record in `runs/` as it goes. Each request is written before it is sent, then its reply or its error
under the same id, and each retry gets its own lines. A reply's line says why it ended, so one that was cut off shows as
cut off, and the summary counts those. They are scored like any other answer. Each draft of the hidden tests is saved as
it arrives. Keys and request headers are never saved. A run that stops early keeps its record but gives no result.
