# Exploration Strategy

Use when repository size/shape makes the default survey insufficient.

1. Map build roots/workspaces/modules without reading source bodies.
2. Locate production start definitions and container/process definitions.
3. Build a small candidate-process list; discard obvious libraries/tests early.
4. Search specifically for lifecycle evidence needed to group candidates.
5. After boundaries are decided, search only for missing Deployment Model fields.
6. Read source by targeted symbol/key/path searches, not directory-wide reading.

Stop when required fields have terminal evidence states. Exhaustive repository coverage is not the objective.
