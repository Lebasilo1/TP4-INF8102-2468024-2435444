import boto3
from botocore.exceptions import ClientError
import json

REGION = "us-east-1"
AZ1 = "us-east-1a"
AZ2 = "us-east-1b"
KEY_NAME = "polystudent-keypair"   
AMI_ID = "ami-0ff8a91507f77f867"
INSTANCE_TYPE = "t2.micro"

# Subnets de TON VPC (public / private, AZ1 / AZ2)
PUBLIC_SUBNET_1_ID = "subnet-06725ad46ed28e420"    
PUBLIC_SUBNET_2_ID = "subnet-08f150f2fc94c3059"
PRIVATE_SUBNET_1_ID = "subnet-0158f970f7edbba30"
PRIVATE_SUBNET_2_ID = "subnet-08493fc819b152430"

# Security Group à utiliser sur toutes les instances (même VPC)
SECURITY_GROUP_ID = "sg-06a19814bf7acad03"       
IAM_INSTANCE_PROFILE_NAME = "LabInstanceProfile"

# Disque root
DEVICE_NAME = "/dev/sda1"
VOLUME_SIZE = 80
DELETE_ON_TERMINATION = False

# CloudWatch : seuil de l’alarme
NETWORK_PACKETS_IN_THRESHOLD = 1000  
PERIOD_SECONDS = 60                   
EVALUATION_PERIODS = 1                


def launch_instance(ec2_client, subnet_id, az, name_tag):
    """
    Lance une instance EC2 dans un subnet donné, avec LabInstanceProfile
    (qui contient le rôle LabRole), et retourne l'InstanceId.
    """
    print(f"[*] Lancement de l'instance : {name_tag} dans {subnet_id} ({az})")

    try:
        response = ec2_client.run_instances(
            ImageId=AMI_ID,
            InstanceType=INSTANCE_TYPE,
            KeyName=KEY_NAME,
            Placement={"AvailabilityZone": az},
            SecurityGroupIds=[SECURITY_GROUP_ID],
            SubnetId=subnet_id,
            IamInstanceProfile={"Name": IAM_INSTANCE_PROFILE_NAME},
            BlockDeviceMappings=[
                {
                    "DeviceName": DEVICE_NAME,
                    "Ebs": {
                        "VolumeSize": VOLUME_SIZE,
                        "DeleteOnTermination": DELETE_ON_TERMINATION
                    }
                }
            ],
            MinCount=1,
            MaxCount=1,
            TagSpecifications=[
                {
                    "ResourceType": "instance",
                    "Tags": [
                        {"Key": "Name", "Value": name_tag}
                    ]
                }
            ]
        )
    except ClientError as e:
        print(f"[ERREUR AWS] Impossible de lancer {name_tag} : {e}")
        return None

    instance = response["Instances"][0]
    instance_id = instance["InstanceId"]
    print(f"    - Instance {name_tag} lancée avec InstanceId = {instance_id}")
    return instance_id


def wait_for_instances_running(ec2_client, instance_ids):
    """
    Attend que toutes les instances passent à l'état RUNNING
    (ou affiche un avertissement si ce n'est pas le cas).
    """
    print("\n[*] Attente que toutes les instances soient en état 'running'...")
    waiter = ec2_client.get_waiter("instance_running")

    try:
        waiter.wait(InstanceIds=instance_ids)
        print("[✓] Toutes les instances sont en état RUNNING.")
    except Exception as e:
        print("[AVERTISSEMENT] Certaines instances n'ont pas atteint 'running'.")
        print(f" Raison du waiter : {e}")
        print("  On continue quand même pour afficher les détails.\n")


def create_cw_alarm_for_instance(cw_client, instance_id, alarm_name_prefix="EC2-NetworkPacketsIn"):
    """
    Crée une alarme CloudWatch sur NetworkPacketsIn pour une instance.
    Seuil : 1000 pkts/sec sur la moyenne.
    """
    alarm_name = f"{alarm_name_prefix}-{instance_id}"

    print(f"[*] Création de l'alarme CloudWatch pour {instance_id} ({alarm_name})")

    try:
        cw_client.put_metric_alarm(
            AlarmName=alarm_name,
            AlarmDescription="Alarm on NetworkPacketsIn > 1000 pkts/sec (ingress traffic)",
            Namespace="AWS/EC2",
            MetricName="NetworkPacketsIn",
            Dimensions=[
                {"Name": "InstanceId", "Value": instance_id}
            ],
            Statistic="Average",
            Period=PERIOD_SECONDS,
            EvaluationPeriods=EVALUATION_PERIODS,
            Threshold=NETWORK_PACKETS_IN_THRESHOLD,
            ComparisonOperator="GreaterThanThreshold",
            TreatMissingData="notBreaching"
        )
    except ClientError as e:
        print(f"[ERREUR AWS] Impossible de créer l'alarme pour {instance_id} : {e}")
        return None

    return alarm_name


def main():
    ec2 = boto3.client("ec2", region_name=REGION)
    cw = boto3.client("cloudwatch", region_name=REGION)

    #  LANCER LES 4 INSTANCES (2 PUBLIQUES, 2 PRIVÉES)
 
    instance_ids = []

    # Public AZ1
    inst_pub_az1 = launch_instance(
        ec2,
        subnet_id=PUBLIC_SUBNET_1_ID,
        az=AZ1,
        name_tag="polystudent-public-az1"
    )
    if inst_pub_az1:
        instance_ids.append(inst_pub_az1)

    # Public AZ2
    inst_pub_az2 = launch_instance(
        ec2,
        subnet_id=PUBLIC_SUBNET_2_ID,
        az=AZ2,
        name_tag="polystudent-public-az2"
    )
    if inst_pub_az2:
        instance_ids.append(inst_pub_az2)

    # Private AZ1
    inst_priv_az1 = launch_instance(
        ec2,
        subnet_id=PRIVATE_SUBNET_1_ID,
        az=AZ1,
        name_tag="polystudent-private-az1"
    )
    if inst_priv_az1:
        instance_ids.append(inst_priv_az1)

    # Private AZ2
    inst_priv_az2 = launch_instance(
        ec2,
        subnet_id=PRIVATE_SUBNET_2_ID,
        az=AZ2,
        name_tag="polystudent-private-az2"
    )
    if inst_priv_az2:
        instance_ids.append(inst_priv_az2)

    if not instance_ids:
        print("[ERREUR] Aucune instance n'a été lancée. Arrêt.")
        return
        
    wait_for_instances_running(ec2, instance_ids)

    #  CRÉER LES ALARMES CLOUDWATCH POUR CHAQUE INSTANCE
    alarm_names = []
    for iid in instance_ids:
        alarm_name = create_cw_alarm_for_instance(cw, iid)
        if alarm_name:
            alarm_names.append(alarm_name)

    #  AFFICHER DÉTAILS DES INSTANCES + ALARMES
    print("\n===== PROOF: EC2 INSTANCES DETAILS =====")
    try:
        desc = ec2.describe_instances(InstanceIds=instance_ids)
        print(json.dumps(desc["Reservations"], indent=2, default=str))
    except ClientError as e:
        print(f"[ERREUR AWS describe_instances] {e}")
    print("========================================\n")

    if alarm_names:
        print("===== PROOF: CLOUDWATCH ALARMS CREATED =====")
        try:
            alarms = cw.describe_alarms(AlarmNames=alarm_names)
            print(json.dumps(alarms.get("MetricAlarms", []), indent=2, default=str))
        except ClientError as e:
            print(f"[ERREUR AWS describe_alarms] {e}")
        print("===========================================\n")

    print("4 instances EC2 (2 publiques, 2 privées) créées avec LabRole (via LabInstanceProfile)")
    print("et alarmes CloudWatch sur NetworkPacketsIn > 1000 pkts/sec.")


if __name__ == "__main__":
    main()
