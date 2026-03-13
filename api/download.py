from http.server import BaseHTTPRequestHandler
import json
import urllib.parse

class handler(BaseHTTPRequestHandler):

    def log_message(self, format, *args):
        pass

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
            import yt_dlp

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
                'format':        fmt,
                'quiet':         True,
                'no_warnings':   True,
                'noplaylist':    True,
                'skip_download': True,
                # ── Geo & restriction bypass ──
                'geo_bypass':                True,
                'geo_bypass_country':        'US',   # pretend we're in US
                'extractor_args': {
                    'youtube': {
                        # bypass age-gate without login
                        'player_client': ['web', 'android', 'ios'],
                        'player_skip':   ['webpage', 'configs'],
                    }
                },
                # Fake a normal browser user-agent
                'http_headers': {
                    'User-Agent': (
                        'Mozilla/5.0 (Windows NT 10.0; Win64; x64) '
                        'AppleWebKit/537.36 (KHTML, like Gecko) '
                        'Chrome/125.0.0.0 Safari/537.36'
                    ),
                    'Accept-Language': 'en-US,en;q=0.9',
                },
            }

            info = None
            last_error = ''

            # ── Try multiple strategies ──
            strategies = [
                # Strategy 1: geo bypass + android client (bypasses most age gates)
                {**ydl_opts, 'extractor_args': {'youtube': {'player_client': ['android']}}},
                # Strategy 2: ios client
                {**ydl_opts, 'extractor_args': {'youtube': {'player_client': ['ios']}}},
                # Strategy 3: web client
                {**ydl_opts, 'extractor_args': {'youtube': {'player_client': ['web']}}},
                # Strategy 4: default (no extractor_args)
                {k: v for k, v in ydl_opts.items() if k != 'extractor_args'},
            ]

            for opts in strategies:
                try:
                    with yt_dlp.YoutubeDL(opts) as ydl:
                        info = ydl.extract_info(url, download=False)
                    if info:
                        break
                except Exception as e:
                    last_error = str(e)
                    continue

            if not info:
                self._write({'error': last_error or 'Could not extract video info'})
                return

            formats  = []
            raw      = info.get('formats') or []

            # ── Combined video+audio streams ──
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
                fs  = f.get('filesize') or f.get('filesize_approx') or 0
                formats.append({
                    'label':    f"{h}p · {ext.upper()}",
                    'sub':      f"{round(fs/1048576,1)} MB" if fs else f"{h}p",
                    'url':      dl,
                    'ext':      ext,
                    'filename': f"video_{h}p.{ext}"
                })

            # ── Video-only (adaptive) if no combined found ──
            if len(formats) < 2:
                video_only = [
                    f for f in raw
                    if f.get('vcodec', 'none') != 'none'
                    and f.get('url')
                    and f.get('ext') == 'mp4'
                ]
                video_only.sort(key=lambda x: x.get('height') or 0, reverse=True)
                for f in video_only:
                    h   = f.get('height') or 0
                    ext = f.get('ext', 'mp4')
                    dl  = f.get('url', '')
                    if not dl or h in seen:
                        continue
                    seen.add(h)
                    fs  = f.get('filesize') or f.get('filesize_approx') or 0
                    formats.append({
                        'label':    f"{h}p · MP4",
                        'sub':      f"{round(fs/1048576,1)} MB" if fs else f"{h}p",
                        'url':      dl,
                        'ext':      'mp4',
                        'filename': f"video_{h}p.mp4"
                    })

            # ── Audio-only formats ──
            audio_fmts = [
                f for f in raw
                if f.get('vcodec', 'none') == 'none'
                and f.get('acodec', 'none') != 'none'
                and f.get('url')
            ]
            audio_fmts.sort(key=lambda x: x.get('abr') or x.get('tbr') or 0, reverse=True)
            for f in audio_fmts[:2]:
                ext = f.get('ext', 'm4a')
                abr = f.get('abr') or f.get('tbr') or 0
                dl  = f.get('url', '')
                if dl:
                    formats.append({
                        'label':    f"🎵 Audio · {int(abr)}kbps" if abr else "🎵 Audio",
                        'sub':      f"{ext.upper()} · Audio only",
                        'url':      dl,
                        'ext':      ext,
                        'filename': f"audio.{ext}"
                    })

            # ── Fallback: top-level url ──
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
                self._write({'error': 'No downloadable formats found. Video may be private or unavailable.'})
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
            # Clean up long country list errors
            if 'not made this video available' in msg or 'your country' in msg.lower():
                msg = ('This video is geo-restricted. '
                       'Our server could not bypass it automatically. '
                       'Try a different video.')
            elif 'Sign in' in msg or 'login' in msg.lower():
                msg = 'This video requires login or is age-restricted. Try a different video.'
            elif 'private' in msg.lower():
                msg = 'This video is private.'
            elif 'copyright' in msg.lower():
                msg = 'This video is blocked due to copyright.'
            self._write({'error': msg})

    def _cors(self):
        self.send_header('Access-Control-Allow-Origin',  '*')
        self.send_header('Access-Control-Allow-Methods', 'GET, OPTIONS')
        self.send_header('Access-Control-Allow-Headers', 'Content-Type')

    def _write(self, data):
        self.wfile.write(json.dumps(data).encode())
