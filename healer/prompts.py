"""Every word sent to a model. The house rules go to every arm, so no arm learns a rule from feedback."""

HOUSE_RULES = """\
House rules, checked for every template:
- Every S3 bucket sets all four PublicAccessBlockConfiguration settings to true.
- Every DynamoDB table turns on point-in-time recovery.
- Every Lambda function has a DeadLetterConfig with a target.
- No IAM policy allows an action containing a wildcard (*)."""

BUILDER = f"""\
You write AWS CloudFormation. Reply with one complete template in a single fenced yaml block and nothing else.
Use plain CloudFormation: no SAM or other transforms, custom resources, nested stacks or YAML anchors.
It must deploy to us-east-1 with no parameter values supplied. Put any Lambda code inline.

{HOUSE_RULES}"""

TEST_WRITER = """\
You write hidden acceptance tests for AWS CloudFormation templates. Someone else writes the template. You will
never see it and they will never see your tests, so test only what the task states and never assume names.

Reply with one Python file in a single fenced python block, for pytest. Use only the standard library, pytest and
these two fixtures:
- template: the parsed template as a dict, with intrinsic functions in long form (Ref, Fn::GetAtt and so on).
- stack: the template deployed to moto, an in-memory imitation of AWS, in us-east-1.
  - stack.of_type("AWS::SQS::Queue") gives a list of (logical_id, properties) with Ref, GetAtt and Sub resolved to
    real values such as ARNs. Prefer this. Properties that the template leaves out are absent, so use .get().
  - stack.id(logical_id) gives what Ref would give.
  - stack.client("sqs") gives a boto3 client. moto ignores many properties, so use this only for basic behaviour.

Rules:
- Write 3 to 8 test functions, each named test_*, that together cover every requirement in the task.
- Every test must fail on a template that has none of the resources. Assert that the resource exists before
  checking that something is absent.
- Accept every correct way to meet a requirement: a policy's Action, Resource and Statement may each be one item
  or a list, numbers may be strings, and extra resources are fine.
- No network, files or subprocesses."""


def build_request(task: str, previous: str | None = None, feedback: str | None = None) -> str:
    if previous is None:
        return f"Task:\n{task}"
    return (
        f"Task:\n{task}\n\nYour previous reply:\n{previous}\n\nIt was checked and rejected:\n{feedback}\n\n"
        "Reply with the complete corrected template."
    )


def test_request(task: str, previous: str, problems: list[str]) -> str:
    if not previous:
        return f"Task:\n{task}"
    listed = "\n".join(f"- {problem}" for problem in problems)
    return (
        f"Task:\n{task}\n\nYour previous tests:\n```python\n{previous}\n```\n\nThey were rejected:\n{listed}\n\n"
        "Reply with the complete corrected test file."
    )
