# D19-F — Generic Process Evidence Extraction

## Decision

`GENERIC_PROCESS_EVIDENCE_READY`

No Solar/OpenCode trajectory or preflight was started. This run only read the existing frozen snapshots and wrote regenerated evidence and this validation report.

## Before / after

| Repository | Old fact count | New fact count | Newly exposed process facts | Source paths | Answer-bearing conclusion introduced? | Remaining evidence gap |
|---|---:|---:|---|---|---|---|
| repo-01 | 3 | 3 | Existing Java static-main bootstrap retained. | application/src/main/java/com/example/multimodule/application/DemoApplication.java; application/src/main/resources/application.properties; pom.xml | no | None. |
| repo-02 | 2 | 7 | Compose app build link; Dockerfile CMD; Uvicorn app.main:app target; PostgreSQL image descriptor. | Dockerfile; docker-compose.yml; pyproject.toml | no | None. |
| repo-03 | 2 | 18 | Three separate Compose build links, Dockerfile CMDs, and Uvicorn main:app targets. | chatbot_service/Dockerfile; chatbot_service/main.py; docker-compose.yml; fraud_detection_service/Dockerfile; fraud_detection_service/main.py; recommender-service/Dockerfile; recommender-service/main.py; transformers/transform.py | no | None. |
| repo-04 | 2 | 21 | API Compose/build link plus Python launch guard/documented command; worker Compose/build link, Dockerfile ENTRYPOINT, Celery target; Redis/Flower image and Flower command descriptors. | Dockerfile; README.md; celery_app/Dockerfile; docker-compose.yml; main.py; pyproject.toml | no | Root API Dockerfile has no CMD/ENTRYPOINT; its directly observable source guard and documented command supply the API start definition. |

## Required chain checks

- repo-02 Compose service → build context → Dockerfile → runtime command → executable target: yes.
- repo-03 independently for every repository-built Compose service: yes.
- repo-04 API process definition and worker process definition, with Redis/Flower retained as image/command facts only: yes.

## Guardrails

- repo-01 semantic regression: none.
- Workload/controller or other answer-bearing conclusion fields: none.
- Snapshot hashes match the existing D19 sanitization audit; snapshots were read only.
- Production Skill, validated Deployment criterion, ground truth, and snapshots were not modified.
