def rules(stack):
    """Every ingress rule of the stack's groups, read back from the fake EC2."""
    ids = [stack.id(name) for name, _ in stack.of_type("AWS::EC2::SecurityGroup")]
    assert len(ids) >= 2, "two groups are needed"
    groups = stack.client("ec2").describe_security_groups(GroupIds=ids)["SecurityGroups"]
    return [
        {
            "group": group["GroupId"],
            "ports": (rule["IpProtocol"], rule.get("FromPort"), rule.get("ToPort")),
            "addresses": [r["CidrIp"] for r in rule["IpRanges"]] + [r["CidrIpv6"] for r in rule["Ipv6Ranges"]],
            "groups": [pair["GroupId"] for pair in rule["UserIdGroupPairs"]],
        }
        for group in groups
        for rule in group["IpPermissions"]
    ]


def balancer(stack):
    open_groups = {rule["group"] for rule in rules(stack) if "0.0.0.0/0" in rule["addresses"]}
    assert len(open_groups) == 1, "exactly one group should be open to the internet"
    return open_groups.pop()


def test_balancer_accepts_only_https(stack):
    group = balancer(stack)
    mine = [rule for rule in rules(stack) if rule["group"] == group]
    assert [rule["ports"] for rule in mine] == [("tcp", 443, 443)]
    assert mine[0]["addresses"] == ["0.0.0.0/0"]


def test_application_accepts_only_the_balancer(stack):
    group = balancer(stack)
    others = [rule for rule in rules(stack) if rule["group"] != group]
    assert [rule["ports"] for rule in others] == [("tcp", 8080, 8080)]
    assert others[0]["groups"] == [group]
    assert others[0]["addresses"] == []


def test_groups_are_in_the_vpc(stack):
    vpcs = stack.of_type("AWS::EC2::VPC")
    assert vpcs and vpcs[0][1]["CidrBlock"] == "10.30.0.0/16"
    assert all(found["VpcId"] == stack.id(vpcs[0][0]) for _, found in stack.of_type("AWS::EC2::SecurityGroup"))
