#!/usr/bin/env python3
import sys, yaml

ALLOWED={"observed","inferred","unknown","conflicted","not_applicable"}
TYPES={"Deployment","StatefulSet","Job","CronJob","DaemonSet","unknown"}
MODEL={"complete","complete_with_unknowns","needs_boundary_evidence","insufficient_evidence"}

def fail(msg):
    print(f"INVALID: {msg}", file=sys.stderr); sys.exit(1)

def main(path):
    try:
        with open(path, encoding="utf-8") as f: doc=yaml.safe_load(f)
    except yaml.YAMLError as error:
        fail(f"invalid YAML: {error}")
    if not isinstance(doc, dict): fail("YAML root is not an object")
    dm=(doc or {}).get("deployment_model")
    if not isinstance(dm,dict): fail("missing deployment_model")
    for k in ["application","process_candidates","workload_units","relationships","external_dependencies","model_status"]:
        if k not in dm: fail(f"missing {k}")
    if dm["model_status"] not in MODEL: fail("invalid model_status")
    accepted=[]
    for p in dm["process_candidates"]:
        if p.get("disposition") == "accepted": accepted.append(p.get("id"))
        sd=p.get("start_definition",{})
        if sd.get("status") not in ALLOWED: fail(f"invalid start status for {p.get('id')}")
    assigned=[]
    for w in dm["workload_units"]:
        if w.get("boundary",{}).get("status") not in ALLOWED: fail(f"invalid boundary status for {w.get('id')}")
        wt=w.get("workload_type",{})
        if wt.get("status") not in ALLOWED or wt.get("value") not in TYPES: fail(f"invalid workload type for {w.get('id')}")
        assigned += w.get("process_ids",[])
        if not w.get("pod",{}).get("containers"): fail(f"no containers for {w.get('id')}")
    if sorted(accepted) != sorted(assigned): fail(f"accepted processes must be assigned exactly once; accepted={accepted}, assigned={assigned}")
    if len(assigned) != len(set(assigned)): fail("a process is assigned to more than one workload")
    print("VALID")

if __name__ == "__main__":
    if len(sys.argv)!=2: fail("usage: validate_deployment_model.py <model.yaml>")
    main(sys.argv[1])
