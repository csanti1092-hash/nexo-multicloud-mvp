#!/usr/bin/env bash
# Preflight AWS: valida identidad, plan de la cuenta (Free/Paid), cuotas y permisos
# ANTES de desplegar. No crea recursos. Resultado: evidence/preflight/aws-<ts>.json
source "$(dirname "$0")/../lib.sh"
need aws jq
REGION="${AWS_REGION:-us-east-1}"
OUT="$EVIDENCE_DIR/preflight"; mkdir -p "$OUT"
REPORT="$OUT/aws-$(timestamp).json"
declare -A R

c_info "Identidad"
ID=$(aws sts get-caller-identity --output json) || die "Sin credenciales AWS (aws configure / aws sso login)"
ARN=$(jq -r .Arn <<<"$ID"); ACCOUNT=$(jq -r .Account <<<"$ID")
echo "  $ARN"
R[identity]="$ARN"
if [[ "$ARN" == *":root" ]]; then c_warn "Usando usuario ROOT: cree/usar un usuario IAM (p.ej. admin-terraform) con MFA"; R[root]=true; fi
if [[ "$ARN" == *"voclabs"* || "$ARN" == *"LabRole"* ]]; then
  c_warn "AWS Academy Learner Lab detectado: no permite crear roles IAM (este MVP requiere roles por función). Use una cuenta propia."
  R[academy]=true
fi

c_info "Plan de la cuenta (Free/Paid)"
PLAN=$(aws freetier get-account-plan-state --region us-east-1 --output json 2>/dev/null || echo '{}')
R[account_plan]=$(jq -c . <<<"$PLAN")
jq -r '"  plan: \(.accountPlanType // "desconocido (CLI antigua o cuenta clásica)") · estado: \(.accountPlanStatus // "-")"' <<<"$PLAN"
echo "  Servicios del MVP incluidos en el Free plan: Lambda, API Gateway, Step Functions, DynamoDB, SQS, EventBridge, S3, CloudFront, X-Ray, CloudWatch, Secrets Manager, Budgets, IAM, STS."

c_info "Cuotas relevantes"
CONC=$(aws lambda get-account-settings --region "$REGION" --query 'AccountLimit.ConcurrentExecutions' --output text 2>/dev/null || echo "?")
echo "  Lambda concurrencia de cuenta: $CONC"
R[lambda_concurrency]="$CONC"
if [[ "$CONC" != "?" && "$CONC" -le 10 ]]; then
  c_warn "Concurrencia = $CONC (cuenta nueva). El MVP NO reserva concurrencia; usa maximum_concurrency de SQS (PAT06). Puede solicitar aumento en Service Quotas."
fi
APIGW_ROLE=$(aws apigateway get-account --region "$REGION" --query cloudwatchRoleArn --output text 2>/dev/null || echo "None")
R[apigw_cloudwatch_role]="$APIGW_ROLE"
[[ "$APIGW_ROLE" != "None" && -n "$APIGW_ROLE" ]] && c_warn "La cuenta ya tiene rol CloudWatch de API Gateway: use enable_api_access_logs=false para no sobrescribirlo" || echo "  API Gateway: sin rol de logs (Terraform lo crea)"

c_info "Permisos (simulación IAM sobre el principal actual)"
ACTIONS=(lambda:CreateFunction iam:CreateRole iam:PutRolePolicy iam:PassRole apigateway:POST states:CreateStateMachine
  dynamodb:CreateTable sqs:CreateQueue events:CreateEventBus s3:CreateBucket cloudfront:CreateDistribution
  secretsmanager:CreateSecret budgets:ModifyBudget logs:CreateLogGroup xray:PutTraceSegments
  iam:CreateOpenIDConnectProvider)
SIM_ARN="$ARN"
if [[ "$ARN" == *":assumed-role/"* ]]; then
  ROLE=$(cut -d/ -f2 <<<"$ARN"); SIM_ARN="arn:aws:iam::$ACCOUNT:role/$ROLE"
fi
if [[ "$ARN" == *":root" ]]; then
  echo "  root: permisos completos (no se simula)"; R[permissions]="root"
else
  SIM=$(aws iam simulate-principal-policy --policy-source-arn "$SIM_ARN" --action-names "${ACTIONS[@]}" --output json 2>/dev/null || echo '')
  if [[ -z "$SIM" ]]; then
    c_warn "No se pudo simular (falta iam:SimulatePrincipalPolicy). Se validará en el plan."
    R[permissions]="unknown"
  else
    jq -r '.EvaluationResults[] | "  \(if .EvalDecision=="allowed" then "✔" else "✖" end) \(.EvalActionName) (\(.EvalDecision))"' <<<"$SIM"
    DENIED=$(jq '[.EvaluationResults[] | select(.EvalDecision!="allowed")] | length' <<<"$SIM")
    R[permissions]="denied=$DENIED"
    [[ "$DENIED" -gt 0 ]] && c_warn "$DENIED acciones denegadas: revisar docs/03-matriz-viabilidad.md"
  fi
fi

c_info "Región"
aws ec2 describe-availability-zones --region "$REGION" --query 'length(AvailabilityZones)' --output text >/dev/null 2>&1 \
  && echo "  $REGION disponible" || c_warn "No se pudo consultar $REGION"

jq -n --arg ts "$(timestamp)" --arg acct "$ACCOUNT" --arg region "$REGION" \
  --argjson r "$(for k in "${!R[@]}"; do jq -n --arg k "$k" --arg v "${R[$k]}" '{($k): $v}'; done | jq -s add)" \
  '{cloud:"aws", timestamp:$ts, account:$acct, region:$region, results:$r}' > "$REPORT"
c_ok "Reporte: ${REPORT#$ROOT/}"
