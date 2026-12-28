import pytest

from healer.template import TemplateError, from_reply, parse

QUEUE = "Resources:\n  Q:\n    Type: AWS::SQS::Queue\n"


def test_takes_the_longest_block_and_expands_short_tags():
    reply = (
        f"First:\n```bash\naws x\n```\nThen:\n```yaml\n{QUEUE}Outputs:\n  A:\n    Value: !GetAtt Q.Arn\n```\nDone."
    )
    assert from_reply(reply)["Outputs"]["A"]["Value"] == {"Fn::GetAtt": ["Q", "Arn"]}


def test_policy_version_stays_text():
    assert parse(QUEUE + "Metadata:\n  Version: 2012-10-17\n")["Metadata"]["Version"] == "2012-10-17"


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("I would start with a queue.", "no CloudFormation template"),
        ("Resources: {}", "empty"),
        ("Resources: [", "Not valid YAML"),
        (QUEUE + "  Q:\n    Type: AWS::SNS::Topic\n", "twice"),
        ("Resources:\n  A: &a {Type: AWS::SQS::Queue}\n  B: *a\n", "aliases"),
        ("Resources:\n  A: {Type: Custom::Thing}\n", "not allowed"),
        ("Transform: AWS::Serverless-2016-10-31\n" + QUEUE, "SAM"),
        (QUEUE + "Metadata: !!python/object/apply:os.system ['echo hi']\n", "Not valid YAML"),
    ],
)
def test_refuses(text, message):
    with pytest.raises(TemplateError, match=message):
        parse(text)
