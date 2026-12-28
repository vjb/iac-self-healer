import sys

import pytest

from healer.tools import ToolError, Tools

QUEUE = {"Resources": {"Q": {"Type": "AWS::SQS::Queue"}}}


def stub(code):
    return Tools(lint_command=(sys.executable, "-I", "-c", code))


def test_a_missing_linter_stops_everything():
    with pytest.raises(ToolError, match="not installed"):
        Tools(lint_command=("no-such-linter",)).lint(QUEUE)


def test_a_missing_guard_stops_everything():
    with pytest.raises(ToolError, match="cfn-guard is not installed"):
        Tools(guard_command="no-such-guard").check_installed()


@pytest.mark.parametrize(
    "code", ["raise SystemExit(1)", "print('oops')", "raise SystemExit(2)", "print('[]'); raise SystemExit(2)"]
)
def test_a_broken_linter_is_an_error_not_a_clean_bill(code):
    with pytest.raises(ToolError):
        stub(code).lint(QUEUE)


def test_a_broken_rules_file_is_an_error(tools, tmp_path):
    rules = tmp_path / "bad.guard"
    rules.write_text("rule {")
    with pytest.raises(ToolError, match="cfn-guard failed"):
        Tools(guard_command=tools.guard_command, rules=rules).guard(QUEUE)


def test_real_linter(tools):
    assert tools.lint(QUEUE) == []
    wrong = {"Resources": {"Q": {"Type": "AWS::SQS::Queue", "Properties": {"VisibleTimeout": 5}}}}
    findings = tools.lint(wrong)
    assert findings and "VisibleTimeout" in findings[0]


def role(statement):
    policies = [{"PolicyName": "p", "PolicyDocument": {"Statement": statement}}]
    return {"Resources": {"R": {"Type": "AWS::IAM::Role", "Properties": {"Policies": policies}}}}


@pytest.mark.parametrize(
    ("template", "broken"),
    [
        ({"Resources": {"B": {"Type": "AWS::S3::Bucket"}}}, "S3_BLOCK_PUBLIC_ACCESS"),
        ({"Resources": {"T": {"Type": "AWS::DynamoDB::Table"}}}, "DYNAMODB_POINT_IN_TIME_RECOVERY"),
        ({"Resources": {"F": {"Type": "AWS::Lambda::Function"}}}, "LAMBDA_DEAD_LETTER_TARGET"),
        (role([{"Effect": "Allow", "Action": ["s3:GetObject", "s3:*"]}]), "IAM_NO_WILDCARD_ACTION_IN_ROLE"),
        (role({"Effect": "Allow", "Action": "*"}), "IAM_NO_WILDCARD_ACTION_IN_ROLE"),
        (role([{"Effect": "Allow", "Action": "s3:GetObject"}]), None),
        (role([{"Effect": "Deny", "Action": "*"}]), None),
        (QUEUE, None),
    ],
)
def test_real_house_rules(tools, template, broken):
    findings = tools.guard(template)
    assert (broken in findings[0]) if broken else findings == []
