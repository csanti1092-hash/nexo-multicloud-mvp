# Universidad Nexo Global · MVP multinube — atajos (ver docs/09-runbook-despliegue.md)
SHELL := /bin/bash
.DEFAULT_GOAL := help
STACKS := aws gcp-base azure gcp-run

help: ## Lista de comandos
	@grep -E '^[a-zA-Z0-9_%-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN{FS=":.*?## "}{printf "  \033[36m%-18s\033[0m %s\n",$$1,$$2}'

test: ## Pruebas unitarias/contrato (sin nube)
	python -m pytest -q
lint: ## Ruff + terraform fmt + políticas sobre fixtures
	ruff check aws gcp azure tests
	terraform fmt -check -recursive infra
	conftest verify --policy policies/terraform || true
	conftest test --policy policies/terraform policies/fixtures/plan_good.json
preflight: ## Valida permisos/cuotas en AWS, GCP y Azure (no crea recursos)
	bash scripts/preflight/aws.sh; bash scripts/preflight/gcp.sh || true; bash scripts/preflight/azure.sh || true
bootstrap: ## Backend de estado S3 (una vez)
	bash scripts/bootstrap.sh
configure: ## Genera *.tfvars desde .nexo.env (no sobrescribe)
	bash scripts/configure.sh
plan-%: ## Plan de un stack: make plan-aws | plan-gcp-base | plan-azure | plan-gcp-run
	bash scripts/tf.sh $* plan
apply-%: ## Apply de un stack con confirmación
	bash scripts/tf.sh $* apply
deploy: ## Despliegue progresivo completo (fases 0-7)
	bash scripts/deploy.sh all
frontend: ## Publica la SPA
	bash scripts/publish-frontend.sh
seed: ## Datos de prueba + jobs GCP
	bash scripts/seed.sh
smoke: ## Smoke test E2E
	python3 tests/e2e/smoke.py
acceptance: ## Criterios AC01–AC25 contra el despliegue (evidence/acceptance-*.json)
	python3 tests/e2e/acceptance.py
drift: ## Segundo plan sin cambios inesperados
	@for s in $(STACKS); do bash scripts/tf.sh $$s drift || true; done
evidence: ## Exporta inventario/outputs no sensibles
	bash scripts/evidence.sh
credentials: ## Muestra cuentas de demo y contraseña (Secrets Manager)
	bash scripts/credentials.sh
destroy: ## Destruye todo (orden inverso; conserva backend)
	bash scripts/destroy.sh
