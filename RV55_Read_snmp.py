def delete_old_data(cursor, device_ip, days=30):
    sql = "DELETE FROM snmp_data WHERE device_ip = %s AND timestamp < (NOW() - INTERVAL %s DAY)"
    cursor.execute(sql, (device_ip, days))
    print(f"Deleted old data for {device_ip} older than {days} days.")
from pysnmp.hlapi import (
    getCmd, SnmpEngine, CommunityData, UdpTransportTarget,
    ContextData, ObjectType, ObjectIdentity
)
import mysql.connector
from datetime import datetime
import os

def read_snmp_data(ip, community, oid):
    iterator = getCmd(
        SnmpEngine(),
        CommunityData(community, mpModel=1),  # SNMPv1, use mpModel=1 for SNMPv2c
        UdpTransportTarget((ip, 161)),
        ContextData(),
        ObjectType(ObjectIdentity(oid))
    )

    errorIndication, errorStatus, errorIndex, varBinds = next(iterator)

    value = None
    if errorIndication:
        print(f"OID {oid}: Error: {errorIndication}")
    elif errorStatus:
        print(f"OID {oid}: Error: {errorStatus.prettyPrint()}")
    else:
        for varBind in varBinds:
            print(f"{varBind[0]} = {varBind[1]}")
            value = str(varBind[1])
    return value


def read_db_config(filename):
    config = {}
    with open(filename, 'r') as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith('#'):
                continue
            if '=' in line:
                key, value = line.split('=', 1)
                config[key.strip()] = value.strip()
    # Extract days_to_keep if present, else default to 30
    days_to_keep = 30
    if 'days_to_keep' in config:
        try:
            days_to_keep = int(config['days_to_keep'])
        except Exception:
            days_to_keep = 30
    config['days_to_keep'] = days_to_keep
    return config

def read_device_ips_and_names(filename):
    devices = []
    with open(filename, 'r') as f:
        for line in f:
            line = line.strip()
            if line and not line.startswith('#'):
                parts = line.split(',', 1)
                ip = parts[0].strip()
                name = parts[1].strip() if len(parts) > 1 else ''
                devices.append((ip, name))
    return devices

if __name__ == "__main__":
    community_string = "public"      # Replace with your SNMP community string
    # OID list and corresponding column names
    oid_map = {
        "device_type": "1.3.6.1.2.1.1.1.0",
        "device_name": "1.3.6.1.4.1.20542.9.1.1.1.1154.0",
        "gps_fix": "1.3.6.1.4.1.20542.9.1.1.7.900.0",
        "gps_sat_count": "1.3.6.1.4.1.20542.9.1.1.7.901.0",
        "gps_latitude": "1.3.6.1.4.1.20542.9.1.1.7.902.0",
        "gps_longitude": "1.3.6.1.4.1.20542.9.1.1.7.903.0",
        "vpn1_status": "1.3.6.1.4.1.20542.9.1.1.4.3176.0",
        "aleos_version": "1.3.6.1.4.1.20542.9.1.1.9.4.0",
        "radio_version": "1.3.6.1.4.1.20542.9.1.1.9.8.0",
        "power_input_voltage": "1.3.6.1.4.1.20542.9.1.1.1.266.0",
        "board_temperature": "1.3.6.1.4.1.20542.9.1.1.1.267.0",
        "cell_packet_send": "1.3.6.1.4.1.20542.9.1.1.2.281.0",
        "cell_packet_receive": "1.3.6.1.4.1.20542.9.1.1.2.282.0",
        "rssi": "1.3.6.1.4.1.20542.9.1.1.1.261.0"
    }

    # Read DB config from file in script directory
    config_path = os.path.join(os.path.dirname(__file__), 'db_config.txt')
    db_config = read_db_config(config_path)

    # Read device IPs from file in script directory
    ips_path = os.path.join(os.path.dirname(__file__), 'devices.txt')
    device_list = read_device_ips_and_names(ips_path)

    conn = mysql.connector.connect(
        user=db_config['user'],
        password=db_config['password'],
        host=db_config['host'],
        database=db_config['database']
    )
    cursor = conn.cursor()

    # Ensure table exists with columns for each OID
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS snmp_data (
            id INT AUTO_INCREMENT PRIMARY KEY,
            device_ip VARCHAR(64),
            device_common_name VARCHAR(128),
            device_type TEXT,
            device_name TEXT,
            gps_fix TEXT,
            gps_sat_count TEXT,
            gps_latitude TEXT,
            gps_longitude TEXT,
            vpn1_status TEXT,
            aleos_version TEXT,
            radio_version TEXT,
            power_input_voltage TEXT,
            board_temperature TEXT,
            cell_packet_send TEXT,
            cell_packet_receive TEXT,
            rssi TEXT,
            timestamp DATETIME
        )
    ''')
    conn.commit()

    for device_ip, device_common_name in device_list:
        # Delete old data for this device using days_to_keep from config
        delete_old_data(cursor, device_ip, days=db_config.get('days_to_keep', 30))
        values = {}
        for col, oid in oid_map.items():
            values[col] = read_snmp_data(device_ip, community_string, oid)
        columns = 'device_ip, device_common_name, ' + ', '.join(values.keys()) + ', timestamp'
        placeholders = '%s, %s, ' + ', '.join(['%s'] * len(values)) + ', %s'
        sql = f"INSERT INTO snmp_data ({columns}) VALUES ({placeholders})"
        data = [device_ip, device_common_name] + list(values.values()) + [datetime.now()]
        cursor.execute(sql, data)
        conn.commit()

    cursor.close()
    conn.close()