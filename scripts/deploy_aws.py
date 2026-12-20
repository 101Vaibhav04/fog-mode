"""Deploy Fog Mode to AWS, or take it all down again.

    python scripts/deploy_aws.py                      # build, deploy the stack, upload the web app
    python scripts/deploy_aws.py --railradar-key      # also copy RAILRADAR_API_KEY from .env into SSM
    python scripts/deploy_aws.py --cloudfront         # serve web/ from S3 + CloudFront (verified accounts)
    python scripts/deploy_aws.py --destroy            # delete everything this script created

Needs the AWS CLI (for `cloudformation package`, which understands the SAM transform) and boto3
(pip install -e ".[dev]"). Uses the AWS CLI profile `fogmode` in ap-south-1 unless told otherwise.
"""

from __future__ import annotations

import argparse
import mimetypes
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / ".build"
STACK = "fogmode"
KEY_PARAM = "/fogmode/railradar-api-key"

TYPES = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8",
         ".css": "text/css; charset=utf-8", ".svg": "image/svg+xml", ".png": "image/png",
         ".woff2": "font/woff2", ".webmanifest": "application/manifest+json", ".json": "application/json"}


def log(msg: str) -> None:
    print(f"==> {msg}", flush=True)


def aws_cli(args: list[str], profile: str, region: str) -> None:
    env = {**os.environ, "AWS_PROFILE": profile, "AWS_REGION": region, "AWS_DEFAULT_REGION": region}
    subprocess.run(["aws", *args], check=True, env=env)


def build_lambda() -> None:
    """The Lambda code is the fogmode package alone: no dependencies (boto3 is in the runtime)."""
    out = BUILD / "lambda"
    shutil.rmtree(out, ignore_errors=True)
    shutil.copytree(ROOT / "src" / "fogmode", out / "fogmode",
                    ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "devserver.py"))
    shutil.copytree(ROOT / "web", out / "web")  # served by the web Lambda when CloudFront is off
    log(f"built {out}")


def ensure_artifact_bucket(session, account: str, region: str) -> str:
    s3 = session.client("s3")
    name = f"fogmode-artifacts-{account}-{region}"
    try:
        s3.head_bucket(Bucket=name)
    except s3.exceptions.ClientError:
        s3.create_bucket(Bucket=name, CreateBucketConfiguration={"LocationConstraint": region})
        s3.put_public_access_block(Bucket=name, PublicAccessBlockConfiguration={
            "BlockPublicAcls": True, "IgnorePublicAcls": True, "BlockPublicPolicy": True,
            "RestrictPublicBuckets": True})
        log(f"created artifact bucket {name}")
    return name


def outputs(session) -> dict[str, str]:
    stack = session.client("cloudformation").describe_stacks(StackName=STACK)["Stacks"][0]
    return {o["OutputKey"]: o["OutputValue"] for o in stack.get("Outputs", [])}


def upload_web(session, out: dict[str, str]) -> None:
    """Upload web/ with exact content types (Windows can map .js to text/plain) and drop stale files."""
    s3 = session.client("s3")
    bucket = out["WebBucketName"]
    web = ROOT / "web"
    keys = set()
    for path in sorted(p for p in web.rglob("*") if p.is_file()):
        key = path.relative_to(web).as_posix()
        keys.add(key)
        ctype = TYPES.get(path.suffix) or mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        # Fonts and icons never change name-for-content; everything else is checked on each visit.
        cache = "public, max-age=604800" if path.suffix in (".woff2", ".png") else "no-cache"
        s3.upload_file(str(path), bucket, key, ExtraArgs={"ContentType": ctype, "CacheControl": cache})
    stale = [o["Key"] for page in s3.get_paginator("list_objects_v2").paginate(Bucket=bucket)
             for o in page.get("Contents", []) if o["Key"] not in keys]
    for key in stale:
        s3.delete_object(Bucket=bucket, Key=key)
    log(f"uploaded {len(keys)} files to s3://{bucket} ({len(stale)} stale removed)")
    cf = session.client("cloudfront")
    cf.create_invalidation(DistributionId=out["DistributionId"], InvalidationBatch={
        "Paths": {"Quantity": 1, "Items": ["/*"]}, "CallerReference": os.urandom(8).hex()})
    log("CloudFront cache refreshed")


def put_railradar_key(session) -> None:
    """Copy the key from .env into SSM Parameter Store as a SecureString. The key is never printed."""
    sys.path.insert(0, str(ROOT / "src"))
    from fogmode.railradar import load_key

    key = load_key(ROOT / ".env")
    if not key:
        log("no RAILRADAR_API_KEY in .env: real trains stay off")
        return
    session.client("ssm").put_parameter(Name=KEY_PARAM, Value=key, Type="SecureString", Overwrite=True,
                                        Description="RailRadar API key for Fog Mode (real trains)")
    log(f"RailRadar key stored in SSM {KEY_PARAM} (encrypted)")


def destroy(session, account: str, region: str) -> None:
    s3 = session.client("s3")
    try:
        bucket = outputs(session).get("WebBucketName")
        if not bucket:
            raise LookupError("none (CloudFront off)")
        for page in s3.get_paginator("list_objects_v2").paginate(Bucket=bucket):
            for o in page.get("Contents", []):
                s3.delete_object(Bucket=bucket, Key=o["Key"])
        log(f"emptied {bucket}")
    except Exception as e:  # stack already gone
        log(f"web bucket: {e}")
    cfn = session.client("cloudformation")
    cfn.delete_stack(StackName=STACK)
    log("deleting the stack (CloudFront takes a few minutes)...")
    cfn.get_waiter("stack_delete_complete").wait(StackName=STACK, WaiterConfig={"Delay": 15, "MaxAttempts": 120})
    artifacts = f"fogmode-artifacts-{account}-{region}"
    try:
        for page in s3.get_paginator("list_objects_v2").paginate(Bucket=artifacts):
            for o in page.get("Contents", []):
                s3.delete_object(Bucket=artifacts, Key=o["Key"])
        s3.delete_bucket(Bucket=artifacts)
    except Exception as e:
        log(f"artifact bucket: {e}")
    try:
        session.client("ssm").delete_parameter(Name=KEY_PARAM)
    except Exception:
        pass
    log("everything Fog Mode created on AWS is gone")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--profile", default="fogmode")
    ap.add_argument("--region", default="ap-south-1")
    ap.add_argument("--railradar-key", action="store_true", help="copy RAILRADAR_API_KEY from .env into SSM")
    ap.add_argument("--email-from", default="", help="an SES-verified sender, to email alerts")
    ap.add_argument("--cloudfront", action="store_true",
                    help="serve web/ from S3 through CloudFront (the AWS account must be verified for CloudFront)")
    ap.add_argument("--web-only", action="store_true", help="CloudFront only: re-upload web/ to S3")
    ap.add_argument("--destroy", action="store_true")
    args = ap.parse_args()

    import boto3

    session = boto3.Session(profile_name=args.profile, region_name=args.region)
    account = session.client("sts").get_caller_identity()["Account"]
    log(f"account {account}, region {args.region}")

    if args.destroy:
        destroy(session, account, args.region)
        return
    if args.railradar_key:
        put_railradar_key(session)
    if not args.web_only:
        build_lambda()
        bucket = ensure_artifact_bucket(session, account, args.region)
        packaged = BUILD / "packaged.yaml"
        aws_cli(["cloudformation", "package", "--template-file", str(ROOT / "infra" / "template.yaml"),
                 "--s3-bucket", bucket, "--s3-prefix", "lambda", "--output-template-file", str(packaged)],
                args.profile, args.region)
        deploy = ["cloudformation", "deploy", "--template-file", str(packaged), "--stack-name", STACK,
                  "--capabilities", "CAPABILITY_IAM", "CAPABILITY_AUTO_EXPAND", "--no-fail-on-empty-changeset",
                  "--tags", "project=fogmode"]
        deploy += ["--parameter-overrides", f"CloudFront={'true' if args.cloudfront else 'false'}"]
        if args.email_from:
            deploy += [f"EmailFrom={args.email_from}"]
        log("deploying the stack (the first time takes about 5-10 minutes, mostly CloudFront)...")
        aws_cli(deploy, args.profile, args.region)
    out = outputs(session)
    if "WebBucketName" in out:
        upload_web(session, out)
    log(f"Fog Mode is live: {out['SiteUrl']}")


if __name__ == "__main__":
    main()
