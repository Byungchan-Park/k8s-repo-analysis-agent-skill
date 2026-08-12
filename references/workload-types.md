# Workload Type Decision

Choose the Kubernetes controller from execution semantics.

- `Deployment`: continuously running, replaceable process; no stable Pod identity requirement evidenced.
- `StatefulSet`: stable identity, ordered operation, or stable per-replica storage semantics are evidenced.
- `Job`: finite process expected to terminate successfully.
- `CronJob`: finite process launched on a schedule.
- `DaemonSet`: process intentionally runs per eligible node.
- `unknown`: repository evidence cannot safely choose.

Do not infer StatefulSet from database usage, filesystem writes, or the word "stateful" alone. Do not infer CronJob from a periodic code path unless scheduling is externalized as a separately executed process.
