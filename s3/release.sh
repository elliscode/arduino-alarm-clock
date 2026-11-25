#!/bin/bash
# Pushes the site to the S3 bucket behind CloudFront (DEPLOYMENT_STEPS.md step 2).
set -e
BUCKET=alarm-clock-elliscode-com

cd "$(dirname "$0")"
aws s3 sync . s3://$BUCKET --exclude "*.sh" --exclude "*.DS_Store" --delete
