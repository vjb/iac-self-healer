import json


def queues(stack):
    """(orders, failures), told apart by which one has a redrive policy. Read back from the fake SQS."""
    sqs = stack.client("sqs")
    found = []
    for name, _ in stack.of_type("AWS::SQS::Queue"):
        found.append(sqs.get_queue_attributes(QueueUrl=stack.id(name), AttributeNames=["All"])["Attributes"])
    orders = [queue for queue in found if "RedrivePolicy" in queue]
    assert orders, "no queue has a redrive policy"
    target = json.loads(orders[0]["RedrivePolicy"])["deadLetterTargetArn"]
    failures = [queue for queue in found if queue["QueueArn"] == target]
    assert failures, "the redrive target is not a queue in this stack"
    return orders[0], failures[0]


def test_five_receives_then_moved(stack):
    orders, _ = queues(stack)
    assert int(json.loads(orders["RedrivePolicy"])["maxReceiveCount"]) == 5


def test_message_hidden_for_60_seconds(stack):
    assert queues(stack)[0]["VisibilityTimeout"] == "60"


def test_failures_kept_14_days(stack):
    assert queues(stack)[1]["MessageRetentionPeriod"] == str(14 * 24 * 3600)


def test_both_encrypted(stack):
    properties = [found for _, found in stack.of_type("AWS::SQS::Queue")]
    assert len(properties) >= 2
    # SQS turns its own encryption on unless told otherwise.
    assert all(str(found.get("SqsManagedSseEnabled", True)).lower() == "true" for found in properties)
