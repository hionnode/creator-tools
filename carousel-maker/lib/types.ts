// ===== CORE ELEMENT TYPES =====

export type AccentColor =
  | 'teal'
  | 'orange'
  | 'purple'
  | 'green'
  | 'pink'
  | 'yellow'
  | 'blue';

export type FillStyle =
  | 'solid'
  | 'hachure'
  | 'cross-hatch'
  | 'dots'
  | 'dashed'
  | 'zigzag'
  | 'none';

export type IconName =
  | 'kubernetes'
  | 'docker'
  | 'aws-lambda'
  | 'aws-s3'
  | 'aws-ec2'
  | 'aws-ecs'
  | 'aws-cloudfront'
  | 'aws-api-gateway'
  | 'aws-dynamodb'
  | 'aws-rds'
  | 'aws-sqs'
  | 'aws-sns'
  | 'aws-iam'
  | 'aws-vpc'
  | 'github-actions'
  | 'argocd'
  | 'terraform'
  | 'prometheus'
  | 'grafana'
  | 'redis'
  | 'postgresql'
  | 'mongodb'
  | 'kafka'
  | 'neural-network'
  | 'llm'
  | 'agent'
  | 'cloud'
  | 'server'
  | 'database'
  | 'container'
  | 'lock'
  | 'check'
  | 'arrow-right'
  | 'arrow-down'
  | 'user'
  | 'globe'
  | 'gear'
  | 'lightning'
  | 'nginx'
  | 'helm'
  // Programming Languages
  | 'javascript'
  | 'typescript'
  | 'python'
  | 'golang'
  | 'rust'
  | 'java'
  | 'csharp'
  | 'ruby'
  | 'swift'
  | 'kotlin'
  | 'php'
  | 'cpp'
  // Frameworks & Runtimes
  | 'nodejs'
  | 'react'
  | 'vue'
  | 'angular'
  | 'nextjs'
  | 'fastapi'
  | 'django'
  | 'spring'
  | 'dotnet'
  | 'deno'
  | 'bun'
  | 'flask'
  // AI/ML Tools
  | 'openai'
  | 'anthropic'
  | 'huggingface'
  | 'langchain'
  | 'pytorch'
  | 'tensorflow'
  | 'mlflow'
  | 'jupyter'
  | 'ollama'
  | 'vector-db'
  // Data Engineering
  | 'spark'
  | 'airflow'
  | 'dbt'
  | 'snowflake'
  | 'databricks'
  | 'iceberg'
  | 'flink'
  | 'presto'
  | 'trino'
  | 'delta-lake'
  // Version Control & Collaboration
  | 'git'
  | 'github'
  | 'slack'
  | 'jira'
  | 'confluence'
  // Generic / Utility
  | 'terminal'
  | 'code'
  | 'file'
  | 'folder'
  | 'key'
  | 'shield'
  | 'warning'
  | 'error'
  | 'success'
  | 'clock'
  | 'chart'
  | 'pipeline'
  | 'workflow'
  | 'notification'
  | 'email'
  | 'search'
  | 'link'
  | 'sync'
  | 'cache'
  | 'api'
  // AWS extended
  | 'aws-eks'
  | 'aws-fargate'
  | 'aws-step-functions'
  | 'aws-eventbridge'
  | 'aws-kinesis'
  | 'aws-bedrock'
  | 'aws-sagemaker'
  | 'aws-codepipeline'
  | 'aws-ecr'
  | 'aws-elb'
  | 'aws-route53'
  | 'aws-secrets-manager'
  | 'aws-kms'
  | 'aws-cognito'
  | 'aws-athena'
  | 'aws-glue'
  | 'aws-redshift'
  | 'aws-elasticache'
  | 'aws-cloudwatch'
  | 'aws-cloudformation'
  // Azure
  | 'azure'
  | 'azure-devops'
  | 'azure-functions'
  | 'azure-aks'
  | 'azure-cosmos-db'
  | 'azure-blob'
  | 'azure-ad'
  | 'azure-pipelines'
  // GCP
  | 'gcp'
  | 'gcp-cloud-run'
  | 'gcp-bigquery'
  | 'gcp-gke'
  | 'gcp-cloud-functions'
  | 'gcp-pubsub'
  | 'gcp-cloud-storage'
  | 'gcp-vertex-ai'
  // Other Cloud & CDN
  | 'cloudflare'
  | 'digitalocean'
  | 'vercel'
  | 'netlify'
  // CI/CD & DevOps Tools
  | 'jenkins'
  | 'gitlab'
  | 'circleci'
  | 'bitbucket'
  | 'ansible'
  | 'pulumi'
  | 'packer'
  | 'vault'
  | 'consul'
  | 'sonarqube'
  // Observability & Monitoring
  | 'datadog'
  | 'elastic'
  | 'jaeger'
  | 'opentelemetry'
  | 'loki'
  | 'splunk'
  | 'pagerduty'
  | 'new-relic'
  // Databases
  | 'mysql'
  | 'cassandra'
  | 'neo4j'
  | 'clickhouse'
  | 'sqlite'
  | 'elasticsearch'
  | 'cockroachdb'
  | 'influxdb'
  // Message Queues & Streaming
  | 'rabbitmq'
  | 'nats'
  | 'pulsar'
  | 'celery'
  // Container & Service Mesh
  | 'podman'
  | 'istio'
  | 'envoy'
  | 'linkerd'
  | 'k3s'
  | 'openshift';

export type FontSizeKey =
  | 'heroTitle'
  | 'slideTitle'
  | 'subtitle'
  | 'body'
  | 'caption'
  | 'small'
  | 'iconLabel';

// ===== PRIMITIVE ELEMENTS =====

export interface BaseElement {
  id: string;
  x: number;
  y: number;
}

export interface BoxElement extends BaseElement {
  type: 'box';
  width: number;
  height: number;
  label?: string;
  sublabel?: string;
  accentColor?: AccentColor;
  fillStyle?: FillStyle;
  cornerRadius?: number;
  dashed?: boolean;
}

export interface CircleElement extends BaseElement {
  type: 'circle';
  diameter: number;
  label?: string;
  accentColor?: AccentColor;
  fillStyle?: FillStyle;
}

export interface TextElement extends BaseElement {
  type: 'text';
  content: string;
  fontSize?: FontSizeKey;
  color?: string;
  align?: 'left' | 'center' | 'right';
  maxWidth?: number;
  bold?: boolean;
}

export interface ArrowElement extends BaseElement {
  type: 'arrow';
  toX: number;
  toY: number;
  label?: string;
  accentColor?: AccentColor;
  curved?: boolean;
  dashed?: boolean;
  bidirectional?: boolean;
}

export interface LineElement extends BaseElement {
  type: 'line';
  toX: number;
  toY: number;
  accentColor?: AccentColor;
  dashed?: boolean;
}

export interface IconElement extends BaseElement {
  type: 'icon';
  name: IconName;
  size?: 'small' | 'medium' | 'large';
  label?: string;
  accentColor?: AccentColor;
}

export interface GroupElement extends BaseElement {
  type: 'group';
  width: number;
  height: number;
  label?: string;
  accentColor?: AccentColor;
  dashed?: boolean;
  children: DiagramElement[];
}

export interface BulletListElement extends BaseElement {
  type: 'bulletList';
  items: Array<{
    text: string;
    icon?: IconName;
    accentColor?: AccentColor;
    checked?: boolean;
  }>;
  spacing?: number;
}

export interface MetricElement extends BaseElement {
  type: 'metric';
  value: string;
  label: string;
  accentColor?: AccentColor;
}

export interface DividerElement extends BaseElement {
  type: 'divider';
  width: number;
  style?: 'solid' | 'dashed' | 'dotted';
  accentColor?: AccentColor;
}

export type DiagramElement =
  | BoxElement
  | CircleElement
  | TextElement
  | ArrowElement
  | LineElement
  | IconElement
  | GroupElement
  | BulletListElement
  | MetricElement
  | DividerElement;

// ===== VISUALIZATION TYPES =====

export type VisualizationType =
  | 'title'
  | 'flow'
  | 'architecture'
  | 'sequence'
  | 'comparison'
  | 'hierarchy'
  | 'timeline'
  | 'list'
  | 'metrics'
  | 'conceptMap'
  | 'layers'
  | 'matrix'
  | 'cta';

// ===== SLIDE =====

export interface Slide {
  slideNumber: number;
  title: string;
  vizType: VisualizationType;
  elements: DiagramElement[];
  notes?: string;
  accentColor?: AccentColor;
}

// ===== FULL CAROUSEL DATA (API response) =====

export interface CarouselData {
  topic: string;
  slides: Slide[];
  linkedinPost: string;
  hashtags: string[];
  metadata: {
    slideCount: number;
    generatedAt: string;
    model: string;
  };
}

// ===== API REQUEST =====

export interface GenerateRequest {
  topic: string;
  slideCount?: number;
  style?: 'technical' | 'conceptual' | 'tutorial' | 'comparison';
  audience?: string;
}

// ===== ICON DEFINITION =====

export interface IconDefinition {
  name: IconName;
  paths: string[];
  viewBox: { width: number; height: number };
}
