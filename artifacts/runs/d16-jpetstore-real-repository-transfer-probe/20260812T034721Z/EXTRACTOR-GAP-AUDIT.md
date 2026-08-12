# D16 extractor-gap audit

The Structured Evidence condition used the exact D15 inventory and extraction
functions (recorded in `evidence-summary.json` with its source hash). No
JPetStore-specific field, controller rule, workload-boundary rule, or fixture
filename was added.

## Important evidence not surfaced as structured facts

- `pom.xml` declares `war` packaging and Cargo application-server profiles, but
  the generic Maven fact reports only the artifact ID and Spring Boot plugin
  flag.
- `Dockerfile` is present in the generic inventory but the extractor produces
  no Dockerfile command fact; its `cargo:run -P tomcat90` execution evidence is
  absent from the structured facts.
- The embedded HSQLDB schema/data resources and their application wiring are
  outside the generic inventory and are not represented in the structured
  facts.

The available README runtime command, Maven artifact, compose service name,
and non-finite signal were sufficient for Solar to identify `jpetstore` in all
three Structured Evidence runs. This is nevertheless a recorded
legacy-repository evidence gap. Per D16, the extractor was not changed and no
additional trajectory was run.
