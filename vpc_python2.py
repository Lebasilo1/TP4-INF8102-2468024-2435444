import boto3
import time
from botocore.exceptions import ClientError

REGION_NAME = "us-east-1"   
ENVIRONMENT_NAME = "polystudent-vpc1" 

VPC_CIDR = "10.0.0.0/16"
PUBLIC_SUBNET_1_CIDR = "10.0.0.0/24"
PUBLIC_SUBNET_2_CIDR = "10.0.16.0/24"
PRIVATE_SUBNET_1_CIDR = "10.0.128.0/24"
PRIVATE_SUBNET_2_CIDR = "10.0.144.0/24"


def wait_for_nat_available(ec2_client, nat_gateway_id):
    """
    Attendre que la NAT Gateway soit en état 'available'.
    """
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


def main():
    ec2 = boto3.client("ec2", region_name=REGION_NAME)
    print("[*] Création du VPC...")
    vpc_resp = ec2.create_vpc(CidrBlock=VPC_CIDR)
    vpc_id = vpc_resp["Vpc"]["VpcId"]
    print(f"    - VPC créé : {vpc_id}")

    ec2.modify_vpc_attribute(
        VpcId=vpc_id,
        EnableDnsSupport={"Value": True}
    )
    ec2.modify_vpc_attribute(
        VpcId=vpc_id,
        EnableDnsHostnames={"Value": True}
    )

    ec2.create_tags(
        Resources=[vpc_id],
        Tags=[{"Key": "Name", "Value": ENVIRONMENT_NAME}]
    )

    azs = ec2.describe_availability_zones()["AvailabilityZones"]
    if len(azs) < 2:
        raise RuntimeError("Moins de 2 zones de disponibilité disponibles dans cette région.")
    az1 = azs[0]["ZoneName"]
    az2 = azs[1]["ZoneName"]
    print(f"[*] AZ sélectionnées : {az1}, {az2}")

    print("[*] Création des sous-réseaux...")

    # Public Subnet 1 (AZ1)
    pub1_resp = ec2.create_subnet(
        VpcId=vpc_id,
        CidrBlock=PUBLIC_SUBNET_1_CIDR,
        AvailabilityZone=az1
    )
    public_subnet_1_id = pub1_resp["Subnet"]["SubnetId"]
    print(f"    - PublicSubnet1 : {public_subnet_1_id} ({PUBLIC_SUBNET_1_CIDR} / {az1})")

    ec2.modify_subnet_attribute(
        SubnetId=public_subnet_1_id,
        MapPublicIpOnLaunch={"Value": True}
    )
    ec2.create_tags(
        Resources=[public_subnet_1_id],
        Tags=[{"Key": "Name", "Value": f"{ENVIRONMENT_NAME}-public-subnet-az1"}]
    )

    # Public Subnet 2 (AZ2)
    pub2_resp = ec2.create_subnet(
        VpcId=vpc_id,
        CidrBlock=PUBLIC_SUBNET_2_CIDR,
        AvailabilityZone=az2
    )
    public_subnet_2_id = pub2_resp["Subnet"]["SubnetId"]
    print(f"    - PublicSubnet2 : {public_subnet_2_id} ({PUBLIC_SUBNET_2_CIDR} / {az2})")

    ec2.modify_subnet_attribute(
        SubnetId=public_subnet_2_id,
        MapPublicIpOnLaunch={"Value": True}
    )
    ec2.create_tags(
        Resources=[public_subnet_2_id],
        Tags=[{"Key": "Name", "Value": f"{ENVIRONMENT_NAME}-public-subnet-az2"}]
    )

    # Private Subnet 1 (AZ1)
    priv1_resp = ec2.create_subnet(
        VpcId=vpc_id,
        CidrBlock=PRIVATE_SUBNET_1_CIDR,
        AvailabilityZone=az1
    )
    private_subnet_1_id = priv1_resp["Subnet"]["SubnetId"]
    print(f"    - PrivateSubnet1 : {private_subnet_1_id} ({PRIVATE_SUBNET_1_CIDR} / {az1})")

    ec2.modify_subnet_attribute(
        SubnetId=private_subnet_1_id,
        MapPublicIpOnLaunch={"Value": False}
    )
    ec2.create_tags(
        Resources=[private_subnet_1_id],
        Tags=[{"Key": "Name", "Value": f"{ENVIRONMENT_NAME}-private-subnet-az1"}]
    )

    # Private Subnet 2 (AZ2)
    priv2_resp = ec2.create_subnet(
        VpcId=vpc_id,
        CidrBlock=PRIVATE_SUBNET_2_CIDR,
        AvailabilityZone=az2
    )
    private_subnet_2_id = priv2_resp["Subnet"]["SubnetId"]
    print(f"    - PrivateSubnet2 : {private_subnet_2_id} ({PRIVATE_SUBNET_2_CIDR} / {az2})")

    ec2.modify_subnet_attribute(
        SubnetId=private_subnet_2_id,
        MapPublicIpOnLaunch={"Value": False}
    )
    ec2.create_tags(
        Resources=[private_subnet_2_id],
        Tags=[{"Key": "Name", "Value": f"{ENVIRONMENT_NAME}-private-subnet-az2"}]
    )

    #  Internet Gateway  
 
    print("[*] Création de l'Internet Gateway...")
    igw_resp = ec2.create_internet_gateway()
    igw_id = igw_resp["InternetGateway"]["InternetGatewayId"]
    print(f"    - InternetGateway : {igw_id}")

    ec2.create_tags(
        Resources=[igw_id],
        Tags=[{"Key": "Name", "Value": ENVIRONMENT_NAME}]
    )

    print("[*] Attachement de l'IGW au VPC...")
    ec2.attach_internet_gateway(
        InternetGatewayId=igw_id,
        VpcId=vpc_id
    )

    # Route table publique
    print("[*] Création de la table de routage publique...")
    rt_pub_resp = ec2.create_route_table(VpcId=vpc_id)
    public_rt_id = rt_pub_resp["RouteTable"]["RouteTableId"]
    print(f"    - PublicRouteTable : {public_rt_id}")

    ec2.create_tags(
        Resources=[public_rt_id],
        Tags=[{"Key": "Name", "Value": f"{ENVIRONMENT_NAME}-public-routes"}]
    )

    # Route 0.0.0.0/0 vers IGW
    ec2.create_route(
        RouteTableId=public_rt_id,
        DestinationCidrBlock="0.0.0.0/0",
        GatewayId=igw_id
    )

    ec2.associate_route_table(
        RouteTableId=public_rt_id,
        SubnetId=public_subnet_1_id
    )
    ec2.associate_route_table(
        RouteTableId=public_rt_id,
        SubnetId=public_subnet_2_id
    )

    # Allocation des Elastic IP pour les NAT Gateway
    print("[*] Allocation des Elastic IP pour les NAT Gateways...")
    eip1 = ec2.allocate_address(Domain="vpc")
    eip2 = ec2.allocate_address(Domain="vpc")

    eip1_alloc_id = eip1["AllocationId"]
    eip2_alloc_id = eip2["AllocationId"]

    print(f"    - EIP1 AllocationId : {eip1_alloc_id}")
    print(f"    - EIP2 AllocationId : {eip2_alloc_id}")

    print("[*] Création des NAT Gateways...")
    nat1_resp = ec2.create_nat_gateway(
        AllocationId=eip1_alloc_id,
        SubnetId=public_subnet_1_id
    )
    nat2_resp = ec2.create_nat_gateway(
        AllocationId=eip2_alloc_id,
        SubnetId=public_subnet_2_id
    )

    nat1_id = nat1_resp["NatGateway"]["NatGatewayId"]
    nat2_id = nat2_resp["NatGateway"]["NatGatewayId"]

    print(f"    - NatGateway1 : {nat1_id}")
    print(f"    - NatGateway2 : {nat2_id}")

    wait_for_nat_available(ec2, nat1_id)
    wait_for_nat_available(ec2, nat2_id)

    print("[*] Création des tables de routage privées...")

    # PrivateRouteTable1 (AZ1)
    rt_priv1_resp = ec2.create_route_table(VpcId=vpc_id)
    private_rt1_id = rt_priv1_resp["RouteTable"]["RouteTableId"]
    print(f"    - PrivateRouteTable1 : {private_rt1_id}")

    ec2.create_tags(
        Resources=[private_rt1_id],
        Tags=[{"Key": "Name", "Value": f"{ENVIRONMENT_NAME} Private Routes (AZ1)"}]
    )

    # Route 0.0.0.0/0 vers NAT1
    ec2.create_route(
        RouteTableId=private_rt1_id,
        DestinationCidrBlock="0.0.0.0/0",
        NatGatewayId=nat1_id
    )

    # association PrivateSubnet1
    ec2.associate_route_table(
        RouteTableId=private_rt1_id,
        SubnetId=private_subnet_1_id
    )

    # PrivateRouteTable2 (AZ2)
    rt_priv2_resp = ec2.create_route_table(VpcId=vpc_id)
    private_rt2_id = rt_priv2_resp["RouteTable"]["RouteTableId"]
    print(f"    - PrivateRouteTable2 : {private_rt2_id}")

    ec2.create_tags(
        Resources=[private_rt2_id],
        Tags=[{"Key": "Name", "Value": f"{ENVIRONMENT_NAME} Private Routes (AZ2)"}]
    )

    # Route 0.0.0.0/0 vers NAT2
    ec2.create_route(
        RouteTableId=private_rt2_id,
        DestinationCidrBlock="0.0.0.0/0",
        NatGatewayId=nat2_id
    )

    # association PrivateSubnet2
    ec2.associate_route_table(
        RouteTableId=private_rt2_id,
        SubnetId=private_subnet_2_id
    )

    # IngressSecurityGroup
    print("[*] Création du Security Group...")
    sg_name = "polystudent-sg"
    sg_desc = "Security group allows SSH, HTTP, HTTPS, DNS, MSSQL, MySQL, PostgreSQL, etc..."

    sg_resp = ec2.create_security_group(
        GroupName=sg_name,
        Description=sg_desc,
        VpcId=vpc_id
    )
    sg_id = sg_resp["GroupId"]
    print(f"    - SecurityGroup : {sg_id}")

    tcp_ports_single = [22, 80, 443, 53, 1433, 5432, 3306, 3389, 1514]
    ip_permissions = []

    for p in tcp_ports_single:
        ip_permissions.append(
            {
                "IpProtocol": "tcp",
                "FromPort": p,
                "ToPort": p,
                "IpRanges": [{"CidrIp": "0.0.0.0/0"}],
            }
        )

    ip_permissions.append(
        {
            "IpProtocol": "tcp",
            "FromPort": 9200,
            "ToPort": 9300,
            "IpRanges": [{"CidrIp": "0.0.0.0/0"}],
        }
    )

    ec2.authorize_security_group_ingress(
        GroupId=sg_id,
        IpPermissions=ip_permissions
    )

 
    print("\n================= RÉCAPITULATIF =================")
    print(f"VPC: {vpc_id}")
    print(f"PublicSubnets: {public_subnet_1_id}, {public_subnet_2_id}")
    print(f"PrivateSubnets: {private_subnet_1_id}, {private_subnet_2_id}")
    print(f"InternetGateway: {igw_id}")
    print(f"NATGateways: {nat1_id}, {nat2_id}")
    print(f"PublicRouteTable: {public_rt_id}")
    print(f"PrivateRouteTable1: {private_rt1_id}")
    print(f"PrivateRouteTable2: {private_rt2_id}")
    print(f"SecurityGroup (IngressSecurityGroup): {sg_id}")
    print("=================================================\n")


if __name__ == "__main__":
    try:
        main()
    except ClientError as e:
        print(f"[ERREUR AWS] {e}")
    except Exception as e:
        print(f"[ERREUR] {e}")
