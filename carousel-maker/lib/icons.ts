import type { IconDefinition, IconName } from './types';

// Each icon is drawn within a 100x100 viewBox.
// Paths are simplified hand-drawn approximations, not official logos.
// Rendered via rough.js rc.path() for sketchy aesthetic.

export const ICON_REGISTRY: Record<IconName, IconDefinition> = {
  // === CONTAINER & ORCHESTRATION ===

  kubernetes: {
    name: 'kubernetes',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Outer circle
      'M 50 5 A 45 45 0 1 1 49.99 5 Z',
      // 7-spoke helm wheel
      'M 50 5 L 50 25',
      'M 88 27 L 72 40',
      'M 97 62 L 75 58',
      'M 77 93 L 65 73',
      'M 23 93 L 35 73',
      'M 3 62 L 25 58',
      'M 12 27 L 28 40',
      // Inner circle
      'M 50 30 A 20 20 0 1 1 49.99 30 Z',
    ],
  },

  docker: {
    name: 'docker',
    viewBox: { width: 100, height: 80 },
    paths: [
      // Whale body
      'M 15 45 Q 5 45 5 55 Q 5 70 25 70 L 80 70 Q 95 70 95 55 Q 95 45 85 42',
      // Whale tail
      'M 15 45 Q 10 35 5 30 Q 3 25 10 28 Q 15 30 15 45',
      // Container boxes on whale
      'M 25 30 L 40 30 L 40 45 L 25 45 Z',
      'M 42 30 L 57 30 L 57 45 L 42 45 Z',
      'M 59 30 L 74 30 L 74 45 L 59 45 Z',
      'M 34 15 L 49 15 L 49 28 L 34 28 Z',
      'M 51 15 L 66 15 L 66 28 L 51 28 Z',
      // Whale eye
      'M 82 52 A 3 3 0 1 1 81.99 52 Z',
    ],
  },

  helm: {
    name: 'helm',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Ship's wheel
      'M 50 10 A 40 40 0 1 1 49.99 10 Z',
      'M 50 20 A 30 30 0 1 1 49.99 20 Z',
      // Spokes
      'M 50 10 L 50 20',
      'M 84 30 L 74 37',
      'M 90 50 L 80 50',
      'M 84 70 L 74 63',
      'M 50 90 L 50 80',
      'M 16 70 L 26 63',
      'M 10 50 L 20 50',
      'M 16 30 L 26 37',
    ],
  },

  // === AWS SERVICES ===

  'aws-lambda': {
    name: 'aws-lambda',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Lambda symbol (triangle with λ)
      'M 50 10 L 90 85 L 10 85 Z',
      // Lambda letter
      'M 40 70 L 50 40 L 60 70',
      'M 35 55 L 55 55',
    ],
  },

  'aws-s3': {
    name: 'aws-s3',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Bucket shape
      'M 20 20 L 80 20 L 75 85 L 25 85 Z',
      // Bucket bands
      'M 22 40 L 78 40',
      'M 23 60 L 77 60',
      // Handle
      'M 35 20 Q 35 8 50 8 Q 65 8 65 20',
    ],
  },

  'aws-ec2': {
    name: 'aws-ec2',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Server box
      'M 15 15 L 85 15 L 85 85 L 15 85 Z',
      // Screen area
      'M 25 25 L 75 25 L 75 60 L 25 60 Z',
      // Status light
      'M 35 72 A 5 5 0 1 1 34.99 72 Z',
      // Power indicator
      'M 55 72 L 70 72',
    ],
  },

  'aws-ecs': {
    name: 'aws-ecs',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Grid of containers
      'M 10 10 L 45 10 L 45 45 L 10 45 Z',
      'M 55 10 L 90 10 L 90 45 L 55 45 Z',
      'M 10 55 L 45 55 L 45 90 L 10 90 Z',
      'M 55 55 L 90 55 L 90 90 L 55 90 Z',
      // Container lines
      'M 15 28 L 40 28',
      'M 60 28 L 85 28',
      'M 15 73 L 40 73',
      'M 60 73 L 85 73',
    ],
  },

  'aws-cloudfront': {
    name: 'aws-cloudfront',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Globe
      'M 50 10 A 40 40 0 1 1 49.99 10 Z',
      // Equator
      'M 10 50 Q 30 35 50 35 Q 70 35 90 50',
      'M 10 50 Q 30 65 50 65 Q 70 65 90 50',
      // Meridian
      'M 50 10 Q 35 30 35 50 Q 35 70 50 90',
      'M 50 10 Q 65 30 65 50 Q 65 70 50 90',
      // Radiating dots (edge locations)
      'M 15 25 A 3 3 0 1 1 14.99 25 Z',
      'M 85 25 A 3 3 0 1 1 84.99 25 Z',
      'M 85 75 A 3 3 0 1 1 84.99 75 Z',
      'M 15 75 A 3 3 0 1 1 14.99 75 Z',
    ],
  },

  'aws-api-gateway': {
    name: 'aws-api-gateway',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Gate columns
      'M 25 15 L 25 85',
      'M 75 15 L 75 85',
      // Gate arch
      'M 25 15 Q 50 0 75 15',
      // Horizontal bars
      'M 25 40 L 75 40',
      'M 25 60 L 75 60',
      // Arrow through
      'M 5 50 L 95 50',
      'M 85 42 L 95 50 L 85 58',
    ],
  },

  'aws-dynamodb': {
    name: 'aws-dynamodb',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Database cylinder
      'M 20 25 Q 20 15 50 15 Q 80 15 80 25',
      'M 20 25 L 20 75',
      'M 80 25 L 80 75',
      'M 20 75 Q 20 85 50 85 Q 80 85 80 75',
      // Top ellipse
      'M 20 25 Q 20 35 50 35 Q 80 35 80 25',
      // Middle line
      'M 20 50 Q 20 60 50 60 Q 80 60 80 50',
    ],
  },

  'aws-rds': {
    name: 'aws-rds',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Database cylinder
      'M 20 25 Q 20 15 50 15 Q 80 15 80 25',
      'M 20 25 L 20 75',
      'M 80 25 L 80 75',
      'M 20 75 Q 20 85 50 85 Q 80 85 80 75',
      'M 20 25 Q 20 35 50 35 Q 80 35 80 25',
      // Sync arrow
      'M 85 40 Q 95 50 85 60',
      'M 83 55 L 85 60 L 90 58',
    ],
  },

  'aws-sqs': {
    name: 'aws-sqs',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Stacked messages/envelopes
      'M 15 25 L 85 25 L 85 55 L 15 55 Z',
      'M 15 25 L 50 42 L 85 25',
      // Second envelope behind
      'M 20 15 L 80 15 L 80 20',
      'M 20 15 L 20 20',
      // Queue arrow
      'M 30 70 L 70 70',
      'M 62 63 L 70 70 L 62 77',
    ],
  },

  'aws-sns': {
    name: 'aws-sns',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Megaphone body
      'M 15 35 L 15 65 L 35 65 L 70 80 L 70 20 L 35 35 Z',
      // Sound waves
      'M 78 35 Q 88 50 78 65',
      'M 85 25 Q 98 50 85 75',
    ],
  },

  'aws-iam': {
    name: 'aws-iam',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Person head
      'M 50 30 A 15 15 0 1 1 49.99 30 Z',
      // Person body
      'M 25 90 Q 25 60 50 55 Q 75 60 75 90',
      // Shield overlay
      'M 60 45 L 85 55 L 85 75 Q 85 90 72 95 Q 60 100 60 95 L 60 45',
      // Check on shield
      'M 67 65 L 73 73 L 82 60',
    ],
  },

  'aws-vpc': {
    name: 'aws-vpc',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Dashed boundary rectangle (outer)
      'M 10 10 L 45 10',
      'M 55 10 L 90 10',
      'M 90 10 L 90 45',
      'M 90 55 L 90 90',
      'M 90 90 L 55 90',
      'M 45 90 L 10 90',
      'M 10 90 L 10 55',
      'M 10 45 L 10 10',
      // Cloud inside
      'M 35 55 Q 30 40 45 38 Q 50 30 60 35 Q 70 32 72 45 Q 78 48 72 55 Z',
    ],
  },

  // === CI/CD TOOLS ===

  'github-actions': {
    name: 'github-actions',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Play button circle
      'M 50 10 A 40 40 0 1 1 49.99 10 Z',
      // Play triangle
      'M 38 30 L 72 50 L 38 70 Z',
      // Gear teeth around (simplified)
      'M 50 2 L 53 10 L 47 10 Z',
      'M 50 98 L 53 90 L 47 90 Z',
      'M 2 50 L 10 53 L 10 47 Z',
      'M 98 50 L 90 53 L 90 47 Z',
    ],
  },

  argocd: {
    name: 'argocd',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Bullseye target
      'M 65 50 A 25 25 0 1 1 64.99 50 Z',
      'M 55 50 A 15 15 0 1 1 54.99 50 Z',
      'M 47 50 A 7 7 0 1 1 46.99 50 Z',
      // Arrow hitting target
      'M 5 10 L 43 48',
      'M 5 10 L 15 12',
      'M 5 10 L 7 20',
    ],
  },

  terraform: {
    name: 'terraform',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Three parallelograms forming T-shape
      'M 38 5 L 62 18 L 62 48 L 38 35 Z',
      'M 38 40 L 62 53 L 62 83 L 38 70 Z',
      'M 65 18 L 89 31 L 89 61 L 65 48 Z',
    ],
  },

  // === MONITORING ===

  prometheus: {
    name: 'prometheus',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Flame/torch shape
      'M 50 8 Q 60 25 55 35 Q 65 30 60 45 Q 70 40 65 55 L 55 55 Q 55 45 50 40 Q 45 45 45 55 L 35 55 Q 30 40 40 45 Q 35 30 45 35 Q 40 25 50 8',
      // Base
      'M 30 60 L 70 60 L 70 70 L 30 70 Z',
      'M 25 72 L 75 72 L 75 82 L 25 82 Z',
      'M 30 84 L 70 84 L 70 94 L 30 94 Z',
    ],
  },

  grafana: {
    name: 'grafana',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Dashboard frame
      'M 10 10 L 90 10 L 90 90 L 10 90 Z',
      // Chart line
      'M 20 65 L 35 45 L 50 55 L 65 30 L 80 40',
      // Grid lines
      'M 10 35 L 90 35',
      'M 10 60 L 90 60',
      'M 35 10 L 35 90',
      'M 60 10 L 60 90',
    ],
  },

  // === DATABASES & INFRA ===

  redis: {
    name: 'redis',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Diamond shape
      'M 50 10 L 90 50 L 50 90 L 10 50 Z',
      // Lightning bolt inside
      'M 55 28 L 42 50 L 55 50 L 45 72',
    ],
  },

  postgresql: {
    name: 'postgresql',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Elephant head (simplified)
      'M 50 15 Q 75 15 80 35 Q 85 55 70 65 L 70 85',
      'M 50 15 Q 25 15 20 35 Q 15 55 30 65 L 30 85',
      // Trunk
      'M 30 85 Q 50 95 70 85',
      // Ear
      'M 75 30 Q 85 25 80 35',
      // Eye
      'M 55 35 A 4 4 0 1 1 54.99 35 Z',
      // Tusk
      'M 38 55 Q 35 65 40 70',
    ],
  },

  mongodb: {
    name: 'mongodb',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Leaf shape
      'M 50 8 Q 30 30 30 55 Q 30 80 50 92 Q 70 80 70 55 Q 70 30 50 8',
      // Leaf vein
      'M 50 20 L 50 85',
    ],
  },

  kafka: {
    name: 'kafka',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Stream lines (parallel flowing)
      'M 10 25 Q 30 15 50 25 Q 70 35 90 25',
      'M 10 45 Q 30 35 50 45 Q 70 55 90 45',
      'M 10 65 Q 30 55 50 65 Q 70 75 90 65',
      // Arrow heads
      'M 82 20 L 90 25 L 82 30',
      'M 82 40 L 90 45 L 82 50',
      'M 82 60 L 90 65 L 82 70',
    ],
  },

  nginx: {
    name: 'nginx',
    viewBox: { width: 100, height: 100 },
    paths: [
      // N shape
      'M 20 80 L 20 20 L 80 80 L 80 20',
      // Box around it
      'M 10 10 L 90 10 L 90 90 L 10 90 Z',
    ],
  },

  // === AI/ML ===

  'neural-network': {
    name: 'neural-network',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Layer 1 nodes
      'M 15 25 A 8 8 0 1 1 14.99 25 Z',
      'M 15 50 A 8 8 0 1 1 14.99 50 Z',
      'M 15 75 A 8 8 0 1 1 14.99 75 Z',
      // Layer 2 nodes
      'M 50 20 A 8 8 0 1 1 49.99 20 Z',
      'M 50 50 A 8 8 0 1 1 49.99 50 Z',
      'M 50 80 A 8 8 0 1 1 49.99 80 Z',
      // Layer 3 nodes
      'M 85 35 A 8 8 0 1 1 84.99 35 Z',
      'M 85 65 A 8 8 0 1 1 84.99 65 Z',
      // Connections L1->L2
      'M 23 25 L 42 20', 'M 23 25 L 42 50', 'M 23 25 L 42 80',
      'M 23 50 L 42 20', 'M 23 50 L 42 50', 'M 23 50 L 42 80',
      'M 23 75 L 42 20', 'M 23 75 L 42 50', 'M 23 75 L 42 80',
      // Connections L2->L3
      'M 58 20 L 77 35', 'M 58 20 L 77 65',
      'M 58 50 L 77 35', 'M 58 50 L 77 65',
      'M 58 80 L 77 35', 'M 58 80 L 77 65',
    ],
  },

  llm: {
    name: 'llm',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Brain/core circle
      'M 50 25 A 25 25 0 1 1 49.99 25 Z',
      // Radiating connections
      'M 50 25 L 50 5',
      'M 73 35 L 90 20',
      'M 75 50 L 95 50',
      'M 73 65 L 90 80',
      'M 50 75 L 50 95',
      'M 27 65 L 10 80',
      'M 25 50 L 5 50',
      'M 27 35 L 10 20',
      // Small endpoint dots
      'M 50 5 A 3 3 0 1 1 49.99 5 Z',
      'M 90 20 A 3 3 0 1 1 89.99 20 Z',
      'M 95 50 A 3 3 0 1 1 94.99 50 Z',
      'M 90 80 A 3 3 0 1 1 89.99 80 Z',
      'M 50 95 A 3 3 0 1 1 49.99 95 Z',
      'M 10 80 A 3 3 0 1 1 9.99 80 Z',
      'M 5 50 A 3 3 0 1 1 4.99 50 Z',
      'M 10 20 A 3 3 0 1 1 9.99 20 Z',
    ],
  },

  agent: {
    name: 'agent',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Robot head
      'M 25 25 L 75 25 L 75 55 L 25 55 Z',
      // Antenna
      'M 50 25 L 50 10',
      'M 50 10 A 5 5 0 1 1 49.99 10 Z',
      // Eyes
      'M 38 38 A 5 5 0 1 1 37.99 38 Z',
      'M 62 38 A 5 5 0 1 1 61.99 38 Z',
      // Mouth
      'M 38 48 L 62 48',
      // Body
      'M 30 58 L 70 58 L 70 85 L 30 85 Z',
      // Arms
      'M 30 65 L 15 75',
      'M 70 65 L 85 75',
    ],
  },

  // === GENERIC ===

  cloud: {
    name: 'cloud',
    viewBox: { width: 100, height: 80 },
    paths: [
      'M 20 55 Q 5 55 5 42 Q 5 30 18 28 Q 20 15 35 12 Q 50 8 58 18 Q 65 10 78 15 Q 90 20 90 35 Q 95 38 95 45 Q 95 55 82 55 Z',
    ],
  },

  server: {
    name: 'server',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Rack
      'M 20 10 L 80 10 L 80 90 L 20 90 Z',
      // Shelves
      'M 20 35 L 80 35',
      'M 20 60 L 80 60',
      // LEDs
      'M 30 22 A 3 3 0 1 1 29.99 22 Z',
      'M 30 47 A 3 3 0 1 1 29.99 47 Z',
      'M 30 72 A 3 3 0 1 1 29.99 72 Z',
      // Drive slots
      'M 45 17 L 70 17 L 70 28 L 45 28 Z',
      'M 45 42 L 70 42 L 70 53 L 45 53 Z',
    ],
  },

  database: {
    name: 'database',
    viewBox: { width: 100, height: 100 },
    paths: [
      'M 20 25 Q 20 15 50 15 Q 80 15 80 25',
      'M 20 25 L 20 75',
      'M 80 25 L 80 75',
      'M 20 75 Q 20 85 50 85 Q 80 85 80 75',
      'M 20 25 Q 20 35 50 35 Q 80 35 80 25',
    ],
  },

  container: {
    name: 'container',
    viewBox: { width: 100, height: 100 },
    paths: [
      'M 15 15 L 85 15 L 85 85 L 15 85 Z',
      'M 15 35 L 85 35',
      'M 15 55 L 85 55',
      'M 15 75 L 85 75',
    ],
  },

  lock: {
    name: 'lock',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Lock body
      'M 20 45 L 80 45 L 80 90 L 20 90 Z',
      // Shackle
      'M 30 45 L 30 30 Q 30 10 50 10 Q 70 10 70 30 L 70 45',
      // Keyhole
      'M 50 62 A 7 7 0 1 1 49.99 62 Z',
      'M 47 68 L 53 68 L 52 80 L 48 80 Z',
    ],
  },

  check: {
    name: 'check',
    viewBox: { width: 100, height: 100 },
    paths: [
      'M 50 10 A 40 40 0 1 1 49.99 10 Z',
      'M 28 50 L 43 65 L 72 35',
    ],
  },

  'arrow-right': {
    name: 'arrow-right',
    viewBox: { width: 100, height: 60 },
    paths: [
      'M 10 30 L 75 30',
      'M 65 15 L 85 30 L 65 45',
    ],
  },

  'arrow-down': {
    name: 'arrow-down',
    viewBox: { width: 60, height: 100 },
    paths: [
      'M 30 10 L 30 75',
      'M 15 65 L 30 85 L 45 65',
    ],
  },

  user: {
    name: 'user',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Head
      'M 50 35 A 15 15 0 1 1 49.99 35 Z',
      // Body
      'M 20 90 Q 20 60 50 55 Q 80 60 80 90',
    ],
  },

  globe: {
    name: 'globe',
    viewBox: { width: 100, height: 100 },
    paths: [
      'M 50 10 A 40 40 0 1 1 49.99 10 Z',
      // Horizontal line
      'M 10 50 L 90 50',
      // Vertical meridian
      'M 50 10 Q 30 30 30 50 Q 30 70 50 90',
      'M 50 10 Q 70 30 70 50 Q 70 70 50 90',
    ],
  },

  gear: {
    name: 'gear',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Inner circle
      'M 50 30 A 20 20 0 1 1 49.99 30 Z',
      // Gear teeth
      'M 46 10 L 54 10 L 56 20 L 44 20 Z',
      'M 46 90 L 54 90 L 56 80 L 44 80 Z',
      'M 10 46 L 10 54 L 20 56 L 20 44 Z',
      'M 90 46 L 90 54 L 80 56 L 80 44 Z',
      'M 22 18 L 28 24 L 20 32 L 14 26 Z',
      'M 78 18 L 72 24 L 80 32 L 86 26 Z',
      'M 22 82 L 28 76 L 20 68 L 14 74 Z',
      'M 78 82 L 72 76 L 80 68 L 86 74 Z',
    ],
  },

  lightning: {
    name: 'lightning',
    viewBox: { width: 100, height: 100 },
    paths: [
      'M 55 5 L 25 50 L 48 50 L 40 95 L 75 45 L 52 45 Z',
    ],
  },

  // === AWS SERVICES (EXTENDED) ===

  'aws-eks': {
    name: 'aws-eks',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Rounded square frame
      'M 15 10 L 85 10 Q 90 10 90 15 L 90 85 Q 90 90 85 90 L 15 90 Q 10 90 10 85 L 10 15 Q 10 10 15 10',
      // Kubernetes wheel outer circle
      'M 50 22 A 28 28 0 1 1 49.99 22 Z',
      // Inner circle
      'M 50 35 A 15 15 0 1 1 49.99 35 Z',
      // Spokes (7)
      'M 50 22 L 50 35',
      'M 75 35 L 64 40',
      'M 78 55 L 65 53',
      'M 67 77 L 59 66',
      'M 33 77 L 41 66',
      'M 22 55 L 35 53',
      'M 25 35 L 36 40',
    ],
  },

  'aws-fargate': {
    name: 'aws-fargate',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Rocket body
      'M 50 8 Q 38 20 38 45 L 38 65 L 62 65 L 62 45 Q 62 20 50 8',
      // Nose cone tip
      'M 50 8 L 50 20',
      // Left fin
      'M 38 55 L 25 72 L 38 65',
      // Right fin
      'M 62 55 L 75 72 L 62 65',
      // Exhaust flames
      'M 42 65 L 38 80 L 46 72 L 50 85 L 54 72 L 62 80 L 58 65',
      // Window/porthole
      'M 50 35 A 5 5 0 1 1 49.99 35 Z',
      // Container lines on body
      'M 38 45 L 62 45',
      'M 38 55 L 62 55',
    ],
  },

  'aws-step-functions': {
    name: 'aws-step-functions',
    viewBox: { width: 100, height: 100 },
    paths: [
      // State box 1
      'M 10 10 L 40 10 L 40 30 L 10 30 Z',
      // State box 2
      'M 35 40 L 65 40 L 65 60 L 35 60 Z',
      // State box 3
      'M 60 70 L 90 70 L 90 90 L 60 90 Z',
      // Arrow 1→2
      'M 25 30 L 25 38 L 50 38 L 50 40',
      'M 46 36 L 50 40 L 54 36',
      // Arrow 2→3
      'M 50 60 L 50 68 L 75 68 L 75 70',
      'M 71 66 L 75 70 L 79 66',
    ],
  },

  'aws-eventbridge': {
    name: 'aws-eventbridge',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Event bus (horizontal line)
      'M 10 50 L 90 50',
      // Input arrow from left
      'M 10 20 L 35 20 L 35 50',
      'M 31 46 L 35 50 L 39 46',
      // Branch arrow top-right
      'M 65 50 L 65 20 L 90 20',
      'M 85 16 L 90 20 L 85 24',
      // Branch arrow mid-right
      'M 75 50 L 75 50 L 90 50',
      // Branch arrow bottom-right
      'M 55 50 L 55 80 L 90 80',
      'M 85 76 L 90 80 L 85 84',
      // Event dot on bus
      'M 35 50 A 4 4 0 1 1 34.99 50 Z',
    ],
  },

  'aws-kinesis': {
    name: 'aws-kinesis',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Stream line 1 (top)
      'M 10 25 Q 30 15 50 25 Q 70 35 90 25',
      // Stream line 2 (middle)
      'M 10 50 Q 30 40 50 50 Q 70 60 90 50',
      // Stream line 3 (bottom)
      'M 10 75 Q 30 65 50 75 Q 70 85 90 75',
      // Arrow heads
      'M 83 20 L 90 25 L 83 30',
      'M 83 45 L 90 50 L 83 55',
      'M 83 70 L 90 75 L 83 80',
    ],
  },

  'aws-bedrock': {
    name: 'aws-bedrock',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Rock/foundation base
      'M 10 65 L 25 55 L 50 50 L 75 55 L 90 65 L 85 90 L 15 90 Z',
      // Rock texture lines
      'M 30 70 L 45 65',
      'M 55 75 L 70 68',
      // Brain outline on top
      'M 35 45 Q 35 20 50 18 Q 65 16 68 30 Q 75 28 72 40 Q 78 42 72 48 Q 68 52 55 50 Q 42 52 35 45',
      // Brain folds
      'M 45 25 Q 50 35 55 28',
      'M 50 35 Q 55 42 60 36',
    ],
  },

  'aws-sagemaker': {
    name: 'aws-sagemaker',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Flask/beaker body
      'M 35 10 L 65 10',
      'M 40 10 L 40 30 L 20 70 L 20 85 L 80 85 L 80 70 L 60 30 L 60 10',
      // Flask rim
      'M 20 85 Q 50 95 80 85',
      // Neural nodes inside flask
      'M 40 55 A 5 5 0 1 1 39.99 55 Z',
      'M 60 55 A 5 5 0 1 1 59.99 55 Z',
      'M 50 72 A 5 5 0 1 1 49.99 72 Z',
      // Connections between nodes
      'M 44 58 L 55 69',
      'M 56 58 L 52 68',
    ],
  },

  'aws-codepipeline': {
    name: 'aws-codepipeline',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Pipeline circle 1
      'M 15 50 A 10 10 0 1 1 14.99 50 Z',
      // Pipeline circle 2
      'M 50 50 A 10 10 0 1 1 49.99 50 Z',
      // Pipeline circle 3
      'M 85 50 A 10 10 0 1 1 84.99 50 Z',
      // Arrow 1→2
      'M 25 50 L 40 50',
      'M 36 46 L 40 50 L 36 54',
      // Arrow 2→3
      'M 60 50 L 75 50',
      'M 71 46 L 75 50 L 71 54',
      // Status dots (green)
      'M 15 35 A 3 3 0 1 1 14.99 35 Z',
      'M 50 35 A 3 3 0 1 1 49.99 35 Z',
    ],
  },

  'aws-ecr': {
    name: 'aws-ecr',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Registry shelf (outer frame)
      'M 10 10 L 90 10 L 90 90 L 10 90 Z',
      // Shelf dividers
      'M 10 50 L 90 50',
      // Container box (top shelf)
      'M 25 18 L 55 18 L 55 42 L 25 42 Z',
      // Container lines
      'M 25 28 L 55 28',
      'M 25 35 L 55 35',
      // Container box (bottom shelf)
      'M 35 58 L 65 58 L 65 82 L 35 82 Z',
      'M 35 68 L 65 68',
      'M 35 75 L 65 75',
    ],
  },

  'aws-elb': {
    name: 'aws-elb',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Input node (left)
      'M 15 50 A 10 10 0 1 1 14.99 50 Z',
      // Output node top
      'M 85 20 A 8 8 0 1 1 84.99 20 Z',
      // Output node middle
      'M 85 50 A 8 8 0 1 1 84.99 50 Z',
      // Output node bottom
      'M 85 80 A 8 8 0 1 1 84.99 80 Z',
      // Split lines
      'M 25 50 L 50 50 L 77 20',
      'M 50 50 L 77 50',
      'M 50 50 L 77 80',
      // Arrow tips
      'M 73 16 L 77 20 L 73 24',
      'M 73 46 L 77 50 L 73 54',
      'M 73 76 L 77 80 L 73 84',
    ],
  },

  'aws-route53': {
    name: 'aws-route53',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Globe circle
      'M 50 10 A 40 40 0 1 1 49.99 10 Z',
      // Horizontal equator
      'M 10 50 L 90 50',
      // Vertical meridian
      'M 50 10 Q 35 30 35 50 Q 35 70 50 90',
      'M 50 10 Q 65 30 65 50 Q 65 70 50 90',
      // DNS routing arrow
      'M 20 30 L 45 42',
      'M 41 38 L 45 42 L 41 46',
      // "53" text approximation - two short lines
      'M 55 60 L 65 60 L 65 68 L 55 68 L 55 76 L 65 76',
    ],
  },

  'aws-secrets-manager': {
    name: 'aws-secrets-manager',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Vault/safe body
      'M 15 20 L 85 20 L 85 90 L 15 90 Z',
      // Vault door frame
      'M 20 25 L 80 25 L 80 85 L 20 85 Z',
      // Vault handle (circle)
      'M 65 55 A 10 10 0 1 1 64.99 55 Z',
      // Key inside
      'M 35 50 A 8 8 0 1 1 34.99 50 Z',
      // Key shaft
      'M 43 50 L 60 50',
      // Key teeth
      'M 52 50 L 52 56',
      'M 56 50 L 56 56',
    ],
  },

  'aws-kms': {
    name: 'aws-kms',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Shield outline
      'M 50 8 L 85 25 L 85 55 Q 85 85 50 95 Q 15 85 15 55 L 15 25 Z',
      // Key head (circle)
      'M 45 40 A 10 10 0 1 1 44.99 40 Z',
      // Key shaft
      'M 55 40 L 72 40',
      // Key teeth
      'M 62 40 L 62 48',
      'M 67 40 L 67 48',
      'M 72 40 L 72 48',
    ],
  },

  'aws-cognito': {
    name: 'aws-cognito',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Person head
      'M 40 30 A 12 12 0 1 1 39.99 30 Z',
      // Person body
      'M 18 85 Q 18 60 40 55 Q 55 60 55 72',
      // Lock/badge overlay
      'M 58 48 L 82 48 L 82 80 L 58 80 Z',
      // Lock shackle
      'M 63 48 L 63 38 Q 63 28 70 28 Q 77 28 77 38 L 77 48',
      // Keyhole
      'M 70 60 A 4 4 0 1 1 69.99 60 Z',
      'M 68 64 L 72 64 L 71 72 L 69 72 Z',
    ],
  },

  'aws-athena': {
    name: 'aws-athena',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Magnifying glass circle
      'M 45 15 A 22 22 0 1 1 44.99 15 Z',
      // Magnifying glass handle
      'M 60 52 L 82 74',
      'M 78 70 L 86 78',
      // Table/grid underneath
      'M 10 65 L 70 65 L 70 92 L 10 92 Z',
      'M 10 75 L 70 75',
      'M 10 85 L 70 85',
      'M 30 65 L 30 92',
      'M 50 65 L 50 92',
    ],
  },

  'aws-glue': {
    name: 'aws-glue',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Left endpoint (database shape)
      'M 5 30 Q 5 20 15 20 Q 25 20 25 30',
      'M 5 30 L 5 50',
      'M 25 30 L 25 50',
      'M 5 50 Q 5 60 15 60 Q 25 60 25 50',
      // Right endpoint (database shape)
      'M 75 30 Q 75 20 85 20 Q 95 20 95 30',
      'M 75 30 L 75 50',
      'M 95 30 L 95 50',
      'M 75 50 Q 75 60 85 60 Q 95 60 95 50',
      // Funnel/pipe connecting them
      'M 25 35 L 40 42 L 60 42 L 75 35',
      'M 25 48 L 40 48 L 60 48 L 75 48',
      // Glue drip
      'M 50 48 L 50 78 Q 48 88 50 90 Q 52 88 50 78',
    ],
  },

  'aws-redshift': {
    name: 'aws-redshift',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Bottom layer (widest)
      'M 15 70 L 85 70 L 80 88 L 20 88 Z',
      // Middle layer
      'M 20 50 L 80 50 L 78 68 L 22 68 Z',
      // Top layer (narrowest)
      'M 25 30 L 75 30 L 73 48 L 27 48 Z',
      // Top lid
      'M 25 30 Q 50 22 75 30',
      // Data lines on layers
      'M 30 38 L 55 38',
      'M 28 58 L 60 58',
      'M 25 78 L 65 78',
    ],
  },

  'aws-elasticache': {
    name: 'aws-elasticache',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Diamond/cache shape
      'M 50 15 L 85 50 L 50 85 L 15 50 Z',
      // Lightning bolt inside
      'M 55 30 L 42 50 L 53 50 L 45 70',
      // Speed lines left
      'M 5 35 L 15 40',
      'M 5 50 L 12 50',
      'M 5 65 L 15 60',
    ],
  },

  'aws-cloudwatch': {
    name: 'aws-cloudwatch',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Eye shape (outer)
      'M 5 50 Q 25 15 50 15 Q 75 15 95 50 Q 75 85 50 85 Q 25 85 5 50',
      // Iris circle
      'M 50 30 A 20 20 0 1 1 49.99 30 Z',
      // Pupil
      'M 50 40 A 10 10 0 1 1 49.99 40 Z',
      // Clock hands inside pupil
      'M 50 50 L 50 42',
      'M 50 50 L 57 50',
      // Clock dot
      'M 50 50 A 2 2 0 1 1 49.99 50 Z',
    ],
  },

  'aws-cloudformation': {
    name: 'aws-cloudformation',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Template/stack layers
      'M 20 20 L 80 20 L 80 40 L 20 40 Z',
      'M 18 42 L 82 42 L 82 62 L 18 62 Z',
      'M 16 64 L 84 64 L 84 84 L 16 84 Z',
      // Template brackets on top layer
      'M 30 25 L 25 30 L 30 35',
      'M 70 25 L 75 30 L 70 35',
      // Dots connecting layers
      'M 50 40 L 50 42',
      'M 50 62 L 50 64',
    ],
  },

  // === AZURE ===

  azure: {
    name: 'azure',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Azure logo: angular swoosh/parallelogram
      'M 20 80 L 42 20 L 58 20 L 48 52 L 80 52 L 38 80 Z',
      // Secondary highlight stroke
      'M 48 52 L 58 20',
    ],
  },

  'azure-devops': {
    name: 'azure-devops',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Infinity loop (DevOps symbol)
      'M 50 40 Q 30 20 15 40 Q 0 60 15 65 Q 30 70 50 50',
      'M 50 50 Q 70 30 85 35 Q 100 40 85 60 Q 70 80 50 60',
      // Left loop inner
      'M 50 60 Q 35 75 20 60 Q 10 50 25 42',
      // Right loop inner
      'M 50 40 Q 65 25 80 42 Q 90 55 75 62',
    ],
  },

  'azure-functions': {
    name: 'azure-functions',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Bracket shape (left)
      'M 25 10 L 15 10 L 15 90 L 25 90',
      // Bracket shape (right)
      'M 75 10 L 85 10 L 85 90 L 75 90',
      // Lightning bolt inside
      'M 58 18 L 35 50 L 52 50 L 42 82',
      // Small function dot
      'M 50 50 A 3 3 0 1 1 49.99 50 Z',
    ],
  },

  'azure-aks': {
    name: 'azure-aks',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Azure frame (rounded rectangle)
      'M 15 10 L 85 10 Q 92 10 92 17 L 92 83 Q 92 90 85 90 L 15 90 Q 8 90 8 83 L 8 17 Q 8 10 15 10',
      // K8s wheel outer
      'M 50 22 A 28 28 0 1 1 49.99 22 Z',
      // K8s wheel inner
      'M 50 35 A 15 15 0 1 1 49.99 35 Z',
      // Spokes
      'M 50 22 L 50 35',
      'M 75 35 L 64 40',
      'M 78 55 L 65 53',
      'M 67 77 L 59 66',
      'M 33 77 L 41 66',
      'M 22 55 L 35 53',
      'M 25 35 L 36 40',
    ],
  },

  'azure-cosmos-db': {
    name: 'azure-cosmos-db',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Core/nucleus
      'M 50 45 A 8 8 0 1 1 49.99 45 Z',
      // Orbital ring 1 (horizontal ellipse)
      'M 10 50 Q 10 30 50 30 Q 90 30 90 50 Q 90 70 50 70 Q 10 70 10 50',
      // Orbital ring 2 (tilted up-left to down-right)
      'M 25 15 Q 15 25 30 50 Q 45 75 65 80 Q 85 85 75 70 Q 65 55 50 45',
      // Orbital ring 3 (tilted up-right to down-left)
      'M 75 15 Q 85 25 70 50 Q 55 75 35 80 Q 15 85 25 70 Q 35 55 50 45',
      // Electron dots
      'M 12 50 A 3 3 0 1 1 11.99 50 Z',
      'M 65 80 A 3 3 0 1 1 64.99 80 Z',
      'M 75 18 A 3 3 0 1 1 74.99 18 Z',
    ],
  },

  'azure-blob': {
    name: 'azure-blob',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Blob/amorphous cloud shape
      'M 30 70 Q 10 70 10 55 Q 10 40 25 38 Q 22 20 40 15 Q 55 10 65 22 Q 75 15 85 28 Q 95 38 88 52 Q 95 62 85 72 Q 75 82 60 78 Q 45 82 30 70',
      // Container lines inside
      'M 30 45 L 65 45',
      'M 28 55 L 68 55',
      'M 30 65 L 62 65',
    ],
  },

  'azure-ad': {
    name: 'azure-ad',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Shield outline
      'M 50 8 L 88 25 L 88 55 Q 88 82 50 95 Q 12 82 12 55 L 12 25 Z',
      // Person head inside
      'M 50 35 A 10 10 0 1 1 49.99 35 Z',
      // Person body inside
      'M 32 75 Q 32 58 50 52 Q 68 58 68 75',
    ],
  },

  'azure-pipelines': {
    name: 'azure-pipelines',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Rocket body
      'M 50 8 Q 40 18 40 35 L 40 55 L 60 55 L 60 35 Q 60 18 50 8',
      // Left fin
      'M 40 48 L 28 62 L 40 55',
      // Right fin
      'M 60 48 L 72 62 L 60 55',
      // Porthole
      'M 50 30 A 5 5 0 1 1 49.99 30 Z',
      // Pipeline trail (dashed)
      'M 50 55 L 50 68',
      'M 50 72 L 50 80',
      'M 50 84 L 50 92',
    ],
  },

  // === GCP ===

  gcp: {
    name: 'gcp',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Hexagon
      'M 50 5 L 90 27 L 90 73 L 50 95 L 10 73 L 10 27 Z',
      // Inner smaller hexagon
      'M 50 25 L 72 38 L 72 62 L 50 75 L 28 62 L 28 38 Z',
    ],
  },

  'gcp-cloud-run': {
    name: 'gcp-cloud-run',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Container box
      'M 15 15 L 70 15 L 70 85 L 15 85 Z',
      // Container horizontal lines
      'M 15 35 L 70 35',
      'M 15 55 L 70 55',
      'M 15 75 L 70 75',
      // Play arrow (run)
      'M 60 38 L 90 55 L 60 72 Z',
    ],
  },

  'gcp-bigquery': {
    name: 'gcp-bigquery',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Database cylinder
      'M 15 30 Q 15 20 40 20 Q 65 20 65 30',
      'M 15 30 L 15 70',
      'M 65 30 L 65 70',
      'M 15 70 Q 15 80 40 80 Q 65 80 65 70',
      'M 15 30 Q 15 40 40 40 Q 65 40 65 30',
      // Magnifying glass
      'M 68 55 A 15 15 0 1 1 67.99 55 Z',
      // Magnifying glass handle
      'M 80 65 L 92 78',
    ],
  },

  'gcp-gke': {
    name: 'gcp-gke',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Hexagon frame
      'M 50 5 L 90 27 L 90 73 L 50 95 L 10 73 L 10 27 Z',
      // K8s wheel outer
      'M 50 22 A 28 28 0 1 1 49.99 22 Z',
      // K8s wheel inner
      'M 50 35 A 15 15 0 1 1 49.99 35 Z',
      // Spokes
      'M 50 22 L 50 35',
      'M 75 35 L 64 40',
      'M 78 55 L 65 53',
      'M 67 77 L 59 66',
      'M 33 77 L 41 66',
      'M 22 55 L 35 53',
      'M 25 35 L 36 40',
    ],
  },

  'gcp-cloud-functions': {
    name: 'gcp-cloud-functions',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Cloud outline
      'M 20 65 Q 5 65 5 50 Q 5 38 18 35 Q 20 20 38 15 Q 55 10 62 22 Q 70 15 82 20 Q 92 25 92 40 Q 98 44 95 52 Q 95 65 80 65 Z',
      // Lightning bolt inside cloud
      'M 55 28 L 40 48 L 52 48 L 43 65',
    ],
  },

  'gcp-pubsub': {
    name: 'gcp-pubsub',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Central hub node
      'M 50 50 A 10 10 0 1 1 49.99 50 Z',
      // Radiating nodes
      'M 50 10 A 6 6 0 1 1 49.99 10 Z',
      'M 88 30 A 6 6 0 1 1 87.99 30 Z',
      'M 88 70 A 6 6 0 1 1 87.99 70 Z',
      'M 50 90 A 6 6 0 1 1 49.99 90 Z',
      'M 12 70 A 6 6 0 1 1 11.99 70 Z',
      'M 12 30 A 6 6 0 1 1 11.99 30 Z',
      // Connecting lines from center to outer nodes
      'M 50 40 L 50 16',
      'M 58 44 L 82 32',
      'M 58 56 L 82 68',
      'M 50 60 L 50 84',
      'M 42 56 L 18 68',
      'M 42 44 L 18 32',
    ],
  },

  'gcp-cloud-storage': {
    name: 'gcp-cloud-storage',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Cloud outline (top)
      'M 20 50 Q 5 50 5 38 Q 5 25 18 23 Q 22 10 38 8 Q 55 5 62 16 Q 70 10 82 14 Q 92 18 92 32 Q 98 35 95 42 Q 95 50 80 50 Z',
      // Bucket/cylinder inside (lower)
      'M 25 55 Q 25 50 50 50 Q 75 50 75 55',
      'M 25 55 L 25 85',
      'M 75 55 L 75 85',
      'M 25 85 Q 25 92 50 92 Q 75 92 75 85',
      'M 25 55 Q 25 62 50 62 Q 75 62 75 55',
      // Band
      'M 25 72 Q 25 78 50 78 Q 75 78 75 72',
    ],
  },

  'gcp-vertex-ai': {
    name: 'gcp-vertex-ai',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Triangle/vertex frame
      'M 50 5 L 92 90 L 8 90 Z',
      // Neural network nodes inside
      'M 50 30 A 5 5 0 1 1 49.99 30 Z',
      'M 35 58 A 5 5 0 1 1 34.99 58 Z',
      'M 65 58 A 5 5 0 1 1 64.99 58 Z',
      'M 50 78 A 5 5 0 1 1 49.99 78 Z',
      // Connections
      'M 48 35 L 37 53',
      'M 52 35 L 63 53',
      'M 38 63 L 47 73',
      'M 62 63 L 53 73',
    ],
  },

  // === OTHER CLOUD & CDN ===

  cloudflare: {
    name: 'cloudflare',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Shield shape
      'M 50 8 L 88 25 L 88 58 Q 88 85 50 95 Q 12 85 12 58 L 12 25 Z',
      // Radiating lines (sun/firewall)
      'M 50 30 L 50 18',
      'M 65 35 L 75 22',
      'M 72 50 L 82 50',
      'M 65 65 L 75 78',
      'M 50 70 L 50 82',
      'M 35 65 L 25 78',
      'M 28 50 L 18 50',
      'M 35 35 L 25 22',
      // Inner core
      'M 50 40 A 10 10 0 1 1 49.99 40 Z',
    ],
  },

  digitalocean: {
    name: 'digitalocean',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Droplet shape
      'M 50 5 Q 30 35 20 55 Q 10 75 25 88 Q 40 100 50 95 Q 60 100 75 88 Q 90 75 80 55 Q 70 35 50 5',
      // Highlight/reflection
      'M 40 55 Q 38 45 45 38',
    ],
  },

  vercel: {
    name: 'vercel',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Triangle pointing up (Vercel logo)
      'M 50 10 L 90 85 L 10 85 Z',
    ],
  },

  netlify: {
    name: 'netlify',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Diamond/gem shape
      'M 50 5 L 92 50 L 50 95 L 8 50 Z',
      // Inner diamond facet lines
      'M 50 5 L 50 95',
      'M 8 50 L 92 50',
      // Top facets
      'M 50 5 L 30 35 L 8 50',
      'M 50 5 L 70 35 L 92 50',
    ],
  },

  // === DATA ENGINEERING ===

  spark: {
    name: 'spark',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Diamond/star center shape
      'M 50 15 L 60 40 L 85 50 L 60 60 L 50 85 L 40 60 L 15 50 L 40 40 Z',
      // Top-right radiating line
      'M 62 38 L 80 20',
      // Top-left radiating line
      'M 38 38 L 20 20',
      // Bottom-right radiating line
      'M 62 62 L 80 80',
      // Bottom-left radiating line
      'M 38 62 L 20 80',
      // Small sparkle top
      'M 50 5 L 52 12 L 48 12 Z',
      // Small sparkle bottom
      'M 50 95 L 52 88 L 48 88 Z',
    ],
  },

  airflow: {
    name: 'airflow',
    viewBox: { width: 100, height: 100 },
    paths: [
      // DAG node 1 (left)
      'M 10 45 A 10 10 0 1 1 9.99 45 Z',
      // DAG node 2 (center-top)
      'M 50 25 A 10 10 0 1 1 49.99 25 Z',
      // DAG node 3 (center-bottom)
      'M 50 65 A 10 10 0 1 1 49.99 65 Z',
      // DAG node 4 (right)
      'M 90 45 A 10 10 0 1 1 89.99 45 Z',
      // Edge: node1 -> node2
      'M 20 40 L 40 28',
      // Edge: node1 -> node3
      'M 20 50 L 40 62',
      // Edge: node2 -> node4
      'M 60 28 L 80 42',
      // Edge: node3 -> node4
      'M 60 62 L 80 48',
      // Arrowhead on edge to node4 (top)
      'M 75 40 L 80 42 L 76 46',
      // Arrowhead on edge to node4 (bottom)
      'M 75 50 L 80 48 L 76 44',
    ],
  },

  dbt: {
    name: 'dbt',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Wrench head (hexagonal opening)
      'M 30 20 L 50 10 L 70 20 L 70 40 L 50 50 L 30 40 Z',
      // Wrench handle
      'M 50 50 L 50 90',
      // Handle grip lines
      'M 42 75 L 58 75',
      'M 42 82 L 58 82',
      // Inner hexagon hole
      'M 42 25 L 50 20 L 58 25 L 58 35 L 50 40 L 42 35 Z',
      // Transform arrow (in -> out)
      'M 15 30 L 30 30',
      'M 70 30 L 85 30',
      'M 80 25 L 85 30 L 80 35',
    ],
  },

  snowflake: {
    name: 'snowflake',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Vertical arm
      'M 50 5 L 50 95',
      // Top-right to bottom-left arm
      'M 89 27 L 11 73',
      // Top-left to bottom-right arm
      'M 11 27 L 89 73',
      // Top branch left
      'M 50 20 L 40 12',
      // Top branch right
      'M 50 20 L 60 12',
      // Bottom branch left
      'M 50 80 L 40 88',
      // Bottom branch right
      'M 50 80 L 60 88',
      // Upper-right branch
      'M 70 38 L 78 32',
      // Upper-right branch 2
      'M 70 38 L 76 46',
      // Lower-left branch
      'M 30 62 L 22 68',
      // Lower-left branch 2
      'M 30 62 L 24 54',
    ],
  },

  databricks: {
    name: 'databricks',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Top brick row
      'M 15 10 L 48 10 L 48 30 L 15 30 Z',
      'M 52 10 L 85 10 L 85 30 L 52 30 Z',
      // Middle brick row (offset)
      'M 10 35 L 35 35 L 35 55 L 10 55 Z',
      'M 39 35 L 64 35 L 64 55 L 39 55 Z',
      'M 68 35 L 90 35 L 90 55 L 68 55 Z',
      // Bottom brick row
      'M 15 60 L 48 60 L 48 80 L 15 80 Z',
      'M 52 60 L 85 60 L 85 80 L 52 80 Z',
    ],
  },

  iceberg: {
    name: 'iceberg',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Water line
      'M 5 45 L 95 45',
      // Tip above water (small triangle)
      'M 40 45 L 50 18 L 60 45',
      // Underwater mass (large jagged shape)
      'M 25 45 L 20 60 L 28 70 L 22 80 L 35 92 L 50 88 L 65 92 L 78 80 L 72 70 L 80 60 L 75 45',
      // Wave line left
      'M 5 45 Q 12 40 20 45 Q 28 50 35 45',
      // Wave line right
      'M 65 45 Q 72 40 80 45 Q 88 50 95 45',
    ],
  },

  flink: {
    name: 'flink',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Streaming arrow body (wide flowing shape)
      'M 10 35 Q 30 20 50 35 Q 70 50 90 35',
      'M 10 55 Q 30 40 50 55 Q 70 70 90 55',
      // Connect top and bottom at left
      'M 10 35 L 10 55',
      // Arrowhead at right
      'M 85 30 L 95 45 L 85 60',
      // Inner stream line
      'M 20 45 Q 40 35 60 45 Q 75 52 85 45',
    ],
  },

  presto: {
    name: 'presto',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Magnifying glass circle
      'M 55 40 A 25 25 0 1 1 54.99 40 Z',
      // Magnifying glass handle
      'M 40 58 L 18 80',
      'M 18 80 L 25 82',
      'M 18 80 L 20 73',
      // Table grid under glass
      'M 42 28 L 68 28',
      'M 42 38 L 68 38',
      'M 42 48 L 68 48',
      'M 48 22 L 48 52',
      'M 58 22 L 58 52',
    ],
  },

  trino: {
    name: 'trino',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Rabbit head (oval)
      'M 50 45 A 22 20 0 1 1 49.99 45 Z',
      // Left ear
      'M 35 30 Q 28 8 35 5 Q 42 8 38 28',
      // Right ear
      'M 65 30 Q 58 8 65 5 Q 72 8 62 28',
      // Left eye
      'M 42 40 A 3 3 0 1 1 41.99 40 Z',
      // Right eye
      'M 58 40 A 3 3 0 1 1 57.99 40 Z',
      // Nose
      'M 50 48 A 2 2 0 1 1 49.99 48 Z',
      // Body
      'M 35 60 Q 35 85 50 90 Q 65 85 65 60',
    ],
  },

  'delta-lake': {
    name: 'delta-lake',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Delta triangle
      'M 50 10 L 80 65 L 20 65 Z',
      // Inner triangle cutout (hollow delta)
      'M 50 28 L 68 58 L 32 58 Z',
      // Lake wave lines
      'M 10 75 Q 25 68 40 75 Q 55 82 70 75 Q 85 68 95 75',
      'M 10 85 Q 25 78 40 85 Q 55 92 70 85 Q 85 78 95 85',
      // Delta top accent dot
      'M 50 10 A 3 3 0 1 1 49.99 10 Z',
    ],
  },

  // === VERSION CONTROL & COLLABORATION ===

  git: {
    name: 'git',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Main branch line (vertical)
      'M 35 10 L 35 90',
      // Branch line
      'M 35 35 L 65 55',
      // Branch continues down
      'M 65 55 L 65 90',
      // Merge line
      'M 65 55 Q 65 75 35 75',
      // Commit dot 1 (main, top)
      'M 35 25 A 6 6 0 1 1 34.99 25 Z',
      // Commit dot 2 (main, mid)
      'M 35 50 A 6 6 0 1 1 34.99 50 Z',
      // Commit dot 3 (branch)
      'M 65 55 A 6 6 0 1 1 64.99 55 Z',
      // Commit dot 4 (main, bottom merge)
      'M 35 75 A 6 6 0 1 1 34.99 75 Z',
    ],
  },

  github: {
    name: 'github',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Head circle
      'M 50 15 A 30 30 0 1 1 49.99 15 Z',
      // Tentacle arm 1 (bottom-left)
      'M 28 62 Q 15 75 10 90',
      // Tentacle arm 2 (bottom-right)
      'M 72 62 Q 85 75 90 90',
      // Tentacle arm 3 (lower curve left)
      'M 35 70 Q 30 82 38 88',
      // Tentacle arm 4 (lower curve right)
      'M 65 70 Q 70 82 62 88',
      // Left eye
      'M 40 40 A 5 5 0 1 1 39.99 40 Z',
      // Right eye
      'M 60 40 A 5 5 0 1 1 59.99 40 Z',
    ],
  },

  slack: {
    name: 'slack',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Hash vertical line 1
      'M 35 15 L 30 85',
      // Hash vertical line 2
      'M 65 15 L 60 85',
      // Hash horizontal line 1
      'M 15 35 L 85 35',
      // Hash horizontal line 2
      'M 15 65 L 85 65',
      // Round end caps
      'M 33 15 A 3 3 0 1 1 32.99 15 Z',
      'M 63 15 A 3 3 0 1 1 62.99 15 Z',
      'M 28 85 A 3 3 0 1 1 27.99 85 Z',
      'M 58 85 A 3 3 0 1 1 57.99 85 Z',
    ],
  },

  jira: {
    name: 'jira',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Top chevron pointing right then curving down
      'M 15 15 L 50 50 L 50 15 Q 50 5 40 5 L 15 5 L 15 15',
      // Bottom chevron pointing left then curving up
      'M 85 85 L 50 50 L 50 85 Q 50 95 60 95 L 85 95 L 85 85',
      // Top-right arc
      'M 50 15 Q 85 15 85 50',
      // Bottom-left arc
      'M 50 85 Q 15 85 15 50',
      // Center diamond
      'M 50 38 L 62 50 L 50 62 L 38 50 Z',
    ],
  },

  confluence: {
    name: 'confluence',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Left converging curve (top)
      'M 15 20 Q 35 30 50 50',
      // Right converging curve (top)
      'M 85 20 Q 65 30 50 50',
      // Left diverging curve (bottom)
      'M 50 50 Q 35 70 15 80',
      // Right diverging curve (bottom)
      'M 50 50 Q 65 70 85 80',
      // Center meeting point
      'M 50 50 A 5 5 0 1 1 49.99 50 Z',
      // Flow lines (left streams)
      'M 10 30 Q 30 40 45 50',
      // Flow lines (right streams)
      'M 90 30 Q 70 40 55 50',
    ],
  },

  // === GENERIC / UTILITY ===

  terminal: {
    name: 'terminal',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Window frame
      'M 10 15 L 90 15 L 90 85 L 10 85 Z',
      // Title bar line
      'M 10 28 L 90 28',
      // Window buttons
      'M 18 22 A 3 3 0 1 1 17.99 22 Z',
      'M 28 22 A 3 3 0 1 1 27.99 22 Z',
      'M 38 22 A 3 3 0 1 1 37.99 22 Z',
      // Prompt chevron >
      'M 22 45 L 38 55 L 22 65',
      // Cursor underscore _
      'M 44 62 L 60 62',
    ],
  },

  code: {
    name: 'code',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Left angle bracket <
      'M 35 25 L 10 50 L 35 75',
      // Right angle bracket >
      'M 65 25 L 90 50 L 65 75',
      // Forward slash /
      'M 58 20 L 42 80',
      // Dot top-left (syntax highlight hint)
      'M 22 35 A 3 3 0 1 1 21.99 35 Z',
      // Dot bottom-right (syntax highlight hint)
      'M 78 65 A 3 3 0 1 1 77.99 65 Z',
    ],
  },

  file: {
    name: 'file',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Document body with folded corner
      'M 20 10 L 65 10 L 80 25 L 80 90 L 20 90 Z',
      // Folded corner
      'M 65 10 L 65 25 L 80 25',
      // Text lines
      'M 30 40 L 70 40',
      'M 30 52 L 70 52',
      'M 30 64 L 55 64',
    ],
  },

  folder: {
    name: 'folder',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Folder body
      'M 10 30 L 90 30 L 90 85 L 10 85 Z',
      // Folder tab
      'M 10 30 L 10 20 L 40 20 L 48 30',
      // Folder crease line
      'M 10 42 L 90 42',
      // File peek 1
      'M 25 52 L 75 52',
      // File peek 2
      'M 25 64 L 65 64',
    ],
  },

  key: {
    name: 'key',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Key head (circle)
      'M 35 35 A 20 20 0 1 1 34.99 35 Z',
      // Inner hole
      'M 35 35 A 8 8 0 1 1 34.99 35 Z',
      // Key shaft
      'M 50 42 L 88 80',
      // Tooth 1
      'M 68 62 L 78 58',
      // Tooth 2
      'M 76 70 L 86 66',
    ],
  },

  shield: {
    name: 'shield',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Shield outline
      'M 50 8 L 88 25 L 88 55 Q 88 80 50 95 Q 12 80 12 55 L 12 25 Z',
      // Inner shield line (accent)
      'M 50 20 L 76 32 L 76 52 Q 76 72 50 83 Q 24 72 24 52 L 24 32 Z',
      // Checkmark inside shield
      'M 35 52 L 46 63 L 68 40',
      // Horizontal divider
      'M 30 45 L 70 45',
      // Top center accent
      'M 50 8 L 50 20',
    ],
  },

  warning: {
    name: 'warning',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Triangle
      'M 50 10 L 92 88 L 8 88 Z',
      // Inner triangle accent
      'M 50 25 L 82 80 L 18 80 Z',
      // Exclamation mark line
      'M 50 38 L 50 58',
      // Exclamation mark dot
      'M 50 67 A 4 4 0 1 1 49.99 67 Z',
      // Base line emphasis
      'M 15 88 L 85 88',
    ],
  },

  error: {
    name: 'error',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Circle
      'M 50 10 A 40 40 0 1 1 49.99 10 Z',
      // Inner circle accent
      'M 50 18 A 32 32 0 1 1 49.99 18 Z',
      // X mark line 1
      'M 32 32 L 68 68',
      // X mark line 2
      'M 68 32 L 32 68',
      // X end caps (small dots)
      'M 32 32 A 2 2 0 1 1 31.99 32 Z',
    ],
  },

  success: {
    name: 'success',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Circle
      'M 50 10 A 40 40 0 1 1 49.99 10 Z',
      // Inner circle accent
      'M 50 18 A 32 32 0 1 1 49.99 18 Z',
      // Thick checkmark (two strokes for weight)
      'M 25 50 L 42 67 L 75 33',
      'M 28 46 L 42 60 L 72 30',
      // Check end dot
      'M 75 33 A 2 2 0 1 1 74.99 33 Z',
    ],
  },

  clock: {
    name: 'clock',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Clock face
      'M 50 8 A 42 42 0 1 1 49.99 8 Z',
      // Hour hand
      'M 50 50 L 50 28',
      // Minute hand
      'M 50 50 L 68 42',
      // Center dot
      'M 50 50 A 3 3 0 1 1 49.99 50 Z',
      // 12 o'clock tick
      'M 50 12 L 50 18',
      // 3 o'clock tick
      'M 88 50 L 82 50',
      // 6 o'clock tick
      'M 50 88 L 50 82',
      // 9 o'clock tick
      'M 12 50 L 18 50',
    ],
  },

  chart: {
    name: 'chart',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Y axis
      'M 15 10 L 15 85',
      // X axis
      'M 15 85 L 90 85',
      // Bar 1 (short)
      'M 22 85 L 22 60 L 36 60 L 36 85',
      // Bar 2 (tall)
      'M 40 85 L 40 30 L 54 30 L 54 85',
      // Bar 3 (medium)
      'M 58 85 L 58 48 L 72 48 L 72 85',
      // Bar 4 (tallest)
      'M 76 85 L 76 20 L 88 20 L 88 85',
    ],
  },

  pipeline: {
    name: 'pipeline',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Pipe segment 1
      'M 5 35 L 30 35 L 30 65 L 5 65',
      // Pipe segment 2
      'M 30 35 L 70 35 L 70 65 L 30 65',
      // Pipe segment 3
      'M 70 35 L 95 35 L 95 65 L 70 65',
      // Flow arrows
      'M 18 50 L 28 50',
      'M 24 45 L 30 50 L 24 55',
      'M 48 50 L 58 50',
      'M 54 45 L 60 50 L 54 55',
      // Connector joints
      'M 30 30 L 30 70',
      'M 70 30 L 70 70',
    ],
  },

  workflow: {
    name: 'workflow',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Start circle
      'M 15 50 A 10 10 0 1 1 14.99 50 Z',
      // Decision diamond
      'M 50 30 L 65 50 L 50 70 L 35 50 Z',
      // End circle
      'M 85 50 A 10 10 0 1 1 84.99 50 Z',
      // Arrow: start -> diamond
      'M 25 50 L 35 50',
      // Arrow: diamond -> end
      'M 65 50 L 75 50',
      // Arrow: diamond -> top (yes branch)
      'M 50 30 L 50 15',
      'M 45 20 L 50 15 L 55 20',
      // Arrow: diamond -> bottom (no branch)
      'M 50 70 L 50 85',
      'M 45 80 L 50 85 L 55 80',
    ],
  },

  notification: {
    name: 'notification',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Bell body
      'M 25 60 Q 25 25 50 15 Q 75 25 75 60 L 80 70 L 20 70 L 25 60',
      // Bell rim
      'M 18 70 L 82 70',
      // Bell clapper
      'M 42 72 Q 42 82 50 82 Q 58 82 58 72',
      // Bell top nub
      'M 47 15 Q 47 8 50 8 Q 53 8 53 15',
      // Notification dot
      'M 72 20 A 8 8 0 1 1 71.99 20 Z',
    ],
  },

  email: {
    name: 'email',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Envelope body
      'M 10 25 L 90 25 L 90 78 L 10 78 Z',
      // Envelope flap (V shape)
      'M 10 25 L 50 55 L 90 25',
      // Bottom fold lines
      'M 10 78 L 40 55',
      'M 90 78 L 60 55',
      // Stamp area (top-right)
      'M 72 30 L 85 30 L 85 42 L 72 42 Z',
    ],
  },

  search: {
    name: 'search',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Magnifying glass lens
      'M 58 42 A 25 25 0 1 1 57.99 42 Z',
      // Handle
      'M 38 62 L 15 88',
      // Handle thickness
      'M 15 88 L 22 90',
      'M 15 88 L 18 82',
      // Glint/reflection on lens
      'M 50 22 Q 42 25 40 32',
    ],
  },

  link: {
    name: 'link',
    viewBox: { width: 100, height: 100 },
    paths: [
      // First chain link (tilted oval)
      'M 28 28 Q 18 18 18 35 Q 18 52 35 55 L 48 42 Q 38 48 38 35 Q 38 22 28 28',
      // Second chain link (tilted oval, interlocking)
      'M 72 72 Q 82 82 82 65 Q 82 48 65 45 L 52 58 Q 62 52 62 65 Q 62 78 72 72',
      // Connecting overlap top
      'M 45 38 L 55 48',
      // Connecting overlap bottom
      'M 45 52 L 55 62',
    ],
  },

  sync: {
    name: 'sync',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Top curved arrow (clockwise)
      'M 75 30 Q 75 15 50 15 Q 25 15 25 35',
      // Top arrowhead
      'M 20 30 L 25 35 L 30 28',
      // Bottom curved arrow (counter-clockwise)
      'M 25 70 Q 25 85 50 85 Q 75 85 75 65',
      // Bottom arrowhead
      'M 80 70 L 75 65 L 70 72',
      // Center dot (rotation pivot)
      'M 50 50 A 5 5 0 1 1 49.99 50 Z',
    ],
  },

  cache: {
    name: 'cache',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Top layer
      'M 15 25 L 75 25 L 75 42 L 15 42 Z',
      // Middle layer (offset)
      'M 18 45 L 78 45 L 78 62 L 18 62 Z',
      // Bottom layer (offset more)
      'M 21 65 L 81 65 L 81 82 L 21 82 Z',
      // Lightning bolt overlay (fast access)
      'M 88 12 L 78 38 L 86 38 L 80 58',
      // Side edges showing depth
      'M 75 25 L 78 28',
      'M 75 42 L 78 45',
      'M 78 62 L 81 65',
    ],
  },

  api: {
    name: 'api',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Box outline
      'M 12 20 L 88 20 L 88 80 L 12 80 Z',
      // Left bracket {
      'M 32 35 Q 25 35 25 42 L 25 46 Q 25 50 20 50 Q 25 50 25 54 L 25 58 Q 25 65 32 65',
      // Right bracket }
      'M 68 35 Q 75 35 75 42 L 75 46 Q 75 50 80 50 Q 75 50 75 54 L 75 58 Q 75 65 68 65',
      // Endpoint dot left
      'M 38 50 A 4 4 0 1 1 37.99 50 Z',
      // Endpoint dot right
      'M 62 50 A 4 4 0 1 1 61.99 50 Z',
      // Connection line
      'M 42 50 L 58 50',
    ],
  },

  // === PROGRAMMING LANGUAGES ===

  javascript: {
    name: 'javascript',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Rounded square
      'M 15 10 Q 10 10 10 15 L 10 85 Q 10 90 15 90 L 85 90 Q 90 90 90 85 L 90 15 Q 90 10 85 10 Z',
      // "J" letter
      'M 38 30 L 38 60 Q 38 72 28 72 Q 22 72 20 66',
      // "S" letter
      'M 75 32 Q 65 28 58 34 Q 52 40 58 46 Q 64 52 68 55 Q 76 62 68 68 Q 60 74 52 68',
    ],
  },

  typescript: {
    name: 'typescript',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Rounded square
      'M 15 10 Q 10 10 10 15 L 10 85 Q 10 90 15 90 L 85 90 Q 90 90 90 85 L 90 15 Q 90 10 85 10 Z',
      // "T" letter
      'M 18 32 L 48 32',
      'M 33 32 L 33 72',
      // "S" letter
      'M 78 35 Q 68 28 60 35 Q 54 42 62 48 Q 70 54 74 58 Q 80 66 70 72 Q 62 76 55 70',
    ],
  },

  python: {
    name: 'python',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Top snake body (blue half)
      'M 50 8 L 30 8 Q 12 8 12 25 L 12 42 L 50 42 L 50 48 L 22 48',
      // Bottom snake body (yellow half)
      'M 50 92 L 70 92 Q 88 92 88 75 L 88 58 L 50 58 L 50 52 L 78 52',
      // Top snake eye
      'M 38 22 A 4 4 0 1 1 37.99 22 Z',
      // Bottom snake eye
      'M 62 78 A 4 4 0 1 1 61.99 78 Z',
      // Left vertical connector
      'M 22 48 Q 12 48 12 58 L 12 68',
      // Right vertical connector
      'M 78 52 Q 88 52 88 42 L 88 32',
    ],
  },

  golang: {
    name: 'golang',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Gopher head (circle)
      'M 50 20 A 30 30 0 1 1 49.99 20 Z',
      // Left ear
      'M 28 24 A 8 8 0 1 1 27.99 24 Z',
      // Right ear
      'M 72 24 A 8 8 0 1 1 71.99 24 Z',
      // Left eye (white circle)
      'M 40 38 A 7 7 0 1 1 39.99 38 Z',
      // Right eye (white circle)
      'M 60 38 A 7 7 0 1 1 59.99 38 Z',
      // Left pupil
      'M 42 38 A 3 3 0 1 1 41.99 38 Z',
      // Right pupil
      'M 62 38 A 3 3 0 1 1 61.99 38 Z',
      // Smile
      'M 38 52 Q 50 62 62 52',
      // Body
      'M 25 65 L 75 65 L 75 90 L 25 90 Z',
    ],
  },

  rust: {
    name: 'rust',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Outer gear circle
      'M 50 10 A 40 40 0 1 1 49.99 10 Z',
      // Gear teeth (6 teeth)
      'M 47 5 L 53 5 L 54 14 L 46 14 Z',
      'M 47 95 L 53 95 L 54 86 L 46 86 Z',
      'M 5 47 L 5 53 L 14 54 L 14 46 Z',
      'M 95 47 L 95 53 L 86 54 L 86 46 Z',
      'M 17 17 L 22 13 L 28 22 L 23 26 Z',
      'M 83 17 L 78 13 L 72 22 L 77 26 Z',
      // "R" letter inside
      'M 35 35 L 35 68',
      'M 35 35 L 55 35 Q 65 35 65 45 Q 65 52 55 52 L 35 52',
      'M 52 52 L 65 68',
    ],
  },

  java: {
    name: 'java',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Coffee cup body
      'M 20 35 L 65 35 L 62 85 L 23 85 Z',
      // Cup rim
      'M 17 30 L 68 30 L 68 37 L 17 37 Z',
      // Handle
      'M 65 45 Q 82 45 82 57 Q 82 69 65 69',
      // Steam line 1
      'M 32 25 Q 28 18 32 12 Q 36 6 32 2',
      // Steam line 2
      'M 45 25 Q 41 18 45 12 Q 49 6 45 2',
      // Steam line 3
      'M 58 25 Q 54 18 58 12 Q 62 6 58 2',
      // Saucer
      'M 15 87 L 70 87 Q 75 93 42 95 Q 10 93 15 87',
    ],
  },

  csharp: {
    name: 'csharp',
    viewBox: { width: 100, height: 100 },
    paths: [
      // "C" letter
      'M 55 20 Q 25 20 25 50 Q 25 80 55 80',
      // Hash vertical lines
      'M 58 25 L 54 75',
      'M 70 25 L 66 75',
      // Hash horizontal lines
      'M 48 38 L 78 38',
      'M 46 58 L 76 58',
    ],
  },

  ruby: {
    name: 'ruby',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Pentagon gem shape
      'M 50 8 L 88 38 L 72 90 L 28 90 L 12 38 Z',
      // Inner facet lines
      'M 50 8 L 35 50',
      'M 50 8 L 65 50',
      'M 12 38 L 35 50 L 28 90',
      'M 88 38 L 65 50 L 72 90',
      // Bottom facet
      'M 35 50 L 65 50',
    ],
  },

  swift: {
    name: 'swift',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Curved wing/bird shape
      'M 80 15 Q 65 25 40 45 Q 55 35 70 40 Q 50 55 25 60 Q 40 65 55 62 Q 35 75 15 80',
      // Outer arc completing the bird
      'M 15 80 Q 10 65 20 45 Q 30 20 55 10 Q 70 5 85 12',
      'M 85 12 Q 90 15 88 22 Q 85 28 80 15',
    ],
  },

  kotlin: {
    name: 'kotlin',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Square outline
      'M 10 10 L 90 10 L 90 90 L 10 90 Z',
      // K-shape: diagonal from top-right to center
      'M 90 10 L 50 50',
      // Diagonal from center to bottom-right
      'M 50 50 L 90 90',
      // Triangle from top-left through center to bottom-left
      'M 10 10 L 50 50 L 10 90',
    ],
  },

  php: {
    name: 'php',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Ellipse
      'M 50 25 A 45 25 0 1 1 49.99 25 Z',
      // "P" letter (left)
      'M 18 40 L 18 60',
      'M 18 40 L 28 40 Q 34 40 34 46 Q 34 52 28 52 L 18 52',
      // "H" letter (center)
      'M 42 40 L 42 60',
      'M 58 40 L 58 60',
      'M 42 50 L 58 50',
      // "P" letter (right)
      'M 66 40 L 66 60',
      'M 66 40 L 76 40 Q 82 40 82 46 Q 82 52 76 52 L 66 52',
    ],
  },

  cpp: {
    name: 'cpp',
    viewBox: { width: 100, height: 100 },
    paths: [
      // "C" letter
      'M 50 18 Q 15 18 15 50 Q 15 82 50 82',
      // First "+" horizontal
      'M 55 35 L 75 35',
      // First "+" vertical
      'M 65 25 L 65 45',
      // Second "+" horizontal
      'M 78 35 L 95 35',
      // Second "+" vertical
      'M 86 25 L 86 45',
    ],
  },

  // === FRAMEWORKS & RUNTIMES ===

  nodejs: {
    name: 'nodejs',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Hexagon
      'M 50 5 L 90 27 L 90 73 L 50 95 L 10 73 L 10 27 Z',
      // "N" letter inside
      'M 35 68 L 35 32 L 65 68 L 65 32',
    ],
  },

  react: {
    name: 'react',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Center nucleus dot
      'M 50 45 A 6 6 0 1 1 49.99 45 Z',
      // Orbit 1 (horizontal ellipse)
      'M 50 30 Q 75 30 88 42 Q 95 50 88 58 Q 75 70 50 70 Q 25 70 12 58 Q 5 50 12 42 Q 25 30 50 30',
      // Orbit 2 (tilted ~60 degrees)
      'M 30 15 Q 40 12 50 30 Q 60 48 70 62 Q 80 76 75 82 Q 68 88 58 70 Q 48 52 38 38 Q 28 24 30 15',
      // Orbit 3 (tilted ~-60 degrees)
      'M 70 15 Q 80 24 72 38 Q 62 52 52 70 Q 42 88 32 82 Q 22 76 30 62 Q 40 48 50 30 Q 58 12 70 15',
    ],
  },

  vue: {
    name: 'vue',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Outer V-shape
      'M 5 10 L 50 90 L 95 10',
      // Middle V-shape
      'M 20 10 L 50 65 L 80 10',
      // Inner V-shape
      'M 35 10 L 50 42 L 65 10',
    ],
  },

  angular: {
    name: 'angular',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Shield shape
      'M 50 5 L 90 22 L 82 75 L 50 95 L 18 75 L 10 22 Z',
      // "A" letter - left leg
      'M 50 25 L 33 70',
      // "A" letter - right leg
      'M 50 25 L 67 70',
      // "A" crossbar
      'M 38 55 L 62 55',
    ],
  },

  nextjs: {
    name: 'nextjs',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Circle
      'M 50 10 A 40 40 0 1 1 49.99 10 Z',
      // "N" letter
      'M 33 65 L 33 35 L 62 65',
      // Vertical stroke of N
      'M 62 35 L 62 65',
      // Forward slash / triangular cut
      'M 62 35 L 75 70',
    ],
  },

  fastapi: {
    name: 'fastapi',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Lightning bolt
      'M 55 5 L 30 48 L 48 48 L 42 95 L 70 48 L 52 48 Z',
      // Left bracket
      'M 18 20 L 8 50 L 18 80',
      // Right bracket
      'M 82 20 L 92 50 L 82 80',
    ],
  },

  django: {
    name: 'django',
    viewBox: { width: 100, height: 100 },
    paths: [
      // "D" letter - vertical stroke
      'M 30 10 L 30 90',
      // "D" curve
      'M 30 10 Q 80 10 80 50 Q 80 90 30 90',
      // Inner cutout of "D"
      'M 30 25 Q 65 25 65 50 Q 65 75 30 75',
      // Musical note stem (small flourish)
      'M 42 40 L 42 65',
      // Note head
      'M 42 65 Q 48 70 48 65 Q 48 60 42 65',
    ],
  },

  spring: {
    name: 'spring',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Leaf outline
      'M 50 8 Q 85 15 90 50 Q 95 85 50 92 Q 15 85 10 50 Q 5 15 50 8',
      // Leaf main vein
      'M 25 75 Q 50 50 75 25',
      // Left side vein
      'M 35 60 Q 45 55 50 45',
      // Right side vein
      'M 55 55 Q 60 48 65 38',
      // Small vein
      'M 42 68 Q 48 62 52 55',
    ],
  },

  dotnet: {
    name: 'dotnet',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Outer frame
      'M 5 25 L 95 25 L 95 75 L 5 75 Z',
      // Dot before NET
      'M 15 58 A 4 4 0 1 1 14.99 58 Z',
      // "N" letter
      'M 25 62 L 25 40 L 40 62 L 40 40',
      // "E" letter
      'M 48 40 L 48 62 L 62 62 M 48 40 L 62 40 M 48 51 L 58 51',
      // "T" letter
      'M 68 40 L 82 40 M 75 40 L 75 62',
    ],
  },

  deno: {
    name: 'deno',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Dinosaur head circle
      'M 50 10 A 40 40 0 1 1 49.99 10 Z',
      // Eye
      'M 58 38 A 6 6 0 1 1 57.99 38 Z',
      // Pupil (small dot)
      'M 60 37 A 2 2 0 1 1 59.99 37 Z',
      // Mouth line
      'M 70 55 Q 60 65 40 62',
      // Spikes on top
      'M 30 18 L 28 8 L 35 16',
      'M 42 12 L 42 3 L 48 11',
      // Teeth
      'M 62 58 L 65 62 L 68 58',
    ],
  },

  bun: {
    name: 'bun',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Bun circle (bread roll shape)
      'M 50 10 A 40 40 0 1 1 49.99 10 Z',
      // "B" letter
      'M 35 35 L 35 68',
      'M 35 35 L 52 35 Q 62 35 62 43 Q 62 50 52 50',
      'M 35 50 L 55 50 Q 65 50 65 58 Q 65 68 55 68 L 35 68',
      // Subtle bread lines on top
      'M 30 22 Q 40 18 50 22',
      'M 50 22 Q 60 18 70 22',
    ],
  },

  flask: {
    name: 'flask',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Flask neck
      'M 40 8 L 60 8 L 60 35 L 40 35 Z',
      // Flask body (conical)
      'M 40 35 L 15 85 L 85 85 L 60 35',
      // Flask rim
      'M 36 8 L 64 8',
      // Liquid level line
      'M 25 65 L 75 65',
      // Bubble 1
      'M 45 74 A 3 3 0 1 1 44.99 74 Z',
      // Bubble 2
      'M 58 72 A 2 2 0 1 1 57.99 72 Z',
    ],
  },

  // === AI/ML TOOLS ===

  openai: {
    name: 'openai',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Swirl/spiral shape (simplified OpenAI logo: interlocking arcs)
      'M 50 15 Q 75 15 80 35 Q 85 55 65 60',
      'M 65 60 Q 85 65 80 85 Q 75 95 55 90',
      'M 55 90 Q 35 95 25 80 Q 15 65 30 55',
      'M 30 55 Q 15 50 18 30 Q 22 15 42 12',
      // Inner connecting strokes
      'M 50 15 L 42 55',
      'M 65 60 L 30 55',
      'M 55 90 L 58 50',
    ],
  },

  anthropic: {
    name: 'anthropic',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Stylized "A" shape - left leg
      'M 50 10 L 15 85',
      // Right leg
      'M 50 10 L 85 85',
      // Crossbar
      'M 28 58 L 72 58',
      // Starburst rays from top
      'M 50 10 L 50 2',
      'M 50 10 L 38 5',
      'M 50 10 L 62 5',
      'M 50 10 L 32 12',
      'M 50 10 L 68 12',
    ],
  },

  huggingface: {
    name: 'huggingface',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Face circle
      'M 50 10 A 40 40 0 1 1 49.99 10 Z',
      // Left eye
      'M 35 40 A 5 5 0 1 1 34.99 40 Z',
      // Right eye
      'M 65 40 A 5 5 0 1 1 64.99 40 Z',
      // Smile
      'M 32 55 Q 50 72 68 55',
      // Left hugging arm
      'M 12 50 Q 5 65 15 80 Q 22 88 30 82',
      // Right hugging arm
      'M 88 50 Q 95 65 85 80 Q 78 88 70 82',
    ],
  },

  langchain: {
    name: 'langchain',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Link 1 (left)
      'M 15 35 Q 15 20 28 20 L 38 20 Q 48 20 48 35 Q 48 45 38 45 L 28 45 Q 15 45 15 35',
      // Link 2 (center, overlapping)
      'M 35 52 Q 35 38 48 38 L 58 38 Q 68 38 68 52 Q 68 62 58 62 L 48 62 Q 35 62 35 52',
      // Link 3 (right)
      'M 55 70 Q 55 55 68 55 L 78 55 Q 88 55 88 70 Q 88 80 78 80 L 68 80 Q 55 80 55 70',
      // Arrow below
      'M 20 90 L 80 90',
      'M 72 84 L 80 90 L 72 96',
    ],
  },

  pytorch: {
    name: 'pytorch',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Flame/torch shape
      'M 50 5 Q 60 20 58 30 Q 68 22 65 38 Q 75 32 70 50 Q 70 70 50 72 Q 30 70 30 50 Q 25 32 35 38 Q 32 22 42 30 Q 40 20 50 5',
      // "P" vertical stroke inside
      'M 42 40 L 42 65',
      // "P" curve
      'M 42 40 L 52 40 Q 60 40 60 48 Q 60 55 52 55 L 42 55',
      // Small dot (design element)
      'M 62 25 A 4 4 0 1 1 61.99 25 Z',
      // Base
      'M 30 75 L 70 75 L 70 82 L 30 82 Z',
    ],
  },

  tensorflow: {
    name: 'tensorflow',
    viewBox: { width: 100, height: 100 },
    paths: [
      // "T" top bar
      'M 15 15 L 85 15',
      // "T" vertical stem
      'M 50 15 L 50 55',
      // Right branch bars (3D isometric style)
      'M 50 35 L 75 25',
      'M 50 50 L 75 40',
      // Left branch bars
      'M 50 35 L 25 45',
      'M 50 50 L 25 60',
      // Bottom extension
      'M 50 55 L 50 90',
      'M 50 70 L 75 60',
      'M 50 85 L 75 75',
    ],
  },

  mlflow: {
    name: 'mlflow',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Pipeline nodes (3 circles)
      'M 18 50 A 12 12 0 1 1 17.99 50 Z',
      'M 55 30 A 12 12 0 1 1 54.99 30 Z',
      'M 55 70 A 12 12 0 1 1 54.99 70 Z',
      // Connections from left node
      'M 30 45 L 43 33',
      'M 30 55 L 43 67',
      // Output arrow top
      'M 67 30 L 88 30',
      'M 82 24 L 88 30 L 82 36',
      // Output arrow bottom
      'M 67 70 L 88 70',
      'M 82 64 L 88 70 L 82 76',
    ],
  },

  jupyter: {
    name: 'jupyter',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Planet body (large circle)
      'M 50 15 A 35 35 0 1 1 49.99 15 Z',
      // Ring/orbit (horizontal ellipse)
      'M 8 50 Q 30 35 50 35 Q 70 35 92 50 Q 70 65 50 65 Q 30 65 8 50',
      // Moon 1 (top)
      'M 35 10 A 5 5 0 1 1 34.99 10 Z',
      // Moon 2 (bottom-right)
      'M 75 82 A 5 5 0 1 1 74.99 82 Z',
      // Moon 3 (bottom-left)
      'M 22 80 A 4 4 0 1 1 21.99 80 Z',
    ],
  },

  ollama: {
    name: 'ollama',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Left ear
      'M 35 25 Q 30 10 38 8 Q 42 6 44 18',
      // Ear bridge
      'M 44 18 Q 50 15 56 18',
      // Right ear
      'M 56 18 Q 58 6 62 8 Q 70 10 65 25',
      // Face outline
      'M 35 25 Q 30 35 28 50 Q 26 68 35 78 Q 45 90 55 90 Q 65 90 72 78 Q 78 68 76 50 Q 74 35 65 25',
      // Left eye
      'M 40 40 A 4 4 0 1 1 39.99 40 Z',
      // Right eye
      'M 60 40 A 4 4 0 1 1 59.99 40 Z',
      // Nose
      'M 46 55 Q 50 60 54 55',
      // Mouth
      'M 44 62 Q 50 68 56 62',
    ],
  },

  'vector-db': {
    name: 'vector-db',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Database cylinder top
      'M 20 30 Q 20 20 50 20 Q 80 20 80 30',
      'M 20 30 Q 20 40 50 40 Q 80 40 80 30',
      // Cylinder sides
      'M 20 30 L 20 70',
      'M 80 30 L 80 70',
      // Cylinder bottom
      'M 20 70 Q 20 80 50 80 Q 80 80 80 70',
      // Vector arrow 1 (inside cylinder)
      'M 30 50 L 45 45',
      'M 42 42 L 45 45 L 41 47',
      // Vector arrow 2
      'M 50 55 L 70 48',
      'M 67 45 L 70 48 L 66 50',
      // Dot nodes
      'M 30 50 A 3 3 0 1 1 29.99 50 Z',
      'M 50 60 A 3 3 0 1 1 49.99 60 Z',
    ],
  },

  // === CI/CD & DEVOPS TOOLS ===

  jenkins: {
    name: 'jenkins',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Top hat brim
      'M 25 35 L 75 35',
      // Top hat crown
      'M 32 35 L 32 12 L 68 12 L 68 35',
      // Top hat top
      'M 32 12 L 68 12',
      // Head circle
      'M 50 62 A 22 22 0 1 1 49.99 62 Z',
      // Left eye
      'M 42 55 A 3 3 0 1 1 41.99 55 Z',
      // Right eye
      'M 58 55 A 3 3 0 1 1 57.99 55 Z',
      // Smile
      'M 40 65 Q 50 75 60 65',
      // Collar/bowtie left
      'M 42 82 L 50 78 L 50 86 Z',
      // Collar/bowtie right
      'M 58 82 L 50 78 L 50 86 Z',
    ],
  },

  gitlab: {
    name: 'gitlab',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Fox head - main triangle face
      'M 50 85 L 15 45 L 50 15 L 85 45 Z',
      // Left ear
      'M 15 45 L 5 25 L 30 35',
      // Right ear
      'M 85 45 L 95 25 L 70 35',
      // Left inner ear
      'M 30 35 L 20 20 L 15 45',
      // Right inner ear
      'M 70 35 L 80 20 L 85 45',
      // Nose
      'M 50 60 A 4 4 0 1 1 49.99 60 Z',
      // Left eye
      'M 38 48 A 3 3 0 1 1 37.99 48 Z',
      // Right eye
      'M 62 48 A 3 3 0 1 1 61.99 48 Z',
    ],
  },

  circleci: {
    name: 'circleci',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Outer circular arrow (arc ~300 degrees)
      'M 50 10 A 40 40 0 1 1 18 25',
      // Arrowhead on the circular arrow
      'M 18 25 L 10 18 L 22 15',
      // Inner circle
      'M 50 30 A 20 20 0 1 1 49.99 30 Z',
      // Center dot
      'M 50 45 A 5 5 0 1 1 49.99 45 Z',
      // Tick/check inside
      'M 42 50 L 48 56 L 58 44',
    ],
  },

  bitbucket: {
    name: 'bitbucket',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Bucket body (trapezoid)
      'M 20 15 L 80 15 L 72 90 L 28 90 Z',
      // Bucket rim
      'M 18 15 L 82 15',
      // Handle
      'M 35 15 Q 35 5 50 5 Q 65 5 65 15',
      // Left brace {
      'M 48 35 Q 42 35 42 45 Q 42 50 38 52 Q 42 54 42 60 Q 42 70 48 70',
      // Right brace }
      'M 52 35 Q 58 35 58 45 Q 58 50 62 52 Q 58 54 58 60 Q 58 70 52 70',
    ],
  },

  ansible: {
    name: 'ansible',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Outer circle
      'M 50 5 A 45 45 0 1 1 49.99 5 Z',
      // Letter A - left stroke
      'M 35 75 L 50 25',
      // Letter A - right stroke
      'M 50 25 L 65 75',
      // Letter A - crossbar
      'M 40 58 L 60 58',
      // Decorative inner ring
      'M 50 15 A 35 35 0 1 1 49.99 15 Z',
    ],
  },

  pulumi: {
    name: 'pulumi',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Bottom triangle (largest)
      'M 25 90 L 50 60 L 75 90 Z',
      // Middle triangle
      'M 30 65 L 50 40 L 70 65 Z',
      // Top triangle
      'M 35 45 L 50 22 L 65 45 Z',
      // Top arrow tip
      'M 44 22 L 50 8 L 56 22',
      // Vertical center line
      'M 50 8 L 50 90',
    ],
  },

  packer: {
    name: 'packer',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Outer P shape - vertical bar
      'M 25 10 L 25 90',
      // P shape - top
      'M 25 10 L 60 10',
      // P shape - curve
      'M 60 10 Q 80 10 80 30 Q 80 50 60 50',
      // P shape - middle bar
      'M 25 50 L 60 50',
      // Builder block 1
      'M 35 55 L 55 55 L 55 70 L 35 70 Z',
      // Builder block 2
      'M 40 72 L 60 72 L 60 87 L 40 87 Z',
      // Inner detail on P
      'M 35 20 L 55 20 L 55 40 L 35 40 Z',
    ],
  },

  vault: {
    name: 'vault',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Vault door (circle)
      'M 50 10 A 40 40 0 1 1 49.99 10 Z',
      // Inner circle (door frame)
      'M 50 20 A 30 30 0 1 1 49.99 20 Z',
      // Dial circle
      'M 50 38 A 12 12 0 1 1 49.99 38 Z',
      // Dial pointer
      'M 50 38 L 50 28',
      // Handle bar horizontal
      'M 30 68 L 70 68',
      // Handle bar left end
      'M 30 63 L 30 73',
      // Handle bar right end
      'M 70 63 L 70 73',
      // Bolt top
      'M 50 14 L 50 20',
      // Bolt right
      'M 86 50 L 80 50',
    ],
  },

  consul: {
    name: 'consul',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Node 1 (top)
      'M 50 20 A 10 10 0 1 1 49.99 20 Z',
      // Node 2 (bottom-left)
      'M 25 70 A 10 10 0 1 1 24.99 70 Z',
      // Node 3 (bottom-right)
      'M 75 70 A 10 10 0 1 1 74.99 70 Z',
      // Node 4 (center)
      'M 50 52 A 8 8 0 1 1 49.99 52 Z',
      // Connection: top to center
      'M 50 30 L 50 44',
      // Connection: center to bottom-left
      'M 43 57 L 32 63',
      // Connection: center to bottom-right
      'M 57 57 L 68 63',
      // Connection: top to bottom-left
      'M 42 27 L 30 62',
      // Connection: top to bottom-right
      'M 58 27 L 70 62',
      // Connection: bottom-left to bottom-right
      'M 35 70 L 65 70',
    ],
  },

  sonarqube: {
    name: 'sonarqube',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Center dot
      'M 50 50 A 5 5 0 1 1 49.99 50 Z',
      // Wave ring 1 (inner)
      'M 50 35 A 15 15 0 1 1 49.99 35 Z',
      // Wave ring 2 (middle)
      'M 50 22 A 28 28 0 1 1 49.99 22 Z',
      // Wave ring 3 (outer)
      'M 50 10 A 40 40 0 1 1 49.99 10 Z',
      // Radar sweep line
      'M 50 50 L 82 28',
      // Sweep trail
      'M 50 50 L 78 35',
    ],
  },

  // === OBSERVABILITY & MONITORING ===

  datadog: {
    name: 'datadog',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Head outline
      'M 30 25 Q 30 10 50 10 Q 70 10 70 25 L 70 50 Q 70 65 55 65 L 45 65 Q 30 65 30 50 Z',
      // Left ear
      'M 30 25 L 18 12 L 25 30',
      // Right ear
      'M 70 25 L 82 12 L 75 30',
      // Left eye
      'M 40 35 A 4 4 0 1 1 39.99 35 Z',
      // Right eye
      'M 60 35 A 4 4 0 1 1 59.99 35 Z',
      // Nose
      'M 50 47 A 5 5 0 1 1 49.99 47 Z',
      // Snout
      'M 42 52 Q 50 60 58 52',
      // Tongue
      'M 50 55 L 50 62',
      // Collar
      'M 32 65 Q 50 72 68 65',
    ],
  },

  elastic: {
    name: 'elastic',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Spring coil - wave pattern
      'M 15 20 Q 30 10 45 20 Q 60 30 75 20 Q 85 14 90 20',
      'M 15 35 Q 30 25 45 35 Q 60 45 75 35 Q 85 29 90 35',
      'M 15 50 Q 30 40 45 50 Q 60 60 75 50 Q 85 44 90 50',
      'M 15 65 Q 30 55 45 65 Q 60 75 75 65 Q 85 59 90 65',
      'M 15 80 Q 30 70 45 80 Q 60 90 75 80 Q 85 74 90 80',
      // Left bracket
      'M 15 15 L 15 85',
      // Right bracket
      'M 90 15 L 90 85',
    ],
  },

  jaeger: {
    name: 'jaeger',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Crosshair outer circle
      'M 50 10 A 40 40 0 1 1 49.99 10 Z',
      // Crosshair inner circle
      'M 50 30 A 20 20 0 1 1 49.99 30 Z',
      // Crosshair horizontal
      'M 5 50 L 30 50',
      'M 70 50 L 95 50',
      // Crosshair vertical
      'M 50 5 L 50 30',
      'M 50 70 L 50 95',
      // Center dot
      'M 50 47 A 3 3 0 1 1 49.99 47 Z',
      // Trace line going through
      'M 15 75 L 35 55 L 55 60 L 75 30 L 90 20',
    ],
  },

  opentelemetry: {
    name: 'opentelemetry',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Telescope tube
      'M 20 70 L 65 25',
      // Telescope body (wider end)
      'M 60 20 L 75 15 L 80 30 L 65 35 Z',
      // Lens circle
      'M 78 20 A 8 8 0 1 1 77.99 20 Z',
      // Tripod left leg
      'M 20 70 L 8 92',
      // Tripod right leg
      'M 20 70 L 35 92',
      // Tripod center leg
      'M 20 70 L 20 95',
      // Light ray 1
      'M 85 10 L 92 3',
      // Light ray 2
      'M 88 18 L 96 14',
      // Light ray 3
      'M 85 28 L 93 28',
    ],
  },

  loki: {
    name: 'loki',
    viewBox: { width: 100, height: 100 },
    paths: [
      // L-shape vertical
      'M 20 10 L 20 80',
      // L-shape horizontal
      'M 20 80 L 55 80',
      // L-shape thickness
      'M 30 10 L 30 70 L 55 70',
      // Log line 1
      'M 42 20 L 85 20',
      // Log line 2
      'M 42 35 L 80 35',
      // Log line 3
      'M 42 50 L 88 50',
      // Log line 4
      'M 55 65 L 82 65',
      // Stack indicator dots
      'M 38 20 A 2 2 0 1 1 37.99 20 Z',
      'M 38 35 A 2 2 0 1 1 37.99 35 Z',
      'M 38 50 A 2 2 0 1 1 37.99 50 Z',
    ],
  },

  splunk: {
    name: 'splunk',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Greater-than arrow
      'M 15 25 L 50 50 L 15 75',
      // Radiating data lines from right
      'M 55 20 L 90 20',
      'M 55 35 L 85 35',
      'M 55 50 L 92 50',
      'M 55 65 L 85 65',
      'M 55 80 L 90 80',
      // Data dots at ends
      'M 90 20 A 3 3 0 1 1 89.99 20 Z',
      'M 85 35 A 3 3 0 1 1 84.99 35 Z',
      'M 92 50 A 3 3 0 1 1 91.99 50 Z',
    ],
  },

  pagerduty: {
    name: 'pagerduty',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Bell body
      'M 25 60 Q 25 30 50 20 Q 75 30 75 60 L 80 68 L 20 68 Z',
      // Bell top knob
      'M 50 20 L 50 12',
      'M 50 12 A 4 4 0 1 1 49.99 12 Z',
      // Bell bottom rim
      'M 18 68 L 82 68',
      // Clapper
      'M 45 68 Q 50 78 55 68',
      // Alert line right
      'M 82 40 L 92 35',
      // Alert line right lower
      'M 84 52 L 94 52',
      // Alert line left
      'M 18 40 L 8 35',
      // Alert line left lower
      'M 16 52 L 6 52',
    ],
  },

  'new-relic': {
    name: 'new-relic',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Gauge outer arc
      'M 15 75 A 40 40 0 0 1 85 75',
      // Gauge inner arc
      'M 25 75 A 30 30 0 0 1 75 75',
      // Gauge base line
      'M 15 75 L 85 75',
      // Needle
      'M 50 75 L 68 28',
      // Needle base circle
      'M 50 70 A 5 5 0 1 1 49.99 70 Z',
      // Tick marks
      'M 18 65 L 22 62',
      'M 22 45 L 27 48',
      'M 35 30 L 38 35',
      'M 50 24 L 50 30',
      'M 65 30 L 62 35',
      'M 78 45 L 73 48',
    ],
  },

  // === DATABASES ===

  mysql: {
    name: 'mysql',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Dolphin body curve
      'M 20 45 Q 15 30 25 20 Q 40 8 55 15 Q 70 22 75 40 Q 78 55 70 65',
      // Dolphin tail
      'M 70 65 Q 80 75 90 68 Q 85 80 75 78',
      // Dolphin belly
      'M 20 45 Q 25 60 40 65 Q 55 68 70 65',
      // Dorsal fin
      'M 45 15 Q 42 5 50 8',
      // Eye
      'M 35 30 A 3 3 0 1 1 34.99 30 Z',
      // Snout/beak
      'M 25 20 Q 18 18 15 22',
      // Flipper
      'M 35 48 Q 30 55 35 58',
    ],
  },

  cassandra: {
    name: 'cassandra',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Eye outline - top lid
      'M 5 50 Q 50 10 95 50',
      // Eye outline - bottom lid
      'M 5 50 Q 50 90 95 50',
      // Iris circle
      'M 50 30 A 20 20 0 1 1 49.99 30 Z',
      // Pupil
      'M 50 40 A 10 10 0 1 1 49.99 40 Z',
      // Light reflection
      'M 55 42 A 3 3 0 1 1 54.99 42 Z',
    ],
  },

  neo4j: {
    name: 'neo4j',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Node 1 (top-left)
      'M 25 25 A 12 12 0 1 1 24.99 25 Z',
      // Node 2 (top-right)
      'M 75 20 A 12 12 0 1 1 74.99 20 Z',
      // Node 3 (bottom-center)
      'M 50 78 A 12 12 0 1 1 49.99 78 Z',
      // Node 4 (center)
      'M 55 50 A 8 8 0 1 1 54.99 50 Z',
      // Edge: node1 to node2
      'M 37 22 L 63 20',
      // Edge: node1 to node3
      'M 28 37 L 44 68',
      // Edge: node2 to node3
      'M 72 32 L 56 68',
      // Edge: node1 to center
      'M 33 30 L 48 45',
      // Edge: node2 to center
      'M 67 27 L 60 44',
      // Edge: center to node3
      'M 53 58 L 50 66',
    ],
  },

  clickhouse: {
    name: 'clickhouse',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Cylinder top ellipse
      'M 15 25 Q 15 15 45 15 Q 75 15 75 25',
      'M 15 25 Q 15 35 45 35 Q 75 35 75 25',
      // Cylinder sides
      'M 15 25 L 15 70',
      'M 75 25 L 75 70',
      // Cylinder bottom
      'M 15 70 Q 15 80 45 80 Q 75 80 75 70',
      // Check/click arrow
      'M 60 50 L 70 60 L 90 35',
      // Arrow head emphasis
      'M 88 30 L 90 35 L 85 37',
    ],
  },

  sqlite: {
    name: 'sqlite',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Small database cylinder top
      'M 30 60 Q 30 52 55 52 Q 80 52 80 60',
      'M 30 60 Q 30 68 55 68 Q 80 68 80 60',
      // Cylinder sides
      'M 30 60 L 30 82',
      'M 80 60 L 80 82',
      // Cylinder bottom
      'M 30 82 Q 30 90 55 90 Q 80 90 80 82',
      // Feather quill shaft
      'M 55 55 Q 40 30 25 10',
      // Feather left edge
      'M 25 10 Q 30 25 38 35 Q 42 40 48 48',
      // Feather right edge
      'M 25 10 Q 20 25 25 38 Q 28 45 35 52',
    ],
  },

  elasticsearch: {
    name: 'elasticsearch',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Magnifying glass circle
      'M 42 15 A 25 25 0 1 1 41.99 15 Z',
      // Magnifying glass handle
      'M 60 58 L 85 83',
      // Handle thickness
      'M 62 62 L 87 87',
      // Horizontal lines inside glass (data)
      'M 25 30 L 55 30',
      'M 25 40 L 50 40',
      'M 25 50 L 55 50',
    ],
  },

  cockroachdb: {
    name: 'cockroachdb',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Bug body (oval)
      'M 50 30 Q 72 30 72 55 Q 72 80 50 80 Q 28 80 28 55 Q 28 30 50 30',
      // Head
      'M 40 30 Q 40 18 50 18 Q 60 18 60 30',
      // Antennae left
      'M 42 20 L 30 8',
      // Antennae right
      'M 58 20 L 70 8',
      // Left legs
      'M 28 42 L 15 35',
      'M 28 55 L 12 55',
      'M 28 68 L 15 75',
      // Right legs
      'M 72 42 L 85 35',
      'M 72 55 L 88 55',
      'M 72 68 L 85 75',
      // Body line
      'M 50 30 L 50 78',
    ],
  },

  influxdb: {
    name: 'influxdb',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Cylinder top ellipse
      'M 15 25 Q 15 15 50 15 Q 85 15 85 25',
      'M 15 25 Q 15 35 50 35 Q 85 35 85 25',
      // Cylinder sides
      'M 15 25 L 15 75',
      'M 85 25 L 85 75',
      // Cylinder bottom
      'M 15 75 Q 15 85 50 85 Q 85 85 85 75',
      // Time-series wave inside
      'M 22 50 Q 30 38 38 50 Q 46 62 54 50 Q 62 38 70 50 Q 78 62 80 50',
    ],
  },

  // === MESSAGE QUEUES & STREAMING ===

  rabbitmq: {
    name: 'rabbitmq',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Head circle
      'M 50 65 A 20 20 0 1 1 49.99 65 Z',
      // Left ear
      'M 38 45 L 30 8 Q 28 5 33 8 L 42 38',
      // Right ear
      'M 58 45 L 68 8 Q 70 5 72 8 L 62 38',
      // Left eye
      'M 43 55 A 3 3 0 1 1 42.99 55 Z',
      // Right eye
      'M 57 55 A 3 3 0 1 1 56.99 55 Z',
      // Nose
      'M 48 63 L 52 63 L 50 67 Z',
      // Whiskers left
      'M 38 62 L 22 58',
      'M 38 65 L 22 68',
      // Whiskers right
      'M 62 62 L 78 58',
      'M 62 65 L 78 68',
    ],
  },

  nats: {
    name: 'nats',
    viewBox: { width: 100, height: 100 },
    paths: [
      // N-shape
      'M 20 80 L 20 20 L 70 80 L 70 20',
      // Connection dot top-left
      'M 20 20 A 5 5 0 1 1 19.99 20 Z',
      // Connection dot bottom-right
      'M 70 80 A 5 5 0 1 1 69.99 80 Z',
      // Connection dot top-right
      'M 70 20 A 5 5 0 1 1 69.99 20 Z',
      // Connection dot bottom-left
      'M 20 80 A 5 5 0 1 1 19.99 80 Z',
      // Horizontal connection line
      'M 75 50 L 90 50',
      // Right endpoint dot
      'M 90 50 A 4 4 0 1 1 89.99 50 Z',
    ],
  },

  pulsar: {
    name: 'pulsar',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Star center
      'M 50 42 A 8 8 0 1 1 49.99 42 Z',
      // Beam 1 (up)
      'M 50 34 L 50 5',
      // Beam 2 (up-right)
      'M 56 36 L 80 12',
      // Beam 3 (right)
      'M 58 42 L 90 42',
      // Beam 4 (down-right)
      'M 56 48 L 80 72',
      // Beam 5 (down)
      'M 50 50 L 50 85',
      // Beam 6 (down-left)
      'M 44 48 L 20 72',
      // Beam 7 (left)
      'M 42 42 L 10 42',
      // Beam 8 (up-left)
      'M 44 36 L 20 12',
      // Outer glow dots
      'M 50 5 A 3 3 0 1 1 49.99 5 Z',
      'M 90 42 A 3 3 0 1 1 89.99 42 Z',
    ],
  },

  celery: {
    name: 'celery',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Stalk 1
      'M 30 90 L 30 30',
      // Stalk 2
      'M 42 90 L 42 25',
      // Stalk 3
      'M 54 90 L 54 28',
      // Stalk 4
      'M 66 90 L 66 32',
      // Leaf from stalk 1
      'M 30 30 Q 18 18 22 10 Q 28 15 30 30',
      // Leaf from stalk 2
      'M 42 25 Q 38 12 42 5 Q 48 12 42 25',
      // Leaf from stalk 3
      'M 54 28 Q 58 14 62 8 Q 65 18 54 28',
      // Leaf from stalk 4
      'M 66 32 Q 72 20 78 15 Q 78 28 66 32',
      // Bundle tie
      'M 28 75 L 68 75',
    ],
  },

  // === CONTAINER & SERVICE MESH ===

  podman: {
    name: 'podman',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Pod outer box
      'M 10 15 L 90 15 L 90 85 L 10 85 Z',
      // Pod label bar
      'M 10 30 L 90 30',
      // Container 1
      'M 18 38 L 42 38 L 42 60 L 18 60 Z',
      // Container 2
      'M 50 38 L 82 38 L 82 60 L 50 60 Z',
      // Container 3
      'M 18 65 L 52 65 L 52 78 L 18 78 Z',
      // Container lines
      'M 22 48 L 38 48',
      'M 54 48 L 78 48',
      // Pod label text line
      'M 18 22 L 50 22',
    ],
  },

  istio: {
    name: 'istio',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Sail shape (main triangle)
      'M 50 5 L 80 90 L 50 75 Z',
      // Sail inner detail
      'M 50 20 L 70 80 L 50 70 Z',
      // Second sail layer (left)
      'M 50 5 L 20 90 L 50 75 Z',
      // Wave/water line
      'M 10 90 Q 30 82 50 90 Q 70 98 90 90',
      // Mast
      'M 50 5 L 50 90',
    ],
  },

  envoy: {
    name: 'envoy',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Shield outline
      'M 50 8 L 85 22 L 85 55 Q 85 80 50 95 Q 15 80 15 55 L 15 22 Z',
      // Shield inner
      'M 50 18 L 75 28 L 75 52 Q 75 72 50 82 Q 25 72 25 52 L 25 28 Z',
      // Arrow entering left
      'M 5 50 L 38 50',
      // Arrow exiting right
      'M 62 50 L 95 50',
      // Arrow heads
      'M 32 44 L 38 50 L 32 56',
      'M 89 44 L 95 50 L 89 56',
    ],
  },

  linkerd: {
    name: 'linkerd',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Mesh grid - horizontal lines
      'M 10 25 L 90 25',
      'M 10 50 L 90 50',
      'M 10 75 L 90 75',
      // Mesh grid - vertical lines
      'M 25 10 L 25 90',
      'M 50 10 L 50 90',
      'M 75 10 L 75 90',
      // Chain link nodes at intersections
      'M 25 25 A 5 5 0 1 1 24.99 25 Z',
      'M 50 50 A 5 5 0 1 1 49.99 50 Z',
      'M 75 25 A 5 5 0 1 1 74.99 25 Z',
      'M 25 75 A 5 5 0 1 1 24.99 75 Z',
      'M 75 75 A 5 5 0 1 1 74.99 75 Z',
    ],
  },

  k3s: {
    name: 'k3s',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Mini Kubernetes wheel (outer)
      'M 35 35 A 20 20 0 1 1 34.99 35 Z',
      // Mini wheel inner
      'M 35 25 A 10 10 0 1 1 34.99 25 Z',
      // Spokes (3 for "3" in k3s)
      'M 35 15 L 35 25',
      'M 47 41 L 42 35',
      'M 23 41 L 28 35',
      // "3" text shape
      'M 60 18 L 78 18 Q 85 18 85 28 Q 85 38 75 38',
      'M 75 38 Q 85 38 85 48 Q 85 58 78 58 L 60 58',
      // "s" curve
      'M 78 65 Q 65 65 65 72 Q 65 80 78 80 Q 88 80 88 87 Q 88 95 75 95',
    ],
  },

  openshift: {
    name: 'openshift',
    viewBox: { width: 100, height: 100 },
    paths: [
      // Main circle
      'M 50 10 A 40 40 0 1 1 49.99 10 Z',
      // Up arrow body
      'M 50 75 L 50 30',
      // Up arrow head
      'M 35 45 L 50 25 L 65 45',
      // Inner partial circle (OpenShift logo detail)
      'M 50 20 A 30 30 0 1 1 25 62',
      // Hat/cap on arrow
      'M 38 28 L 50 15 L 62 28',
    ],
  },
};
