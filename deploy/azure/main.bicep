// Azure deployment sketch for Chapter 100. NOT VALIDATED: no az CLI was run against this file in the build.
// Run `az bicep build --file main.bicep` before use. Secrets are passed as secure parameters, never in code.

@description('Azure region for all resources.')
param location string = resourceGroup().location

@description('Short prefix for resource names (lowercase letters and digits).')
param prefix string = 'ch100rag'

@description('Container image for the backend services (built from backend/Dockerfile).')
param backendImage string

@description('Container image for the nginx UI (built from frontend/Dockerfile).')
param frontendImage string

@secure()
@description('PostgreSQL administrator password.')
param postgresAdminPassword string

@secure()
@description('Key for HMAC identity tokens (IDENTITY_SECRET).')
param identitySecret string

@secure()
@description('Key for signing policy decisions (DECISION_SIGNING_KEY).')
param decisionSigningKey string

@secure()
@description('Shared secret for service-to-service calls (SERVICE_SECRET).')
param serviceSecret string

@description('Chat model deployed to Azure OpenAI.')
param chatModelName string = 'gpt-4o-mini'

@description('Feature flag: use Azure OpenAI embeddings (FF_AZURE_EMBEDDINGS_ENABLED).')
param ffAzureEmbeddingsEnabled bool = true

@description('Feature flag: use Azure OpenAI chat for answers (FF_AZURE_CHAT_ENABLED).')
param ffAzureChatEnabled bool = false

var uniq = uniqueString(resourceGroup().id)
var logName = '${prefix}-log-${uniq}'
var envName = '${prefix}-env-${uniq}'
var pgName = '${prefix}-pg-${uniq}'
var aoaiName = '${prefix}-aoai-${uniq}'

resource logs 'Microsoft.OperationalInsights/workspaces@2023-09-01' = {
  name: logName
  location: location
  properties: {
    sku: { name: 'PerGB2018' }
    retentionInDays: 30
  }
}

resource cae 'Microsoft.App/managedEnvironments@2024-03-01' = {
  name: envName
  location: location
  properties: {
    appLogsConfiguration: {
      destination: 'log-analytics'
      logAnalyticsConfiguration: {
        customerId: logs.properties.customerId
        sharedKey: logs.listKeys().primarySharedKey
      }
    }
  }
}

// PostgreSQL Flexible Server with the vector extension allow-listed and created in the application database.
resource pg 'Microsoft.DBforPostgreSQL/flexibleServers@2024-08-01' = {
  name: pgName
  location: location
  sku: {
    name: 'Standard_B2ms'
    tier: 'Burstable'
  }
  properties: {
    version: '16'
    administratorLogin: 'rkadmin'
    administratorLoginPassword: postgresAdminPassword
    storage: { storageSizeGB: 32 }
    backup: { backupRetentionDays: 7, geoRedundantBackup: 'Disabled' }
    highAvailability: { mode: 'Disabled' }
  }
}

resource pgExtensions 'Microsoft.DBforPostgreSQL/flexibleServers/configurations@2024-08-01' = {
  parent: pg
  name: 'azure.extensions'
  properties: {
    value: 'VECTOR'
    source: 'user-override'
  }
}

resource pgDb 'Microsoft.DBforPostgreSQL/flexibleServers/databases@2024-08-01' = {
  parent: pg
  name: 'retail_rag'
  properties: {
    charset: 'UTF8'
    collation: 'en_US.utf8'
  }
}

// Azure OpenAI with an embedding deployment (text-embedding-3-large, requested at 1536 dimensions by the app)
// and a chat deployment.
resource aoai 'Microsoft.CognitiveServices/accounts@2024-10-01' = {
  name: aoaiName
  location: location
  kind: 'OpenAI'
  sku: { name: 'S0' }
  properties: {
    customSubDomainName: aoaiName
    publicNetworkAccess: 'Enabled'
  }
}

resource embeddingDeployment 'Microsoft.CognitiveServices/accounts/deployments@2024-10-01' = {
  parent: aoai
  name: 'text-embedding-3-large'
  sku: { name: 'Standard', capacity: 50 }
  properties: {
    model: { format: 'OpenAI', name: 'text-embedding-3-large', version: '1' }
  }
}

resource chatDeployment 'Microsoft.CognitiveServices/accounts/deployments@2024-10-01' = {
  parent: aoai
  name: chatModelName
  sku: { name: 'Standard', capacity: 10 }
  properties: {
    model: { format: 'OpenAI', name: chatModelName, version: '2024-07-18' }
  }
  dependsOn: [ embeddingDeployment ]
}

var commonSecrets = [
  { name: 'database-url', value: 'postgresql://rkadmin:${postgresAdminPassword}@${pg.properties.fullyQualifiedDomainName}:5432/retail_rag?sslmode=require' }
  { name: 'identity-secret', value: identitySecret }
  { name: 'decision-signing-key', value: decisionSigningKey }
  { name: 'service-secret', value: serviceSecret }
]

var commonEnv = [
  { name: 'DATABASE_URL', secretRef: 'database-url' }
  { name: 'IDENTITY_SECRET', secretRef: 'identity-secret' }
  { name: 'DECISION_SIGNING_KEY', secretRef: 'decision-signing-key' }
  { name: 'SERVICE_SECRET', secretRef: 'service-secret' }
  { name: 'FF_AZURE_EMBEDDINGS_ENABLED', value: string(ffAzureEmbeddingsEnabled) }
  { name: 'FF_AZURE_CHAT_ENABLED', value: string(ffAzureChatEnabled) }
  { name: 'AZURE_OPENAI_ENDPOINT', value: aoai.properties.endpoint }
  { name: 'AZURE_OPENAI_EMBEDDING_DEPLOYMENT', value: 'text-embedding-3-large' }
  { name: 'AZURE_OPENAI_CHAT_DEPLOYMENT', value: chatModelName }
]

resource control 'Microsoft.App/containerApps@2024-03-01' = {
  name: '${prefix}-control-${uniq}'
  location: location
  properties: {
    managedEnvironmentId: cae.id
    configuration: {
      ingress: { external: false, targetPort: 8001, transport: 'http' }
      secrets: commonSecrets
    }
    template: {
      containers: [
        {
          name: 'control-plane'
          image: backendImage
          command: [ 'uvicorn', 'app.control_plane.api:app', '--host', '0.0.0.0', '--port', '8001' ]
          env: commonEnv
          resources: { cpu: json('0.5'), memory: '1Gi' }
        }
      ]
      scale: { minReplicas: 1, maxReplicas: 2 }
    }
  }
}

resource data 'Microsoft.App/containerApps@2024-03-01' = {
  name: '${prefix}-data-${uniq}'
  location: location
  properties: {
    managedEnvironmentId: cae.id
    configuration: {
      ingress: { external: false, targetPort: 8000, transport: 'http' }
      secrets: commonSecrets
    }
    template: {
      containers: [
        {
          name: 'data-plane'
          image: backendImage
          command: [ 'uvicorn', 'app.data_plane.api:app', '--host', '0.0.0.0', '--port', '8000' ]
          env: union(commonEnv, [ { name: 'CONTROL_PLANE_URL', value: 'http://${control.name}:8001' } ])
          resources: { cpu: json('0.5'), memory: '1Gi' }
        }
      ]
      scale: { minReplicas: 1, maxReplicas: 2 }
    }
  }
}

resource ui 'Microsoft.App/containerApps@2024-03-01' = {
  name: '${prefix}-ui-${uniq}'
  location: location
  properties: {
    managedEnvironmentId: cae.id
    configuration: {
      ingress: { external: true, targetPort: 80, transport: 'http' }
    }
    template: {
      containers: [
        { name: 'frontend', image: frontendImage, resources: { cpu: json('0.25'), memory: '0.5Gi' } }
      ]
      scale: { minReplicas: 1, maxReplicas: 2 }
    }
  }
}

output uiUrl string = 'https://${ui.properties.configuration.ingress.fqdn}'
output postgresHost string = pg.properties.fullyQualifiedDomainName
output openAiEndpoint string = aoai.properties.endpoint
