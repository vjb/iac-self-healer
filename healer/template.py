"""Turn a model's reply into a plain CloudFormation dict, or say why it can't be one.

Every tool gets the same JSON form of the template, so they all judge the same thing.
"""

import json
import re
from typing import Any

import yaml

MAX_CHARS = 200_000


class TemplateError(Exception):
    """The reply holds no usable template. The message is safe to show the builder."""


class _Loader(yaml.SafeLoader):
    """Safe YAML plus CloudFormation's short tags. No dates, aliases or repeated keys."""

    def compose_node(self, parent: yaml.Node | None, index: Any) -> yaml.Node:
        if self.check_event(yaml.events.AliasEvent):
            raise TemplateError("YAML anchors and aliases are not supported.")
        return super().compose_node(parent, index)

    def construct_mapping(self, node: Any, deep: bool = False) -> dict[Any, Any]:
        seen = set()
        for key_node, _ in node.value:
            if key_node.value in seen:
                raise TemplateError(f"The key '{key_node.value}' appears twice in one mapping.")
            seen.add(key_node.value)
        return super().construct_mapping(node, deep=True)


# "2012-10-17" is a policy version, not a date.
_Loader.yaml_implicit_resolvers = {
    first: [(tag, rx) for tag, rx in rules if tag != "tag:yaml.org,2002:timestamp"]
    for first, rules in yaml.SafeLoader.yaml_implicit_resolvers.items()
}


def _short_tag(loader: _Loader, suffix: str, node: yaml.Node) -> dict[str, Any]:
    value: Any
    if isinstance(node, yaml.ScalarNode):
        value = loader.construct_scalar(node)
    elif isinstance(node, yaml.SequenceNode):
        value = loader.construct_sequence(node, deep=True)
    else:
        assert isinstance(node, yaml.MappingNode)
        value = loader.construct_mapping(node, deep=True)
    if suffix in ("Ref", "Condition"):
        return {suffix: value}
    if suffix == "GetAtt" and isinstance(value, str):
        value = value.split(".", 1)
    return {f"Fn::{suffix}": value}


_Loader.add_multi_constructor("!", _short_tag)


def extract(reply: str) -> str:
    """The longest fenced block, or the whole reply if nothing is fenced."""
    blocks = re.findall(r"```[^\n`]*\n(.*?)```", reply, re.DOTALL)
    return max(blocks, key=len) if blocks else reply


def parse(text: str) -> dict[str, Any]:
    if len(text) > MAX_CHARS:
        raise TemplateError(f"The template is longer than {MAX_CHARS} characters.")
    try:
        data = yaml.load(text, Loader=_Loader)  # noqa: S506 - _Loader is a SafeLoader
        json.dumps(data)
    except yaml.YAMLError as error:
        raise TemplateError(f"Not valid YAML or JSON: {error}") from None
    except (TypeError, ValueError, RecursionError) as error:
        raise TemplateError(f"Not a plain CloudFormation document: {error}") from None
    if not isinstance(data, dict) or not isinstance(data.get("Resources"), dict):
        raise TemplateError("The reply holds no CloudFormation template with a Resources section.")
    if not data["Resources"]:
        raise TemplateError("The Resources section is empty.")
    for name, resource in data["Resources"].items():
        if not isinstance(resource, dict) or not isinstance(resource.get("Type"), str):
            raise TemplateError(f"Resource '{name}' has no Type.")
        kind = resource["Type"]
        if kind.startswith("Custom::") or kind in (
            "AWS::CloudFormation::CustomResource",
            "AWS::CloudFormation::Stack",
        ):
            raise TemplateError(f"Resource type {kind} is not allowed here.")
    if "Transform" in data or "Fn::Transform" in json.dumps(data):
        raise TemplateError("Transforms, including SAM, are not supported. Use plain CloudFormation.")
    return data


def from_reply(reply: str) -> dict[str, Any]:
    return parse(extract(reply))


def to_json(template: dict[str, Any]) -> str:
    return json.dumps(template, indent=1)
