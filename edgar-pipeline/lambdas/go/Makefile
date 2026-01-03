.PHONY: build clean deploy test

# Output directory for Lambda binaries
BUILD_DIR := build

# Lambda function names
FUNCTIONS := rss-poller downloader

# Build all Lambda functions
build: $(FUNCTIONS)

$(FUNCTIONS):
	@echo "Building $@..."
	@mkdir -p $(BUILD_DIR)/$@
	GOOS=linux GOARCH=arm64 CGO_ENABLED=0 go build -tags lambda.norpc -ldflags="-s -w" -o $(BUILD_DIR)/$@/bootstrap ./cmd/$@
	@cd $(BUILD_DIR)/$@ && zip -j $@.zip bootstrap
	@echo "Built $(BUILD_DIR)/$@/$@.zip"

# Build for local testing (native OS)
build-local:
	@echo "Building for local testing..."
	@mkdir -p $(BUILD_DIR)/local
	@go build -o $(BUILD_DIR)/local/rss-poller ./cmd/rss-poller
	@go build -o $(BUILD_DIR)/local/downloader ./cmd/downloader

# Clean build artifacts
clean:
	@rm -rf $(BUILD_DIR)
	@echo "Cleaned build directory"

# Run tests
test:
	go test -v ./...

# Tidy dependencies
tidy:
	go mod tidy

# Format code
fmt:
	go fmt ./...

# Lint code
lint:
	golangci-lint run

# Download dependencies
deps:
	go mod download

# Build and copy to CDK assets directory
package: build
	@echo "Packaging Lambda functions..."
	@mkdir -p ../../../cdk/assets
	@cp $(BUILD_DIR)/rss-poller/rss-poller.zip ../../cdk/assets/
	@cp $(BUILD_DIR)/downloader/downloader.zip ../../cdk/assets/
	@echo "Packaged to cdk/assets/"

# Show help
help:
	@echo "Available targets:"
	@echo "  build       - Build all Lambda functions for AWS (arm64)"
	@echo "  build-local - Build for local testing"
	@echo "  clean       - Remove build artifacts"
	@echo "  test        - Run tests"
	@echo "  tidy        - Tidy go modules"
	@echo "  deps        - Download dependencies"
	@echo "  package     - Build and package for CDK"
