def table(stack):
    found = stack.of_type("AWS::DynamoDB::Table")
    assert found, "no table"
    return found[0]


def deployed(stack):
    return stack.client("dynamodb").describe_table(TableName=stack.id(table(stack)[0]))["Table"]


def keys(schema):
    return {key["KeyType"]: key["AttributeName"] for key in schema}


def test_keys(stack):
    found = deployed(stack)
    assert keys(found["KeySchema"]) == {"HASH": "user_id", "RANGE": "session_id"}
    types = {item["AttributeName"]: item["AttributeType"] for item in found["AttributeDefinitions"]}
    assert types["user_id"] == types["session_id"] == types["device_id"] == "S"


def test_on_demand(stack):
    assert table(stack)[1].get("BillingMode") == "PAY_PER_REQUEST"


def test_items_expire(stack):
    expiry = table(stack)[1].get("TimeToLiveSpecification", {})
    assert expiry.get("AttributeName") == "expires_at"
    assert str(expiry.get("Enabled")).lower() == "true"


def test_index_by_device(stack):
    indexes = deployed(stack).get("GlobalSecondaryIndexes", [])
    matching = [index for index in indexes if keys(index["KeySchema"]).get("HASH") == "device_id"]
    assert matching
    assert matching[0]["Projection"]["ProjectionType"] == "ALL"
