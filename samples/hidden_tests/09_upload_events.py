import json


def as_list(value):
    return value if isinstance(value, list) else [value]


def only(stack, kind):
    found = stack.of_type(kind)
    assert found, f"no {kind}"
    return found[0]


def test_incoming_uploads_reach_the_queue(stack):
    url = stack.id(only(stack, "AWS::SQS::Queue")[0])
    sqs = stack.client("sqs")
    arn = sqs.get_queue_attributes(QueueUrl=url, AttributeNames=["QueueArn"])["Attributes"]["QueueArn"]
    settings = only(stack, "AWS::S3::Bucket")[1].get("NotificationConfiguration", {})
    matching = [item for item in settings.get("QueueConfigurations", []) if item["Queue"] == arn]
    assert matching
    assert all(item["Event"].startswith("s3:ObjectCreated:") for item in matching)
    for item in matching:
        rules = {rule["Name"].lower(): rule["Value"] for rule in item["Filter"]["S3Key"]["Rules"]}
        assert rules == {"prefix": "incoming/"}


def test_only_this_account_may_send(stack):
    document = only(stack, "AWS::SQS::QueuePolicy")[1]["PolicyDocument"]
    allowed = [item for item in as_list(document["Statement"]) if item["Effect"] == "Allow"]
    assert allowed
    for statement in allowed:
        assert as_list(statement["Principal"]["Service"]) == ["s3.amazonaws.com"]
        assert "aws:SourceAccount" in json.dumps(statement.get("Condition", {}))
        assert "123456789012" in json.dumps(statement["Condition"])


def test_policy_comes_before_the_bucket(stack, template):
    policy = only(stack, "AWS::SQS::QueuePolicy")[0]
    bucket = only(stack, "AWS::S3::Bucket")[0]
    assert policy in as_list(template["Resources"][bucket].get("DependsOn", []))
