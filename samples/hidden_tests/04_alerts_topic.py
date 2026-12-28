import json


def as_list(value):
    return value if isinstance(value, list) else [value]


def only(stack, kind):
    found = stack.of_type(kind)
    assert found, f"no {kind}"
    return found[0]


def queue_arn(stack):
    url = stack.id(only(stack, "AWS::SQS::Queue")[0])
    answer = stack.client("sqs").get_queue_attributes(QueueUrl=url, AttributeNames=["QueueArn"])
    return answer["Attributes"]["QueueArn"]


def test_queue_is_subscribed_raw(stack):
    topic = stack.id(only(stack, "AWS::SNS::Topic")[0])
    subscription = only(stack, "AWS::SNS::Subscription")[1]
    assert subscription["TopicArn"] == topic
    assert subscription["Protocol"] == "sqs"
    assert subscription["Endpoint"] == queue_arn(stack)
    assert str(subscription.get("RawMessageDelivery")).lower() == "true"


def test_only_this_topic_may_send(stack):
    topic = stack.id(only(stack, "AWS::SNS::Topic")[0])
    document = only(stack, "AWS::SQS::QueuePolicy")[1]["PolicyDocument"]
    allowed = [item for item in as_list(document["Statement"]) if item["Effect"] == "Allow"]
    assert allowed
    for statement in allowed:
        assert statement["Principal"] == {"Service": "sns.amazonaws.com"} or statement["Principal"] == {
            "Service": ["sns.amazonaws.com"]
        }
        assert "sqs:SendMessage" in as_list(statement["Action"])
        assert topic in json.dumps(statement.get("Condition", {}))
