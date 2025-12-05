import boto3
from botocore.exceptions import ClientError

BUCKET_NAME = "polystudents-tp4-python"   
REGION = "us-east-1"
KMS_KEY_ARN = "arn:aws:kms:us-east-1:123994170748:key/2198f729-4a5c-494c-a0c0-62191770439b"

def main():
    s3 = boto3.client("s3", region_name=REGION)
    
    print(f"[*] Création du bucket : {BUCKET_NAME}")
    try:
        s3.create_bucket(
            Bucket=BUCKET_NAME,
            ACL="private",
        )
    except ClientError as e:
        if "BucketAlreadyOwnedByYou" in str(e):
            print("    -> Bucket existant déjà, OK.")
        else:
            raise e
            
    print("[*] Configuration des règles de blocage du public...")
    s3.put_public_access_block(
        Bucket=BUCKET_NAME,
        PublicAccessBlockConfiguration={
            "BlockPublicAcls": True,
            "IgnorePublicAcls": True,
            "BlockPublicPolicy": True,
            "RestrictPublicBuckets": True,
        },
    )

    print("[*] Configuration de l'encryption AWS KMS...")
    s3.put_bucket_encryption(
        Bucket=BUCKET_NAME,
        ServerSideEncryptionConfiguration={
            "Rules": [
                {
                    "ApplyServerSideEncryptionByDefault": {
                        "SSEAlgorithm": "aws:kms",
                        "KMSMasterKeyID": KMS_KEY_ARN
                    }
                }
            ]
        }
    )

    print("[*] Activation du versioning...")
    s3.put_bucket_versioning(
        Bucket=BUCKET_NAME,
        VersioningConfiguration={
            "Status": "Enabled"
        }
    )

    print("\n==================== OUTPUT ====================")
    print(f"Bucket Created! :p → {BUCKET_NAME}")
    print("================================================\n")


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print(f"[ERREUR] {e}")
