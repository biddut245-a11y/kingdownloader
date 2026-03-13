from http.server import BaseHTTPRequestHandler
import json
import subprocess
import urllib.parse
import os

class handler(BaseHTTPRequestHandler):

    def do_OPTIONS(self):
        self.send_response(200)
        self.send_header('Access-Control-Allow-Origin', '*')
        self.send_header('Access-Control-Allow-Methods', 'GET, POST, OPTIONS')
        self.send_header('Access-Control-Allow-Headers', 'Content-Type')
        self.end_headers()

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        params = urllib.parse.parse_qs(parsed.query)
        url = params.get('url', [''])[0]
        quality = params.get('quality', ['best'])[0]

        self.send_response(200)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Access-Control-Allow-Origin', '*')
        self.end_headers()

        if not url:
            self.wfile.write(json.dumps({'error': 'No URL provided'}).encode())
            return

        try:
            # Map quality to yt-dlp format
            fmt_map = {
                'best':  'bestvideo[ext=mp4]+bestaudio[ext=m4a]/best[ext=mp4]/best',
                '1080':  'bestvideo[height<=1080][ext=mp4]+bestaudio[ext=m4a]/best[height<=1080]',
                '720':   'bestvideo[height<=720][ext=mp4]+bestaudio[ext=m4a]/best[height<=720]',
                '480':   'bestvideo[height<=480][ext=mp4]+bestaudio[ext=m4a]/best[height<=480]',
                '360':   'bestvideo[height<=360][ext=mp4]+bestaudio[ext=m4a]/best[height<=360]',
                'mp3':   'bestaudio[ext=m4a]/bestaudio',
                'audio': 'bestaudio',
            }
            fmt = fmt_map.get(quality, fmt_map['best'])

            # Get video info + direct URLs using yt-dlp
            cmd = [
                'yt-dlp',
                '--dump-json',
                '--no-playlist',
                '--format', fmt,
                url
            ]
            result = subprocess.run(cmd, capture_output=True, text=True, timeout=30)

            if result.returncode != 0:
                err = result.stderr.strip().split('\n')[-1]
                self.wfile.write(json.dumps({'error': err or 'Could not process video'}).encode())
                return

            info = json.loads(result.stdout)

            # Build response
            formats = []

            # Add requested format first
            if info.get('url'):
                ext = info.get('ext', 'mp4')
                height = info.get('height', '')
                tbr = info.get('tbr', '')
                formats.append({
                    'label': f"{height}p · {ext.upper()}" if height else f"Best · {ext.upper()}",
                    'sub': f"{round(info.get('filesize',0)/1048576,1)}MB" if info.get('filesize') else quality.upper(),
                    'url': info['url'],
                    'ext': ext,
                    'filename': f"video_{height}p.{ext}" if height else f"video.{ext}"
                })

            # Also get all available formats
            cmd2 = ['yt-dlp', '--list-formats', '--dump-json', '--no-playlist', url]
            result2 = subprocess.run(
                ['yt-dlp', '--dump-json', '--no-playlist',
                 '--format', 'bestvideo[ext=mp4]+bestaudio/bestvideo+bestaudio/best',
                 url],
                capture_output=True, text=True, timeout=30
            )
            if result2.returncode == 0:
                info2 = json.loads(result2.stdout)
                # Get requested_downloads or formats
                for f in (info2.get('formats') or []):
                    u = f.get('url', '')
                    if not u or not f.get('vcodec') or f.get('vcodec') == 'none':
                        continue
                    h = f.get('height', 0)
                    e = f.get('ext', 'mp4')
                    if h and e == 'mp4' and u not in [x['url'] for x in formats]:
                        fs = f.get('filesize') or f.get('filesize_approx', 0)
                        formats.append({
                            'label': f"{h}p · MP4",
                            'sub': f"{round(fs/1048576,1)}MB" if fs else f"{h}p",
                            'url': u,
                            'ext': 'mp4',
                            'filename': f"video_{h}p.mp4"
                        })

            # Sort by height
            formats.sort(key=lambda x: int(x['label'].split('p')[0]) if x['label'][0].isdigit() else 0, reverse=True)
            formats = formats[:6]  # max 6 options

            response = {
                'title': info.get('title', 'Video'),
                'thumbnail': info.get('thumbnail', ''),
                'duration': info.get('duration', 0),
                'uploader': info.get('uploader', ''),
                'formats': formats
            }
            self.wfile.write(json.dumps(response).encode())

        except subprocess.TimeoutExpired:
            self.wfile.write(json.dumps({'error': 'Request timed out. Try again.'}).encode())
        except Exception as e:
            self.wfile.write(json.dumps({'error': str(e)}).encode())
