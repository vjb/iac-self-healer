# The experiment

Written on 2026-12-27, before any real model was called. **It has not been run.** If anything here changes before the
run, the change goes in its own commit first. Nothing here changes after it.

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
- an exact one-sided sign-flip test over the tasks gives p of 0.05 or less.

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

`python -m healer estimate` works it out without calling anything. On 2026-12-27, with the models in `experiment.toml`:

| | Test writer | Builder | Total |
|---|---|---|---|
| Likely | 15 calls, 80,000 tokens | 90 calls, 236,000 tokens | $0.86 |
| Every try used, every answer as long as allowed | 30 calls, 425,000 tokens | 210 calls, 2.0 million tokens | $5.32 |

The likely row is a guess about how often models fail and how long they answer. The run
stops before any call that could pass the limit given with `--max-usd`, and refuses a limit above the $5.90 ceiling in
`experiment.toml`. Failed calls that might have been billed count at their highest price. A run that stops early keeps
its raw record but gives no result. Every request and reply is saved as it arrives, in `runs/`.
