# Carousel Generation Prompt

This is the reference prompt for generating carousel JSON. Claude Code reads this when asked to generate a carousel.

## Where the words come from

The person's own text or points. If there are none yet, ask for them first. Don't add advice, examples, numbers or claims they
didn't give you, unless they asked for a draft.

## Output Format

Generate a JSON file matching the `CarouselData` type and save it to `carousels/{topic-slug}.json`.

```json
{
  "topic": "string",
  "slides": [{ slideNumber, title, vizType, elements, accentColor }],
  "linkedinPost": "string",
  "hashtags": ["string"],
  "metadata": { "slideCount": N, "generatedAt": "ISO", "model": "claude-code" }
}
```

## Coordinate System

- Canvas: 1080px wide x 1350px tall (PORTRAIT — slides are tall, not wide)
- Safe zone: x=[60, 1020], y=[80, 1250]
- Content area: 960px wide, 1170px tall
- Origin (0,0) is top-left
- 8px grid for all coordinates
- Title bar occupies y=[80, 170] on content slides — place elements below y=200

## CRITICAL: Vertical Spacing

The slide is 1350px tall — you MUST use the FULL vertical space. Do NOT cram everything into the top half.

- **Title slides**: heroTitle at 96px wraps on 840px width — a 6-word title takes ~3 lines = ~400px height. Place title at y=200, then leave 400px+ for it, put subtitle at y=650+, icons at y=830+, tagline at y=1050.
- **Content slides**: Title bar is at y=80-170. Spread diagram elements from y=220 down to y=1150. Use the full height.
- **Metrics slides**: Position metrics in a 2x2 grid spanning y=250-1050, not clustered at the top.
- **List slides**: Start bullets at y=220, use spacing=100-120 to fill the height.
- **Flow/Architecture diagrams**: Distribute nodes vertically from y=220 to y=1100. Use top-to-bottom flow when possible since portrait slides are tall.
- **CTA slides**: Center vertically. Main CTA around y=450-550, supporting text around y=700-850.

**Rule of thumb**: Take the content zone height (1170px) and divide evenly among your elements. If you have 4 elements vertically, space them ~290px apart starting from y=200.

## Element Types

### box
`{ id, type: "box", x, y, width, height, label?, sublabel?, accentColor?, fillStyle?, dashed? }`
fillStyle: "solid" | "hachure" | "cross-hatch" | "dots" | "none"

### circle
`{ id, type: "circle", x, y, diameter, label?, accentColor?, fillStyle? }`

### text
`{ id, type: "text", x, y, content, fontSize?, color?, align?, maxWidth?, bold? }`
fontSize: "heroTitle"(96px) | "slideTitle"(64px) | "subtitle"(48px) | "body"(40px) | "caption"(32px) | "small"(28px)

### arrow
`{ id, type: "arrow", x, y, toX, toY, label?, accentColor?, curved?, dashed?, bidirectional? }`

### line
`{ id, type: "line", x, y, toX, toY, accentColor?, dashed? }`

### icon
`{ id, type: "icon", x, y, name, size?, label?, accentColor? }`
size: "small"(40px) | "medium"(60px) | "large"(80px)

### group
`{ id, type: "group", x, y, width, height, label?, accentColor?, dashed?, children: [] }`

### bulletList
`{ id, type: "bulletList", x, y, items: [{ text, icon?, accentColor?, checked? }], spacing? }`

### metric
`{ id, type: "metric", x, y, value, label, accentColor? }`
x, y = center point of the metric

### divider
`{ id, type: "divider", x, y, width, style?, accentColor? }`

## Available Icons

**Container & Orchestration:** kubernetes, docker, helm, podman, istio, envoy, linkerd, k3s, openshift

**AWS Services:** aws-lambda, aws-s3, aws-ec2, aws-ecs, aws-cloudfront, aws-api-gateway, aws-dynamodb, aws-rds, aws-sqs, aws-sns, aws-iam, aws-vpc, aws-eks, aws-fargate, aws-step-functions, aws-eventbridge, aws-kinesis, aws-bedrock, aws-sagemaker, aws-codepipeline, aws-ecr, aws-elb, aws-route53, aws-secrets-manager, aws-kms, aws-cognito, aws-athena, aws-glue, aws-redshift, aws-elasticache, aws-cloudwatch, aws-cloudformation

**Azure:** azure, azure-devops, azure-functions, azure-aks, azure-cosmos-db, azure-blob, azure-ad, azure-pipelines

**GCP:** gcp, gcp-cloud-run, gcp-bigquery, gcp-gke, gcp-cloud-functions, gcp-pubsub, gcp-cloud-storage, gcp-vertex-ai

**Other Cloud & CDN:** cloudflare, digitalocean, vercel, netlify

**CI/CD & DevOps:** github-actions, argocd, terraform, jenkins, gitlab, circleci, bitbucket, ansible, pulumi, packer, vault, consul, sonarqube

**Observability:** prometheus, grafana, datadog, elastic, jaeger, opentelemetry, loki, splunk, pagerduty, new-relic

**Databases:** redis, postgresql, mongodb, mysql, cassandra, neo4j, clickhouse, sqlite, elasticsearch, cockroachdb, influxdb

**Message Queues:** kafka, rabbitmq, nats, pulsar, celery

**Languages:** javascript, typescript, python, golang, rust, java, csharp, ruby, swift, kotlin, php, cpp

**Frameworks & Runtimes:** nodejs, react, vue, angular, nextjs, fastapi, django, spring, dotnet, deno, bun, flask

**AI/ML:** neural-network, llm, agent, openai, anthropic, huggingface, langchain, pytorch, tensorflow, mlflow, jupyter, ollama, vector-db

**Data Engineering:** spark, airflow, dbt, snowflake, databricks, iceberg, flink, presto, trino, delta-lake

**Version Control & Collaboration:** git, github, slack, jira, confluence

**Generic/Utility:** cloud, server, database, container, lock, check, arrow-right, arrow-down, user, globe, gear, lightning, nginx, terminal, code, file, folder, key, shield, warning, error, success, clock, chart, pipeline, workflow, notification, email, search, link, sync, cache, api

## Visualization Types (vizType)

| Type | Use for | Elements |
|------|---------|----------|
| title | Hook/title slide (always slide 1) | text (heroTitle), icon, subtitle |
| flow | CI/CD, pipelines, process flows | boxes + arrows, 5-10 steps |
| architecture | System diagrams, infra | grouped components, 4-8 major |
| sequence | API calls, message flows | vertical lifelines + horizontal arrows |
| comparison | Before/after, A vs B | vertical split, matching elements |
| hierarchy | Trees, org charts, K8s resources | parent-child boxes + lines |
| timeline | Deploy phases, migration steps | horizontal backbone + milestones |
| list | Best practices, tips, checklists | bulletList element, 4-7 items |
| metrics | Stats, KPIs, performance | 2-4 metric elements |
| conceptMap | Ecosystem, relationships | central node + radiating connections |
| layers | Network stack, abstractions | stacked horizontal bands, 3-6 |
| matrix | Feature comparison, decisions | grid of boxes/text |
| cta | Call-to-action (always last slide) | CTA text, follow/save prompt |

## Slide Structure Rules

1. Slide 1 = vizType "title" — bold hook headline, vertically centered
2. Slide 2 = pattern interrupt — "metrics" or "comparison"
3. Middle slides: Mix types, NEVER same vizType twice in a row
4. Last slide = vizType "cta"
5. Max 30 words text per slide
6. Rotate accentColor: teal → orange → purple → green → pink → yellow → blue
7. Element IDs: "s{slideNum}-{type}{num}" (e.g., "s1-text1", "s3-box2")
8. fillStyle: "solid" for primary, "hachure" for secondary, "none" for grouping
9. Minimum 48px gap between elements
10. **USE FULL SLIDE HEIGHT** — spread elements from y=200 to y=1150, never cram into top half
11. **NO OVERLAPPING** — ensure elements don't overlap. Account for element heights (boxes ~80-120px, icons ~60-80px, text lines ~50-60px, metric values ~100px)

## LinkedIn Post Rules

- Hook line < 200 characters (visible before "See More")
- 3-5 short paragraphs
- Bridge to carousel: "Swipe through to see the breakdown"
- End with CTA + 3-5 hashtags
- Total: 1000-1300 characters

## Example Slide

```json
{
  "slideNumber": 3,
  "title": "CI/CD Pipeline Flow",
  "vizType": "flow",
  "accentColor": "teal",
  "elements": [
    {"id": "s3-icon1", "type": "icon", "x": 80, "y": 200, "name": "github-actions", "size": "medium", "label": "Commit", "accentColor": "teal"},
    {"id": "s3-arrow1", "type": "arrow", "x": 160, "y": 230, "toX": 250, "toY": 230, "accentColor": "teal"},
    {"id": "s3-box1", "type": "box", "x": 260, "y": 195, "width": 200, "height": 80, "label": "Build & Test", "accentColor": "orange", "fillStyle": "solid"},
    {"id": "s3-arrow2", "type": "arrow", "x": 470, "y": 235, "toX": 560, "toY": 235, "accentColor": "orange"},
    {"id": "s3-box2", "type": "box", "x": 570, "y": 195, "width": 200, "height": 80, "label": "Container Registry", "accentColor": "purple", "fillStyle": "hachure"},
    {"id": "s3-arrow3", "type": "arrow", "x": 780, "y": 235, "toX": 870, "toY": 235, "accentColor": "purple"},
    {"id": "s3-icon2", "type": "icon", "x": 880, "y": 200, "name": "kubernetes", "size": "medium", "label": "Deploy", "accentColor": "green"},
    {"id": "s3-text1", "type": "text", "x": 60, "y": 340, "content": "Every push triggers automated build, test, and deploy to Kubernetes", "fontSize": "body", "maxWidth": 900}
  ]
}
```
