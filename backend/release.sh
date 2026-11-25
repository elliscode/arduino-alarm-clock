#!/bin/bash
# Zips backend/lambda/ and pushes it to the Lambda. Only boto3 + stdlib are
# used, and boto3 ships with the Lambda runtime, so there's no build step.
set -e
cd "$(dirname "$0")/lambda"
TIMESTAMP=$(date +%s)
zip -vr ../lambda-release-${TIMESTAMP}.zip . -x "*.DS_Store" -x "*__pycache__*"
cd ../
aws lambda update-function-code --function-name=arduino-alarm-clock-api --zip-file=fileb://lambda-release-${TIMESTAMP}.zip --no-cli-pager
