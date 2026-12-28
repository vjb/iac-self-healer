def as_list(value):
    return value if isinstance(value, list) else [value]


def only(stack, kind):
    found = stack.of_type(kind)
    assert found, f"no {kind}"
    return found[0]


def function_arn(stack):
    only(stack, "AWS::Lambda::Function")
    return stack.client("lambda").list_functions()["Functions"][0]["FunctionArn"]


def test_runs_every_night_at_two(stack):
    name = stack.id(only(stack, "AWS::Events::Rule")[0])
    events = stack.client("events")
    rule = events.describe_rule(Name=name)
    assert rule["ScheduleExpression"] in ("cron(0 2 * * ? *)", "cron(0 2 ? * * *)")
    assert rule.get("State", "ENABLED") == "ENABLED"
    assert function_arn(stack) in [t["Arn"] for t in events.list_targets_by_rule(Rule=name)["Targets"]]


def test_permission_is_limited_to_the_rule(stack):
    permission = only(stack, "AWS::Lambda::Permission")[1]
    name = stack.id(only(stack, "AWS::Events::Rule")[0])
    assert permission["Principal"] == "events.amazonaws.com"
    assert permission.get("SourceArn") == stack.client("events").describe_rule(Name=name)["Arn"]


def test_function_settings(stack):
    function = only(stack, "AWS::Lambda::Function")[1]
    assert function["Runtime"] == "python3.13"
    assert int(function.get("Timeout", 3)) == 120


def test_failures_go_to_the_queue_only(stack):
    target = only(stack, "AWS::Lambda::Function")[1]["DeadLetterConfig"]["TargetArn"]
    assert ":sqs:" in target
    sends = [
        statement
        for _, role in stack.of_type("AWS::IAM::Role")
        for policy in role.get("Policies", [])
        for statement in as_list(policy["PolicyDocument"]["Statement"])
        if statement["Effect"] == "Allow" and "sqs:SendMessage" in as_list(statement["Action"])
    ]
    assert sends
    assert all(as_list(statement["Resource"]) == [target] for statement in sends)
