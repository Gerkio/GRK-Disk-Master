
import subprocess
import shutil
import json
import threading
import os
import struct
import logging
from typing import Optional
import wmi
import pythoncom

# ========================================
# SUBPROCESS CONFIGURATION (Hide Windows)
# ========================================
# This flag prevents PowerShell windows from appearing
SUBPROCESS_FLAGS = subprocess.CREATE_NO_WINDOW if hasattr(subprocess, 'CREATE_NO_WINDOW') else 0x08000000

# ========================================
# LOGGING CONFIGURATION
# ========================================
LOG_DIR = os.path.join(os.path.dirname(__file__), "..", "logs")
os.makedirs(LOG_DIR, exist_ok=True)

logging.basicConfig(
    level=logging.DEBUG,
    format='%(asctime)s | %(levelname)-8s | %(funcName)s | %(message)s',
    handlers=[
        logging.FileHandler(os.path.join(LOG_DIR, "disk_operations.log"), encoding='utf-8'),
        # StreamHandler removed to avoid console output
    ]
)
logger = logging.getLogger("GRK.DiskSystem")

# ========================================
# DATABASE: S.M.A.R.T. ATTRIBUTES
# ========================================
SMART_ATTRS = {
    1: "Raw_Read_Error_Rate",
    2: "Throughput_Performance",
    3: "Spin_Up_Time",
    4: "Start_Stop_Count",
    5: "Reallocated_Sector_Ct",
    7: "Seek_Error_Rate",
    8: "Seek_Time_Performance",
    9: "Power_On_Hours",
    10: "Spin_Retry_Count",
    12: "Power_Cycle_Count",
    184: "End-to-End_Error",
    187: "Reported_Uncorrect",
    188: "Command_Timeout",
    190: "Airflow_Temperature_Cel",
    194: "Temperature_Celsius",
    196: "Reallocated_Event_Count",
    197: "Current_Pending_Sector",
    198: "Offline_Uncorrectable",

    199: "UDMA_CRC_Error_Count",
    240: "Head_Flying_Hours",
    241: "Total_LBAs_Written",
    242: "Total_LBAs_Read",
}

class DiskSystem:
    """
    Motor principal de operaciones de disco.
    Requiere privilegios de administrador para operaciones de bajo nivel.
    """
    
    def __init__(self):
        logger.info("Inicializando DiskSystem...")
        
        # Initialize COM for Thread Safety with WMI
        pythoncom.CoInitialize()
        self.c = wmi.WMI()
        self.wmi_root = None
        
        try:
            # Namespace for Low-Level SMART Data
            self.wmi_root = wmi.WMI(namespace="root/wmi")
            logger.info("WMI root/wmi namespace: OK")
        except Exception as e:
            logger.warning(f"WMI root/wmi no disponible (SMART limitado): {e}")

    def get_physical_disks(self) -> list[dict]:
        """Enumera todos los discos físicos del sistema."""
        disks = []
        logger.debug("Enumerando discos físicos...")
        
        try:
            cmd = "Get-PhysicalDisk | Select-Object DeviceId, FriendlyName, Size, MediaType, BusType, HealthStatus, OperationalStatus | ConvertTo-Json"
            p = subprocess.run(["powershell", "-Command", cmd], capture_output=True, text=True, timeout=30, creationflags=SUBPROCESS_FLAGS)
            
            style_map = {}
            try:
                s_cmd = "Get-Disk | Select-Object Number, PartitionStyle | ConvertTo-Json"
                s_res = subprocess.run(["powershell", "-Command", s_cmd], capture_output=True, text=True, timeout=30, creationflags=SUBPROCESS_FLAGS)
                if s_res.returncode == 0 and s_res.stdout.strip():
                    s_data = json.loads(s_res.stdout)
                    if isinstance(s_data, dict): s_data = [s_data]
                    for x in s_data: style_map[str(x['Number'])] = x['PartitionStyle']
            except (json.JSONDecodeError, subprocess.TimeoutExpired) as e:
                logger.warning(f"No se pudo obtener estilo de partición: {e}")

            if p.returncode == 0 and p.stdout.strip():
                data = json.loads(p.stdout)
                if isinstance(data, dict): data = [data]
                for d in data:
                    idx = str(d.get("DeviceId"))
                    disk_info = {
                        "index": int(idx) if idx.isdigit() else idx,
                        "model": d.get("FriendlyName"),
                        "size": d.get("Size"),
                        "style": style_map.get(idx, "Unknown"),
                        "type": d.get("MediaType", "HDD/SSD"),
                        "bus": d.get("BusType", "SATA/NVMe"),
                        "health": d.get("HealthStatus"),
                        "status": d.get("OperationalStatus")
                    }
                    disks.append(disk_info)
                    logger.debug(f"Disco encontrado: {disk_info['model']} ({disk_info['index']})")
                    
        except subprocess.TimeoutExpired:
            logger.error("Timeout al enumerar discos")
        except json.JSONDecodeError as e:
            logger.error(f"Error parseando JSON de PowerShell: {e}")
        except Exception as e:
            logger.exception(f"Error inesperado en get_physical_disks: {e}")
            
        logger.info(f"Total discos encontrados: {len(disks)}")
        return disks

    def get_smart_data_raw(self, disk_index):
        """
        ROBUST SMART FETCH: Scans all WMI FailurePredictData entries.
        Associations are tricky without PNPDeviceId mapping, so we return 
        the data set that matches the drive index if possible, or the first valid set found 
        if we can't map strictly (better than nothing for diagnostics).
        """
        attributes = []
        if not self.wmi_root: return []

        try:
            # 1. Intentar mapeo estricto via PNPDeviceID (Win32_DiskDrive -> PNP -> WMI Instance)
            # Esto es complejo. Fallback: Traer todo y mostrar.
            query = self.wmi_root.MSStorageDriver_FailurePredictData()
            
            target_data = None
            
            # Si hay varios discos, esto puede mezclar datos si no filtramos.
            # Intento de filtro simple: Los InstanceName suelen terminar en _0, _1 para IDE/SATA.
            # Ejemplo: ...IDE\DISK..._0 (Disco 0)
            
            suffix = f"_{disk_index}"
            
            for item in query:
                name = getattr(item, "InstanceName", "").lower()
                # Priorizar coincidencia exacta de indice
                if name.endswith(suffix):
                    target_data = item.VendorSpecific
                    break
            
            # Si no hubo coincidencia exacta (ej. USB drives o NVMe tienen nombres raros),
            # Tomamos el primero que tenga datos validos (asumiendo que el usuario está diagnosticando ese)
            if target_data is None and len(query) > 0:
                 # Riesgo: Mostrar datos de otro disco. Pero si solo un disco tiene SMART (ej. el HDD vs USB), sirve.
                 target_data = query[0].VendorSpecific

            if target_data:
                blob = target_data
                for i in range(2, len(blob), 12):
                    entry = blob[i:i+12]
                    if len(entry) < 12: break
                    attr_id = entry[0]
                    if attr_id == 0: continue
                    
                    # Decodificar
                    curr = entry[3]
                    worst = entry[4]
                    raw_val = int.from_bytes(entry[5:11], byteorder='little')
                    
                    name = SMART_ATTRS.get(attr_id, f"Vendor_Attr_{attr_id}")
                    
                    attributes.append({
                        "ID": attr_id, "Name": name, "Current": curr, "Worst": worst, "Raw": raw_val
                    })

        except Exception as e:
            logger.warning(f"SMART WMI Fail: {e}")
            
        return attributes

    def get_disk_health_details(self, disk_index):
        """
        Get comprehensive disk health data.
        Uses multiple fallback methods for maximum compatibility.
        """
        details = {"Temperature": "N/A", "Wear": "N/A", "ReadErrors": "0", "Status": "OK", "Table": []}
        
        logger.debug(f"Getting health details for disk {disk_index}")
        
        # Method 1: Try WMI SMART (works for most SATA HDDs/SSDs)
        full_table = self.get_smart_data_raw(disk_index)
        if full_table:
            logger.debug(f"WMI SMART returned {len(full_table)} attributes")
            details["Table"] = full_table
            for row in full_table:
                if row["ID"] == 194: 
                    details["Temperature"] = f"{row['Raw'] & 0xFF} °C"
                if row["ID"] == 190:  # Airflow temp (backup)
                    if details["Temperature"] == "N/A":
                        details["Temperature"] = f"{row['Raw'] & 0xFF} °C"
                if row["ID"] == 5 and row['Raw'] > 0: 
                    details["Status"] = "WARNING"
                if row["ID"] == 9:  # Power On Hours
                    details["PowerOnHours"] = row['Raw']
        else:
            logger.debug("WMI SMART returned no data, trying PowerShell fallbacks")
        
        # Method 2: PowerShell - Try different selectors
        if details["Temperature"] == "N/A":
            try:
                # Try by disk number (most reliable)
                cmd = f"""
$disk = Get-Disk -Number {disk_index} -ErrorAction SilentlyContinue
if ($disk) {{
    $physDisk = Get-PhysicalDisk | Where-Object {{ $_.DeviceId -eq $disk.UniqueId -or $_.FriendlyName -like "*$({disk_index})*" }} | Select-Object -First 1
    if (-not $physDisk) {{
        $physDisk = Get-PhysicalDisk | Select-Object -Index {disk_index}
    }}
    if ($physDisk) {{
        $counter = $physDisk | Get-StorageReliabilityCounter -ErrorAction SilentlyContinue
        if ($counter) {{
            $counter | Select-Object Temperature, Wear, ReadErrorsTotal, PowerOnHours | ConvertTo-Json
        }} else {{
            $physDisk | Select-Object HealthStatus, @{{N='Temperature';E={{$null}}}}, @{{N='Wear';E={{$null}}}} | ConvertTo-Json
        }}
    }}
}}
"""
                r = subprocess.run(["powershell", "-Command", cmd], capture_output=True, text=True, timeout=15, creationflags=SUBPROCESS_FLAGS)
                logger.debug(f"PowerShell output: {r.stdout[:200] if r.stdout else 'empty'}")
                
                if r.stdout.strip() and r.stdout.strip() != "null" and "{" in r.stdout:
                    d = json.loads(r.stdout)
                    
                    t = d.get("Temperature")
                    if t and isinstance(t, (int, float)) and 0 < t < 100:
                        details["Temperature"] = f"{int(t)} °C"
                    
                    w = d.get("Wear")
                    if w is not None and isinstance(w, (int, float)):
                        details["Wear"] = f"{100-int(w)}%"
                    
                    poh = d.get("PowerOnHours")
                    if poh and isinstance(poh, (int, float)):
                        details["PowerOnHours"] = int(poh)
                    
                    # Read Errors
                    err = d.get("ReadErrorsTotal")
                    if err is not None and isinstance(err, (int, float)):
                        details["ReadErrors"] = str(int(err))
                        
                    hs = d.get("HealthStatus")
                    if hs:
                        details["Status"] = hs
                        
            except Exception as e:
                logger.debug(f"PowerShell method 2 failed: {e}")
        
        # Method 3: Direct Get-PhysicalDisk by index
        if details["Temperature"] == "N/A":
            try:
                cmd = f"(Get-PhysicalDisk)[{disk_index}] | Select-Object HealthStatus, MediaType | ConvertTo-Json"
                r = subprocess.run(["powershell", "-Command", cmd], capture_output=True, text=True, timeout=10, creationflags=SUBPROCESS_FLAGS)
                if r.stdout.strip() and r.stdout.strip() != "null" and "{" in r.stdout:
                    d = json.loads(r.stdout)
                    hs = d.get("HealthStatus")
                    if hs:
                        details["Status"] = hs
            except Exception as e:
                logger.debug(f"PowerShell method 3 failed: {e}")
        
        # Method 4: Use wmic for temperature (legacy but works)
        if details["Temperature"] == "N/A":
            try:
                cmd = "wmic /namespace:\\\\root\\wmi PATH MSAcpi_ThermalZoneTemperature get CurrentTemperature"
                r = subprocess.run(cmd, capture_output=True, text=True, shell=True, timeout=5, creationflags=SUBPROCESS_FLAGS)
                if r.stdout:
                    lines = [l.strip() for l in r.stdout.split('\n') if l.strip().isdigit()]
                    if lines:
                        # Convert from Kelvin*10 to Celsius
                        temp_k = int(lines[0])
                        temp_c = (temp_k - 2732) / 10
                        if 0 < temp_c < 100:
                            details["Temperature"] = f"{int(temp_c)} °C"
            except Exception as e:
                logger.debug(f"WMIC temperature failed: {e}")
        
        # Create minimal table if we have some data
        if not details["Table"]:
            if details["Temperature"] != "N/A":
                try:
                    temp_val = int(details["Temperature"].replace(" °C", "").replace("°C", ""))
                    details["Table"].append({
                        "ID": 194, "Name": "Temperature", "Current": 100, "Worst": 100, "Raw": temp_val
                    })
                except: pass
            
            if details.get("PowerOnHours"):
                details["Table"].append({
                    "ID": 9, "Name": "Power_On_Hours", "Current": 100, "Worst": 100, "Raw": details["PowerOnHours"]
                })
            
            # Add placeholder if table is still empty
            if not details["Table"]:
                details["Table"].append({
                    "ID": 0, "Name": "No SMART data available", "Current": "-", "Worst": "-", "Raw": "-"
                })

        logger.debug(f"Final health details: Temp={details['Temperature']}, Status={details['Status']}")
        return details


    # --- STANDARD DISK OPS --- (Mantained from previous version)
    def get_partitions(self, disk_index):
        import json
        ps = []
        try:
            # Get partition data
            c = f"Get-Partition -DiskNumber {disk_index} | Select-Object PartitionNumber, DriveLetter, Size, Type, IsOffline, Offset | ConvertTo-Json"
            r = subprocess.run(["powershell", "-Command", c], capture_output=True, text=True, creationflags=SUBPROCESS_FLAGS)
            if r.stdout.strip():
                d = json.loads(r.stdout)
                if isinstance(d, dict): d=[d]
                for x in d:
                    letter = x.get("DriveLetter")
                    part_size = x.get("Size", 0)
                    used = 0
                    free = 0
                    
                    # Get used space from volume if it has a drive letter
                    if letter:
                        try:
                            vc = f"Get-Volume -DriveLetter {letter} | Select-Object Size, SizeRemaining | ConvertTo-Json"
                            vr = subprocess.run(["powershell", "-Command", vc], capture_output=True, text=True, timeout=5, creationflags=SUBPROCESS_FLAGS)
                            if vr.stdout.strip():
                                vd = json.loads(vr.stdout)
                                vol_size = vd.get("Size", 0) or 0
                                free = vd.get("SizeRemaining", 0) or 0
                                used = vol_size - free if vol_size > free else 0
                        except:
                            used = part_size  # Fallback: assume partition size = used
                    
                    ps.append({
                        "number": x.get("PartitionNumber"), 
                        "letter": letter, 
                        "size": part_size, 
                        "type": x.get("Type"), 
                        "offline": x.get("IsOffline"),
                        "offset": x.get("Offset", 0),
                        "used": used,
                        "free": free
                    })
        except: pass
        return ps


    def get_volumes_info(self, disk_index):
        # Simplified volume mapper
        vols = []
        try:
            parts = self.get_partitions(disk_index)
            for p in parts:
                if p.get("letter"):
                    l = p["letter"].replace(":","")
                    c = f"Get-Volume -DriveLetter {l} | Select-Object DriveLetter, FileSystemLabel, Size, SizeRemaining, FileSystem | ConvertTo-Json"
                    r = subprocess.run(["powershell", "-Command", c], capture_output=True, text=True, creationflags=SUBPROCESS_FLAGS)
                    if r.stdout.strip():
                         v = json.loads(r.stdout)
                         vols.append({"letter":v["DriveLetter"], "label":v["FileSystemLabel"], "free":v["SizeRemaining"], "fs":v["FileSystem"], "size":v["Size"]})
        except: pass
        return vols

    def format_size(self, size_bytes):
        if not size_bytes: return "0 B"
        s = float(size_bytes)
        for u in ["B","KB","MB","GB","TB"]:
            if s<1024: return f"{s:.2f} {u}"
            s/=1024
        return f"{s:.2f} PB"

    # --- REPAIR OPS ---
    def scan_drive_sectors(self, letter):
        if not letter: return None
        return subprocess.Popen(f"chkdsk {letter} /scan /perf", shell=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, creationflags=SUBPROCESS_FLAGS)

    def factories(self): pass # Placeholder if needed
    
    def clear_read_only(self, idx):
        subprocess.run(["powershell", f"Set-Disk {idx} -IsReadOnly $false"], capture_output=True, creationflags=SUBPROCESS_FLAGS)
    def initialize_disk(self, idx):
        subprocess.run(["powershell", f"Initialize-Disk {idx} -PartitionStyle GPT"], capture_output=True, creationflags=SUBPROCESS_FLAGS)
    def factory_reset_disk(self, idx):
        subprocess.run(["powershell", f"Clear-Disk {idx} -RemoveData -RemoveOEM -Confirm:$false"], capture_output=True, creationflags=SUBPROCESS_FLAGS)

    def read_disk_bytes(self, idx: int, n: int = 512, offset: int = 0) -> bytes | None:
        """
        Lee `n` bytes crudos desde el disco físico `idx` comenzando en `offset`.
        
        Args:
            idx: Índice del disco físico (0, 1, 2...)
            n: Cantidad de bytes a leer (default 512 = 1 sector)
            offset: Posición en bytes desde donde empezar a leer
            
        Returns:
            bytes si éxito, None si error
        """
        try:
            with open(f"\\\\.\\PhysicalDrive{idx}", "rb") as f:
                if offset > 0:
                    f.seek(offset)
                return f.read(n)
        except PermissionError:
            return None  # Sin permisos de admin
        except FileNotFoundError:
            return None  # Disco no existe
        except Exception:
            return None
    
    def shrink_partition(self, letter, size_target):
        # Implementation relying on PowerShell Resize-Partition logic
        try:
           letter = letter.replace(":","")
           # Get Current Size
           c1 = f"Get-Partition -DriveLetter {letter} | Select Size | ConvertTo-Json"
           r1 = subprocess.run(["powershell", "-Command", c1], capture_output=True, text=True, creationflags=SUBPROCESS_FLAGS)
           curr = json.loads(r1.stdout).get("Size")
           target = int(curr) - int(size_target) # size_target is bytes to remove
           
           c2 = f"Resize-Partition -DriveLetter {letter} -Size {target} -Confirm:$false"
           r2 = subprocess.run(["powershell", "-Command", c2], capture_output=True, text=True, creationflags=SUBPROCESS_FLAGS)
           return r2.returncode==0, r2.stderr
        except Exception as e: return False, str(e)
    
    def delete_partition(self, idx, num):
        c = f"Remove-Partition -DiskNumber {idx} -PartitionNumber {num} -Confirm:$false"
        subprocess.run(["powershell", "-Command", c], capture_output=True, creationflags=SUBPROCESS_FLAGS)

    def format_partition(self, letter):
        c = f"Format-Volume -DriveLetter {letter.replace(':','')} -Confirm:$false -Force"
        subprocess.run(["powershell", "-Command", c], capture_output=True, creationflags=SUBPROCESS_FLAGS)

    def set_disk_state(self, idx, online):
       # .. logic ..
       pass
    def toggle_partition_visibility(self, i, n, l):
       # .. logic ..
       pass
