def is_true(value):
    return str(value).lower() == "true"


def network(stack):
    """(public, private) subnets. A subnet is public if its route table leads to an internet gateway."""
    gateways = [stack.id(name) for name, _ in stack.of_type("AWS::EC2::InternetGateway")]
    open_tables = [
        route["RouteTableId"]
        for _, route in stack.of_type("AWS::EC2::Route")
        if route.get("DestinationCidrBlock") == "0.0.0.0/0" and route.get("GatewayId") in gateways
    ]
    links = [found for _, found in stack.of_type("AWS::EC2::SubnetRouteTableAssociation")]
    public = [link["SubnetId"] for link in links if link["RouteTableId"] in open_tables]
    subnets = [(stack.id(name), found) for name, found in stack.of_type("AWS::EC2::Subnet")]
    assert subnets, "no subnets"
    return (
        [found for subnet, found in subnets if subnet in public],
        [found for subnet, found in subnets if subnet not in public],
    )


def test_address_range(stack):
    assert [found["CidrBlock"] for _, found in stack.of_type("AWS::EC2::VPC")] == ["10.20.0.0/16"]


def test_two_public_and_two_private(stack):
    public, private = network(stack)
    assert (len(public), len(private)) == (2, 2)


def test_each_pair_spans_two_zones(stack):
    for pair in network(stack):
        assert len({subnet["AvailabilityZone"] for subnet in pair}) == 2


def test_only_public_subnets_give_public_addresses(stack):
    public, private = network(stack)
    assert public and all(is_true(subnet.get("MapPublicIpOnLaunch")) for subnet in public)
    assert not any(is_true(subnet.get("MapPublicIpOnLaunch")) for subnet in private)
