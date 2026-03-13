from http.server import BaseHTTPRequestHandler
import json
import urllib.parse

class handler(BaseHTTPRequestHandler):

    def log_message(self, format, *args):
        pass  # suppress default logs

    def do_OPTIONS(self):
        self.send_response(200)
        self._cors()
        self.end_headers()

    def do_GET(self):
        parsed  = urllib.parse.urlparse(self.path)
        params  = urllib.parse.parse_qs(parsed.query)
        url     = params.get('url',     [''])[0]
        quality = params.get('quality', ['best'])[0]

        self.send_response(200)
        self.send_header('Content-Type', 'application/json')
        self._cors()
        self.end_headers()

        if not url:
            self._write({'error': 'No URL provided'})
            return

        try:
            import yt_dlp  # installed via requirements.txt — NOT subprocess!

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

            ydl_opts = {
                'format':      fmt,
                'quiet':       True,
                'no_warnings': True,
                'noplaylist':  True,
                'skip_download': True,
            }

            with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                info = ydl.extract_info(url, download=False)

            if not info:
                self._write({'error': 'Could not extract video info'})
                return

            formats = []
            raw = info.get('formats') or []

            # Combined video+audio streams (best for direct download)
            combined = [
                f for f in raw
                if f.get('vcodec', 'none') != 'none'
                and f.get('acodec', 'none') != 'none'
                and f.get('url')
            ]
            combined.sort(key=lambda x: x.get('height') or 0, reverse=True)

            seen = set()
            for f in combined:
                h   = f.get('height') or 0
                ext = f.get('ext', 'mp4')
                dl  = f.get('url', '')
                if not dl or h in seen:
                    continue
                seen.add(h)
                fs = f.get('filesize') or f.get('filesize_approx') or 0
                formats.append({
                    'label':    f"{h}p · {ext.upper()}",
                    'sub':      f"{round(fs/1048576,1)} MB" if fs else f"{h}p",
                    'url':      dl,
                    'ext':      ext,
                    'filename': f"video_{h}p.{ext}"
                })

            # Audio-only formats
            audio = [
                f for f in raw
                if f.get('vcodec', 'none') == 'none'
                and f.get('acodec', 'none') != 'none'
                and f.get('url')
            ]
            audio.sort(key=lambda x: x.get('abr') or x.get('tbr') or 0, reverse=True)
            for f in audio[:2]:
                ext = f.get('ext', 'm4a')
                abr = f.get('abr') or f.get('tbr') or ''
                dl  = f.get('url', '')
                if dl:
                    br = f"{int(abr)}kbps" if abr else ''
                    formats.append({
                        'label':    f"🎵 Audio · {br} · {ext.upper()}".replace(' · ·', ' ·'),
                        'sub':      'Audio only',
                        'url':      dl,
                        'ext':      ext,
                        'filename': f"audio.{ext}"
                    })

            # Fallback: use top-level url if no formats parsed
            if not formats and info.get('url'):
                ext = info.get('ext', 'mp4')
                h   = info.get('height', '')
                formats.append({
                    'label':    f"{h}p · {ext.upper()}" if h else f"Best · {ext.upper()}",
                    'sub':      quality.upper(),
                    'url':      info['url'],
                    'ext':      ext,
                    'filename': f"video.{ext}"
                })

            if not formats:
                self._write({'error': 'No downloadable formats found. Video may be private or geo-restricted.'})
                return

            self._write({
                'title':     info.get('title', 'Video'),
                'thumbnail': info.get('thumbnail', ''),
                'duration':  info.get('duration', 0),
                'uploader':  info.get('uploader', ''),
                'formats':   formats[:8]
            })

        except Exception as e:
            msg = str(e)
            if 'Sign in' in msg or 'login' in msg.lower():
                msg = 'This video requires login or is age-restricted.'
            elif 'private' in msg.lower():
                msg = 'This video is private.'
            elif 'not available' in msg.lower():
                msg = 'Video not available in this region.'
            self._write({'error': msg})

    def _cors(self):
        self.send_header('Access-Control-Allow-Origin',  '*')
        self.send_header('Access-Control-Allow-Methods', 'GET, OPTIONS')
        self.send_header('Access-Control-Allow-Headers', 'Content-Type')

    def _write(self, data):
        self.wfile.write(json.dumps(data).encode())
