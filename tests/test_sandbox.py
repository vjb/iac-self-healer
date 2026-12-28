"""These start the real sandbox process."""

import os
import sys

import pytest

from healer import sandbox
from healer.suite import EMPTY


def run(body, **limits):
    indented = "\n".join("    " + line for line in body.strip().splitlines())
    code = f"def test_it():\n{indented}\n"
    return sandbox.run_job({"mode": "tests", "tests": code, "templates": [EMPTY]}, **limits)


def outcome(result):
    assert result.status == "ok", result.log
    [run] = result.answer["runs"]
    return run["outcomes"].get("test_it"), run["messages"].get("test_it", "")


def test_runs_an_ordinary_test():
    assert outcome(run("assert 1 + 1 == 2"))[0] == "passed"


def test_the_parents_keys_are_not_there(monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "parent-secret")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "parent-secret")
    body = """
import os
assert "OPENROUTER_API_KEY" not in os.environ
assert "parent-secret" not in os.environ.values()
assert os.environ["AWS_SECRET_ACCESS_KEY"] == "testing"
"""
    assert outcome(run(body)) == ("passed", "")


if os.name == "nt":
    LOW_LEVEL_LIBRARY_CALL = "import _ctypes; _ctypes.LoadLibrary('kernel32')"
else:
    LOW_LEVEL_LIBRARY_CALL = "import ctypes, _ctypes; _ctypes.dlsym(ctypes.pythonapi._handle, 'getpid')"


@pytest.mark.parametrize(
    "attempt",
    [
        "import socket; socket.create_connection(('127.0.0.1', 9), timeout=2)",
        "import urllib.request; urllib.request.urlopen('http://192.0.2.1', timeout=2)",
        "import subprocess, sys; subprocess.run([sys.executable, '-c', 'pass'])",
        "import os; os.system('echo hi')",
        "open(OUTSIDE).read()",
        "open(OUTSIDE, 'a')",
        "import os; os.remove(OUTSIDE)",
        "import ctypes; ctypes.pythonapi.Py_IsInitialized()",  # a library that is already open
        LOW_LEVEL_LIBRARY_CALL,
        "import ctypes, os; ctypes.CDLL('kernel32' if os.name == 'nt' else None)",
    ],
)
def test_ordinary_escapes_are_blocked(tmp_path, attempt):
    outside = tmp_path / "outside.txt"
    outside.write_text("private")
    result, message = outcome(run(attempt.replace("OUTSIDE", repr(str(outside)))))
    assert result == "failed"
    assert "sandbox:" in message
    assert outside.read_text() == "private"


def test_the_tasks_and_answers_can_not_be_read():
    from healer.tasks import TASKS

    result, message = outcome(run(f"open({str(TASKS / '01_versioned_bucket.yaml')!r}).read()"))
    assert result == "failed" and "sandbox:" in message


def test_time_limit():
    assert run("while True: pass", timeout=20).status == "timeout"


@pytest.mark.skipif(sys.platform == "darwin", reason="there is no memory limit on macOS")
def test_memory_limit():
    result = run("block = bytearray(3 * 1024**3); assert block")
    assert result.status != "ok" or outcome(result)[0] == "failed"


@pytest.mark.skipif("REQUIRE_KERNEL_NETWORK" not in os.environ, reason="set on the Linux build")
def test_linux_kernel_removes_the_network():
    assert run("pass").answer["network_removed_by_kernel"] is True


def test_simulated_deployment():
    assume = {"Statement": [{"Effect": "Allow", "Principal": {"Service": "lambda.amazonaws.com"}, "Action": "x"}]}
    basic = "arn:aws:iam::aws:policy/service-role/AWSLambdaBasicExecutionRole"
    role = {"AssumeRolePolicyDocument": assume, "ManagedPolicyArns": [basic]}
    resources = {
        "Role": {"Type": "AWS::IAM::Role", "Properties": role},
        "Alarm": {"Type": "AWS::CloudWatch::Alarm", "Properties": {}},
    }
    deploy = sandbox.run_job({"mode": "deploy", "templates": [{"Resources": resources}]}).answer["deploy"]
    assert (deploy["ok"], deploy["error"]) == (True, "")
    assert deploy["not_simulated"] == ["AWS::CloudWatch::Alarm"]


def test_a_rejected_deployment_is_told_apart_from_a_gap_in_moto():
    def deploy(properties):
        template = {"Resources": {"F": {"Type": "AWS::Lambda::Function", "Properties": properties}}}
        return sandbox.run_job({"mode": "deploy", "templates": [template]}).answer["deploy"]

    # moto trips over the missing Code with a KeyError. AWS would answer with a proper error.
    broken = deploy({"Role": "arn:aws:iam::123456789012:role/none"})
    assert (broken["ok"], broken["simulator_gap"]) == (False, True)
    refused = deploy({"Role": "nonsense", "Handler": "a.b", "Runtime": "python3.13", "Code": {"ZipFile": "x = 1"}})
    assert (refused["ok"], refused["simulator_gap"]) == (False, False)
    assert refused["error"].startswith("ValidationException: 1 validation error")
