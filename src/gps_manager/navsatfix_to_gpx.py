import sys
import datetime

def generate_gpx(input_file, output_file):
    gpx_start = '''<?xml version="1.0" encoding="UTF-8"?>
<gpx version="1.1" creator="navsatfix_to_gpx" xmlns="http://www.topografix.com/GPX/1/1">
  <trk>
    <name>NavSatFix Track</name>
    <trkseg>'''
    
    gpx_end = '''    </trkseg>
  </trk>
</gpx>'''

    with open(input_file, 'r') as f:
        lines = f.readlines()

    with open(output_file, 'w') as out:
        out.write(gpx_start + '\n')
        
        chunk = {}
        for line in lines:
            line = line.strip()
            if line == '---':
                if 'lat' in chunk and 'lon' in chunk:
                    out.write(f'      <trkpt lat="{chunk["lat"]}" lon="{chunk["lon"]}">\n')
                    if 'alt' in chunk:
                        out.write(f'        <ele>{chunk["alt"]}</ele>\n')
                    if 'sec' in chunk and 'nanosec' in chunk:
                        try:
                            ts = float(chunk['sec']) + float(chunk['nanosec']) * 1e-9
                            dt = datetime.datetime.fromtimestamp(ts, tz=datetime.timezone.utc)
                            out.write(f'        <time>{dt.strftime("%Y-%m-%dT%H:%M:%S.%fZ")}</time>\n')
                        except ValueError:
                            pass
                    out.write('      </trkpt>\n')
                chunk = {}
            elif line.startswith('latitude:'):
                chunk['lat'] = line.split(':')[1].strip()
            elif line.startswith('longitude:'):
                chunk['lon'] = line.split(':')[1].strip()
            elif line.startswith('altitude:'):
                chunk['alt'] = line.split(':')[1].strip()
            elif line.startswith('sec:'):
                chunk['sec'] = line.split(':')[1].strip()
            elif line.startswith('nanosec:'):
                chunk['nanosec'] = line.split(':')[1].strip()
                
        # Last chunk if there's no trailing ---
        if 'lat' in chunk and 'lon' in chunk:
            out.write(f'      <trkpt lat="{chunk["lat"]}" lon="{chunk["lon"]}">\n')
            if 'alt' in chunk:
                out.write(f'        <ele>{chunk["alt"]}</ele>\n')
            if 'sec' in chunk and 'nanosec' in chunk:
                try:
                    ts = float(chunk['sec']) + float(chunk['nanosec']) * 1e-9
                    dt = datetime.datetime.fromtimestamp(ts, tz=datetime.timezone.utc)
                    out.write(f'        <time>{dt.strftime("%Y-%m-%dT%H:%M:%S.%fZ")}</time>\n')
                except ValueError:
                    pass
            out.write('      </trkpt>\n')
            
        out.write(gpx_end + '\n')
    print(f"Successfully wrote GPX data to {output_file}")

if __name__ == '__main__':
    input_filename = '/home/arik/ros2_ws/src/gps_manager/test.txt'
    output_filename = '/home/arik/ros2_ws/src/gps_manager/track.gpx'
    if len(sys.argv) > 1:
        input_filename = sys.argv[1]
    if len(sys.argv) > 2:
        output_filename = sys.argv[2]
    generate_gpx(input_filename, output_filename)
