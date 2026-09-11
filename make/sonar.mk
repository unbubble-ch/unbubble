# Static analysis over the whole polyglot tree, on a SonarQube that runs
# entirely on this machine. The analysers ship inside the server image and the
# scanner fetches them from that server, so once the images are pulled nothing
# in this loop touches the internet.

.PHONY: sonar-pull
sonar-pull: ## Fetch the SonarQube images (the only step here that needs a network)
	docker pull sonarqube:community
	docker pull postgres:17-alpine
	docker pull sonarsource/sonar-scanner-cli:latest

.PHONY: sonar-up
sonar-up: ## Start the local SonarQube and mint an analysis token
	@./deploy/sonarqube/preflight.sh
	$(SONAR_COMPOSE) up -d
	@./deploy/sonarqube/bootstrap.sh
	@./deploy/sonarqube/apply-exceptions.sh

.PHONY: sonar-down
sonar-down: ## Stop the local SonarQube, keeping its analysis history
	$(SONAR_COMPOSE) down

.PHONY: sonar-logs
sonar-logs: ## Follow the SonarQube logs
	$(SONAR_COMPOSE) logs -f sonarqube

.PHONY: sonar-reset
sonar-reset: ## Throw the SonarQube instance away, history and credentials included
	$(SONAR_COMPOSE) down -v
	rm -rf .sonar

.PHONY: sonar-coverage
sonar-coverage: ## Run the Python tests and write the coverage report Sonar reads
	@mkdir -p .sonar
	uv run pytest \
		--cov=unbubble_core --cov=unbubble_api --cov=unbubble_pipeline \
		--cov-report=xml:.sonar/coverage.xml

.PHONY: sonar-scan
sonar-scan: ## Analyse the working tree (ARGS="-Dsonar.verbose=true")
	./deploy/sonarqube/scan.sh $(ARGS)

.PHONY: sonar
sonar: sonar-coverage sonar-scan ## Measure coverage, then analyse
	@echo "http://localhost:$${SONAR_PORT:-9001}/dashboard?id=unbubble"
	@echo "complexity findings: deploy/sonarqube/README-complexity.md"
