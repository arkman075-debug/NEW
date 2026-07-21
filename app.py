import os
import tempfile
import subprocess
import yt_dlp
from flask import Flask, request, send_file, jsonify, render_template
from flask_cors import CORS
from werkzeug.utils import secure_filename
from mutagen.easyid3 import EasyID3

app = Flask(__name__)
CORS(app, expose_headers=["Content-Length", "Content-Disposition"])

# Render और Linux के लिए सहेजे जाने वाले temporary folder का रास्ता
DOWNLOAD_FOLDER = tempfile.gettempdir()

# System PATH में FFmpeg जोड़ने के लिए (Render Build Script सपोर्ट)
ffmpeg_path = '"C:\Users\mayank\OneDrive\Documents\v-droid\Video\ffmpeg.exe"'
if os.path.exists(ffmpeg_path):
    os.environ["PATH"] += os.pathsep + ffmpeg_path

DOWNLOAD_FOLDER = 'downloads'
if not os.path.exists(DOWNLOAD_FOLDER):
    os.makedirs(DOWNLOAD_FOLDER)

# --------------------------------------------------------------------------
# COMMON YT-DLP OPTIONS (COOKIES & BOT bypass fixes)
# --------------------------------------------------------------------------
# app.py में get_base_ydl_opts को ऐसे रखें:
def get_base_ydl_opts():
    opts = {
        'quiet': True,
        'noplaylist': True,
        'extractor_args': {
            'youtube': {
                'player_client': ['android', 'ios', 'mweb']
            }
        },
        'user_agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
    }

    # /tmp फोल्डर Vercel सर्वरलेस में राइटेबल होता है
    cookie_path = os.path.join(os.path.dirname(__file__), 'cookies.txt')
    if os.path.exists(cookie_path):
        opts['cookiefile'] = cookie_path

    return opts

@app.route("/")
def home():
    return render_template("index.html")

# --- ASSET ANALYSIS ---
@app.route('/get_info', methods=['POST'])
def get_info():
    url = request.json.get('url')
    if not url: return jsonify({"error": "URL required"}), 400
    
    ydl_opts = get_base_ydl_opts()
    
    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(url, download=False)
            formats = []
            for f in info.get('formats', []):
                if f.get('vcodec') != 'none' or f.get('acodec') != 'none':
                    res = f.get('resolution') or (f"{f.get('height')}p" if f.get('height') else "Audio")
                    formats.append({'format_id': f['format_id'], 'ext': f['ext'], 'resolution': res})
            return jsonify({
                'title': info.get('title'),
                'thumbnail': info.get('thumbnail'),
                'duration_string': info.get('duration_string') or "00:00:00",
                'uploader': info.get('uploader') or info.get('channel'),
                'view_count': info.get('view_count'),
                'upload_date': info.get('upload_date'),
                'description': info.get('description', 'No synopsis available.'),
                'extractor': info.get('extractor_key'),
                'formats': formats[::-1]
            })
    except Exception as e:
        return jsonify({"error": str(e)}), 500

# --- DOWNLOADER (MAX QUALITY FIX) ---
@app.route('/download', methods=['POST'])
def download():
    data = request.json
    url = data.get('url')
    format_id = data.get('format_id', 'best')
    
    ydl_opts = get_base_ydl_opts()
    
    # अगर यूजर ने specific format_id सिलेक्ट किया है, तो उसे बेस्ट ऑडियो के साथ मर्ज करो, 
    # वर्ना डायरेक्ट 'bestvideo+bestaudio/best' से बेस्ट क्वालिटी चुनो
    target_format = f"{format_id}+bestaudio/best" if format_id != 'best' else 'bestvideo+bestaudio/best'

    ydl_opts.update({
        'quiet': False,
        'format': target_format,
        'outtmpl': f'{DOWNLOAD_FOLDER}/%(title)s.%(ext)s',
        # Vercel पर FFmpeg ना होने की स्थिति में यह Fallback एरर से बचाएगा
        'format_sort': ['res:1080', 'ext:mp4:m4a'],
    })

    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(url, download=True)
            path = ydl.prepare_filename(info)
            
            # अगर मर्ज करने के बाद फ़ाइल का एक्सटेंशन अलग हो गया हो (जैसे .mkv या .webm)
            if not os.path.exists(path):
                base_path = os.path.splitext(path)[0]
                for ext in ['.mp4', '.mkv', '.webm', '.mov', '.avi']:
                    if os.path.exists(base_path + ext):
                        path = base_path + ext
                        break
                        
        return send_file(path, as_attachment=True)
    except Exception as e:
        return jsonify({"error": str(e)}), 500

# --- AUDIO EXTRACTION ---
@app.route('/extract_audio', methods=['POST'])
def extract_audio():
    data = request.json
    fmt = data.get('format', 'mp3').lower()
    
    ydl_opts = get_base_ydl_opts()
    ydl_opts.update({
        'quiet': False,
        'format': 'bestaudio/best',
        'outtmpl': f'{DOWNLOAD_FOLDER}/%(title)s.%(ext)s',
        'postprocessors': [{
            'key': 'FFmpegExtractAudio',
            'preferredcodec': fmt,
            'preferredquality': data.get('quality', '320'),
        }]
    })

    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(data.get('url'), download=True)
            path = os.path.splitext(ydl.prepare_filename(info))[0] + f".{fmt}"
        return send_file(path, as_attachment=True)
    except Exception as e:
        return jsonify({"error": str(e)}), 500

# --- PRECISION TRIM ---
@app.route('/trim_video', methods=['POST'])
def trim():
    file = request.files['file']
    start, end = request.form.get('start', '00:00:00'), request.form.get('end', '00:01:00')
    fname = secure_filename(file.filename)
    in_p, out_p = os.path.join(DOWNLOAD_FOLDER, f"in_{fname}"), os.path.join(DOWNLOAD_FOLDER, f"tr_{fname}")
    file.save(in_p)
    try:
        subprocess.run(['ffmpeg', '-y', '-ss', start, '-to', end, '-i', in_p, '-c', 'copy', out_p], check=True)
        return send_file(out_p, as_attachment=True)
    except Exception as e: return jsonify({"error": str(e)}), 500
    finally:
        if os.path.exists(in_p): os.remove(in_p)

# --- METADATA ---
@app.route('/get_metadata', methods=['POST'])
def get_meta():
    file = request.files['file']
    path = os.path.join(DOWNLOAD_FOLDER, "tmp")
    file.save(path)
    tags = {"title": "", "artist": ""}
    try:
        if file.filename.endswith('.mp3'):
            audio = EasyID3(path)
            tags = {"title": audio.get('title', [''])[0], "artist": audio.get('artist', [''])[0]}
        return jsonify({"success": True, "tags": tags})
    except: return jsonify({"success": False})
    finally:
        if os.path.exists(path): os.remove(path)

@app.route('/update_metadata', methods=['POST'])
def update_meta():
    file = request.files['file']
    path = os.path.join(DOWNLOAD_FOLDER, secure_filename(file.filename))
    file.save(path)
    try:
        if path.endswith('.mp3'):
            audio = EasyID3(path)
            audio['title'], audio['artist'] = request.form.get('title', ''), request.form.get('artist', '')
            audio.save()
        return send_file(path, as_attachment=True)
    except Exception as e: return jsonify({"error": str(e)}), 500

if __name__ == '__main__':
    app.run(debug=True, port=5000)