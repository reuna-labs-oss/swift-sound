"""Require real coverage of both Swift modes in the pull request jobs, even when some targets skip."""

import json
import sys
from pathlib import Path

report = json.loads(Path(sys.argv[1]).read_text())
if report["host"] != sys.platform or report["command"] != "all" or not report["ok"]:
    sys.exit("Expected a successful 'sound all' report from this host")

# Keep these expectations independent of sound's target selection and toolchain.lock.
targets = ["embedded/arm64", "embedded/armv7em"]
targets += {"linux": ["embedded/x86_64", "standard/x86_64"], "darwin": ["standard/arm64"]}[sys.platform]
required = {"mutant/authz/revocation-ignored", "mutant/lemmaswift/expired", "mutant/lemmaswift/wrong-revision"}
for target in targets:
    required.add(f"gate/authz/{target}")
    required.add(f"checked/lemmaswift/{target}/mayCommit")
    required.add(f"lemma/authz/{target}/allow_is_authorized")
    for opt in ("O", "Osize"):
        required.add(f"prove/lemmaswift/{target}/{opt}/commitGate")
        required.add(f"prove/authz/{target}/{opt}/decide")
        required.add(f"deliver/authz/{target}/{opt}")
        if target.endswith("/arm64"):
            required.add(f"corres/authz/{target}/{opt}")
            required.add(f"erased/contracts/{target}/{opt}")

passed = {name for name, result in report["results"].items() if result["status"] == "PASS"}
if missing := required - passed:
    sys.exit("Missing or unsuccessful example checks:\n" + "\n".join(sorted(missing)))
print(f"Confirmed {len(required)} required example checks on {sys.platform}")
