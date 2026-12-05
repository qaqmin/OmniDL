# OmniDL - Local Android Media Downloader
# Copyright (C) 2026 qaqmin <https://github.com/qaqmin/OmniDL>
# Licensed under GNU AGPL v3.0
"""Audio-only download helper (M4A/bestaudio via yt-dlp)."""

import json
import os
import time


def download_audio_only(url, dl_dir, base_opts, progress_hook=None, cookie_header=None):
    """Download best available audio stream (preferring M4A) without video."""
    from yt_dlp import YoutubeDL

    os.makedirs(dl_dir, exist_ok=True)
    before = set(os.listdir(dl_dir))
    t0 = time.time()

    opts = dict(base_opts or {})
    opts.update({
        "format": "bestaudio[ext=m4a]/bestaudio[ext=mp3]/bestaudio/best",
        "outtmpl": os.path.join(dl_dir, "UD_audio_%(title).80s.%(ext)s"),
        "progress_hooks": [progress_hook] if progress_hook else [],
        "max_filesize": 200 * 1024 * 1024,
        "noplaylist": True,
    })
    if cookie_header:
        hdrs = dict(opts.get("http_headers") or {})
        hdrs["Cookie"] = cookie_header
        opts["http_headers"] = hdrs

    try:
        with YoutubeDL(opts) as ydl:
            info = ydl.extract_info(url, download=True)
            if not info:
                return json.dumps({"success": False, "error": "Audio extraction returned empty result"}, ensure_ascii=False)
            filepath = ydl.prepare_filename(info)
            if not os.path.exists(filepath):
                # Find newest file created during this run
                after = [
                    os.path.join(dl_dir, fn)
                    for fn in os.listdir(dl_dir)
                    if fn not in before and not fn.endswith((".part", ".ytdl"))
                ]
                if after:
                    filepath = max(after, key=os.path.getmtime)
                else:
                    cands = [
                        os.path.join(dl_dir, fn)
                        for fn in os.listdir(dl_dir)
                        if os.path.getmtime(os.path.join(dl_dir, fn)) >= t0 - 1
                        and not fn.endswith((".part", ".ytdl"))
                    ]
                    if cands:
                        filepath = max(cands, key=os.path.getmtime)
            if not filepath or not os.path.exists(filepath):
                return json.dumps({"success": False, "error": "Audio file not found after download"}, ensure_ascii=False)
            size_mb = round(os.path.getsize(filepath) / (1024 * 1024), 2)
            return json.dumps({
                "success": True,
                "filename": os.path.basename(filepath),
                "path": filepath,
                "size_mb": size_mb,
                "audio_only": True,
            }, ensure_ascii=False)
    except Exception as e:
        return json.dumps({"success": False, "error": f"Audio download failed: {str(e)[:200]}"}, ensure_ascii=False)
