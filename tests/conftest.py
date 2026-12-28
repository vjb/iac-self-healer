import pytest

from healer import tasks
from healer.fake import FakeTestWriter
from healer.sandbox import SandboxResult
from healer.template import extract
from healer.tools import Tools

TASKS = tasks.load()


@pytest.fixture(scope="session")
def tools():
    """The real cfn-lint and cfn-guard. If either is missing the tests fail; they never skip."""
    found = Tools()
    found.check_installed()
    return found


@pytest.fixture
def task():
    return TASKS[0]


@pytest.fixture
def sample_tests(task):
    return extract(FakeTestWriter(TASKS).ask("", task.text))


class NoFindings:
    """A stand-in for the tools that likes every template."""

    def lint(self, template):
        return []

    def guard(self, template):
        return []


def fake_sandbox(outcomes, status="ok"):
    """A stand-in for the sandbox: deploys always work, hidden tests give `outcomes`."""

    def run_job(job):
        if job["mode"] == "deploy":
            deploy = {"ok": True, "error": "", "simulator_gap": False, "not_simulated": []}
            return SandboxResult("ok", {"deploy": deploy}, "")
        runs = [{"outcomes": outcomes, "messages": {}} for _ in job["templates"]]
        return SandboxResult(status, {"runs": runs} if status == "ok" else {}, "")

    return run_job
