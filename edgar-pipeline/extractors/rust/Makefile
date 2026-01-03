.PHONY: build release clean test docker push

# Default target
all: build

# Build in debug mode
build:
	cargo build

# Build in release mode
release:
	cargo build --release

# Run tests
test:
	cargo test

# Clean build artifacts
clean:
	cargo clean

# Format code
fmt:
	cargo fmt

# Run clippy lints
lint:
	cargo clippy -- -D warnings

# Build Docker image
docker:
	docker build -t edgar-extractor:latest .

# Build for AWS (linux/arm64)
docker-arm:
	docker buildx build --platform linux/arm64 -t edgar-extractor:latest .

# Run locally with sample file
run-local:
	cargo run -- \
		--accession-number "0001325878-26-000002" \
		--cik "0001325878" \
		--form-type "8-K" \
		--dry-run

# Push to ECR (requires AWS credentials)
push:
	@echo "Tagging and pushing to ECR..."
	@aws ecr get-login-password --region us-east-1 | docker login --username AWS --password-stdin $(ECR_REPO)
	docker tag edgar-extractor:latest $(ECR_REPO)/edgar-extractor:latest
	docker push $(ECR_REPO)/edgar-extractor:latest

# Show help
help:
	@echo "Available targets:"
	@echo "  build      - Build in debug mode"
	@echo "  release    - Build in release mode"
	@echo "  test       - Run tests"
	@echo "  clean      - Clean build artifacts"
	@echo "  fmt        - Format code"
	@echo "  lint       - Run clippy lints"
	@echo "  docker     - Build Docker image"
	@echo "  docker-arm - Build Docker image for ARM64"
	@echo "  run-local  - Run locally with dry-run"
	@echo "  push       - Push to ECR (set ECR_REPO env var)"
