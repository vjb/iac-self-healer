def named_bucket(stack):
    found = stack.of_type("AWS::S3::Bucket")
    assert found, "no bucket"
    return stack.id(found[0][0]), found[0][1]


def bucket(stack):
    return named_bucket(stack)[1]


def test_versioning_is_on(stack):
    assert bucket(stack).get("VersioningConfiguration", {}).get("Status") == "Enabled"


def test_default_encryption_is_aes256(stack):
    answer = stack.client("s3").get_bucket_encryption(Bucket=named_bucket(stack)[0])
    rule = answer["ServerSideEncryptionConfiguration"]["Rules"][0]
    assert rule["ApplyServerSideEncryptionByDefault"]["SSEAlgorithm"] == "AES256"


def live_rules(stack):
    rules = bucket(stack).get("LifecycleConfiguration", {}).get("Rules", [])
    return [rule for rule in rules if rule["Status"] == "Enabled"]


def test_old_versions_go_after_30_days(stack):
    days = [
        rule.get("NoncurrentVersionExpiration", {}).get("NoncurrentDays")
        or rule.get("NoncurrentVersionExpirationInDays")
        for rule in live_rules(stack)
    ]
    assert "30" in [str(day) for day in days]


def test_current_versions_stay(stack):
    assert live_rules(stack), "no lifecycle rule"
    assert not any("ExpirationInDays" in rule or "ExpirationDate" in rule for rule in live_rules(stack))
