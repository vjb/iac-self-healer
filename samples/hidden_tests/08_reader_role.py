def as_list(value):
    return value if isinstance(value, list) else [value]


def role(stack):
    found = stack.of_type("AWS::IAM::Role")
    assert found, "no role"
    return found[0][1]


def bucket_arn(stack):
    found = stack.of_type("AWS::S3::Bucket")
    assert found, "no bucket"
    return "arn:aws:s3:::" + stack.id(found[0][0])


def grants(stack):
    """Every (action, resource) pair the stack's policies allow."""
    documents = [policy["PolicyDocument"] for policy in role(stack).get("Policies", [])]
    for kind in ("AWS::IAM::Policy", "AWS::IAM::ManagedPolicy"):
        documents += [found["PolicyDocument"] for _, found in stack.of_type(kind)]
    return {
        (action, resource)
        for document in documents
        for statement in as_list(document["Statement"])
        if statement["Effect"] == "Allow"
        for action in as_list(statement["Action"])
        for resource in as_list(statement["Resource"])
    }


def test_only_lambda_may_assume_it(stack):
    statements = as_list(role(stack)["AssumeRolePolicyDocument"]["Statement"])
    services = [service for item in statements for service in as_list(item["Principal"]["Service"])]
    assert services == ["lambda.amazonaws.com"]


def test_can_list_and_read(stack):
    arn = bucket_arn(stack)
    allowed = grants(stack)
    assert ("s3:ListBucket", arn) in allowed
    assert ("s3:GetObject", arn + "/*") in allowed


def test_can_do_nothing_else(stack):
    arn = bucket_arn(stack)
    allowed = grants(stack)
    assert allowed
    assert {action for action, _ in allowed} == {"s3:ListBucket", "s3:GetObject"}
    assert all(resource in (arn, arn + "/*") for _, resource in allowed)
    assert not role(stack).get("ManagedPolicyArns")
