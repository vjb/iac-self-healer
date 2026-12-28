def alarm(stack):
    found = stack.of_type("AWS::CloudWatch::Alarm")
    assert found, "no alarm"
    return found[0][1]


def test_watches_the_oldest_message(stack):
    found = alarm(stack)
    assert (found["Namespace"], found["MetricName"]) == ("AWS/SQS", "ApproximateAgeOfOldestMessage")
    assert found["Statistic"] == "Maximum"
    url = stack.id(stack.of_type("AWS::SQS::Queue")[0][0])
    assert found["Dimensions"] == [{"Name": "QueueName", "Value": url.rsplit("/", 1)[-1]}]


def test_threshold(stack):
    found = alarm(stack)
    assert int(found["Period"]) == 300
    assert int(found["EvaluationPeriods"]) == 3
    assert int(found.get("DatapointsToAlarm", 3)) == 3
    assert float(found["Threshold"]) == 600
    assert found["ComparisonOperator"] == "GreaterThanThreshold"


def test_tells_the_topic_both_ways(stack):
    found = alarm(stack)
    topics = [stack.id(name) for name, _ in stack.of_type("AWS::SNS::Topic")]
    assert topics
    assert found.get("AlarmActions") == topics[:1]
    assert found.get("OKActions") == topics[:1]


def test_no_data_is_healthy(stack):
    assert alarm(stack).get("TreatMissingData") == "notBreaching"
