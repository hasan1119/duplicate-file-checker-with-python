from flask import Flask, request, render_template_string, redirect, url_for, send_file
from PIL import Image
import imagehash
import io
import numpy as np
import hashlib
from datetime import datetime

app = Flask(__name__)

# Config (keep criteria unchanged)
HASH_SIZE = 32
THRESHOLD = 0.99

# In-memory store of unique files (resets on restart)
# Each entry: { sha256, phash (ImageHash), filename, occurrences, first_seen (ISO), bytes, size_kb }
STORE = []


def prepare_image_bytes(bytes_io: bytes):
        img = Image.open(io.BytesIO(bytes_io)).convert("L").resize((512, 512))
        return img


def compute_hash(image):
        return imagehash.phash(image, hash_size=HASH_SIZE)


def similarity(hash1, hash2):
        diff = hash1 - hash2
        size = hash1.hash.size if hasattr(hash1, "hash") else HASH_SIZE * HASH_SIZE
        return 1.0 - (diff / float(size))


INDEX_HTML = """
<!doctype html>
<html lang="en">
<head>
    <meta charset="utf-8">
    <meta name="viewport" content="width=device-width,initial-scale=1">
    <title>Media Hash Checker</title>
    <style>
        :root{--bg:#f3f6f9;--card:#fff;--muted:#6b7280;--accent:#2563eb;--success:#ecfdf5;--success-border:#bbf7d0;--warn:#fffbeb;--warn-border:#fde68a}
        *{box-sizing:border-box}
        body{font-family:Inter, ui-sans-serif, system-ui, -apple-system, 'Segoe UI', Roboto, 'Helvetica Neue', Arial; background:var(--bg); margin:0; color:#0f172a}
        .wrap{max-width:980px;margin:40px auto;padding:24px}
        .hero{text-align:center;padding:36px 12px}
        .hero h1{margin:0;font-size:32px}
        .hero p{margin:8px 0 0;color:var(--muted)}
        .card{background:var(--card);border-radius:12px;padding:20px;box-shadow:0 6px 18px rgba(15,23,42,0.06)}
        .uploader{display:grid;grid-template-columns:1fr 320px;gap:20px;margin-top:20px;align-items:center}
        .drop{border:2px dashed #e6e9ef;border-radius:12px;padding:34px;text-align:center;background:linear-gradient(180deg, rgba(255,255,255,0.6), rgba(255,255,255,0.4))}
        .drop svg{width:56px;height:56px;color:#93c5fd;margin-bottom:8px}
        .drop p{margin:6px 0;color:var(--muted)}
        .upload-controls{display:flex;flex-direction:column;align-items:center;gap:10px}
        .btn{background:var(--accent);color:#fff;border:none;padding:10px 16px;border-radius:8px;cursor:pointer}
        .small{font-size:13px;color:var(--muted)}
        .meta{margin-top:12px;background:#fff;padding:12px;border-radius:8px;color:var(--muted);text-align:center}
        @media (max-width:800px){.uploader{grid-template-columns:1fr;}.hero h1{font-size:26px}}
    </style>
</head>
<body>
    <div class="wrap">
        <div class="hero">
            <h1>Media Hash Checker</h1>
            <p>Upload your media files to verify uniqueness and track duplicates using secure hash verification</p>
        </div>

        <div class="card">
            <div class="uploader">
                <form method="post" enctype="multipart/form-data" action="/upload">
                    <div class="drop" id="drop-area">
                        <!-- upload cloud icon -->
                        <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="currentColor"><path d="M16 16l-4-4-4 4" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"/><path d="M12 12v8" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"/><path d="M20 16.58A5 5 0 0 0 18 7h-1.26A8 8 0 1 0 4 15.25" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"/></svg>
                        <p style="font-weight:600">Choose a file or drag it here</p>
                        <p class="small">Supports images</p>
                        <div style="margin-top:12px">
                            <input type="file" id="fileInput" name="file" accept="image/*" required>
                        </div>
                        <div style="margin-top:12px">
                            <button class="btn" type="submit">Upload</button>
                        </div>
                    </div>
                </form>

                <div style="display:flex;flex-direction:column;gap:12px">
                    <div class="meta">Note: In-memory storage resets on server restart or redeploy</div>
                    <div class="meta">You can re-upload the same file to mark it as duplicate</div>
                </div>
            </div>
        </div>
    </div>

        <script>
            // small client-side drag & drop UX: click drop area to open file dialog
            const drop = document.getElementById('drop-area');
            const fileInput = document.getElementById('fileInput');

            // Stop the file input click from bubbling to the drop area (prevents double-open)
            fileInput.addEventListener('click', (e) => e.stopPropagation());

                drop.addEventListener('click', (e) => {
                    // If the click originated on the file input itself, do nothing (browser will open dialog)
                    if (e.target === fileInput) return;
                    // If the click is on an interactive control (button/link/input), do not open the picker.
                    if (e.target.closest('button, a, input, label')) return;
                    // Only open the file picker when clicking the empty drop area
                    fileInput.click();
                });

            drop.addEventListener('dragover', (e) => { e.preventDefault(); drop.style.borderColor = '#93c5fd'; });
            drop.addEventListener('dragleave', () => { drop.style.borderColor = '#e6e9ef'; });
            drop.addEventListener('drop', (e) => {
                e.preventDefault();
                drop.style.borderColor = '#e6e9ef';
                if (e.dataTransfer.files.length) fileInput.files = e.dataTransfer.files;
            });
        </script>
</body>
</html>
"""


RESULT_HTML = """
<!doctype html>
<html lang="en">
<head>
    <meta charset="utf-8">
    <meta name="viewport" content="width=device-width,initial-scale=1">
    <title>Upload Result</title>
    <style>
        :root{--bg:#f3f6f9;--card:#fff;--muted:#6b7280;--accent:#2563eb;--success:#ecfdf5;--success-border:#bbf7d0;--warn:#fffbeb;--warn-border:#fde68a}
        body{font-family:Inter, system-ui, -apple-system, 'Segoe UI', Roboto; background:var(--bg); margin:0;color:#0f172a}
        .wrap{max-width:980px;margin:40px auto;padding:24px}
        .card{background:var(--card);border-radius:12px;padding:20px;box-shadow:0 6px 18px rgba(15,23,42,0.06)}
        .success{border:1px solid var(--success-border);background:var(--success)}
        .warning{border:1px solid var(--warn-border);background:var(--warn)}
        .grid{display:grid;grid-template-columns:1fr 1fr;gap:12px;margin-top:12px}
        .tile{background:#fff;padding:14px;border-radius:10px}
        .hash{font-family:monospace;word-break:break-all}
        .thumb{max-width:120px;border-radius:8px;box-shadow:0 4px 10px rgba(2,6,23,0.06)}
        .meta{color:var(--muted);font-size:13px}
        a{color:var(--accent)}
        .actions{margin-top:12px}
        @media (max-width:720px){.grid{grid-template-columns:1fr}.thumb{max-width:100%}}
    </style>
</head>
<body>
    <div class="wrap">
        {% if is_unique %}
            <div class="card success">
                <h2 style="margin:0">New File</h2>
                <p class="meta">This is a unique file</p>
                <div class="grid">
                    <div class="tile">
                        <strong>FILE NAME</strong>
                        <div style="margin-top:8px">{{display_name}}</div>
                    </div>
                    <div class="tile">
                        <strong>OCCURRENCES</strong>
                        <div style="margin-top:8px">{{occurrences}}</div>
                    </div>
                    <div class="tile">
                        <strong>FIRST SEEN</strong>
                        <div style="margin-top:8px">{{first_seen}}</div>
                    </div>
                    <div class="tile">
                        <strong>TOTAL UNIQUE FILES</strong>
                        <div style="margin-top:8px">{{total_unique}}</div>
                    </div>
                </div>
                <div style="display:flex;gap:16px;align-items:center;margin-top:14px;flex-wrap:wrap">
                    <div style="flex:0 0 auto">
                        <a href="/file/{{sha256}}"><img class="thumb" src="/file/{{sha256}}" alt="thumb"></a>
                    </div>
                    <div style="flex:1 1 320px">
                        <div style="background:#fff;padding:12px;border-radius:8px;border:1px solid #e8f7ee">
                            <strong>FILE UPLOADED</strong>
                            <div class="hash" style="margin-top:8px">{{sha256}}</div>
                            <div class="meta" style="margin-top:6px">Size: {{size_kb}} KB</div>
                            <div class="actions"><a href="/file/{{sha256}}">View uploaded file →</a></div>
                        </div>
                    </div>
                </div>
            </div>
        {% else %}
            <div class="card warning">
                <h2 style="margin:0">Duplicate File Detected</h2>
                <p class="meta">Exact match: This file is identical to an existing one</p>
                <div class="grid">
                    <div class="tile"><strong>FILE NAME</strong><div style="margin-top:8px">{{display_name}}</div></div>
                    <div class="tile"><strong>OCCURRENCES</strong><div style="margin-top:8px">{{occurrences}}</div></div>
                    <div class="tile"><strong>FIRST SEEN</strong><div style="margin-top:8px">{{first_seen}}</div></div>
                    <div class="tile"><strong>TOTAL UNIQUE FILES</strong><div style="margin-top:8px">{{total_unique}}</div></div>
                </div>
                <div style="margin-top:12px">
                    <div style="background:#fff;padding:12px;border-radius:8px">
                        Matched existing file SHA:
                        <div class="hash" style="margin-top:8px">{{matched_sha}}</div>
                    </div>
                </div>
            </div>
        {% endif %}

        <div style="margin-top:14px" class="card"><div class="meta">Note: In-memory storage resets on server restart or redeploy</div>
            <div style="margin-top:12px"><a href="/">Upload another</a></div>
        </div>
    </div>
</body>
</html>
"""



@app.route("/")
def index():
        return render_template_string(INDEX_HTML)


@app.route("/upload", methods=["POST"])
def upload():
        f = request.files.get("file")
        if not f:
                return redirect(url_for("index"))

        data = f.read()
        # compute SHA256 for stable identifier
        sha = hashlib.sha256(data).hexdigest()
        size_kb = len(data) // 1024

        # prepare image for perceptual hashing
        try:
                img = prepare_image_bytes(data)
        except Exception as e:
                return f"Error processing image: {e}", 400

        ph = compute_hash(img)

        # compare against store
        matched = None
        for entry in STORE:
                sim = similarity(ph, entry['phash'])
                if sim >= THRESHOLD:
                        matched = entry
                        break

        if matched:
                # duplicate: increment occurrences
                matched['occurrences'] += 1
                occurrences = matched['occurrences']
                first_seen = matched['first_seen']
                total_unique = len(STORE)
                return render_template_string(RESULT_HTML, is_unique=False, display_name=f.filename, occurrences=occurrences, first_seen=first_seen, total_unique=total_unique, matched_sha=matched['sha256'])
        else:
                # new unique
                entry = {
                        'sha256': sha,
                        'phash': ph,
                        'filename': f.filename,
                        'occurrences': 1,
                        'first_seen': datetime.utcnow().isoformat(sep=' ', timespec='seconds'),
                        'bytes': data,
                        'size_kb': size_kb,
                }
                STORE.append(entry)
                total_unique = len(STORE)
                return render_template_string(RESULT_HTML, is_unique=True, display_name=f.filename, occurrences=1, first_seen=entry['first_seen'], total_unique=total_unique, sha256=sha, size_kb=size_kb)


@app.route('/file/<sha>')
def serve_file(sha):
        for entry in STORE:
                if entry['sha256'] == sha:
                        return send_file(io.BytesIO(entry['bytes']), mimetype='image/jpeg', download_name=entry.get('filename'))
        return "Not found", 404


@app.route('/reset', methods=['GET', 'POST'])
def reset_store():
    """Clear the in-memory STORE. GET shows a confirmation, POST performs the reset."""
    if request.method == 'POST':
        STORE.clear()
        return render_template_string("""
            <!doctype html>
            <title>Reset Complete</title>
            <p>In-memory database cleared.</p>
            <p><a href="/">Back to upload</a></p>
        """), 200

    # GET -> show simple confirmation form
    return render_template_string("""
        <!doctype html>
        <title>Reset In-Memory Store</title>
        <h2>Reset In-Memory Store</h2>
        <p>This will clear all stored file records (this cannot be undone).</p>
        <form method="post">
          <button type="submit">Confirm reset</button>
        </form>
        <p><a href="/">Cancel</a></p>
    """)


if __name__ == "__main__":
        app.run(debug=True)
