import boto3
import json
import time
from botocore.exceptions import ClientError

REGION_NAME = "us-east-1"
ENVIRONMENT_NAME = "polystudent-vpc-python"

VPC_CIDR = "10.0.0.0/16"
PUBLIC_SUBNET_1_CIDR = "10.0.0.0/24"
PUBLIC_SUBNET_2_CIDR = "10.0.16.0/24"
PRIVATE_SUBNET_1_CIDR = "10.0.128.0/24"
PRIVATE_SUBNET_2_CIDR = "10.0.144.0/24"

FLOW_LOG_BUCKET = "polystudents-tp4-python"    
FLOW_LOG_PREFIX = "vpc-flow-logs"        


def wait_for_nat_available(ec2_client, nat_gateway_id):
    print(f"[*] Attente que la NAT Gateway {nat_gateway_id} devienne 'available' ...")
    while True:
        resp = ec2_client.describe_nat_gateways(NatGatewayIds=[nat_gateway_id])
        state = resp["NatGateways"][0]["State"]
        print(f"    - État actuel de {nat_gateway_id} : {state}")
        if state == "available":
            break
        elif state in ("failed", "deleting", "deleted"):
            raise RuntimeError(f"NAT Gateway {nat_gateway_id} dans un état invalide: {state}")
        time.sleep(10)


def ensure_flow_logs_bucket_policy():
    """
    Ajoute une policy S3 minimale pour permettre au service
    VPC Flow Logs d’écrire dans le bucket polystudents-tp4-python.
    """
    print("[*] Configuration de la bucket policy pour les VPC Flow Logs...")
    s3 = boto3.client("s3", region_name=REGION_NAME)

    policy_doc = {
        "Version": "2012-10-17",
        "Statement": [
            {
                "Sid": "AllowVPCFlowLogsDelivery",
                "Effect": "Allow",
                "Principal": {
                    "Service": "delivery.logs.amazonaws.com"
                },
                "Action": "s3:PutObject",
                "Resource": f"arn:aws:s3:::{FLOW_LOG_BUCKET}/{FLOW_LOG_PREFIX}/AWSLogs/*",
                "Condition": {
                    "StringEquals": {
                        "s3:x-amz-acl": "bucket-owner-full-control"
                    }
                }
            }
        ]
    }

    try:
        s3.put_bucket_policy(
            Bucket=FLOW_LOG_BUCKET,
            Policy=json.dumps(policy_doc)
        )
        print(" - Bucket policy appliquée pour les VPC Flow Logs.")
    except ClientError as e:
        print(f"[AVERTISSEMENT] Impossible d'appliquer la bucket policy : {e}")


def main():
    ec2 = boto3.client("ec2", region_name=REGION_NAME)
    
    #  Création du VPC.
    print("[*] Création du VPC...")
    vpc_resp = ec2.create_vpc(CidrBlock=VPC_CIDR)
    vpc_id = vpc_resp["Vpc"]["VpcId"]
    print(f"    - VPC créé : {vpc_id}")

    ec2.modify_vpc_attribute(VpcId=vpc_id, EnableDnsSupport={"Value": True})
    ec2.modify_vpc_attribute(VpcId=vpc_id, EnableDnsHostnames={"Value": True})
    ec2.create_tags(Resources=[vpc_id], Tags=[{"Key": "Name", "Value": ENVIRONMENT_NAME}])

    azs = ec2.describe_availability_zones()["AvailabilityZones"]
    if len(azs) < 2:
        raise RuntimeError("Moins de 2 zones de disponibilité dans cette région.")
    az1 = azs[0]["ZoneName"]
    az2 = azs[1]["ZoneName"]
    print(f"[*] AZ sélectionnées : {az1}, {az2}")
 
    # réation des sous-réseaux 
    print("[*] Création des sous-réseaux...")

    pub1 = ec2.create_subnet(
        VpcId=vpc_id,
        CidrBlock=PUBLIC_SUBNET_1_CIDR,
        AvailabilityZone=az1
    )
    public_subnet_1_id = pub1["Subnet"]["SubnetId"]
    ec2.modify_subnet_attribute(
        SubnetId=public_subnet_1_id,
        MapPublicIpOnLaunch={"Value": True}
    )
    ec2.create_tags(
        Resources=[public_subnet_1_id],
        Tags=[{"Key": "Name", "Value": f"{ENVIRONMENT_NAME}-public-subnet-az1"}]
    )
    print(f"    - PublicSubnet1 : {public_subnet_1_id}")

    pub2 = ec2.create_subnet(
        VpcId=vpc_id,
        CidrBlock=PUBLIC_SUBNET_2_CIDR,
        AvailabilityZone=az2
    )
    public_subnet_2_id = pub2["Subnet"]["SubnetId"]
    ec2.modify_subnet_attribute(
        SubnetId=public_subnet_2_id,
        MapPublicIpOnLaunch={"Value": True}
    )
    ec2.create_tags(
        Resources=[public_subnet_2_id],
        Tags=[{"Key": "Name", "Value": f"{ENVIRONMENT_NAME}-public-subnet-az2"}]
    )
    print(f"    - PublicSubnet2 : {public_subnet_2_id}")

    priv1 = ec2.create_subnet(
        VpcId=vpc_id,
        CidrBlock=PRIVATE_SUBNET_1_CIDR,
        AvailabilityZone=az1
    )
    private_subnet_1_id = priv1["Subnet"]["SubnetId"]
    ec2.modify_subnet_attribute(
        SubnetId=private_subnet_1_id,
        MapPublicIpOnLaunch={"Value": False}
    )
    ec2.create_tags(
        Resources=[private_subnet_1_id],
        Tags=[{"Key": "Name", "Value": f"{ENVIRONMENT_NAME}-private-subnet-az1"}]
    )
    print(f"    - PrivateSubnet1 : {private_subnet_1_id}")

    priv2 = ec2.create_subnet(
        VpcId=vpc_id,
        CidrBlock=PRIVATE_SUBNET_2_CIDR,
        AvailabilityZone=az2
    )
    private_subnet_2_id = priv2["Subnet"]["SubnetId"]
    ec2.modify_subnet_attribute(
        SubnetId=private_subnet_2_id,
        MapPublicIpOnLaunch={"Value": False}
    )
    ec2.create_tags(
        Resources=[private_subnet_2_id],
        Tags=[{"Key": "Name", "Value": f"{ENVIRONMENT_NAME}-private-subnet-az2"}]
    )
    print(f"    - PrivateSubnet2 : {private_subnet_2_id}")

    #  réation de l'Internet Gateway et de la route publique
    print("[*] Création de l'Internet Gateway et de la route publique...")
    igw = ec2.create_internet_gateway()
    igw_id = igw["InternetGateway"]["InternetGatewayId"]
    ec2.create_tags(Resources=[igw_id], Tags=[{"Key": "Name", "Value": ENVIRONMENT_NAME}])

    ec2.attach_internet_gateway(InternetGatewayId=igw_id, VpcId=vpc_id)

    rt_pub = ec2.create_route_table(VpcId=vpc_id)
    public_rt_id = rt_pub["RouteTable"]["RouteTableId"]
    ec2.create_tags(
        Resources=[public_rt_id],
        Tags=[{"Key": "Name", "Value": f"{ENVIRONMENT_NAME}-public-routes"}]
    )

    ec2.create_route(
        RouteTableId=public_rt_id,
        DestinationCidrBlock="0.0.0.0/0",
        GatewayId=igw_id
    )

    ec2.associate_route_table(RouteTableId=public_rt_id, SubnetId=public_subnet_1_id)
    ec2.associate_route_table(RouteTableId=public_rt_id, SubnetId=public_subnet_2_id)
 
    # Création des Elastic IP pour NAT Gateways
    print("[*] Création des Elastic IP pour NAT Gateways...")
    eip1 = ec2.allocate_address(Domain="vpc")
    eip2 = ec2.allocate_address(Domain="vpc")

    nat1 = ec2.create_nat_gateway(
        AllocationId=eip1["AllocationId"],
        SubnetId=public_subnet_1_id
    )
    nat2 = ec2.create_nat_gateway(
        AllocationId=eip2["AllocationId"],
        SubnetId=public_subnet_2_id
    )
    nat1_id = nat1["NatGateway"]["NatGatewayId"]
    nat2_id = nat2["NatGateway"]["NatGatewayId"]
    print(f"    - NatGateway1 : {nat1_id}")
    print(f"    - NatGateway2 : {nat2_id}")

    wait_for_nat_available(ec2, nat1_id)
    wait_for_nat_available(ec2, nat2_id)

    # Route table privée AZ1
    rt_priv1 = ec2.create_route_table(VpcId=vpc_id)
    private_rt1_id = rt_priv1["RouteTable"]["RouteTableId"]
    ec2.create_tags(
        Resources=[private_rt1_id],
        Tags=[{"Key": "Name", "Value": f"{ENVIRONMENT_NAME} Private Routes (AZ1)"}]
    )
    ec2.create_route(
        RouteTableId=private_rt1_id,
        DestinationCidrBlock="0.0.0.0/0",
        NatGatewayId=nat1_id
    )
    ec2.associate_route_table(RouteTableId=private_rt1_id, SubnetId=private_subnet_1_id)

    # Route table privée AZ2
    rt_priv2 = ec2.create_route_table(VpcId=vpc_id)
    private_rt2_id = rt_priv2["RouteTable"]["RouteTableId"]
    ec2.create_tags(
        Resources=[private_rt2_id],
        Tags=[{"Key": "Name", "Value": f"{ENVIRONMENT_NAME} Private Routes (AZ2)"}]
    )
    ec2.create_route(
        RouteTableId=private_rt2_id,
        DestinationCidrBlock="0.0.0.0/0",
        NatGatewayId=nat2_id
    )
    ec2.associate_route_table(RouteTableId=private_rt2_id, SubnetId=private_subnet_2_id)

    # Création du Security Group
    print("[*] Création du Security Group...")
    sg_resp = ec2.create_security_group(
        GroupName="polystudent-sg",
        Description="Security group allows SSH, HTTP, HTTPS, DNS, MSSQL, MySQL, PostgreSQL, etc...",
        VpcId=vpc_id
    )
    sg_id = sg_resp["GroupId"]

    tcp_ports_single = [22, 80, 443, 53, 1433, 5432, 3306, 3389, 1514]
    ip_permissions = [
        {
            "IpProtocol": "tcp",
            "FromPort": p,
            "ToPort": p,
            "IpRanges": [{"CidrIp": "0.0.0.0/0"}],
        }
        for p in tcp_ports_single
    ]
    ip_permissions.append(
        {
            "IpProtocol": "tcp",
            "FromPort": 9200,
            "ToPort": 9300,
            "IpRanges": [{"CidrIp": "0.0.0.0/0"}],
        }
    )
    ec2.authorize_security_group_ingress(GroupId=sg_id, IpPermissions=ip_permissions)
    print(f"    - SecurityGroup : {sg_id}")
 
    # Création du VPC Flow Log (REJECT -> S3)
    ensure_flow_logs_bucket_policy()

    print("[*] Création du VPC Flow Log (REJECT -> S3)...")
    flow_resp = ec2.create_flow_logs(
        ResourceType="VPC",
        ResourceIds=[vpc_id],
        TrafficType="REJECT",   
        LogDestinationType="s3",
        LogDestination=f"arn:aws:s3:::{FLOW_LOG_BUCKET}/{FLOW_LOG_PREFIX}/"
    )
    flow_log_id = flow_resp["FlowLogIds"][0]
    print(f"    - VPC Flow Log créé : {flow_log_id}")

    # afficher l'état du Flow Log
    desc = ec2.describe_flow_logs(FlowLogIds=[flow_log_id])
    flow_log = desc["FlowLogs"][0]
    print("\n===== FLOW LOG DETAILS (PROOF) =====")
    print(json.dumps(flow_log, indent=2, default=str))
    print("====================================\n")

    #  Récapitulatif
    print("================= RÉCAPITULATIF =================")
    print(f"VPC: {vpc_id}")
    print(f"PublicSubnets: {public_subnet_1_id}, {public_subnet_2_id}")
    print(f"PrivateSubnets: {private_subnet_1_id}, {private_subnet_2_id}")
    print(f"InternetGateway: {igw_id}")
    print(f"NATGateways: {nat1_id}, {nat2_id}")
    print(f"PublicRouteTable: {public_rt_id}")
    print(f"PrivateRouteTable1: {private_rt1_id}")
    print(f"PrivateRouteTable2: {private_rt2_id}")
    print(f"SecurityGroup: {sg_id}")
    print(f"VPC Flow Log: {flow_log_id}")
    print("=================================================\n")


if __name__ == "__main__":
    try:
        main()
    except ClientError as e:
        print(f"[ERREUR AWS] {e}")
    except Exception as e:
        print(f"[ERREUR] {e}")
