"""Runs inside the sandbox process, never in the main one. Started by sandbox.py.

It waits until its limits are in place, loads the trusted libraries, locks itself down, and only then
runs the model-written tests. The lock is Python's audit hook. It stops ordinary code from reaching
the network, other programs or other files. It is not a defence against code built to break out of
Python. Where the kernel allows it, Linux also takes the network away for real.
"""

import json
import os
import re
import sys


def drop_network() -> bool:
    """Move into an empty network namespace. Linux only, and only where users may do it."""
    try:
        os.unshare(os.CLONE_NEWUSER | os.CLONE_NEWNET)
        return True
    except (AttributeError, OSError):
        return False


BLOCKED = (
    "socket.connect", "socket.bind", "socket.sendto", "socket.sendmsg", "socket.getaddrinfo",
    "socket.gethostbyname", "subprocess.Popen", "os.system", "os.exec", "os.posix_spawn", "os.spawn",
    "os.fork", "os.forkpty", "os.startfile", "os.symlink", "os.link", "os.kill", "ctypes.dlopen",
    "ctypes.dlsym", "ctypes.dlsym/handle",
)  # fmt: skip
CHANGES_FILES = ("os.remove", "os.rename", "os.rmdir", "os.mkdir", "os.chmod", "os.truncate", "shutil.rmtree")
HARMLESS = (
    os.devnull,
    os.path.abspath(os.devnull),
    "/dev/urandom",
    "/etc/localtime",
    "/etc/mime.types",
    "/usr/share/zoneinfo",
)


def lock_down(work: str, readable: list[str]) -> None:
    def spread(paths):
        return tuple({os.path.normcase(form(p)) for p in paths for form in (os.path.abspath, os.path.realpath)})

    work_roots, read_roots = spread([work]), spread([work, *readable])
    harmless = tuple(os.path.normcase(path) for path in HARMLESS)
    write_flags = os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND

    def inside(path, roots):
        if isinstance(path, int):
            return True
        full = os.path.normcase(os.path.abspath(os.fsdecode(path)))
        return any(full == root or full.startswith(root.rstrip(os.sep) + os.sep) for root in roots)

    def hook(event, args):
        if event == "open":
            path, mode, flags = args
            writes = any(c in (mode or "") for c in "wax+") or bool((flags or 0) & write_flags)
            if os.path.normcase(str(path)) in harmless or inside(path, work_roots if writes else read_roots):
                return
            if not writes and inside(path, harmless):
                return
            raise PermissionError(f"sandbox: may not {'write' if writes else 'read'} this file")
        if event in BLOCKED or event.startswith("winreg."):
            raise PermissionError(f"sandbox: {event} is blocked")
        if event in CHANGES_FILES and not all(
            inside(arg, work_roots) for arg in args[: 2 if event == "os.rename" else 1]
        ):
            raise PermissionError(f"sandbox: {event} outside the work folder is blocked")

    sys.addaudithook(hook)


class Stack:
    """A template deployed to moto's in-memory AWS. This is what the hidden tests see."""

    def __init__(self, template):
        import copy

        import boto3
        from moto import mock_aws

        self.template = copy.deepcopy(template)
        self._boto3 = boto3
        body = json.dumps(template)
        managed = "iam::aws:policy/" in body
        self._mock = mock_aws(config={"iam": {"load_aws_managed_policies": managed}})
        self._mock.start()
        try:
            self.client("cloudformation").create_stack(
                StackName="app", TemplateBody=body, Capabilities=["CAPABILITY_IAM", "CAPABILITY_NAMED_IAM"]
            )
        except BaseException:
            self.close()
            raise

    def client(self, service):
        return self._boto3.client(service, region_name="us-east-1")

    def close(self) -> None:
        self._mock.stop()

    def of_type(self, kind):
        """[(logical id, properties)] for one resource type, with Ref, GetAtt, Sub and friends resolved."""
        import copy

        from moto.cloudformation.models import cloudformation_backends
        from moto.cloudformation.parsing import clean_json

        backend = cloudformation_backends["123456789012"]["us-east-1"]
        names = next(iter(backend.stacks.values())).resource_map
        return [
            (name, clean_json(copy.deepcopy(resource.get("Properties", {})), names))
            for name, resource in self.template["Resources"].items()
            if resource["Type"] == kind
        ]

    def id(self, name):
        """What Ref gives for a logical id: a queue URL, a bucket name, a security group id."""
        from moto.cloudformation.models import cloudformation_backends
        from moto.cloudformation.parsing import clean_json

        backend = cloudformation_backends["123456789012"]["us-east-1"]
        return clean_json({"Ref": name}, next(iter(backend.stacks.values())).resource_map)


def unsupported_types(template):
    """Resource types moto accepts but quietly skips."""
    from moto.cloudformation.parsing import get_model_map

    known = get_model_map()
    return sorted({r["Type"] for r in template["Resources"].values()} - set(known))


def deploy(template):
    from botocore.exceptions import ClientError
    from botocore.parsers import ResponseParserError

    result = {"ok": True, "error": "", "simulator_gap": False}
    try:
        Stack(template).close()
    except ClientError as error:
        text = str(error)
        # cfn-lint has already checked names and attributes, so these mean moto lacks the feature.
        gap = "undefined resource" in text or "attribute" in text.lower()
        result = {"ok": False, "error": text[:500], "simulator_gap": gap}
    except ResponseParserError as error:
        # moto refused the resource, but wrapped the refusal in a form that boto3 can't read.
        refused = re.search(r'"__type": "(\w+)", "message": "(.*)"\}', str(error))
        text = f"{refused[1]}: {refused[2]}" if refused else str(error)
        result = {"ok": False, "error": text[:500], "simulator_gap": refused is None}
    except Exception as error:  # moto itself broke; real AWS answers with a ClientError.
        result = {"ok": False, "error": f"{type(error).__name__}: {error}"[:500], "simulator_gap": True}
    result["not_simulated"] = unsupported_types(template)
    return result


def make_collector(template):
    """A pytest plugin that offers the `stack` and `template` fixtures and keeps each outcome."""
    import pytest

    class Collector:
        def __init__(self):
            self.outcomes = {}
            self.messages = {}

        @pytest.fixture(name="template")
        def template_fixture(self):
            return json.loads(json.dumps(template))

        @pytest.fixture(name="stack")
        def stack_fixture(self):
            stack = Stack(template)
            yield stack
            stack.close()

        def pytest_runtest_logreport(self, report):
            name = report.nodeid.split("::", 1)[-1]
            if report.when == "call" and name not in self.outcomes:
                plain_pass = report.outcome == "passed" and not hasattr(report, "wasxfail")
                self.outcomes[name] = "passed" if plain_pass else "failed"
            elif report.when != "call" and report.outcome != "passed":
                self.outcomes[name] = "error" if report.outcome == "failed" else "skipped"
            if report.outcome == "failed":
                self.messages[name] = str(report.longrepr)[-1500:]

    return Collector()


def run_tests(test_code, templates, work):
    import pytest

    results = []
    for number, template in enumerate(templates):
        path = os.path.join(work, f"test_hidden_{number}.py")
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(test_code)
        collector = make_collector(template)
        exit_code = pytest.main(
            [path, "-q", "-c", os.path.join(work, "pytest.ini"), "--rootdir", work]
            + ["-p", "no:cacheprovider", "--noconftest"],
            plugins=[collector],
        )
        if exit_code in (pytest.ExitCode.INTERNAL_ERROR, pytest.ExitCode.USAGE_ERROR):
            raise SystemExit("pytest itself failed")
        results.append({"outcomes": collector.outcomes, "messages": collector.messages})
    return results


def main() -> None:
    sys.stdin.read(2)  # The parent sends "go" once the memory and process limits are on.
    work = os.getcwd()
    with open("job.json", encoding="utf-8") as handle:
        job = json.load(handle)
    kernel_network = drop_network()
    sys.path[:0] = job["packages"]

    # Load the trusted libraries before the lock, because some of them need what it blocks. ctypes is here
    # because on Linux it opens a library as it loads, and hides the error if that is refused.
    import ctypes  # noqa: F401

    import boto3  # noqa: F401
    import moto.cloudformation.models  # noqa: F401
    import pytest  # noqa: F401

    with open("pytest.ini", "w", encoding="utf-8") as handle:
        handle.write("[pytest]\n")
    lock_down(work, [sys.base_prefix, sys.prefix, *job["packages"]])

    answer = {"network_removed_by_kernel": kernel_network}
    if job["mode"] == "deploy":
        answer["deploy"] = deploy(job["templates"][0])
    else:
        answer["runs"] = run_tests(job["tests"], job["templates"], work)
    with open("result.json", "w", encoding="utf-8") as handle:
        json.dump(answer, handle)


if __name__ == "__main__":
    main()
